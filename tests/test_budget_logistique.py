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


def test_classe_8_plan_et_perimetre(db, secteurs, admin_client):
    sid, log, autre = secteurs
    conn = db
    conn.executemany("INSERT INTO plan_comptable_general (compte_num, libelle) VALUES (?, ?)", [
        ('861000', 'Mise à disposition fictive'), ('871000', 'Prestation fictive'),
        ('890000', 'Bilan fictif'),
    ])
    conn.commit()

    def disponibles(secteur):
        r = admin_client.get('/api/budget-previsionnel/comptes-disponibles', query_string={'secteur_id': secteur})
        return {c['compte_num'] for c in r.get_json()['comptes']}

    assert disponibles(log) & {'861000', '871000', '890000'} == {'861000', '871000'}
    assert not disponibles(sid) & {'861000', '871000'}
    for secteur, compte in [(autre, '861000'), (log, '862999'), (log, '890000')]:
        assert admin_client.post('/api/budget-previsionnel/ajouter-compte', json={
            'secteur_id': secteur, 'annee': 2027, 'type_budget': 'initial', 'compte_num': compte,
        }).status_code == 400
    assert not conn.execute('SELECT 1 FROM budget_prev_saisies').fetchone()


def test_classe_8_budget_taux_pdf_et_gel(db, secteurs, admin_client, sample_users):
    from budget_suivi import figer, suivi, verifier_initial
    from tests.test_budget_pdf_initial import montants

    sid, log, autre = secteurs
    db.executemany("INSERT INTO plan_comptable_general (compte_num, libelle) VALUES (?, ?)", [
        ('861000', 'Mise à disposition fictive'), ('871000', 'Prestation fictive'),
    ])
    for s, compte, valeur in [(sid, '606100', 100000), (sid, '706100', 140000),
                              (log, '606100', 25000), (log, '706100', 30000),
                              (autre, '606100', 0)]:
        saisie(db, s, compte, valeur)
    db.commit()
    assert lire(admin_client, sid)['logistique']['taux_pct'] == 20
    scope = {'secteur_id': log, 'annee': 2027, 'type_budget': 'initial'}
    for compte in ('861000', '871000'):
        assert admin_client.post('/api/budget-previsionnel/ajouter-compte',
                                 json={**scope, 'compte_num': compte}).status_code == 200
    etat = lire(admin_client, log)
    nature = {r['compte_num']: r['nature'] for r in etat['rows']}
    assert (nature['861000'], nature['871000']) == ('charges', 'produits')
    assert lire(admin_client, sid)['logistique'] == {'etat': 'logistique_incomplete'}
    assert admin_client.post('/api/budget-previsionnel/save-lines', json={
        **scope, 'reference_budget': etat['reference_budget'],
        'lignes': [{'compte_num': compte, 'valeur_def': 25000} for compte in ('861000', '871000')],
    }).status_code == 200
    log_totaux = lire(admin_client, log)['totaux']
    assert (log_totaux['charges_def'], log_totaux['produits_def'], log_totaux['resultat_def']) == (50000, 55000, 5000)
    assert lire(admin_client, sid)['logistique']['charge'] == 33333.33
    assert lire(admin_client, sid, global_mode=True)['totaux']['resultat_def'] == 45000
    for global_mode in (0, 1):
        pdf = admin_client.get('/api/budget-previsionnel/export-pdf',
                               query_string={**scope, 'global': global_mode})
        assert pdf.status_code == 200
        valeur_budget = -1 if global_mode else -2
        assert montants(pdf.data, '861000')[valeur_budget] == '25000.00'
        assert montants(pdf.data, '871000')[valeur_budget] == '25000.00'
    controle = verifier_initial(db, 2027)
    assert not controle['blocages']
    figer(db, 2027, controle['empreinte'], sample_users['directeur_id'], 'Recette fictive', True)
    db.commit()
    assert suivi(db, 2027, log)['initial'] == '5000.00'


def test_renommer_logistique_conserve_comptes_enregistres(db, secteurs, admin_client):
    from tests.test_budget_pdf_initial import montants

    sid, log, _ = secteurs
    db.executemany("INSERT INTO plan_comptable_general (compte_num, libelle) VALUES (?, ?)", [
        ('861000', 'Emploi fictif'), ('871000', 'Contribution fictive'),
        ('862000', 'Autre emploi fictif'),
    ])
    for compte in ('861000', '871000'):
        saisie(db, log, compte, 25000)
    saisie(db, sid, '606100', 100000)
    db.commit()

    avant = lire(admin_client, log)
    global_avant = lire(admin_client, sid, global_mode=True)
    db.execute("UPDATE secteurs SET nom='Fonctions support' WHERE id=?", (log,))
    db.commit()

    apres = lire(admin_client, log)
    assert apres['rows'] == avant['rows']
    assert apres['totaux'] == avant['totaux']
    assert apres['logistique'] == {'etat': 'secteur_absent'}
    assert lire(admin_client, sid, global_mode=True)['totaux'] == global_avant['totaux']
    for global_mode in (0, 1):
        pdf = admin_client.get('/api/budget-previsionnel/export-pdf', query_string={
            'secteur_id': log, 'annee': 2027, 'type_budget': 'initial', 'global': global_mode,
        })
        assert pdf.status_code == 200
        valeur_budget = -1 if global_mode else -2
        for compte in ('861000', '871000'):
            assert montants(pdf.data, compte)[valeur_budget] == '25000.00'
    options = admin_client.get('/api/budget-previsionnel/comptes-disponibles',
                               query_string={'secteur_id': log}).get_json()['comptes']
    assert not any(c['compte_num'].startswith(('86', '87')) for c in options)
    assert admin_client.post('/api/budget-previsionnel/ajouter-compte', json={
        'secteur_id': log, 'annee': 2027, 'type_budget': 'initial', 'compte_num': '862000',
    }).status_code == 400


def texte_pdf(response):
    import io
    import pdfplumber

    assert response.status_code == 200
    with pdfplumber.open(io.BytesIO(response.data)) as pdf:
        return '\n'.join(page.extract_text() for page in pdf.pages)


@pytest.mark.parametrize('typ', ['initial', 'actualise', 'alternatif'])
def test_trois_pdf_secteur_ecran_et_global_inchanges(db, secteurs, admin_client, typ):
    from tests.test_budget_pdf_initial import montants

    sid, log, autre = secteurs
    source = 'initial' if typ == 'alternatif' else typ
    for s, compte, valeur in [(sid, '606100', 90000), (sid, '622100', 10000),
                              (sid, '706100', 140000), (log, '606100', 25000),
                              (log, '861000', 25000), (log, '871000', 25000),
                              (autre, '606100', 0)]:
        saisie(db, s, compte, valeur, typ=source)
    # Une colonne de référence non nulle reste inchangée.
    if typ == 'actualise':
        saisie(db, sid, '606100', 45000, typ='initial')
        saisie(db, sid, '706100', 55000, typ='initial')
    else:
        saisie(db, sid, '606100', 45000, annee=2026)
        saisie(db, sid, '706100', 55000, annee=2026)
    db.commit()
    if typ == 'alternatif':
        assert admin_client.post('/budget-previsionnel/creer-alternatif',
                                 data={'annee': 2027, 'secteur_id': sid}).status_code == 302
    avant = list(db.iterdump())
    data = lire(admin_client, sid, typ)
    assert data['logistique']['resultat'] == 6666.67
    assert data['logistique_hors_classe_8'] == {
        'etat': 'calcule', 'taux_pct': 20, 'charge': 20000, 'resultat': 20000,
    }
    assert data['totaux']['resultat_def'] == 40000
    global_data = lire(admin_client, sid, typ, global_mode=True)
    assert 'logistique' not in global_data and 'logistique_hors_classe_8' not in global_data
    url = '/api/budget-previsionnel/export-pdf'
    scope = {'annee': 2027, 'type_budget': typ, 'secteur_id': sid}
    pdf_sans = admin_client.get(url, query_string=scope)
    texte_sans = texte_pdf(pdf_sans)
    assert 'Charges indirectes de fonctionnement' not in texte_sans
    assert 'Résultat avec logistique' not in texte_sans
    assert '40000.00 €' in texte_sans
    assert montants(pdf_sans.data, 'TOTAL CHARGES')[-2] == '100000.00'
    assert montants(pdf_sans.data, 'Sous-total 62xxxx')[-2] == '10000.00'
    for mode, charge, resultat, taux in [
        ('avec_classe_8', 33333.33, 6666.67, '33.33 %'),
        ('hors_classe_8', 20000, 20000, '20.00 %'),
    ]:
        pdf = admin_client.get(url, query_string={**scope, 'logistique': mode})
        texte = texte_pdf(pdf)
        assert 'Charges indirectes' in texte and 'de fonctionnement' in texte
        assert 'Résultat avec logistique' not in texte
        assert f'{resultat:.2f} €' in texte and taux in texte
        assert montants(pdf.data, '62')[-2:] == [f'{charge:.2f}', f'+{charge:.2f}']
        assert montants(pdf.data, 'TOTAL CHARGES')[-2] == f'{100000 + charge:.2f}'
        assert montants(pdf.data, 'Sous-total 62xxxx')[-2] == f'{10000 + charge:.2f}'
        assert montants(pdf.data, 'TOTAL CHARGES')[:-2] == montants(pdf_sans.data, 'TOTAL CHARGES')[:-2]
        assert montants(pdf.data, 'TOTAL PRODUITS') == montants(pdf_sans.data, 'TOTAL PRODUITS')
    texte_global = texte_pdf(admin_client.get(url, query_string={**scope, 'global': 1}))
    assert 'Charges indirectes de fonctionnement' not in texte_global
    assert 'Résultat avec logistique' not in texte_global
    assert admin_client.get(url, query_string={**scope, 'global': 1, 'logistique': 'hors_classe_8'}).status_code == 400
    assert admin_client.get(url, query_string={**scope, 'logistique': 'invalide'}).status_code == 400
    assert lire(admin_client, sid, typ) == data
    assert list(db.iterdump()) == avant


@pytest.mark.parametrize('ordinaire,classe8,etat_avec,etat_hors', [
    (25000, None, 'logistique_incomplete', 'calcule'),
    (0, 25000, 'calcule', 'sans_charges'),
    (None, 25000, 'logistique_incomplete', 'logistique_incomplete'),
    (25000, 0, 'calcule', 'calcule'),
])
def test_variantes_independantes(db, secteurs, admin_client, ordinaire, classe8, etat_avec, etat_hors):
    sid, log, _ = secteurs
    saisie(db, sid, '606100', 100000)
    saisie(db, log, '606100', ordinaire)
    saisie(db, log, '861000', classe8)
    db.commit()
    data = lire(admin_client, sid)
    assert data['logistique']['etat'] == etat_avec
    assert data['logistique_hors_classe_8']['etat'] == etat_hors
    if etat_hors == 'calcule':
        assert data['logistique_hors_classe_8']['taux_pct'] == 20
    for mode, etat in [('avec_classe_8', etat_avec), ('hors_classe_8', etat_hors)]:
        texte = texte_pdf(admin_client.get('/api/budget-previsionnel/export-pdf',
                          query_string={'annee': 2027, 'secteur_id': sid, 'logistique': mode}))
        assert 'Résultat avec logistique' not in texte
        if etat == 'calcule':
            assert 'Charges indirectes' in texte and 'non intégrée' not in texte
        else:
            assert 'non intégrée' in texte and 'Charges indirectes' not in texte
            if etat == 'sans_charges':
                assert 'n’a pas de charges définitives' in texte
            elif etat == 'logistique_incomplete':
                assert 'à compléter' in texte


def test_pdf_logistique_responsable_perimetre_et_non_refacturation(app, db, secteurs, resp_client):
    from tests.test_budget_pdf_initial import montants

    sid, log, _ = secteurs
    saisie(db, sid, '606100', 100)
    saisie(db, log, '606100', 25)
    db.commit()
    url = '/api/budget-previsionnel/export-pdf'
    scope = {'secteur_id': log, 'annee': 2027, 'logistique': 'hors_classe_8'}
    set_option_bool('budget_previsionnel_responsable_autorise', False)
    assert resp_client.get(url, query_string=scope).status_code == 403
    set_option_bool('budget_previsionnel_responsable_autorise', True)
    pdf = resp_client.get(url, query_string=scope)
    assert montants(pdf.data, '62')[-2] == '20.00'
    assert resp_client.get(url, query_string={**scope, 'global': 1}).status_code == 403
    assert b'id="pdfLogistiqueModal"' in resp_client.get('/budget-previsionnel').data
    admin_client = app.test_client()
    admin_client.post('/login', data={'login': 'admin', 'password': 'Admin1234'})
    texte = texte_pdf(admin_client.get(url, query_string=scope))
    assert 'Non applicable au secteur Logistique lui-même' in texte
    assert 'Charges indirectes' not in texte
