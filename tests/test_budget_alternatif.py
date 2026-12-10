"""Copie, isolation et migration du budget alternatif sur données synthétiques."""
from contextlib import closing
from importlib import import_module
import sqlite3

import pytest

from app_options import set_option_bool
from budget_alternatif import copier_alternatif
from budget_suivi import verifier_initial
from schema_budget_alternatif import TABLES_CONSTRUCTION, TABLES_PREVISIONNELLES
from tests.test_budget_initial_moteur import depense
from tests.test_budget_pdf_initial import lignes_pdf, montants


PAGE = '/budget-previsionnel'
API = '/api/budget-previsionnel'
CONSTRUCTION = '/api/budget-initial-detaille'
ANNEE = 2026


def _creer(client, annee=ANNEE, secteur_id=None):
    return client.post(PAGE + '/creer-alternatif', data={'annee': annee, 'secteur_id': secteur_id or ''})


def _lire(client, secteur_id, type_budget='alternatif', *, global_mode=False):
    scope = {'annee': ANNEE, 'secteur_id': secteur_id, 'type_budget': type_budget, 'global': int(global_mode)}
    resultat = client.get(API + '/donnees', query_string=scope)
    assert resultat.status_code == 200
    return resultat.get_json()


def _montant(etat, compte):
    return next(r['def'] for r in etat['rows'] if r['compte_num'] == compte)


def _saisies(db, secteur):
    db.executemany('''INSERT INTO budget_prev_saisies
        (type_budget, annee, secteur_id, compte_num, valeur_temp, valeur_def, commentaire)
        VALUES (?, ?, ?, ?, ?, ?, ?)''', [
        ('initial', ANNEE, secteur, '606100', 1200, 1200, 'Charge de travail'),
        ('initial', ANNEE, secteur, '706100', 0, 0, 'Zéro vérifié'),
        ('initial', ANNEE, secteur, '641100', None, None, 'À compléter'),
        ('initial', ANNEE - 1, secteur, '606100', 800, 800, 'Historique'),
        ('actualise', ANNEE, secteur, '606100', 999, 999, 'Atterrissage'),
    ])
    db.execute('''INSERT INTO budget_parametres (type_budget, annee, secteur_id, mois_arrete)
        VALUES ('initial', ?, ?, 0)''', (ANNEE, secteur))
    db.execute('''INSERT INTO budget_modes_comptes (type_budget, annee, secteur_id, compte_num, mode)
        VALUES ('initial', ?, ?, '645100', 'mensuel')''', (ANNEE, secteur))
    db.execute('''INSERT INTO budget_paie_simulations (type_budget, annee, secteur_id, compte_num, donnees)
        VALUES ('initial', ?, ?, '641100', ?)''', (ANNEE, secteur, '{"salaire_socle":23000}'))
    db.execute('''INSERT INTO budget_ps_simulations (type_budget, annee, secteur_id, compte_num, type_ps, donnees)
        VALUES ('initial', ?, ?, '706100', 'eaje', ?)''', (ANNEE, secteur, '{"taux_ps":7}'))
    db.execute('''INSERT INTO budget_fiches_travail (type_budget, annee, secteur_id, compte_num, donnees)
        VALUES ('initial', ?, ?, '645100', ?)''', (ANNEE, secteur, '{"methode":"manuel"}'))


def test_copie_annuelle_reprise_sans_ecrasement(db, sample_users, comptable_client):
    sid = sample_users['secteur_id']
    autre = db.execute("INSERT INTO secteurs (nom) VALUES ('Second secteur synthétique')").lastrowid
    _saisies(db, sid)
    db.execute('''INSERT INTO budget_prev_saisies (type_budget, annee, secteur_id, compte_num, valeur_def)
        VALUES ('initial', ?, ?, '606100', 300)''', (ANNEE, autre))
    db.commit()
    initial = _lire(comptable_client, sid, 'initial')
    assert _creer(comptable_client, secteur_id=sid).location.endswith('type_budget=alternatif')
    for table, colonnes in TABLES_PREVISIONNELLES.items():
        sql = f'SELECT {colonnes} FROM {table} WHERE type_budget=? AND annee=? ORDER BY secteur_id, {colonnes}'
        assert db.execute(sql, ('alternatif', ANNEE)).fetchall() == db.execute(sql, ('initial', ANNEE)).fetchall()
    copie = _lire(comptable_client, sid)
    assert copie['rows'] == initial['rows']
    assert _montant(_lire(comptable_client, sid, global_mode=True), '606100') == 1500
    assert _montant(_lire(comptable_client, autre), '606100') == 300

    r = comptable_client.post(API + '/save-lines', json={
        'annee': ANNEE, 'secteur_id': sid, 'type_budget': 'alternatif',
        'reference_budget': copie['reference_budget'],
        'lignes': [{'compte_num': '606100', 'valeur_def': 1850, 'valeur_temp': 1200,
                    'commentaire': 'Option CA'}],
    })
    assert r.status_code == 200
    assert _creer(comptable_client, secteur_id=sid).status_code == 302
    assert _montant(_lire(comptable_client, sid), '606100') == 1850
    assert _lire(comptable_client, sid, 'initial') == initial
    assert _montant(_lire(comptable_client, sid, 'actualise'), '606100') == 999
    assert not db.execute("SELECT 1 FROM budget_prev_saisies WHERE annee<>? AND type_budget='alternatif'",
                          (ANNEE,)).fetchone()

    for scope, attendu in [({'secteur_id': sid}, '1850.00'), ({'global': 1}, '2150.00')]:
        r = comptable_client.get(API + '/export-pdf', query_string={
            'annee': ANNEE, 'type_budget': 'alternatif', **scope,
        })
        assert r.status_code == 200
        assert f'budget_alternatif_{ANNEE}.pdf' in r.headers['Content-Disposition']
        assert any(f'Alternatif N\n{ANNEE}' in ligne for ligne in lignes_pdf(r.data))
        indice = -1 if 'global' in scope else -2
        assert montants(r.data, '606100')[indice] == attendu


def test_construction_et_figement_independants(db, sample_users, admin_client):
    sid = sample_users['secteur_id']
    scope = {'annee': ANNEE, 'type_budget': 'alternatif'}
    db.execute("INSERT INTO plan_comptable_general (compte_num, libelle) VALUES ('606100', 'Charge fictive')")
    db.commit()
    ligne = depense(secteurs={str(sid): '100'})
    assert admin_client.post(CONSTRUCTION + '/enregistrer', json={
        'annee': ANNEE, 'revision': 0, 'action': 'ligne', 'ligne': {'donnees': ligne},
    }).status_code == 200
    initial = admin_client.get(CONSTRUCTION, query_string={'annee': ANNEE}).get_json()
    assert admin_client.post(CONSTRUCTION + '/reporter', json={
        'annee': ANNEE, 'revision': initial['revision'], 'reference_report': initial['reference_report'],
    }).status_code == 200
    controle = verifier_initial(db, ANNEE)
    assert _creer(admin_client).status_code == 302
    for table, colonnes in TABLES_CONSTRUCTION.items():
        sql = f'SELECT {colonnes} FROM {table} WHERE type_budget=? AND annee=?'
        assert db.execute(sql, ('alternatif', ANNEE)).fetchall() == db.execute(sql, ('initial', ANNEE)).fetchall()
    page = admin_client.get('/budget-initial-detaille', query_string=scope).get_data(as_text=True)
    assert 'Budget alternatif détaillé' in page
    assert 'Vérifier et figer' not in page
    etat = admin_client.get(CONSTRUCTION, query_string=scope).get_json()
    assert admin_client.post(CONSTRUCTION + '/enregistrer', json={
        **scope, 'revision': etat['revision'], 'action': 'ligne',
        'ligne': {'id': etat['lignes'][0]['id'], 'donnees': {**ligne, 'annuel': '2450'}},
    }).status_code == 200
    etat = admin_client.get(CONSTRUCTION, query_string=scope).get_json()
    assert admin_client.post(CONSTRUCTION + '/reporter', json={
        **scope, 'revision': etat['revision'], 'reference_report': etat['reference_report'],
    }).get_json()['reportes'] == 1
    assert _montant(_lire(admin_client, sid), '606100') == 2450
    assert verifier_initial(db, ANNEE) == controle
    gel = {'annee': ANNEE, 'empreinte': controle['empreinte'], 'motif': 'Choix du CA', 'confirme': 'oui'}
    assert admin_client.get('/budget/gel', query_string=scope).status_code == 400
    assert admin_client.post('/budget/gel', data={**gel, **scope}).status_code == 400
    assert db.execute('SELECT COUNT(*) FROM budget_gels').fetchone()[0] == 0
    assert admin_client.post('/budget/gel', data=gel).status_code == 302
    assert db.execute('SELECT COUNT(*) FROM budget_gels').fetchone()[0] == 1
    assert _creer(admin_client).status_code == 302
    assert _montant(_lire(admin_client, sid), '606100') == 2450


def test_refus_hors_perimetre(db, sample_users, admin_client, request):
    sid = sample_users['secteur_id']
    scope = {'annee': ANNEE, 'type_budget': 'alternatif', 'secteur_id': sid, 'compte_num': '706100'}
    assert admin_client.get(API + '/donnees', query_string=scope).status_code == 404
    assert admin_client.post(API + '/ajouter-compte', json=scope).status_code == 409
    assert admin_client.post(API + '/ps-simulation', json=scope).status_code == 409
    assert _creer(admin_client, annee=2201).status_code == 400
    assert _creer(admin_client).status_code == 302
    set_option_bool('budget_previsionnel_responsable_autorise', True)
    resp_client = request.getfixturevalue('resp_client')
    assert _creer(resp_client).status_code == 403
    for endpoint in ('donnees', 'export-pdf', 'ps-simulation', 'fiche-travail'):
        assert resp_client.get(API + '/' + endpoint, query_string=scope).status_code == 403
    assert resp_client.get(API + '/donnees', query_string={**scope, 'type_budget': 'initial'}).status_code == 200
    assert db.execute("SELECT COUNT(*) FROM budget_prev_saisies WHERE type_budget='alternatif'").fetchone()[0] == 0


def test_simulations_et_recalcul_restent_dans_la_copie(db, sample_users, admin_client):
    sid = sample_users['secteur_id']
    scope = {'annee': ANNEE, 'type_budget': 'alternatif', 'secteur_id': sid}
    _saisies(db, sid)
    db.execute('''INSERT INTO budget_prev_saisies (type_budget, annee, secteur_id, compte_num, valeur_def)
        VALUES ('initial', ?, ?, '645100', 20)''', (ANNEE, sid))
    db.commit()
    initial = _lire(admin_client, sid, 'initial')
    assert _creer(admin_client).status_code == 302
    r = admin_client.get(API + '/paie-simulation', query_string=scope)
    assert r.get_json()['donnees'] == {'salaire_socle': 23000}
    r = admin_client.post(API + '/paie-simulation/abandonner', json={
        **scope, 'confirmer': True, 'reference_budget': r.get_json()['reference_budget'],
    })
    assert r.status_code == 200
    r = admin_client.post(API + '/ps-simulation', json={
        **scope, 'compte_num': '706100', 'donnees': {'taux_ps': 9},
    })
    assert r.status_code == 200
    assert admin_client.get(API + '/ps-simulation', query_string={
        **scope, 'compte_num': '706100',
    }).get_json()['donnees'] == {'taux_ps': 9}
    r = admin_client.get(API + '/fiche-travail', query_string={**scope, 'compte_num': '645100'})
    assert r.get_json()['donnees'] == {'methode': 'manuel'}
    r = admin_client.post(API + '/fiche-travail', json={
        **scope, 'compte_num': '645100', 'reference_budget': r.get_json()['reference_budget'],
        'donnees': {'methode': 'manuel', 'mois_prevus': {str(m): 5 for m in range(1, 13)}},
    })
    assert r.status_code == 200
    assert _montant(_lire(admin_client, sid), '645100') == 60
    assert _lire(admin_client, sid, 'initial') == initial


def test_copie_annulee_integralement_si_une_ecriture_echoue(db, sample_users, admin_client):
    _saisies(db, sample_users['secteur_id'])
    db.execute('''CREATE TRIGGER refus_copie_test BEFORE INSERT ON budget_fiches_travail
        WHEN NEW.type_budget='alternatif' BEGIN SELECT RAISE(ABORT, 'Erreur synthétique'); END''')
    db.commit()
    r = _creer(admin_client, secteur_id=sample_users['secteur_id'])
    assert r.status_code == 302
    assert 'type_budget=alternatif' not in r.location
    assert db.execute('SELECT COUNT(*) FROM budget_alternatifs').fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM budget_prev_saisies WHERE type_budget='alternatif'").fetchone()[0] == 0


def test_migration_0094_schema_ancien_preserve_les_lignes_et_les_cles():
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('CREATE TABLE users (id INTEGER PRIMARY KEY)')
        db.execute('CREATE TABLE secteurs (id INTEGER PRIMARY KEY)')
        db.execute('INSERT INTO secteurs VALUES (1)')
        for module in ('0029_module_budget_previsionnel', '0042_simulateur_ps_caf', '0045_simulateur_paie',
                       '0056_fiches_travail_budget', '0070_budget_reference_annuelle', '0077_budget_initial_detaille'):
            import_module('migrations.' + module).upgrade(db)
        _saisies(db, 1)
        db.execute('INSERT INTO budget_initial_hypotheses (annee, revision) VALUES (?, 4)', (ANNEE,))
        db.execute("INSERT INTO budget_initial_lignes (id, annee, donnees) VALUES ('ligne-fictive', ?, '{}')", (ANNEE,))
        db.execute('''INSERT INTO budget_initial_reports (annee, secteur_id, compte_num, montant)
            VALUES (?, 1, '606100', '1200.00')''', (ANNEE,))
        db.commit()
        avant = {table: db.execute(f'SELECT * FROM {table}').fetchall() for table in TABLES_PREVISIONNELLES}
        avec_type = {
            table: db.execute(f'SELECT {colonnes} FROM {table}').fetchall()
            for table, colonnes in TABLES_CONSTRUCTION.items()
        }
        migration = import_module('migrations.0094_budget_initial_alternatif')
        with db:
            migration.upgrade(db)
            migration.upgrade(db)
        for table, valeurs in avant.items():
            assert db.execute(f'SELECT * FROM {table}').fetchall() == valeurs
        for table, colonnes in TABLES_CONSTRUCTION.items():
            assert db.execute(f"SELECT {colonnes} FROM {table} WHERE type_budget='initial'").fetchall() == avec_type[table]
        with db:
            assert copier_alternatif(db, ANNEE)
            assert not copier_alternatif(db, ANNEE)
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute("UPDATE budget_prev_saisies SET type_budget='autre'")
