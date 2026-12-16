"""
Blueprint accueil_bp : l'accueil de l'interface sans menu.

Deux pages :
- `/accueil` : le flux. Les décisions du jour, puis « À l'horizon » : ce qui
  arrive sans rien demander aujourd'hui.
- `/mon-espace` : le dossier personnel ouvert par le nom, en haut à droite —
  compteurs de congés et de récupérations, dépôt d'une demande, et les demandes
  en cours.

Plus une bascule (`/api/interface/basculer`) qui permet à chaque utilisateur
concerné de revenir au menu latéral historique, et d'y retourner.
"""
import logging
from datetime import datetime

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template, request,
                   session, url_for)

import interface_flux
from app_options import get_option_bool
import navigation
from dashboard_actions import construire_actions
from blueprints.recup import _types_conge_pour, donnees_projection_forfait
from database import get_db
from flux_accueil import construire_horizon, separer_actions
from utils import (aujourd_hui, calculer_solde_recup,
                   calculer_stats_forfait_jour, get_user_info, login_required,
                   save_setting, NOMS_MOIS)

logger = logging.getLogger(__name__)

accueil_bp = Blueprint('accueil_bp', __name__)

JOURS_SEMAINE = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']

# Libellés des statuts de demande, et le ton qui les colore.
_STATUTS = {
    'en_attente_responsable': ('En attente', 'attente'),
    'en_attente_direction': ('En attente', 'attente'),
    'validee': ('Acceptée', 'ok'),
    'refusee': ('Refusée', 'refus'),
}


def _fr_num(valeur):
    """Nombre -> notation française compacte ('3', '3,5')."""
    return f"{valeur:g}".replace('.', ',')


def _fr_date(valeur):
    """'YYYY-MM-DD' -> 'JJ/MM/AAAA' (chaîne vide si illisible)."""
    if not valeur:
        return ''
    texte = str(valeur)[:10]
    try:
        return datetime.strptime(texte, '%Y-%m-%d').strftime('%d/%m/%Y')
    except ValueError:
        return texte


def _periode(debut, fin):
    """« du 12/08 au 19/08 » — ou « le 12/08 » si la période tient en un jour."""
    d, f = _fr_date(debut), _fr_date(fin)
    if not d:
        return ''
    return f"le {d}" if (not f or f == d) else f"du {d} au {f}"


def _secteur_de(user_id):
    """Secteur du responsable, pour borner ce qu'il voit à son équipe."""
    user = get_user_info(user_id)
    try:
        return user['secteur_id'] if user else None
    except (KeyError, IndexError, TypeError):
        return None


def _fil_du_profil(conn, profil, user_id, secteur_id):
    """Fil d'actions de l'accueil, à parité avec le tableau de bord remplacé.

    Pour la direction et la comptabilité, l'accueil prend la place du centre de
    contrôle : il doit donc porter la même file étendue — factures assignées à
    la direction, relances de fiches, surcharges, soldes de congés élevés — et
    pas seulement les demandes et les subventions. Sans cela, les factures à
    approuver disparaîtraient alors que leurs boutons existent dans le gabarit.
    """
    if profil in ('directeur', 'comptable'):
        from blueprints.dashboard_direction import (_construire_file_actions,
                                                    _lire_seuils)
        actions, _ = _construire_file_actions(conn, profil, user_id, _lire_seuils())
        return actions
    return construire_actions(conn, profil, user_id, secteur_id=secteur_id)


@accueil_bp.route('/confirmer_consigne_fin_cdd', methods=['POST'])
@login_required
def confirmer_consigne_fin_cdd():
    from access_log import ACTION_CONSIGNE_FIN_CDD, journaliser_action
    from rappels_fin_cdd import rappels
    from sessions_securite import verifier_action

    if session.get('profil') != 'responsable':
        abort(403)
    cid = request.form.get('contrat_id', type=int)
    fin = request.form.get('date_fin', '')
    if not cid or not 1 <= cid <= 2**63 - 1:
        abort(400)

    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        refus = verifier_action(conn)
        if refus is not None:
            return refus
        lignes = rappels(conn, aujourd_hui(), responsable_id=session['user_id'], contrat_id=cid)
        if not lignes or lignes[0]['date_fin'] != fin:
            flash('Ce rappel n’est plus disponible dans votre périmètre.', 'warning')
        else:
            journaliser_action(conn, ACTION_CONSIGNE_FIN_CDD, cible_type='contrat',
                               cible_id=cid, details=fin)
            conn.commit()
            flash('Consigne transmise. La fiche d’heures n’a pas été modifiée.', 'success')
    finally:
        conn.close()
    return redirect(url_for('dashboard_bp.dashboard'), code=303)


@accueil_bp.route('/accueil')
@login_required
def accueil():
    """Le flux : les décisions du jour, puis l'horizon."""
    profil = session.get('profil')
    user_id = session.get('user_id')
    from espace_vivant import active
    if active(user_id):
        return redirect(url_for('espace_bp.accueil'))

    # L'accueil sans menu n'a de sens que si l'interface est réellement active :
    # éligibilité du profil, mais aussi option du centre et choix personnel.
    # Sinon la page s'afficherait à l'intérieur du gabarit à menu latéral.
    if not interface_flux.interface_active(profil, user_id):
        return redirect(url_for('dashboard_bp.dashboard'))

    from fiches_echeance import rappel_accueil
    rappel_fiche, redirection = rappel_accueil()
    if redirection is not None:
        return redirection

    secteur_id = _secteur_de(user_id) if profil == 'responsable' else None
    today = datetime.now()

    conn = get_db()
    try:
        # Au premier accès à l'accueil après la fin du mois, synchroniser
        # les clôtures pour absence complète avant le calcul des rappels.
        from fiches_absences import cloturer_mois_absences_completes
        if profil in ('directeur', 'comptable'):
            mois_prec = today.month - 1 or 12
            annee_prec = today.year if today.month > 1 else today.year - 1
            conn.execute('BEGIN IMMEDIATE')
            cloturer_mois_absences_completes(conn, mois_prec, annee_prec,
                                             aujourdhui=today.date())
            conn.commit()
        actions = _fil_du_profil(conn, profil, user_id, secteur_id)
        horizon = construire_horizon(conn, profil, user_id, secteur_id)
    finally:
        conn.close()

    # Les seuils d'alerte façonnent la file étendue : ils se règlent depuis
    # l'accueil, qui remplace le centre de contrôle où ils vivaient. Seuls la
    # direction et la comptabilité y ont droit — comme l'API qui les enregistre.
    seuils = None
    if profil in ('directeur', 'comptable'):
        from blueprints.dashboard_direction import _lire_seuils
        seuils = _lire_seuils()

    actions = separer_actions(actions)
    prenom = session.get('prenom') or ''
    salutation = ('Bonjour' if today.hour < 18 else 'Bonsoir')

    return render_template(
        'accueil_flux.html',
        rappel_fiche=rappel_fiche,
        salutation=f"{salutation}{' ' + prenom if prenom else ''}.",
        date_texte=(f"{JOURS_SEMAINE[today.weekday()]} {today.day} "
                    f"{NOMS_MOIS[today.month].lower()} {today.year}"),
        actions=actions,
        nb_actions=len(actions),
        horizon=horizon,
        seuils=seuils,
    )


@accueil_bp.route('/mon-espace')
@login_required
def mon_espace():
    """Le dossier personnel : compteurs, dépôt d'une demande, demandes en cours."""
    user_id = session.get('user_id')
    profil = session.get('profil')
    if not interface_flux.interface_active(profil, user_id):
        return redirect(url_for('dashboard_bp.dashboard'))

    conn = get_db()
    try:
        user = conn.execute(
            '''SELECT nom, prenom, profil,
                      COALESCE(cp_a_prendre, 0) AS cp_a_prendre,
                      COALESCE(cp_pris, 0) AS cp_pris,
                      COALESCE(cc_solde, 0) AS cc_solde
               FROM users WHERE id = ?''',
            (user_id,)
        ).fetchone()

        conges = conn.execute(
            '''SELECT id, type_conge, date_debut, date_fin, nb_jours, statut,
                      date_demande, motif_refus
               FROM demandes_conges WHERE user_id = ?
               ORDER BY date_demande DESC LIMIT 20''',
            (user_id,)
        ).fetchall()
        recups = conn.execute(
            '''SELECT id, date_debut, date_fin, nb_jours, nb_heures, statut,
                      date_demande, motif_refus
               FROM demandes_recup WHERE user_id = ?
               ORDER BY date_demande DESC LIMIT 20''',
            (user_id,)
        ).fetchall()

        # Jours fériés de l'année précédente à la suivante : le décompte
        # affiché avant l'envoi doit donner le même résultat que
        # `solidarite.jours_absence`, avec son exception CP/CC. Hors de
        # ces années, l'aperçu renvoie au calcul fait à l'envoi.
        annee = aujourd_hui().year
        annees_apercu = (annee - 1, annee, annee + 1)
        feries = [r['date'] for r in conn.execute(
            'SELECT date FROM jours_feries WHERE annee IN (?, ?, ?)',
            annees_apercu).fetchall()]

        solidarites = [r['date'] for r in conn.execute(
            'SELECT date FROM jours_feries WHERE solidarite = 1 AND annee IN (?, ?, ?)',
            annees_apercu).fetchall()]

        # Direction : un quota par année civile et des jours déjà comptés au
        # calendrier forfait, que l'aperçu doit connaître pour annoncer le
        # même solde que l'alerte faite à l'envoi (recup._projection_conge).
        projection_forfait = None
        if profil == 'directeur':
            try:
                projection_forfait = donnees_projection_forfait(conn, user_id, annees_apercu)
            except Exception:
                logger.warning("Aperçu des soldes forfait indisponible pour %s", user_id, exc_info=True)
    finally:
        conn.close()

    solde_cp = (user['cp_a_prendre'] - user['cp_pris']) if user else 0
    solde_cc = user['cc_solde'] if user else 0
    cp_quota = user['cp_a_prendre'] if user else 0
    cp_pris = user['cp_pris'] if user else 0
    cc_quota = user['cc_solde'] if user else 0
    cc_pris = 0

    solde_recup = 0
    libelle_base_cp = libelle_base_cc = 'Quota'
    if profil == 'directeur':
        compteur_forfait = {
            'nom': 'Repos forfait jour', 'valeur': 'Indisponible', 'detail': '',
            'ton': 'neutre', 'lien': url_for('forfait_bp.dashboard_forfait_jour', annee=annee),
            'libelle_lien': 'Voir le suivi forfait jour',
        }
        # En forfait jours, les congés sont suivis via presence_forfait_jour :
        # les colonnes cp_a_prendre/cp_pris/cc_solde ne reflètent pas ce suivi.
        try:
            stats_forfait = calculer_stats_forfait_jour(user_id, annee)
            soldes = stats_forfait.get('soldes', {})
            config = stats_forfait.get('config', {})
            solde_cp = soldes.get('conges_payes_restants', solde_cp)
            solde_cc = soldes.get('conges_conv_restants', solde_cc)
            cp_quota = config.get('base_conges_payes', cp_quota)
            if config.get('conges_payes_corriges'):
                libelle_base_cp = 'Base corrigée'
            elif config.get('conges_payes_initial') is not None:
                libelle_base_cp = 'Départ'
            cp_pris = stats_forfait.get('conge_paye', cp_pris)
            cc_quota = config.get('base_conges_conv', cc_quota)
            if config.get('conges_conv_corriges'):
                libelle_base_cc = 'Base corrigée'
            elif config.get('conges_conv_initial') is not None:
                libelle_base_cc = 'Départ'
            cc_pris = stats_forfait.get('conge_conv', cc_pris)
            repos_restants = soldes['repos_forfait_restants']
            repos_quota = _fr_num(config['jours_repos_forfait'])
            repos_poses = _fr_num(stats_forfait['repos_forfait'])
            compteur_forfait.update(
                valeur=f"{_fr_num(repos_restants)} j",
                detail=f"Quota {repos_quota} · posés {repos_poses}",
                ton='vert' if repos_restants >= 0 else 'orange',
            )
        except Exception:
            logger.warning("Compteurs forfait indisponibles pour %s", user_id, exc_info=True)

    else:
        try:
            solde_recup = calculer_solde_recup(user_id)
        except Exception:
            logger.warning("Solde de récupération illisible pour %s", user_id, exc_info=True)

    if profil == 'directeur':
        detail_cp = f"{libelle_base_cp} {_fr_num(cp_quota)} · posés {_fr_num(cp_pris)}"
        detail_cc = f"{libelle_base_cc} {_fr_num(cc_quota)} · posés {_fr_num(cc_pris)}"
    else:
        detail_cp = (f"Acquis {_fr_num(cp_quota)} · pris {_fr_num(cp_pris)}"
                     if user else '')
        detail_cc = 'Solde à planifier avec votre responsable'

    compteurs = [
        {'nom': 'Congés payés', 'valeur': f"{_fr_num(solde_cp)} j",
         'detail': detail_cp,
         'ton': 'vert' if solde_cp >= 0 else 'orange'},
        {'nom': 'Congés conventionnels', 'valeur': f"{_fr_num(solde_cc)} j",
         'detail': detail_cc,
         'ton': 'orange' if solde_cc >= 5 else 'neutre'},
    ]
    if profil == 'directeur':
        compteurs.append(compteur_forfait)
    else:
        compteurs.append({
            'nom': 'Récupérations', 'valeur': f"{_fr_num(round(solde_recup, 1))} h",
            'detail': 'Heures acquises, nettes des heures déjà payées',
            'ton': 'orange' if solde_recup >= 7 else 'neutre',
        })

    demandes = []
    for c in conges:
        libelle, ton = _STATUTS.get(c['statut'], (c['statut'], 'clos'))
        demandes.append({
            'type': c['type_conge'] or 'Congé',
            'periode': _periode(c['date_debut'], c['date_fin']),
            'quantite': f"{_fr_num(c['nb_jours'])} j",
            'statut': libelle, 'ton': ton,
            'depot': _fr_date(c['date_demande']),
            'motif_refus': c['motif_refus'],
            'lien': url_for('recup_bp.mes_demandes_conges'),
            'tri': str(c['date_demande'] or ''),
        })
    for r in recups:
        libelle, ton = _STATUTS.get(r['statut'], (r['statut'], 'clos'))
        quantite = (f"{_fr_num(r['nb_heures'])} h" if r['nb_heures']
                    else f"{_fr_num(r['nb_jours'])} j")
        demandes.append({
            'type': 'Récupération',
            'periode': _periode(r['date_debut'], r['date_fin']),
            'quantite': quantite,
            'statut': libelle, 'ton': ton,
            'depot': _fr_date(r['date_demande']),
            'motif_refus': r['motif_refus'],
            'lien': url_for('recup_bp.mes_demandes_recup'),
            'tri': str(r['date_demande'] or ''),
        })
    demandes.sort(key=lambda d: d['tri'], reverse=True)

    # Types proposés au dépôt : ceux de la page « Demander un congé », plus la
    # récupération quand le profil y a droit (la direction est au forfait jour).
    conges_en_ligne = get_option_bool('demandes_conges_en_ligne')
    types = ([{'nom': t, 'mode': 'conge'} for t in _types_conge_pour(profil)]
             if conges_en_ligne else [])
    if profil != 'directeur':
        types.append({'nom': 'Récupération', 'mode': 'recup'})

    # Données de l'aperçu « solde projeté » (voir mon_espace.html). Si les
    # soldes forfait sont illisibles, l'aperçu n'affiche que le nombre de jours.
    if profil == 'directeur':
        projection = {'par_annee': True, 'soldes': {}, 'deja': {}}
        projection.update(projection_forfait or {})
    else:
        projection = {'par_annee': False, 'deja': {},
                      'soldes': {'Congé payé': solde_cp, 'Congé conventionnel': solde_cc}}
    projection['annees'] = [str(a) for a in annees_apercu]

    return render_template(
        'mon_espace.html',
        compteurs=compteurs,
        demandes=demandes[:12],
        nb_attente=sum(1 for d in demandes if d['ton'] == 'attente'),
        types_demande=types,
        demandes_conges_en_ligne=conges_en_ligne,
        solde_recup=round(solde_recup, 1),
        feries=feries,
        solidarites=solidarites,
        projection=projection,
        aujourdhui=aujourd_hui().isoformat(),
    )


@accueil_bp.route('/api/accueil/flux-fragment')
@login_required
def api_flux_fragment():
    """Fragment HTML du fil d'actions (rafraîchissement sans rechargement)."""
    profil = session.get('profil')
    user_id = session.get('user_id')
    if not interface_flux.interface_active(profil, user_id):
        return jsonify({'error': 'Accès non autorisé'}), 403
    secteur_id = _secteur_de(user_id) if profil == 'responsable' else None
    conn = get_db()
    try:
        actions = _fil_du_profil(conn, profil, user_id, secteur_id)
    finally:
        conn.close()
    return render_template('_flux_actions.html', actions=separer_actions(actions))


@accueil_bp.route('/api/accueil/preparation-paie', methods=['POST'])
@login_required
def api_preparation_paie():
    """Marque comme signalés les cas particuliers de paie d'un mois.

    Déclaratif : le geste attendu — prévenir la comptabilité — se fait hors de
    l'application, qui ne peut donc que prendre acte. La marque est posée au
    nom de la personne qui clique, chacune ne répondant que de son périmètre.

    Réservé aux profils qui reçoivent le rappel. Un mois autre que le mois
    courant ou le précédent est refusé : rien ne justifie de marquer d'avance
    ou de rouvrir un exercice ancien.
    """
    from dashboard_actions import cle_preparation_paie

    profil = session.get('profil')
    user_id = session.get('user_id')
    if profil not in ('directeur', 'responsable'):
        return jsonify({'error': 'Accès non autorisé'}), 403

    donnees = request.get_json(silent=True) or {}
    mois, annee = donnees.get('mois'), donnees.get('annee')
    if not isinstance(mois, int) or not isinstance(annee, int):
        return jsonify({'error': 'Mois ou année manquant'}), 400

    today = aujourd_hui()
    precedent = (today.month - 1 or 12,
                 today.year if today.month > 1 else today.year - 1)
    if (mois, annee) not in ((today.month, today.year), precedent):
        return jsonify({'error': 'Mois hors de la période courante'}), 400

    save_setting(cle_preparation_paie(mois, annee, user_id), '1')
    return jsonify({'ok': True})


@accueil_bp.route('/api/interface/basculer', methods=['POST'])
@login_required
def api_basculer():
    """Bascule l'utilisateur entre l'interface sans menu et le menu historique.

    Le choix est personnel : il ne change rien pour les autres utilisateurs, et
    ne peut pas donner accès à l'interface sans menu à qui n'y a pas droit.
    """
    profil = session.get('profil')
    user_id = session.get('user_id')
    if not navigation.est_eligible(profil, user_id):
        return jsonify({'error': 'Accès non autorisé'}), 403
    data = request.get_json(silent=True) or {}
    actif = bool(data.get('actif'))
    interface_flux.definir_preference_utilisateur(user_id, actif)
    # L'option du centre prime : si elle est décochée, la préférence est bien
    # enregistrée mais l'accueil sans menu reste fermé. On renvoie alors vers le
    # tableau de bord plutôt que vers une page qui redirigerait aussitôt.
    vers_le_flux = actif and interface_flux.interface_active(profil, user_id)
    cible = (url_for('accueil_bp.accueil') if vers_le_flux
             else url_for('dashboard_bp.dashboard'))
    return jsonify({'success': True, 'actif': vers_le_flux, 'redirect': cible})
