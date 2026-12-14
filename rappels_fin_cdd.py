"""Consigne de fin de CDD et rappels au responsable, sans signature d'heures."""
from contextlib import closing
from datetime import timedelta
from email.errors import HeaderParseError
from email.headerregistry import Address
import logging
import threading
import time

import email_service
from access_log import (ACTION_CONSIGNE_FIN_CDD, ACTION_MAIL_FIN_CDD,
                        journaliser_action)
from database import get_db
from utils import maintenant

logger = logging.getLogger(__name__)
INTERVALLE_RAPPELS = 3600


def rappels(conn, jour, responsable_id=None, contrat_id=None):
    """Le responsable rattaché prime ; à défaut, responsables actifs du secteur."""
    return conn.execute("""
        SELECT c.id AS contrat_id, c.date_fin, s.prenom, s.nom,
               r.id AS responsable_id, r.email
        FROM contrats c
        JOIN users s ON s.id = c.user_id AND s.actif = 1 AND s.profil = 'salarie'
        JOIN users r ON r.actif = 1 AND r.profil = 'responsable'
          AND (r.id = s.responsable_id OR (
            r.secteur_id = s.secteur_id AND NOT EXISTS (
                SELECT 1 FROM users h WHERE h.id = s.responsable_id
                  AND h.actif = 1 AND h.profil = 'responsable'
            )
          ))
        WHERE UPPER(c.type_contrat) LIKE 'CDD%'
          AND c.date_fin IN (?, ?) AND c.date_debut <= ?
          AND (? IS NULL OR r.id = ?)
          AND (? IS NULL OR c.id = ?)
          AND NOT EXISTS (
            SELECT 1 FROM journal_actions a WHERE a.action = ?
              AND a.cible_type = 'contrat' AND a.cible_id = c.id
              AND a.details = c.date_fin
          )
        ORDER BY c.date_fin, s.nom, s.prenom, c.id, r.id
    """, (jour.isoformat(), (jour + timedelta(days=1)).isoformat(), jour.isoformat(),
          responsable_id, responsable_id, contrat_id, contrat_id, ACTION_CONSIGNE_FIN_CDD)).fetchall()


def cartes(conn, profil, responsable_id, jour):
    if profil != 'responsable':
        return []
    return [{
        'id': f"consigne-cdd-{r['contrat_id']}-{r['date_fin']}",
        'type': 'fin_cdd', 'categorie': 'conges', 'urgence': 'urgent', 'icone': '📋',
        'titre': f"Fin de CDD : {r['prenom']} {r['nom']}",
        'detail': ('Le contrat se termine aujourd’hui. ' if r['date_fin'] == jour.isoformat()
                   else 'Le contrat se termine demain. ')
                  + 'Montrez où saisir les heures et indiquez que la fiche sera à signer '
                    'à partir du 1er du mois suivant.',
        'contrat_id': r['contrat_id'], 'date_fin': r['date_fin'],
        'badge': 'Aujourd’hui' if r['date_fin'] == jour.isoformat() else 'Demain',
    } for r in rappels(conn, jour, responsable_id=responsable_id)]


def _adresse_unique(valeur):
    """Refuse une liste, un nom d’affichage ou une adresse mal formée."""
    if not valeur or len(valeur) > 254 or not valeur.isascii():
        return None
    adresse = valeur.strip()
    try:
        analysee = Address(addr_spec=adresse)
    except (ValueError, HeaderParseError):
        return None
    return adresse if analysee.domain and analysee.addr_spec == adresse else None


def rappels_automatiques(horloge=maintenant):
    """Au plus une tentative SMTP par destinataire, contrat et jour.

    Une tentative incertaine n'est pas rejouée le même jour. Le lendemain ne
    constitue un nouvel envoi possible que si le contrat finit ce jour-là.
    """
    if not email_service.is_email_configured():
        return
    jour = horloge().date()
    with closing(get_db()) as conn:
        candidats = rappels(conn, jour)
        for candidat in candidats:
            if horloge().date() != jour:
                return
            uid, cid = candidat['responsable_id'], candidat['contrat_id']
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                lignes = rappels(conn, jour, responsable_id=uid, contrat_id=cid)
                if not lignes or lignes[0]['date_fin'] != candidat['date_fin']:
                    continue
                ligne = lignes[0]
                adresse = _adresse_unique(ligne['email'])
                if adresse is None:
                    continue
                cle = f"{jour.isoformat()}:{ligne['date_fin']}:{uid}"
                if conn.execute("""
                    SELECT 1 FROM journal_actions WHERE action = ?
                      AND cible_type = 'contrat' AND cible_id = ? AND details = ?
                """, (ACTION_MAIL_FIN_CDD, cid, cle)).fetchone():
                    continue
                journaliser_action(conn, ACTION_MAIL_FIN_CDD, cible_type='contrat',
                                   cible_id=cid, details=cle)
            # Ne jamais retenir le verrou SQLite pendant l'appel réseau.
            if horloge().date() != jour:
                return
            # Revoir l'éligibilité avant l'envoi, notamment si l'acquittement,
            # l'adresse ou la date de fin a changé pendant le passage.
            courant = rappels(conn, jour, responsable_id=uid, contrat_id=cid)
            if (not courant or courant[0]['date_fin'] != ligne['date_fin']
                    or courant[0]['email'] != ligne['email']):
                continue
            echeance = ('aujourd’hui' if ligne['date_fin'] == jour.isoformat() else 'demain')
            ok, _ = email_service.envoyer_email(
                adresse, 'CS-PILOT : consigne à transmettre avant une fin de CDD',
                f'<p>Un CDD de votre équipe se termine {echeance}. Ouvrez votre accueil CS-PILOT '
                'pour retrouver le rappel et indiquer au salarié où saisir ses heures '
                'et à partir de quand valider sa fiche.</p>')
            if not ok:
                logger.warning('Échec d’un mail de fin de CDD ; le rappel reste visible dans CS-PILOT.')


def demarrer_rappels_fin_cdd(app):
    """Contrôle dans le serveur applicatif, même sans visite du responsable."""
    def verifier():
        while True:
            try:
                with app.app_context():
                    rappels_automatiques()
            except Exception:
                logger.warning('Rappels de fin de CDD indisponibles. Nouveau contrôle à la prochaine heure.')
            time.sleep(INTERVALLE_RAPPELS)

    threading.Thread(target=verifier, name='rappels-fin-cdd', daemon=True).start()
