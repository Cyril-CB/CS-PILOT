"""Parcours intégrés du suivi connecté, sur des données fictives."""
import io
import json
from decimal import Decimal

import pdfplumber
import pytest
from reportlab.pdfgen import canvas

from blueprints.budget import _compute_ps_eaje
from budget_suivi import SuiviRefuse, historiques, reference_suivi, suivi
from budget_suivi_mensuel import preparer_arrete
from tests.conftest import _login
from tests.test_budget_initial_routes import ligne_secteur, sauver
from tests.test_budget_suivi import budget, geler, saisie


ANNEE = 2026
DIRECT = '/budget/suivi'
MENSUEL = '/budget/suivi/mensuel'
CRECHES = '/budget/suivi/creches'


def creer_subvention(db, nom, assignee=None):
    subvention = db.execute("""INSERT INTO subventions (nom,groupe,annee_action,montant_demande,assignee_1_id)
        VALUES (?,'en_cours','2026',5000,?)""", (nom, assignee)).lastrowid
    db.commit()
    return subvention


def relier(client, db, subvention, initial, **options):
    return client.post(f'/subventions/{subvention}/budget', data={
        'action': 'rattacher', 'annee': ANNEE, 'revision': reference_suivi(db, ANNEE)['revision'],
        'initial_id': initial, **options,
    })


def modifier(client, subvention, field, value):
    return client.post(f'/api/subventions/{subvention}/modifier', json={'field': field, 'value': value})


def test_la_decision_subvention_remplace_une_part_figee_et_garde_une_seule_source(
        app, admin_client, sample_users, budget, db):
    db.execute("UPDATE budget_prev_saisies SET valeur_def=10000 WHERE compte_num='706100'")
    db.commit()
    gel = geler(db)
    dossier = creer_subvention(db, 'Dossier associatif confidentiel', sample_users['responsable_id'])
    autre = creer_subvention(db, 'Second dossier')
    url = f'/subventions/{dossier}/budget'
    initial_id = f'{ANNEE}:{budget}:706100'
    assert url in admin_client.get('/subventions?annee=toutes').text
    assert '10000.00' in admin_client.get(url).text
    assert relier(admin_client, db, dossier, initial_id, part_initiale='5000').status_code == 302
    assert relier(admin_client, db, autre, initial_id, part_initiale='5001').status_code == 409
    assert relier(admin_client, db, autre, initial_id, part_initiale='5000').status_code == 302
    d = suivi(db, ANNEE)
    assert Decimal(d['impact']) == 0
    ident = d['details'][0]['id']
    assert d['details'][0]['etat'] == 'estime'
    assert d['details'][0]['prevu'] == '5000.00'

    assert modifier(admin_client, dossier, 'groupe', 'acceptee').status_code == 200
    assert suivi(db, ANNEE)['details'][0]['etat'] == 'a_completer'
    assert modifier(admin_client, dossier, 'montant_accorde', 4000).status_code == 200
    assert suivi(db, ANNEE)['impact'] == '-1000.00'
    responsable = app.test_client()
    _login(responsable, 'resp_test', 'resp123')
    assert responsable.get(url).status_code == 403
    assert 'Dossier associatif confidentiel' not in responsable.get(DIRECT, query_string={'annee': ANNEE}).text
    assert modifier(responsable, dossier, 'montant_accorde', 6000).status_code == 200
    d = suivi(db, ANNEE)
    assert (d['gel_id'], d['details'][0]['id'], d['impact']) == (gel, ident, '1000.00')
    assert modifier(admin_client, dossier, 'montant_accorde', 6000).status_code == 200
    assert suivi(db, ANNEE)['revision'] == d['revision']
    reponse = modifier(admin_client, dossier, 'montant_accorde', '-10')
    assert reponse.status_code == 409
    assert reponse.get_json()['error'] == 'Indiquez un montant accordé positif ou nul.'
    reponse = modifier(admin_client, dossier, 'montant_accorde', 'texte')
    assert reponse.status_code == 409
    assert reponse.get_json()['error'] == 'Montant invalide ou hors limites.'
    assert modifier(admin_client, dossier, 'groupe', 'refusee').status_code == 200
    d = suivi(db, ANNEE)
    assert d['impact'] == '-5000.00'
    assert admin_client.post(f'/api/subventions/{dossier}/supprimer').status_code == 409
    assert admin_client.post(url, data={'action': 'detacher', 'annee': ANNEE,
                                      'revision': d['revision'], 'confirme': 'oui'}).status_code == 302
    assert Decimal(suivi(db, ANNEE)['impact']) == 0
    assert admin_client.post(f'/api/subventions/{dossier}/supprimer').status_code == 200
    assert suivi(db, ANNEE)['details'][0]['annule']


def test_une_subvention_imprevue_sajoute_apres_decision_et_nechange_pas_de_gel(admin_client, budget, db):
    ancien = geler(db)
    sub = creer_subvention(db, 'Financement imprévu')
    assert relier(admin_client, db, sub, 'nouveau', secteur_id=budget, compte='606100').status_code == 409
    assert relier(admin_client, db, sub, 'nouveau', secteur_id=budget, compte='706100').status_code == 302
    assert modifier(admin_client, sub, 'montant_demande', 6500).status_code == 200
    assert Decimal(suivi(db, ANNEE)['impact']) == 0
    assert modifier(admin_client, sub, 'montant_accorde', 4500).status_code == 200
    assert modifier(admin_client, sub, 'groupe', 'acceptee').status_code == 200
    d = suivi(db, ANNEE)
    assert d['gel_id'] == ancien and d['impact'] == '4500.00'
    assert Decimal(d['details'][0]['prevu']) == 0


def test_erreur_du_suivi_subvention_annule_la_modification_sans_exposer_exception(
        admin_client, budget, db, monkeypatch):
    geler(db)
    dossier = creer_subvention(db, 'Financement fictif')
    assert relier(admin_client, db, dossier, f'{ANNEE}:{budget}:706100').status_code == 302
    revision = reference_suivi(db, ANNEE)['revision']

    def echec_du_suivi(*args):
        raise SuiviRefuse('Détail interne fictif')

    monkeypatch.setattr('blueprints.subventions.actualiser_subvention', echec_du_suivi)
    reponse = modifier(admin_client, dossier, 'montant_accorde', 4000)
    assert reponse.status_code == 409
    assert reponse.get_json() == {'ok': False, 'error': (
        'La modification a été annulée. Vérifiez le rattachement au suivi budgétaire.'
    )}
    assert db.execute('SELECT montant_accorde FROM subventions WHERE id=?', (dossier,)).fetchone()[0] == 0
    assert reference_suivi(db, ANNEE)['revision'] == revision


def pdf_fictif():
    flux = io.BytesIO()
    document = canvas.Canvas(flux)
    document.drawString(40, 700, 'Justificatif fictif du suivi')
    document.save()
    return flux.getvalue()


def test_pdf_justificatif_versionne_et_absent_du_suivi_responsable(app, budget, db, admin_client):
    geler(db)
    data = {'annee': ANNEE, 'revision': 0, 'action': 'ajuster', **saisie(budget)}
    invalide = admin_client.post(DIRECT, data={**data, 'pdf_justificatif': (io.BytesIO(b'invalide'), 'fichier.pdf')})
    assert invalide.status_code == 409
    assert not db.execute('SELECT id FROM budget_suivi_justificatifs').fetchone()
    contenu = pdf_fictif()
    assert admin_client.post(DIRECT, data={**data, 'pdf_justificatif': (io.BytesIO(contenu), 'fichier.pdf')}).status_code == 302
    d = suivi(db, ANNEE)['details'][0]
    lien = '/budget/justificatifs/' + d['justificatif_id']
    assert admin_client.get(lien).data == contenu
    assert admin_client.get(lien).headers['Cache-Control'] == 'private, no-store'
    assert lien in admin_client.get(DIRECT, query_string={'annee': ANNEE}).text
    assert admin_client.post(DIRECT, data={**data, 'revision': 1, 'element_id': d['id'], 'note': 'Révision justifiée'}).status_code == 302
    assert suivi(db, ANNEE)['details'][0]['justificatif_id'] == d['justificatif_id']
    assert admin_client.post(DIRECT, data={**data, 'pdf_justificatif': (io.BytesIO(contenu), 'doublon.pdf')}).status_code == 409
    assert db.execute('SELECT COUNT(*) FROM budget_suivi_justificatifs').fetchone()[0] == 1
    responsable = app.test_client()
    _login(responsable, 'resp_test', 'resp123')
    assert responsable.get(lien).status_code == 403
    assert lien not in responsable.get(DIRECT, query_string={'annee': ANNEE}).text


@pytest.fixture
def energie_saisonniere(admin_client, sample_users, budget, db):
    assert sauver(admin_client, ligne_secteur(sample_users, poids=['2', '2'] + ['1'] * 8 + ['0', '0'])).status_code == 200
    db.execute("INSERT INTO budget_prev_config_codes (secteur_id,code_analytique) VALUES (?,'PILOTE')", (budget,))
    db.commit()
    geler(db)
    ident = f'{ANNEE}:{budget}:606100'
    assert admin_client.post(MENSUEL, data={
        'annee': ANNEE, 'revision': 0, 'action': 'comptes', 'compte_suivi': ident,
    }).status_code == 302
    return ident


def cloture_data(db, mois, **options):
    ref = reference_suivi(db, ANNEE)
    return {'annee': ANNEE, 'revision': ref['revision'], 'action': 'arrete', 'mois': mois,
            'empreinte': preparer_arrete(db, ref, mois)['empreinte'], 'confirme': 'oui', **options}


def bi(db, mois, valeur, compte='606100', analytique='PILOTE'):
    db.execute("""INSERT INTO bilan_fec_donnees (compte_num,code_analytique,annee,mois,montant)
        VALUES (?,?,2026,?,?)""", (compte, analytique, mois, valeur))
    db.commit()


def test_arrete_factures_ventilation_et_historique_sans_double_impact(admin_client, db, budget, energie_saisonniere):
    ident = energie_saisonniere
    bi(db, 1, 180)
    facture = db.execute("INSERT INTO factures (date_facture,secteur_id,montant_ttc) VALUES ('2026-02-02',?,250)",
                         (budget,)).lastrowid
    db.execute("""INSERT INTO ecritures_comptables (facture_id,date_ecriture,compte,libelle,debit,code_analytique,statut)
        VALUES (?,'2026-02-02','606100','Énergie',250,'PILOTE','validee')""", (facture,))
    db.commit()
    apercu = admin_client.get(MENSUEL, query_string={'annee': ANNEE, 'mois_a_preparer': 1})
    assert apercu.status_code == 200 and '1000.00 €' in apercu.text
    assert admin_client.post(MENSUEL, data=cloture_data(db, 1)).status_code == 302
    d = suivi(db, ANNEE)
    assert d['impact'] == '20.00'
    assert d['details'][0]['montant'] == '1180.00'
    assert admin_client.post(DIRECT, data={'annee': ANNEE, 'action': 'ajuster',
                                          'revision': d['revision'], **saisie(budget, montant=50)}).status_code == 409
    assert '250.00 € à rapprocher' in admin_client.get(MENSUEL, query_string={'annee': ANNEE}).text
    archive_janvier = d['revision']
    assert admin_client.post(DIRECT, data={'annee': ANNEE, 'action': 'instantane', 'revision': archive_janvier}).status_code == 302
    archive = db.execute('SELECT id FROM budget_instantanes').fetchone()[0]
    pdf_url = f'/budget/instantanes/{archive}/detail.pdf'
    document = admin_client.get(pdf_url).data
    with pdfplumber.open(io.BytesIO(document)) as pdf:
        assert 'État mensuel' in ' '.join(p.extract_text() for p in pdf.pages)

    bi(db, 2, 250)
    ancien_form = cloture_data(db, 2)
    db.execute("UPDATE bilan_fec_donnees SET montant=260 WHERE mois=2")
    db.commit()
    assert admin_client.post(MENSUEL, data=ancien_form).status_code == 409
    assert suivi(db, ANNEE)['revision'] == archive_janvier
    assert admin_client.post(MENSUEL, data=cloture_data(db, 2, **{
        f'reste_{ident}': '830', f'explication_{ident}': 'Nouveau tarif confirmé',
    })).status_code == 302
    d = suivi(db, ANNEE)
    assert d['impact'] == '-70.00'
    assert len(d['details']) == 1
    assert d['details'][0]['mesures']['reel'] == '440.00'
    assert d['details'][0]['mesures']['restant'] == '830.00'
    assert d['details'][0]['note'] == 'Nouveau tarif confirmé'
    assert '250.00 € à rapprocher' not in admin_client.get(MENSUEL, query_string={'annee': ANNEE}).text
    bi(db, 3, 90)
    assert admin_client.post(MENSUEL, data=cloture_data(db, 3)).status_code == 302
    mars = suivi(db, ANNEE)
    assert mars['details'][0]['mesures']['restant'] == '726.25'
    assert mars['impact'] == '-56.25'
    janvier = suivi(db, ANNEE, revision_arrete=archive_janvier)
    assert (janvier['mensuel']['mois'], janvier['impact']) == (1, '20.00')
    assert 'Arrêté à fin janvier' in admin_client.get(MENSUEL, query_string={'annee': ANNEE, 'arrete': archive_janvier}).text
    assert admin_client.get(pdf_url).data == document


def test_arrete_signale_un_compte_sans_imputation_et_le_reel_hors_budget(admin_client, db, energie_saisonniere):
    bi(db, 1, 40, analytique='INCONNU')
    bi(db, 1, 99, compte='706999')
    assert admin_client.post(MENSUEL, data=cloture_data(db, 1)).status_code == 302
    etat = suivi(db, ANNEE)['mensuel']
    assert etat['nb_a_verifier'] == 1 and etat['nb_hors_budget'] == 1
    assert etat['totaux']['reel'] is None
    d = suivi(db, ANNEE)['details'][0]
    assert d['etat'] == 'a_completer' and d['montant'] is None
    assert next(l for l in etat['lignes'] if l['compte'] == '706999')['annuel'] is None


def test_arrete_et_pdf_conservent_l_inconnu_d_un_ajustement(admin_client, budget, db):
    db.execute("INSERT INTO budget_prev_config_codes (secteur_id,code_analytique) VALUES (?,'PILOTE')", (budget,))
    db.commit()
    geler(db)
    bi(db, 1, 180)
    assert admin_client.post(MENSUEL, data=cloture_data(db, 1)).status_code == 302

    initial_id = f'{ANNEE}:{budget}:606100'
    assert admin_client.post(DIRECT, data={'annee': ANNEE, 'action': 'ajuster', 'revision': 1,
                                          **saisie(budget, montant='', initial_id=initial_id)}).status_code == 302
    assert admin_client.post(DIRECT, data={'annee': ANNEE, 'action': 'ajuster', 'revision': 2,
                                          **saisie(budget, montant=40, etat='a_completer')}).status_code == 302
    data = suivi(db, ANNEE)
    etat = data['mensuel']
    ligne = next(l for l in etat['lignes'] if l['compte'] == '606100')
    assert (ligne['initial'], ligne['reel']) == ('1200.00', '180.00')
    assert (etat['totaux']['initial'], etat['totaux']['reel']) == ('800.00', '-180.00')
    for montants in (ligne, etat['totaux']):
        assert all(montants[cle] is None for cle in ('annuel', 'restant', 'ecart'))
    assert admin_client.get(MENSUEL, query_string={'annee': ANNEE}).text.count('À vérifier') >= 6

    assert admin_client.post(DIRECT, data={'annee': ANNEE, 'action': 'instantane',
                                          'revision': data['revision']}).status_code == 302
    archive = db.execute('SELECT id FROM budget_instantanes').fetchone()[0]
    with pdfplumber.open(io.BytesIO(admin_client.get(f'/budget/instantanes/{archive}/synthese.pdf').data)) as pdf:
        texte = ' '.join(' '.join(p.extract_text().split()) for p in pdf.pages)
    assert 'reste prévu À vérifier · projection annuelle À vérifier · écart À vérifier' in texte

    assert admin_client.post(DIRECT, data={'annee': ANNEE, 'action': 'annuler',
                                          'revision': data['revision'],
                                          'element_id': data['details'][0]['id']}).status_code == 302
    etat = suivi(db, ANNEE)['mensuel']
    ligne = next(l for l in etat['lignes'] if l['compte'] == '606100')
    assert ligne['annuel'] == '1240.00'
    assert etat['projection_provisoire'] and ligne['provisoire']
    assert 'La projection comprend des montants encore à compléter.' in admin_client.get(
        MENSUEL, query_string={'annee': ANNEE}).text


def test_compte_non_ventile_ineligible_et_responsable_lecteur(app, admin_client, db, budget):
    geler(db)
    assert admin_client.post(MENSUEL, data={'annee': ANNEE, 'revision': 0, 'action': 'comptes',
                                           'compte_suivi': f'{ANNEE}:{budget}:606100'}).status_code == 409
    responsable = app.test_client()
    _login(responsable, 'resp_test', 'resp123')
    assert responsable.get(MENSUEL, query_string={'annee': ANNEE}).status_code == 200
    assert responsable.post(MENSUEL, data={'annee': ANNEE, 'action': 'comptes'}).status_code == 403
    assert responsable.get(CRECHES, query_string={'annee': ANNEE}).status_code == 403


def test_creche_rejoue_le_simulateur_fige_et_remplace_le_meme_ecart(admin_client, budget, db):
    ident = f'{ANNEE}:{budget}:706100'
    hypothese = {'prev_reel': 'prev', 'jours_ouverture': 20, 'places': 10, 'amplitude_horaire': 10,
                 'taux_occupation': 50, 'taux_horaire': 1}
    simulation = {'mois': [hypothese.copy() for _ in range(12)]}
    initial = _compute_ps_eaje(simulation)['total']
    db.execute("UPDATE budget_prev_saisies SET valeur_def=? WHERE compte_num='706100'", (initial,))
    db.execute("""INSERT INTO budget_ps_simulations (compte_num,annee,secteur_id,type_budget,type_ps,donnees,total)
        VALUES ('706100',2026,?,'initial','eaje',?,?)""", (budget, json.dumps(simulation), initial))
    db.commit()
    gel = geler(db)
    assert 'Relevés mensuels' in admin_client.get(CRECHES, query_string={'annee': ANNEE}).text
    formulaire = {'annee': ANNEE, 'compte_ps': ident, 'revision': 0, 'mois_reel': '1',
                  'heures_facturees_1': '800', 'heures_realisees_1': '700', 'participation_1': '1800'}
    assert admin_client.post(CRECHES, data={**formulaire, 'participation_1': ''}).status_code == 409
    assert not historiques(db, ANNEE)
    assert admin_client.post(CRECHES, data=formulaire).status_code == 302
    d = suivi(db, ANNEE)
    premiere = d['details'][0]
    assert d['gel_id'] == gel and d['sources']['Crèches'] == 'Raccordée'
    calcule = _compute_ps_eaje({'mois': [{**hypothese, 'prev_reel': 'reel', 'heures_facturees': 800,
                                         'heures_realisees': 700, 'participation': 1800}] + simulation['mois'][1:]})
    assert Decimal(premiere['courant']) == Decimal(str(calcule['total']))
    assert Decimal(premiere['mesures']['calcul']['bonus_mixite']) == Decimal(str(calcule['bonus_mixite']))
    assert admin_client.post(CRECHES, data={**formulaire, 'revision': d['revision'],
                                            'participation_1': '0'}).status_code == 302
    nouveau = suivi(db, ANNEE)['details']
    assert len(nouveau) == 1 and nouveau[0]['id'] == premiere['id']
    assert nouveau[0]['mesures']['reels']['1']['participation'] == '0.00'
    assert admin_client.post(CRECHES, data={'annee': ANNEE, 'compte_ps': ident,
                                           'revision': reference_suivi(db, ANNEE)['revision']}).status_code == 302
    assert suivi(db, ANNEE)['details'][0]['annule']
    assert Decimal(suivi(db, ANNEE)['impact']) == 0
    assert db.execute('SELECT total FROM budget_ps_simulations').fetchone()[0] == initial
    assert db.execute("SELECT valeur_def FROM budget_prev_saisies WHERE compte_num='706100'").fetchone()[0] == initial


@pytest.mark.parametrize('path', [MENSUEL, CRECHES, '/subventions/1/budget'])
def test_sources_exigent_csrf(app, admin_client, path):
    app.config['WTF_CSRF_ENABLED'] = True
    try:
        reponse = admin_client.post(path, data={'annee': ANNEE})
        assert reponse.status_code == 302 and reponse.location.endswith('/login')
    finally:
        app.config['WTF_CSRF_ENABLED'] = False
