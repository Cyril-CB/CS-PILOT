"""Rappel de validation personnelle, sans modification du circuit de signature."""
from contextlib import closing
from datetime import timedelta
import json

from flask import redirect, session, url_for

from database import get_db
from fiches_absences import cloturer_mois_absences_completes, salarie_absent_a_date
from fiches_circuit import etape_courante
from utils import aujourd_hui, NOMS_MOIS, periodes_contrat

JOUR_RETARD = 6
EVENEMENT = 'signalement_validation_salarie'
MOTIFS = {
    'heures': 'Mes heures ou mon planning sont à vérifier',
    'absence': 'Une absence ou un congé est à vérifier',
    'technique': 'Je suis bloqué dans l’application',
    'aide': 'J’ai besoin de l’aide de mon responsable',
}


def mois_ecoule(jour):
    return jour.replace(day=1) - timedelta(days=1)


def fiche_attendue(conn, uid, jour):
    """Un salarié actif, sous contrat sur le mois, doit encore approuver."""
    fin = mois_ecoule(jour)
    user = conn.execute('SELECT profil, actif FROM users WHERE id=?', (uid,)).fetchone()
    if not user or not user['actif'] or user['profil'] != 'salarie':
        return None
    validation = conn.execute(
        'SELECT * FROM validations WHERE user_id=? AND mois=? AND annee=?',
        (uid, fin.month, fin.year)).fetchone()
    if etape_courante(validation) != 'salarie' or salarie_absent_a_date(conn, uid, jour):
        return None
    debut = fin.replace(day=1).isoformat()
    if not any(d <= fin.isoformat() and (f is None or f >= debut)
               for d, f in periodes_contrat(conn, uid)):
        return None
    return {'mois': fin.month, 'annee': fin.year,
            'periode': f'{NOMS_MOIS[fin.month].lower()} {fin.year}',
            'en_retard': jour.day >= JOUR_RETARD}


def motif_en_cours(conn, uid, mois, annee):
    """Ne reporte pas un ancien signalement après signature ou réouverture."""
    row = conn.execute("""
        SELECT evenement, details FROM fiches_evenements
        WHERE user_id=? AND mois=? AND annee=?
          AND (evenement IN (?, 'reouverture') OR (evenement='signature' AND role='salarie'))
        ORDER BY id DESC LIMIT 1
        """, (uid, mois, annee, EVENEMENT)).fetchone()
    if row and row['evenement'] == EVENEMENT:
        return MOTIFS.get(json.loads(row['details'])['motif'])
    return None


def rappel_accueil():
    """Renvoie le rappel non bloquant ou la redirection vers la fiche à lire."""
    if session.get('profil') != 'salarie':
        return None, None
    uid, jour = session['user_id'], aujourd_hui()
    with closing(get_db()) as conn:
        fiche = fiche_attendue(conn, uid, jour)
        if not fiche:
            return None, None
        mois, annee = fiche['mois'], fiche['annee']
        # Vérifier la clôture existante avant de réclamer une signature, même
        # si direction/comptabilité n'ont pas encore ouvert leur accueil.
        fin = mois_ecoule(jour)
        if conn.execute("""
            SELECT 1 FROM absences WHERE user_id=? AND date_debut<=? AND date_fin>=?
              AND motif != 'Mi-temps thérapeutique' LIMIT 1
            """, (uid, fin.isoformat(), fin.replace(day=1).isoformat())).fetchone():
            conn.execute('BEGIN IMMEDIATE')
            cloturer_mois_absences_completes(conn, mois, annee, aujourdhui=jour, user_id=uid)
            conn.commit()
            if not fiche_attendue(conn, uid, jour):
                return None, None
        if motif_en_cours(conn, uid, mois, annee):
            return None, None
    if fiche['en_retard']:
        return None, redirect(url_for('validation_bp.vue_mensuelle', mois=mois, annee=annee))
    return fiche, None
