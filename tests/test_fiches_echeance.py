"""Rappel, passage par la fiche et issue sans signature depuis les vrais accueils."""
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

from app_options import set_option_bool
from fiches_echeance import EVENEMENT, MOTIFS
from tests.test_fiches_absences import _absence_mois
from tests.test_fiches_versions import client_role, fiche_complete, signer, validation


@pytest.fixture
def horloge(monkeypatch):
    jour = [date(2026, 9, 6)]
    for module in ('fiches_echeance', 'blueprints.validation', 'dashboard_actions'):
        monkeypatch.setattr(f'{module}.aujourd_hui', lambda: jour[0])
    return jour


def signaler(client, **champs):
    return client.post('/signaler_blocage_validation', data={
        'mois': 8, 'annee': 2026, 'motif': 'heures', **champs})


def test_delai_et_liens_essentiels(auth_client, sample_contrat, horloge):
    horloge[0] = date(2026, 9, 1)
    assert 'Vérifier et valider ma fiche' in auth_client.get('/dashboard').text
    horloge[0] = date(2026, 9, 5)
    assert auth_client.get('/dashboard').status_code == 200
    horloge[0] = date(2026, 9, 6)
    r = auth_client.get('/dashboard', follow_redirects=True)
    assert r.request.path == '/vue_mensuelle'
    assert r.request.args['mois'] == '8'
    assert 'Je ne peux pas valider' in r.text
    for route in ('/saisie_heures', '/demande_conge', '/planning_theorique'):
        assert f'href="{route}"' in r.text
        acces = auth_client.get(route, follow_redirects=True)
        assert acces.status_code == 200
        assert acces.request.path != '/vue_mensuelle'
    assert 'Je ne peux pas valider' in auth_client.get('/vue_calendrier?mois=8&annee=2026').text
    assert 'Je ne peux pas valider' not in auth_client.get('/vue_mensuelle?mois=9&annee=2026').text


@pytest.mark.parametrize('vivant,accueil', [(False, '/accueil'), (True, '/espace')])
def test_accueils_flux_et_espace(app, db, sample_users, sample_contrat,
                                  auth_client, horloge, vivant, accueil):
    from blueprints.delegations import save_benevoles_delegations
    with app.app_context():
        set_option_bool('espace_vivant_actif' if vivant else 'interface_sans_menu_active', True)
        save_benevoles_delegations([sample_users['salarie_id']], sample_users['directeur_id'])
    db.execute("UPDATE secteurs SET nom='Pilotage' WHERE id=?", (sample_users['secteur_id'],))
    db.commit()
    horloge[0] = date(2026, 9, 5)
    r = auth_client.get('/dashboard', follow_redirects=True)
    assert r.request.path == accueil
    assert 'Vérifier et valider ma fiche' in r.text
    horloge[0] = date(2026, 9, 6)
    assert auth_client.get('/dashboard', follow_redirects=True).request.path == '/vue_mensuelle'
    assert signaler(auth_client).status_code == 303
    assert auth_client.get('/dashboard', follow_redirects=True).request.path == accueil


def test_signalement_idempotent_et_suivi_equipe(app, db, sample_users, sample_contrat,
                                                auth_client, horloge):
    resp_client = client_role(app, sample_users, 'responsable')
    admin_client = client_role(app, sample_users, 'directeur')
    from werkzeug.security import generate_password_hash
    db.execute("INSERT INTO secteurs (nom) VALUES ('Autre équipe')")
    autre_secteur = db.execute("SELECT id FROM secteurs WHERE nom='Autre équipe'").fetchone()[0]
    db.execute("""INSERT INTO users (nom, prenom, profil, secteur_id, login, password)
                  VALUES ('Autre', 'Responsable', 'responsable', ?, 'autre_resp', ?)""",
               (autre_secteur, generate_password_hash('mdp-test')))
    db.commit()
    uid = sample_users['salarie_id']
    suivi = '/vue_ensemble_validation?mois=8&annee=2026'
    assert 'Suivre les fiches en retard de mon équipe' in resp_client.get('/dashboard_responsable').text
    avant = resp_client.get(suivi).text
    assert 'En retard côté salarié' in avant and 'Blocage signalé' not in avant

    assert signaler(auth_client, user_id=sample_users['responsable_id']).status_code == 303
    assert signaler(auth_client, motif='technique').status_code == 303
    assert auth_client.get('/dashboard').status_code == 200
    assert validation(uid) is None
    ids = db.execute('SELECT user_id, auteur_id FROM fiches_evenements WHERE evenement=?',
                     (EVENEMENT,)).fetchall()
    assert [tuple(row) for row in ids] == [(uid, uid)]
    assert MOTIFS['heures'] in resp_client.get(suivi).text
    assert MOTIFS['heures'] in admin_client.get(suivi).text
    autre = app.test_client()
    autre.post('/login', data={'login': 'autre_resp', 'password': 'mdp-test'})
    assert MOTIFS['heures'] not in autre.get(suivi, follow_redirects=True).text
    assert autre.get(f'/vue_mensuelle?user_id={uid}&mois=8&annee=2026').status_code == 302


def test_formulaire_refuse_motif_et_periode_et_profil(app, db, auth_client, sample_users,
                                                     sample_contrat, horloge):
    resp_client = client_role(app, sample_users, 'responsable')
    assert signaler(app.test_client()).status_code == 302
    assert signaler(resp_client).status_code == 403
    assert signaler(auth_client, motif='<script>persistent</script>').status_code == 303
    assert signaler(auth_client, mois=7).status_code == 303
    horloge[0] = date(2026, 9, 5)
    assert signaler(auth_client).status_code == 303
    assert db.execute('SELECT COUNT(*) FROM fiches_evenements WHERE evenement=?',
                      (EVENEMENT,)).fetchone()[0] == 0


def test_pas_de_blocage_sans_contrat_ni_en_absence(auth_client, db, sample_users, horloge):
    assert auth_client.get('/dashboard').status_code == 200
    uid = sample_users['salarie_id']
    db.execute("INSERT INTO contrats (user_id, type_contrat, date_debut) VALUES (?, 'CDI', '2026-09-01')", (uid,))
    db.commit()
    assert auth_client.get('/dashboard').status_code == 200
    db.execute("UPDATE contrats SET date_debut='2026-08-01' WHERE user_id=?", (uid,))
    db.execute("""INSERT INTO absences (user_id, motif, date_debut, date_fin, jours_ouvres, saisi_par)
                  VALUES (?, 'Congé', '2026-09-06', '2026-09-07', 1, 1)""", (uid,))
    db.commit()
    assert auth_client.get('/dashboard').status_code == 200
    horloge[0] = date(2026, 9, 8)
    assert auth_client.get('/dashboard').status_code == 302


def test_accueil_ne_reclame_pas_un_mois_entierement_absent(auth_client, db, sample_users,
                                                           sample_contrat, sample_planning,
                                                           horloge):
    uid = sample_users['salarie_id']
    _absence_mois(db, uid)
    assert auth_client.get('/dashboard').status_code == 200
    v = validation(uid)
    assert v['bloque'] and v['circuit_version'] == 3 and not v['validation_salarie']


def test_signature_met_fin_au_rappel_et_au_signalement(app, sample_users, auth_client, fiche_complete, horloge):
    resp_client = client_role(app, sample_users, 'responsable')
    assert signaler(auth_client).status_code == 303
    signer(auth_client, fiche_complete)
    assert validation(fiche_complete)['validation_salarie']
    assert auth_client.get('/dashboard').status_code == 200
    suivi = resp_client.get('/vue_ensemble_validation?mois=8&annee=2026').text
    assert 'En retard côté salarié' not in suivi and 'Blocage signalé' not in suivi


def test_passage_de_janvier_vise_decembre(auth_client, sample_contrat, horloge):
    horloge[0] = date(2027, 1, 6)
    r = auth_client.get('/dashboard')
    assert parse_qs(urlsplit(r.location).query) == {'mois': ['12'], 'annee': ['2026']}
