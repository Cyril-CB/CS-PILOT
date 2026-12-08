"""Droits, confidentialité, versions et contexte documentaire (réseau simulé)."""
import importlib
import io
import json
import sqlite3
import uuid

import pytest

from assistant_stockage import decoder


@pytest.fixture(autouse=True)
def sans_reseau(monkeypatch):
    import requests
    def interdit(*args, **kwargs):
        raise AssertionError('Aucun fournisseur réel dans les tests')
    monkeypatch.setattr(requests, 'post', interdit)


def connecter(app, login, password):
    c = app.test_client()
    c.post('/login', data={'login':login,'password':password})
    return c


def doc_data(**extra):
    return {'titre':'Chapitre congés', 'categorie':'RH / Convention collective',
            'resume':'Règles de congés du texte de référence.', 'texte':'# Congés\nTexte synthétique de test.',
            'source':'Éditeur de test', 'version':'2026-12-01', **extra}


def creer_doc(client, **extra):
    r = client.post('/bibliotheque/nouveau', data=doc_data(**extra))
    assert r.status_code == 302, r.get_data(as_text=True)
    return r.location.rsplit('/',1)[-1]


def creer_projet(client, participants=(), **extra):
    r = client.post('/projets', data={'titre':'Séjour familles', 'description':'Organisation partagée.',
        'participants':[str(i) for i in participants], **extra})
    assert r.status_code == 302, r.get_data(as_text=True)
    return r.location.rsplit('/',1)[-1]


def contenu_projet(db, pid):
    row = db.execute('SELECT * FROM projets WHERE id=?',(pid,)).fetchone()
    return row['revision'], decoder(row['contenu'])


@pytest.mark.parametrize('path', ['/bibliotheque','/bibliotheque/nouveau','/projets','/api/assistant/contextes'])
def test_anonyme(client, sample_users, path):
    assert client.get(path).status_code == 302


def test_lecture_et_ecriture_bibliotheque(app, db, sample_users, admin_client):
    did = creer_doc(admin_client)
    resp = connecter(app,'resp_test','resp123')
    compta = connecter(app,'compta_test','compta123')
    sal = connecter(app,'salarie_test','sal123')
    assert resp.get('/bibliotheque/'+did).status_code == 200
    assert resp.post('/bibliotheque/nouveau',data=doc_data()).status_code == 403
    assert resp.post('/bibliotheque/'+did+'/modifier',data=doc_data(revision='1')).status_code == 403
    assert sal.get('/bibliotheque').status_code == 403
    db.execute('UPDATE secteurs SET nom=? WHERE id=?',(' PiLoTaGe ',sample_users['secteur_id']))
    db.commit()
    assert sal.get('/bibliotheque/'+did).status_code == 200
    assert sal.post('/bibliotheque/nouveau',data=doc_data()).status_code == 403
    assert creer_doc(compta,titre='Procédure comptable')
    assert db.execute('SELECT COUNT(*) FROM bibliotheque_documents').fetchone()[0] == 2


def test_prestataire_reste_exclu(prestataire_client):
    for path in ['/bibliotheque','/projets','/api/assistant/contextes']:
        assert prestataire_client.get(path).status_code == 403
    assert prestataire_client.post('/projets',data={'titre':'Non'}).status_code == 403


def test_document_chiffre_echappe_et_versionne(app, db, admin_client):
    did = creer_doc(admin_client,texte='<script>alert("x")</script>\n# Texte')
    row = db.execute('SELECT * FROM bibliotheque_documents WHERE id=?',(did,)).fetchone()
    assert 'Congés' not in row['contenu'] and 'script' not in row['contenu']
    r = admin_client.get('/bibliotheque/'+did)
    assert b'<script>alert' not in r.data and b'&lt;script&gt;' in r.data
    assert admin_client.post('/bibliotheque/'+did+'/modifier',data=doc_data(revision='1',titre='Actualisé')).status_code == 302
    assert admin_client.post('/bibliotheque/'+did+'/modifier',data=doc_data(revision='1',titre='Périmé')).status_code == 409
    row = db.execute('SELECT * FROM bibliotheque_documents WHERE id=?',(did,)).fetchone()
    assert row['revision'] == 2 and decoder(row['contenu'])['titre'] == 'Actualisé'
    md = admin_client.get('/bibliotheque/'+did+'/markdown')
    assert md.status_code == 200 and md.mimetype == 'text/plain'
    assert md.headers['Content-Disposition'].startswith('attachment;')
    assert md.headers['X-Content-Type-Options'] == 'nosniff'
    assert md.headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('extra', [{'titre':''},{'categorie':'RH // vide'},{'texte':'x'*60001},
    {'resume':'r'*1501},{'source':'x'*301},{'texte':'nul\x00texte'}])
def test_document_invalide_atomique(admin_client, db, extra):
    assert admin_client.post('/bibliotheque/nouveau',data=doc_data(**extra)).status_code == 400
    assert db.execute('SELECT COUNT(*) FROM bibliotheque_documents').fetchone()[0] == 0


def test_import_md_borne_et_utf8(admin_client, db):
    data = doc_data(texte='')
    data['fichier']=(io.BytesIO('# Référence\nÉté'.encode()),'chapitre.md')
    r = admin_client.post('/bibliotheque/nouveau', data=data)
    assert r.status_code == 302
    assert decoder(db.execute('SELECT contenu FROM bibliotheque_documents').fetchone()[0])['texte'] == '# Référence\nÉté'
    for content,name in [(b'pdf','faux.pdf'), (b'\xff','invalide.md'), (b'x'*60001,'gros.md')]:
        data = doc_data(texte=''); data['fichier']=(io.BytesIO(content),name)
        assert admin_client.post('/bibliotheque/nouveau',data=data).status_code == 400
    data = doc_data(); data['fichier']=(io.BytesIO(b'texte'),'double.md')
    assert admin_client.post('/bibliotheque/nouveau',data=data).status_code == 400
    assert db.execute('SELECT COUNT(*) FROM bibliotheque_documents').fetchone()[0] == 1


def test_projet_prive_direction_non_ajoutee(app, db, sample_users, resp_client):
    pid = creer_projet(resp_client,[sample_users['salarie_id']])
    directeur = connecter(app,'admin','Admin1234')
    sal = connecter(app,'salarie_test','sal123')
    assert sal.get('/projets/'+pid).status_code == 200
    assert directeur.get('/projets/'+pid).status_code == 404
    assert 'Séjour familles' not in directeur.get('/projets').get_data(as_text=True)
    assert directeur.post('/projets/'+pid,data={'revision':'1','action':'etape','titre':'Intrus'}).status_code == 404
    assert sal.post('/projets/'+pid,data={'revision':'1','action':'parametres','titre':'Vol'}).status_code == 403
    assert sal.post('/projets',data={'titre':'Autre'}).status_code == 403
    brut = db.execute('SELECT contenu FROM projets WHERE id=?',(pid,)).fetchone()[0]
    assert 'familles' not in brut and 'Organisation' not in brut
    assert set(r[0] for r in db.execute('SELECT user_id FROM projet_membres WHERE projet_id=?',(pid,))) == {sample_users['responsable_id'],sample_users['salarie_id']}


def test_contribution_et_planning_sans_agenda_prive(app, db, sample_users, resp_client):
    pid = creer_projet(resp_client,[sample_users['salarie_id']])
    sal = connecter(app,'salarie_test','sal123')
    r = sal.post('/projets/'+pid,data={'revision':'1','action':'etape','titre':'Réunion de préparation',
        'date':'2027-01-12','heure':'10:00','assignee':sample_users['salarie_id']})
    assert r.status_code == 302
    rev,p = contenu_projet(db,pid)
    assert rev == 2 and p['etapes'][0]['assignee'] == sample_users['salarie_id']
    assert db.execute('SELECT COUNT(*) FROM planif_taches').fetchone()[0] == 0
    assert sal.post('/projets/'+pid,data={'revision':'1','action':'etape','titre':'Ancienne page'}).status_code == 409
    assert sal.post('/projets/'+pid,data={'revision':'2','action':'etat_etape','etape_id':p['etapes'][0]['id'],'fait':'1'}).status_code == 302
    assert contenu_projet(db,pid)[1]['etapes'][0]['fait'] is True
    assert sal.post('/projets/'+pid,data={'revision':'3','action':'reference','type':'note','titre':'Document partagé','texte':'Prévoir un accueil.'}).status_code == 302
    assert b'Document partag' in resp_client.get('/projets/'+pid).data


@pytest.mark.parametrize('extra', [{'date':'2027-02-30'},{'heure':'10:00'}, {'date':'2027-01-01','heure':'25:00'}, {'assignee':'999999'}, {'titre':''}])
def test_etape_invalide(resp_client, db, extra):
    pid = creer_projet(resp_client)
    r = resp_client.post('/projets/'+pid,data={'revision':'1','action':'etape','titre':'Étape',**extra})
    assert r.status_code == 400
    assert contenu_projet(db,pid)[1]['etapes'] == []


def test_retrait_participant_coupe_le_projet(app, db, sample_users, resp_client):
    pid = creer_projet(resp_client,[sample_users['salarie_id']])
    sal = connecter(app,'salarie_test','sal123')
    assert sal.get('/projets/'+pid).status_code == 200
    assert resp_client.post('/projets/'+pid,data={'action':'parametres','revision':'1','titre':'Séjour familles',
        'participants':[]}).status_code == 302
    assert sal.get('/projets/'+pid).status_code == 404
    assert sal.post('/projets/'+pid,data={'action':'etape','revision':'2','titre':'Non'}).status_code == 404


def test_references_respectent_les_droits_du_lecteur(app, db, sample_users, admin_client):
    did = creer_doc(admin_client)
    sub = db.execute("INSERT INTO subventions(nom,groupe) VALUES('Subvention confidentielle','en_cours')").lastrowid
    ben = db.execute("INSERT INTO benevoles(nom,groupe) VALUES('Bénévole confidentiel','actif')").lastrowid
    db.commit()
    pid = creer_projet(admin_client,[sample_users['responsable_id'],sample_users['salarie_id']])
    for rev,kind,target in [(1,'bibliotheque',did),(2,'subvention',sub),(3,'benevole',ben)]:
        assert admin_client.post('/projets/'+pid,data={'revision':str(rev),'action':'reference','type':kind,'cible':target}).status_code == 302
    resp=connecter(app,'resp_test','resp123'); sal=connecter(app,'salarie_test','sal123')
    html=resp.get('/projets/'+pid).get_data(as_text=True)
    assert 'Chapitre congés' in html
    assert 'Subvention confidentielle' not in html and 'Bénévole confidentiel' not in html
    html=sal.get('/projets/'+pid).get_data(as_text=True)
    assert 'Chapitre congés' not in html and 'Subvention confidentielle' not in html
    assert resp.post('/projets/'+pid,data={'revision':'4','action':'reference','type':'subvention','cible':sub}).status_code == 403
    assert contenu_projet(db,pid)[0] == 4


@pytest.mark.parametrize('url', ['javascript:alert(1)','http://exemple.fr','https://user:password@exemple.fr','https://exemple.fr/\nsecret','https:\\exemple.fr'])
def test_reference_lien_invalide(resp_client, db, url):
    pid=creer_projet(resp_client)
    r=resp_client.post('/projets/'+pid,data={'revision':'1','action':'reference','type':'lien','titre':'Lien','url':url})
    assert r.status_code == 400
    assert contenu_projet(db,pid)[1]['references'] == []


def test_schema_migration_idempotente_et_rechiffrement(app, db, admin_client):
    migration=importlib.import_module('migrations.0092_espaces_travail')
    vide=sqlite3.connect(':memory:')
    migration.upgrade(vide);migration.upgrade(vide)
    assert vide.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('projets','projet_membres','bibliotheque_documents','espace_preferences','espace_visites')").fetchone()[0] == 5
    vide.close()
    did=creer_doc(admin_client);pid=creer_projet(admin_client)
    migration.upgrade(db)
    from resilience import rechiffrer_parametres, fernet_pour, tables_requises
    assert {'projets','projet_membres','bibliotheque_documents','espace_preferences','espace_visites'} <= tables_requises('0092')
    nouvelle='cle-synthetique-restauration'
    rechiffrer_parametres(db,app.secret_key,nouvelle)
    doc=db.execute('SELECT contenu FROM bibliotheque_documents WHERE id=?',(did,)).fetchone()[0]
    p=db.execute('SELECT contenu FROM projets WHERE id=?',(pid,)).fetchone()[0]
    assert json.loads(fernet_pour(nouvelle).decrypt(doc.encode()))['titre'] == 'Chapitre congés'
    assert json.loads(fernet_pour(nouvelle).decrypt(p.encode()))['titre'] == 'Séjour familles'


def config_ia(app, monkeypatch, fn):
    from utils import save_setting
    with app.app_context(): save_setting('openai_api_key','cle-uniquement-factice')
    monkeypatch.setattr('assistant_agent.appel_json',fn)


def question(client, contextes, rid=None):
    return client.post('/api/assistant/message',json={'message':'Explique ces sources et suggère des idées.',
        'model':'gpt-5.5','request_id':rid or str(uuid.uuid4()),'contextes':contextes})


def test_contextes_selectionnes_frais_cites_et_idempotents(app, db, admin_client, monkeypatch):
    did=creer_doc(admin_client);pid=creer_projet(admin_client)
    calls=[]
    def fournisseur(model,messages):
        calls.append(json.loads(messages[-1]['content']))
        return {'consultations':[],'reponse':'Les sources C1 et C2 aident à préparer le projet.','resume':'Sources consultées.'}
    config_ia(app,monkeypatch,fournisseur)
    rid=str(uuid.uuid4());selection={'documents':[did],'projet':pid}
    r=question(admin_client,selection,rid)
    assert r.status_code == 200, r.json
    assert len(calls) == 1
    assert calls[0]['contextes_selectionnes'][0]['texte'].startswith('# Congés')
    assert calls[0]['contextes_selectionnes'][1]['titre'] == 'Séjour familles'
    assert {s['id'] for s in r.json['messages'][-1]['sources']} == {'C1','C2'}
    assert question(admin_client,selection,rid).status_code == 200 and len(calls) == 1
    assert admin_client.post('/bibliotheque/'+did+'/modifier',data=doc_data(revision='1',texte='Texte actualisé')).status_code == 302
    assert question(admin_client,selection,rid).status_code == 409


def test_deux_chapitres_longs_transmis_integraux(app, admin_client, monkeypatch):
    chapitres = [
        ('# Congés\n' + 'Règles de congés et conditions.\n' * 2100)[:59995] + ' FIN1',
        ('# Durée du travail\n' + 'Repos et horaires prévus.\n' * 2500)[:59995] + ' FIN2',
    ]
    assert [len(chapitre) for chapitre in chapitres] == [60000, 60000]
    ids = [
        creer_doc(admin_client, titre=titre, texte=chapitre)
        for titre, chapitre in zip(['Congés', 'Durée du travail'], chapitres)
    ]
    appels = []

    def fournisseur(model, messages):
        sources = json.loads(messages[-1]['content'])['contextes_selectionnes']
        appels.append([(source['id'], source['texte']) for source in sources])
        return {'consultations': [], 'reponse': 'Voir C1 et C2.', 'resume': 'Deux chapitres.'}

    config_ia(app, monkeypatch, fournisseur)
    r = question(admin_client, {'documents': ids})
    assert r.status_code == 200, r.json
    assert appels == [list(zip(['C1', 'C2'], chapitres))]
    assert [source['id'] for source in r.json['messages'][-1]['sources']] == ['C1', 'C2']


def test_contexte_interdit_ou_trop_grand_sans_appel(app, admin_client, monkeypatch):
    ids = [creer_doc(admin_client, texte='x'*60000) for _ in range(3)]
    pid = creer_projet(admin_client)
    resp_client = connecter(app, 'resp_test', 'resp123')

    def interdit(*args, **kwargs):
        raise AssertionError('Pas d’envoi du contexte interdit')

    config_ia(app, monkeypatch, interdit)
    assert question(resp_client, {'projet': pid}).status_code == 404
    r = question(resp_client, {'documents': ids})
    assert r.status_code == 400
    assert '160 000 caractères' in r.json['error']
    assert question(client=app.test_client(), contextes={'documents': ids}).status_code in (302, 401, 403)
    assert question(connecter(app, 'salarie_test', 'sal123'), {'documents': ids}).status_code == 403
    for selection in [{'documents':['../secret']},{'documents':[str(uuid.uuid4())]*4},{'user_id':1},
                      {'documents':'tout'}, {'projet':0}, {'projet':None}, {'projet':{}}]:
        assert question(resp_client,selection).status_code == 400


def test_retrait_en_cours_reponse_refusee_et_historique_efface(app, db, sample_users, admin_client, monkeypatch):
    pid=creer_projet(admin_client,[sample_users['responsable_id']])
    resp=connecter(app,'resp_test','resp123')
    def fournisseur(model,messages):
        assert admin_client.post('/projets/'+pid,data={'action':'parametres','revision':'1','titre':'Séjour privé'}).status_code == 302
        return {'consultations':[],'reponse':'Ancien contexte C1.','resume':'Ancien projet.'}
    config_ia(app,monkeypatch,fournisseur)
    r=question(resp,{'projet':pid})
    assert r.status_code in (404,409)
    assert resp.get('/api/assistant/etat').json['messages'] == []


def test_modification_document_pendant_appel_refuse_retour(app, admin_client, monkeypatch):
    did=creer_doc(admin_client)
    def fournisseur(model,messages):
        assert admin_client.post('/bibliotheque/'+did+'/modifier',data=doc_data(revision='1',texte='Nouveau contenu')).status_code == 302
        return {'consultations':[],'reponse':'Texte C1.','resume':'Texte.'}
    config_ia(app,monkeypatch,fournisseur)
    assert question(admin_client,{'documents':[did]}).status_code == 409
    assert admin_client.get('/api/assistant/etat').json['messages'] == []


def test_sauvegarde_restauration_des_nouveaux_contenus(app, db, admin_client, tmp_path):
    import database
    import resilience as resilience
    from assistant_stockage import encoder
    did=creer_doc(admin_client);pid=creer_projet(admin_client)
    uid=db.execute('SELECT proprietaire_id FROM projets WHERE id=?',(pid,)).fetchone()[0]
    prefs={'favoris':[], 'briques':['equipe'], 'fige':True}
    db.execute('INSERT INTO espace_preferences(user_id,contenu,jour_equipe) VALUES(?,?,?)',
               (uid,encoder(prefs),'2026-12-07'))
    db.execute('INSERT INTO espace_visites(user_id,jour,endpoint,nombre,derniere) VALUES(?,?,?,?,?)',
               (uid,'2026-12-07','planificateur_bp.planificateur',3,1))
    db.commit()
    source=tmp_path/'source';source.mkdir()
    for repertoire in resilience.REPERTOIRES:(source/repertoire).mkdir()
    resilience.copier_sqlite(database.DATABASE,source/'cspilot.db')
    archive=tmp_path/'espaces.cspbackup'
    bilan=resilience.sauvegarder(source,archive,'phrase-synthetique-restauration',
                                arret_confirme=True,secret_key=app.secret_key)
    assert bilan['ok']
    dest=tmp_path/'restauration'
    key='cle-fictive-restauree'
    assert resilience.restaurer(archive,dest,'phrase-synthetique-restauration',nouvelle_cle=key)['ok']
    with sqlite3.connect(dest/'cspilot.db') as restauree:
        for table,ident,expected in [('bibliotheque_documents',did,'Chapitre congés'),('projets',pid,'Séjour familles')]:
            # table est issue de cette liste fermée de test.
            chiffre=restauree.execute(f'SELECT contenu FROM {table} WHERE id=?',(ident,)).fetchone()[0]
            assert json.loads(resilience.fernet_pour(key).decrypt(chiffre.encode()))['titre']==expected
        chiffre=restauree.execute('SELECT contenu FROM espace_preferences WHERE user_id=?',(uid,)).fetchone()[0]
        assert json.loads(resilience.fernet_pour(key).decrypt(chiffre.encode()))==prefs
        assert restauree.execute('SELECT user_id FROM projet_membres WHERE projet_id=?',(pid,)).fetchone()[0]==uid
        assert restauree.execute('SELECT nombre FROM espace_visites WHERE user_id=?',(uid,)).fetchone()[0]==3


def test_session_et_mot_de_passe_recontroles_dans_transaction(app, db, sample_users):
    from espaces_travail import utilisateur, EspaceErreur
    from flask import session
    uid=sample_users['directeur_id']
    version=db.execute('SELECT session_version FROM users WHERE id=?',(uid,)).fetchone()[0]
    with app.test_request_context():
        session.update(user_id=uid,session_version=version-1)
        with pytest.raises(EspaceErreur) as exc:utilisateur(db)
        assert exc.value.statut==403
        session['session_version']=version
        assert utilisateur(db)['id']==uid
        db.execute('UPDATE users SET force_password_change=1 WHERE id=?',(uid,));db.commit()
        with pytest.raises(EspaceErreur) as exc:utilisateur(db)
        assert exc.value.statut==403


def test_ajout_des_entrees_de_navigation_preserve_la_memoire(admin_client, monkeypatch):
    import interface_flux
    original=interface_flux.carte_pour_utilisateur
    def ancienne_carte(*args,**kwargs):
        carte=original(*args,**kwargs)
        return {key:[g for g in groupes if g['id']!='travail_partage'] for key,groupes in carte.items()}
    with monkeypatch.context() as m:
        m.setattr(interface_flux,'carte_pour_utilisateur',ancienne_carte)
        r=admin_client.post('/api/assistant/memoires',json={'texte':'Je préfère les synthèses courtes.','categorie':'preference'})
        assert r.status_code==200
        ident=r.json['memoires'][0]['id']
    r=admin_client.get('/api/assistant/etat')
    assert r.status_code==200 and [n['id'] for n in r.json['memoires']]==[ident]


def test_reference_subvention_ouvre_la_bonne_annee(app, db, sample_users, monkeypatch):
    from datetime import date
    from flask import session
    from espaces_travail import resoudre_reference
    monkeypatch.setattr('espaces_travail.aujourd_hui',lambda:date(2026,12,7))
    user={'id':sample_users['directeur_id'],'profil':'directeur','secteur_id':None}
    with app.test_request_context():
        session.update(user_id=user['id'],profil='directeur')
        for annee,attendu in [('2027','2027'),('1999','toutes'),('','toutes')]:
            sid=db.execute('INSERT INTO subventions(nom,annee_action) VALUES(?,?)',('Dossier',annee)).lastrowid
            ref=resoudre_reference(db,user,{'type':'subvention','cible':str(sid)})
            assert ref['url']=='/subventions?annee='+attendu


def regler_contexte(client, chapitre='60000', total='160000', action='enregistrer'):
    return client.post('/gestion_cles_api', data={
        'action_contexte': action, 'plafond_chapitre': chapitre, 'plafond_contexte': total,
    })


def test_plafonds_configures_depuis_cles_api_et_appliques_a_l_assistant(
        app, admin_client, monkeypatch):
    comptable_client = connecter(app, 'compta_test', 'compta123')
    docs = [creer_doc(admin_client, texte='x'*12000) for _ in range(2)]
    appels = []

    def fournisseur(modele, messages):
        appels.append(modele)
        return {'consultations': [], 'reponse': 'Voir C1 et C2.', 'resume': 'Test.'}

    config_ia(app, monkeypatch, fournisseur)
    assert regler_contexte(comptable_client, '11000', '40000').status_code == 302
    r = question(admin_client, {'documents': docs})
    assert r.status_code == 400
    assert '11 000 caractères par chapitre' in r.json['error']
    assert appels == []

    assert regler_contexte(admin_client, '12000', '24000').status_code == 302
    r = question(admin_client, {'documents': docs})
    assert r.status_code == 400
    assert '24 000 caractères après mise en forme' in r.json['error']
    assert appels == []

    assert regler_contexte(admin_client, '12000', '25000').status_code == 302
    assert question(admin_client, {'documents': docs}).status_code == 200
    assert len(appels) == 1
    assert regler_contexte(comptable_client, action='defauts').status_code == 302
    from espaces_travail import LIMITES_CONTEXTE_DEFAUT, limites_contexte
    with app.app_context():
        assert limites_contexte() == LIMITES_CONTEXTE_DEFAUT


def test_plafonds_proteges_et_valides_atomiquement(
        app, prestataire_client):
    from espaces_travail import limites_contexte

    admin_client = connecter(app, 'admin', 'Admin1234')
    resp_client = connecter(app, 'resp_test', 'resp123')
    auth_client = connecter(app, 'salarie_test', 'sal123')

    def plafonds_enregistres():
        with app.app_context():
            return limites_contexte()

    assert regler_contexte(admin_client, '30000', '150000').status_code == 302
    assert plafonds_enregistres() == (30000, 150000)
    for client in (app.test_client(), resp_client, auth_client, prestataire_client):
        r = regler_contexte(client, '25000', '120000')
        assert r.status_code == 302
        assert r.location != '/gestion_cles_api'
        assert plafonds_enregistres() == (30000, 150000)

    for chapitre, total in [('60001', '160000'), ('60000', '240001'),
                            ('30000', '29999'), ('0', '20000'),
                            ('1.5', '40000'), (['10000', '20000'], '120000')]:
        assert regler_contexte(admin_client, chapitre, total).status_code == 302
        assert plafonds_enregistres() == (30000, 150000)
    assert regler_contexte(admin_client, action=['defauts', 'enregistrer']).status_code == 302
    assert plafonds_enregistres() == (30000, 150000)


def test_plafonds_corrompus_repli_sur_defaut(app):
    from espaces_travail import ASSISTANT_LIMITES_CONTEXTE, LIMITES_CONTEXTE_DEFAUT, limites_contexte
    from utils import save_setting
    with app.app_context():
        save_setting(ASSISTANT_LIMITES_CONTEXTE, '16000:abcdef')
        assert limites_contexte() == LIMITES_CONTEXTE_DEFAUT
