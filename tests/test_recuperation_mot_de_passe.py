"""Contrôles du lien de récupération sur une base et une messagerie fictives."""
from html import unescape
import re
from urllib.parse import urlsplit, parse_qs

import pytest
from werkzeug.security import check_password_hash


LOGIN = 'salarie_test'
ANCIEN = 'sal123'
NOUVEAU = 'Nouveau!Pass'
BASE = 'https://centre.example.invalid'


@pytest.fixture
def boite(db, sample_users, monkeypatch):
    db.execute('UPDATE users SET email=? WHERE login=?', ('salarie@example.invalid', LOGIN))
    db.commit()
    messages = []
    monkeypatch.setattr('blueprints.auth.is_email_configured', lambda: True)
    monkeypatch.setattr('blueprints.auth.get_base_url', lambda: BASE)

    def envoi(destinataire, sujet, contenu, prenom):
        messages.append((destinataire, contenu))
        return True, 'ok'
    monkeypatch.setattr('blueprints.auth.envoyer_email', envoi)
    return messages


def compte(db):
    return tuple(db.execute('SELECT password, session_version, force_password_change FROM users WHERE login=?',
                            (LOGIN,)).fetchone())


def demander(client, boite, **kwargs):
    response = client.post('/mot-de-passe-oublie', data={'login': LOGIN}, **kwargs)
    assert response.status_code == 302
    assert boite[-1][0] == 'salarie@example.invalid'
    lien = unescape(re.search(r'href="([^"]+)"', boite[-1][1]).group(1))
    assert lien.startswith(BASE + '/reinitialiser-mot-de-passe?')
    assert ANCIEN not in lien
    return parse_qs(urlsplit(lien).query)['token'][0]


def confirmer(client, token, password=NOUVEAU, confirm=None, **kwargs):
    return client.post('/reinitialiser-mot-de-passe', data={
        'token': token, 'new_password': password,
        'password_confirm': password if confirm is None else confirm,
    }, **kwargs)


def test_demande_ne_change_ni_mot_de_passe_ni_session(client, app, db, boite):
    ancien = compte(db)
    autre_session = app.test_client()
    autre_session.post('/login', data={'login': LOGIN, 'password': ANCIEN})
    token = demander(client, boite, headers={'Host': 'non-fiable.example.invalid',
                                           'X-Forwarded-Host': 'non-fiable.example.invalid'})
    assert compte(db) == ancien
    assert autre_session.get('/changer_mot_de_passe').status_code == 200
    token2 = demander(client, boite)
    assert token != token2 and compte(db) == ancien

    for _ in range(2):  # un préchargement du lien par le lecteur mail n'utilise rien
        page = client.get('/reinitialiser-mot-de-passe', query_string={'token': token})
        assert page.status_code == 200
        assert 'name="token"' in page.get_data(as_text=True)
    assert compte(db) == ancien
    assert confirmer(client, token).status_code == 302
    assert check_password_hash(compte(db)[0], NOUVEAU)
    assert compte(db)[1] == ancien[1] + 1 and compte(db)[2] == 0
    assert autre_session.get('/changer_mot_de_passe').status_code == 302
    assert confirmer(client, token).status_code == 400
    assert confirmer(client, token2).status_code == 400
    with client.session_transaction() as session:
        assert 'user_id' not in session
    assert client.post('/login', data={'login': LOGIN, 'password': NOUVEAU}).status_code == 302


@pytest.mark.parametrize('changement', ['expiré', 'falsifié', 'désactivé', 'email', 'mot de passe'])
def test_lien_invalide_refuse(client, db, boite, monkeypatch, changement):
    token = demander(client, boite)
    if changement == 'expiré':
        monkeypatch.setattr('blueprints.auth.RESET_TOKEN_TTL', -1)
    elif changement == 'falsifié':
        token = 'invalide.' + token
    elif changement == 'désactivé':
        db.execute('UPDATE users SET actif=0 WHERE login=?', (LOGIN,))
        db.commit()
    elif changement == 'email':
        db.execute('UPDATE users SET email=? WHERE login=?', ('nouveau@example.invalid', LOGIN))
        db.commit()
    else:
        db.execute("UPDATE users SET password='hash-remplacé' WHERE login=?", (LOGIN,))
        db.commit()
    ancien = compte(db)
    assert client.get('/reinitialiser-mot-de-passe', query_string={'token': token}).status_code == 400
    assert confirmer(client, token).status_code == 400
    assert compte(db) == ancien


@pytest.mark.parametrize(('password', 'confirm'), [('faible', 'faible'), (NOUVEAU, 'Autre!Pass')])
def test_saisie_invalide_ne_consomme_pas_le_lien(client, db, boite, password, confirm):
    token = demander(client, boite)
    ancien = compte(db)
    assert confirmer(client, token, password, confirm).status_code == 400
    assert compte(db) == ancien
    assert confirmer(client, token).status_code == 302


@pytest.mark.parametrize('base', [None, 'http://centre.example.invalid', 'https://x@y.example.invalid',
                                  'https://centre.example.invalid?param=1'])
def test_adresse_publique_invalide_aucun_envoi(client, db, boite, monkeypatch, base):
    monkeypatch.setattr('blueprints.auth.get_base_url', lambda: base)
    ancien = compte(db)
    response = client.post('/mot-de-passe-oublie', data={'login': LOGIN},
                           headers={'Host': 'non-fiable.example.invalid'})
    assert 'pas disponible' in response.get_data(as_text=True)
    assert not boite
    assert compte(db) == ancien


def test_echec_smtp_reponse_indistincte_et_compte_inchange(client, db, boite, monkeypatch):
    ancien = compte(db)
    monkeypatch.setattr('blueprints.auth.envoyer_email', lambda *args: (False, 'SMTP fictif'))
    r = client.post('/mot-de-passe-oublie', data={'login': LOGIN}, follow_redirects=True)
    assert 'un lien de réinitialisation vous sera envoyé' in r.get_data(as_text=True)
    assert compte(db) == ancien


def test_confirmation_csrf_https_et_entetes(client, app, db, boite):
    token = demander(client, boite)
    ancien = compte(db)
    app.config['WTF_CSRF_ENABLED'] = True
    try:
        # Un lien et un mot de passe sans CSRF ne suffisent pas.
        r = confirmer(client, token, base_url='https://localhost')
        assert r.status_code == 302 and compte(db) == ancien
        page = client.get('/reinitialiser-mot-de-passe', query_string={'token': token},
                          base_url='https://localhost')
        assert page.status_code == 200
        assert page.headers['Referrer-Policy'] == 'strict-origin'
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
        r = client.post('/reinitialiser-mot-de-passe', data={
            'token': token, 'new_password': NOUVEAU, 'password_confirm': NOUVEAU, 'csrf_token': csrf,
        }, base_url='https://localhost', headers={'Referer': 'https://localhost/'})
        assert r.status_code == 302 and compte(db) != ancien
    finally:
        app.config['WTF_CSRF_ENABLED'] = False


def test_entetes_http_generaux(client, sample_users):
    for path in ('/login', '/inexistant', '/static/css/style.css'):
        response = client.get(path, base_url='https://localhost')
        assert response.headers['X-Content-Type-Options'] == 'nosniff'
        assert response.headers['X-Frame-Options'] == 'SAMEORIGIN'
        assert response.headers['Content-Security-Policy'] == "frame-ancestors 'self'"
        assert response.headers['Referrer-Policy'] == 'strict-origin'
        assert response.headers['Strict-Transport-Security'] == 'max-age=31536000'
    assert 'Strict-Transport-Security' not in client.get('/login', base_url='http://localhost').headers
