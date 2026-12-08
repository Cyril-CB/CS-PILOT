"""Préférence de centre et verrou serveur du modèle dans l’assistant."""
from io import BytesIO
from uuid import uuid4

import pytest

from app_options import set_option_bool
from blueprints.api_keys import get_assistant_default_model
from utils import delete_setting, save_setting

MODELE = 'claude-haiku-5-5'
AUTRE = 'gpt-5.5'
REGLAGE = '/gestion_cles_api'


@pytest.fixture
def fournisseurs(app, db, sample_users):
    with app.app_context():
        save_setting('openai_api_key', 'openai-factice')
        save_setting('anthropic_api_key', 'anthropic-factice')
    db.execute("UPDATE secteurs SET nom='Pilotage' WHERE id=?", (sample_users['secteur_id'],))
    db.commit()


@pytest.fixture
def comptes(app, fournisseurs):
    connexions = {}
    for profil, login, mot_de_passe in (
        ('directeur', 'admin', 'Admin1234'),
        ('comptable', 'compta_test', 'compta123'),
        ('responsable', 'resp_test', 'resp123'),
        ('salarie', 'salarie_test', 'sal123'),
    ):
        client = app.test_client()
        client.post('/login', data={'login': login, 'password': mot_de_passe})
        connexions[profil] = client
    return connexions


def choisir(client, modele):
    return client.post(REGLAGE, data={'modele_assistant': modele})


def message(client, modele=None):
    data = {'message': 'Question synthétique', 'request_id': str(uuid4())}
    if modele is not None:
        data['model'] = modele
    return client.post('/api/assistant/message', json=data)


def test_admin_et_comptable_peuvent_modifier_le_reglage(app, comptes):
    admin_client = comptes['directeur']
    comptable_client = comptes['comptable']
    auth_client = comptes['salarie']
    resp_client = comptes['responsable']
    assert choisir(comptable_client, MODELE).status_code == 302
    assert get_assistant_default_model() == MODELE
    for client in (auth_client, resp_client, app.test_client()):
        response = choisir(client, AUTRE)
        assert response.status_code == 302
        assert response.location != REGLAGE
        assert get_assistant_default_model() == MODELE

    for modele_invalide in ('qwen/qwen3.8-27b', 'inconnu', [AUTRE, MODELE]):
        assert choisir(admin_client, modele_invalide).status_code == 302
        assert get_assistant_default_model() == MODELE
    assert choisir(admin_client, AUTRE).status_code == 302
    assert get_assistant_default_model() == AUTRE
    assert choisir(comptable_client, '').status_code == 302
    assert get_assistant_default_model() is None


def test_modele_impose_a_tous_les_profils(app, comptes, monkeypatch):
    admin_client = comptes['directeur']
    assert choisir(admin_client, MODELE).status_code == 302
    appels = []
    def simuler(message, model, request_id, document_id=None):
        appels.append(model)
        return {'model': model}
    monkeypatch.setattr('blueprints.assistant.repondre', simuler)
    with app.app_context():
        set_option_bool('espace_vivant_actif', True)

    for client in comptes.values():
        for url in ('/assistant', '/espace'):
            html = client.get(url).get_data(as_text=True)
            assert 'data-ia-disponible="1"' in html
            assert not any(champ in html for champ in ('assistantModele', 'assistantDocumentModele', 'evModele'))
            assert MODELE not in html and AUTRE not in html

        assert message(client).json == {'model': MODELE}
        assert message(client, AUTRE).json == {'model': MODELE}
        assert appels[-1] == MODELE

    assert choisir(admin_client, '').status_code == 302
    for client in comptes.values():
        assert message(client).json == {'model': AUTRE}
        assert message(client, MODELE).json == {'model': AUTRE}

    delete_setting('openai_api_key')
    assert message(admin_client).json == {'model': 'claude-sonnet-5-5'}


def test_modele_impose_aux_deux_actions_pdf(comptes, monkeypatch):
    admin_client = comptes['directeur']
    assert choisir(admin_client, MODELE).status_code == 302
    monkeypatch.setattr('assistant_reception.recevoir', lambda fichier, commentaire, model: {'model': model})
    monkeypatch.setattr('assistant_reception.analyser_document',
                        lambda identifiant, model, *args: {'model': model})
    for client in comptes.values():
        for extra, attendu in [({}, MODELE), ({'model': AUTRE}, MODELE), ({'model': ''}, '')]:
            response = client.post('/api/assistant/documents', data={
                'fichier': (BytesIO(b'PDF de test'), 'test.pdf'), **extra,
            })
            assert response.status_code == 200 and response.json == {'model': attendu}

        for extra in ({}, {'model': AUTRE}):
            response = client.post(f'/api/assistant/documents/{uuid4()}/analyser', json=extra)
            assert response.status_code == 200 and response.json == {'model': MODELE}

    assert choisir(admin_client, '').status_code == 302
    response = admin_client.post('/api/assistant/documents', data={
        'fichier': (BytesIO(b'PDF de test'), 'test.pdf'),
    })
    assert response.status_code == 200 and response.json == {'model': AUTRE}
    response = admin_client.post(f'/api/assistant/documents/{uuid4()}/analyser', json={'model': MODELE})
    assert response.status_code == 200 and response.json == {'model': AUTRE}


def test_cle_retiree_maintient_le_verrou(app, comptes, monkeypatch):
    assert choisir(comptes['directeur'], MODELE).status_code == 302
    with app.app_context():
        delete_setting('anthropic_api_key')
    def appel_interdit(*args, **kwargs):
        pytest.fail('Aucun fournisseur ne doit être appelé')
    monkeypatch.setattr('assistant_fournisseurs.requests.post', appel_interdit)

    for client in comptes.values():
        assert 'Le modèle défini dans les réglages du centre est indisponible.' in client.get('/assistant').get_data(as_text=True)
        response = message(client, AUTRE)
        assert response.status_code == 409
        assert 'clé API' in response.json['error']
        response = client.post(f'/api/assistant/documents/{uuid4()}/analyser', json={'model': AUTRE})
        assert response.status_code == 409
        assert 'clé API' in response.json['error']
    assert get_assistant_default_model() == MODELE

    monkeypatch.setattr('assistant_reception.recevoir', lambda fichier, commentaire, model: {'model': model})
    response = comptes['directeur'].post('/api/assistant/documents', data={
        'fichier': (BytesIO(b'PDF de test'), 'test.pdf'),
    })
    assert response.status_code == 200 and response.json == {'model': ''}
