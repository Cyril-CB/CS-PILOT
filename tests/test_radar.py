"""Radar sur contenus synthétiques uniquement, sans données réelles ni réseau."""
from datetime import date, datetime
from importlib import import_module
import sqlite3

import pytest

import radar
from radar_web import calendrier
import veille
import veille_web

URL = 'https://exemple.fr/financements'
RADAR = '/veille/financements'
JOUR = date(2026, 12, 20)
PAGE = '''<main>
<h2 class="accordion-header" id="a">Appel à projets – Quartiers d’été</h2>
<h3>Modalités</h3>Ouverture le 1er décembre 2026. Date limite le 24/12/2026.
<h2 class="accordion-header" id="b">Appel à projets – Jeunesse</h2>
Dépôts à partir du 5 janvier 2027 et le 6 février 2027.
</main>'''


@pytest.fixture
def public(db, monkeypatch):
    lectures = []
    pages = {URL: PAGE}

    def lire(url, pdf=False):
        lectures.append(url)
        return pages[url].encode(), url

    monkeypatch.setattr(veille_web, 'lire', lire)
    monkeypatch.setattr('blueprints.veille.aujourd_hui', lambda: JOUR)
    monkeypatch.setattr(veille, 'aujourd_hui', lambda: JOUR)
    db.execute('DELETE FROM veille_sources')
    db.execute('INSERT INTO veille_sources(nom,url) VALUES ("Test",?)', (URL,))
    db.execute('UPDATE veille_etat SET active=1')
    db.commit()
    return pages, lectures


def nuit(jour=20):
    veille.collecter(lambda: datetime(2026, 12, jour, 3))


def test_migration(db):
    assert db.execute("SELECT statut FROM schema_migrations WHERE version='0097'").fetchone()[0] == 'ok'
    ancien = sqlite3.connect(':memory:')
    ancien.execute('CREATE TABLE identite_centre (commune TEXT)')
    ancien.execute("INSERT INTO identite_centre VALUES('Test')")
    migration = import_module('migrations.0097_radar')
    migration.upgrade(ancien)
    migration.upgrade(ancien)
    assert ancien.execute('SELECT * FROM identite_centre').fetchall() == [('Test', '', '', '')]
    ancien.close()


def test_territoire_et_retrait(public, admin_client, db):
    pages, lectures = public
    data = dict(action='enregistrer', commune='Villeurbanne', departement='69',
                intercommunalite='Métropole de Lyon', quartiers='Les Brosses, Buers', revision=0)
    assert admin_client.post('/centre/identite', data=data).status_code == 302
    assert 'Les Brosses, Buers' in admin_client.get('/centre/identite').text
    pages.update(dict.fromkeys(radar.SOURCES, PAGE))
    nuit()
    assert set(lectures) == {URL, *radar.SOURCES}
    source = db.execute('SELECT * FROM veille_sources WHERE url=?', (radar.PREF,)).fetchone()
    assert not source['confiance']
    admin_client.post('/veille/reglages', data=dict(action='retirer', id=source['id']))
    lectures.clear()
    nuit(21)
    assert radar.PREF not in lectures
    db.execute("UPDATE identite_centre SET commune='Autre', departement='', intercommunalite=''")
    db.commit()
    lectures.clear()
    nuit(22)
    assert lectures == [URL]
    assert 'Métropole de Lyon' not in admin_client.get(RADAR).text


@pytest.mark.parametrize('url', ['https://subvention.villeurbanne.fr/aides',
    'https://subventions.grandlyon.com/', 'https://exemple.fr/connexion',
    'https://exemple.fr/compte/#/login', 'https://exemple.fr/%6Cogin'])
def test_sans_portail(url, public, admin_client, db):
    pages, lectures = public
    pages[URL] = f'<a href="{url}">Appel à projets FDVA</a>'
    r = admin_client.post('/veille/reglages', data=dict(action='ajouter', nom='Test', url=url),
                          follow_redirects=True)
    assert 'portails de connexion' in r.text
    db.execute('INSERT INTO veille_sources(nom,url) VALUES ("Ancien",?)', (url,))
    db.commit()
    nuit()
    assert lectures == [URL]
    assert not db.execute('SELECT * FROM radar_appels').fetchall()
    assert not db.execute('SELECT * FROM veille_articles').fetchall()


def test_echeances_et_mise_a_jour(public, admin_client, db):
    pages, lectures = public
    nuit()
    assert 'Clôture dans 4 j' in admin_client.get('/dashboard_direction').text
    assert 'Ouverture prochaine' in admin_client.get(RADAR + '?filtre=avenir').text
    assert 'Jeunesse' not in admin_client.get(RADAR + '?filtre=ouverts').text
    pages[URL] = PAGE.replace('24/12/2026', '25/12/2026')
    nuit(21)
    lignes = db.execute('SELECT * FROM radar_appels ORDER BY id').fetchall()
    assert len(lignes) == 2 and lectures == [URL, URL]
    assert lignes[0]['cloture'] == '2026-12-25' and lignes[0]['url'] == URL + '#a'
    assert lignes[1]['cloture'] == '2027-02-06' and lignes[1]['modification'][:10] == JOUR.isoformat()
    assert radar.statut(lignes[0], date(2026, 12, 26))[0] == 'clos'
    assert radar.statut(lignes[1], date(2027, 1, 6))[0] == 'inconnu'


def test_dates_prudentes():
    assert calendrier('Label du 1er janvier 2025 au 31 décembre 2027') == (None, None, False)
    assert calendrier('Publié le 10/12/2026. Clôture le 31/02/2027') == (None, None, False)
    assert calendrier('Candidatures closes')[2]


def test_recherche_et_droits(public, db, resp_client, sample_users):
    pages, lectures = public
    pages[URL] = ''.join(f'<a href="/{i}">{mot} édition annuelle</a>'
                         for i, mot in enumerate(('Tremplin', 'Passerelle', 'Mosaïque', 'Patrimoine')))
    for i, nom in enumerate(('Tremplin', 'Passerelle', 'Mosaïque', 'Patrimoine')):
        db.execute('INSERT INTO subventions(nom,annee_action,assignee_1_id) VALUES (?,?,?)',
                   (nom, [2025, 2026, 2026, 2024][i], sample_users['responsable_id'] if i != 2 else None))
        pages[f'https://exemple.fr/{i}'] = 'Dépôt jusqu’au 1er janvier 2027'
    db.commit()
    for j in (1, 15, 20):
        nuit(j)
    assert lectures == [URL, *[f'https://exemple.fr/{i}' for i in range(3)]] * 3
    r = resp_client.get(RADAR)
    assert 'Tremplin' in r.text and 'Passerelle' in r.text
    assert 'Mosaïque' not in r.text and 'Patrimoine' not in r.text
    assert 'Créer le dossier' not in r.text
    assert resp_client.post(RADAR + '/1/dossier').status_code == 403
    assert db.execute('SELECT count(*) FROM subventions').fetchone()[0] == 4


@pytest.mark.parametrize('fixture', ['auth_client', 'prestataire_client', 'client'])
def test_refus(fixture, request, sample_users):
    client = request.getfixturevalue(fixture)
    assert client.get(RADAR).status_code in (302, 403)
    assert client.post(RADAR + '/1/dossier').status_code in (302, 403)


def test_creation_unique(public, db, comptable_client):
    nuit()
    appel = db.execute('SELECT * FROM radar_appels ORDER BY id').fetchone()
    cible = f"{RADAR}/{appel['id']}/dossier"
    data = dict(nom='Quartiers', annee='2027', version='ancienne')
    comptable_client.post(cible, data=data)
    assert not db.execute('SELECT * FROM subventions').fetchall()
    data.update(version=appel['modification'])
    assert comptable_client.post(cible, data=dict(data, annee='2042')).status_code == 400
    assert comptable_client.post(cible, data=data).location.endswith('annee=2027#dossier-1')
    comptable_client.post(cible, data=data)
    assert db.execute('SELECT count(*) FROM subventions').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM subventions_sous_elements').fetchone()[0] == 4
    assert 'Quartiers' in comptable_client.get(RADAR + '?filtre=suivis').text


def test_lien_existant(public, db, admin_client):
    db.execute("INSERT INTO subventions(nom,annee_action) VALUES ('Quartiers été',2025)")
    db.commit()
    nuit()
    appel = db.execute('SELECT * FROM radar_appels ORDER BY id').fetchone()
    cible = f"{RADAR}/{appel['id']}/dossier"
    data = dict(existant='1', version=appel['modification'])
    assert admin_client.post(cible, data=dict(data, existant='42')).status_code == 400
    assert admin_client.post(cible, data=data).location.endswith('annee=2025#dossier-1')
    assert db.execute('SELECT count(*) FROM subventions').fetchone()[0] == 1


def test_campagne_chevauchant_deux_annees():
    page = 'Dépôt jusqu’au 12 février 2027 inclus. Campagne ouverte du mardi 27 octobre au vendredi 12 février 2027.'
    assert calendrier(page) == ('2026-10-27', '2027-02-12', False)
    assert calendrier(page.replace('mardi', 'jeudi'))[0] is None
    assert calendrier('Appel à projets est clos pour 2026. Le nouveau ouvrira au 1 er janvier 2027.') == (
        '2027-01-01', None, False)


def test_refus_formulaire(public, db):
    pages, lectures = public
    pages[URL] = '<input type="password"><a href="/acces">Connexion subventions</a>'
    nuit()
    assert lectures == [URL]
    assert not db.execute('SELECT * FROM radar_appels').fetchall()
    assert 'Connexion requise' in db.execute('SELECT bilan FROM veille_sources').fetchone()[0]


def test_csrf_dossier(public, db, admin_client, app, monkeypatch):
    nuit()
    appel = db.execute('SELECT * FROM radar_appels ORDER BY id').fetchone()
    monkeypatch.setitem(app.config, 'WTF_CSRF_ENABLED', True)
    retour = admin_client.post(f"{RADAR}/{appel['id']}/dossier",
                               data=dict(nom='Test', annee=2027, version=appel['modification']))
    assert retour.status_code == 302 and '/login' in retour.location
    assert not db.execute('SELECT * FROM subventions').fetchall()


def test_sigle_et_fiche_de_connexion(public, db):
    pages, lectures = public
    db.execute("INSERT INTO subventions(nom,annee_action) VALUES ('MQE 2025',2025)")
    db.commit()
    pages[URL] = '<a href="/acces">Appel à projets Métropole Quartiers d’été 2027</a>'
    pages['https://exemple.fr/acces'] = '<input name="secret" type="password">'
    nuit()
    assert lectures == [URL, 'https://exemple.fr/acces']
    assert not db.execute('SELECT * FROM radar_appels').fetchall()
    assert not db.execute('SELECT * FROM veille_articles').fetchall()


def test_pilotage(public, auth_client, db, sample_users):
    db.execute("UPDATE secteurs SET nom='Pilotage' WHERE id=?", (sample_users['secteur_id'],))
    db.execute("INSERT INTO subventions(nom,annee_action) VALUES ('Jeunesse 2025',2025)")
    db.commit()
    nuit()
    page = auth_client.get(RADAR)
    assert 'Appel à projets – Jeunesse' in page.text
    assert 'Jeunesse 2025' not in page.text and 'Correspondance possible' not in page.text
    assert auth_client.post(RADAR + '/1/dossier').status_code == 403


def test_page_sans_accordeon_et_sous_titres(public, db):
    pages, _ = public
    pages[URL] = """<main><h1>Appel à projets Jeunesse</h1>
    <h2>Calendrier</h2><p>Dépôts jusqu’au 24 décembre 2026.</p>
    <h1>Appel à projets Familles</h1><h2>Modalités</h2>
    <h3>Calendrier</h3><p>Clôture le 12 janvier 2027.</p></main>"""
    nuit()
    appels = db.execute('SELECT titre,cloture FROM radar_appels ORDER BY id').fetchall()
    assert [tuple(a) for a in appels] == [('Appel à projets Jeunesse', '2026-12-24'),
                                          ('Appel à projets Familles', '2027-01-12')]


def test_index_sans_accordeon(public, db):
    pages, _ = public
    pages[URL] = """<main><h1>Appels à projets</h1>
    <h2>Appel à projets Jeunesse</h2><h3>Dates</h3>Dépôts jusqu’au 24 décembre 2026.
    <h2>Appel à projets Familles</h2><h3>Dates</h3>Clôture le 12 janvier 2027.</main>"""
    nuit()
    appels = db.execute('SELECT cloture FROM radar_appels ORDER BY id').fetchall()
    assert [a[0] for a in appels] == ['2026-12-24', '2027-01-12']


def test_lecture_locale_sans_credit(public, db, monkeypatch):
    pages, lectures = public
    pages[URL] = '<a href="/detail">Tremplin édition annuelle</a>'
    pages['https://exemple.fr/detail'] = 'Dépôt jusqu’au 1er janvier 2027'
    db.execute("INSERT INTO subventions(nom,annee_action) VALUES ('Tremplin',2026)")
    db.commit()
    requetes = []
    monkeypatch.setattr(veille.assistant_fournisseurs, 'modele_effectif', lambda _: 'test')
    monkeypatch.setattr(veille.assistant_fournisseurs, 'appel_json', lambda *args: requetes.append(args))
    nuit()
    nuit(21)
    assert db.execute('SELECT cloture FROM radar_appels').fetchone()[0] == '2027-01-01'
    assert not requetes


@pytest.fixture
def fournisseur(monkeypatch):
    requetes = []

    def appel(modele, messages):
        import json
        lot = json.loads(messages[1]['content'])
        requetes.append(lot)
        return {k: 'Analyse publique ' + k for k in lot}

    monkeypatch.setattr(veille.assistant_fournisseurs, 'modele_effectif', lambda _: 'test')
    monkeypatch.setattr(veille.assistant_fournisseurs, 'appel_json', appel)
    return requetes


def test_analyse_hebdomadaire(public, fournisseur, admin_client, db):
    pages, lectures = public
    db.execute("INSERT INTO subventions(nom,annee_action) VALUES ('Jeunesse confidentiel',2026)")
    db.commit()
    options = dict(action='options', active='1', ia_radar='1')
    admin_client.post('/veille/reglages', data=options)
    nuit(1)
    assert len(fournisseur) == 1 and len(fournisseur[0]) == 2
    assert 'confidentiel' not in str(fournisseur) and 'exemple.fr' not in str(fournisseur)
    assert 'Dépôts' in str(fournisseur)
    assert 'Analyse publique' in admin_client.get(RADAR).text
    pages[URL] = PAGE.replace('24/12/2026', '25/12/2026')
    nuit(2)
    assert db.execute('SELECT cloture FROM radar_appels ORDER BY id').fetchone()[0] == '2026-12-25'
    assert admin_client.get(RADAR).text.count('Analyse publique') == 1
    admin_client.post('/veille/reglages', data=dict(action='options'))
    admin_client.post('/veille/reglages', data=options)
    veille.collecter(lambda: datetime(2026, 12, 8, 2, 59))
    assert len(fournisseur) == 1
    nuit(8)
    assert len(fournisseur) == 2 and len(fournisseur[1]) == 1
    assert '25/12/2026' in str(fournisseur[1])
    nuit(15)
    assert len(fournisseur) == 2
    assert len(lectures) == 5


def test_ia_actualites_distincte(public, fournisseur, admin_client):
    pages, _ = public
    pages[URL] = '<a href="/fin">Appel à projets Jeunesse</a><a href="/vie">Nouveautés de la crèche</a>'
    admin_client.post('/veille/reglages', data=dict(action='options', active=1, ia=1))
    nuit()
    assert len(fournisseur) == 1 and 'crèche' in str(fournisseur)
    assert 'Jeunesse' not in str(fournisseur)


def test_options_radar_interdites(public, fournisseur, resp_client):
    r = resp_client.post('/veille/reglages', data=dict(action='options', active=1, ia_radar=1))
    assert r.status_code == 403
    nuit()
    assert not fournisseur


def test_plafond_et_doublons(public, fournisseur, comptable_client, db):
    pages, _ = public
    pages[URL] = ''.join(f'<h2>Appel à projets {i}</h2>Clôture le 31/12/2026.' for i in range(12))
    db.execute("INSERT INTO veille_sources(nom,url) VALUES ('Copie',?)", (URL + '/bis',))
    db.commit()
    pages[URL + '/bis'] = pages[URL]
    comptable_client.post('/veille/reglages', data=dict(action='options', active=1, ia_radar=1))
    nuit(1)
    nuit(2)
    nuit(8)
    nuit(15)
    assert [len(lot) for lot in fournisseur] == [10, 2]
    assert db.execute('SELECT count(*) FROM radar_analyses').fetchone()[0] == 12


def test_panne_sans_relance(public, admin_client, db, monkeypatch):
    tentatives = []

    def panne(*args):
        tentatives.append(True)
        raise veille.assistant_fournisseurs.AssistantErreur('Fournisseur indisponible')

    monkeypatch.setattr(veille.assistant_fournisseurs, 'modele_effectif', lambda _: 'test')
    monkeypatch.setattr(veille.assistant_fournisseurs, 'appel_json', panne)
    admin_client.post('/veille/reglages', data=dict(action='options', active=1, ia_radar=1))
    nuit(1)
    nuit(2)
    assert len(tentatives) == 1
    assert 'Analyse indisponible' in admin_client.get('/veille').text
    assert 'Quartiers d’été' in admin_client.get(RADAR).text
    assert db.execute('SELECT fin FROM veille_etat').fetchone()[0]
    nuit(8)
    assert len(tentatives) == 2


def test_analyse_invalide_ou_non_autorisee(public, admin_client, db, monkeypatch):
    monkeypatch.setattr(veille.assistant_fournisseurs, 'modele_effectif', lambda _: 'test')
    monkeypatch.setattr(veille.assistant_fournisseurs, 'appel_json', lambda *args: {'0': ['non'], '1': 'x' * 501})
    admin_client.post('/veille/reglages', data=dict(action='options', active=1, ia_radar=1))
    nuit(1)
    assert not db.execute('SELECT * FROM radar_analyses').fetchall()

    def interrompre(*args):
        db.execute('UPDATE radar_ia SET active=0')
        db.commit()
        return {'0': 'Réponse tardive'}

    monkeypatch.setattr(veille.assistant_fournisseurs, 'appel_json', interrompre)
    nuit(8)
    assert not db.execute('SELECT * FROM radar_analyses').fetchall()


def test_sans_nouveaute_et_changement_annee(public, fournisseur, admin_client, db):
    pages, _ = public
    pages[URL] = '<h1>Appel à projets clôturé</h1>Clôture le 12/12/2026.'
    admin_client.post('/veille/reglages', data=dict(action='options', active=1, ia_radar=1))
    nuit(27)
    assert not fournisseur and not db.execute('SELECT tentative FROM radar_ia').fetchone()[0]
    pages[URL] = '<h1>Appel à projets Familles</h1>Clôture le 15/01/2027.'
    nuit(28)
    pages[URL] = pages[URL].replace('15/01', '18/01')
    veille.collecter(lambda: datetime(2027, 1, 1, 3))
    assert len(fournisseur) == 1
    veille.collecter(lambda: datetime(2027, 1, 4, 3))
    assert len(fournisseur) == 2


def test_ia_sigle_hors_lot_quotidien(public, fournisseur, admin_client):
    pages, _ = public
    pages[URL] = '<a href="/fin.pdf">FDVA Jeunesse</a><a href="/alsh">Activités ALSH</a>'
    admin_client.post('/veille/reglages', data=dict(action='options', active=1, ia=1))
    nuit()
    assert len(fournisseur) == 1 and 'ALSH' in str(fournisseur)
    assert 'FDVA' not in str(fournisseur)


def test_wiki_ignore_une_offre_meme_si_elle_correspond_a_un_dossier(public, db, admin_client):
    pages, lectures = public
    wiki = 'https://wikilleurbanne.fr/'
    adresse = wiki + '?AteliersArtsPlastiquesToutPublic'
    titre = 'Mission de service civique : Ateliers arts plastiques'
    pages[wiki] = f'''<main><h1>{titre}</h1>
                       <p>Candidatures jusqu’au 31 décembre 2026.</p>
                       <a href="{adresse}">{titre}</a></main>'''
    db.execute('UPDATE veille_sources SET url=?', (wiki,))
    source = db.execute('SELECT id FROM veille_sources').fetchone()[0]
    db.execute("INSERT INTO subventions(nom,annee_action) VALUES ('Ateliers arts plastiques',2026)")
    sub_id = db.execute("SELECT id FROM subventions").fetchone()[0]
    db.execute("""INSERT INTO radar_appels(source_id,cle,url,titre,extrait,ferme,cible,verifie,modification,subvention_id)
                  VALUES (?,?,?,?,'Ateliers arts plastiques',0,1,'2026-12-19','2026-12-19',?)""",
               (source, adresse, adresse, titre, sub_id))
    db.commit()
    assert titre not in admin_client.get(RADAR).text
    nuit()
    assert lectures == [wiki]
    assert db.execute('SELECT count(*) FROM radar_appels').fetchone()[0] == 1
    assert titre not in admin_client.get(RADAR).text
    assert db.execute('SELECT id FROM subventions').fetchone()[0] == sub_id
