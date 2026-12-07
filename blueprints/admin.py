"""
Blueprint admin_bp.
"""
import re
import sqlite3
import logging
from math import isfinite
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash
from datetime import datetime
from sessions_securite import verifier_action
from database import get_db
from solidarite import designer_solidarite, verifier_date_solidarite_libre
from blueprints.delegations import (
    MISSIONS, MISSIONS_MAP, save_delegation,
    get_salle_recurrence_user_ids, save_salle_recurrence_delegations,
    get_benevoles_user_ids, save_benevoles_delegations,
)
from utils import (aujourd_hui, calculer_stats_forfait_jour, login_required,
                   validate_password_strength)
from access_log import (journaliser_action, ACTION_CREATION_USER,
                        ACTION_MODIF_USER, ACTION_STATUT_USER)

logger = logging.getLogger(__name__)

admin_bp = Blueprint('admin_bp', __name__)


@admin_bp.route('/gestion_users')
@login_required
def gestion_users():
    """Gestion des utilisateurs (directeur et comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))
    
    conn = get_db()
    
    # Récupérer tous les utilisateurs avec leurs informations complètes
    users = conn.execute('''
        SELECT 
            u.id, u.nom, u.prenom, u.login, u.profil, u.actif,
            s.nom as secteur_nom,
            r.nom || ' ' || r.prenom as responsable_nom
        FROM users u
        LEFT JOIN secteurs s ON u.secteur_id = s.id
        LEFT JOIN users r ON u.responsable_id = r.id
        ORDER BY u.profil, u.nom, u.prenom
    ''').fetchall()
    
    # Récupérer les secteurs
    secteurs = conn.execute('SELECT * FROM secteurs ORDER BY nom').fetchall()
    
    conn.close()
    
    return render_template('gestion_users.html', users=users, secteurs=secteurs)


def _salaries_delegables(conn, ids_bruts):
    """IDs réellement délégables parmi ceux reçus du formulaire.

    Le navigateur peut renvoyer n'importe quel identifiant : on ne garde que
    les comptes actifs de profil salarié ou responsable.
    """
    selected = [int(x) for x in ids_bruts if x.isdigit()]
    if not selected:
        return []
    placeholders = ','.join('?' * len(selected))
    rows = conn.execute(
        f'''SELECT id FROM users
            WHERE id IN ({placeholders}) AND actif = 1
              AND profil IN ('salarie', 'responsable')''',
        selected
    ).fetchall()
    return [r['id'] for r in rows]


@admin_bp.route('/delegations', methods=['GET', 'POST'])
@login_required
def delegations():
    """Gestion des délégations de mission."""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    conn = get_db()
    try:
        if request.method == 'POST':
            # Délégation des réservations de salle récurrentes (multi-salariés).
            # Modifiable par la direction ET le comptable (gestion des salles) ;
            # les autres missions restent réservées à la direction.
            if request.form.get('form_type') == 'salle_recurrence':
                valides = _salaries_delegables(
                    conn, request.form.getlist('salle_recurrence_users'))
                save_salle_recurrence_delegations(valides, session['user_id'])
                flash('Les autorisations de réservation récurrente ont été enregistrées.', 'success')
                return redirect(url_for('admin_bp.delegations'))

            # Gestion complète de la page bénévoles. Direction ET comptabilité :
            # ce sont elles qui tiennent aujourd'hui le répertoire et le suivi
            # des heures, elles délèguent donc un droit qu'elles détiennent.
            if request.form.get('form_type') == 'benevoles':
                valides = _salaries_delegables(
                    conn, request.form.getlist('benevoles_users'))
                save_benevoles_delegations(valides, session['user_id'])
                flash('Les délégations de gestion des bénévoles ont été enregistrées.', 'success')
                return redirect(url_for('admin_bp.delegations'))

            if session.get('profil') != 'directeur':
                flash('Seule la direction peut modifier les délégations.', 'error')
                return redirect(url_for('admin_bp.delegations'))

            mission_key = request.form.get('mission_key')
            delegated_user_id = request.form.get('delegated_user_id', type=int)

            if mission_key not in MISSIONS_MAP:
                flash('Mission invalide.', 'error')
                return redirect(url_for('admin_bp.delegations'))

            if delegated_user_id:
                user = conn.execute(
                    '''
                    SELECT id, nom, prenom
                    FROM users
                    WHERE id = ? AND actif = 1 AND profil IN ('salarie', 'responsable')
                    ''',
                    (delegated_user_id,)
                ).fetchone()
                if not user:
                    flash('Le salarié sélectionné est invalide.', 'error')
                    return redirect(url_for('admin_bp.delegations'))

            save_delegation(mission_key, delegated_user_id, session['user_id'])
            if delegated_user_id:
                flash('La délégation a été enregistrée.', 'success')
            else:
                flash('La délégation a été retirée.', 'success')
            return redirect(url_for('admin_bp.delegations'))

        salaries = conn.execute(
            '''
            SELECT id, nom, prenom, profil
            FROM users
            WHERE actif = 1 AND profil IN ('salarie', 'responsable')
            ORDER BY nom, prenom
            '''
        ).fetchall()

        delegations_rows = conn.execute(
            '''
            SELECT d.mission_key, d.delegated_user_id, u.nom, u.prenom
            FROM delegations_missions d
            LEFT JOIN users u ON u.id = d.delegated_user_id
            '''
        ).fetchall()
    finally:
        conn.close()

    delegations_map = {row['mission_key']: row for row in delegations_rows}
    missions = []
    for mission in MISSIONS:
        row = delegations_map.get(mission['key'])
        delegated_user_name = None
        delegated_user_id = None
        if row and row['delegated_user_id']:
            delegated_user_id = row['delegated_user_id']
            delegated_user_name = f"{row['prenom']} {row['nom']}"
        missions.append({
            **mission,
            'delegated_user_id': delegated_user_id,
            'delegated_user_name': delegated_user_name,
        })

    return render_template(
        'delegations.html',
        missions=missions,
        salaries=salaries,
        salle_recurrence_user_ids=get_salle_recurrence_user_ids(),
        benevoles_user_ids=get_benevoles_user_ids(),
        peut_modifier=session.get('profil') == 'directeur',
        # Les réservations de salle récurrentes relèvent de la gestion des
        # salles : le comptable peut aussi définir qui y a droit.
        peut_modifier_salles=session.get('profil') in ('directeur', 'comptable'),
        # Idem pour les bénévoles, tenus par la direction et la comptabilité.
        peut_modifier_benevoles=session.get('profil') in ('directeur', 'comptable'),
    )


def _lire_jours_conges(form, champ, libelle, minimum):
    brut = form.get(champ, '').strip()
    if not brut:
        return None
    try:
        valeur = float(brut.replace(',', '.'))
    except ValueError:
        valeur = float('nan')
    if not isfinite(valeur) or not minimum <= valeur <= 366 or round(valeur, 2) != valeur:
        raise ValueError(f'{libelle} : saisissez un nombre de jours entre {minimum} et 366 (deux décimales au maximum).')
    return valeur


def _soldes_initiaux_forfait(form, profil, annee_courante):
    """Lit les soldes d'ouverture réservés au profil direction."""
    if profil != 'directeur':
        return None, None, None

    valeurs = (
        _lire_jours_conges(form, 'forfait_cp_initial', 'Congés payés', 0),
        _lire_jours_conges(form, 'forfait_cc_initial', 'Congés conventionnels', 0),
    )
    if all(valeur is None for valeur in valeurs):
        return None, None, None
    annee = form.get('forfait_conges_annee', '').strip() or str(annee_courante)
    if not re.fullmatch(r'[0-9]{4}', annee) or not 2000 <= int(annee) <= 9998:
        raise ValueError('Saisissez une année civile entre 2000 et 9998 pour les soldes de départ.')
    return int(annee), *valeurs


@admin_bp.route('/creer_user', methods=['GET', 'POST'])
@login_required
def creer_user():
    """Créer un nouvel utilisateur (directeur et comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))
    
    conn = get_db()
    annee_courante = aujourd_hui().year

    try:
        if request.method == 'POST':
            nom = request.form.get('nom')
            prenom = request.form.get('prenom')
            login = request.form.get('login')
            password = request.form.get('password') or ''
            profil = request.form.get('profil')
            secteur_id = request.form.get('secteur_id') or None
            responsable_id = request.form.get('responsable_id') or None
            solde_initial = request.form.get('solde_initial', type=float) or 0
            date_entree = request.form.get('date_entree') or None

            # Compteurs conges payes
            cp_acquis = request.form.get('cp_acquis', type=float) or 0
            cp_a_prendre = request.form.get('cp_a_prendre', type=float) or 0
            cp_pris = request.form.get('cp_pris', type=float) or 0
            # Compteur conges conventionnels
            cc_solde = request.form.get('cc_solde', type=float) or 0

            # Validation de la complexité du mot de passe
            erreurs = validate_password_strength(password)
            try:
                annee_forfait, cp_forfait, cc_forfait = _soldes_initiaux_forfait(request.form, profil, annee_courante)
            except ValueError as exc:
                erreurs.append(str(exc))
            if erreurs:
                for err in erreurs:
                    flash(err, 'error')
                secteurs = conn.execute('SELECT * FROM secteurs ORDER BY nom').fetchall()
                responsables = conn.execute('''
                    SELECT id, nom, prenom FROM users
                    WHERE profil IN ('directeur', 'responsable') AND actif = 1
                    ORDER BY nom, prenom
                ''').fetchall()
                return render_template('creer_user.html', secteurs=secteurs, responsables=responsables,
                                       annee_courante=annee_courante)

            # Hasher le mot de passe
            password_hash = generate_password_hash(password)

            try:
                cur = conn.execute('''
                    INSERT INTO users (nom, prenom, login, password, profil, secteur_id, responsable_id,
                                       solde_initial, date_entree, cp_acquis, cp_a_prendre, cp_pris, cc_solde,
                                       force_password_change, forfait_conges_annee, forfait_cp_initial, forfait_cc_initial)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (nom, prenom, login, password_hash, profil, secteur_id, responsable_id,
                      solde_initial, date_entree, cp_acquis, cp_a_prendre, cp_pris, cc_solde, 1,
                      annee_forfait, cp_forfait, cc_forfait))
                journaliser_action(
                    conn, ACTION_CREATION_USER,
                    cible_type='user', cible_id=cur.lastrowid,
                    details=f"login={login}, profil={profil}",
                )
                conn.commit()
                flash(f'Utilisateur {prenom} {nom} créé avec succès', 'success')
                return redirect(url_for('admin_bp.gestion_users'))
            except Exception:
                conn.rollback()
                logger.exception(
                    "Echec creation utilisateur (login=%s, par=%s)",
                    login, session.get('user_id'),
                )
                flash("Erreur lors de la creation. L'incident a ete journalise.", 'error')

        # Récupérer les secteurs et responsables pour les listes déroulantes
        secteurs = conn.execute('SELECT * FROM secteurs ORDER BY nom').fetchall()
        responsables = conn.execute('''
            SELECT id, nom, prenom FROM users
            WHERE profil IN ('directeur', 'responsable') AND actif = 1
            ORDER BY nom, prenom
        ''').fetchall()

        return render_template('creer_user.html', secteurs=secteurs, responsables=responsables,
                               annee_courante=annee_courante)
    finally:
        conn.close()

def _formulaire_modifier_user(conn, user, annee):
    secteurs = conn.execute('SELECT * FROM secteurs ORDER BY nom').fetchall()
    responsables = conn.execute("""
        SELECT id, nom, prenom FROM users
        WHERE profil IN ('directeur', 'responsable') AND actif = 1 AND id != ?
        ORDER BY nom, prenom
    """, (user['id'],)).fetchall()
    soldes_forfait = (calculer_stats_forfait_jour(user['id'], annee, conn=conn)['soldes']
                      if user['profil'] == 'directeur' else None)
    return render_template('modifier_user.html', user=dict(user), secteurs=secteurs,
                           responsables=responsables, annee_forfait=annee, soldes_forfait=soldes_forfait)


def _corriger_soldes_forfait(conn, user_id, annee, cp, cc):
    stats = calculer_stats_forfait_jour(user_id, annee, conn=conn)
    # La saisie est le solde restant. Reconstituer la base pour conserver les
    # jours déjà enregistrés sans les déduire une seconde fois.
    base_cp = round(cp + stats['conge_paye'], 2) if cp is not None else None
    base_cc = round(cc + stats['conge_conv'], 2) if cc is not None else None
    conn.execute("""
        INSERT INTO forfait_conges_corrections (user_id, annee, base_cp, base_cc)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (user_id, annee) DO UPDATE SET
            base_cp = COALESCE(excluded.base_cp, forfait_conges_corrections.base_cp),
            base_cc = COALESCE(excluded.base_cc, forfait_conges_corrections.base_cc)
    """, (user_id, annee, base_cp, base_cc))


@admin_bp.route('/modifier_user/<int:user_id>', methods=['GET', 'POST'])
@login_required
def modifier_user(user_id):
    """Modifier un utilisateur existant (directeur et comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))
    
    conn = get_db()
    annee = aujourd_hui().year

    try:
        if request.method == 'POST':
            conn.execute('BEGIN IMMEDIATE')
            refus = verifier_action(conn)
            if refus is not None:
                return refus
            if session.get('profil') not in ('directeur', 'comptable'):
                flash('Accès non autorisé', 'error')
                return redirect(url_for('dashboard_bp.dashboard'))
            avant = conn.execute('SELECT profil FROM users WHERE id=?', (user_id,)).fetchone()
            if avant is None:
                flash('Utilisateur introuvable', 'error')
                return redirect(url_for('admin_bp.gestion_users'))
            nom = request.form.get('nom')
            prenom = request.form.get('prenom')
            login = request.form.get('login')
            profil = request.form.get('profil')
            secteur_id = request.form.get('secteur_id') or None
            responsable_id = request.form.get('responsable_id') or None
            nouveau_password = request.form.get('nouveau_password') or ''
            solde_initial = request.form.get('solde_initial', type=float) or 0
            date_entree = request.form.get('date_entree') or None

            # Compteurs conges payes
            cp_acquis = request.form.get('cp_acquis', type=float) or 0
            cp_a_prendre = request.form.get('cp_a_prendre', type=float) or 0
            cp_pris = request.form.get('cp_pris', type=float) or 0
            # Compteur conges conventionnels
            cc_solde = request.form.get('cc_solde', type=float) or 0

            erreurs = validate_password_strength(nouveau_password) if nouveau_password else []
            cp_corrige = cc_corrige = None
            if avant['profil'] == profil == 'directeur':
                try:
                    cp_corrige = _lire_jours_conges(request.form, 'forfait_cp_corrige', 'Congés payés', -366)
                    cc_corrige = _lire_jours_conges(request.form, 'forfait_cc_corrige', 'Congés conventionnels', -366)
                    if (cp_corrige is not None or cc_corrige is not None) and (
                        request.form.get('annee_forfait_corrigee', type=int) != annee
                    ):
                        raise ValueError('L’année civile a changé. Vérifiez les soldes affichés avant de réessayer.')
                except ValueError as exc:
                    erreurs.append(str(exc))
            if erreurs:
                for erreur in erreurs:
                    flash(erreur, 'error')
                user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
                return _formulaire_modifier_user(conn, user, annee)

            try:
                # Si nouveau mot de passe fourni, le hasher
                if nouveau_password:
                    password_hash = generate_password_hash(nouveau_password)
                    conn.execute('''
                        UPDATE users
                        SET nom=?, prenom=?, login=?, password=?, profil=?, secteur_id=?, responsable_id=?,
                            solde_initial=?, date_entree=?, cp_acquis=?, cp_a_prendre=?, cp_pris=?, cc_solde=?,
                            force_password_change=1
                        WHERE id=?
                    ''', (nom, prenom, login, password_hash, profil, secteur_id, responsable_id,
                          solde_initial, date_entree, cp_acquis, cp_a_prendre, cp_pris, cc_solde, user_id))
                else:
                    conn.execute('''
                        UPDATE users
                        SET nom=?, prenom=?, login=?, profil=?, secteur_id=?, responsable_id=?,
                            solde_initial=?, date_entree=?, cp_acquis=?, cp_a_prendre=?, cp_pris=?, cc_solde=?
                        WHERE id=?
                    ''', (nom, prenom, login, profil, secteur_id, responsable_id,
                          solde_initial, date_entree, cp_acquis, cp_a_prendre, cp_pris, cc_solde, user_id))

                correction_forfait = ''
                if cp_corrige is not None or cc_corrige is not None:
                    _corriger_soldes_forfait(conn, user_id, annee, cp_corrige, cc_corrige)
                    types = ' et '.join(libelle for valeur, libelle in (
                        (cp_corrige, 'CP'), (cc_corrige, 'CC')
                    ) if valeur is not None)
                    correction_forfait = f", conges_forfait_corriges={types} ({annee})"

                journaliser_action(
                    conn, ACTION_MODIF_USER,
                    cible_type='user', cible_id=user_id,
                    details=(f"profil_avant={avant['profil']}, profil={profil}, "
                             f"sessions_revoquees={'oui' if nouveau_password else 'non'}, "
                             f"mdp_modifie={'oui' if nouveau_password else 'non'}{correction_forfait}"),
                )
                conn.commit()
                flash(f'Utilisateur {prenom} {nom} modifié avec succès', 'success')
                return redirect(url_for('admin_bp.gestion_users'))
            except Exception:
                conn.rollback()
                logger.exception(
                    "Echec modification utilisateur (user_id=%s, par=%s)",
                    user_id, session.get('user_id'),
                )
                flash("Erreur lors de la modification. L'incident a ete journalise.", 'error')

        # Récupérer l'utilisateur
        user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
        if not user:
            flash('Utilisateur introuvable', 'error')
            return redirect(url_for('admin_bp.gestion_users'))

        return _formulaire_modifier_user(conn, user, annee)
    finally:
        conn.close()

@admin_bp.route('/toggle_user/<int:user_id>', methods=['POST'])
@login_required
def toggle_user(user_id):
    """Activer/Désactiver un utilisateur (directeur et comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        refus = verifier_action(conn)
        if refus is not None:
            return refus
        if session.get('profil') not in ('directeur', 'comptable'):
            flash('Accès non autorisé', 'error')
            return redirect(url_for('dashboard_bp.dashboard'))
        user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()

        if user:
            nouveau_statut = 0 if user['actif'] == 1 else 1
            conn.execute('UPDATE users SET actif = ? WHERE id = ?', (nouveau_statut, user_id))
            statut_texte = 'activé' if nouveau_statut == 1 else 'désactivé'
            journaliser_action(
                conn, ACTION_STATUT_USER,
                cible_type='user', cible_id=user_id,
                details=f"statut={statut_texte}, sessions_revoquees=oui",
            )
            conn.commit()
            flash(f'Utilisateur {user["prenom"]} {user["nom"]} {statut_texte}', 'success')
    finally:
        conn.close()
    return redirect(url_for('admin_bp.gestion_users'))

@admin_bp.route('/gestion_secteurs', methods=['GET', 'POST'])
@login_required
def gestion_secteurs():
    """Gestion des secteurs (directeur et comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    conn = get_db()

    try:
        if request.method == 'POST':
            action = request.form.get('action')

            if action == 'ajouter':
                nom = request.form.get('nom')
                description = request.form.get('description')
                type_secteur = request.form.get('type_secteur') or None
                synonymes = (request.form.get('synonymes') or '').strip() or None

                try:
                    conn.execute('''
                        INSERT INTO secteurs (nom, description, type_secteur, synonymes)
                        VALUES (?, ?, ?, ?)
                    ''', (nom, description, type_secteur, synonymes))
                    conn.commit()
                    flash(f'Secteur "{nom}" créé avec succès', 'success')
                except Exception as e:
                    flash(f'Erreur: {str(e)}', 'error')

            elif action == 'modifier':
                secteur_id = request.form.get('secteur_id')
                nom = request.form.get('nom')
                description = request.form.get('description')
                type_secteur = request.form.get('type_secteur') or None
                synonymes = (request.form.get('synonymes') or '').strip() or None

                if not nom:
                    flash('Le nom du secteur est requis', 'error')
                else:
                    try:
                        conn.execute('''
                            UPDATE secteurs SET nom = ?, description = ?, type_secteur = ?, synonymes = ?
                            WHERE id = ?
                        ''', (nom, description, type_secteur, synonymes, secteur_id))
                        conn.commit()
                        flash(f'Secteur "{nom}" modifié avec succès', 'success')
                    except Exception as e:
                        flash(f'Erreur: {str(e)}', 'error')

            elif action == 'supprimer':
                secteur_id = request.form.get('secteur_id')
                # Sérialiser le contrôle avec les reports du budget initial :
                # aucun report ne doit apparaître entre ce contrôle et le DELETE.
                conn.execute('BEGIN IMMEDIATE')
                refus = verifier_action(conn)
                if refus is not None:
                    return refus
                if session.get('profil') not in ('directeur', 'comptable'):
                    return 'Accès non autorisé', 403
                users_count = conn.execute(
                    'SELECT COUNT(*) as count FROM users WHERE secteur_id = ?',
                    (secteur_id,)
                ).fetchone()['count']

                if users_count > 0:
                    flash(f'Impossible de supprimer : {users_count} utilisateur(s) sont dans ce secteur', 'error')
                elif conn.execute('SELECT 1 FROM budget_initial_reports WHERE secteur_id = ? LIMIT 1',
                                  (secteur_id,)).fetchone():
                    flash('Impossible de supprimer : ce secteur conserve un report de budget initial. '
                          'Conservez le secteur pour préserver son historique budgétaire.', 'error')
                else:
                    # Les connexions n'activent pas PRAGMA foreign_keys : le
                    # ON DELETE CASCADE de stagiaires_creneaux ne jouerait pas,
                    # et une demi-journée orpheline ferait refuser les
                    # sauvegardes par le diagnostic de résilience.
                    retires = conn.execute(
                        'DELETE FROM stagiaires_creneaux WHERE secteur_id = ?',
                        (secteur_id,)).rowcount
                    conn.execute('DELETE FROM stagiaires_annonces_lectures WHERE secteur_id = ?',
                                 (secteur_id,))
                    # La suppression d'un secteur doit aussi retirer ses lieux
                    # habituels : foreign_keys n'est pas active sur ces connexions.
                    conn.execute('DELETE FROM equipe_lieux_affectations WHERE secteur_id = ?',
                                 (secteur_id,))
                    conn.execute('DELETE FROM equipe_lieux_options WHERE secteur_id = ?',
                                 (secteur_id,))
                    conn.execute('DELETE FROM secteurs WHERE id = ?', (secteur_id,))
                    conn.commit()
                    message = 'Secteur supprimé avec succès'
                    if retires:
                        message += (f" ; {retires} demi-journée{'s' if retires > 1 else ''} "
                                    f"d'emploi du temps de stagiaire "
                                    f"{'retirées' if retires > 1 else 'retirée'}")
                    flash(message, 'success')

            elif action == 'ajouter_type':
                code = request.form.get('code', '').strip().lower()
                libelle = request.form.get('libelle', '').strip()

                if not code or not libelle:
                    flash('Le code et le libellé sont requis', 'error')
                elif not re.match(r'^[a-z_]+$', code):
                    flash('Le code ne doit contenir que des lettres minuscules et des underscores', 'error')
                elif len(code) > 50:
                    flash('Le code ne doit pas dépasser 50 caractères', 'error')
                else:
                    try:
                        # Trouver l'ordre maximum actuel
                        max_ordre = conn.execute('SELECT MAX(ordre) as max_ordre FROM types_secteur').fetchone()['max_ordre']
                        ordre = (max_ordre or 0) + 1

                        conn.execute('''
                            INSERT INTO types_secteur (code, libelle, ordre)
                            VALUES (?, ?, ?)
                        ''', (code, libelle, ordre))
                        conn.commit()
                        flash(f'Type de secteur "{libelle}" créé avec succès', 'success')
                    except sqlite3.IntegrityError:
                        flash(f'Un type de secteur avec le code "{code}" existe déjà', 'error')
                    except Exception as e:
                        flash(f'Erreur: {str(e)}', 'error')

            elif action == 'supprimer_type':
                # Validation de type_id : doit être un entier valide
                type_id = request.form.get('type_id', type=int)

                if type_id is None:
                    flash('Type de secteur invalide.', 'error')
                else:
                    code_row = conn.execute('SELECT code FROM types_secteur WHERE id = ?', (type_id,)).fetchone()

                    if not code_row:
                        flash('Type de secteur introuvable.', 'error')
                    else:
                        code = code_row['code']
                        # Vérifier si le type est utilisé
                        secteurs_count = conn.execute(
                            'SELECT COUNT(*) as count FROM secteurs WHERE type_secteur = ?',
                            (code,)
                        ).fetchone()['count']

                        if secteurs_count > 0:
                            flash(f'Impossible de supprimer : {secteurs_count} secteur(s) utilisent ce type', 'error')
                        else:
                            conn.execute('DELETE FROM types_secteur WHERE id = ?', (type_id,))
                            conn.commit()
                            flash('Type de secteur supprimé avec succès', 'success')
        # Charger les secteurs
        secteurs = conn.execute('''
            SELECT s.*, COUNT(u.id) as nb_users
            FROM secteurs s
            LEFT JOIN users u ON s.id = u.secteur_id
            GROUP BY s.id
            ORDER BY s.nom
        ''').fetchall()

        # Charger les types de secteur depuis la base de données
        types_secteur = conn.execute('''
            SELECT * FROM types_secteur ORDER BY ordre, libelle
        ''').fetchall()

        return render_template('gestion_secteurs.html', secteurs=secteurs, types_secteur=types_secteur)
    finally:
        conn.close()

@admin_bp.route('/gestion_vacances', methods=['GET', 'POST'])
@login_required
def gestion_vacances():
    """Gestion des périodes de vacances scolaires (directeur et comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))
    
    conn = get_db()

    try:
        if request.method == 'POST':
            action = request.form.get('action')

            if action == 'ajouter':
                nom = request.form.get('nom')
                date_debut = request.form.get('date_debut')
                date_fin = request.form.get('date_fin')

                # Validation des dates
                if date_debut > date_fin:
                    flash('La date de fin doit être après la date de début', 'error')
                else:
                    try:
                        conn.execute('''
                            INSERT INTO periodes_vacances (nom, date_debut, date_fin, created_by)
                            VALUES (?, ?, ?, ?)
                        ''', (nom, date_debut, date_fin, session['user_id']))
                        conn.commit()
                        flash(f'Période "{nom}" ajoutée avec succès', 'success')
                    except Exception as e:
                        flash(f'Erreur: {str(e)}', 'error')

            elif action == 'supprimer':
                periode_id = request.form.get('periode_id')
                try:
                    conn.execute('DELETE FROM periodes_vacances WHERE id = ?', (periode_id,))
                    conn.commit()
                    flash('Période supprimée avec succès', 'success')
                except Exception as e:
                    flash(f'Erreur: {str(e)}', 'error')

        # Récupérer toutes les périodes
        periodes_raw = conn.execute('''
            SELECT * FROM periodes_vacances ORDER BY date_debut
        ''').fetchall()

        periodes = []
        for p in periodes_raw:
            periode_dict = dict(p)
            try:
                date_debut = datetime.strptime(periode_dict['date_debut'], '%Y-%m-%d').date()
                date_fin = datetime.strptime(periode_dict['date_fin'], '%Y-%m-%d').date()
                periode_dict['duree_jours'] = (date_fin - date_debut).days + 1
            except (TypeError, ValueError):
                periode_dict['duree_jours'] = None
            periodes.append(periode_dict)

        return render_template('gestion_vacances.html', periodes=periodes)
    finally:
        conn.close()

@admin_bp.route('/gestion_jours_feries', methods=['GET', 'POST'])
@login_required
def gestion_jours_feries():
    """Gestion des jours fériés (directeur/comptable)"""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        conn = get_db()
        try:
            conn.execute('BEGIN IMMEDIATE')
            refus = verifier_action(conn)
            if refus is not None:
                return refus
            if session.get('profil') not in ('directeur', 'comptable'):
                flash('Accès non autorisé', 'error')
                return redirect(url_for('dashboard_bp.dashboard'))
            if action == 'ajouter':
                date_brute = request.form.get('date', '')
                libelle = request.form.get('libelle', '').strip()
                try:
                    date_obj = datetime.strptime(date_brute, '%Y-%m-%d')
                except ValueError:
                    raise ValueError('Date invalide.') from None
                if not libelle:
                    raise ValueError('Date et libellé obligatoires.')
                date_iso = date_obj.date().isoformat()
                conn.execute('INSERT INTO jours_feries (annee, date, libelle) VALUES (?, ?, ?)',
                             (date_obj.year, date_iso, libelle))
                # Préserver les saisies réelles du forfait ; seul le préremplissage
                # sans horaire ni commentaire est réconcilié à l'ajout d'un férié.
                conn.execute("""DELETE FROM presence_forfait_jour WHERE date = ?
                    AND type_journee = 'travaille' AND (commentaire IS NULL OR commentaire = '')
                    AND matin_debut IS NULL AND matin_fin IS NULL
                    AND aprem_debut IS NULL AND aprem_fin IS NULL""", (date_iso,))
                message = f'Jour férié ajouté : {libelle}'
            elif action == 'solidarite':
                actif = designer_solidarite(conn, request.form.get('ferie_id', type=int))
                message = ('Journée de solidarité désignée : congé payé ou conventionnel, sans récupération.'
                           if actif else 'Désignation de solidarité retirée.')
            elif action == 'supprimer':
                ferie_id = request.form.get('ferie_id', type=int)
                ferie = conn.execute('SELECT * FROM jours_feries WHERE id = ?', (ferie_id,)).fetchone()
                if not ferie:
                    raise ValueError('Jour férié introuvable.')
                if ferie['solidarite']:
                    verifier_date_solidarite_libre(conn, ferie['date'], suppression_ferie=True)
                conn.execute('DELETE FROM jours_feries WHERE id = ?', (ferie_id,))
                message = 'Jour férié supprimé'
            else:
                raise ValueError('Action invalide.')
            conn.commit()
            flash(message, 'success')
        except sqlite3.IntegrityError:
            conn.rollback()
            flash('Ce jour férié existe déjà ou une solidarité est déjà désignée pour cette année.', 'error')
        except ValueError as exc:
            conn.rollback()
            flash(str(exc), 'error')
        finally:
            conn.close()
        return redirect(url_for('admin_bp.gestion_jours_feries'))

    # GET : afficher la liste
    conn = get_db()
    annee_actuelle = datetime.now().year
    
    jours_feries_raw = conn.execute('''
        SELECT * FROM jours_feries 
        WHERE annee >= ?
        ORDER BY date
    ''', (annee_actuelle,)).fetchall()
    
    # Enrichir avec le jour de la semaine
    jours_semaine = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']
    jours_feries = []
    for f in jours_feries_raw:
        date_obj = datetime.strptime(f['date'], '%Y-%m-%d')
        ferie_dict = dict(f)
        ferie_dict['jour_semaine'] = jours_semaine[date_obj.weekday()]
        jours_feries.append(ferie_dict)
    
    conn.close()
    
    return render_template('gestion_jours_feries.html', jours_feries=jours_feries)
