"""L'option du centre ne bloque que le dépôt des demandes de congés."""
from io import BytesIO

import pytest

from app_options import OPTION_DEFINITIONS, get_option_bool, set_option_bool


OPTION = 'demandes_conges_en_ligne'
DATES = {'date_debut': '2026-07-06', 'date_fin': '2026-07-06'}
CONGE = {**DATES, 'type_conge': 'Congé payé'}


@pytest.fixture(autouse=True)
def sans_smtp(monkeypatch):
    monkeypatch.setattr('blueprints.recup.is_email_configured', lambda: False)


@pytest.fixture
def papier(app):
    with app.app_context():
        set_option_bool(OPTION, False)


@pytest.fixture
def connecter(app, sample_users):
    identifiants = {
        'directeur': ('admin', 'Admin1234'),
        'comptable': ('compta_test', 'compta123'),
        'responsable': ('resp_test', 'resp123'),
        'salarie': ('salarie_test', 'sal123'),
    }

    def connexion(profil):
        login, password = identifiants[profil]
        client = app.test_client()
        client.post('/login', data={'login': login, 'password': password}, follow_redirects=True)
        return client

    return connexion


def test_option_active_par_defaut_enregistrement_et_reactivation(connecter, app, db):
    admin_client, auth_client = connecter('directeur'), connecter('salarie')
    with app.app_context():
        assert get_option_bool(OPTION) is True
    assert auth_client.get('/demande_conge').status_code == 200
    assert f'name="{OPTION}" value="1" checked' in admin_client.get('/administration/options').text
    autres_options = {k: '1' for k, v in OPTION_DEFINITIONS.items() if k != OPTION and v['default']}
    assert admin_client.post('/administration/options', data=autres_options).status_code == 302
    assert auth_client.get('/demande_conge').location.endswith('/mes_demandes_conges')
    assert admin_client.post('/administration/options', data={**autres_options, OPTION: '1'}).status_code == 302
    auth_client.post('/demande_conge', data=CONGE)
    assert db.execute('SELECT COUNT(*) FROM demandes_conges').fetchone()[0] == 1


@pytest.mark.parametrize('profil', ['auth_client', 'resp_client', 'comptable_client', 'admin_client'])
def test_option_bloque_acces_direct_et_post_et_garde_historique(papier, profil, request, db):
    client = request.getfixturevalue(profil)
    for action in (client.get, client.post):
        response = action('/demande_conge', **({'data': CONGE} if action == client.post else {}),
                          follow_redirects=True)
        assert response.status_code == 200
        assert response.request.path == '/mes_demandes_conges'
        assert 'se font sur papier' in response.text
        assert 'href="/demande_conge"' not in response.text
    assert db.execute('SELECT COUNT(*) FROM demandes_conges').fetchone()[0] == 0
    assert db.execute('SELECT COUNT(*) FROM absences').fetchone()[0] == 0


def test_option_relue_sous_verrou_pour_un_ancien_formulaire(papier, auth_client, db, monkeypatch):
    def lecture_concurrente(cle, *, conn=None):
        return True if conn is None else get_option_bool(cle, conn=conn)

    monkeypatch.setattr('blueprints.recup.get_option_bool', lecture_concurrente)
    response = auth_client.post('/demande_conge', data=CONGE, follow_redirects=True)
    assert 'se font sur papier' in response.text
    assert db.execute('SELECT COUNT(*) FROM demandes_conges').fetchone()[0] == 0


def test_recherche_et_actions_rapides_ne_proposent_plus_de_conge(papier, connecter):
    auth_client, resp_client, admin_client = (connecter(p) for p in ('salarie', 'responsable', 'directeur'))
    classique = auth_client.get('/mes_demandes_conges').text
    assert 'href="/demande_conge"' not in classique
    assert 'href="/demande_recup"' in classique
    responsable = resp_client.get('/mon-espace').text
    assert 'action="/demande_recup"' in responsable
    assert 'data-flx-mode="conge"' not in responsable
    assert 'data-flx-mode="recup"' in responsable
    assert 'id="flxDemandeForm"' not in admin_client.get('/mon-espace').text
    for client in (resp_client, admin_client):
        r = client.post('/api/search/suggestions', json={'query': 'demander un congé'})
        assert r.status_code == 200
        assert '"/demande_conge"' not in r.text
        r = client.post('/api/search', json={'query': 'demander un congé'})
        assert r.json['type'] == 'none'


def test_recuperation_reste_possible(papier, auth_client, db):
    assert auth_client.get('/demande_recup').status_code == 200
    auth_client.post('/demande_recup', data={**DATES, 'type_demande': 'journee'})
    assert db.execute('SELECT COUNT(*) FROM demandes_recup').fetchone()[0] == 1


def test_ancienne_demande_reste_visible_et_validable(papier, connecter, db, sample_users):
    auth_client, admin_client = connecter('salarie'), connecter('directeur')
    identifiant = db.execute(
        """INSERT INTO demandes_conges (user_id,type_conge,date_debut,date_fin,nb_jours,statut)
           VALUES (?,'Congé payé','2026-07-06','2026-07-06',1,'en_attente_direction')""",
        (sample_users['salarie_id'],),
    ).lastrowid
    db.commit()
    assert 'Du 2026-07-06 au 2026-07-06' in auth_client.get('/mes_demandes_conges').text
    admin_client.post('/validation_demandes_recup',
                      data={'demande_id': identifiant, 'action': 'valider', 'demande_type': 'conge'})
    assert db.execute('SELECT statut FROM demandes_conges WHERE id=?', (identifiant,)).fetchone()[0] == 'validee'
    assert db.execute('SELECT demande_conge_id FROM absences').fetchone()[0] == identifiant
    assert f'/demande_conge/{identifiant}/pdf' in auth_client.get('/mes_demandes_conges').text


def test_saisie_manuelle_et_piece_jointe_restent_possibles(papier, connecter, db, sample_users, monkeypatch, tmp_path):
    from reportlab.pdfgen import canvas

    comptable_client, resp_client = connecter('comptable'), connecter('responsable')

    monkeypatch.setattr('blueprints.absences.DOCUMENTS_DIR', str(tmp_path / 'justificatifs'))
    pdf = BytesIO()
    document = canvas.Canvas(pdf)
    document.drawString(72, 720, 'Demande papier fictive')
    document.save()
    binaire = pdf.getvalue()
    donnees = {**DATES, 'user_id': sample_users['salarie_id'], 'motif': 'Congé payé'}
    assert resp_client.get('/absences').status_code == 302
    comptable_client.post('/absences', data={**donnees, 'justificatif': (BytesIO(binaire), 'conge.pdf')})
    absence = db.execute('SELECT id, motif, justificatif_nom, demande_conge_id FROM absences').fetchone()
    assert tuple(absence)[1:] == ('Congé payé', 'conge.pdf', None)
    response = comptable_client.get(f'/absences/justificatif/{absence["id"]}')
    assert response.status_code == 200 and response.data == binaire
