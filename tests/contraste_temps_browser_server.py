"""Recette navigateur sur données synthétiques, sans accès à une base existante.

Lancer avec python tests/contraste_temps_browser_server.py depuis le dépôt.
"""
import os
from contextlib import closing
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='cspilot-contraste-') as dossier:
        os.environ['CSPILOT_DATA_DIR'] = dossier
        os.environ['SECRET_KEY'] = 'verification-locale-synthetique-uniquement'
        from app import app
        from app_options import set_option_bool
        from database import get_db, init_db
        from werkzeug.security import generate_password_hash

        with app.app_context(), closing(get_db()) as conn:
            init_db()
            set_option_bool('espace_vivant_actif', True)
            password = generate_password_hash('Fictif-2026!')
            conn.executemany(
                '''INSERT INTO users (id, nom, prenom, login, password, profil)
                   VALUES (?, 'Temps', ?, ?, ?, ?)''',
                [(1, 'Direction', 'direction', password, 'directeur'),
                 (2, 'Camille', 'camille', password, 'salarie'),
                 (3, 'Alex', 'alex', password, 'salarie')],
            )
            conn.execute(
                "INSERT INTO contrats (user_id, type_contrat, date_debut) VALUES (2, 'CDI', '2026-04-15')"
            )
            planning = {
                'user_id': 2, 'type_periode': 'periode_scolaire',
                'date_debut_validite': '2026-04-15', 'total_hebdo': 35,
            }
            for jour in ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi'):
                planning.update({
                    f'{jour}_matin_debut': '09:00', f'{jour}_matin_fin': '12:00',
                    f'{jour}_aprem_debut': '13:00', f'{jour}_aprem_fin': '17:00',
                })
            champs = ', '.join(planning)
            params = ', '.join('?' for _ in planning)
            conn.execute(f'INSERT INTO planning_theorique ({champs}) VALUES ({params})', tuple(planning.values()))
            conn.executemany(
                '''INSERT INTO heures_reelles (user_id, date, heure_debut_matin, heure_fin_matin,
                    heure_debut_aprem, heure_fin_aprem, type_saisie, declaration_conforme, commentaire)
                   VALUES (2, ?, '09:00', '12:00', '13:00', ?, ?, ?, 'Commentaire de démonstration')''',
                [('2026-05-04', '18:00', 'heures_sup', 0),
                 ('2026-05-05', '17:00', 'heures_sup', 1),
                 ('2026-05-06', '16:00', 'heures_sup', 0),
                 ('2026-05-09', '17:00', 'heures_sup', 0)],
            )
            conn.commit()

        app.run(host=os.environ.get('CSPILOT_TEST_HOST', '127.0.0.1'),
                port=int(os.environ.get('CSPILOT_TEST_PORT', 5057)), use_reloader=False)
