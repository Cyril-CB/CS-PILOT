"""Lecture des dossiers et relances par personne, sans divulguer les pièces des collègues."""
from contextlib import closing
from datetime import timedelta
import logging
import threading
import time

import email_service
from database import get_db
from formations import attendues
from utils import maintenant

logger = logging.getLogger(__name__)
INTERVALLE_RAPPELS = timedelta(hours=6)


def contacts(conn, dossier_id, uid=None):
    personnes = {}
    for ligne in conn.execute("""SELECT c.*,u.nom,u.prenom,u.email,u.email_notifications_enabled AS consentement,u.actif,u.profil,u.secteur_id
            FROM formation_contacts c JOIN users u ON u.id=c.user_id
            WHERE formation_id=? AND (? IS NULL OR c.user_id=?) ORDER BY u.nom,u.prenom""",
            (dossier_id, uid, uid)):
        personnes[ligne['user_id']] = dict(ligne, pieces={})
    for piece in conn.execute("""SELECT * FROM formation_pieces WHERE formation_id=?
                                 AND (? IS NULL OR user_id=?) ORDER BY cree_le DESC""", (dossier_id, uid, uid)):
        personnes[piece['user_id']]['pieces'].setdefault(piece['nature'], []).append(piece)
    return personnes


def notifications(conn, uid, direction, jour):
    avis = []
    if direction:
        for ligne in conn.execute("""SELECT id,intitule FROM formations WHERE direction_informee=0
                                     AND prise_en_charge_le IS NOT NULL AND etat!='remboursee'"""):
            avis.append(dict(ligne, texte='Demande de prise en charge transmise à l’OPCO.'))
    for dossier in conn.execute("""SELECT f.*,c.user_id,c.participant,c.relance_le,
              (SELECT group_concat(DISTINCT nature) FROM formation_pieces p
               WHERE p.formation_id=f.id AND p.user_id=c.user_id) AS natures
              FROM formations f JOIN formation_contacts c
              ON c.formation_id=f.id WHERE c.user_id=? AND f.decision='accord'
              AND f.etat!='remboursee' AND (
                (f.demander_inscription=1 AND c.user_id=f.demandeur_id
                 AND f.prise_en_charge_le IS NULL AND (f.reprise_par IS NOT NULL OR c.relance_le IS NOT NULL))
                OR (f.demander_fin=1 AND f.fin<?))""", (uid, jour)):
        personne = dict(dossier, pieces=dict.fromkeys((dossier['natures'] or '').split(',')))
        montrer_inscription = dossier['reprise_par'] is not None or personne['relance_le']
        manque = attendues(dossier, personne, jour, apres_seulement=not montrer_inscription)
        if manque:
            avis.append({'id': dossier['id'], 'intitule': dossier['intitule'], 'texte': ' · '.join(manque)})
    return avis


def envoyer_rappel(dossier, personne, manque):
    """Le texte du mail reste générique en dehors de l'espace authentifié."""
    if personne['user_id'] == dossier['demandeur_id'] and not dossier['collective']:
        adresse = dossier['email']
        autorise = personne['profil'] in email_service.PROFILS_SANS_CONSENTEMENT or personne['consentement']
    else:
        autorise, adresse = email_service.peut_envoyer_email(personne['user_id'])
    if not autorise or not adresse:
        return 'sans_mail'
    if not email_service.is_email_configured():
        return 'echec'
    corps = ('<p>Merci de compléter votre dossier dans CS PILOT, rubrique Formations.</p><ul>'
             + ''.join(f'<li>{texte}</li>' for texte in manque) + '</ul>')
    ok, _ = email_service.envoyer_email(adresse, 'Formation – pièces à transmettre', corps)
    return 'envoye' if ok else 'echec'


def rappels_automatiques(quand):
    """Un rappel après chaque date de fin. Réessai au prochain contrôle si SMTP échoue."""
    jour = quand.date().isoformat()
    seuil = (quand - INTERVALLE_RAPPELS).isoformat()
    with closing(get_db()) as conn:
        candidats = conn.execute("""SELECT f.id,c.user_id FROM formations f
            JOIN formation_contacts c ON c.formation_id=f.id
            JOIN users u ON u.id=c.user_id
            WHERE f.decision='accord' AND f.etat!='remboursee' AND f.demander_fin=1 AND f.fin<?
              AND c.rappel_fin IS NOT f.fin AND (c.tentative_le IS NULL OR c.tentative_le<=?)
              AND u.actif=1 AND u.profil!='prestataire'""", (jour, seuil)).fetchall()
        for fid, uid in candidats:
            # Réserver sous verrou, puis libérer SQLite avant tout appel SMTP.
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                dossier = conn.execute('SELECT * FROM formations WHERE id=?', (fid,)).fetchone()
                if not dossier or dossier['fin'] >= jour or dossier['etat'] == 'remboursee':
                    continue
                personne = contacts(conn, fid, uid).get(uid)
                if (not personne or not personne['actif'] or personne['profil'] == 'prestataire'
                        or personne['rappel_fin'] == dossier['fin']
                        or (personne['tentative_le'] or '') > seuil):
                    continue
                manque = attendues(dossier, personne, jour, apres_seulement=True)
                if not manque:
                    conn.execute('UPDATE formation_contacts SET rappel_fin=? WHERE formation_id=? AND user_id=?',
                                 (dossier['fin'], fid, uid))
                    continue
                conn.execute('UPDATE formation_contacts SET tentative_le=? WHERE formation_id=? AND user_id=?',
                             (quand.isoformat(), fid, uid))
            if envoyer_rappel(dossier, personne, manque) != 'echec':
                with conn:
                    conn.execute('UPDATE formation_contacts SET rappel_fin=? WHERE formation_id=? AND user_id=?',
                                 (dossier['fin'], fid, uid))


def demarrer_rappels(app):
    """Serveur CS PILOT autonome, y compris sans visite le lendemain d'une formation."""
    def verifier():
        while True:
            try:
                with app.app_context():
                    rappels_automatiques(maintenant())
            except Exception:
                logger.warning('Rappels de formation indisponibles. Nouvelle tentative au prochain contrôle.')
            time.sleep(INTERVALLE_RAPPELS.total_seconds())

    threading.Thread(target=verifier, name='rappels-formations', daemon=True).start()
