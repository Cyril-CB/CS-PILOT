"""Accueil expérimental : cohorte exacte, temporalité et données personnelles."""
from datetime import date, timedelta
import json

import pytest

from app_options import set_option_bool
from assistant_stockage import decoder
import espace_vivant as espace


@pytest.fixture
def vivant(app, monkeypatch):
    with app.app_context(): set_option_bool('espace_vivant_actif',True)
    jour=date(2026,12,7)
    monkeypatch.setattr(espace,'aujourd_hui',lambda:jour)
    monkeypatch.setattr('blueprints.espace.aujourd_hui',lambda:jour)
    return jour


def connexion(app,login,password):
    c=app.test_client();c.post('/login',data={'login':login,'password':password});return c


def test_desactive_par_defaut_et_anonyme(app, admin_client):
    with app.app_context():
        from app_options import get_option_bool
        assert get_option_bool('espace_vivant_actif') is False
    assert admin_client.get('/espace').status_code == 302
    assert admin_client.get('/api/espace/etat').status_code == 403
    c=app.test_client()
    assert c.get('/espace').status_code == 302
    assert c.post('/api/espace/preferences',json={}).status_code == 302


@pytest.mark.parametrize('login,password', [('admin','Admin1234'),('resp_test','resp123'),('compta_test','compta123')])
def test_profils_de_gestion_accueil_et_modules(app, sample_users, vivant, login,password):
    c=connexion(app,login,password)
    r=c.get('/dashboard',follow_redirects=True)
    assert r.status_code == 200 and b'id="espaceVivant"' in r.data
    assert b'data-bonjour="1"' in r.data
    assert b'data-bonjour="0"' in c.get('/espace').data
    data=c.get('/api/espace/etat').json
    assert len(data['briques'])>=4 and data['equipe_a_voir'] is True
    normal=c.get('/projets')
    cadre=c.get('/projets',headers={'Sec-Fetch-Dest':'iframe'})
    assert b'class="espace-module"' in cadre.data and b'id="sidebar"' not in cadre.data
    assert b'id="sidebar"' in normal.data
    assert b'class="ev-briques"' in r.data and b'id="evFiger"' in r.data


def test_pilotage_et_salarie_delegue_hors_pilotage(app, db, sample_users, vivant):
    from blueprints.delegations import save_benevoles_delegations
    with app.app_context(): save_benevoles_delegations([sample_users['salarie_id']],sample_users['directeur_id'])
    c=connexion(app,'salarie_test','sal123')
    r=c.get('/dashboard',follow_redirects=True)
    assert b'id="sidebar"' in r.data and b'id="espaceVivant"' not in r.data and b'id="flxSocle"' not in r.data
    assert c.get('/api/espace/etat').status_code == 403
    db.execute('UPDATE secteurs SET nom=? WHERE id=?',(' PiloTage ',sample_users['secteur_id']));db.commit()
    r=c.get('/dashboard',follow_redirects=True)
    assert b'id="espaceVivant"' in r.data
    d=c.get('/api/espace/etat').json
    endpoints={p['endpoint'] for g in d['menu']['groupes'] for p in g['pages']}
    assert 'assistant_bp.assistant' in endpoints and 'espaces_bp.bibliotheque' in endpoints
    assert 'benevoles_bp.gestion_benevoles' in {p['endpoint'] for p in d['menu']['fixes']}
    assert 'presence_effectif_bp.presence_effectif' in endpoints
    assert 'presence_effectif_bp.presence_effectif' in {p['endpoint'] for p in d['menu']['fixes']}
    assert 'subventions_bp.gestion_subventions' not in endpoints and 'factures_bp.liste_factures' not in endpoints
    assert not any(b['id']=='subvention' for b in d['briques'])
    assert c.get('/gestion_factures',follow_redirects=False).status_code != 200


@pytest.mark.parametrize('ua', ['Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Mobile', 'Mozilla/5.0 (Linux; Android) Mobi'])
def test_telephone_classique_et_prestataire(app, sample_users, vivant, ua):
    c=connexion(app,'admin','Admin1234')
    c.environ_base['HTTP_USER_AGENT']=ua
    r=c.get('/dashboard',follow_redirects=True)
    assert b'id="sidebar"' in r.data and b'id="espaceVivant"' not in r.data
    assert c.get('/api/espace/etat').status_code == 403


def test_prestataire_ne_bascule_pas(vivant, prestataire_client):
    assert prestataire_client.get('/api/espace/etat').status_code == 403
    r=prestataire_client.get('/dashboard',follow_redirects=True)
    assert b'id="espaceVivant"' not in r.data


def test_equipes_uniquement_perimetre_sans_motif(app, db, sample_users, sample_contrat, sample_planning, vivant):
    db.execute('INSERT INTO contrats(user_id,type_contrat,date_debut) VALUES(?,?,?)',
               (sample_users['responsable_id'],'CDI','2000-01-01'))
    autre=db.execute("INSERT INTO users(nom,prenom,login,password,profil) VALUES('Hors secteur','Secret','autre','hash','salarie')").lastrowid
    db.execute('INSERT INTO contrats(user_id,type_contrat,date_debut) VALUES(?,?,?)',(autre,'CDI','2000-01-01'))
    db.execute('''INSERT INTO absences(user_id,motif,date_debut,date_fin,jours_ouvres,commentaire,saisi_par)
        VALUES(?,?,?,?,?,?,?)''',(sample_users['salarie_id'],'Maladie',vivant.isoformat(),vivant.isoformat(),1,'Diagnostic confidentiel',sample_users['directeur_id']))
    db.commit()
    c=connexion(app,'resp_test','resp123')
    data=c.get('/api/espace/etat').json
    equipe=data['equipe']
    assert {p['nom'] for p in equipe['personnes']} == {'Marie Dupont','Jean Martin'}
    assert next(p for p in equipe['personnes'] if p['nom']=='Jean Martin')['absent'] is True
    serialise=json.dumps(equipe,ensure_ascii=False)
    assert 'Maladie' not in serialise and 'Diagnostic' not in serialise and 'Secret' not in serialise
    # Pilotage dispose de la même synthèse sobre, pas des détails RH.
    db.execute('UPDATE secteurs SET nom=? WHERE id=?',('Pilotage',sample_users['secteur_id']));db.commit()
    s=connexion(app,'salarie_test','sal123')
    html=s.get('/espace/equipe').get_data(as_text=True)
    assert 'Absence signalée' in html and 'Diagnostic confidentiel' not in html and 'Hors secteur' not in html


def test_jour_equipe_personnel_et_controle_date(app, admin_client, vivant):
    assert admin_client.get('/api/espace/etat').json['equipe_a_voir'] is True
    assert admin_client.post('/api/espace/equipe-vue',json={'jour':'2026-12-06'}).status_code == 409
    assert admin_client.post('/api/espace/equipe-vue',json={'jour':vivant.isoformat(),'user_id':2}).status_code == 409
    assert admin_client.post('/api/espace/equipe-vue',json={'jour':vivant.isoformat()}).status_code == 200
    assert admin_client.get('/api/espace/etat').json['equipe_a_voir'] is False
    autre=connexion(app,'resp_test','resp123')
    assert autre.get('/api/espace/etat').json['equipe_a_voir'] is True


def test_preferences_et_visites_sans_texte_ni_ids(app, db, sample_users, vivant):
    db.execute('UPDATE secteurs SET nom=? WHERE id=?',('Pilotage',sample_users['secteur_id']));db.commit()
    c=connexion(app,'salarie_test','sal123')
    body={'favoris':['planificateur_bp.planificateur'],'briques':['equipe'],'fige':True,'masques':[]}
    assert c.post('/api/espace/preferences',json=body).status_code == 200
    assert c.get('/api/espace/etat').json['preferences'] == body
    row=db.execute('SELECT contenu FROM espace_preferences WHERE user_id=?',(sample_users['salarie_id'],)).fetchone()
    assert 'planificateur' not in row[0] and decoder(row[0])==body
    for mauvais in [dict(body,favoris=['subventions_bp.gestion_subventions']),dict(body,user_id=1),dict(body,briques=['../x']),dict(body,fige='oui')]:
        assert c.post('/api/espace/preferences',json=mauvais).status_code in (400,403)
    assert c.post('/api/espace/visite',json={'endpoint':'planificateur_bp.planificateur'}).status_code==200
    assert c.post('/api/espace/visite',json={'endpoint':'planificateur_bp.planificateur'}).status_code==200
    assert db.execute('SELECT nombre FROM espace_visites WHERE user_id=?',(sample_users['salarie_id'],)).fetchone()[0]==1
    assert c.post('/api/espace/visite',json={'endpoint':'subventions_bp.gestion_subventions'}).status_code==403
    assert c.post('/api/espace/visite',json={'endpoint':'planificateur_bp.planificateur','query':'secret'}).status_code==400
    assert c.post('/api/espace/visite',json={'endpoint':{'sql':'x'}}).status_code==403


def test_favoris_roulants_30_jours_et_retrait(app, db, sample_users, admin_client, vivant):
    uid=sample_users['directeur_id'];endpoint='planificateur_bp.planificateur'
    db.execute('INSERT INTO espace_visites(user_id,jour,endpoint,nombre,derniere) VALUES(?,?,?,?,?)',
               (uid,(vivant-timedelta(days=29)).isoformat(),endpoint,3,1))
    db.execute('INSERT INTO espace_visites(user_id,jour,endpoint,nombre,derniere) VALUES(?,?,?,?,?)',
               (uid,(vivant-timedelta(days=30)).isoformat(),'infos_salaries_bp.infos_salaries',100,1));db.commit()
    d=admin_client.get('/api/espace/etat').json
    assert [p['endpoint'] for p in d['menu']['favoris']] == [endpoint]
    body={'favoris':[],'briques':[],'fige':False,'masques':[endpoint]}
    assert admin_client.post('/api/espace/preferences',json=body).status_code==200
    assert admin_client.get('/api/espace/etat').json['menu']['favoris']==[]
    assert admin_client.post('/api/espace/visite',json={'endpoint':endpoint}).status_code==200
    assert db.execute('SELECT COUNT(*) FROM espace_visites WHERE user_id=? AND jour<?',(uid,(vivant-timedelta(days=29)).isoformat())).fetchone()[0]==0


@pytest.mark.parametrize('day,period',[(1,0),(8,0),(9,1),(16,1),(17,2),(24,2),(25,3),(31,3)])
def test_temporalite_calendaire(day,period):
    assert espace.temporalite(date(2027,1,day))['periode']==period


def test_weekend_pas_de_faux_horaires(app, db, sample_users):
    with app.test_request_context():
        from flask import session
        session['user_id']=sample_users['responsable_id']
        u=db.execute('SELECT id,profil,secteur_id FROM users WHERE id=?',(sample_users['responsable_id'],)).fetchone()
        d=espace.equipe_du_jour(db,u,date(2026,12,6))
        assert d['personnes']==[] and 'Week-end' in d['message']


def test_retour_classique_et_reactivation_independante(app, admin_client, vivant):
    with app.app_context(): set_option_bool('interface_sans_menu_active',False)
    assert admin_client.get('/espace').status_code==200
    assert admin_client.post('/api/interface/basculer',json={'actif':False}).status_code==200
    r=admin_client.get('/dashboard',follow_redirects=True)
    assert b'id="sidebar"' in r.data and b'Essayer la nouvelle interface' in r.data
    assert admin_client.post('/api/interface/basculer',json={'actif':True}).status_code==200
    assert b'id="espaceVivant"' in admin_client.get('/dashboard',follow_redirects=True).data


def test_csrf_garde_sur_nouvelles_mutations(app, admin_client, vivant):
    app.config['WTF_CSRF_ENABLED']=True
    try:
        assert admin_client.post('/api/espace/equipe-vue',json={'jour':vivant.isoformat()}).status_code==302
        assert admin_client.get('/api/espace/etat').status_code==302
    finally:
        app.config['WTF_CSRF_ENABLED']=False


def test_preferences_nettoyees_apres_changement_de_droits(app, db, sample_users, admin_client, vivant):
    pref={'favoris':['infos_salaries_bp.infos_salaries'],'briques':['paie'],'fige':True,'masques':[]}
    assert admin_client.post('/api/espace/preferences',json=pref).status_code==200
    db.execute('UPDATE secteurs SET nom=? WHERE id=?',('Pilotage',sample_users['secteur_id']))
    db.execute("UPDATE users SET profil='salarie',secteur_id=? WHERE id=?",(sample_users['secteur_id'],sample_users['directeur_id']));db.commit()
    prefs=admin_client.get('/api/espace/etat').json['preferences']
    assert prefs['favoris']==[] and prefs['briques']==[]
    assert admin_client.post('/api/espace/preferences',json=prefs).status_code==200


@pytest.mark.parametrize('cas,statut,horaires', [
    ('jour_libre', 'Ne travaille pas aujourd’hui', ''),
    ('jour_libre_conforme', 'Ne travaille pas aujourd’hui', ''),
    ('planning_manquant', 'Sans horaire renseigné', ''),
    ('planning_futur', 'Sans horaire renseigné', ''),
    ('planning_partiel', 'Sans horaire renseigné', ''),
    ('previsionnel', 'Planning prévisionnel', '08:30–12:00'),
    ('saisie_reelle', 'Horaires renseignés', '18:00–20:00'),
])
def test_equipe_distingue_jour_non_travaille_et_planning_manquant(
        app, db, sample_users, sample_contrat, sample_planning, vivant, cas, statut, horaires):
    uid = sample_users['salarie_id']
    if cas == 'planning_manquant':
        db.execute('DELETE FROM planning_theorique WHERE user_id = ?', (uid,))
    elif cas == 'planning_futur':
        db.execute("UPDATE planning_theorique SET date_debut_validite = '2027-01-01' WHERE user_id = ?", (uid,))
    elif cas != 'previsionnel':
        db.execute("""UPDATE planning_theorique SET lundi_matin_debut = ?, lundi_matin_fin = NULL,
                   lundi_aprem_debut = NULL, lundi_aprem_fin = NULL WHERE user_id = ?""",
                   ('08:30' if cas == 'planning_partiel' else None, uid))
    if cas == 'jour_libre_conforme':
        db.execute("""INSERT INTO heures_reelles(user_id, date, declaration_conforme)
                      VALUES (?, ?, 1)""", (uid, vivant.isoformat()))
    elif cas == 'saisie_reelle':
        db.execute("""INSERT INTO heures_reelles(user_id, date, heure_debut_soir, heure_fin_soir)
                      VALUES (?, ?, '18:00', '20:00')""", (uid, vivant.isoformat()))
    db.commit()

    client = connexion(app, 'resp_test', 'resp123')
    r = client.get('/api/espace/etat')
    assert r.status_code == 200
    personne, = r.json['equipe']['personnes']
    assert personne['statut'] == statut and not personne['absent']
    if horaires:
        assert horaires in personne['horaires']
    else:
        assert personne['horaires'] == ''
    assert statut in client.get('/espace/equipe').get_data(as_text=True)
