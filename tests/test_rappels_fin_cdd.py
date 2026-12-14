"""Dates civiles, périmètre, affichage, acquittement et SMTP simulé."""
from datetime import date, datetime
from unittest.mock import Mock

import pytest

from access_log import ACTION_CONSIGNE_FIN_CDD, ACTION_MAIL_FIN_CDD
from app_options import set_option_bool
from rappels_fin_cdd import rappels, rappels_automatiques
from tests.test_fiches_versions import client_role

VEILLE = date(2026, 12, 14)
FIN = date(2026, 12, 15)


def ajouter(db, uid, type_contrat='CDD', debut='2026-12-10', fin='2026-12-15'):
    cur = db.execute('INSERT INTO contrats (user_id,type_contrat,date_debut,date_fin) VALUES (?,?,?,?)',
                     (uid, type_contrat, debut, fin))
    db.commit()
    return cur.lastrowid


@pytest.fixture
def cdd(db, sample_users):
    return ajouter(db, sample_users['salarie_id'])


@pytest.fixture
def horloge(monkeypatch):
    jour = [VEILLE]
    for module in ('blueprints.accueil', 'blueprints.espace', 'dashboard_actions'):
        monkeypatch.setattr(f'{module}.aujourd_hui', lambda: jour[0])
    return jour


def test_fenetre_incluse_dans_le_contrat_et_uniquement_cdd(db, sample_users, cdd):
    uid = sample_users['salarie_id']
    court = ajouter(db, uid, 'CDD', '2026-12-15')
    ajouter(db, uid, 'CDI')
    ajouter(db, uid, 'CDD', fin=None)
    ajouter(db, uid, 'CDD', fin='2026-12-12')
    ajout_annuel = ajouter(db, uid, 'CDD_REMPLACEMENT', '2025-12-15')
    assert not rappels(db, date(2026, 12, 13))
    assert {r['contrat_id'] for r in rappels(db, VEILLE)} == {cdd, ajout_annuel}
    assert {r['contrat_id'] for r in rappels(db, FIN)} == {cdd, court, ajout_annuel}
    assert not rappels(db, date(2026, 12, 16))


@pytest.mark.parametrize('mode,route', [('classique','/dashboard_responsable'),
                                        ('flux','/accueil'), ('espace','/espace')])
def test_accueils_confirmation_ne_signe_pas(app, db, sample_users, cdd, horloge, mode, route):
    with app.app_context():
        set_option_bool('interface_sans_menu_active', mode == 'flux')
        set_option_bool('espace_vivant_actif', mode == 'espace')
    client = client_role(app, sample_users, 'responsable')
    page = client.get('/dashboard', follow_redirects=True)
    assert page.request.path == route
    assert 'Fin de CDD : Jean Martin' in page.text
    assert 'se termine demain' in page.text
    horloge[0] = FIN
    assert 'se termine aujourd’hui' in client.get(route).text
    for _ in range(2):
        r = client.post('/confirmer_consigne_fin_cdd', data={'contrat_id': cdd,'date_fin': FIN.isoformat()},
                        follow_redirects=True)
        assert r.request.path == route
        assert 'Fin de CDD : Jean Martin' not in r.text
    journal = db.execute('SELECT user_id,cible_id,details FROM journal_actions WHERE action=?',
                         (ACTION_CONSIGNE_FIN_CDD,)).fetchall()
    assert [tuple(row) for row in journal] == [(sample_users['responsable_id'], cdd, FIN.isoformat())]
    assert db.execute('SELECT COUNT(*) FROM validations').fetchone()[0] == 0


def test_perimetre_relatif_au_responsable_et_date_courante(app, db, sample_users, cdd, horloge):
    from werkzeug.security import generate_password_hash
    cur = db.execute("""INSERT INTO users (nom,prenom,profil,secteur_id,login,password)
                         VALUES ('Responsable','Autre','responsable',?,'autre',?)""",
                     (sample_users['secteur_id'], generate_password_hash('mdp-test')))
    autre_id = cur.lastrowid
    db.commit()
    autre = app.test_client()
    autre.post('/login', data={'login':'autre','password':'mdp-test'})
    salarie = client_role(app, sample_users, 'salarie')
    titulaire = client_role(app, sample_users, 'responsable')
    assert {r['responsable_id'] for r in rappels(db, VEILLE)} == {sample_users['responsable_id']}
    donnees = {'contrat_id': cdd,'date_fin': FIN.isoformat()}
    assert 'Fin de CDD : Jean Martin' not in autre.get('/dashboard',follow_redirects=True).text
    assert salarie.post('/confirmer_consigne_fin_cdd',data=donnees).status_code == 403
    assert autre.post('/confirmer_consigne_fin_cdd',data=donnees).status_code == 303
    assert titulaire.post('/confirmer_consigne_fin_cdd',data={**donnees,'date_fin':'2026-12-10'}).status_code == 303
    horloge[0] = date(2026,12,16)
    assert titulaire.post('/confirmer_consigne_fin_cdd',data=donnees).status_code == 303
    assert db.execute('SELECT COUNT(*) FROM journal_actions WHERE action=?',(ACTION_CONSIGNE_FIN_CDD,)).fetchone()[0] == 0
    db.execute('UPDATE users SET responsable_id=NULL WHERE id=?',(sample_users['salarie_id'],))
    db.commit()
    assert {r['responsable_id'] for r in rappels(db, VEILLE)} == {sample_users['responsable_id'], autre_id}


def test_mails_deux_jours_maximum_et_destinataire(app, db, sample_users, cdd, monkeypatch):
    resp = sample_users['responsable_id']
    db.execute("UPDATE users SET email='responsable@example.invalid, tiers@example.invalid' WHERE id=?",(resp,))
    db.execute("UPDATE users SET email='salarie@example.invalid' WHERE id=?",(sample_users['salarie_id'],))
    db.commit()
    monkeypatch.setattr('rappels_fin_cdd.email_service.is_email_configured',lambda:True)
    mail = Mock(side_effect=[(False, 'SMTP fictif'), (True, 'OK')])
    monkeypatch.setattr('rappels_fin_cdd.email_service.envoyer_email',mail)
    with app.app_context():
        rappels_automatiques(lambda: datetime(2026,12,14,8))
    assert not mail.called
    db.execute("UPDATE users SET email='responsable@example.invalid' WHERE id=?",(resp,))
    db.commit()
    with app.app_context():
        for jour in [13,14,14,15,15,16]:
            rappels_automatiques(lambda: datetime(2026,12,jour,9))
    assert mail.call_count == 2
    for appel, echeance in zip(mail.call_args_list, ('demain','aujourd’hui')):
        email, sujet, corps = appel.args
        assert email == 'responsable@example.invalid' and echeance in corps
        assert 'Jean' not in corps and 'Martin' not in corps
    assert db.execute('SELECT COUNT(*) FROM journal_actions WHERE action=?',(ACTION_MAIL_FIN_CDD,)).fetchone()[0] == 2


def test_mails_coupes_apres_consigne_ou_smtp_incomplet(app, db, sample_users, cdd, horloge, monkeypatch):
    db.execute("UPDATE users SET email='responsable@example.invalid' WHERE id=?",
               (sample_users['responsable_id'],))
    db.commit()
    mail = Mock(return_value=(True,'OK'))
    monkeypatch.setattr('rappels_fin_cdd.email_service.envoyer_email', mail)
    monkeypatch.setattr('rappels_fin_cdd.email_service.is_email_configured', lambda: False)
    with app.app_context():
        rappels_automatiques(lambda: datetime(2026,12,14,9))
    assert not mail.called
    client = client_role(app, sample_users, 'responsable')
    client.post('/confirmer_consigne_fin_cdd',data={'contrat_id':cdd,'date_fin':FIN.isoformat()})
    monkeypatch.setattr('rappels_fin_cdd.email_service.is_email_configured', lambda: True)
    with app.app_context():
        rappels_automatiques(lambda: datetime(2026,12,14,10))
        rappels_automatiques(lambda: datetime(2026,12,15,9))
    assert not mail.called
