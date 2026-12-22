"""Espace personnel et suivi des formations du centre."""
from collections import defaultdict
from contextlib import closing
from functools import wraps
import logging
import sqlite3

from flask import (Blueprint, abort, flash, g, redirect, render_template, request, send_file,
                   session, url_for)

from blueprints.delegations import MISSION_SUIVI_FORMATIONS
from database import get_db
import formations as metier
from formations_suivi import contacts, envoyer_rappel, notifications
from identite_centre import nettoyer
from sessions_securite import verifier_action
from utils import aujourd_hui, login_required, maintenant

formations_bp = Blueprint('formations_bp', __name__, url_prefix='/formations')
logger = logging.getLogger(__name__)
PROFILS = ('salarie', 'responsable', 'directeur', 'comptable')


@formations_bp.app_context_processor
def bandeau():
    if session.get('profil') not in PROFILS or not session.get('user_id') or session.get('force_password_change'):
        return {}
    try:
        with closing(get_db()) as conn:
            return {'avis_formations': notifications(conn, session['user_id'],
                    session['profil'] == 'directeur', aujourd_hui().isoformat())}
    except sqlite3.Error:
        logger.warning('Rappels de formation indisponibles.')
        return {}


def acces(fonction):
    """Un même instantané pour les droits, la demande et les pièces de la requête."""
    @wraps(fonction)
    def controle(**params):
        fid = params.pop('fid', None)
        ecrits = []
        valide = False
        with closing(get_db()) as conn:
            try:
                mutation = request.method == 'POST'
                conn.execute('BEGIN IMMEDIATE' if mutation else 'BEGIN')
                refus = verifier_action(conn)
                if refus:
                    return refus
                profil = session['profil']
                if profil not in PROFILS:
                    abort(403)
                uid = session['user_id']
                delegue = profil in ('salarie', 'responsable') and bool(conn.execute(
                    'SELECT 1 FROM delegations_missions WHERE mission_key=? AND delegated_user_id=?',
                    (MISSION_SUIVI_FORMATIONS, uid)).fetchone())
                centre = profil in ('directeur', 'comptable')
                droits = dict(uid=uid, centre=centre, direction=profil == 'directeur',
                              delegue=delegue, collectif=centre or (profil == 'responsable'
                                                                   and bool(session['secteur_id'])))
                if fid is not None:
                    if fid > 2**63 - 1:
                        abort(404)
                    dossier = conn.execute('SELECT * FROM formations WHERE id=?', (fid,)).fetchone()
                    if not dossier:
                        abort(404)
                    gestion = centre or (delegue and dossier['decision'] == 'accord')
                    personnes = contacts(conn, fid)
                    if not gestion and uid not in personnes:
                        abort(404)
                    droits['gestion'] = gestion
                    params.update(d=dossier, personnes=personnes)
                g.pieces_formations = ecrits
                resultat = fonction(conn, droits, **params)
                if mutation and conn.in_transaction:
                    conn.commit()
                valide = True
                return resultat
            except (ValueError, sqlite3.Error, OSError) as exc:
                if not mutation:
                    raise
                message = str(exc) if isinstance(exc, ValueError) else 'Enregistrement impossible. Réessayez.'
                flash(message, 'error')
                return retour(fid) if fid else redirect(url_for('formations_bp.liste'))
            finally:
                if not valide:
                    conn.rollback()
                    nettoyer(ecrits)
    return controle


def afficher(page, droits, **donnees):
    return render_template('formations/' + page + '.html', **droits, **donnees,
                           decisions=metier.DECISIONS, etats=metier.ETATS, date_fr=metier.date_fr)


def annee_valide(valeur):
    if not valeur.isascii() or not valeur.isdigit() or len(valeur) != 4 or int(valeur) < 1900:
        abort(400)
    return int(valeur)


def liste_salaries(conn, secteur=None, annee=None):
    """Les anciens salariés sous contrat dans l’année restent dans le tableau historique."""
    return conn.execute("""SELECT id,nom,prenom FROM users WHERE profil!='prestataire'
        AND (? IS NULL OR secteur_id=?)
        AND (actif=1 OR (? IS NOT NULL AND EXISTS (
            SELECT 1 FROM contrats WHERE user_id=users.id AND date_debut<=?
            AND (NULLIF(date_fin,'') IS NULL OR date_fin>=?))))
        ORDER BY nom,prenom""", (secteur, secteur, annee, f'{annee}-12-31', f'{annee}-01-01')).fetchall()


@formations_bp.route('')
@login_required
@acces
def liste(conn, droits):
    suivi = (droits['centre'] or droits['delegue']) and request.args.get('vue') != 'moi'
    annuel = suivi and droits['centre']
    jour = aujourd_hui()
    annee = annee_valide(request.args.get('annee', str(jour.year))) if annuel else None
    historique = defaultdict(list)
    plafonds = {}
    if annuel:
        plafonds = dict(conn.execute('SELECT annee,centimes FROM formation_plafonds'))
        for ligne in conn.execute("""SELECT c.user_id,f.id,f.intitule,f.fin FROM formation_contacts c
                JOIN formations f ON f.id=c.formation_id WHERE c.participant=1 AND f.decision='accord'
                AND f.etat IN ('realisee','remboursee') ORDER BY f.fin DESC"""):
            historique[ligne['user_id']].append(ligne)
    # Une demande collective occupe une seule ligne, même avec plusieurs inscrits.
    lignes = {}
    inscrits = set()
    for ligne in conn.execute("""SELECT f.*, s.nom secteur, auteur.nom auteur_nom, auteur.prenom auteur_prenom,
                c.user_id, u.nom, u.prenom, COALESCE(f.email,u.email) contact
            FROM formations f JOIN users auteur ON auteur.id=f.demandeur_id
            LEFT JOIN secteurs s ON s.id=f.secteur_id
            JOIN formation_contacts c ON c.formation_id=f.id AND c.participant=1
            JOIN users u ON u.id=c.user_id
            WHERE (? OR (? AND f.decision='accord') OR (? AND EXISTS (
                SELECT 1 FROM formation_contacts moi WHERE moi.formation_id=f.id AND moi.user_id=?)))
            AND (? IS NULL OR substr(f.debut,1,4)=?)
            ORDER BY f.debut DESC, f.id DESC, u.nom,u.prenom""",
            (annuel, suivi and droits['delegue'], not suivi, droits['uid'], annee, str(annee))):
        item = lignes.setdefault(ligne['id'], dict(ligne, participants=[], effectif=0))
        item['effectif'] += 1
        inscrits.add(ligne['user_id'])
        if suivi or ligne['user_id'] == droits['uid'] or ligne['demandeur_id'] == droits['uid']:
            item['participants'].append(ligne)
    for item in lignes.values():
        item['tarif'], item['alerte'] = metier.tarif(item, item['effectif'], plafonds.get(annee))
    sans = [s for s in liste_salaries(conn, annee=annee) if s['id'] not in inscrits] if annuel else []
    if suivi:
        documents = defaultdict(set)
        for piece in conn.execute("""SELECT p.formation_id,p.nature FROM formation_pieces p
                    JOIN formations f ON f.id=p.formation_id WHERE f.decision='accord'
                    AND (? IS NULL OR substr(f.debut,1,4)=?) GROUP BY p.formation_id,p.nature""",
                    (annee, str(annee))):
            documents[piece['formation_id']].add(piece['nature'])
        for item in lignes.values():
            item['documents'] = [nom for cle, nom in metier.PIECES.items() if cle in documents[item['id']]]
    return afficher('liste', droits, lignes=list(lignes.values()), historique=historique, sans=sans,
                    suivi=suivi, annuel=annuel, annee=annee, plafond=plafonds.get(annee))


@formations_bp.route('/plafond', methods=['POST'])
@login_required
@acces
def plafond(conn, droits):
    if not droits['direction']:
        abort(403)
    annee = annee_valide(request.form.get('annee', ''))
    montant = metier.centimes(request.form.get('plafond', ''), 'Plafond', 1)
    conn.execute("""INSERT INTO formation_plafonds(annee,centimes) VALUES(?,?)
                 ON CONFLICT(annee) DO UPDATE SET centimes=excluded.centimes""", (annee, montant))
    flash('Plafond Uniformation enregistré.', 'success')
    return redirect(url_for('formations_bp.liste', annee=annee))


def retour(fid):
    return redirect(url_for('formations_bp.dossier', fid=fid))


def verifier_revision(d):
    if request.form.get('revision', type=int) != d['revision']:
        raise ValueError('Le dossier a changé. Vérifiez les informations avant de recommencer.')


@formations_bp.route('/reprise', endpoint='reprise', defaults={'reprise': True}, methods=['GET', 'POST'])
@formations_bp.route('/reprise/collective', endpoint='reprise_collective',
                     defaults={'reprise': True, 'collective': True}, methods=['GET', 'POST'])
@formations_bp.route('/nouvelle', methods=['GET', 'POST'])
@formations_bp.route('/collective', endpoint='collective', defaults={'collective': True}, methods=['GET', 'POST'])
@formations_bp.route('/<int:fid>/corriger', methods=['GET', 'POST'])
@login_required
@acces
def formulaire(conn, droits, collective=False, reprise=False, d=None, personnes=None):
    if reprise:
        if not (droits['centre'] or droits['delegue']):
            abort(403)
    elif d:
        if not droits['gestion']:
            abort(403)
        collective = bool(d['collective'])
    elif collective and not droits['collectif']:
        abort(403)
    secteur = None if droits['centre'] or reprise else session.get('secteur_id')
    choix = liste_salaries(conn, secteur) if reprise or (collective and not d) else []
    secteurs = conn.execute('SELECT id,nom FROM secteurs ORDER BY nom').fetchall() if choix and collective else []

    def afficher_formulaire(valeurs, selection):
        return afficher('formulaire', droits, valeurs=valeurs, collective=collective, choix=choix,
                        secteurs=secteurs, secteur=secteur, d=d, selection=selection, reprise=reprise)

    if request.method == 'GET':
        valeurs = dict(repas=0)
        if d:
            valeurs = dict(d, duree=d['centiemes']/100, cout=d['centimes']/100,
                           hebergement='oui' if d['nuits'] else 'non')
        elif not reprise and not collective:
            valeurs['email'] = conn.execute('SELECT email FROM users WHERE id=?',
                                            (droits['uid'],)).fetchone()[0] or ''
        return afficher_formulaire(valeurs, [])
    try:
        uid = droits['uid']
        champs = request.form
        if reprise:
            uid = next((s['id'] for s in choix if str(s['id']) == champs.get('salarie_id')), None)
            if uid is None:
                raise ValueError('Sélectionnez un salarié actif pour ce dossier.')
            if champs.get('etat') not in metier.ETATS:
                raise ValueError('Choisissez l’état actuel de la formation.')
            # Ne jamais reprendre les coordonnées du gestionnaire qui saisit le dossier.
            champs = request.form.copy()
            champs['email'] = ''
        valeurs = metier.valider(champs)
        if collective:
            valeurs['email'] = None
        elif reprise:
            adresse = (conn.execute('SELECT email FROM users WHERE id=?', (uid,)).fetchone()[0] or '').strip()
            if adresse and not metier.email_valide(adresse):
                flash('L’adresse e-mail du compte est invalide. Le dossier sera repris sans e-mail.', 'warning')
            else:
                valeurs['email'] = adresse
        if d:
            verifier_revision(d)
            conn.execute("""UPDATE formations SET intitule=:intitule, organisme=:organisme,
                objectifs=:objectifs, lieu=:lieu, debut=:debut, fin=:fin, centiemes=:centiemes,
                centimes=:centimes, repas=:repas, nuits=:nuits, commentaire=:commentaire,
                email=:email, revision=revision+1 WHERE id=:fid""", dict(valeurs, fid=d['id']))
            flash('Correction enregistrée.', 'success')
            return retour(d['id'])
        participants = {uid}
        origine = None
        if collective:
            ids = set(request.form.getlist('participants'))
            participants = {s['id'] for s in choix if str(s['id']) in ids}
            if not participants or len(participants) != len(ids):
                raise ValueError('Sélectionnez les participants autorisés pour votre secteur.')
            source = request.form.get('secteur', '')
            if secteur is not None and source != str(secteur):
                abort(403)
            if source:
                if not any(str(s['id']) == source for s in secteurs):
                    raise ValueError('Choisissez un secteur valide.')
                origine = int(source)
        fid = conn.execute("""INSERT INTO formations (demandeur_id, collective, secteur_id, intitule,
             organisme, objectifs, lieu, debut, fin, centiemes, centimes, repas, nuits, commentaire, email,
             reprise_par, decision, etat, demander_inscription, demander_fin)
             VALUES (:uid,:collective,:secteur,:intitule,:organisme,:objectifs,:lieu,:debut,:fin,
                     :centiemes,:centimes,:repas,:nuits,:commentaire,:email,
                     :reprise_par,:decision,:etat,:demander_inscription,:demander_fin)""",
             dict(valeurs, uid=uid, collective=collective, secteur=origine,
                  reprise_par=droits['uid'] if reprise else None,
                  decision='accord' if reprise else 'demandee',
                  etat=champs['etat'] if reprise else None,
                  demander_inscription=not reprise or champs.get('demander_inscription') == 'oui',
                  demander_fin=not reprise or champs.get('demander_fin') == 'oui')).lastrowid
        conn.executemany('INSERT INTO formation_contacts(formation_id,user_id,participant) VALUES(?,?,?)',
                         [(fid, cible, cible in participants) for cible in participants | {uid}])
    except ValueError as exc:
        flash(str(exc), 'error')
        return afficher_formulaire(request.form, request.form.getlist('participants')), 422
    flash('Dossier repris avec son accord initial.' if reprise else 'Demande transmise à la direction.', 'success')
    return retour(fid)


def natures(d, personne):
    choix = {}
    if personne['user_id'] == d['demandeur_id']:
        choix.update(metier.INSCRIPTION, facture='Facture')
    if personne['participant']:
        choix.update(metier.PRESENCE)
    return choix


def nom_centre(conn):
    return conn.execute('SELECT nom FROM identite_centre WHERE id=1').fetchone()[0] or 'Le centre'


@formations_bp.route('/<int:fid>')
@login_required
@acces
def dossier(conn, droits, d, personnes):
    jour = aujourd_hui().isoformat()
    participants = [p for p in personnes.values() if p['participant']]
    organisateur = personnes[d['demandeur_id']]
    if not d['collective']:
        organisateur['email'] = d['email']
    visibles = list(personnes.values()) if droits['gestion'] else [personnes[droits['uid']]]
    for personne in visibles:
        personne['choix'] = natures(d, personne)
        personne['manque'] = metier.attendues(d, personne, jour)
    plafond = conn.execute('SELECT centimes FROM formation_plafonds WHERE annee=?',
                           (d['debut'][:4],)).fetchone() if droits['centre'] else None
    tarif, alerte = metier.tarif(d, len(participants), plafond[0] if plafond else None)
    return afficher('dossier', droits, d=d, organisateur=organisateur, participants=participants,
                    visibles=visibles, pieces=metier.PIECES, nom_centre=nom_centre(conn),
                    tarif=tarif, alerte=alerte)


@formations_bp.route('/<int:fid>/decision', methods=['POST'])
@login_required
@acces
def decision(conn, droits, d, personnes):
    if not droits['direction']:
        abort(403)
    verifier_revision(d)
    choix = request.form.get('decision')
    if d['decision'] not in ('demandee', 'ajournement') or choix not in ('accord', 'ajournement', 'refus'):
        raise ValueError('Décision impossible pour ce dossier.')
    conn.execute("""UPDATE formations SET decision=?, decision_le=?, decision_par=?, etat=?,
                    revision=revision+1 WHERE id=?""",
                 (choix, aujourd_hui().isoformat(), droits['uid'],
                  'en_cours' if choix == 'accord' else None, d['id']))
    flash('Décision enregistrée. Téléchargez le courrier pour le transmettre hors de CS PILOT.', 'success')
    return retour(d['id'])


def pdf(fichier, nom):
    reponse = send_file(fichier, as_attachment=True, download_name=nom, mimetype='application/pdf')
    reponse.headers['Cache-Control'] = 'private, no-store'
    reponse.headers['X-Content-Type-Options'] = 'nosniff'
    return reponse


@formations_bp.route('/<int:fid>/courrier/<int:uid>')
@login_required
@acces
def courrier(conn, droits, d, personnes, uid):
    if not droits['centre'] or not d['decision_le'] or not personnes.get(uid, {}).get('participant'):
        abort(404)
    personne = conn.execute('SELECT nom,prenom,adresse FROM users WHERE id=?', (uid,)).fetchone()
    return pdf(metier.courrier(d, personne, nom_centre(conn)), f"formation-{d['id']}-{uid}.pdf")


def cible_autorisee(droits, d, personnes, uid):
    if d['decision'] != 'accord' or uid not in personnes or (uid != droits['uid'] and not droits['gestion']):
        abort(403)
    return personnes[uid]


@formations_bp.route('/<int:fid>/deposer/<int:uid>', methods=['POST'])
@login_required
@acces
def deposer(conn, droits, d, personnes, uid):
    personne = cible_autorisee(droits, d, personnes, uid)
    nature = request.form.get('nature')
    if nature not in natures(d, personne):
        raise ValueError('Choisissez une pièce attendue pour cette personne.')
    if nature == 'devis' and request.form.get('centre') != 'oui':
        raise ValueError('Vérifiez que le devis est établi au nom du centre.')
    metier.enregistrer_piece(conn, request.files.getlist('pdf'), d['id'], uid, nature, droits['uid'], g.pieces_formations)
    flash('PDF enregistré.', 'success')
    return retour(d['id'])


@formations_bp.route('/<int:fid>/piece/<piece_id>')
@login_required
@acces
def telecharger(conn, droits, d, personnes, piece_id):
    piece = conn.execute('SELECT * FROM formation_pieces WHERE id=? AND formation_id=?',
                         (piece_id, d['id'])).fetchone()
    if not piece:
        abort(404)
    cible_autorisee(droits, d, personnes, piece['user_id'])
    try:
        fichier = metier.lire_piece(piece)
    except (ValueError, OSError):
        abort(404)
    return pdf(fichier, piece['nom'])


@formations_bp.route('/<int:fid>/facture', methods=['POST'])
@login_required
@acces
def facture(conn, droits, d, personnes):
    cible_autorisee(droits, d, personnes, d['demandeur_id'])
    conn.execute('UPDATE formations SET facture_compta=1 WHERE id=?', (d['id'],))
    flash('Remise de la facture à la comptabilité confirmée.', 'success')
    return retour(d['id'])


@formations_bp.route('/<int:fid>/suivi', methods=['POST'])
@login_required
@acces
def suivi(conn, droits, d, personnes):
    if not droits['gestion'] or d['decision'] != 'accord':
        abort(403)
    verifier_revision(d)
    action = request.form.get('action')
    jour = aujourd_hui().isoformat()
    if action == 'prise' and not d['prise_en_charge_le']:
        conn.execute('UPDATE formations SET prise_en_charge_le=? WHERE id=?', (jour, d['id']))
    elif action == 'lu' and droits['direction'] and d['prise_en_charge_le']:
        conn.execute('UPDATE formations SET direction_informee=1 WHERE id=?', (d['id'],))
    elif action == 'remboursement' and not d['remboursement_le']:
        conn.execute('UPDATE formations SET remboursement_le=? WHERE id=?', (jour, d['id']))
    elif action == 'etat' and request.form.get('etat') in metier.ETATS:
        conn.execute('UPDATE formations SET etat=? WHERE id=?', (request.form['etat'], d['id']))
    else:
        raise ValueError('Vérifiez l’étape de suivi sélectionnée.')
    conn.execute('UPDATE formations SET revision=revision+1 WHERE id=?', (d['id'],))
    flash('Suivi OPCO enregistré.', 'success')
    return retour(d['id'])


@formations_bp.route('/<int:fid>/relancer/<int:uid>', methods=['POST'])
@login_required
@acces
def relancer(conn, droits, d, personnes, uid):
    if not droits['gestion']:
        abort(403)
    personne = cible_autorisee(droits, d, personnes, uid)
    manque = metier.attendues(d, personne, aujourd_hui().isoformat())
    if not manque or not personne['actif'] or personne['profil'] not in PROFILS:
        raise ValueError('Aucune relance à envoyer pour cette personne.')
    conn.execute('UPDATE formation_contacts SET relance_le=? WHERE formation_id=? AND user_id=?',
                 (maintenant().isoformat(), d['id'], uid))
    # Ne pas retenir le verrou pendant l’envoi et conserver le bandeau même en cas d’échec.
    conn.commit()
    try:
        resultat = envoyer_rappel(d, personne, manque)
    except Exception:
        resultat = 'echec'
    info = {'envoye': 'E-mail envoyé.', 'sans_mail': 'Pas d’adresse ou notifications désactivées.',
            'echec': 'E-mail non envoyé. Vérifiez la configuration SMTP.'}
    flash('Relance affichée dans l’espace personnel. ' + info[resultat],
          'warning' if resultat == 'echec' else 'success')
    return retour(d['id'])
