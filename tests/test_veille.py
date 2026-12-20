"""Publications synthétiques, sans réseau ni fournisseur externe."""
from datetime import datetime
import hashlib
from importlib import import_module
import socket
import sqlite3

import pytest

from app_options import set_option_bool
import veille
import veille_web

URL = 'https://exemple.fr/flux'
PDF = b'%PDF-1.6\n/Root 1 0 R\nstartxref\n12\n%%EOF'
PAGE = '''<html><nav><a href="/caf">CAF exemple</a></nav>
<a href="/guide.pdf">Guide ALSH à Saint-Étienne</a>
<a href="/creche">Nouveautés en crèche</a>
<a href="/sport">Sport du jour</a>
<a href="https://tiers.fr/a.pdf">Subventions en 2026</a>
<a href="javascript:alert(1)">ALSH</a></html>'''.encode()


@pytest.fixture
def web(db, monkeypatch):
    appels = []

    def lire(url, pdf=False):
        appels.append(url)
        assert url.startswith('https://exemple.fr/')
        return (PDF if pdf else PAGE), url

    monkeypatch.setattr(veille_web, 'lire', lire)
    db.execute('DELETE FROM veille_sources')
    db.execute('INSERT INTO veille_sources(nom,url,confiance) VALUES ("Test",?,1)', (URL,))
    db.execute("UPDATE identite_centre SET commune='Saint Etienne'")
    db.execute('UPDATE veille_etat SET active=1')
    db.commit()
    return appels


def test_migration_et_installation(db):
    assert db.execute("SELECT statut FROM schema_migrations WHERE version='0096'").fetchone()[0] == 'ok'
    migration = import_module('migrations.0096_veille')
    ancien = sqlite3.connect(':memory:')
    ancien.execute('CREATE TABLE identite_centre (id INTEGER PRIMARY KEY, nom TEXT)')
    ancien.execute("INSERT INTO identite_centre VALUES(1,'Centre')")
    migration.upgrade(ancien)
    migration.upgrade(ancien)
    assert ancien.execute('SELECT nom,commune FROM identite_centre').fetchall() == [('Centre', '')]
    assert ancien.execute('SELECT count(*) FROM veille_sources').fetchone()[0] == 5
    ancien.close()


def test_commune(admin_client, db):
    data = {'action': 'enregistrer', 'commune': '  L’Haÿ-les-Roses ', 'revision': 0}
    assert admin_client.post('/centre/identite', data=data).status_code == 302
    assert 'L’Haÿ-les-Roses' in admin_client.get('/centre/identite').text
    data.update(commune='x' * 101, revision=1)
    assert admin_client.post('/centre/identite', data=data).status_code == 400
    assert db.execute('SELECT commune FROM identite_centre').fetchone()[0] == 'L’Haÿ-les-Roses'


def test_nuit_classement_bibliotheque(web, admin_client, db):
    veille.collecter(lambda: datetime(2026, 2, 1, 2))
    assert not web
    for jour in (1, 1, 2):
        veille.collecter(lambda: datetime(2026, 2, jour, 3))
    assert web == [URL, 'https://exemple.fr/guide.pdf', URL]
    assert db.execute('SELECT count(*) FROM veille_articles').fetchone()[0] == 3
    assert 'Guide ALSH' in admin_client.get('/bibliotheque').text
    local = admin_client.get('/veille?local=1').text
    assert 'Guide ALSH' in local and 'Nouveautés en crèche' not in local
    pdf = admin_client.get('/veille/pdf/' + hashlib.sha256(PDF).hexdigest())
    assert pdf.data == PDF and 'attachment' in pdf.headers['Content-Disposition']
    assert admin_client.get('/veille/pdf/invalide').status_code == 404
    db.execute("UPDATE veille_pdf SET contenu=x'00'")
    db.commit()
    assert admin_client.get('/veille/pdf/' + hashlib.sha256(PDF).hexdigest()).status_code == 404


def test_responsable(web, resp_client, db, sample_users):
    db.execute("UPDATE secteurs SET nom='ALSH' WHERE id=?", (sample_users['secteur_id'],))
    db.commit()
    veille.collecter(lambda: datetime(2026, 1, 2, 4))
    page = resp_client.get('/veille').text
    assert 'Guide ALSH' in page and 'Subventions en 2026' in page and 'Nouveautés en crèche' not in page
    assert 'Nouveautés en crèche' in resp_client.get('/veille?theme=tout').text
    assert resp_client.post('/veille/reglages', data={'action': 'options'}).status_code == 403
    assert 'Guide ALSH' in resp_client.get('/dashboard_responsable').text
    set_option_bool('espace_vivant_actif', True)
    brique = next(b for b in resp_client.get('/api/espace/etat').json['briques'] if b['id'] == 'veille')
    assert len(brique['lignes']) == 2


@pytest.mark.parametrize('fixture', ['auth_client', 'prestataire_client', 'client'])
def test_acces_refuse(fixture, request, sample_users):
    client = request.getfixturevalue(fixture)
    for path in ('/veille', '/veille/pdf/inconnu'):
        assert client.get(path).status_code in (302, 403)
    assert client.post('/veille/reglages', data={'action': 'options'}).status_code in (302, 403)


def test_reglages(web, comptable_client, db):
    def regler(**data):
        return comptable_client.post('/veille/reglages', data=data, follow_redirects=True)

    db.execute('DELETE FROM veille_sources')
    db.commit()
    assert 'adresse HTTPS publique' in regler(action='ajouter', nom='Source', url='http://localhost/').text
    regler(action='ajouter', nom='Source', url=URL, commune='Lyon')
    source = db.execute('SELECT * FROM veille_sources').fetchone()
    assert not source['confiance']
    veille.collecter(lambda: datetime(2026, 3, 5, 9))
    assert not web
    db.execute("UPDATE identite_centre SET commune='Lyon'")
    db.commit()
    veille.collecter(lambda: datetime(2026, 3, 6, 9))
    assert web == [URL]
    regler(action='autoriser', id=source['id'])
    regler(action='options', active='1')
    veille.collecter(lambda: datetime(2026, 3, 6, 10))
    assert web[-1].endswith('guide.pdf')
    regler(action='retirer', id=source['id'])
    assert not db.execute('SELECT * FROM veille_sources').fetchall()


def test_ia_et_panne_isolee(web, db, monkeypatch):
    db.execute('UPDATE veille_etat SET ia=1')
    db.execute("INSERT INTO veille_sources(nom,url) VALUES ('Erreur','https://panne.fr/')")
    db.commit()
    monkeypatch.setattr(veille.assistant_fournisseurs, 'modele_effectif', lambda _: 'test')

    def appel(modele, messages):
        assert modele == 'test' and 'exemple.fr' not in str(messages)
        return {'0': 'Synthèse', '1': ['invalide'], '2': 'x' * 301}

    monkeypatch.setattr(veille.assistant_fournisseurs, 'appel_json', appel)
    veille.collecter(lambda: datetime(2026, 2, 2, 3))
    assert db.execute('SELECT resume FROM veille_articles WHERE resume IS NOT NULL').fetchone()[0] == 'Synthèse'
    assert 'Erreurs : 1' in db.execute('SELECT bilan FROM veille_etat').fetchone()[0]


@pytest.mark.parametrize('url', ['http://exemple.fr', 'https://127.0.0.1/', 'https://x@exemple.fr',
                                 'https://exemple.fr:8443/', 'https://localhost/', 'https://[::1]/'])
def test_url_invalide(url):
    with pytest.raises(ValueError):
        veille_web.url_publique(url)


def test_dns_prive(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('10.0.0.1', 443))])
    with pytest.raises(ValueError):
        veille_web.lire(URL)


@pytest.mark.parametrize('data', [b'<html/>', PDF.replace(b'/Root', b'/JavaScript /Root'), PDF[:-8]])
def test_pdf_refuse(monkeypatch, data):
    monkeypatch.setattr(veille_web, 'lire', lambda *a, **k: (data, URL))
    with pytest.raises(ValueError):
        veille_web.pdf_verifie(URL)


@pytest.mark.parametrize('flux', [
    '<rss><channel><item><title>Guide ALSH</title><link>/guide</link></item></channel></rss>',
    '<feed xmlns="urn:atom"><entry><link href="/guide"/><title>Guide ALSH</title></entry></feed>'])
def test_flux(monkeypatch, flux):
    monkeypatch.setattr(veille_web, 'lire', lambda url: (flux.encode(), url))
    assert list(veille_web.publications(URL)) == [('https://exemple.fr/guide', 'Guide ALSH', '')]


def test_extraits_et_documents_joints(monkeypatch):
    page = b'<article><a href="/news">Intervention</a><p>Aides aux centres sociaux</p></article>'
    monkeypatch.setattr(veille_web, 'lire', lambda url: (page, url))
    assert list(veille_web.publications(URL))[0][2] == 'Aides aux centres sociaux'
    page = b'''<rss><channel><item><title>Guide ALSH</title>
          <description><![CDATA[<a href="/guide.pdf">Consulter</a>]]></description>
          <enclosure url="/guide.pdf" type="application/pdf"/>
          </item></channel></rss>'''
    assert list(veille_web.publications(URL)) == [('https://exemple.fr/guide.pdf', 'Guide ALSH', 'Consulter')]


def test_ia_indisponible(web, db, monkeypatch):
    db.execute('UPDATE veille_etat SET ia=1')
    db.commit()

    def indisponible(_):
        raise veille.assistant_fournisseurs.AssistantErreur('Fournisseur indisponible')

    monkeypatch.setattr(veille, '_resumer', indisponible)
    veille.collecter(lambda: datetime(2026, 12, 1, 4))
    assert db.execute('SELECT count(*) FROM veille_articles WHERE resume IS NULL').fetchone()[0] == 3
    assert 'IA indisponible' in db.execute('SELECT bilan FROM veille_etat').fetchone()[0]


def test_desactivation_et_reprise(web, db):
    db.execute("UPDATE veille_etat SET active=0, demande=1")
    db.commit()
    veille.collecter(lambda: datetime(2026, 2, 1, 3))
    assert not web
    db.execute("UPDATE veille_etat SET active=1, demande=0, debut='2026-02-01T03:00:00', jour='2026-02-01'")
    db.commit()
    veille.collecter(lambda: datetime(2026, 2, 1, 4))
    assert not web
    veille.collecter(lambda: datetime(2026, 2, 1, 6))
    assert web == [URL, 'https://exemple.fr/guide.pdf']


def test_retrait_confiance_pendant_import(web, db, monkeypatch):
    def revoquer(url):
        db.execute('UPDATE veille_sources SET confiance=0')
        db.commit()
        return PDF

    monkeypatch.setattr(veille_web, 'pdf_verifie', revoquer)
    veille.collecter(lambda: datetime(2026, 2, 1, 4))
    assert not db.execute('SELECT * FROM veille_pdf').fetchall()


def test_refus_redirection_autre_hote(monkeypatch):
    class Redirection:
        status = 302

        def getheader(self, *args):
            return 'https://autre.fr/guide.pdf'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    appels = []
    monkeypatch.setattr(veille_web._Connexion, 'request', lambda self, *a, **k: appels.append(self.host))
    monkeypatch.setattr(veille_web._Connexion, 'getresponse', lambda self: Redirection())
    with pytest.raises(ValueError):
        veille_web.lire(URL, pdf=True)
    assert appels == ['exemple.fr']


def test_volume_et_dedoublonnage(web, admin_client, db, monkeypatch):
    def publications(url):
        for i in range(25):
            yield f'https://exemple.fr/{i}.pdf', f'Guide ALSH {i}', ''

    monkeypatch.setattr(veille_web, 'publications', publications)
    veille.collecter(lambda: datetime(2026, 2, 1, 4))
    assert len(web) == 10
    assert db.execute('SELECT count(*) FROM veille_pdf').fetchone()[0] == 1
    assert db.execute('SELECT count(*) FROM veille_articles').fetchone()[0] == 20
    veille.collecter(lambda: datetime(2026, 2, 2, 4))
    assert db.execute('SELECT count(*) FROM veille_articles').fetchone()[0] == 25
    assert len(set(web)) == 20
    assert db.execute('SELECT count(empreinte) FROM veille_articles').fetchone()[0] == 20
    assert 'Page 2 sur 2' in admin_client.get('/veille?page=2').text


def test_sauvegarde_des_pdf_et_de_la_commune(web, db, tmp_path):
    from contextlib import closing
    from resilience import sauvegarder, restaurer, diagnostiquer

    veille.collecter(lambda: datetime(2026, 2, 1, 4))
    with closing(sqlite3.connect(tmp_path / 'cspilot.db')) as copie:
        db.backup(copie)
    archive = tmp_path.with_suffix('.cspbackup')
    sauvegarder(tmp_path, archive, 'phrase-fictive-assez-longue',
                arret_confirme=True, secret_key='test-secret-key-for-pytest')
    destination = tmp_path.with_name(tmp_path.name + '-restauree')
    restaurer(archive, destination, 'phrase-fictive-assez-longue')
    with closing(sqlite3.connect(destination / 'cspilot.db')) as conn:
        assert veille.commune_centre(conn) == 'Saint Etienne'
        assert conn.execute('SELECT contenu FROM veille_pdf').fetchone()[0] == PDF
        assert conn.execute('SELECT count(*) FROM veille_articles').fetchone()[0] == 3
    assert diagnostiquer(destination, secret_key='test-secret-key-for-pytest')['ok']


def test_csrf(app, admin_client, db, monkeypatch):
    monkeypatch.setitem(app.config, 'WTF_CSRF_ENABLED', True)
    retour = admin_client.post('/veille/reglages', data={'action': 'options', 'active': '1'})
    assert retour.status_code == 302 and '/login' in retour.location
    assert not db.execute('SELECT active FROM veille_etat').fetchone()[0]


def test_lecture_http_bornee(monkeypatch):
    from io import BytesIO
    from email.message import Message

    class Resultat(BytesIO):
        status = 200
        headers = Message()

    appels = []
    monkeypatch.setattr(veille_web._Connexion, 'request', lambda self, *a, **k: appels.append(a))
    monkeypatch.setattr(veille_web._Connexion, 'getresponse', lambda self: Resultat(data))
    data = b'<html></html>'
    assert veille_web.lire(URL + '?page=1')[0] == data
    assert appels == [('GET', '/flux?page=1')]
    with pytest.raises(ValueError):
        veille_web.lire(URL, pdf=True)
    data = b'x' * (2 * veille_web.MIO + 1)
    with pytest.raises(ValueError):
        veille_web.lire(URL)
    Resultat.headers['Content-Type'] = 'application/pdf'
    data = PDF
    assert veille_web.pdf_verifie(URL) == PDF


def test_pilotage_lecture_seule(app, web, db, sample_users):
    db.execute("UPDATE secteurs SET nom=' Pilotage ' WHERE id=?", (sample_users['secteur_id'],))
    db.commit()
    client = app.test_client()
    client.post('/login', data={'login': 'salarie_test', 'password': 'sal123'})
    veille.collecter(lambda: datetime(2026, 2, 1, 4))
    assert 'Guide ALSH' in client.get('/veille').text
    assert client.get('/veille/pdf/' + hashlib.sha256(PDF).hexdigest()).data == PDF
    assert client.post('/veille/reglages', data={'action': 'options'}).status_code == 403


def test_recherche_et_inactivation(admin_client, db):
    for terme, cible in [('veille du centre', '/veille'), ('commune du centre', '/centre/identite')]:
        reponse = admin_client.post('/api/search/suggestions', json={'query': terme})
        assert reponse.json['suggestions'][0]['url'] == cible
    assert 'Explorer la veille' not in admin_client.get('/dashboard_direction').text
    assert not db.execute('SELECT active FROM veille_etat').fetchone()[0]


def test_validation_des_libelles_dns():
    assert veille_web.url_publique('https://CAF-01.Exemple.FR/flux') == 'https://caf-01.exemple.fr/flux'
    limite = '.'.join(['a' * 63] * 3 + ['b' * 58, 'fr'])
    assert len(limite) == 253
    assert veille_web.url_publique('https://' + limite) == 'https://' + limite
    for hote in ('0.' * 400 + 'fr', 'a.' + limite, 'a' * 64 + '.fr',
                 'a..fr', '-a.fr', 'a-.fr', 'a_b.fr', 'a.f', 'a.42', 'a.fr.'):
        with pytest.raises(ValueError):
            veille_web.url_publique('https://' + hote)


def test_pdf_en_echec_ne_bloquent_pas_les_sources_suivantes(web, db, monkeypatch):
    db.execute("INSERT INTO veille_sources(nom,url,confiance) VALUES ('Suite','https://suite.fr/flux',1)")
    db.commit()
    valide = 'https://suite.fr/guide.pdf'
    essais = []

    def publications(url):
        if url == URL:
            for i in range(10):
                yield f'https://exemple.fr/{i}.pdf', 'Guide ALSH', ''
        else:
            yield valide, 'Guide crèche', ''

    def telecharger(url):
        essais.append(url)
        if url != valide:
            raise ValueError
        return PDF

    monkeypatch.setattr(veille_web, 'publications', publications)
    monkeypatch.setattr(veille_web, 'pdf_verifie', telecharger)
    for jour in (1, 2, 3):
        essais.clear()
        veille.collecter(lambda: datetime(2026, 3, jour, 3))
        assert len(essais) == len(set(essais)) == 10
        if jour == 2:
            assert essais[0] == valide
            bilans = dict(db.execute('SELECT nom, bilan FROM veille_sources'))
            assert 'PDF importés : 1' in bilans['Suite']
            assert 'PDF refusés : 9' in bilans['Test']
        if jour == 3:
            assert valide not in essais
    assert db.execute('SELECT url FROM veille_pdf').fetchone()[0] == valide
    assert 'PDF importés : 0' in db.execute("SELECT bilan FROM veille_sources WHERE nom='Suite'").fetchone()[0]


def test_retirer_doublon_conserve_le_pdf(web, admin_client, db):
    veille.collecter(lambda: datetime(2026, 12, 1, 3))
    guide = db.execute("SELECT id, empreinte FROM veille_articles WHERE url LIKE '%/guide.pdf'").fetchone()
    db.execute("""INSERT INTO veille_articles(url, source, titre, extrait, themes, commune, collecte)
                VALUES ('https://exemple.fr/autre-guide', 'Test', 'Guide ALSH à conserver', '',
                        'Enfance et ALSH', '', '2026-12-01T03:00:00')""")
    db.commit()
    assert 'Retirer de la veille' in admin_client.get('/veille').text
    chemin = f"/veille/publications/{guide['id']}/retirer?theme=Enfance+et+ALSH&local=1"
    r = admin_client.post(chemin)
    assert r.status_code == 302 and 'local=1' in r.location and 'theme=Enfance+et+ALSH' in r.location
    assert admin_client.post(chemin).status_code == 302
    veille.collecter(lambda: datetime(2026, 12, 2, 3))
    page = admin_client.get('/veille').text
    assert 'Guide ALSH à Saint-Étienne' not in page
    assert 'Guide ALSH à conserver' in page
    assert 'Guide ALSH à Saint-Étienne' not in admin_client.get('/dashboard_direction').text
    assert 'Guide ALSH à Saint-Étienne' in admin_client.get('/bibliotheque').text
    assert admin_client.get(f"/veille/pdf/{guide['empreinte']}").data == PDF


def test_retrait_reserve_aux_gestionnaires(web, resp_client, client, db):
    veille.collecter(lambda: datetime(2026, 12, 1, 3))
    article = db.execute('SELECT id FROM veille_articles LIMIT 1').fetchone()[0]
    chemin = f'/veille/publications/{article}/retirer'
    assert 'Retirer de la veille' not in resp_client.get('/veille').text
    assert resp_client.post(chemin).status_code == 403
    client.get('/logout')
    assert client.post(chemin).status_code == 302
    assert not db.execute('SELECT 1 FROM veille_articles WHERE retire=1').fetchone()


def test_retrait_identifiant_et_csrf(web, comptable_client, db, app, monkeypatch):
    veille.collecter(lambda: datetime(2026, 12, 1, 3))
    assert comptable_client.post('/veille/publications/99999/retirer').status_code == 404
    assert comptable_client.post('/veille/publications/99999999999999999999/retirer').status_code == 404
    article = db.execute('SELECT id FROM veille_articles LIMIT 1').fetchone()[0]
    chemin = f'/veille/publications/{article}/retirer'
    assert comptable_client.get(chemin).status_code == 405
    monkeypatch.setitem(app.config, 'WTF_CSRF_ENABLED', True)
    retour = comptable_client.post(chemin)
    assert retour.status_code == 302 and '/login' in retour.location
    assert not db.execute('SELECT 1 FROM veille_articles WHERE retire=1').fetchone()


def test_fiches_de_contact_ecartees(web, admin_client, db, monkeypatch):
    texte = 'Subventions et ressources pour les associations'
    liens = f"""<article><p>{texte}</p>
        <a href="/contact1">Voir la fiche de contact</a>
        <a href="/contact2">Voir la fiche de contact</a>
        <a href="/guide">Guide des subventions</a></article>""".encode()
    monkeypatch.setattr(veille_web, 'lire', lambda url: (liens, url))
    # Simule une carte déjà présente en production.
    db.execute("""INSERT INTO veille_articles(url, source, titre, extrait, themes, commune, collecte)
                  VALUES ('https://exemple.fr/contact1', 'Test', 'Voir la fiche de contact', ?,
                          'Financements', '', '2026-11-30T03:00:00')""", (texte,))
    db.commit()
    veille.collecter(lambda: datetime(2026, 12, 1, 3))
    assert not db.execute('SELECT 1 FROM veille_articles WHERE url LIKE "%/contact2"').fetchone()
    page = admin_client.get('/veille').text
    assert 'Voir la fiche de contact' not in page
    assert page.count('Guide des subventions') == 1


def test_migration_retrait_preserve_ancien_article(db):
    assert db.execute("SELECT statut FROM schema_migrations WHERE version='0098'").fetchone()[0] == 'ok'
    with sqlite3.connect(':memory:') as ancienne:
        ancienne.execute('CREATE TABLE veille_articles (id INTEGER PRIMARY KEY, titre TEXT)')
        ancienne.execute("INSERT INTO veille_articles VALUES (1, 'Une ressource')")
        migration = import_module('migrations.0098_retrait_veille')
        migration.upgrade(ancienne)
        assert ancienne.execute('SELECT * FROM veille_articles').fetchall() == [(1, 'Une ressource', 0)]
        ancienne.execute('UPDATE veille_articles SET retire=1')
        migration.upgrade(ancienne)
        assert ancienne.execute('SELECT retire FROM veille_articles').fetchone()[0] == 1


def test_wiki_filtre_recrutements_et_conserve_ressources(web, admin_client, db, monkeypatch):
    wiki = 'https://wikilleurbanne.fr/'
    offres = {
        'AteliersArtsPlastiquesToutPublic': 'Mission de service civique : Ateliers arts plastiques',
        'ServiceCivique': 'Ouvre un poste en civique',
        'RechercheBenevole2': 'Recherche bénévole',
        'Animation': 'Le centre recrute un animateur ALSH',
        'Accueil': 'Recherche un·e chargé·e d’accueil en CDI',
        'Photographe': 'Recherche photographe bénévole pour une journée jeunesse',
        'Coordination': 'Offre de stage – coordination de projet et communication',
        'AtelierCuisine': 'Appel à bénévoles pour un atelier jeunesse',
    }
    ressources = {
        'DonDeTables': 'Don de tables en bois massif',
        'Chaises': 'Chaises à donner',
        'GuideCivique': 'Guide du service civique pour les associations',
        'FormationBenevoles': 'Formation pour les bénévoles des associations',
        'Subventions': 'Appel à projets pour la jeunesse',
    }
    # Reproduire les liens « Voir plus » immédiatement après chaque titre.
    html = '<main><article><p>Actualités pour les centres sociaux et les associations</p>'
    for page, titre in (offres | ressources).items():
        html += f'<a href="/?{page}">{titre}</a><a href="/?{page}">Voir plus</a>'
    html += '</article></main>'
    db.execute('UPDATE veille_sources SET url=?, nom=?', (wiki, 'WikiVilleurbanne'))
    db.execute("""INSERT INTO veille_articles(url, source, titre, extrait, themes, commune, collecte)
                VALUES ('https://www.wikilleurbanne.fr/?ServiceCivique', 'WikiVilleurbanne',
                        'Ouvre un poste en civique', '', 'Jeunesse', '', '2026-11-30T03:00:00')""")
    db.commit()
    monkeypatch.setattr(veille_web, 'lire', lambda url: (html.encode(), url))
    veille.collecter(lambda: datetime(2026, 12, 1, 3))
    assert {r[0] for r in db.execute('SELECT titre FROM veille_articles WHERE url LIKE ?', (wiki + '%',))} == set(ressources.values())
    page = admin_client.get('/veille').text
    assert all(titre in page for titre in ressources.values())
    assert all(titre not in page for titre in offres.values())
    accueil = admin_client.get('/dashboard_direction').text
    assert 'Ouvre un poste en civique' not in accueil
    assert 'Don de tables en bois massif' in admin_client.get('/veille?theme=Centres+sociaux').text


def test_wiki_dons_de_materiel_sans_extrait(web, admin_client, db, monkeypatch):
    wiki = 'https://www.wikilleurbanne.fr/'
    db.execute('UPDATE veille_sources SET url=?', (wiki,))
    db.commit()
    html = '<a href="/?DonDeTables">Don de tables en bois massif</a>'
    monkeypatch.setattr(veille_web, 'lire', lambda url: (html.encode(), url))
    veille.collecter(lambda: datetime(2026, 12, 1, 3))
    assert 'Don de tables en bois massif' in admin_client.get('/veille').text


def test_wiki_filtre_limite_au_domaine_et_aux_offres(monkeypatch):
    url = 'https://wikilleurbanne.fr/'
    html = """<a href="https://tiers.fr/mission">Mission de service civique</a>
              <a href="/?Formation">Formation des bénévoles à la comptabilité</a>
              <a href="/?Guide">Guide : accueillir une mission de service civique</a>
              <a href="/?Aide">Accompagnement de personnes en recherche d’emploi</a>
              <a href="/?Assurances">Bénévolat et assurances pour les associations</a>
              <a href="/?Don">Don de mobilier pour une association</a>"""
    monkeypatch.setattr(veille_web, 'lire', lambda url: (html.encode(), url))
    assert len(list(veille_web.publications(url))) == 6
