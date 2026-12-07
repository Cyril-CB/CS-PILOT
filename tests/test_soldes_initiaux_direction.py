"""Reprise des soldes du forfait jour à l'ouverture d'un compte direction."""
from datetime import date
from importlib import import_module
from io import BytesIO
import sqlite3

import pdfplumber
import pytest

from blueprints.recup import donnees_projection_forfait
from tests.conftest import _login
from utils import calculer_stats_forfait_jour


def _nouveau(**options):
    return {'nom': 'Test', 'prenom': 'Direction', 'login': 'direction_solde',
            'password': 'Test!2026', 'profil': 'directeur', **options}


def _soldes(db):
    return db.execute(
        'SELECT id, forfait_conges_annee, forfait_cp_initial, forfait_cc_initial, '
        'force_password_change, cp_a_prendre, cc_solde FROM users WHERE login = ?',
        ('direction_solde',)
    ).fetchone()


def test_creation_direction_reprend_les_soldes_sur_une_seule_annee(
    admin_client, app, db, sample_users, monkeypatch
):
    monkeypatch.setattr('blueprints.accueil.aujourd_hui', lambda: date(2026, 6, 1))
    response = admin_client.post('/creer_user', data=_nouveau(
        forfait_conges_annee='2026', forfait_cp_initial='4,5', forfait_cc_initial='0'))
    assert response.status_code == 302
    user_id, annee, cp, cc, force_password_change, *_ = _soldes(db)
    assert (annee, cp, cc, force_password_change) == (2026, 4.5, 0, 1)
    db.execute(
        'INSERT INTO presence_forfait_jour (user_id, date, type_journee) VALUES (?, ?, ?)',
        (user_id, '2026-06-02', 'conge_paye'),
    )
    db.execute('UPDATE users SET force_password_change = 0 WHERE id = ?', (user_id,))
    db.commit()

    stats = calculer_stats_forfait_jour(user_id, 2026, conn=db)
    assert stats['soldes']['conges_payes_restants'] == 3.5
    assert stats['soldes']['conges_conv_restants'] == 0
    assert stats['config']['jours_repos_forfait'] == calculer_stats_forfait_jour(
        sample_users['directeur_id'], 2026, conn=db
    )['config']['jours_repos_forfait']
    projection = donnees_projection_forfait(db, user_id, [2026, 2027])['soldes']
    assert projection['2026']['Congé payé'] == 3.5
    assert projection['2026']['Congé conventionnel'] == 0
    assert projection['2027']['Congé payé'] == 25
    assert projection['2027']['Congé conventionnel'] == 8

    nouveau_client = app.test_client()
    _login(nouveau_client, 'direction_solde', 'Test!2026')
    espace = nouveau_client.get('/mon-espace').get_data(as_text=True)
    assert 'Départ 4,5 · posés 1' in espace
    assert 'Départ 0 · posés 0' in espace
    tableau = nouveau_client.get('/dashboard_forfait_jour?annee=2026').get_data(as_text=True)
    assert '3,5 restants / 4,5' in tableau
    assert '0 restants / 0' in tableau

    rapport = nouveau_client.get('/rapport_forfait_jour_pdf/6/2026')
    assert rapport.status_code == 200
    with pdfplumber.open(BytesIO(rapport.data)) as pdf:
        texte = '\n'.join(page.extract_text() for page in pdf.pages)
    assert 'Congés payés pris 1 4.5 3.5' in texte
    assert 'Congés conv. pris 0 0 0.0' in texte


@pytest.mark.parametrize('parametres,attendu', [
    ({}, (None, None, None)),
    ({'forfait_cp_initial': '0'}, (2026, 0, None)),
    ({'forfait_cc_initial': '2.25'}, (2026, None, 2.25)),
])
def test_soldes_optionnels_et_independants(admin_client, db, monkeypatch, parametres, attendu):
    monkeypatch.setattr('blueprints.admin.aujourd_hui', lambda: date(2026, 6, 1))
    assert admin_client.post('/creer_user', data=_nouveau(**parametres)).status_code == 302
    assert tuple(_soldes(db))[1:4] == attendu


@pytest.mark.parametrize('parametres', [
    {'forfait_cp_initial': '-1'},
    {'forfait_cp_initial': 'nan'},
    {'forfait_cc_initial': 'inf'},
    {'forfait_cc_initial': 'abc'},
    {'forfait_cc_initial': '0.001'},
    {'forfait_cc_initial': '1', 'forfait_conges_annee': '9999'},
])
def test_saisie_invalide_ne_cree_pas_le_compte(admin_client, db, parametres):
    response = admin_client.post('/creer_user', data=_nouveau(**parametres))
    assert response.status_code == 200
    assert 'saisissez' in response.get_data(as_text=True).lower()
    assert _soldes(db) is None


def test_soldes_forfait_non_applicables_aux_autres_profils(admin_client, db):
    response = admin_client.post('/creer_user', data=_nouveau(
        profil='salarie', cp_a_prendre='7', cc_solde='2',
        forfait_conges_annee='2026', forfait_cp_initial='4', forfait_cc_initial='1'))
    assert response.status_code == 302
    assert tuple(_soldes(db))[1:] == (None, None, None, 1, 7, 2)


def test_seul_un_profil_autorise_peut_creer_les_soldes(resp_client, db):
    response = resp_client.post('/creer_user', data=_nouveau(forfait_cp_initial='4'))
    assert response.status_code == 302
    assert _soldes(db) is None


def test_migration_preserve_les_comptes_existants():
    migration = import_module('migrations.0090_soldes_initiaux_conges_direction')
    with sqlite3.connect(':memory:') as conn:
        conn.execute('CREATE TABLE users (id INTEGER, cp_a_prendre REAL, cc_solde REAL)')
        conn.execute('INSERT INTO users VALUES (1, 12, 3)')
        migration.upgrade(conn)
        migration.upgrade(conn)
        assert conn.execute(
            'SELECT * FROM users'
        ).fetchone() == (1, 12, 3, None, None, None)


def _modification(db, user_id, **options):
    user = db.execute('SELECT nom, prenom, login, profil FROM users WHERE id = ?', (user_id,)).fetchone()
    return {**dict(user), 'annee_forfait_corrigee': '2026', **options}


@pytest.fixture
def annee_2026(monkeypatch):
    for module in ('blueprints.admin', 'blueprints.accueil'):
        monkeypatch.setattr(f'{module}.aujourd_hui', lambda: date(2026, 6, 1))


def test_modifier_le_solde_restant_sans_rededuire_les_conges(
    comptable_client, db, sample_users, annee_2026
):
    user_id = sample_users['directeur_id']
    db.execute(
        'UPDATE users SET forfait_conges_annee = 2025, forfait_cp_initial = 6.5 WHERE id = ?',
        (user_id,),
    )
    db.execute(
        'INSERT INTO forfait_conges_corrections (user_id, annee, base_cc) VALUES (?, 2025, 6)',
        (user_id,),
    )
    db.executemany(
        'INSERT INTO presence_forfait_jour (user_id, date, type_journee) VALUES (?, ?, ?)',
        [(user_id, '2026-03-03', 'conge_paye'), (user_id, '2026-03-04', 'conge_conv')],
    )
    db.commit()

    url = f'/modifier_user/{user_id}'
    html = comptable_client.get(url).get_data(as_text=True)
    assert 'Soldes de congés (forfait jour) · 2026' in html
    assert '24 j</p>' in html and '7 j</p>' in html
    response = comptable_client.post(url, data=_modification(
        db, user_id, forfait_cp_corrige='3,5', forfait_cc_corrige='0'))
    assert response.status_code == 302
    assert donnees_projection_forfait(db, user_id, [2025, 2026, 2027])['soldes'] == {
        '2025': {'Congé payé': 6.5, 'Congé conventionnel': 6, 'Forfait jour': calculer_stats_forfait_jour(
            user_id, 2025, conn=db)['soldes']['repos_forfait_restants']},
        '2026': {'Congé payé': 3.5, 'Congé conventionnel': 0, 'Forfait jour': calculer_stats_forfait_jour(
            user_id, 2026, conn=db)['soldes']['repos_forfait_restants']},
        '2027': {'Congé payé': 25, 'Congé conventionnel': 8, 'Forfait jour': calculer_stats_forfait_jour(
            user_id, 2027, conn=db)['soldes']['repos_forfait_restants']},
    }
    assert db.execute('SELECT COUNT(*) FROM presence_forfait_jour WHERE user_id = ?', (user_id,)).fetchone()[0] == 2

    # L’édition d’un seul compteur conserve l’autre, et conserve aussi les congés futurs.
    assert comptable_client.post(url, data=_modification(db, user_id, forfait_cc_corrige='-1.25')).status_code == 302
    assert tuple(db.execute(
        'SELECT base_cp, base_cc FROM forfait_conges_corrections WHERE user_id = ? AND annee = 2026',
        (user_id,),
    ).fetchone()) == (4.5, -0.25)
    db.execute(
        "INSERT INTO presence_forfait_jour (user_id, date, type_journee) VALUES (?, '2026-06-02', 'conge_paye')",
        (user_id,),
    )
    db.commit()
    assert calculer_stats_forfait_jour(user_id, 2026, conn=db)['soldes']['conges_payes_restants'] == 2.5


@pytest.mark.parametrize('parametres', [
    {'forfait_cp_corrige': 'nan'},
    {'forfait_cp_corrige': '2.001'},
    {'forfait_cc_corrige': '1', 'annee_forfait_corrigee': '2025'},
])
def test_correction_invalide_ne_modifie_pas_le_compte(admin_client, db, sample_users, annee_2026, parametres):
    user_id = sample_users['directeur_id']
    response = admin_client.post(f'/modifier_user/{user_id}', data=_modification(db, user_id, **parametres))
    assert response.status_code == 200
    assert db.execute('SELECT COUNT(*) FROM forfait_conges_corrections').fetchone()[0] == 0


def test_correction_reservee_aux_comptes_direction_et_aux_profil_autorises(
    resp_client, app, db, sample_users, annee_2026
):
    directeur = sample_users['directeur_id']
    salarie = sample_users['salarie_id']
    assert resp_client.post(f'/modifier_user/{directeur}',
                            data=_modification(db, directeur, forfait_cp_corrige='4')).status_code == 302
    autre_client = app.test_client()
    _login(autre_client, 'admin', 'Admin1234')
    assert 'id="forfait_cp_corrige"' not in autre_client.get(f'/modifier_user/{salarie}').get_data(as_text=True)
    assert autre_client.post(f'/modifier_user/{salarie}', data=_modification(
        db, salarie, forfait_cp_corrige='5', cp_a_prendre='7')).status_code == 302
    assert db.execute('SELECT COUNT(*) FROM forfait_conges_corrections').fetchone()[0] == 0
    assert db.execute('SELECT cp_a_prendre FROM users WHERE id = ?', (salarie,)).fetchone()[0] == 7


def test_migration_corrections_ne_modifie_pas_les_soldes_historiques():
    migration = import_module('migrations.0091_correction_soldes_conges_direction')
    with sqlite3.connect(':memory:') as conn:
        conn.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, forfait_cp_initial REAL)')
        conn.execute('INSERT INTO users VALUES (1, 3.5)')
        migration.upgrade(conn)
        migration.upgrade(conn)
        assert conn.execute('SELECT * FROM users').fetchone() == (1, 3.5)
        assert conn.execute('SELECT COUNT(*) FROM forfait_conges_corrections').fetchone()[0] == 0


def test_la_correction_et_le_journal_sont_atomiques(admin_client, db, sample_users, annee_2026, monkeypatch):
    user_id = sample_users['directeur_id']

    def journal_indisponible(*args, **kwargs):
        raise RuntimeError('Journal indisponible dans la recette')

    monkeypatch.setattr('blueprints.admin.journaliser_action', journal_indisponible)
    response = admin_client.post(f'/modifier_user/{user_id}', data=_modification(
        db, user_id, prenom='Ne doit pas être enregistré', forfait_cp_corrige='3'))
    assert response.status_code == 200
    assert db.execute('SELECT COUNT(*) FROM forfait_conges_corrections').fetchone()[0] == 0
    assert db.execute('SELECT prenom FROM users WHERE id = ?', (user_id,)).fetchone()[0] != 'Ne doit pas être enregistré'
