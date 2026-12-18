"""Indicateur logistique en pied du budget par secteur, sans écriture."""
import pytest

from app_options import set_option_bool


API = '/api/budget-previsionnel/donnees'


def saisie(db, secteur, compte, valeur, typ='initial', annee=2027):
    db.execute('''INSERT INTO budget_prev_saisies
        (type_budget, annee, secteur_id, compte_num, valeur_temp, valeur_def)
        VALUES (?, ?, ?, ?, 777, ?)''', (typ, annee, secteur, compte, valeur))


def lire(client, secteur, typ='initial', annee=2027, global_mode=False):
    r = client.get(API, query_string={'secteur_id': secteur, 'type_budget': typ,
                                    'annee': annee, 'global': int(global_mode)})
    assert r.status_code == 200
    return r.get_json()


@pytest.fixture
def secteurs(db, sample_users):
    sid = sample_users['secteur_id']
    log = db.execute("INSERT INTO secteurs (nom) VALUES (' logistique ')").lastrowid
    autre = db.execute("INSERT INTO secteurs (nom) VALUES ('Autre secteur fictif')").lastrowid
    db.commit()
    return sid, log, autre


def test_indicateur_sans_modifier_totaux_ou_saisies(db, secteurs, admin_client):
    sid, log, autre = secteurs
    for s, compte, valeur in [(sid, '606100', 100000), (sid, '706100', 145000),
                              (log, '606100', 30000), (log, '706100', None),
                              (autre, '606100', 20000)]:
        saisie(db, s, compte, valeur)
    # Ni une autre année ni l'actualisé n'alimente le taux de l'initial.
    saisie(db, log, '606100', 5000, annee=2028)
    saisie(db, log, '606100', 10000, typ='actualise')
    db.commit()

    def etat_saisies():
        return db.execute('SELECT * FROM budget_prev_saisies ORDER BY rowid').fetchall()

    avant = etat_saisies()
    sect = lire(admin_client, sid)
    assert sect['logistique'] == {'etat': 'calcule', 'taux_pct': 20, 'charge': 20000, 'resultat': 25000}
    assert sect['totaux']['resultat_def'] == 45000
    assert len(sect['rows']) == 2
    assert lire(admin_client, autre)['logistique']['charge'] == 4000
    assert lire(admin_client, log)['logistique'] == {'etat': 'secteur_logistique'}
    general = lire(admin_client, sid, global_mode=True)
    assert 'logistique' not in general
    assert general['totaux']['charges_def'] == 150000
    assert etat_saisies() == avant

    assert admin_client.post('/budget-previsionnel/creer-alternatif',
                             data={'annee': 2027, 'secteur_id': sid}).status_code == 302
    assert lire(admin_client, sid, 'alternatif')['logistique'] == sect['logistique']
    for s, compte, valeur in [(sid, '606100', 40000), (sid, '706100', 45000), (autre, '606100', 50000)]:
        saisie(db, s, compte, valeur, typ='actualise')
    db.commit()
    assert lire(admin_client, sid, 'actualise')['logistique'] == {
        'etat': 'calcule', 'taux_pct': 10, 'charge': 4000, 'resultat': 1000,
    }


@pytest.mark.parametrize('def_log,def_autre,etat', [
    (0, 100, 'sans_charges'),
    (None, 100, 'logistique_incomplete'),
    (-1, 100, 'logistique_negative'),
    (30, None, 'charges_incompletes'),
    (30, -130, 'total_non_positif'),
])
def test_sans_resultat_trompeur(db, secteurs, admin_client, def_log, def_autre, etat):
    sid, log, autre = secteurs
    for s, valeur in [(sid, 100), (log, def_log), (autre, def_autre)]:
        saisie(db, s, '606100', valeur)
    db.commit()
    assert lire(admin_client, sid)['logistique'] == {'etat': etat}


def test_absence_et_ambiguite_du_secteur(db, secteurs, admin_client):
    sid, log, _ = secteurs
    db.execute("UPDATE secteurs SET nom='Fonctions support' WHERE id=?", (log,))
    db.commit()
    assert lire(admin_client, sid)['logistique'] == {'etat': 'secteur_absent'}
    db.execute("INSERT INTO secteurs (nom) VALUES ('Logistique'), (' logistique')")
    db.commit()
    assert lire(admin_client, sid)['logistique'] == {'etat': 'secteur_ambigu'}


def test_resultat_inconnu_et_arrondi_au_centime(db, secteurs, admin_client):
    sid, log, autre = secteurs
    saisie(db, sid, '606100', 1)
    saisie(db, sid, '706100', None)
    saisie(db, log, '606100', 1)
    saisie(db, autre, '606100', 198)
    db.commit()
    assert lire(admin_client, sid)['logistique'] == {'etat': 'resultat_incomplet'}
    db.execute("UPDATE budget_prev_saisies SET valeur_def=10 WHERE secteur_id=? AND compte_num='706100'", (sid,))
    db.commit()
    assert lire(admin_client, sid)['logistique'] == {
        'etat': 'calcule', 'taux_pct': .5, 'charge': .01, 'resultat': 8.99,
    }


def test_indicateur_respecte_acces_responsable(app, db, secteurs, resp_client):
    sid, log, _ = secteurs
    saisie(db, sid, '606100', 100)
    saisie(db, log, '606100', 25)
    db.commit()
    params = {'annee': 2027, 'secteur_id': log}
    employe = app.test_client()
    employe.post('/login', data={'login': 'salarie_test', 'password': 'sal123'})
    assert employe.get(API, query_string=params).status_code == 403
    set_option_bool('budget_previsionnel_responsable_autorise', False)
    assert resp_client.get(API, query_string=params).status_code == 403
    set_option_bool('budget_previsionnel_responsable_autorise', True)
    assert lire(resp_client, log)['logistique'] == {
        'etat': 'calcule', 'taux_pct': 20, 'charge': 20, 'resultat': -120,
    }
    assert resp_client.get(API, query_string={**params, 'global': 1}).status_code == 403
    assert resp_client.get(API, query_string={**params, 'type_budget': 'alternatif'}).status_code == 403
