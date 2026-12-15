"""Visibilité et périmètre du suivi mensuel des congés."""
from datetime import date

from interface_flux import carte_pour_utilisateur

URL = '/historique_conges_equipe'


def _salarie(db, nom, secteur=None, responsable=None, actif=1):
    return db.execute("""
        INSERT INTO users(nom,prenom,login,password,profil,secteur_id,responsable_id,actif)
        VALUES(?,'Fictif',?,'inutilisable','salarie',?,?,?)
    """, (nom, 'test-' + nom, secteur, responsable, actif)).lastrowid


def _demande(db, uid, statut='validee', debut='2026-07-01', fin='2026-07-04'):
    db.execute("""
        INSERT INTO demandes_conges(user_id,type_conge,date_demande,date_debut,date_fin,
                                   nb_jours,motif_demande,motif_refus,statut)
        VALUES(?,'Congé payé','2026-05-01',?,?,2,'Motif personnel de test',
               'Motif de refus privé de test',?)
    """, (uid, debut, fin, statut))


def test_historique_tous_statuts_seulement_equipe_et_sans_motif(
        resp_client, db, sample_users):
    sid = sample_users['secteur_id']
    rid = sample_users['responsable_id']
    autre = db.execute("INSERT INTO secteurs(nom) VALUES('Autre secteur synthétique')").lastrowid
    noms = ['ValideeTest', 'DirectionTest', 'RefuseeTest', 'AttenteTest']
    cas = [(_salarie(db, noms[0], sid), 'validee'),
           (_salarie(db, noms[1], autre, rid), 'en_attente_direction'),
           (_salarie(db, noms[2], sid), 'refusee'),
           (_salarie(db, noms[3], sid), 'en_attente_responsable')]
    for uid, statut in cas:
        _demande(db, uid, statut, debut='2026-06-30', fin='2026-07-04')
    hors = _salarie(db, 'HorsPerimetreTest', secteur=autre)
    _demande(db, hors)
    _salarie(db, 'SansSecteurTest')
    _salarie(db, 'InactifTest', secteur=sid, actif=0)
    _salarie(db, 'SansDemandeTest', secteur=sid)
    futur = _salarie(db, 'MoisSuivantTest', secteur=sid)
    _demande(db, futur, debut='2026-08-01', fin='2026-08-03')
    _demande(db, rid)
    db.execute("""INSERT INTO variables_paie(user_id,mois,annee,heures_supps,hs_deduites_compteur)
                  VALUES(?,7,2026,999.5,1)""", (cas[0][0],))
    db.commit()

    r = resp_client.get(URL + '?mois=2026-07&secteur_id=' + str(autre))
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'no-store' in r.headers['Cache-Control']
    demandes, sans_demande = html.split('<h2>Sans demande de congés')
    assert all(n in demandes and n not in sans_demande for n in noms)
    assert 'SansDemandeTest' in sans_demande and 'MoisSuivantTest' in sans_demande
    assert all(n not in html for n in ('HorsPerimetreTest', 'SansSecteurTest', 'InactifTest',
                                       'Motif personnel', 'Motif de refus privé', '999.5'))
    assert '2026-05-01' in demandes and '2026-08-01' not in demandes
    for statut in ('Validée', 'Refusée', 'En attente du responsable',
                    'En attente de validation finale'):
        assert statut in demandes


def test_retrait_du_rattachement_actualise_le_perimetre(resp_client, db, sample_users):
    rid = sample_users['responsable_id']
    db.execute('UPDATE users SET secteur_id=NULL WHERE id=?', (rid,))
    uid = _salarie(db, 'RattacheTest', responsable=rid)
    voisin = _salarie(db, 'SansLienTest')
    _demande(db, uid)
    _demande(db, voisin)
    db.commit()
    assert b'RattacheTest' in resp_client.get(URL + '?mois=2026-07').data
    assert b'SansLienTest' not in resp_client.get(URL + '?mois=2026-07').data
    db.execute('UPDATE users SET responsable_id=NULL WHERE id=?', (uid,))
    db.commit()
    assert b'RattacheTest' not in resp_client.get(URL + '?mois=2026-07').data


def test_liens_menu_et_validation(resp_client, app, sample_users, menu_classique):
    assert f'href="{URL}"'.encode() in resp_client.get('/validation_demandes_recup').data
    assert f'href="{URL}"'.encode() in resp_client.get('/dashboard', follow_redirects=True).data
    with app.test_request_context('/'):
        carte = carte_pour_utilisateur('responsable', sample_users['responsable_id'])
    chemins = {p['lien'] for g in carte['zones'] for p in g['pages']}
    assert URL in chemins
    assert '/historique_demandes_recup' not in chemins
    assert resp_client.get('/historique_demandes_recup').status_code == 302
    assert resp_client.post(URL).status_code == 405


def test_pages_refusees_hors_profil_responsable(app, auth_client, sample_users):
    assert auth_client.get(URL).status_code == 302
    assert app.test_client().get(URL).headers['Location'].startswith('/login')


def test_mois_invalide_retombe_sur_le_mois_courant(resp_client, monkeypatch):
    monkeypatch.setattr('blueprints.recup.aujourd_hui', lambda: date(2026, 12, 15))
    r = resp_client.get(URL + '?mois=2026-13')
    assert r.status_code == 200 and b'value="2026-12"' in r.data
    assert b'Mois invalide' in r.data
