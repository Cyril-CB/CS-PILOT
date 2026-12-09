"""Serveur local de test : comptes, chapitres et réponses entièrement fictifs."""
import json
import os
from pathlib import Path
import sys
import tempfile
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='cspilot-contextes-browser-') as dossier:
        os.environ['CSPILOT_DATA_DIR'] = dossier
        os.environ['SECRET_KEY'] = 'verification-locale-synthetique-uniquement'
        from app import app
        import assistant_agent
        import assistant_reception
        from assistant_stockage import AssistantErreur
        from database import get_db, init_db
        from espaces_travail import sauver_document, sauver_projet
        from tests.test_assistant_reception import pdf
        from utils import save_setting
        from werkzeug.security import generate_password_hash

        def reponse_fictive(model, messages):
            contexte = json.loads(messages[-1]['content'])
            question = contexte['question']
            if question == 'Erreur de test':
                raise AssistantErreur('Erreur simulée', 503)
            if question == 'Question lente':
                sleep(1)
            return {'consultations': [], 'reponse': 'Réponse de test', 'resume': ''}

        assistant_agent.appel_json = reponse_fictive
        assistant_reception.analyser_document = lambda identifiant, model: assistant_reception.lire(identifiant)
        Path(os.environ['CSPILOT_TEST_PDF']).write_bytes(pdf())

        with app.app_context():
            init_db()
            save_setting('openai_api_key', 'cle-factice-tests')
            conn = get_db()
            secteur = conn.execute("INSERT INTO secteurs(nom) VALUES('Pilotage')").lastrowid
            comptes = {}
            for profil in ('directeur', 'salarie'):
                uid = conn.execute(
                    "INSERT INTO users(nom,prenom,login,password,profil,secteur_id) VALUES(?, 'Test', ?, ?, ?, ?)",
                    (profil.title(), profil, generate_password_hash('Fictif-2026!'), profil, secteur)
                ).lastrowid
                comptes[profil] = {'id': uid, 'profil': profil, 'secteur_id': secteur}
            direction = comptes['directeur']
            for lettre in 'ABC':
                sauver_document(conn, direction, {'titre': f'Chapitre {lettre}', 'categorie': 'Convention',
                    'resume': f'Résumé {lettre}', 'texte': f'Texte fictif {lettre}'})
            sauver_projet(conn, direction, {'titre': 'Projet de test'}, [comptes['salarie']['id']])
            conn.commit()
            conn.close()

        app.run(host='127.0.0.1', port=5059, use_reloader=False)
