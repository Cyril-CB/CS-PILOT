"""Régularisations datées du solde d'heures ; dates et compteurs synthétiques."""
from datetime import date
from importlib import import_module
from io import BytesIO
import re
import sqlite3

import pdfplumber
import pytest

from fiches_contenu import calculer_contenu
from fiches_versions import empreinte, lire_contenu
from utils import calculer_solde_recup


@pytest.fixture
def mois_courant(monkeypatch):
    monkeypatch.setattr('blueprints.validation.aujourd_hui', lambda: date(2026, 12, 8))
    return dict(annee=2026, mois=12)


def _donnees(user_id, **kwargs):
    return {'user_id': user_id, 'annee': 2026, 'mois': 12, 'heures': '+5',
            'operation_id': 'a' * 32, 'commentaire': 'Rattrapage <novembre> & contrôle', **kwargs}


@pytest.mark.parametrize('fixture', ['admin_client', 'comptable_client'])
def test_regularisation_du_mois_ajoute_au_solde_sans_recrire_les_heures(
    request, db, sample_users, mois_courant, fixture
):
    client = request.getfixturevalue(fixture)
    user_id = sample_users['salarie_id']
    url_pdf = f'/export_pdf_mensuel?user_id={user_id}&mois=12&annee=2026'
    # Une ancienne fiche verrouillée conserve exactement son empreinte et son solde.
    db.execute('INSERT INTO validations (user_id, annee, mois, bloque) VALUES (?, 2026, 11, 1)', (user_id,))
    db.commit()
    ancien = empreinte(lire_contenu(db, user_id, 11, 2026))
    avant = calculer_contenu(db, user_id, 12, 2026)
    futur = calculer_contenu(db, user_id, 1, 2027)
    solde = calculer_solde_recup(user_id)
    vue = client.get(f'/vue_mensuelle?user_id={user_id}&mois=12&annee=2026')
    assert vue.status_code == 200 and 'Ajouter une régularisation' in vue.get_data(as_text=True)
    operation_id = re.search(r'name="operation_id" value="([a-f0-9]{32})"', vue.get_data(as_text=True))[1]
    donnees = _donnees(user_id, operation_id=operation_id)
    for _ in range(2):  # double clic / renvoi de la même soumission
        assert client.post('/regulariser_heures', data=donnees).status_code == 302
    assert client.post('/regulariser_heures', data=_donnees(
        user_id, heures='-1,25', operation_id='b' * 32, commentaire='Contrepassation partielle',
        vue='calendrier',
    )).location.startswith('/vue_calendrier?')
    assert db.execute('SELECT COUNT(*) FROM heures_regularisations').fetchone()[0] == 2
    assert db.execute(
        "SELECT COUNT(*) FROM journal_actions WHERE action = 'regularisation_heures' AND cible_id = ?", (user_id,)
    ).fetchone()[0] == 2
    apres = calculer_contenu(db, user_id, 12, 2026)
    assert apres['total_heures_reelles'] == avant['total_heures_reelles']
    assert apres['total_heures_theoriques'] == avant['total_heures_theoriques']
    assert apres['solde_mois'] == avant['solde_mois']
    assert apres['solde_cumule'] == pytest.approx(avant['solde_cumule'] + 3.75)
    assert calculer_solde_recup(user_id) == pytest.approx(solde + 3.75)
    assert calculer_contenu(db, user_id, 1, 2027)['solde_anterieur'] == pytest.approx(futur['solde_anterieur'] + 3.75)
    assert empreinte(lire_contenu(db, user_id, 11, 2026)) == ancien

    for vue in ('vue_mensuelle', 'vue_calendrier'):
        html = client.get(f'/{vue}?user_id={user_id}&mois=12&annee=2026').get_data(as_text=True)
        assert 'Régularisation d’heures : +5 h' in html
        assert 'Régularisation d’heures : -1,25 h' in html
        assert 'Rattrapage &lt;novembre&gt; &amp; contrôle' in html

    db.execute('INSERT INTO validations (user_id, annee, mois, bloque) VALUES (?, 2026, 12, 1)', (user_id,))
    db.commit()
    assert len(lire_contenu(db, user_id, 12, 2026)['regularisations']) == 2
    rapport = client.get(url_pdf)
    assert rapport.status_code == 200
    with pdfplumber.open(BytesIO(rapport.data)) as pdf:
        texte = '\n'.join(page.extract_text() for page in pdf.pages)
    assert 'Régularisation d’heures : +5 h' in texte
    assert 'Rattrapage <novembre> & contrôle' in texte


@pytest.mark.parametrize('fixture', ['auth_client', 'resp_client'])
def test_seuls_direction_et_comptabilite_peuvent_ajouter(request, db, sample_users, mois_courant, fixture):
    client = request.getfixturevalue(fixture)
    user_id = sample_users['salarie_id']
    html = client.get('/vue_mensuelle?mois=12&annee=2026').get_data(as_text=True)
    assert 'Ajouter une régularisation' not in html
    assert client.post('/regulariser_heures', data=_donnees(user_id)).status_code == 403
    assert db.execute('SELECT COUNT(*) FROM heures_regularisations').fetchone()[0] == 0


@pytest.mark.parametrize('parametres', [
    {'mois': 11}, {'annee': 2027}, {'heures': '0'}, {'heures': 'inf'}, {'heures': '4.125'},
    {'heures': '10000'}, {'commentaire': ' '}, {'commentaire': 'a' * 501},
])
def test_refuse_dates_et_saisies_invalides(admin_client, db, sample_users, mois_courant, parametres):
    assert admin_client.post('/regulariser_heures', data=_donnees(
        sample_users['salarie_id'], **parametres)
    ).status_code == 302
    assert db.execute('SELECT COUNT(*) FROM heures_regularisations').fetchone()[0] == 0


def test_refuse_fiche_verrouillee_et_compte_forfait(admin_client, db, sample_users, mois_courant):
    user_id = sample_users['salarie_id']
    db.execute('INSERT INTO validations (user_id, annee, mois, bloque) VALUES (?, 2026, 12, 1)', (user_id,))
    db.commit()
    response = admin_client.post('/regulariser_heures', data=_donnees(user_id), follow_redirects=True)
    assert 'La fiche est verrouillée' in response.get_data(as_text=True)
    assert admin_client.post('/regulariser_heures', data=_donnees(sample_users['directeur_id'])).status_code == 404
    assert db.execute('SELECT COUNT(*) FROM heures_regularisations').fetchone()[0] == 0


def test_migration_additive_et_idempotente():
    migration = import_module('migrations.0093_regularisations_heures')
    with sqlite3.connect(':memory:') as conn:
        conn.execute('CREATE TABLE fiches_a_recalculer (user_id INTEGER PRIMARY KEY)')
        conn.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, solde_initial REAL)')
        conn.execute('INSERT INTO users VALUES (1, 3.5)')
        migration.upgrade(conn)
        migration.upgrade(conn)
        assert conn.execute('SELECT * FROM users').fetchone() == (1, 3.5)
        assert conn.execute('SELECT COUNT(*) FROM heures_regularisations').fetchone()[0] == 0


def test_regularisation_non_enregistree_si_le_journal_echoue(
    admin_client, db, sample_users, mois_courant, monkeypatch
):
    def journal_indisponible(*args, **kwargs):
        raise sqlite3.OperationalError('Journal indisponible pour le test')

    monkeypatch.setattr('blueprints.validation.journaliser_action', journal_indisponible)
    with pytest.raises(sqlite3.OperationalError):
        admin_client.post('/regulariser_heures', data=_donnees(sample_users['salarie_id']))
    assert db.execute('SELECT COUNT(*) FROM heures_regularisations').fetchone()[0] == 0
