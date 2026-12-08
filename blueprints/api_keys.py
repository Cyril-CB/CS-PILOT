"""
Blueprint api_keys_bp.
Page d'administration des clés API (OpenAI/ChatGPT, Groq, Anthropic Claude).
Accès : directeur, comptable.
"""
from flask import Blueprint, render_template, request, session, flash, redirect, url_for, jsonify
import requests as http_requests
from utils import login_required, get_setting, save_setting, delete_setting

api_keys_bp = Blueprint('api_keys_bp', __name__)

PROFILS_AUTORISES = ['directeur', 'comptable']
ASSISTANT_DEFAULT_MODEL = 'assistant_default_model'

# ── Définition des fournisseurs et modèles ──

AI_PROVIDERS = {
    'openai': {
        'name': 'OpenAI',
        'key_setting': 'openai_api_key',
        'key_prefix': 'sk-',
        'models': [
            {'id': 'gpt-5.5', 'label': 'GPT-5.5 (recommandé)'},
            {'id': 'gpt-5.4', 'label': 'GPT-5.4'},
            {'id': 'gpt-5.6-sol', 'label': 'GPT-5.6 Sol'},
            {'id': 'gpt-5.6-terra', 'label': 'GPT-5.6 Terra'},
            {'id': 'gpt-5.6-luna', 'label': 'GPT-5.6 Luna'},
            {'id': 'gpt-6-sol', 'label': 'GPT-6 Sol'},
            {'id': 'gpt-6.1-sol', 'label': 'GPT-6.1 Sol'},
            {'id': 'gpt-6.1-terra', 'label': 'GPT-6.1 Terra'},
            {'id': 'gpt-6-luna', 'label': 'GPT-6 Luna'},
        ],
    },
    'anthropic': {
        'name': 'Anthropic',
        'key_setting': 'anthropic_api_key',
        'key_prefix': 'sk-ant-',
        'models': [
            {'id': 'claude-sonnet-5-5', 'label': 'Claude Sonnet 5.5 (recommandé)'},
            {'id': 'claude-opus-5-5', 'label': 'Claude Opus 5.5'},
            {'id': 'claude-haiku-5-5', 'label': 'Claude Haiku 5.5 (rapide)'},
        ],
    },
    'groq': {
        'name': 'Groq',
        'key_setting': 'groq_api_key',
        'key_prefix': 'gsk_',
        'models': [
            {'id': 'openai/gpt-oss-120b', 'label': 'GPT-OSS 120B'},
            {'id': 'qwen/qwen3.8-27b', 'label': 'Qwen 3.8 27B (préversion)'},
        ],
    },
}

# Mapping modèle → fournisseur (pour déterminer quel provider utiliser)
MODEL_TO_PROVIDER = {}
for provider_id, provider_info in AI_PROVIDERS.items():
    for model in provider_info['models']:
        MODEL_TO_PROVIDER[model['id']] = provider_id

# Compatibilité des anciennes sélections envoyées par un formulaire déjà ouvert.
# Une ancienne sélection garde son fournisseur et passe à un modèle proposé.
MODEL_REPLACEMENTS = {
    'gpt-4o': 'gpt-5.4',
    'gpt-4.1-mini': 'gpt-5.4',
    'gpt-5.2': 'gpt-5.4',
    'claude-sonnet-4-5-20250929': 'claude-sonnet-5-5',
    'claude-sonnet-4-6': 'claude-sonnet-5-5',
    'claude-opus-4-6': 'claude-opus-5-5',
    'claude-opus-4-8': 'claude-opus-5-5',
    'claude-haiku-4-5-20251001': 'claude-haiku-5-5',
    'claude-haiku-4-5': 'claude-haiku-5-5',
    'meta-llama/llama-4-scout-17b-16e-instruct': 'openai/gpt-oss-120b',
    'llama-3.3-70b-versatile': 'openai/gpt-oss-120b',
}


def resolve_model(model_id):
    """Modèle effectif pour une ancienne sélection, sans changer de fournisseur."""
    return MODEL_REPLACEMENTS.get(model_id, model_id)


def get_provider_for_model(model_id):
    """Retourne l'identifiant du fournisseur pour un modèle donné.

    Les anciens identifiants restent résolus (compatibilité ascendante) afin
    qu'une ancienne sélection ne provoque pas « Modèle inconnu ».
    """
    return MODEL_TO_PROVIDER.get(resolve_model(model_id))


# ── Compatibilité des paramètres selon le modèle ──

def anthropic_supports_temperature(model_id):
    """Indique si un modèle Anthropic accepte le paramètre `temperature`.

    Les modèles récents (Claude 5, Opus 4.7+) rejettent `temperature`
    (ainsi que `top_p`/`top_k`) avec une erreur 400 : il ne faut alors pas
    l'inclure dans la requête.
    """
    return not str(model_id).startswith((
        'claude-opus-4-7', 'claude-opus-4-8', 'claude-fable', 'claude-mythos',
        'claude-opus-5', 'claude-sonnet-5', 'claude-haiku-5',
    ))


def is_openai_reasoning_model(model_id):
    """Indique si un modèle OpenAI est un modèle de raisonnement.

    Les modèles o1/o3/o4 et les familles GPT-5/6 ne supportent pas les paramètres
    `temperature` / `seed` personnalisés (température figée à 1) : les omettre
    évite une erreur 400. Ils acceptent en revanche `reasoning_effort`.
    """
    return str(model_id).startswith(('o1', 'o3', 'o4', 'gpt-5', 'gpt-6'))


def groq_reasoning_parameters(model_id):
    """Garder la réponse finale seule, y compris pour les sorties JSON."""
    if model_id == 'openai/gpt-oss-120b':
        return {'reasoning_effort': 'medium', 'include_reasoning': False}
    if model_id == 'qwen/qwen3.8-27b':
        return {'reasoning_effort': 'medium', 'reasoning_format': 'hidden'}
    return {}


def anthropic_response_text(result):
    """Les blocs thinking peuvent précéder les blocs text dans Messages."""
    text = ''.join(block.get('text', '') for block in result.get('content', [])
                   if block.get('type', 'text') == 'text')
    if not text.strip():
        raise ValueError('Le fournisseur IA n’a renvoyé aucun texte exploitable.')
    return text


# Niveaux d'effort de raisonnement acceptés par les modèles OpenAI (o-series /
# GPT-5/6). Plus l'effort est élevé, plus le modèle « réfléchit » (meilleure
# qualité, mais plus lent et plus coûteux en tokens).
EFFORT_LEVELS = ['low', 'medium', 'high', 'xhigh']
DEFAULT_EFFORT = 'medium'


def get_openai_reasoning_effort():
    """Niveau d'effort de raisonnement OpenAI configuré (défaut : medium).

    Défensif : toute erreur d'accès au réglage retombe sur le défaut, pour ne
    jamais faire échouer un appel IA à cause de ce paramètre optionnel.
    """
    try:
        val = get_setting('openai_reasoning_effort')
    except Exception:
        val = None
    return val if val in EFFORT_LEVELS else DEFAULT_EFFORT


def get_configured_providers():
    """Retourne un dict {provider_id: True/False} selon les clés configurées."""
    result = {}
    for provider_id, info in AI_PROVIDERS.items():
        result[provider_id] = get_setting(info['key_setting']) is not None
    return result


def get_available_models():
    """Retourne la liste des modèles disponibles (dont le fournisseur a une clé configurée)."""
    configured = get_configured_providers()
    models = []
    for provider_id, info in AI_PROVIDERS.items():
        if configured.get(provider_id):
            for m in info['models']:
                models.append({
                    'id': m['id'],
                    'label': m['label'],
                    'provider': provider_id,
                    'provider_name': info['name'],
                })
    return models


def get_assistant_default_model():
    """Un identifiant de modèle désigne également son fournisseur."""
    modele = get_setting(ASSISTANT_DEFAULT_MODEL)
    return resolve_model(modele) if modele else None


# ── Validation des clés API ──

def _test_openai_key(api_key):
    """Teste une clé API OpenAI avec un appel minimal."""
    resp = http_requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": "gpt-5.4",
            "messages": [{"role": "user", "content": "test"}],
            "max_completion_tokens": 32,
            "reasoning_effort": "low",
        },
        timeout=15,
    )
    if resp.status_code == 401:
        return False, "Clé API invalide ou expirée"
    if resp.status_code not in [200, 429]:
        return False, f"Erreur API: {resp.status_code}"
    return True, None


def _test_groq_key(api_key):
    """Teste une clé API Groq avec un appel minimal."""
    resp = http_requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": "openai/gpt-oss-120b",
            "messages": [{"role": "user", "content": "test"}],
            "max_completion_tokens": 32,
            "include_reasoning": False,
            "reasoning_effort": "low",
        },
        timeout=15,
    )
    if resp.status_code == 401:
        return False, "Clé API invalide ou expirée"
    if resp.status_code not in [200, 429]:
        return False, f"Erreur API: {resp.status_code}"
    return True, None


def _test_anthropic_key(api_key):
    """Teste une clé API Anthropic avec un appel minimal."""
    resp = http_requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        },
        json={
            "model": "claude-haiku-5-5",
            "max_tokens": 5,
            "messages": [{"role": "user", "content": "test"}],
        },
        timeout=15,
    )
    if resp.status_code in [401, 403]:
        return False, "Clé API invalide ou expirée"
    if resp.status_code not in [200, 429]:
        return False, f"Erreur API: {resp.status_code}"
    return True, None


TEST_FUNCTIONS = {
    'openai': _test_openai_key,
    'groq': _test_groq_key,
    'anthropic': _test_anthropic_key,
}


# ── Routes ──

@api_keys_bp.route('/gestion_cles_api', methods=['GET', 'POST'])
@login_required
def gestion_cles_api():
    if session.get('profil') not in PROFILS_AUTORISES:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    from espaces_travail import (ASSISTANT_LIMITES_CONTEXTE, CONTEXTE_MAX_CARACTERES,
                                 DOCUMENT_MAX_CARACTERES, LIMITES_CONTEXTE_DEFAUT,
                                 limites_contexte, valider_limites_contexte)

    if request.method == 'POST':
        actions = request.form.getlist('action_contexte')
        if actions:
            chapitre = request.form.getlist('plafond_chapitre')
            total = request.form.getlist('plafond_contexte')
            if actions == ['defauts']:
                delete_setting(ASSISTANT_LIMITES_CONTEXTE)
                flash('Les plafonds de contexte par défaut ont été rétablis.', 'success')
            elif actions == ['enregistrer']:
                try:
                    if len(chapitre) != 1 or len(total) != 1:
                        raise ValueError('Plafonds manquants ou répétés')
                    chapitre, total = valider_limites_contexte(chapitre[0], total[0])
                except ValueError:
                    flash('Indiquez deux plafonds entiers dans les limites affichées. '
                          'Le total doit être au moins égal au plafond par chapitre.', 'error')
                else:
                    save_setting(ASSISTANT_LIMITES_CONTEXTE, f'{chapitre}:{total}')
                    flash('Les plafonds de contexte ont été enregistrés.', 'success')
            else:
                flash('Action de réglage inconnue.', 'error')
            return redirect(url_for('api_keys_bp.gestion_cles_api'))

        choix = request.form.getlist('modele_assistant')
        disponibles = {m['id'] for m in get_available_models()}
        if choix == ['']:
            delete_setting(ASSISTANT_DEFAULT_MODEL)
            flash('Le modèle par défaut de l’assistant a été retiré.', 'success')
        elif len(choix) == 1 and choix[0] in disponibles:
            save_setting(ASSISTANT_DEFAULT_MODEL, choix[0])
            flash('Le modèle par défaut de l’assistant a été enregistré.', 'success')
        else:
            flash('Choisissez un modèle d’un fournisseur dont la clé est configurée.', 'error')
        return redirect(url_for('api_keys_bp.gestion_cles_api'))

    providers_status = {}
    for provider_id, info in AI_PROVIDERS.items():
        providers_status[provider_id] = {
            'name': info['name'],
            'has_key': get_setting(info['key_setting']) is not None,
            'models': info['models'],
            'key_prefix': info['key_prefix'],
        }

    modele_assistant = get_assistant_default_model()
    fournisseur_assistant = providers_status.get(MODEL_TO_PROVIDER.get(modele_assistant))
    return render_template('gestion_cles_api.html', providers=AI_PROVIDERS,
                           providers_status=providers_status,
                           modele_assistant=modele_assistant,
                           modele_assistant_disponible=bool(fournisseur_assistant and fournisseur_assistant['has_key']),
                           plafonds_contexte=limites_contexte(),
                           plafonds_defaut=LIMITES_CONTEXTE_DEFAUT,
                           maximum_chapitre=DOCUMENT_MAX_CARACTERES,
                           maximum_contexte=CONTEXTE_MAX_CARACTERES,
                           reasoning_effort=get_openai_reasoning_effort(),
                           effort_levels=EFFORT_LEVELS)


@api_keys_bp.route('/api/api_keys/save', methods=['POST'])
@login_required
def api_save_key():
    if session.get('profil') not in PROFILS_AUTORISES:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json()
    provider_id = data.get('provider', '').strip()
    api_key = data.get('api_key', '').strip()

    if provider_id not in AI_PROVIDERS:
        return jsonify({'error': 'Fournisseur inconnu'}), 400

    provider = AI_PROVIDERS[provider_id]

    if not api_key:
        return jsonify({'error': 'Clé API vide'}), 400

    # Test de la clé
    test_fn = TEST_FUNCTIONS.get(provider_id)
    if test_fn:
        try:
            ok, err = test_fn(api_key)
            if not ok:
                return jsonify({'error': err}), 400
        except Exception as e:
            return jsonify({'error': f'Impossible de vérifier la clé: {str(e)}'}), 400

    save_setting(provider['key_setting'], api_key)
    return jsonify({'success': True})


@api_keys_bp.route('/api/api_keys/delete', methods=['POST'])
@login_required
def api_delete_key():
    if session.get('profil') not in PROFILS_AUTORISES:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json()
    provider_id = data.get('provider', '').strip()

    if provider_id not in AI_PROVIDERS:
        return jsonify({'error': 'Fournisseur inconnu'}), 400

    delete_setting(AI_PROVIDERS[provider_id]['key_setting'])
    return jsonify({'success': True})


@api_keys_bp.route('/api/api_keys/effort', methods=['POST'])
@login_required
def api_set_effort():
    """Définit le niveau d'effort de raisonnement OpenAI (GPT-5 / o-series)."""
    if session.get('profil') not in PROFILS_AUTORISES:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json() or {}
    effort = (data.get('effort') or '').strip()
    if effort not in EFFORT_LEVELS:
        return jsonify({'error': "Niveau d'effort invalide"}), 400

    save_setting('openai_reasoning_effort', effort)
    return jsonify({'success': True, 'effort': effort})


@api_keys_bp.route('/api/api_keys/status')
@login_required
def api_keys_status():
    """Retourne le statut des clés et les modèles disponibles (utilisé par pesee_alisfa)."""
    if session.get('profil') not in PROFILS_AUTORISES:
        return jsonify({'error': 'Accès non autorisé'}), 403

    return jsonify({
        'configured': get_configured_providers(),
        'models': get_available_models(),
    })
