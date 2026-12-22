"""Parcours sur base isolée. Aucun appel SMTP réel."""
from datetime import date, datetime
from importlib import import_module
from io import BytesIO
import sqlite3
from unittest.mock import patch

import pdfplumber
import pytest
from reportlab.pdfgen.canvas import Canvas

import database
import email_service
from formations import valider
from formations_suivi import demarrer_rappels, rappels_automatiques

DEMANDE = dict(intitule='Médiation numérique', organisme='Réseau test', objectifs='Animer un groupe',
               lieu='Toulouse', debut='2026-03-01', fin='2026-03-02', duree='12,50', cout='500',
               repas='2', hebergement='oui', nuits='1', commentaire='En équipe')
BASE = '/formations'


@pytest.fixture(autouse=True)
def isoler(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr('blueprints.formations.aujourd_hui', lambda: date(2026, 3, 5))
    monkeypatch.setattr(email_service, 'envoyer_email', lambda *args: pytest.fail('SMTP inattendu'))


def connecter(app, login, mdp):
    client = app.test_client()
    client.post('/login', data=dict(login=login, password=mdp))
    return client


def creer(client, **modifs):
    reponse = client.post(BASE+'/nouvelle', data=dict(DEMANDE, **modifs))
    assert reponse.status_code == 302
    return reponse.location


def decider(client, url, choix='accord', revision=0):
    return client.post(url+'/decision', data=dict(decision=choix, revision=revision))


def pdf():
    fichier = BytesIO()
    page = Canvas(fichier)
    page.drawString(40, 40, 'Test')
    page.save()
    return fichier.getvalue()


def deposer(client, url, uid, nature='programme', contenu=None, nom='test.pdf', **form):
    return client.post(f'{url}/deposer/{uid}', data=dict(
        nature=nature, pdf=(BytesIO(contenu if contenu is not None else pdf()), nom), **form))


def test_installation_et_migration(db):
    migration = import_module('migrations.0095_formations')
    assert db.execute("SELECT statut FROM schema_migrations WHERE version='0095'").fetchone()[0] == 'ok'
    with sqlite3.connect(':memory:') as ancienne:
        ancienne.execute('CREATE TABLE users(id INTEGER PRIMARY KEY)')
        ancienne.execute('INSERT INTO users VALUES (42)')
        migration.upgrade(ancienne)
        migration.upgrade(ancienne)
        assert ancienne.execute('SELECT * FROM users').fetchall() == [(42,)]
        assert ancienne.execute('SELECT count(*) FROM formations').fetchone()[0] == 0


def test_acces(client, prestataire_client, app):
    assert app.test_client().get(BASE).status_code == 302
    assert prestataire_client.get(BASE).status_code == 403
    assert prestataire_client.post(BASE+'/nouvelle', data=DEMANDE).status_code == 403


@pytest.mark.parametrize('modif', [dict(duree='0'), dict(cout='NaN'), dict(cout='-1'),
                                   dict(fin='2025-01-01'), dict(nuits='0'), dict(repas='1.5'),
                                   dict(hebergement=''), dict(email='a@test.fr,b@test.fr')])
def test_saisie_invalide(auth_client, db, modif):
    reponse = auth_client.post(BASE+'/nouvelle', data=dict(DEMANDE, **modif))
    assert reponse.status_code == 422
    assert 'Médiation numérique' in reponse.text
    assert not db.execute('SELECT * FROM formations').fetchall()


@pytest.mark.parametrize('adresse', [
    '', 'camille.dupont+stage@centre.example.fr', "d'arc@example.org",
    'a' * 64 + '@example.org', 'a@' + 'b' * 63 + '.fr',
])
def test_email_facultatif_valide(adresse):
    assert valider(dict(DEMANDE, email=adresse))['email'] == adresse


@pytest.mark.parametrize('adresse', [
    '!' * 254, 'a' * 65 + '@example.org', 'a@' + 'b' * 64 + '.fr',
    'nom@@example.org', '.nom@example.org', 'nom.@example.org', 'a..b@example.org',
    'nom@.example.org', 'nom@centre..fr', 'nom@-centre.fr', 'nom@centre-.fr',
    'nom@centre', 'nom@centre.1', 'nom@centre.fr\ncc:autre@example.org',
])
def test_email_invalide(adresse):
    with pytest.raises(ValueError, match='e-mail'):
        valider(dict(DEMANDE, email=adresse))


def test_tableau_correction_et_decision(auth_client, app, db, sample_users):
    admin = connecter(app, 'admin', 'Admin1234')
    compta = connecter(app, 'compta_test', 'compta123')
    uid = sample_users['salarie_id']
    assert 'Aucune demande' in auth_client.get(BASE).text
    assert auth_client.get(BASE+'/nouvelle').status_code == 200
    url = creer(auth_client, hebergement='non', demandeur_id=99)
    assert db.execute('SELECT nuits FROM formations').fetchone()[0] == 0
    assert 'Demandée' in auth_client.get(url).text
    assert 'Courrier postal' in admin.get(BASE).text
    assert 'Sans demande en 2026' in admin.get(BASE).text
    assert 'Médiation numérique' not in admin.get(BASE+'?annee=2025').text
    assert decider(compta, url).status_code == 403
    assert decider(auth_client, url).status_code == 403
    assert auth_client.get(url+'/corriger').status_code == 403
    assert compta.post(url+'/corriger', data=dict(DEMANDE, revision=0, cout='600')).status_code == 302
    decider(admin, url)
    assert db.execute('SELECT decision FROM formations').fetchone()[0] == 'demandee'
    assert admin.get(url+f'/courrier/{uid}').status_code == 404
    decider(admin, url, 'ajournement', 1)
    assert 'Ajournement' in auth_client.get(BASE).text
    decider(admin, url, 'accord', 2)
    assert '48,00 €' in compta.get(url).text
    assert 'Accord' in auth_client.get(url).text
    assert 'Valider la décision' not in admin.get(url).text
    decider(admin, url, 'refus', 3)
    assert db.execute('SELECT decision FROM formations').fetchone()[0] == 'accord'
    assert auth_client.get(url+f'/courrier/{uid}').status_code == 404
    lettre = compta.get(url+f'/courrier/{uid}')
    assert lettre.mimetype == 'application/pdf'
    with pdfplumber.open(BytesIO(lettre.data)) as doc:
        contenu = doc.pages[0].extract_text()
        assert 'Jean Martin' in contenu and 'devis' in contenu and 'convention' in contenu
        assert 'programme détaillé' in contenu and 'inscrire' in contenu


def test_delegation_et_pieces(auth_client, app, db, sample_users):
    admin = connecter(app, 'admin', 'Admin1234')
    resp = connecter(app, 'resp_test', 'resp123')
    uid = sample_users['salarie_id']
    url = creer(auth_client)
    delegation = dict(mission_key='suivi_formations', delegated_user_id=sample_users['responsable_id'])
    admin.post('/delegations', data=delegation)
    assert resp.get(url).status_code == 404
    assert 'Médiation numérique' not in resp.get(BASE).text
    assert deposer(auth_client, url, uid).status_code == 403
    decider(admin, url)
    assert 'Médiation numérique' in resp.get(BASE).text
    assert resp.get(url+'/corriger').status_code == 200
    assert decider(resp, url).status_code == 403
    deposer(auth_client, url, uid, 'devis')
    deposer(auth_client, url, uid, contenu=b'invalide')
    deposer(auth_client, url, uid, nom='../a.pdf')
    deposer(auth_client, url, uid, nom='a.txt')
    deposer(auth_client, url, uid, contenu=b'%PDF-'+b'a'*5242880)
    assert not db.execute('SELECT * FROM formation_pieces').fetchall()
    contenu = pdf()
    deposer(auth_client, url, uid, 'devis', contenu, centre='oui')
    piece = db.execute('SELECT * FROM formation_pieces').fetchone()
    lien = url+'/piece/'+piece['id']
    assert resp.get(lien).data == contenu
    assert 'no-store' in auth_client.get(lien).headers['Cache-Control']
    assert 'Télécharger' in resp.get(url).text
    assert resp.post(url+'/suivi', data=dict(action='prise', revision=1)).status_code == 302
    assert 'transmise à l’OPCO' in admin.get(BASE).text
    admin.post(url+'/suivi', data=dict(action='lu', revision=2))
    assert 'transmise à l’OPCO' not in admin.get(BASE).text
    resp.post(url+'/suivi', data=dict(action='etat', etat='remboursee', revision=3))
    assert 'Remboursée' in resp.get(BASE).text
    admin.post('/delegations', data=dict(mission_key='suivi_formations'))
    assert resp.get(lien).status_code == 404
    assert resp.post(url+'/suivi', data=dict(action='prise')).status_code == 404
    assert 'Médiation numérique' not in resp.get(BASE).text


def test_collective(resp_client, sample_users, app, db):
    admin = connecter(app, 'admin', 'Admin1234')
    sal = connecter(app, 'salarie_test', 'sal123')
    uid = sample_users['salarie_id']
    rid = sample_users['responsable_id']
    formulaire = dict(DEMANDE, secteur=sample_users['secteur_id'], participants=[uid, rid])
    assert sal.post(BASE+'/collective', data=formulaire).status_code == 403
    assert resp_client.get(BASE+'/collective').status_code == 200
    assert resp_client.post(BASE+'/collective', data=dict(formulaire, participants=[sample_users['comptable_id']])).status_code == 422
    assert resp_client.post(BASE+'/collective', data=dict(formulaire, secteur='')).status_code == 403
    url = resp_client.post(BASE+'/collective', data=formulaire).location
    assert 'Médiation numérique' in sal.get(BASE).text
    for montant, alerte in [('20', False), ('19.99', True)]:
        admin.post(BASE+'/plafond', data=dict(annee=2026, plafond=montant))
        vue = admin.get(BASE).text
        assert '20,00 €' in vue and ('Plafond dépassé' in vue) is alerte
        assert vue.count('Dossier n°') == 1
    assert resp_client.post(BASE+'/plafond', data=dict(annee=2026, plafond=40)).status_code == 403
    decider(admin, url)
    deposer(sal, url, uid, 'certificat')
    piece = db.execute('SELECT id FROM formation_pieces').fetchone()[0]
    assert resp_client.get(url+'/piece/'+piece).status_code == 403
    assert deposer(resp_client, url, uid, 'certificat').status_code == 403
    assert 'Certificat de réalisation et/ou' not in sal.get(BASE).text
    assert 'Certificat de réalisation et/ou' in resp_client.get(BASE).text
    assert admin.get(url).status_code == 200


def test_rappels_et_facture(auth_client, app, sample_users, db, monkeypatch):
    admin = connecter(app, 'admin', 'Admin1234')
    uid = sample_users['salarie_id']
    url = creer(auth_client, email='test@example.org')
    decider(admin, url)
    envoyes = []
    monkeypatch.setattr(email_service, 'is_email_configured', lambda: True)
    monkeypatch.setattr(email_service, 'envoyer_email', lambda *args: (not envoyes.append(args), ''))
    admin.post(f'{url}/relancer/{uid}')
    assert not envoyes
    assert 'Devis au nom du centre' in auth_client.get(BASE).text
    db.execute('UPDATE users SET email_notifications_enabled=1 WHERE id=?', (uid,))
    db.commit()
    with app.app_context():
        rappels_automatiques(datetime(2026, 3, 2, 20))
        assert not envoyes
        rappels_automatiques(datetime(2026, 3, 3))
        rappels_automatiques(datetime(2026, 3, 4))
    assert len(envoyes) == 1 and envoyes[0][0] == 'test@example.org'
    assert 'Facture' in envoyes[0][2] and 'Devis' not in envoyes[0][2]
    deposer(auth_client, url, uid, 'emargement')
    auth_client.post(url+'/facture')
    for cle in ('devis', 'programme', 'convention'):
        deposer(auth_client, url, uid, cle, centre='oui')
    assert 'Ouvrir le dossier' not in auth_client.get(BASE).text
    admin.post(f'{url}/relancer/{uid}')
    assert len(envoyes) == 1


def test_liens_formulaires_et_refus(auth_client, app, sample_users):
    admin = connecter(app, 'admin', 'Admin1234')
    assert 'href="/formations/nouvelle"' in auth_client.get(BASE).text
    assert 'href="/formations/collective"' not in auth_client.get(BASE).text
    assert 'href="/formations/collective"' in admin.get(BASE).text
    url = creer(auth_client)
    assert f'href="{url}/corriger"' in admin.get(url).text
    uid = sample_users['salarie_id']
    for revision, choix in enumerate(('ajournement', 'refus')):
        decider(admin, url, choix, revision)
        with pdfplumber.open(BytesIO(admin.get(f'{url}/courrier/{uid}').data)) as document:
            contenu = document.pages[0].extract_text()
            assert choix.capitalize() in contenu
            assert 'pouvez désormais' not in contenu and 'devis' not in contenu
        assert deposer(auth_client, url, uid).status_code == 403
        assert admin.post(url+'/suivi', data=dict(action='prise', revision=revision+1)).status_code == 403


def test_collective_organisateur_non_participant(resp_client, app, sample_users, db):
    admin = connecter(app, 'admin', 'Admin1234')
    sal = connecter(app, 'salarie_test', 'sal123')
    uid, rid = sample_users['salarie_id'], sample_users['responsable_id']
    url = resp_client.post(BASE+'/collective', data=dict(
        DEMANDE, participants=[uid], secteur=sample_users['secteur_id'])).location
    decider(admin, url)
    assert '40,00 €' in admin.get(url).text
    assert 'Certificat de réalisation' not in resp_client.get(url).text
    assert 'Facture à déposer' not in sal.get(url).text
    assert admin.get(f'{url}/courrier/{rid}').status_code == 404
    deposer(sal, url, uid, 'facture')
    deposer(resp_client, url, rid, 'certificat')
    assert not db.execute('SELECT * FROM formation_pieces').fetchall()
    deposer(resp_client, url, rid, 'convention')
    piece = db.execute('SELECT id FROM formation_pieces').fetchone()[0]
    assert sal.get(url+'/piece/'+piece).status_code == 403
    assert admin.get(url+'/piece/'+piece).status_code == 200
    assert sal.post(url+'/facture').status_code == 403
    assert sal.post(f'{url}/relancer/{rid}').status_code == 403


def test_frequence_rappels_automatiques(app):
    # Exécuter un cycle au démarrage sans lancer de fil ni attendre réellement.
    with patch('formations_suivi.threading.Thread') as thread, \
            patch('formations_suivi.rappels_automatiques') as verifier, \
            patch('formations_suivi.time.sleep', side_effect=StopIteration) as attendre:
        demarrer_rappels(app)
        thread.return_value.start.assert_called_once()
        with pytest.raises(StopIteration):
            thread.call_args.kwargs['target']()
        verifier.assert_called_once()
        attendre.assert_called_once_with(6 * 3600)


def test_relance_smtp_et_reprise(auth_client, app, db, sample_users, monkeypatch):
    admin = connecter(app, 'admin', 'Admin1234')
    uid = sample_users['salarie_id']
    url = creer(auth_client, email='test@example.org')
    decider(admin, url)
    db.execute('UPDATE users SET email_notifications_enabled=1 WHERE id=?', (uid,))
    db.commit()
    essais = []

    def smtp(*args):
        essais.append(args)
        return len(essais) >= 3, ''

    monkeypatch.setattr(email_service, 'is_email_configured', lambda: True)
    monkeypatch.setattr(email_service, 'envoyer_email', smtp)
    admin.post(f'{url}/relancer/{uid}')
    assert 'E-mail non envoyé' in admin.get(url).text
    assert 'Ouvrir le dossier' in auth_client.get(BASE).text
    with app.app_context():
        rappels_automatiques(datetime(2026, 3, 5, 8))
        rappels_automatiques(datetime(2026, 3, 5, 13, 59))
        assert len(essais) == 2
        rappels_automatiques(datetime(2026, 3, 5, 14))
        assert len(essais) == 3
        rappels_automatiques(datetime(2026, 3, 5, 20))
    assert len(essais) == 3
    assert 'Programme détaillé' in essais[0][2] and 'Programme détaillé' not in essais[1][2]


def test_document_altere_et_rollback(auth_client, db, app, sample_users, tmp_path):
    admin = connecter(app, 'admin', 'Admin1234')
    uid = sample_users['salarie_id']
    url = creer(auth_client)
    decider(admin, url)
    deposer(auth_client, url, uid)
    piece = db.execute('SELECT id,fichier_path FROM formation_pieces').fetchone()
    chemin = tmp_path / 'documents' / piece['fichier_path']
    chemin.write_bytes(b'PDF altere')
    assert auth_client.get(url+'/piece/'+piece['id']).status_code == 404
    db.execute("""CREATE TRIGGER refus BEFORE INSERT ON formation_pieces
                  BEGIN SELECT RAISE(ABORT, 'erreur simulée'); END""")
    db.commit()
    deposer(auth_client, url, uid)
    assert list(chemin.parent.iterdir()) == [chemin]
    assert db.execute('SELECT count(*) FROM formation_pieces').fetchone()[0] == 1


def reprendre(client, uid, **champs):
    return client.post(BASE+'/reprise', data={**DEMANDE, 'salarie_id': uid, 'etat': 'realisee', **champs})


def test_migration_reprise_preserve_dossiers(db):
    assert db.execute("SELECT statut FROM schema_migrations WHERE version='0099'").fetchone()[0] == 'ok'
    with sqlite3.connect(':memory:') as ancienne:
        import_module('migrations.0095_formations').upgrade(ancienne)
        ancienne.execute("""INSERT INTO formations(demandeur_id,collective,intitule,organisme,objectifs,
            lieu,debut,fin,centiemes,centimes,repas,nuits,commentaire,decision,etat)
            VALUES(1,0,'Exemple','Test','Projet','Centre','2025-01-01','2025-01-02',700,
                   20000,0,0,'','accord','realisee')""")
        migration = import_module('migrations.0099_reprise_formations')
        migration.upgrade(ancienne)
        migration.upgrade(ancienne)
        assert ancienne.execute("""SELECT reprise_par,demander_inscription,demander_fin,decision,etat
                                   FROM formations""").fetchall() == [(None, 1, 1, 'accord', 'realisee')]


@pytest.mark.parametrize('initial,fin', [(False, False), (True, False), (False, True), (True, True)])
def test_reprise_documents_independants(admin_client, app, sample_users, db, monkeypatch, initial, fin):
    sal = connecter(app, 'salarie_test', 'sal123')
    uid = sample_users['salarie_id']
    db.execute("UPDATE users SET email='salarie@example.org',email_notifications_enabled=1 WHERE id=?", (uid,))
    db.commit()
    envoyes = []
    monkeypatch.setattr(email_service, 'is_email_configured', lambda: True)
    monkeypatch.setattr(email_service, 'envoyer_email', lambda *args: (not envoyes.append(args), ''))
    options = {}
    if initial:
        options['demander_inscription'] = 'oui'
    if fin:
        options['demander_fin'] = 'oui'
    r = reprendre(admin_client, uid, email='autre@example.org', **options)
    assert r.status_code == 302
    url = r.location
    ligne = db.execute('SELECT * FROM formations').fetchone()
    assert ligne['demandeur_id'] == uid and ligne['reprise_par'] == sample_users['directeur_id']
    assert ligne['decision'] == 'accord' and ligne['etat'] == 'realisee'
    assert ligne['decision_le'] is None and ligne['decision_par'] is None
    assert admin_client.get(f'{url}/courrier/{uid}').status_code == 404
    assert 'Médiation numérique' in sal.get(BASE).text
    assert 'Vous pouvez vous inscrire' not in sal.get(url).text
    assert ('Relancer Jean' in admin_client.get(url).text) == (initial or fin)
    assert not envoyes
    with app.app_context():
        rappels_automatiques(datetime(2026, 3, 5))
    assert len(envoyes) == int(fin)
    if fin:
        assert envoyes[0][0] == 'salarie@example.org'
        assert 'Facture' in envoyes[0][2] and 'Programme détaillé' not in envoyes[0][2]
    admin_client.post(f'{url}/relancer/{uid}')
    assert len(envoyes) == int(fin) + int(initial or fin)
    for contenu in [sal.get(BASE).text] + [e[2] for e in envoyes[int(fin):]]:
        assert ('Programme détaillé' in contenu) == initial
        assert ('Certificat de réalisation' in contenu) == fin
        assert ('Facture à déposer' in contenu) == fin
    for nature in ('programme', 'certificat', 'facture'):
        deposer(sal, url, uid, nature)
    assert db.execute('SELECT COUNT(*) FROM formation_pieces').fetchone()[0] == 3
    assert 'Facture à déposer' not in sal.get(BASE).text
    assert ('Convention' in sal.get(BASE).text) == initial


def test_reprise_droits_et_formulaires(auth_client, app, db, sample_users):
    admin = connecter(app, 'admin', 'Admin1234')
    resp = connecter(app, 'resp_test', 'resp123')
    compta = connecter(app, 'compta_test', 'compta123')
    uid = sample_users['salarie_id']
    for client in (auth_client, resp):
        assert '/formations/reprise' not in client.get(BASE).text
        assert client.get(BASE+'/reprise').status_code == 403
        assert reprendre(client, uid).status_code == 403
        assert client.post(BASE+'/reprise/collective', data=DEMANDE).status_code == 403
    assert reprendre(compta, uid, etat='invalide').status_code == 422
    assert reprendre(admin, 999999).status_code == 422
    assert not db.execute('SELECT 1 FROM formations').fetchall()
    url = creer(auth_client, etat='realisee', reprise_par=uid, salarie_id=sample_users['directeur_id'],
                decision='accord', demander_fin='non', demander_inscription='non')
    ligne = db.execute('SELECT * FROM formations').fetchone()
    assert ligne['decision'] == 'demandee' and ligne['demandeur_id'] == uid
    assert ligne['reprise_par'] is None and ligne['demander_fin'] and ligne['demander_inscription']
    admin.post('/delegations', data=dict(mission_key='suivi_formations',
                                        delegated_user_id=sample_users['responsable_id']))
    assert resp.get(url).status_code == 404
    for client in (compta, resp, admin):
        assert 'href="/formations/reprise"' in client.get(BASE).text
        page = client.get(BASE+'/reprise').text
        assert 'name="demander_inscription" value="oui" checked' not in page
        assert 'name="demander_fin" value="oui" checked' not in page
        assert 'name="demander_fin"' in page and 'name="demander_inscription"' in page
        dossier = reprendre(client, uid, etat='remboursee', demander_fin='oui').location
        assert 'Remboursée' in client.get(dossier).text
        assert 'Relancer Jean' not in client.get(dossier).text
    admin.post('/delegations', data=dict(mission_key='suivi_formations'))
    assert reprendre(resp, uid).status_code == 403


def test_reprise_compte_et_adresse_facultative(admin_client, db, sample_users):
    uid = sample_users['salarie_id']
    db.execute("UPDATE users SET actif=0 WHERE id=?", (uid,))
    db.commit()
    assert reprendre(admin_client, uid).status_code == 422
    db.execute("UPDATE users SET actif=1, profil='prestataire' WHERE id=?", (uid,))
    db.commit()
    assert reprendre(admin_client, uid).status_code == 422
    db.execute("UPDATE users SET profil='salarie', email='adresse-incomplete' WHERE id=?", (uid,))
    db.commit()
    dossier = reprendre(admin_client, uid, demander_inscription='oui')
    assert dossier.status_code == 302
    assert 'adresse e-mail du compte' in admin_client.get(dossier.location).text
    assert not db.execute('SELECT email FROM formations').fetchone()[0]


def test_reprise_collective_choix_et_echeance(admin_client, app, db, sample_users):
    sal = connecter(app, 'salarie_test', 'sal123')
    resp = connecter(app, 'resp_test', 'resp123')
    uid = sample_users['salarie_id']
    rid = sample_users['responsable_id']
    valeurs = dict(DEMANDE, salarie_id=rid, participants=[uid], secteur=sample_users['secteur_id'],
                   etat='en_cours', demander_fin='oui', fin='2026-03-10')
    url = admin_client.post(BASE+'/reprise/collective', data=valeurs).location
    assert 'Ouvrir le dossier' not in sal.get(BASE).text
    assert 'Relancer' not in admin_client.get(url).text
    assert resp.get(url).status_code == 200
    assert admin_client.post(url+'/corriger', data=dict(DEMANDE, revision=0)).status_code == 302
    assert 'Certificat de réalisation' in sal.get(BASE).text
    assert 'Facture à déposer' not in sal.get(BASE).text
    assert 'Facture à déposer' in resp.get(BASE).text
    assert 'Programme détaillé' not in resp.get(BASE).text
    assert db.execute('SELECT COUNT(*) FROM formation_contacts').fetchone()[0] == 2
