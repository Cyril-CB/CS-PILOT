"""
Blueprint budget_bp - Gestion des budgets par secteur.

Fonctionnalites :
- Vue d'ensemble des budgets (direction/comptable)
- Detail budget par secteur avec repartition par poste de depense
- Support des periodes pour l'accueil de loisirs (mercredis + 5 vacances)
- Onglet parametrage (repartition) et onglet budget reel (depenses effectives)
- Gestion des postes de depense (CRUD + association types de secteur)
- Controle des droits : direction/comptable definissent le global,
  responsables ajustent la repartition sans depasser le global
"""
import calendar
import io
import json
import sqlite3
from datetime import datetime, date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify, current_app
from database import get_db
from utils import login_required
from app_options import get_option_bool
from sessions_securite import verifier_action
from budget_calculs import (
    BudgetRefuse, appliquer_calculs, contexte_valide, donnees_reference, message_budget,
    montant as montant_budget, mois_arrete, parametres,
    reference_budget, reporter_automatiques, verifier_reference as verifier_budget,
)
from budget_charges import (
    calculer_taux, compte_charge, preparer_transition, simulation_enregistree, taux_actifs,
)

budget_bp = Blueprint('budget_bp', __name__)

DEFAULT_TYPES_SECTEUR_LABELS = {
    'creche': 'Crèche',
    'accueil_loisirs': 'Accueil de loisirs',
    'famille': 'Secteur famille',
    'emploi_formation': 'Emploi/formation',
    'administratif': 'Administratif',
    'entretien': 'Entretien',
}

# Ordre : Mercredis, puis vacances dans l'ordre chronologique d'une annee scolaire
PERIODES_ALP = ['mercredis', 'hiver', 'printemps', 'ete', 'toussaint', 'noel']
PERIODES_ALP_LABELS = {
    'mercredis': 'Mercredis',
    'hiver': 'Hiver',
    'printemps': 'Printemps',
    'ete': 'Été',
    'toussaint': 'Toussaint',
    'noel': 'Noël',
}

# Mots-cles pour associer un nom de periode de vacances a une categorie budgetaire
_VACATION_KEYWORDS = {
    'hiver': ['hiver'],
    'printemps': ['printemps', 'pâques', 'paques'],
    'ete': ['été', 'ete', 'estival'],
    'toussaint': ['toussaint', 'automne'],
    'noel': ['noël', 'noel'],
}


def _get_types_secteur_labels(conn):
    """Retourne le mapping {code: libellé} des types de secteur configurés."""
    try:
        rows = conn.execute('''
            SELECT code, libelle FROM types_secteur
            ORDER BY ordre, libelle
        ''').fetchall()
    except sqlite3.OperationalError:
        current_app.logger.warning(
            "Table types_secteur introuvable, fallback sur les libellés par défaut dans budget."
        )
        return DEFAULT_TYPES_SECTEUR_LABELS
    return {row['code']: row['libelle'] for row in rows}


def _match_vacation_category(nom_periode):
    """Associe un nom de periode de vacances a une categorie budgetaire."""
    nom_lower = nom_periode.lower()
    for cat, keywords in _VACATION_KEYWORDS.items():
        for kw in keywords:
            if kw in nom_lower:
                return cat
    return None


def _calculer_jours_ouvres_periodes(annee, conn):
    """Calcule le nombre de jours ouvres par periode pour l'accueil de loisirs.

    Retourne un dict {periode: nb_jours} pour chaque periode ALP.
    - mercredis : nb de mercredis en periode scolaire (hors vacances, hors feries)
    - hiver/printemps/ete/toussaint/noel : nb de jours ouvres dans chaque
      periode de vacances (lun-ven hors feries)
    """
    # Recuperer les jours feries de l'annee
    feries_rows = conn.execute(
        'SELECT date FROM jours_feries WHERE annee = ?', (annee,)
    ).fetchall()
    jours_feries = {row['date'] for row in feries_rows}

    # Recuperer les periodes de vacances qui chevauchent l'annee
    periodes_vac = conn.execute('''
        SELECT nom, date_debut, date_fin FROM periodes_vacances
        WHERE date_debut <= ? AND date_fin >= ?
        ORDER BY date_debut
    ''', (f'{annee}-12-31', f'{annee}-01-01')).fetchall()

    # Construire un ensemble de tous les jours de vacances dans l'annee
    jours_vacances = set()
    # Dict {categorie: [(date_debut, date_fin), ...]} pour le calcul par periode
    vacances_par_cat = {}

    for pv in periodes_vac:
        cat = _match_vacation_category(pv['nom'])
        if not cat:
            continue

        d_debut = max(
            date.fromisoformat(pv['date_debut']),
            date(annee, 1, 1)
        )
        d_fin = min(
            date.fromisoformat(pv['date_fin']),
            date(annee, 12, 31)
        )

        if cat not in vacances_par_cat:
            vacances_par_cat[cat] = []
        vacances_par_cat[cat].append((d_debut, d_fin))

        d = d_debut
        while d <= d_fin:
            jours_vacances.add(d)
            d += timedelta(days=1)

    result = {}

    # Calculer les jours ouvres par periode de vacances
    for cat in ['hiver', 'printemps', 'ete', 'toussaint', 'noel']:
        nb = 0
        if cat in vacances_par_cat:
            for d_debut, d_fin in vacances_par_cat[cat]:
                d = d_debut
                while d <= d_fin:
                    # Jour ouvre = lundi-vendredi et pas ferie
                    if d.weekday() < 5 and d.isoformat() not in jours_feries:
                        nb += 1
                    d += timedelta(days=1)
        result[cat] = nb

    # Calculer les mercredis en periode scolaire
    nb_mercredis = 0
    d = date(annee, 1, 1)
    # Avancer au premier mercredi
    while d.weekday() != 2:
        d += timedelta(days=1)
    while d.year == annee:
        if d not in jours_vacances and d.isoformat() not in jours_feries:
            nb_mercredis += 1
        d += timedelta(days=7)
    result['mercredis'] = nb_mercredis

    return result


# ============================================================
# VUE D'ENSEMBLE DES BUDGETS
# ============================================================

@budget_bp.route('/gestion_budgets')
@login_required
def gestion_budgets():
    """Vue d'ensemble des budgets - direction/comptable."""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    annee = request.args.get('annee', type=int, default=datetime.now().year)
    conn = get_db()
    types_labels = _get_types_secteur_labels(conn)

    # Recuperer tous les secteurs avec leur type
    secteurs = conn.execute('''
        SELECT s.*, COUNT(u.id) as nb_users
        FROM secteurs s
        LEFT JOIN users u ON s.id = u.secteur_id AND u.actif = 1
        GROUP BY s.id
        ORDER BY s.nom
    ''').fetchall()

    # Recuperer les budgets existants pour l'annee
    budgets_raw = conn.execute('''
        SELECT b.*, s.nom as secteur_nom, s.type_secteur
        FROM budgets b
        JOIN secteurs s ON b.secteur_id = s.id
        WHERE b.annee = ?
    ''', (annee,)).fetchall()
    budgets_map = {b['secteur_id']: dict(b) for b in budgets_raw}

    # Pour chaque budget existant, calculer le total reparti et le total reel
    for secteur_id, budget in budgets_map.items():
        total_reparti = conn.execute('''
            SELECT COALESCE(SUM(bl.montant), 0) as total
            FROM budget_lignes bl
            WHERE bl.budget_id = ?
        ''', (budget['id'],)).fetchone()['total']
        budget['total_reparti'] = total_reparti
        budget['pct_reparti'] = round(
            (total_reparti / budget['montant_global'] * 100) if budget['montant_global'] > 0 else 0, 1
        )

        total_reel = conn.execute('''
            SELECT COALESCE(SUM(brl.montant), 0) as total
            FROM budget_reel_lignes brl
            WHERE brl.budget_id = ?
        ''', (budget['id'],)).fetchone()['total']
        budget['total_reel'] = total_reel
        budget['pct_reel'] = round(
            (total_reel / budget['montant_global'] * 100) if budget['montant_global'] > 0 else 0, 1
        )

    # Construire la liste enrichie des secteurs
    secteurs_data = []
    for s in secteurs:
        sd = dict(s)
        sd['type_label'] = types_labels.get(s['type_secteur'], 'Non défini')
        sd['budget'] = budgets_map.get(s['id'])
        secteurs_data.append(sd)

    conn.close()

    return render_template('gestion_budgets.html',
                           secteurs=secteurs_data,
                           annee=annee,
                           types_labels=types_labels)


# ============================================================
# DETAIL BUDGET D'UN SECTEUR
# ============================================================

@budget_bp.route('/budget_secteur/<int:secteur_id>')
@login_required
def budget_secteur(secteur_id):
    """Detail du budget d'un secteur."""
    profil = session.get('profil')
    user_id = session.get('user_id')

    conn = get_db()
    secteur = conn.execute('SELECT * FROM secteurs WHERE id = ?', (secteur_id,)).fetchone()
    if not secteur:
        flash('Secteur introuvable', 'error')
        conn.close()
        return redirect(url_for('budget_bp.gestion_budgets'))

    # Verifier les droits d'acces
    if profil == 'responsable':
        user = conn.execute('SELECT secteur_id FROM users WHERE id = ?', (user_id,)).fetchone()
        if not user or user['secteur_id'] != secteur_id:
            flash('Accès non autorisé', 'error')
            conn.close()
            return redirect(url_for('dashboard_bp.dashboard'))
    elif profil not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        conn.close()
        return redirect(url_for('dashboard_bp.dashboard'))

    annee = request.args.get('annee', type=int, default=datetime.now().year)
    onglet = request.args.get('onglet', default='parametrage')
    types_labels = _get_types_secteur_labels(conn)
    is_alp = secteur['type_secteur'] == 'accueil_loisirs'
    peut_modifier_global = profil in ['directeur', 'comptable']
    peut_modifier_reel = profil in ['directeur', 'comptable']

    # Recuperer ou creer le budget
    budget = conn.execute(
        'SELECT * FROM budgets WHERE secteur_id = ? AND annee = ?',
        (secteur_id, annee)
    ).fetchone()

    budget_data = dict(budget) if budget else {
        'id': None, 'secteur_id': secteur_id, 'annee': annee,
        'montant_global': 0
    }

    # Recuperer les postes de depense pour ce type de secteur
    type_secteur = secteur['type_secteur'] or ''
    postes = conn.execute('''
        SELECT pd.* FROM postes_depense pd
        JOIN postes_depense_secteur_types pdst ON pd.id = pdst.poste_depense_id
        WHERE pdst.type_secteur = ? AND pd.actif = 1
        ORDER BY pd.nom
    ''', (type_secteur,)).fetchall()

    # Recuperer les lignes budgetaires previsionnelles
    lignes_map = {}
    if budget:
        lignes = conn.execute(
            'SELECT * FROM budget_lignes WHERE budget_id = ?',
            (budget['id'],)
        ).fetchall()
        for l in lignes:
            key = (l['poste_depense_id'], l['periode'])
            lignes_map[key] = dict(l)

    # Recuperer les lignes de depenses reelles
    reel_map = {}
    if budget:
        reel_lignes = conn.execute(
            'SELECT * FROM budget_reel_lignes WHERE budget_id = ?',
            (budget['id'],)
        ).fetchall()
        for rl in reel_lignes:
            key = (rl['poste_depense_id'], rl['periode'])
            reel_map[key] = dict(rl)

    # Jours ouvres par periode pour ALP
    jours_ouvres = {}
    if is_alp:
        jours_ouvres = _calculer_jours_ouvres_periodes(annee, conn)

    # Construire les donnees pour le template
    postes_data = []
    total_global_reparti = 0
    total_global_reel = 0
    has_depassement = False

    for p in postes:
        poste_info = dict(p)
        if is_alp:
            # Pour ALP : une ligne par periode
            periodes_data = []
            total_poste = 0
            total_poste_reel = 0
            for per in PERIODES_ALP:
                ligne = lignes_map.get((p['id'], per))
                montant = ligne['montant'] if ligne else 0
                reel_ligne = reel_map.get((p['id'], per))
                montant_reel = reel_ligne['montant'] if reel_ligne else 0
                periodes_data.append({
                    'periode': per,
                    'label': PERIODES_ALP_LABELS[per],
                    'montant': montant,
                    'reel': montant_reel,
                    'solde': montant - montant_reel,
                })
                total_poste += montant
                total_poste_reel += montant_reel
            poste_info['periodes'] = periodes_data
            poste_info['total'] = total_poste
            poste_info['total_reel'] = total_poste_reel
            poste_info['solde'] = total_poste - total_poste_reel
            if total_poste_reel > total_poste and total_poste > 0:
                has_depassement = True
            total_global_reparti += total_poste
            total_global_reel += total_poste_reel
        else:
            # Pour les autres : une seule ligne annuelle
            ligne = lignes_map.get((p['id'], 'annuel'))
            poste_info['montant'] = ligne['montant'] if ligne else 0
            reel_ligne = reel_map.get((p['id'], 'annuel'))
            poste_info['reel'] = reel_ligne['montant'] if reel_ligne else 0
            poste_info['solde'] = poste_info['montant'] - poste_info['reel']
            if poste_info['reel'] > poste_info['montant'] and poste_info['montant'] > 0:
                has_depassement = True
            total_global_reparti += poste_info['montant']
            total_global_reel += poste_info['reel']

        postes_data.append(poste_info)

    budget_data['total_reparti'] = total_global_reparti
    budget_data['reste'] = budget_data['montant_global'] - total_global_reparti
    budget_data['total_reel'] = total_global_reel
    budget_data['solde_reel'] = budget_data['montant_global'] - total_global_reel

    conn.close()

    return render_template('budget_secteur.html',
                           secteur=dict(secteur),
                           budget=budget_data,
                           postes=postes_data,
                           annee=annee,
                           onglet=onglet,
                           is_alp=is_alp,
                           periodes_labels=PERIODES_ALP_LABELS,
                           periodes=PERIODES_ALP,
                           jours_ouvres=jours_ouvres,
                           peut_modifier_global=peut_modifier_global,
                           peut_modifier_reel=peut_modifier_reel,
                           has_depassement=has_depassement,
                           types_labels=types_labels)


# ============================================================
# SAUVEGARDE DU BUDGET PREVISIONNEL (AJAX)
# ============================================================

@budget_bp.route('/api/budget/save', methods=['POST'])
@login_required
def api_budget_save():
    """Sauvegarde du budget previsionnel via AJAX."""
    profil = session.get('profil')
    user_id = session.get('user_id')

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Données manquantes'}), 400

    secteur_id = data.get('secteur_id')
    annee = data.get('annee')
    montant_global = data.get('montant_global')
    lignes = data.get('lignes', [])

    if not secteur_id or not annee:
        return jsonify({'error': 'Secteur et année requis'}), 400

    conn = get_db()

    # Verifier le secteur
    secteur = conn.execute('SELECT * FROM secteurs WHERE id = ?', (secteur_id,)).fetchone()
    if not secteur:
        conn.close()
        return jsonify({'error': 'Secteur introuvable'}), 404

    # Verifier les droits
    if profil == 'responsable':
        user = conn.execute('SELECT secteur_id FROM users WHERE id = ?', (user_id,)).fetchone()
        if not user or user['secteur_id'] != int(secteur_id):
            conn.close()
            return jsonify({'error': 'Accès non autorisé'}), 403
    elif profil not in ['directeur', 'comptable']:
        conn.close()
        return jsonify({'error': 'Accès non autorisé'}), 403

    try:
        # Recuperer ou creer le budget
        budget = conn.execute(
            'SELECT * FROM budgets WHERE secteur_id = ? AND annee = ?',
            (secteur_id, annee)
        ).fetchone()

        if budget:
            budget_id = budget['id']
            # Seul direction/comptable peut modifier le global
            if profil in ['directeur', 'comptable'] and montant_global is not None:
                conn.execute('''
                    UPDATE budgets SET montant_global = ?, modifie_par = ?,
                    updated_at = CURRENT_TIMESTAMP WHERE id = ?
                ''', (float(montant_global), user_id, budget_id))
        else:
            if profil not in ['directeur', 'comptable']:
                conn.close()
                return jsonify({'error': 'Seule la direction peut créer un budget'}), 403
            conn.execute('''
                INSERT INTO budgets (secteur_id, annee, montant_global, cree_par, modifie_par)
                VALUES (?, ?, ?, ?, ?)
            ''', (secteur_id, annee, float(montant_global or 0), user_id, user_id))
            budget_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]

        # Calculer le montant global effectif pour la validation
        budget_after = conn.execute(
            'SELECT montant_global FROM budgets WHERE id = ?', (budget_id,)
        ).fetchone()
        montant_global_effectif = budget_after['montant_global']

        # Calculer le total des lignes soumises
        total_lignes = sum(float(l.get('montant', 0)) for l in lignes)
        if total_lignes > montant_global_effectif + 0.01:  # tolerance arrondi
            conn.close()
            return jsonify({
                'error': f'Le total réparti ({total_lignes:.2f} €) dépasse le budget global ({montant_global_effectif:.2f} €)'
            }), 400

        # Sauvegarder les lignes
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        for l in lignes:
            poste_id = l.get('poste_depense_id')
            periode = l.get('periode', 'annuel')
            montant = float(l.get('montant', 0))

            conn.execute('''
                INSERT INTO budget_lignes (budget_id, poste_depense_id, periode, montant, modifie_par, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(budget_id, poste_depense_id, periode)
                DO UPDATE SET montant = ?, modifie_par = ?, updated_at = ?
            ''', (budget_id, poste_id, periode, montant, user_id, now,
                  montant, user_id, now))

        conn.commit()
        conn.close()

        return jsonify({
            'success': True,
            'message': 'Budget sauvegardé avec succès',
            'budget_id': budget_id,
            'total_reparti': total_lignes,
            'reste': montant_global_effectif - total_lignes
        })

    except Exception as e:
        conn.close()
        return jsonify({'error': str(e)}), 500


# ============================================================
# SAUVEGARDE DU BUDGET REEL (AJAX)
# ============================================================

@budget_bp.route('/api/budget/save_reel', methods=['POST'])
@login_required
def api_budget_save_reel():
    """Sauvegarde des depenses reelles via AJAX (direction/comptable)."""
    profil = session.get('profil')
    user_id = session.get('user_id')

    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Données manquantes'}), 400

    secteur_id = data.get('secteur_id')
    annee = data.get('annee')
    lignes = data.get('lignes', [])

    if not secteur_id or not annee:
        return jsonify({'error': 'Secteur et année requis'}), 400

    conn = get_db()

    # Verifier que le budget existe
    budget = conn.execute(
        'SELECT id FROM budgets WHERE secteur_id = ? AND annee = ?',
        (secteur_id, annee)
    ).fetchone()

    if not budget:
        conn.close()
        return jsonify({'error': 'Aucun budget défini pour ce secteur et cette année'}), 404

    budget_id = budget['id']

    try:
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        for l in lignes:
            poste_id = l.get('poste_depense_id')
            periode = l.get('periode', 'annuel')
            montant = float(l.get('montant', 0))

            conn.execute('''
                INSERT INTO budget_reel_lignes (budget_id, poste_depense_id, periode, montant, modifie_par, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(budget_id, poste_depense_id, periode)
                DO UPDATE SET montant = ?, modifie_par = ?, updated_at = ?
            ''', (budget_id, poste_id, periode, montant, user_id, now,
                  montant, user_id, now))

        conn.commit()

        # Calculer le nouveau total reel
        total_reel = conn.execute('''
            SELECT COALESCE(SUM(montant), 0) as total
            FROM budget_reel_lignes WHERE budget_id = ?
        ''', (budget_id,)).fetchone()['total']

        montant_global = conn.execute(
            'SELECT montant_global FROM budgets WHERE id = ?', (budget_id,)
        ).fetchone()['montant_global']

        conn.close()

        return jsonify({
            'success': True,
            'message': 'Dépenses réelles sauvegardées',
            'total_reel': total_reel,
            'solde_reel': montant_global - total_reel
        })

    except Exception as e:
        conn.close()
        return jsonify({'error': str(e)}), 500


# ============================================================
# GESTION DES POSTES DE DEPENSE
# ============================================================

@budget_bp.route('/gestion_postes_depense', methods=['GET', 'POST'])
@login_required
def gestion_postes_depense():
    """Gestion des postes de depense (direction/comptable)."""
    if session.get('profil') not in ['directeur', 'comptable']:
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    conn = get_db()
    types_labels = _get_types_secteur_labels(conn)

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'ajouter':
            nom = request.form.get('nom', '').strip()
            types_selected = request.form.getlist('types_secteur')

            if not nom:
                flash('Le nom du poste de dépense est requis', 'error')
            elif not types_selected:
                flash('Sélectionnez au moins un type de secteur', 'error')
            else:
                try:
                    conn.execute('INSERT INTO postes_depense (nom) VALUES (?)', (nom,))
                    poste_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
                    for ts in types_selected:
                        conn.execute('''
                            INSERT INTO postes_depense_secteur_types (poste_depense_id, type_secteur)
                            VALUES (?, ?)
                        ''', (poste_id, ts))
                    conn.commit()
                    flash(f'Poste "{nom}" créé avec succès', 'success')
                except Exception as e:
                    flash(f'Erreur : {str(e)}', 'error')

        elif action == 'modifier':
            poste_id = request.form.get('poste_id', type=int)
            nom = request.form.get('nom', '').strip()
            types_selected = request.form.getlist('types_secteur')

            if not nom:
                flash('Le nom du poste de dépense est requis', 'error')
            elif not types_selected:
                flash('Sélectionnez au moins un type de secteur', 'error')
            else:
                try:
                    conn.execute('UPDATE postes_depense SET nom = ? WHERE id = ?', (nom, poste_id))
                    # Supprimer les anciennes associations et recreer
                    conn.execute(
                        'DELETE FROM postes_depense_secteur_types WHERE poste_depense_id = ?',
                        (poste_id,)
                    )
                    for ts in types_selected:
                        conn.execute('''
                            INSERT INTO postes_depense_secteur_types (poste_depense_id, type_secteur)
                            VALUES (?, ?)
                        ''', (poste_id, ts))
                    conn.commit()
                    flash(f'Poste "{nom}" modifié avec succès', 'success')
                except Exception as e:
                    flash(f'Erreur : {str(e)}', 'error')

        elif action == 'supprimer':
            poste_id = request.form.get('poste_id', type=int)
            # Verifier si le poste est utilise dans des lignes budgetaires
            nb_lignes = conn.execute(
                'SELECT COUNT(*) as nb FROM budget_lignes WHERE poste_depense_id = ?',
                (poste_id,)
            ).fetchone()['nb']
            if nb_lignes > 0:
                flash(
                    f'Impossible de supprimer : ce poste est utilisé dans {nb_lignes} ligne(s) budgétaire(s). '
                    'Vous pouvez le désactiver à la place.',
                    'error'
                )
            else:
                conn.execute(
                    'DELETE FROM postes_depense_secteur_types WHERE poste_depense_id = ?',
                    (poste_id,)
                )
                conn.execute('DELETE FROM postes_depense WHERE id = ?', (poste_id,))
                conn.commit()
                flash('Poste de dépense supprimé', 'success')

        elif action == 'toggle_actif':
            poste_id = request.form.get('poste_id', type=int)
            poste = conn.execute('SELECT actif FROM postes_depense WHERE id = ?', (poste_id,)).fetchone()
            if poste:
                new_val = 0 if poste['actif'] else 1
                conn.execute('UPDATE postes_depense SET actif = ? WHERE id = ?', (new_val, poste_id))
                conn.commit()
                statut = 'activé' if new_val else 'désactivé'
                flash(f'Poste {statut}', 'success')

        return redirect(url_for('budget_bp.gestion_postes_depense'))

    # GET : recuperer tous les postes avec leurs associations
    postes = conn.execute('''
        SELECT pd.* FROM postes_depense pd ORDER BY pd.nom
    ''').fetchall()

    postes_data = []
    for p in postes:
        pd = dict(p)
        types = conn.execute('''
            SELECT type_secteur FROM postes_depense_secteur_types
            WHERE poste_depense_id = ?
        ''', (p['id'],)).fetchall()
        pd['types_secteur'] = [t['type_secteur'] for t in types]
        postes_data.append(pd)

    conn.close()

    return render_template('gestion_postes_depense.html',
                           postes=postes_data,
                           types_labels=types_labels)


# ============================================================
# BUDGET RESPONSABLE (ACCES DIRECT)
# ============================================================

@budget_bp.route('/mon_budget')
@login_required
def mon_budget():
    """Raccourci pour les responsables vers le budget de leur secteur."""
    user_id = session.get('user_id')
    conn = get_db()
    user = conn.execute('SELECT secteur_id FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()

    if not user or not user['secteur_id']:
        flash('Aucun secteur associé à votre compte', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    return redirect(url_for('budget_bp.budget_secteur', secteur_id=user['secteur_id']))

# ============================================================
# MODULE BUDGET PREVISIONNEL
# ============================================================

NOMS_MOIS = [
    '', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
    'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'
]


def _can_access_budget_previsionnel(profil):
    if profil in ['directeur', 'comptable']:
        return True
    if profil == 'responsable':
        return get_option_bool('budget_previsionnel_responsable_autorise')
    return False


def _secteur_allowed_codes(conn, secteur_id):
    """Codes (analytiques + comptes du plan) rattachés à un secteur."""
    allowed = set()
    if not secteur_id:
        return allowed
    for r in conn.execute(
        'SELECT code_analytique FROM budget_prev_config_codes WHERE secteur_id = ?', (secteur_id,)
    ).fetchall():
        c = (r['code_analytique'] or '').strip()
        if c:
            allowed.add(c)
    for r in conn.execute(
        'SELECT compte_num FROM comptabilite_comptes WHERE secteur_id = ?', (secteur_id,)
    ).fetchall():
        c = (r['compte_num'] or '').strip()
        if c:
            allowed.add(c)
    return allowed


def _code_allowed(code_analytique, compte_num, allowed_codes):
    """Une écriture FEC est rattachée au secteur si son code analytique
    correspond exactement, ou si son compte commence par un code autorisé."""
    if not allowed_codes:
        return False
    code_ana = (code_analytique or '').strip()
    compte = (compte_num or '').strip()
    for code in allowed_codes:
        if code_ana == code or compte.startswith(code):
            return True
    return False


def _totaux_budget(rows):
    """Un montant inconnu rend son total et le résultat inconnus, pas nuls."""
    totaux = {}
    for suffix in ('temp', 'def'):
        for nature in ('charges', 'produits'):
            valeurs = [r[suffix] for r in rows if r['nature'] == nature]
            totaux[f'{nature}_{suffix}'] = (
                None if any(v is None for v in valeurs) else round(sum(valeurs), 2)
            )
        charges = totaux[f'charges_{suffix}']
        produits = totaux[f'produits_{suffix}']
        totaux[f'resultat_{suffix}'] = (
            None if charges is None or produits is None else round(produits - charges, 2)
        )
    return totaux


def _compute_budget_previsionnel(conn, type_budget, annee, secteur_id=None, inflation=0, global_mode=False, *, comptes_seuls=False):
    if global_mode:
        return _budget_global(conn, type_budget, annee, inflation)
    years = [annee - 2, annee - 1, annee]
    rows = conn.execute('''
        SELECT compte_num, libelle, code_analytique, annee, mois, montant
        FROM bilan_fec_donnees
        WHERE annee IN (?, ?, ?)
          AND (compte_num LIKE '6%' OR compte_num LIKE '7%')
    ''', (years[0], years[1], years[2])).fetchall()

    allowed_codes = set()
    if secteur_id and not global_mode:
        allowed_codes = _secteur_allowed_codes(conn, secteur_id)

    def row_allowed(r):
        if global_mode or not secteur_id:
            return True
        return _code_allowed(r['code_analytique'], r['compte_num'], allowed_codes)

    pcg_rows = conn.execute('SELECT compte_num, libelle FROM plan_comptable_general').fetchall()
    pcg = {r['compte_num']: r['libelle'] for r in pcg_rows}

    totals = {}
    monthly = {}
    arrete = mois_arrete(conn, type_budget, annee, secteur_id)
    last_month = arrete or 0
    for r in rows:
        if not row_allowed(r):
            continue
        compte = r['compte_num']
        an = r['annee']
        mois = r['mois']
        montant = float(r['montant'] or 0)
        if compte not in totals:
            totals[compte] = {
                'compte_num': compte,
                'libelle': pcg.get(compte) or r['libelle'] or compte,
                'N-2': 0.0, 'N-1': 0.0, 'N': 0.0
            }
            monthly[compte] = {}
        if an == annee - 2:
            totals[compte]['N-2'] += montant
        elif an == annee - 1:
            totals[compte]['N-1'] += montant
        elif an == annee:
            totals[compte]['N'] += montant
        monthly[compte].setdefault(an, {})
        monthly[compte][an][mois] = monthly[compte][an].get(mois, 0) + montant

    saisies_map = {}
    if global_mode:
        # Vue globale : consolidation des valeurs définitives saisies par les
        # secteurs (même logique que la colonne « Initial » en actualisé). Le
        # temporaire reste calculé depuis le FEC tous secteurs confondus.
        saved = conn.execute('''
            SELECT compte_num, SUM(valeur_def) AS total_def
            FROM budget_prev_saisies
            WHERE type_budget = ? AND annee = ?
            GROUP BY compte_num
        ''', (type_budget, annee)).fetchall()
        for s in saved:
            saisies_map[s['compte_num']] = {
                'valeur_temp': None,
                'valeur_def': float(s['total_def'] or 0),
                'commentaire': ''
            }
    elif secteur_id:
        saved = conn.execute('''
            SELECT compte_num, valeur_temp, valeur_def, commentaire
            FROM budget_prev_saisies
            WHERE type_budget = ? AND annee = ? AND secteur_id = ?
        ''', (type_budget, annee, secteur_id)).fetchall()
        for s in saved:
            saisies_map[s['compte_num']] = {
                'valeur_temp': s['valeur_temp'],
                'valeur_def': float(s['valeur_def']) if s['valeur_def'] is not None else None,
                'commentaire': s['commentaire'] or ''
            }

    # En budget actualisé, le budget initial (définitif) de la même année est
    # affiché en face pour mesurer l'écart d'atterrissage. En vue globale, on
    # consolide l'initial de tous les secteurs.
    initial_map = {}
    if type_budget == 'actualise':
        if global_mode:
            init_rows = conn.execute('''
                SELECT compte_num, SUM(valeur_def) AS total_def
                FROM budget_prev_saisies
                WHERE type_budget = 'initial' AND annee = ?
                GROUP BY compte_num
            ''', (annee,)).fetchall()
        elif secteur_id:
            init_rows = conn.execute('''
                SELECT compte_num, valeur_def AS total_def
                FROM budget_prev_saisies
                WHERE type_budget = 'initial' AND annee = ? AND secteur_id = ?
            ''', (annee, secteur_id)).fetchall()
        else:
            init_rows = []
        initial_map = {r['compte_num']: float(r['total_def'] or 0) for r in init_rows}

    # Comptes ajoutés manuellement au budget : une ligne de saisie existe mais
    # le compte n'a aucune écriture FEC sur N-2..N (ex. compte tout neuf), donc
    # il n'entre jamais dans totals. On l'ajoute avec un historique à zéro.
    # En actualisé, un compte budgété à l'initial de la même année reste visible.
    if global_mode:
        lignes_manuelles = conn.execute('''
            SELECT DISTINCT compte_num FROM budget_prev_saisies
            WHERE annee = ? AND type_budget IN ('initial', ?)
        ''', (annee, type_budget)).fetchall()
    elif secteur_id:
        lignes_manuelles = conn.execute('''
            SELECT DISTINCT compte_num FROM budget_prev_saisies
            WHERE annee = ? AND secteur_id = ? AND type_budget IN ('initial', ?)
        ''', (annee, secteur_id, type_budget)).fetchall()
    else:
        lignes_manuelles = []
    comptes_manuels = set()
    for r in lignes_manuelles:
        compte = (r['compte_num'] or '').strip()
        if not compte or compte in totals or not compte.startswith(('6', '7')):
            continue
        comptes_manuels.add(compte)
        totals[compte] = {
            'compte_num': compte,
            'libelle': pcg.get(compte) or compte,
            'N-2': 0.0, 'N-1': 0.0, 'N': 0.0
        }
        monthly[compte] = {}

    accounts = []
    for compte, vals in totals.items():
        n2 = round(vals['N-2'], 2)
        n1 = round(vals['N-1'], 2)
        n_full = round(vals['N'], 2)
        nature = 'charges' if compte.startswith('6') else 'produits'
        # Comptes 63/64 : mode explicite ; le premier 641 est le brut de base.
        is_salary = compte.startswith(('63', '64'))
        n_partiel = round(sum(
            m for month, m in monthly.get(compte, {}).get(annee, {}).items()
            if month <= last_month
        ), 2)
        if type_budget == 'initial':
            if nature == 'produits':
                temp = n1
            elif is_salary:
                temp = n1
            else:
                base = n_full if n_full else n1
                temp = base * (1 + (inflation / 100))
            col_n = n_full
        else:
            if is_salary:
                temp = n1
            else:
                n1_restant = round(sum(
                    m for month, m in monthly.get(compte, {}).get(annee - 1, {}).items()
                    if month > last_month
                ), 2)
                temp = n_partiel + n1_restant
            col_n = n_partiel

        save_data = saisies_map.get(compte, {})
        saved_temp = save_data.get('valeur_temp')
        if saved_temp is not None:
            temp = float(saved_temp)
        account = {
            'compte_num': compte,
            'libelle': vals['libelle'],
            'categorie': compte[:2],
            'nature': nature,
            'is_salary': is_salary,
            # « manuel » ne vaut True que si une ligne de saisie du type courant
            # existe : en actualisé, un compte hérité du seul budget initial est
            # affiché mais sans bouton de retrait (qui n'aurait rien à supprimer).
            'manuel': compte in comptes_manuels and compte in saisies_map,
            'N-2': n2,
            'N-1': n1,
            'N': round(col_n, 2),
            'temp': round(temp, 2),
            'def': round(save_data['valeur_def'], 2) if save_data.get('valeur_def') is not None else None,
            'commentaire': save_data.get('commentaire', '')
        }
        if type_budget == 'actualise':
            account['initial'] = round(initial_map.get(compte, 0.0), 2)
        # La proposition affichée peut être recalculée même après effacement.
        # Les éditions du tableau doivent conserver le temporaire persisté.
        account['temp_saisie'] = save_data.get('valeur_temp')
        accounts.append(account)

    accounts.sort(key=lambda r: r['compte_num'])
    if comptes_seuls:
        # La construction détaillée lit le périmètre sans recalculer les
        # simulations de l'ancien parcours, dont les données peuvent manquer.
        return accounts
    calculs = appliquer_calculs(conn, type_budget, annee, secteur_id, accounts)

    return {
        'rows': accounts,
        'last_month': last_month,
        'last_month_label': NOMS_MOIS[last_month] if 1 <= last_month <= 12 else '',
        **calculs,
        'incomplet': any(r['def'] is None or r['a_recalculer'] for r in accounts),
        'totaux': _totaux_budget(accounts),
    }


@budget_bp.route('/budget-previsionnel')
@login_required
def budget_previsionnel():
    profil = session.get('profil')
    user_id = session.get('user_id')
    if not _can_access_budget_previsionnel(profil):
        flash('Accès non autorisé', 'error')
        return redirect(url_for('dashboard_bp.dashboard'))

    now = datetime.now()
    # Budgets accessibles de N-3 (consultation de l'historique) a N+3
    # (previsionnel a moyen terme).
    annees_traitement = list(range(now.year - 3, now.year + 4))
    conn = get_db()
    try:
        if profil == 'responsable':
            user = conn.execute('SELECT secteur_id FROM users WHERE id = ?', (user_id,)).fetchone()
            if not user or not user['secteur_id']:
                flash('Aucun secteur associé à votre compte', 'error')
                return redirect(url_for('dashboard_bp.dashboard'))
            secteurs = conn.execute('SELECT id, nom FROM secteurs WHERE id = ?', (user['secteur_id'],)).fetchall()
            secteur_id_defaut = user['secteur_id']
        else:
            secteurs = conn.execute('SELECT id, nom FROM secteurs ORDER BY nom').fetchall()
            secteur_id_defaut = secteurs[0]['id'] if secteurs else None
            # Présélection depuis la barre de recherche : ?secteur_id=
            secteur_param = request.args.get('secteur_id', type=int)
            if secteur_param and any(s['id'] == secteur_param for s in secteurs):
                secteur_id_defaut = secteur_param

        # Présélection de l'année depuis la barre de recherche : ?annee=
        annee_param = request.args.get('annee', type=int)
        annee_selection = annee_param if annee_param in annees_traitement else now.year

        annees_importees = conn.execute(
            'SELECT DISTINCT annee FROM bilan_fec_imports ORDER BY annee DESC'
        ).fetchall()
        last_month_n = conn.execute(
            'SELECT MAX(mois) as max_mois FROM bilan_fec_donnees WHERE annee = ?',
            (now.year,)
        ).fetchone()
        dernier_mois = (last_month_n['max_mois'] if last_month_n else None)
        return render_template(
            'budget_previsionnel.html',
            annees_traitement=annees_traitement,
            annee_courante=annee_selection,
            secteurs=secteurs,
            secteur_id_defaut=secteur_id_defaut,
            annees_importees=[r['annee'] for r in annees_importees],
            dernier_mois_courant=dernier_mois or 0,
            dernier_mois_courant_label=NOMS_MOIS[dernier_mois] if dernier_mois else '',
            profil=profil
        )
    finally:
        conn.close()


def _budget_global(conn, type_budget, annee, inflation):
    """Consolide les propositions sectorielles, sans recalculer un ratio global."""
    result = {}
    alerts = []
    arretes = set()
    secteurs_taux = []
    secteurs = conn.execute('SELECT id, nom FROM secteurs ORDER BY id').fetchall()
    for secteur in secteurs:
        data = _compute_budget_previsionnel(conn, type_budget, annee, secteur['id'], inflation)
        if not data['rows']:
            continue
        if data.get('charges_salaries'):
            secteurs_taux.append(secteur['nom'])
        arretes.add(data['parametres']['mois_arrete'])
        alerts.extend(f"{secteur['nom']} : {a}" for a in data['alertes'])
        for row in data['rows']:
            c = row['compte_num']
            if c not in result:
                result[c] = {**row, 'temp': 0, 'def': 0, 'initial': 0, 'mode': None,
                             'N-2': 0, 'N-1': 0, 'N': 0, 'taux': None, 'manuel': False}
            for key in ('temp', 'def', 'initial'):
                value = row.get(key)
                if key != 'initial' and (value is None or result[c][key] is None):
                    result[c][key] = None
                else:
                    result[c][key] += value or 0
            result[c]['a_recalculer'] = result[c]['a_recalculer'] or row['a_recalculer']
    # Le réalisé global conserve chaque écriture une seule fois, même si des
    # règles de rattachement sectoriel se recouvrent.
    scopes = [(s['id'], _secteur_allowed_codes(conn, s['id']),
               mois_arrete(conn, type_budget, annee, s['id']) or 0) for s in secteurs]
    for row in conn.execute('''SELECT compte_num, libelle, code_analytique, annee, mois, montant
        FROM bilan_fec_donnees WHERE annee IN (?, ?, ?) AND (compte_num LIKE '6%' OR compte_num LIKE '7%')''',
        (annee - 2, annee - 1, annee)):
        c = row['compte_num']
        if c not in result:
            result[c] = {'compte_num': c, 'libelle': row['libelle'] or c, 'categorie': c[:2],
                         'nature': 'charges' if c.startswith('6') else 'produits',
                         'temp': None, 'def': None, 'initial': 0, 'mode': None, 'N-2': 0, 'N-1': 0, 'N': 0,
                         'taux': None, 'manuel': False, 'is_salary': c.startswith(('63', '64')),
                         'commentaire': '', 'a_recalculer': False}
        if row['annee'] < annee:
            result[c][f'N-{annee - row["annee"]}'] += row['montant'] or 0
        elif type_budget == 'initial' or any(row['mois'] <= m and _code_allowed(row['code_analytique'], c, a) for _, a, m in scopes):
            result[c]['N'] += row['montant'] or 0
    if len(arretes) > 1:
        alerts.append('Les secteurs utilisent des mois d’arrêté différents. Harmonisez-les avant de présenter le budget global.')
    rows = sorted(result.values(), key=lambda r: r['compte_num'])
    m = next(iter(arretes)) if len(arretes) == 1 else 0
    return {'rows': rows, 'last_month': m or 0, 'last_month_label': NOMS_MOIS[m] if m else '',
            'salary_brut_account': None, 'salary_ratios': {}, 'totaux': _totaux_budget(rows), 'alertes': alerts,
            'secteurs_taux_charges': secteurs_taux,
            'incomplet': any(r['def'] is None or r['a_recalculer'] for r in rows)}


def _budget_ecriture(conn, data):
    if not isinstance(data, dict):
        raise BudgetRefuse('formulaire_invalide')
    conn.execute('BEGIN IMMEDIATE')
    refus = verifier_action(conn)
    if refus is not None:
        return refus
    if session.get('profil') not in ('directeur', 'comptable'):
        return jsonify({'error': 'Accès non autorisé.'}), 403
    annee, secteur = contexte_valide(conn, data.get('type_budget'), data.get('annee'), data.get('secteur_id'))
    verifier_budget(conn, data.get('reference_budget'), data['type_budget'], annee, secteur)


@budget_bp.route('/api/budget-previsionnel/parametres', methods=['POST'])
@login_required
def api_budget_parametres():
    data = request.get_json() or {}
    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        annee, sid = contexte_valide(conn, data.get('type_budget'), data.get('annee'), data.get('secteur_id'))
        typ = data['type_budget']
        p = parametres(conn, typ, annee, sid)
        mois = data.get('mois_arrete')
        if typ == 'initial':
            mois = 0
        if not isinstance(mois, int) or isinstance(mois, bool) or not 0 <= mois <= 12:
            raise BudgetRefuse('arrete_invalide')
        ref_annee = data.get('annee_reference')
        ref_hash = None
        if ref_annee is not None:
            if not isinstance(ref_annee, int) or isinstance(ref_annee, bool) or not 1900 <= ref_annee < annee:
                raise BudgetRefuse('annee_reference_invalide')
            ref = donnees_reference(conn, ref_annee, sid)
            if data.get('confirmer_reference_complete') is True:
                if not ref['nb_lignes']:
                    raise BudgetRefuse('reference_absente')
                ref_hash = ref['empreinte']
            elif ref_annee == p['annee_reference']:
                ref_hash = p['reference_empreinte']
        choix = data.get('modes')
        if not isinstance(choix, dict):
            raise BudgetRefuse('modes_invalides')
        rows = _compute_budget_previsionnel(conn, typ, annee, sid)
        autorises = {r['compte_num'] for r in rows['rows'] if r['is_salary']}
        for compte, mode in choix.items():
            if rows.get('charges_salaries') and compte_charge(compte):
                raise BudgetRefuse('charges_pilotees')
            if compte not in autorises or compte == rows['salary_brut_account'] or mode not in ('manuel', 'proportionnel', 'mensuel'):
                raise BudgetRefuse('compte_mode_interdit')
        conn.execute('''INSERT INTO budget_parametres
            (type_budget, annee, secteur_id, mois_arrete, annee_reference, reference_empreinte, updated_by)
            VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(type_budget, annee, secteur_id)
            DO UPDATE SET mois_arrete=excluded.mois_arrete, annee_reference=excluded.annee_reference,
                reference_empreinte=excluded.reference_empreinte, updated_by=excluded.updated_by,
                updated_at=CURRENT_TIMESTAMP''', (typ, annee, sid, mois, ref_annee, ref_hash, session['user_id']))
        for compte, mode in choix.items():
            conn.execute('''INSERT INTO budget_modes_comptes VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(type_budget, annee, secteur_id, compte_num) DO UPDATE SET mode=excluded.mode''',
                (typ, annee, sid, compte, mode))
        reports = reporter_automatiques(conn, typ, annee, sid, session['user_id'])
        conn.commit()
        return jsonify({'success': True, 'reports': reports})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Enregistrement indisponible. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/recalculer', methods=['POST'])
@login_required
def api_budget_recalculer():
    data = request.get_json() or {}
    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        reports = reporter_automatiques(conn, data['type_budget'], int(data['annee']), int(data['secteur_id']), session['user_id'])
        conn.commit()
        return jsonify({'success': True, 'reports': reports})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Enregistrement indisponible. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/detail')
@login_required
def api_budget_previsionnel_detail():
    """Opérations comptables (FEC) derrière une somme d'une colonne compta.

    Reproduit exactement le filtrage de _compute_budget_previsionnel (compte +
    année + rattachement au secteur via les codes autorisés, et éventuellement le
    plafond de mois pour la colonne N en mode « actualisé ») afin que le détail
    corresponde à la somme affichée.
    """
    profil = session.get('profil')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403

    compte = (request.args.get('compte') or '').strip()
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    global_mode = request.args.get('global') == '1'
    mois_max = request.args.get('mois_max', type=int)
    if not compte or not annee:
        return jsonify({'operations': []})

    conn = get_db()
    try:
        # Le responsable est verrouillé sur son propre secteur (comme la page).
        if profil == 'responsable':
            global_mode = False
            user = conn.execute('SELECT secteur_id FROM users WHERE id = ?',
                                (session.get('user_id'),)).fetchone()
            secteur_id = user['secteur_id'] if user else None
            if not secteur_id:
                return jsonify({'error': 'Aucun secteur associé à votre compte'}), 403

        # Hors mode global, un secteur est OBLIGATOIRE pour délimiter le périmètre :
        # sans lui on ne renvoie rien (jamais toutes les opérations du compte).
        if not global_mode and not secteur_id:
            return jsonify({'operations': []})

        allowed_codes = _secteur_allowed_codes(conn, secteur_id) if not global_mode else set()
        scopes = None
        if global_mode and request.args.get('arretes_budget') == '1':
            # Le total N consolidé suit l'arrêté de chaque secteur, même si
            # ces arrêtés diffèrent. Une écriture reste comptée une seule fois.
            scopes = [(_secteur_allowed_codes(conn, s['id']),
                       mois_arrete(conn, 'actualise', annee, s['id']) or 0)
                      for s in conn.execute('SELECT id FROM secteurs')]
            mois_max = None

        query = ('SELECT annee, mois, libelle, code_analytique, montant '
                 'FROM bilan_fec_donnees WHERE compte_num = ? AND annee = ?')
        params = [compte, annee]
        if mois_max is not None and 0 <= mois_max <= 12:
            query += ' AND mois <= ?'
            params.append(mois_max)
        query += ' ORDER BY mois, id'
        rows = conn.execute(query, params).fetchall()

        operations = []
        for r in rows:
            if scopes is not None and not any(r['mois'] <= m and _code_allowed(
                    r['code_analytique'], compte, a) for a, m in scopes):
                continue
            if not global_mode and not _code_allowed(
                    r['code_analytique'], compte, allowed_codes):
                continue
            m = r['mois']
            operations.append({
                'annee': r['annee'],
                'mois': m,
                'mois_nom': NOMS_MOIS[m] if m and 1 <= m <= 12 else '',
                'libelle': r['libelle'] or '',
                'montant': round(float(r['montant'] or 0), 2),
            })
        return jsonify({'operations': operations})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/config', methods=['POST'])
@login_required
def api_budget_previsionnel_config_save():
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    data = request.get_json() or {}
    code = (data.get('code_analytique') or '').strip()
    secteur_id = data.get('secteur_id')
    if not code or not secteur_id:
        return jsonify({'error': 'Code analytique et secteur requis'}), 400
    conn = get_db()
    try:
        conn.execute('''
            INSERT INTO budget_prev_config_codes (code_analytique, secteur_id, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(code_analytique) DO UPDATE SET
                secteur_id = excluded.secteur_id,
                updated_at = CURRENT_TIMESTAMP
        ''', (code, int(secteur_id)))
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/config/<int:config_id>', methods=['DELETE'])
@login_required
def api_budget_previsionnel_config_delete(config_id):
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    conn = get_db()
    try:
        conn.execute('DELETE FROM budget_prev_config_codes WHERE id = ?', (config_id,))
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/donnees')
@login_required
def api_budget_previsionnel_donnees():
    profil = session.get('profil')
    user_id = session.get('user_id')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403

    type_budget = request.args.get('type_budget', 'initial')
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    inflation = request.args.get('inflation', type=float, default=0)
    global_mode = request.args.get('global') == '1'

    if type_budget not in ['initial', 'actualise']:
        return jsonify({'error': 'Type de budget invalide'}), 400
    if not annee:
        return jsonify({'error': 'Année requise'}), 400

    conn = get_db()
    try:
        conn.execute('BEGIN')
        if global_mode:
            if profil not in ['directeur', 'comptable']:
                return jsonify({'error': 'Accès non autorisé'}), 403
            secteur_id = None
        elif profil == 'responsable':
            user = conn.execute('SELECT secteur_id FROM users WHERE id = ?', (user_id,)).fetchone()
            if not user or not user['secteur_id']:
                return jsonify({'error': 'Aucun secteur associé'}), 400
            secteur_id = user['secteur_id']
        elif not secteur_id:
            return jsonify({'error': 'Secteur requis'}), 400

        data = _compute_budget_previsionnel(
            conn=conn,
            type_budget=type_budget,
            annee=annee,
            secteur_id=secteur_id,
            inflation=inflation or 0,
            global_mode=global_mode
        )
        if not global_mode:
            data['reference_budget'] = reference_budget(conn, type_budget, annee, secteur_id)
            data['annees_reference'] = [r[0] for r in conn.execute(
                'SELECT DISTINCT annee FROM bilan_fec_donnees WHERE annee < ? ORDER BY annee DESC', (annee,))]
        return jsonify(data)
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/save-lines', methods=['POST'])
@budget_bp.route('/api/budget-previsionnel/save-line', methods=['POST'])
@login_required
def api_budget_previsionnel_save_line():
    data = request.get_json() or {}
    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        typ = data['type_budget']
        annee, sid = contexte_valide(conn, typ, data.get('annee'), data.get('secteur_id'))
        rows = _compute_budget_previsionnel(conn, typ, annee, sid)['rows']
        lignes = data.get('lignes', [data])
        if not isinstance(lignes, list) or not 1 <= len(lignes) <= 2000:
            raise BudgetRefuse('liste_saisies_invalide')
        vus = set()
        montants_modifies = False
        for ligne in lignes:
            if not isinstance(ligne, dict) or not isinstance(ligne.get('compte_num'), str) or ligne.get('compte_num') in vus:
                raise BudgetRefuse('ligne_invalide')
            vus.add(ligne.get('compte_num'))
            compte = str(ligne.get('compte_num') or '').strip()
            row = next((r for r in rows if r['compte_num'] == compte), None)
            if not row:
                raise BudgetRefuse('compte_a_ajouter')
            valeur = montant_budget(ligne.get('valeur_def'), nullable=True)
            temp = montant_budget(ligne.get('valeur_temp'), nullable=True)
            # Un effacement explicite dans l'initial concerne aussi l'ancienne
            # proposition temporaire ; une modification de commentaire ne suffit pas.
            if typ == 'initial' and ligne.get('effacer_montant') is True and valeur is None:
                temp = None
            if row['mode'] in ('proportionnel', 'mensuel', 'taux_salaries') and valeur != row['def']:
                raise BudgetRefuse('charges_pilotees' if row['mode'] == 'taux_salaries' else 'mode_manuel_requis')
            commentaire = str(ligne.get('commentaire') or '').strip()
            if len(commentaire) > 4000:
                raise BudgetRefuse('commentaire_trop_long')
            # Une ancienne aide temporaire ne doit pas redevenir le brut de référence.
            if row['mode'] == 'base' and valeur is not None:
                temp = valeur
            if valeur != row['def'] or temp != row['temp_saisie']:
                montants_modifies = True
            conn.execute('''INSERT INTO budget_prev_saisies
                (type_budget, annee, secteur_id, compte_num, valeur_temp, valeur_def, commentaire, updated_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(type_budget, annee, secteur_id, compte_num)
                DO UPDATE SET valeur_temp=excluded.valeur_temp, valeur_def=excluded.valeur_def,
                    commentaire=excluded.commentaire, updated_by=excluded.updated_by, updated_at=CURRENT_TIMESTAMP''',
                (typ, annee, sid, compte, temp, valeur, commentaire, session['user_id']))
        # Un commentaire seul après effacement ne doit pas repeupler les
        # comptes automatiques ni modifier les simulations conservées.
        reports = reporter_automatiques(conn, typ, annee, sid, session['user_id']) if montants_modifies else {}
        token = reference_budget(conn, typ, annee, sid)
        conn.commit()
        return jsonify({'success': True, 'reports': reports, 'reference_budget': token})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Enregistrement indisponible. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/effacer-montants', methods=['POST'])
@login_required
def api_budget_previsionnel_effacer_montants():
    """Vide les saisies du seul triplet confirmé, sans toucher aux simulations."""
    data = request.get_json() or {}
    if not isinstance(data, dict) or data.get('confirmer') is not True:
        return jsonify({'error': 'Confirmez l’effacement des montants du budget sélectionné.'}), 400
    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        typ = data['type_budget']
        annee, sid = contexte_valide(conn, typ, data.get('annee'), data.get('secteur_id'))
        # Même résultat que l'effacement individuel : NULL définitif/temporaire.
        # Viser toutes les saisies persistées, même masquées par « Non renseigné »
        # ou absentes du tableau. Conserver lignes, commentaires et modes.
        conn.execute('''UPDATE budget_prev_saisies
            SET valeur_def=NULL, valeur_temp=NULL, updated_by=?, updated_at=CURRENT_TIMESTAMP
            WHERE type_budget=? AND annee=? AND secteur_id=?
                AND (valeur_def IS NOT NULL OR valeur_temp IS NOT NULL)''',
            (session['user_id'], typ, annee, sid))
        # Aucun reporter_automatiques : il recréerait les montants effacés.
        conn.commit()
        return jsonify({'success': True})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Effacement non enregistré. Aucun montant n’a été effacé. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/comptes-disponibles')
@login_required
def api_budget_prev_comptes_disponibles():
    """Comptes 6x/7x proposables à l'ajout manuel : plan comptable général,
    complété des comptes déjà vus dans les écritures FEC."""
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    conn = get_db()
    try:
        comptes = {}
        for r in conn.execute('''
            SELECT compte_num, libelle FROM plan_comptable_general
            WHERE compte_num LIKE '6%' OR compte_num LIKE '7%'
        ''').fetchall():
            comptes[r['compte_num']] = r['libelle'] or r['compte_num']
        for r in conn.execute('''
            SELECT DISTINCT compte_num, libelle FROM bilan_fec_donnees
            WHERE compte_num LIKE '6%' OR compte_num LIKE '7%'
        ''').fetchall():
            comptes.setdefault(r['compte_num'], r['libelle'] or r['compte_num'])
        liste = [{'compte_num': num, 'libelle': lib} for num, lib in sorted(comptes.items())]
        return jsonify({'comptes': liste})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ajouter-compte', methods=['POST'])
@login_required
def api_budget_prev_ajouter_compte():
    """Ajoute manuellement un compte au budget d'un secteur (montant non saisi).

    Crée la ligne de saisie qui fait apparaître le compte dans le tableau ;
    une ligne déjà budgétée n'est pas écrasée (INSERT OR IGNORE)."""
    profil = session.get('profil')
    user_id = session.get('user_id')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    data = request.get_json() or {}
    type_budget = data.get('type_budget')
    annee = data.get('annee')
    secteur_id = data.get('secteur_id')
    compte_num = (data.get('compte_num') or '').strip()
    if type_budget not in ['initial', 'actualise']:
        return jsonify({'error': 'Type de budget invalide'}), 400
    if not annee or not secteur_id or not compte_num:
        return jsonify({'error': 'Champs requis manquants'}), 400
    if not compte_num.startswith(('6', '7')):
        return jsonify({'error': 'Seuls les comptes de charges (6x) et de produits (7x) sont budgétables'}), 400
    conn = get_db()
    try:
        cur = conn.execute('''
            INSERT OR IGNORE INTO budget_prev_saisies
            (type_budget, annee, secteur_id, compte_num, valeur_def, updated_by, updated_at)
            VALUES (?, ?, ?, ?, NULL, ?, CURRENT_TIMESTAMP)
        ''', (type_budget, int(annee), int(secteur_id), compte_num, user_id))
        conn.commit()
        return jsonify({'success': True, 'deja_present': cur.rowcount == 0})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/retirer-compte', methods=['POST'])
@login_required
def api_budget_prev_retirer_compte():
    """Retire un compte ajouté manuellement : supprime sa ligne de saisie
    (montants et commentaire compris) pour le type/année/secteur courants."""
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    data = request.get_json() or {}
    type_budget = data.get('type_budget')
    annee = data.get('annee')
    secteur_id = data.get('secteur_id')
    compte_num = (data.get('compte_num') or '').strip()
    if type_budget not in ['initial', 'actualise']:
        return jsonify({'error': 'Type de budget invalide'}), 400
    if not annee or not secteur_id or not compte_num:
        return jsonify({'error': 'Champs requis manquants'}), 400
    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        refus = verifier_action(conn)
        if refus is not None:
            return refus
        if session.get('profil') not in ('directeur', 'comptable'):
            return jsonify({'error': 'Accès non autorisé.'}), 403
        annee, secteur_id = contexte_valide(conn, type_budget, annee, secteur_id)
        if compte_charge(compte_num) and taux_actifs(simulation_enregistree(conn, type_budget, annee, secteur_id)):
            raise BudgetRefuse('charges_pilotees')
        conn.execute('''
            DELETE FROM budget_prev_saisies
            WHERE type_budget = ? AND annee = ? AND secteur_id = ? AND compte_num = ?
        ''', (type_budget, int(annee), int(secteur_id), compte_num))
        conn.commit()
        return jsonify({'success': True})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    finally:
        conn.close()


def _comparatifs_pdf_initial(conn, annee, secteur_id, global_mode, rows):
    """Enrichit seulement le PDF, sans report ni recalcul des budgets passés."""
    lignes = {r['compte_num']: dict(r) for r in rows}
    secteurs = ([s['id'] for s in conn.execute('SELECT id FROM secteurs')]
                if global_mode else [secteur_id])
    historiques = {'initial': {}, 'actualise': {}}
    initiaux_n = {}
    for sid in secteurs:
        if global_mode:
            # Pour ce PDF seulement, remplacer les absences avant la somme :
            # le total de l'écran peut être None malgré des secteurs renseignés.
            for r in _compute_budget_previsionnel(
                    conn, 'initial', annee, sid, comptes_seuls=True):
                compte = r['compte_num']
                initiaux_n[compte] = round(initiaux_n.get(compte, 0) + (r['def'] or 0), 2)
        comptes_enregistres = {r['compte_num'] for r in conn.execute('''
            SELECT DISTINCT compte_num FROM budget_prev_saisies
            WHERE annee = ? AND secteur_id = ? AND type_budget IN ('initial', 'actualise')
        ''', (annee - 1, sid))}
        for typ, montants in historiques.items():
            # Les comptes non utilisés contribuent à zéro dans l'édition.
            precedents = _compute_budget_previsionnel(
                conn, typ, annee - 1, sid, comptes_seuls=True)
            for r in precedents:
                compte = r['compte_num']
                total = montants.get(compte, 0)
                montants[compte] = round(total + (r['def'] or 0), 2)
                if compte in comptes_enregistres and compte not in lignes:
                    lignes[compte] = {**r, 'def': None, 'N-2': 0}

    for compte, r in lignes.items():
        r['pdf_n2'] = r['N-2'] or 0
        r['pdf_actualise_n1'] = historiques['actualise'].get(compte, 0)
        r['pdf_initial_n'] = initiaux_n.get(compte, 0) if global_mode else (r['def'] or 0)
        if not global_mode:
            r['pdf_initial_n1'] = historiques['initial'].get(compte, 0)
            r['pdf_ecart'] = round(r['pdf_initial_n'] - r['pdf_initial_n1'], 2)
    return sorted(lignes.values(), key=lambda r: r['compte_num'])


@budget_bp.route('/api/budget-previsionnel/export-pdf')
@login_required
def api_budget_previsionnel_export_pdf():
    profil = session.get('profil')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403

    type_budget = request.args.get('type_budget', 'initial')
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    inflation = request.args.get('inflation', type=float, default=0)
    global_mode = request.args.get('global') == '1'
    if type_budget not in ('initial', 'actualise'):
        return jsonify({'error': 'Type de budget invalide'}), 400
    if not annee:
        return jsonify({'error': 'Année requise'}), 400
    if global_mode and profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    if not global_mode and not secteur_id and profil in ['directeur', 'comptable']:
        return jsonify({'error': 'Secteur requis'}), 400

    conn = get_db()
    try:
        if profil == 'responsable':
            user = conn.execute('SELECT secteur_id FROM users WHERE id = ?', (session.get('user_id'),)).fetchone()
            if not user or not user['secteur_id']:
                return jsonify({'error': 'Aucun secteur associé'}), 400
            secteur_id = user['secteur_id']

        data = _compute_budget_previsionnel(
            conn=conn, type_budget=type_budget, annee=annee, secteur_id=secteur_id,
            inflation=inflation or 0, global_mode=global_mode
        )

        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            SimpleDocTemplate, Table as RLTable, TableStyle, Paragraph, Spacer,
            CondPageBreak,
        )
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from xml.sax.saxutils import escape

        actualise = (type_budget == 'actualise')
        if not actualise:
            data['rows'] = _comparatifs_pdf_initial(
                conn, annee, secteur_id, global_mode, data['rows'])
        libelle_type = 'Actualisé' if actualise else 'Initial'
        titre = f"Budget {'global' if global_mode else 'secteur'} - {libelle_type} - {annee}"
        if secteur_id and not global_mode:
            secteur = conn.execute('SELECT nom FROM secteurs WHERE id = ?', (secteur_id,)).fetchone()
            if secteur:
                titre = f"Budget {secteur['nom']} - {libelle_type} - {annee}"

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=1 * cm, rightMargin=1 * cm,
                                topMargin=1 * cm, bottomMargin=1 * cm)
        styles = getSampleStyleSheet()
        elements = [Paragraph(titre, styles['Title']), Spacer(1, 0.3 * cm)]

        # En budget actualisé, le document sert à comparer l'atterrissage au
        # budget voté : la colonne « Temporaire » (aide à la saisie) laisse la
        # place au budget initial et à l'écart.
        if actualise:
            # Les trois dernières colonnes portent des en-têtes plus larges :
            # on puise dans la marge encore disponible sur la page A4 plutôt
            # que de rogner le libellé du compte.
            headers = ['Compte', 'Libellé', 'N-2', 'N-1', 'Initial N', 'Actualisé N', 'Écart']
            largeurs = [2 * cm, 6.3 * cm, 2 * cm, 2 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm]
        elif global_mode:
            colonnes_initial = ('pdf_n2', 'pdf_actualise_n1', 'pdf_initial_n')
            headers = ['Compte', 'Libellé', f'N-2\n{annee - 2}',
                       f'N-1 actualisé\n{annee - 1}', f'Initial N\n{annee}']
            largeurs = [2 * cm, 7.5 * cm, 3 * cm, 3 * cm, 3 * cm]
        else:
            colonnes_initial = ('pdf_n2', 'pdf_initial_n1', 'pdf_actualise_n1',
                                'pdf_initial_n', 'pdf_ecart')
            headers = ['Compte', 'Libellé', f'N-2\n{annee - 2}',
                       f'N-1 initial\n{annee - 1}', f'N-1 actualisé\n{annee - 1}',
                       f'Initial N\n{annee}', 'Différence\ninitial N - N-1']
            largeurs = [1.8 * cm, 5.2 * cm, 2 * cm, 2.4 * cm, 2.6 * cm, 2.3 * cm, 2.7 * cm]
        if data.get('incomplet') or data.get('alertes'):
            elements.append(Paragraph('Budget en cours de construction — montants non saisis ou calculs à revoir.', styles['Normal']))
        if data.get('charges_salaries'):
            elements.append(Paragraph('Charges par taux salarié : les budgets 645 à 648 sont regroupés sur le premier compte 645. Les comptes 63 conservent leur calcul habituel.', styles['Normal']))
        elif data.get('secteurs_taux_charges'):
            elements.append(Paragraph('Certains secteurs utilisent les taux par salarié : leurs budgets 645 à 648 sont regroupés sur leur premier compte 645.', styles['Normal']))
        if type_budget == 'actualise':
            elements.append(Paragraph('Réalisé arrêté selon les paramètres des secteurs.' if global_mode else 'Réalisé : ' + (('fin ' + data['last_month_label']) if data['last_month'] else 'aucun mois retenu'), styles['Normal']))
        # Couleurs reprises de la charte de l'application (static/css/style.css).
        gris_entete = colors.HexColor('#e7ddd1')       # --gray-200
        gris_sous_total = colors.HexColor('#f3eee7')   # --gray-100
        gris_total = colors.HexColor('#d3c2b1')        # --gray-300
        vert_section = colors.HexColor('#2f5d50')      # --primary
        style_section = ParagraphStyle(
            'BudgetSection', parent=styles['Heading2'],
            textColor=vert_section, spaceBefore=2, spaceAfter=4
        )
        style_libelle = ParagraphStyle('BudgetLibelle', parent=styles['Normal'],
                                       fontSize=8, leading=10)

        def somme_budget(valeurs):
            """Un montant inconnu rend la somme inconnue, jamais nulle.

            Même règle que _totaux_budget et que les totaux de catégorie
            affichés à l'écran : un sous-total exact serait trompeur tant
            qu'une ligne de la catégorie n'est pas saisie.
            """
            valeurs = list(valeurs)
            if any(v is None for v in valeurs):
                return None
            return round(sum(valeurs), 2)

        def montant_pdf(valeur, defaut='À compléter', signe=False):
            if valeur is None:
                return defaut
            return f'{valeur:+.2f}' if signe else f'{valeur:.2f}'

        def ecart_ligne(r):
            """Écart d'atterrissage : définitif moins initial, comme à l'écran."""
            if r['def'] is None:
                return None
            return r['def'] - float(r.get('initial') or 0)

        def cellules_ligne(r):
            if actualise:
                # L'écart se lit directement entre les deux colonnes imprimées :
                # il porte sur la valeur définitive ; une absence de saisie
                # reste inconnue, comme à l'écran.
                return [
                    r['compte_num'], r['libelle'],
                    f"{r['N-2']:.2f}", f"{r['N-1']:.2f}",
                    f"{float(r.get('initial') or 0):.2f}",
                    montant_pdf(r['def'], defaut='Non saisi'),
                    montant_pdf(ecart_ligne(r), defaut='—', signe=True),
                ]
            return [
                r['compte_num'], Paragraph(escape(r['libelle']), style_libelle),
                *(montant_pdf(r[cle], defaut='', signe=(cle == 'pdf_ecart'))
                  for cle in colonnes_initial),
            ]

        def cellules_cumul(libelle, groupe):
            """Ligne de sous-total ou de total, alignée sur les mêmes colonnes."""
            base = [
                libelle, '',
                f"{sum(r['N-2'] for r in groupe):.2f}",
                f"{sum(r['N-1'] for r in groupe):.2f}",
            ]
            if actualise:
                return base + [
                    f"{sum(float(r.get('initial') or 0) for r in groupe):.2f}",
                    montant_pdf(somme_budget(r['def'] for r in groupe)),
                    montant_pdf(somme_budget(ecart_ligne(r) for r in groupe),
                                defaut='—', signe=True),
                ]
            return [libelle, '', *[
                montant_pdf(somme_budget(r[cle] for r in groupe),
                            defaut='', signe=(cle == 'pdf_ecart'))
                for cle in colonnes_initial
            ]]

        def bloc_section(titre_section, lignes):
            """Une section (charges ou produits) : ses comptes, un sous-total
            par compte à deux chiffres, puis le total de la section."""
            bloc = [Paragraph(titre_section, style_section)]
            if not lignes:
                # Une section sans compte totalise zéro côté serveur, et le
                # résultat final s'appuie sur ce zéro : la section garde donc
                # sa ligne de total, sans quoi le PDF ne se recompose plus.
                bloc.append(Paragraph(
                    'Aucun compte sur cette section : son total est nul.',
                    styles['Normal']))
            table_data = [headers]
            styles_lignes = []
            categorie = None
            groupe = []

            def fermer_categorie():
                if not groupe:
                    return
                table_data.append(cellules_cumul(f'Sous-total {categorie}xxxx', groupe))
                styles_lignes.append(('sous_total', len(table_data) - 1))

            # Les comptes sont triés par numéro : un simple parcours suffit pour
            # regrouper les 60xxxx, puis les 61xxxx, etc.
            for r in lignes:
                if r['categorie'] != categorie:
                    fermer_categorie()
                    categorie = r['categorie']
                    groupe = []
                groupe.append(r)
                table_data.append(cellules_ligne(r))
            fermer_categorie()
            table_data.append(cellules_cumul(f'TOTAL {titre_section.upper()}', lignes))
            styles_lignes.append(('total', len(table_data) - 1))

            commandes = [
                ('BACKGROUND', (0, 0), (-1, 0), gris_entete),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
                ('ALIGN', (2, 1), (-1, -1), 'RIGHT'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
            ]
            for genre, index in styles_lignes:
                fond = gris_total if genre == 'total' else gris_sous_total
                commandes.extend([
                    ('SPAN', (0, index), (1, index)),
                    ('BACKGROUND', (0, index), (-1, index), fond),
                    ('FONTNAME', (0, index), (-1, index), 'Helvetica-Bold'),
                    ('ALIGN', (0, index), (1, index), 'LEFT'),
                ])
                if genre == 'total':
                    commandes.append(
                        ('LINEABOVE', (0, index), (-1, index), 1, vert_section))
            table = RLTable(table_data, repeatRows=1, colWidths=largeurs)
            table.setStyle(TableStyle(commandes))
            bloc.append(table)
            return bloc

        charges = [r for r in data['rows'] if r['nature'] == 'charges']
        produits = [r for r in data['rows'] if r['nature'] == 'produits']
        initial_charges = sum(float(r.get('initial') or 0) for r in charges)
        initial_produits = sum(float(r.get('initial') or 0) for r in produits)

        elements.extend(bloc_section('Charges', charges))
        elements.append(Spacer(1, 0.6 * cm))
        # Évite qu'un titre de section reste seul en bas de page.
        elements.append(CondPageBreak(4 * cm))
        elements.extend(bloc_section('Produits', produits))
        elements.append(Spacer(1, 0.4 * cm))
        tot = data['totaux']

        def resultat_pdf(montant, signe=False):
            if montant is None:
                return 'À compléter'
            return f'{montant:+.2f} €' if signe else f'{montant:.2f} €'

        if actualise:
            resultat_initial = initial_produits - initial_charges
            ecart = tot['resultat_def'] - resultat_initial if tot['resultat_def'] is not None else None
            elements.append(Paragraph(
                f"Résultat initial : {resultat_initial:.2f} € | "
                f"Résultat actualisé : {resultat_pdf(tot['resultat_def'])} | "
                f"Écart : {resultat_pdf(ecart, signe=True)}",
                styles['Heading3']
            ))
        else:
            charges_n = somme_budget(r['pdf_initial_n'] for r in charges)
            produits_n = somme_budget(r['pdf_initial_n'] for r in produits)
            resultat_n = (None if charges_n is None or produits_n is None
                          else produits_n - charges_n)
            elements.append(Paragraph(
                f"Résultat initial {annee} : " + (resultat_pdf(resultat_n) if resultat_n is not None else ''),
                styles['Heading3']
            ))
        doc.build(elements)
        pdf = buffer.getvalue()
        buffer.close()
        resp = current_app.response_class(pdf, mimetype='application/pdf')
        resp.headers['Content-Disposition'] = f'attachment; filename=budget_previsionnel_{annee}.pdf'
        return resp
    finally:
        conn.close()


# ============================================================
# SIMULATEUR PRESTATION DE SERVICE (PS) CAF
# ============================================================

PS_TYPES = ('eaje', 'alsh_perisco', 'alsh_extrasco')

# Valeurs par défaut du simulateur PS EAJE (modifiables dans l'interface).
PS_EAJE_DEFAULTS = {
    'taux_ps': 6.63,
    'taux_regime': 100,
    'amplitude_horaire': 10,
    'financement_par_enfant': 8,
    'bonus_mixite': {
        'seuil1': 0.91, 'montant1': 2100,
        'seuil2': 1.20, 'montant2': 800,
        'seuil3': 1.52, 'montant3': 300,
    },
    'journees_peda': {'nb_journees': 3, 'nb_heures': 10},
    'bonus_attractivite_taux': 970,
}

# Valeurs par défaut des simulateurs PS ALSH.
PS_ALSH_EXTRASCO_DEFAULTS = {'taux_ps': 0.624, 'taux_compl_inclusif': 3.90, 'taux_regime': 100}
PS_ALSH_PERISCO_DEFAULTS = {'taux_ps': 0.59, 'taux_compl_inclusif': 3.90, 'mercredis_deduction': 7}


def _ps_num(value, default=0.0):
    """Convertit une valeur saisie (str/None) en float, avec valeur par défaut."""
    try:
        if value is None or value == '':
            return float(default)
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _compute_ps_eaje(donnees):
    """Calcule le détail du simulateur PS EAJE (crèche) à partir des saisies.

    Les colonnes calculées (heures d'ouverture, amplitude totale, taux
    d'occupation, taux horaire, PSU, PSU - participation), les totaux/moyennes
    et les bonus sont dérivés ici afin que le montant stocké et reporté sur le
    compte soit toujours fiable (recalcul côté serveur).
    """
    d = donnees or {}
    taux_ps = _ps_num(d.get('taux_ps'), PS_EAJE_DEFAULTS['taux_ps'])
    taux_regime_pct = _ps_num(d.get('taux_regime'), PS_EAJE_DEFAULTS['taux_regime'])
    taux_regime = taux_regime_pct / 100.0

    mois_in = d.get('mois') or []
    if not isinstance(mois_in, list):
        mois_in = []
    mois_out = []
    tot = {
        'jours_ouverture': 0.0, 'heures_facturees': 0.0, 'heures_realisees': 0.0,
        'participation': 0.0, 'amplitude_totale': 0.0, 'psu': 0.0, 'psu_participation': 0.0,
    }
    places_list = []
    for m in mois_in:
        # Par défaut « réel » : c'est le comportement historique (heures saisies,
        # taux calculés) et le tableau actuel.
        prev_reel = m.get('prev_reel') or 'reel'
        jours = _ps_num(m.get('jours_ouverture'))
        places = _ps_num(m.get('places'))
        amplitude_h = _ps_num(m.get('amplitude_horaire'), PS_EAJE_DEFAULTS['amplitude_horaire'])
        heures_ouv = amplitude_h * jours
        amplitude_tot = heures_ouv * places
        if prev_reel == 'reel':
            # Réel : heures facturées / réalisées / participation saisies,
            #        taux d'occupation et taux horaire calculés.
            h_fact = _ps_num(m.get('heures_facturees'))
            h_real = _ps_num(m.get('heures_realisees'))
            participation = _ps_num(m.get('participation'))
            taux_occ = (h_fact / amplitude_tot) if amplitude_tot else 0.0
            taux_horaire = (participation / h_fact) if h_fact else 0.0
        else:
            # Prévisionnel : taux d'occupation (%) et taux horaire saisis,
            #                heures facturées / réalisées et participation calculées.
            taux_occ = _ps_num(m.get('taux_occupation')) / 100.0
            taux_horaire = _ps_num(m.get('taux_horaire'))
            h_fact = taux_occ * amplitude_tot
            h_real = h_fact
            participation = taux_horaire * h_fact
        psu = h_fact * taux_ps * taux_regime
        psu_part = psu - participation
        mois_out.append({
            'prev_reel': prev_reel,
            'jours_ouverture': jours, 'heures_facturees': round(h_fact, 2),
            'heures_realisees': round(h_real, 2), 'participation': round(participation, 2),
            'places': places, 'amplitude_horaire': amplitude_h,
            'heures_ouverture': round(heures_ouv, 2),
            'amplitude_totale': round(amplitude_tot, 2),
            'taux_occupation': round(taux_occ, 4),
            'taux_horaire': round(taux_horaire, 4),
            'psu': round(psu, 2),
            'psu_participation': round(psu_part, 2),
        })
        tot['jours_ouverture'] += jours
        tot['heures_facturees'] += h_fact
        tot['heures_realisees'] += h_real
        tot['participation'] += participation
        tot['amplitude_totale'] += amplitude_tot
        tot['psu'] += psu
        tot['psu_participation'] += psu_part
        if places > 0:
            places_list.append(places)

    # Le nombre de places est généralement constant : sinon on prend la moyenne
    # des mois renseignés (places > 0).
    places_moyen = (sum(places_list) / len(places_list)) if places_list else 0.0
    # Moyennes pondérées (cohérentes avec le calcul CAF du taux de participation).
    taux_occ_moyen = (tot['heures_facturees'] / tot['amplitude_totale']) if tot['amplitude_totale'] else 0.0
    taux_horaire_moyen = (tot['participation'] / tot['heures_facturees']) if tot['heures_facturees'] else 0.0

    nb_enfants = _ps_num(d.get('nb_enfants_inscrits'))
    financement_enfant = _ps_num(d.get('financement_par_enfant'), PS_EAJE_DEFAULTS['financement_par_enfant'])
    ps_prepa = nb_enfants * financement_enfant * taux_regime

    bm = d.get('bonus_mixite') or {}
    bm_def = PS_EAJE_DEFAULTS['bonus_mixite']
    seuil1 = _ps_num(bm.get('seuil1'), bm_def['seuil1'])
    montant1 = _ps_num(bm.get('montant1'), bm_def['montant1'])
    seuil2 = _ps_num(bm.get('seuil2'), bm_def['seuil2'])
    montant2 = _ps_num(bm.get('montant2'), bm_def['montant2'])
    seuil3 = _ps_num(bm.get('seuil3'), bm_def['seuil3'])
    montant3 = _ps_num(bm.get('montant3'), bm_def['montant3'])
    if taux_horaire_moyen <= seuil1:
        bonus_mixite_place = montant1
    elif taux_horaire_moyen <= seuil2:
        bonus_mixite_place = montant2
    elif taux_horaire_moyen <= seuil3:
        bonus_mixite_place = montant3
    else:
        bonus_mixite_place = 0.0
    bonus_mixite = bonus_mixite_place * places_moyen

    jp = d.get('journees_peda') or {}
    jp_def = PS_EAJE_DEFAULTS['journees_peda']
    jp_nb = _ps_num(jp.get('nb_journees'), jp_def['nb_journees'])
    jp_h = _ps_num(jp.get('nb_heures'), jp_def['nb_heures'])
    journees_peda = jp_nb * jp_h * taux_ps * taux_regime * places_moyen

    bonus_attr_taux = _ps_num(d.get('bonus_attractivite_taux'), PS_EAJE_DEFAULTS['bonus_attractivite_taux'])
    bonus_attractivite = bonus_attr_taux * places_moyen

    total = tot['psu_participation'] + ps_prepa + bonus_mixite + journees_peda + bonus_attractivite

    return {
        'mois': mois_out,
        'totaux': {k: round(v, 2) for k, v in tot.items()},
        'taux_occupation_moyen': round(taux_occ_moyen, 4),
        'taux_horaire_moyen': round(taux_horaire_moyen, 4),
        'places_moyen': round(places_moyen, 2),
        'ps_prepa': round(ps_prepa, 2),
        'bonus_mixite': round(bonus_mixite, 2),
        'bonus_mixite_place': round(bonus_mixite_place, 2),
        'journees_peda': round(journees_peda, 2),
        'bonus_attractivite': round(bonus_attractivite, 2),
        'total': round(total, 2),
    }


# ---- PS ALSH : jours ouvrés / mercredis (dérivés du calendrier en base) ----

def _alsh_jours_ouvres_periodes_reelles(conn, annee):
    """Jours ouvrés (lun-ven hors fériés) par période de vacances de l'année.

    Les périodes proviennent de la page Gestion des vacances (periodes_vacances),
    bornées à l'année civile du budget.
    """
    feries = {r['date'] for r in conn.execute(
        'SELECT date FROM jours_feries WHERE annee = ?', (annee,)
    ).fetchall()}
    rows = conn.execute('''
        SELECT id, nom, date_debut, date_fin FROM periodes_vacances
        WHERE date_debut <= ? AND date_fin >= ?
        ORDER BY date_debut
    ''', (f'{annee}-12-31', f'{annee}-01-01')).fetchall()
    result = []
    for r in rows:
        try:
            d0 = max(date.fromisoformat(r['date_debut']), date(annee, 1, 1))
            d1 = min(date.fromisoformat(r['date_fin']), date(annee, 12, 31))
        except (ValueError, TypeError):
            continue
        nb = 0
        d = d0
        while d <= d1:
            if d.weekday() < 5 and d.isoformat() not in feries:
                nb += 1
            d += timedelta(days=1)
        result.append({
            'id': r['id'], 'nom': r['nom'],
            'date_debut': r['date_debut'], 'date_fin': r['date_fin'],
            'jours_ouvres': nb,
        })
    return result


def _alsh_mercredis_scolaires(conn, annee):
    """Liste ISO des mercredis de l'année en période scolaire (hors vacances/fériés)."""
    feries = {r['date'] for r in conn.execute(
        'SELECT date FROM jours_feries WHERE annee = ?', (annee,)
    ).fetchall()}
    periodes_vac = conn.execute('''
        SELECT date_debut, date_fin FROM periodes_vacances
        WHERE date_debut <= ? AND date_fin >= ?
    ''', (f'{annee}-12-31', f'{annee}-01-01')).fetchall()
    jours_vac = set()
    for pv in periodes_vac:
        try:
            d0 = max(date.fromisoformat(pv['date_debut']), date(annee, 1, 1))
            d1 = min(date.fromisoformat(pv['date_fin']), date(annee, 12, 31))
        except (ValueError, TypeError):
            continue
        d = d0
        while d <= d1:
            jours_vac.add(d)
            d += timedelta(days=1)
    dates = []
    d = date(annee, 1, 1)
    while d.weekday() != 2:  # avancer au premier mercredi
        d += timedelta(days=1)
    while d.year == annee:
        if d not in jours_vac and d.isoformat() not in feries:
            dates.append(d.isoformat())
        d += timedelta(days=7)
    return dates


def _compute_ps_alsh_extrasco(donnees, jours_by_periode):
    """Calcule la PS ALSH EXTRASCO (par période de vacances × tranche d'âge).

    Heures (prévisionnel) = enfants/jour × jours ouvrés × heures/jour ; en mode
    réel, on saisit directement le nombre d'heures. PS = heures × taux PS × taux
    régime. Le complément inclusif (bonus handicap) porte sur un total d'heures
    d'enfants en situation de handicap saisi à part.
    """
    d = donnees or {}
    taux_ps = _ps_num(d.get('taux_ps'), PS_ALSH_EXTRASCO_DEFAULTS['taux_ps'])
    taux_compl = _ps_num(d.get('taux_compl_inclusif'), PS_ALSH_EXTRASCO_DEFAULTS['taux_compl_inclusif'])
    taux_regime = _ps_num(d.get('taux_regime'), PS_ALSH_EXTRASCO_DEFAULTS['taux_regime']) / 100.0
    cells_in = d.get('cellules') or []
    if not isinstance(cells_in, list):
        cells_in = []
    cells_out = []
    total_heures = 0.0
    total_ps = 0.0
    for c in cells_in:
        if not isinstance(c, dict):
            continue
        try:
            pid = int(c.get('periode_id'))
        except (TypeError, ValueError):
            continue
        jours = float(jours_by_periode.get(pid, 0) or 0)
        prev_reel = c.get('prev_reel') or 'prev'
        enfants = _ps_num(c.get('enfants'))
        heures_jour = _ps_num(c.get('heures_jour'))
        if prev_reel == 'reel':
            heures = _ps_num(c.get('heures_reel'))
        else:
            heures = enfants * jours * heures_jour
        ps = heures * taux_ps * taux_regime
        cells_out.append({
            'periode_id': pid, 'tranche_id': c.get('tranche_id'),
            'jours': jours, 'heures': round(heures, 2), 'ps': round(ps, 2),
        })
        total_heures += heures
        total_ps += ps
    heures_handicap = _ps_num(d.get('heures_handicap'))
    compl_inclusif = heures_handicap * taux_compl * taux_regime
    total = total_ps + compl_inclusif
    return {
        'cellules': cells_out,
        'total_heures': round(total_heures, 2),
        'total_ps': round(total_ps, 2),
        'heures_handicap': round(heures_handicap, 2),
        'compl_inclusif': round(compl_inclusif, 2),
        'total': round(total, 2),
    }


def _compute_ps_alsh_perisco(donnees, jours_initial, jours_restant, type_budget):
    """Calcule la PS ALSH PERISCO (mercredis périscolaires, par tranche d'âge).

    Budget initial : heures = enfants × jours × heures/jour sur l'ensemble de
    l'année (jours = mercredis scolaires − déduction). Budget actualisé : on
    saisit le réel (heures) et on ajoute un prévisionnel sur le reste de l'année
    (jours restants après la date d'arrêté). PS = heures × taux PS ; complément
    inclusif = heures d'enfants en situation de handicap × taux complément.
    """
    d = donnees or {}
    taux_ps = _ps_num(d.get('taux_ps'), PS_ALSH_PERISCO_DEFAULTS['taux_ps'])
    taux_compl = _ps_num(d.get('taux_compl_inclusif'), PS_ALSH_PERISCO_DEFAULTS['taux_compl_inclusif'])
    actualise = (type_budget == 'actualise')
    cells_in = d.get('cellules') or []
    if not isinstance(cells_in, list):
        cells_in = []
    cells_out = []
    total_ps = 0.0
    total_compl = 0.0
    total_heures = 0.0
    for c in cells_in:
        if not isinstance(c, dict):
            continue
        enfants = _ps_num(c.get('enfants'))
        heures_jour = _ps_num(c.get('heures_jour'))
        enfants_handicap = _ps_num(c.get('enfants_handicap'))
        if actualise:
            heures_reel = _ps_num(c.get('heures_reel'))
            heures_reste = enfants * jours_restant * heures_jour
            heures = heures_reel + heures_reste
            heures_h_reel = _ps_num(c.get('heures_handicap_reel'))
            heures_h_reste = enfants_handicap * jours_restant * heures_jour
            heures_h = heures_h_reel + heures_h_reste
            cell = {'heures_reel': round(heures_reel, 2), 'heures_reste': round(heures_reste, 2),
                    'heures_handicap_reste': round(heures_h_reste, 2)}
        else:
            heures = enfants * jours_initial * heures_jour
            heures_h = enfants_handicap * jours_initial * heures_jour
            cell = {}
        ps = heures * taux_ps
        compl = heures_h * taux_compl
        cell.update({
            'tranche_id': c.get('tranche_id'),
            'heures': round(heures, 2), 'heures_handicap': round(heures_h, 2),
            'ps': round(ps, 2), 'compl': round(compl, 2),
        })
        cells_out.append(cell)
        total_ps += ps
        total_compl += compl
        total_heures += heures
    total = total_ps + total_compl
    return {
        'cellules': cells_out,
        'total_ps': round(total_ps, 2),
        'compl_inclusif': round(total_compl, 2),
        'total_heures': round(total_heures, 2),
        'jours_initial': jours_initial,
        'jours_restant': jours_restant,
        'total': round(total, 2),
    }


def _perisco_deduction_restant(annee, date_arrete):
    """Jours à déduire du reste de l'année selon la date d'arrêté du réel :
    5 jours si l'arrêté est avant fin août, 1 jour s'il est fin août ou après."""
    return 1 if date_arrete >= f'{annee}-08-31' else 5


def _ps_alsh_perisco_jours(conn, annee, donnees):
    """Retourne (jours_initial, jours_restant) pour la PS PERISCO."""
    mercredis = _alsh_mercredis_scolaires(conn, annee)
    jours_initial = max(len(mercredis) - PS_ALSH_PERISCO_DEFAULTS['mercredis_deduction'], 0)
    date_arrete = ((donnees or {}).get('date_arrete') or '').strip()
    if not date_arrete:
        return jours_initial, 0
    restants = sum(1 for dt in mercredis if dt > date_arrete)
    jours_restant = max(restants - _perisco_deduction_restant(annee, date_arrete), 0)
    return jours_initial, jours_restant


@budget_bp.route('/api/budget-previsionnel/ps-comptes')
@login_required
def api_ps_comptes_liste():
    """Liste des comptes paramétrés comme PS (compte_num -> type_ps)."""
    profil = session.get('profil')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403
    conn = get_db()
    try:
        rows = conn.execute(
            'SELECT compte_num, type_ps FROM budget_ps_comptes ORDER BY compte_num'
        ).fetchall()
        return jsonify({'comptes': {r['compte_num']: r['type_ps'] for r in rows}})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ps-comptes-disponibles')
@login_required
def api_ps_comptes_disponibles():
    """Liste des comptes de produits 70x disponibles pour le paramétrage PS."""
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    conn = get_db()
    try:
        comptes = {}
        for r in conn.execute(
            "SELECT compte_num, libelle FROM plan_comptable_general WHERE compte_num LIKE '70%'"
        ).fetchall():
            comptes[r['compte_num']] = r['libelle'] or r['compte_num']
        for r in conn.execute(
            "SELECT DISTINCT compte_num, libelle FROM bilan_fec_donnees WHERE compte_num LIKE '70%'"
        ).fetchall():
            comptes.setdefault(r['compte_num'], r['libelle'] or r['compte_num'])
        liste = [{'compte_num': k, 'libelle': v} for k, v in sorted(comptes.items())]
        return jsonify({'comptes': liste})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ps-comptes', methods=['POST'])
@login_required
def api_ps_comptes_save():
    """Rattache un compte 70x à un type de PS (EAJE/ALSH)."""
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    data = request.get_json() or {}
    compte_num = (data.get('compte_num') or '').strip()
    type_ps = (data.get('type_ps') or '').strip()
    if not compte_num:
        return jsonify({'error': 'Compte requis'}), 400
    if type_ps not in PS_TYPES:
        return jsonify({'error': 'Type de PS invalide'}), 400
    if not compte_num.startswith('70'):
        return jsonify({'error': 'Le simulateur PS est réservé aux comptes de produits 70x.'}), 400
    conn = get_db()
    try:
        conn.execute('''
            INSERT INTO budget_ps_comptes (compte_num, type_ps, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(compte_num) DO UPDATE SET
                type_ps = excluded.type_ps,
                updated_at = CURRENT_TIMESTAMP
        ''', (compte_num, type_ps))
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ps-comptes/<compte_num>', methods=['DELETE'])
@login_required
def api_ps_comptes_delete(compte_num):
    """Retire un compte du paramétrage PS."""
    profil = session.get('profil')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    conn = get_db()
    try:
        conn.execute('DELETE FROM budget_ps_comptes WHERE compte_num = ?', (compte_num,))
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ps-alsh-context')
@login_required
def api_ps_alsh_context():
    """Contexte des simulateurs ALSH : tranches d'âge, périodes de vacances avec
    jours ouvrés et mercredis scolaires (déduits du calendrier en base)."""
    profil = session.get('profil')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403
    annee = request.args.get('annee', type=int)
    if not annee:
        return jsonify({'error': 'Année requise'}), 400
    conn = get_db()
    try:
        tranches = conn.execute(
            'SELECT id, libelle FROM alsh_tranches_age WHERE active = 1 ORDER BY ordre, id'
        ).fetchall()
        periodes = _alsh_jours_ouvres_periodes_reelles(conn, annee)
        mercredis = _alsh_mercredis_scolaires(conn, annee)
        deduction = PS_ALSH_PERISCO_DEFAULTS['mercredis_deduction']
        return jsonify({
            'tranches': [dict(t) for t in tranches],
            'periodes': periodes,
            'mercredis_dates': mercredis,
            'mercredis_count': len(mercredis),
            'mercredis_deduction': deduction,
            'jours_initial': max(len(mercredis) - deduction, 0),
            'defaults': {
                'extrasco': PS_ALSH_EXTRASCO_DEFAULTS,
                'perisco': PS_ALSH_PERISCO_DEFAULTS,
            },
        })
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ps-simulation')
@login_required
def api_ps_simulation_get():
    """Récupère une simulation PS enregistrée pour (compte, année, type budget)."""
    profil = session.get('profil')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403
    compte_num = (request.args.get('compte_num') or '').strip()
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    type_budget = request.args.get('type_budget', 'initial')
    if not compte_num or not annee or not secteur_id:
        return jsonify({'error': 'Compte, secteur et année requis'}), 400
    if type_budget not in ('initial', 'actualise'):
        return jsonify({'error': 'Type de budget invalide'}), 400
    conn = get_db()
    try:
        type_row = conn.execute(
            'SELECT type_ps FROM budget_ps_comptes WHERE compte_num = ?', (compte_num,)
        ).fetchone()
        type_ps = type_row['type_ps'] if type_row else 'eaje'
        row = conn.execute('''
            SELECT donnees, total, type_ps, updated_at FROM budget_ps_simulations
            WHERE compte_num = ? AND annee = ? AND secteur_id = ? AND type_budget = ?
        ''', (compte_num, annee, secteur_id, type_budget)).fetchone()
        if not row:
            return jsonify({'found': False, 'type_ps': type_ps, 'donnees': None})
        try:
            donnees = json.loads(row['donnees']) if row['donnees'] else None
        except (ValueError, TypeError):
            donnees = None
        return jsonify({
            'found': True,
            'type_ps': row['type_ps'] or type_ps,
            'donnees': donnees,
            'total': row['total'],
            'updated_at': row['updated_at'],
        })
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/ps-simulation', methods=['POST'])
@login_required
def api_ps_simulation_save():
    """Enregistre une simulation PS et reporte le total sur le compte produit."""
    profil = session.get('profil')
    user_id = session.get('user_id')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json() or {}
    compte_num = (data.get('compte_num') or '').strip()
    annee = data.get('annee')
    type_budget = data.get('type_budget')
    type_ps = (data.get('type_ps') or 'eaje').strip()
    secteur_id = data.get('secteur_id')
    donnees = data.get('donnees') or {}
    if not isinstance(donnees, dict):
        donnees = {}

    if not compte_num or not annee or not secteur_id:
        return jsonify({'error': 'Compte, secteur et année requis'}), 400
    if type_budget not in ('initial', 'actualise'):
        return jsonify({'error': 'Type de budget invalide'}), 400
    if type_ps not in PS_TYPES:
        return jsonify({'error': 'Type de PS invalide'}), 400

    if not compte_num.startswith('70'):
        return jsonify({'error': 'Le simulateur PS est réservé aux comptes de produits 70x.'}), 400
    conn = get_db()
    try:
        # Le total reporté est recalculé côté serveur (source de vérité).
        if type_ps == 'eaje':
            computed = _compute_ps_eaje(donnees)
        elif type_ps == 'alsh_extrasco':
            periodes = _alsh_jours_ouvres_periodes_reelles(conn, int(annee))
            jours_by = {p['id']: p['jours_ouvres'] for p in periodes}
            computed = _compute_ps_alsh_extrasco(donnees, jours_by)
        elif type_ps == 'alsh_perisco':
            jours_initial, jours_restant = _ps_alsh_perisco_jours(conn, int(annee), donnees)
            computed = _compute_ps_alsh_perisco(donnees, jours_initial, jours_restant, type_budget)
        else:
            computed = {'total': 0.0}
        total = computed.get('total', 0.0)

        conn.execute('''
            INSERT INTO budget_ps_simulations
            (compte_num, annee, secteur_id, type_budget, type_ps, donnees, total, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(compte_num, annee, secteur_id, type_budget) DO UPDATE SET
                type_ps = excluded.type_ps,
                donnees = excluded.donnees,
                total = excluded.total,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (compte_num, int(annee), int(secteur_id), type_budget, type_ps,
              json.dumps(donnees), total, user_id))

        # Report du total sur la valeur définitive du compte dans le budget du
        # secteur, en préservant la valeur temporaire et le commentaire éventuels.
        conn.execute('''
            INSERT INTO budget_prev_saisies
            (type_budget, annee, secteur_id, compte_num, valeur_def, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(type_budget, annee, secteur_id, compte_num) DO UPDATE SET
                valeur_def = excluded.valeur_def,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (type_budget, int(annee), int(secteur_id), compte_num, total, user_id))

        conn.commit()
        return jsonify({'success': True, 'total': total, 'reported': True, 'computed': computed})
    finally:
        conn.close()


# ============================================================
# FICHE DE TRAVAIL (BUDGET ACTUALISÉ, COMPTES NON PARAMÉTRÉS)
# ============================================================

# Méthodes de projection des mois restants (après le mois d'arrêté du réel).
FICHE_METHODES = {
    'n1': 'N-1 mois par mois',
    'moyenne_n1_n2': 'moyenne N-1 / N-2',
    'tendance': 'tendance du réel',
    'solde_initial': 'solde du budget initial',
    'manuel': 'saisie mensuelle',
}


def _fiche_contexte(conn, compte_num, annee, secteur_id, type_budget='actualise'):
    """Contexte de calcul d'une fiche : réel mensuel N / N-1 / N-2 du compte
    (périmètre analytique du secteur), mois d'arrêté du réel (même définition
    que le tableau : arrêté choisi pour ce budget) et budget initial définitif du compte."""
    allowed_codes = _secteur_allowed_codes(conn, secteur_id) if secteur_id else set()

    def code_ok(code, compte):
        if not secteur_id:
            return True
        return _code_allowed(code, compte, allowed_codes)

    mensuels = {annee: {}, annee - 1: {}, annee - 2: {}}
    last_month = mois_arrete(conn, type_budget, annee, secteur_id, obligatoire=True) or 0
    rows = conn.execute('''
        SELECT compte_num, code_analytique, annee, mois, montant
        FROM bilan_fec_donnees
        WHERE annee IN (?, ?, ?)
          AND (compte_num LIKE '6%' OR compte_num LIKE '7%')
    ''', (annee - 2, annee - 1, annee)).fetchall()
    for r in rows:
        if not code_ok(r['code_analytique'], r['compte_num']):
            continue
        mois = r['mois']
        if not mois or not (1 <= mois <= 12):
            continue
        if r['compte_num'] != compte_num:
            continue
        par_mois = mensuels[r['annee']]
        par_mois[mois] = par_mois.get(mois, 0.0) + float(r['montant'] or 0)

    init_row = conn.execute('''
        SELECT valeur_def FROM budget_prev_saisies
        WHERE type_budget = 'initial' AND annee = ? AND secteur_id = ? AND compte_num = ?
    ''', (annee, secteur_id, compte_num)).fetchone()
    budget_initial = float(init_row['valeur_def'] or 0) if init_row else 0.0

    return {
        'reel': mensuels[annee],
        'n1': mensuels[annee - 1],
        'n2': mensuels[annee - 2],
        'last_month': last_month,
        'budget_initial': budget_initial,
    }


def _compute_fiche_travail(donnees, contexte):
    """Calcule une fiche de travail : réel à date + projection des mois
    restants selon la méthode choisie + lignes d'ajustement. Le total est
    recalculé côté serveur (source de vérité, le JS ne fait qu'un aperçu)."""
    d = donnees if isinstance(donnees, dict) else {}
    methode = d.get('methode') if d.get('methode') in FICHE_METHODES else 'n1'
    reel = contexte['reel']
    n1 = contexte['n1']
    n2 = contexte['n2']
    last_month = contexte['last_month']

    mois_reel = {m: round(reel.get(m, 0.0), 2) for m in range(1, last_month + 1)}
    total_reel = sum(mois_reel.values())
    restants = range(last_month + 1, 13)

    saisis = d.get('mois_prevus') or {}
    mois_prevus = {}
    for m in restants:
        if methode == 'n1':
            val = n1.get(m, 0.0)
        elif methode == 'moyenne_n1_n2':
            val = (n1.get(m, 0.0) + n2.get(m, 0.0)) / 2.0
        elif methode == 'tendance':
            val = (total_reel / last_month) if last_month else 0.0
        elif methode == 'solde_initial':
            nb_restants = 12 - last_month
            val = (contexte['budget_initial'] - total_reel) / nb_restants if nb_restants else 0.0
        else:  # manuel
            val = _nombre_budget(saisis.get(str(m), saisis.get(m)))
        mois_prevus[m] = round(val, 2)
    total_prevu = sum(mois_prevus.values())

    ajustements = []
    for a in (d.get('ajustements') or []):
        if not isinstance(a, dict):
            continue
        montant = _nombre_budget(a.get('montant'))
        libelle = str(a.get('libelle') or '').strip()
        if not montant and not libelle:
            continue
        ajustements.append({'libelle': libelle, 'montant': round(montant, 2)})
    total_ajustements = sum(a['montant'] for a in ajustements)

    return {
        'methode': methode,
        'mois_reel': mois_reel,
        'mois_prevus': mois_prevus,
        'ajustements': ajustements,
        'total_reel': round(total_reel, 2),
        'total_prevu': round(total_prevu, 2),
        'total_ajustements': round(total_ajustements, 2),
        'total': round(total_reel + total_prevu + total_ajustements, 2),
    }


def _fiche_commentaire_auto(computed, last_month):
    """Commentaire de traçabilité écrit sur le compte au report du total."""
    label = FICHE_METHODES.get(computed['methode'], computed['methode'])
    if last_month:
        base = f"Fiche : réel à fin {NOMS_MOIS[last_month].lower()} + {label}"
    else:
        base = f"Fiche : {label}"
    nb = len(computed['ajustements'])
    if nb:
        base += f", {nb} ajustement(s)"
    return base


@budget_bp.route('/api/budget-previsionnel/fiche-travail')
@login_required
def api_fiche_travail_get():
    """Fiche de travail d'un compte (budget actualisé) : saisie enregistrée +
    contexte de calcul (réel mensuel, références N-1/N-2, budget initial)."""
    profil = session.get('profil')
    if not _can_access_budget_previsionnel(profil):
        return jsonify({'error': 'Accès non autorisé'}), 403
    compte_num = (request.args.get('compte_num') or '').strip()
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    type_budget = request.args.get('type_budget', 'actualise')
    if type_budget not in ('initial', 'actualise'):
        return jsonify({'error': 'Type de budget invalide.'}), 400

    conn = get_db()
    try:
        conn.execute('BEGIN')
        # Un responsable ne consulte que son secteur (même règle que la page).
        if profil == 'responsable':
            user = conn.execute('SELECT secteur_id FROM users WHERE id = ?',
                                (session.get('user_id'),)).fetchone()
            if not user or not user['secteur_id']:
                return jsonify({'error': 'Aucun secteur associé'}), 400
            secteur_id = user['secteur_id']
        if not compte_num or not annee or not secteur_id:
            return jsonify({'error': 'Compte, secteur et année requis'}), 400

        contexte = _fiche_contexte(conn, compte_num, annee, secteur_id, type_budget)
        row = conn.execute('''
            SELECT donnees, total, updated_at FROM budget_fiches_travail
            WHERE compte_num = ? AND annee = ? AND secteur_id = ? AND type_budget = ?
        ''', (compte_num, annee, secteur_id, type_budget)).fetchone()
        donnees = None
        if row:
            try:
                donnees = json.loads(row['donnees']) if row['donnees'] else None
            except (ValueError, TypeError):
                donnees = None
        return jsonify({
            'reference_budget': reference_budget(conn, type_budget, annee, secteur_id),
            'found': bool(row),
            'donnees': donnees,
            'total': row['total'] if row else None,
            'updated_at': row['updated_at'] if row else None,
            'contexte': {
                'reel_mensuel': contexte['reel'],
                'n1_mensuel': contexte['n1'],
                'n2_mensuel': contexte['n2'],
                'last_month': contexte['last_month'],
                'last_month_label': (NOMS_MOIS[contexte['last_month']]
                                     if 1 <= contexte['last_month'] <= 12 else ''),
                'budget_initial': round(contexte['budget_initial'], 2),
                'methodes': FICHE_METHODES,
            },
        })
    except BudgetRefuse as exc:
        return jsonify({'error': message_budget(exc.code)}), 409
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/fiche-travail', methods=['POST'])
@login_required
def api_fiche_travail_save():
    """Enregistre une fiche de travail et reporte le total sur la valeur
    définitive du compte, avec un commentaire auto traçant la méthode."""
    profil = session.get('profil')
    user_id = session.get('user_id')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json() or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'Formulaire invalide.'}), 400
    compte_num = (data.get('compte_num') or '').strip()
    annee = data.get('annee')
    secteur_id = data.get('secteur_id')
    type_budget = data.get('type_budget')
    donnees = data.get('donnees') or {}
    if not isinstance(donnees, dict):
        donnees = {}
    if not compte_num or not annee or not secteur_id:
        return jsonify({'error': 'Compte, secteur et année requis'}), 400
    if type_budget not in ('initial', 'actualise'):
        return jsonify({'error': 'Type de budget invalide.'}), 400

    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        annee, secteur_id = contexte_valide(conn, type_budget, annee, secteur_id)
        rows = _compute_budget_previsionnel(conn, type_budget, annee, secteur_id)
        row = next((r for r in rows['rows'] if r['compte_num'] == compte_num), None)
        if not row or (row['is_salary'] and row['mode'] != 'mensuel'):
            raise BudgetRefuse('mode_mensuel_requis')
        contexte = _fiche_contexte(conn, compte_num, annee, secteur_id, type_budget)
        computed = _compute_fiche_travail(donnees, contexte)
        total = montant_budget(computed['total'])
        commentaire = _fiche_commentaire_auto(computed, contexte['last_month'])

        conn.execute('''
            INSERT INTO budget_fiches_travail
            (compte_num, annee, secteur_id, type_budget, donnees, total, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(compte_num, annee, secteur_id, type_budget) DO UPDATE SET
                donnees = excluded.donnees,
                total = excluded.total,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (compte_num, int(annee), int(secteur_id), type_budget,
              json.dumps(donnees), total, user_id))

        # Report sur la valeur définitive du compte + commentaire auto de
        # traçabilité, en préservant la valeur temporaire éventuelle.
        conn.execute('''
            INSERT INTO budget_prev_saisies
            (type_budget, annee, secteur_id, compte_num, valeur_def, commentaire, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(type_budget, annee, secteur_id, compte_num) DO UPDATE SET
                valeur_def = excluded.valeur_def,
                commentaire = excluded.commentaire,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (type_budget, int(annee), int(secteur_id), compte_num, total, commentaire, user_id))

        reporter_automatiques(conn, type_budget, annee, secteur_id, user_id)
        token = reference_budget(conn, type_budget, annee, secteur_id)
        conn.commit()
        return jsonify({'success': True, 'total': total, 'commentaire': commentaire,
                        'reported': True, 'computed': computed, 'reference_budget': token})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Enregistrement indisponible. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()


# ============================================================
# SIMULATEUR DE PAIE (MASSE SALARIALE)
# ============================================================

PAIE_DEFAULTS = {
    'salaire_socle': 23000,
    'valeur_point': 55,
    'forfait_cee': 70,
    'temps_plein': 35,  # heures hebdomadaires de référence (temps plein)
}


def _paie_anciennete_annees(date_ref, annee):
    """Années révolues d'ancienneté au 1er janvier de l'année de budget (floor).

    La date de référence est la date de début du contrat en cours de validité
    (c'est le contrat qui compte, pas users.date_entree saisie à la création).
    """
    if not date_ref:
        return 0
    try:
        d = date.fromisoformat(str(date_ref)[:10])
    except (ValueError, TypeError):
        return 0
    ref = date(annee, 1, 1)
    if d > ref:
        return 0
    return max(ref.year - d.year - ((ref.month, ref.day) < (d.month, d.day)), 0)


def _paie_mois_actifs(date_debut, date_fin, annee):
    """(mois_debut, mois_fin) d'activité du contrat dans l'année, ou (None, None)."""
    try:
        dd = date.fromisoformat(str(date_debut)[:10]) if date_debut else date(annee, 1, 1)
    except (ValueError, TypeError):
        dd = date(annee, 1, 1)
    df = None
    if date_fin:
        try:
            df = date.fromisoformat(str(date_fin)[:10])
        except (ValueError, TypeError):
            df = None
    if dd.year > annee:
        return None, None
    if df and df.year < annee:
        return None, None
    mois_debut = dd.month if dd.year == annee else 1
    mois_fin = df.month if (df and df.year == annee) else 12
    if mois_debut > mois_fin:
        return None, None
    return mois_debut, mois_fin


def _paie_intervalles_annee(contrats, annee):
    """Périodes [début, fin] des contrats, ramenées à l'année et fusionnées.

    Les contrats qui se chevauchent ou s'enchaînent sont regroupés pour qu'un
    même jour ne soit jamais compté deux fois.
    """
    debut_annee, fin_annee = date(annee, 1, 1), date(annee, 12, 31)

    def _lire(valeur, defaut):
        if not valeur:
            return defaut
        try:
            return date.fromisoformat(str(valeur)[:10])
        except (ValueError, TypeError):
            return defaut

    intervalles = []
    for c in contrats:
        dd = max(_lire(c['date_debut'], debut_annee), debut_annee)
        df = min(_lire(c['date_fin'], fin_annee), fin_annee)
        if dd <= df:
            intervalles.append((dd, df))
    intervalles.sort()
    fusion = []
    for dd, df in intervalles:
        if fusion and dd <= fusion[-1][1] + timedelta(days=1):
            fusion[-1] = (fusion[-1][0], max(fusion[-1][1], df))
        else:
            fusion.append((dd, df))
    return fusion


def _paie_ratios_mois(intervalles, annee):
    """Part de chaque mois réellement couverte par un contrat : {mois: 0 < r <= 1}.

    Le budget raisonnait en mois entiers : un CDD d'une semaine en juillet
    coûtait un mois de salaire complet. La part est calculée en jours
    calendaires (7 jours sur 31 = 0,2258), méthode habituelle pour un mois
    d'entrée ou de sortie. Un mois entièrement couvert vaut 1, un mois sans
    aucun jour de contrat est absent du dictionnaire : il n'est pas budgété,
    ce qui écarte aussi les creux entre deux contrats successifs.
    """
    ratios = {}
    for dd, df in intervalles:
        for m in range(dd.month, df.month + 1):
            premier = date(annee, m, 1)
            dernier = date(annee, m, calendar.monthrange(annee, m)[1])
            jours = (min(df, dernier) - max(dd, premier)).days + 1
            if jours > 0:
                ratios[m] = min(1.0, ratios.get(m, 0.0) + jours / dernier.day)
    return ratios


def _paie_employes_secteur(conn, secteur_id, annee):
    """Salariés actifs du secteur avec un contrat chevauchant l'année.

    Tous les types de contrat sont retenus (CDI, CDD, « Autre » : apprentissage,
    professionnalisation…) SAUF les CEE, budgétés à part dans le simulateur via
    le forfait jour et le calendrier d'ouverture.

    La direction (profil 'directeur') est comptée dans SON secteur lorsqu'elle en
    a un (utile pour les budgets, ex. « Pilotage » = administratif + direction).
    Une direction SANS secteur est rattachée par défaut au secteur administratif
    principal (le plus petit id parmi les secteurs de type 'administratif') et n'y
    apparaît qu'une fois — jamais en double avec un secteur explicitement assigné.
    """
    sect = conn.execute('SELECT type_secteur FROM secteurs WHERE id = ?', (secteur_id,)).fetchone()
    is_admin = bool(sect) and (sect['type_secteur'] == 'administratif')
    inclut_direction = False
    if is_admin:
        primary = conn.execute(
            "SELECT MIN(id) AS mid FROM secteurs WHERE type_secteur = 'administratif'"
        ).fetchone()
        inclut_direction = bool(primary) and (primary['mid'] == secteur_id)

    if inclut_direction:
        rows = conn.execute('''
            SELECT id, nom, prenom, pesee, competence, maintien
            FROM users
            WHERE actif = 1 AND profil != 'prestataire'
              AND (secteur_id = ? OR (profil = 'directeur' AND secteur_id IS NULL))
            ORDER BY nom, prenom
        ''', (secteur_id,)).fetchall()
    else:
        # Hors secteur administratif principal : on inclut la direction
        # explicitement rattachée à CE secteur (les directions sans secteur, elles,
        # restent sur l'administratif principal via la branche ci-dessus).
        rows = conn.execute('''
            SELECT id, nom, prenom, pesee, competence, maintien
            FROM users
            WHERE actif = 1 AND profil != 'prestataire'
              AND secteur_id = ?
            ORDER BY nom, prenom
        ''', (secteur_id,)).fetchall()
    employes = []
    for u in rows:
        # Ne retenir que les contrats (hors CEE) qui chevauchent l'année de
        # budget : commencés au plus tard le 31/12 et finissant au plus tôt le
        # 01/01. Sinon un contrat saisi pour l'année suivante serait sélectionné
        # en premier (date_debut la plus récente) puis écarté, faisant
        # disparaître le salarié alors qu'il a un contrat valide sur l'année.
        contrats_annee = conn.execute('''
            SELECT type_contrat, date_debut, date_fin, temps_hebdo FROM contrats
            WHERE user_id = ? AND type_contrat != 'CEE'
              AND date_debut <= ?
              AND (date_fin IS NULL OR date_fin >= ?)
            ORDER BY date_debut DESC
        ''', (u['id'], f'{annee}-12-31', f'{annee}-01-01')).fetchall()
        if not contrats_annee:
            continue
        # Contrats successifs dans l'année (apprentissage puis CDI, CDD
        # enchaînés...) : on budgète l'ensemble des mois couverts, sinon la
        # période precedant le dernier contrat disparaitrait du budget. Le
        # salarié reste une seule ligne, portant les caractéristiques du
        # contrat en cours (le plus récent) — temps hebdo et ancienneté restent
        # modifiables dans le simulateur si les periodes different.
        periodes = [_paie_mois_actifs(c['date_debut'], c['date_fin'], annee)
                    for c in contrats_annee]
        periodes = [(deb, fin) for deb, fin in periodes if deb is not None]
        if not periodes:
            continue
        contrat = contrats_annee[0]
        mb = min(deb for deb, _ in periodes)
        mf = max(fin for _, fin in periodes)
        # Part de chaque mois réellement travaillée : un CDD d'une semaine ne
        # doit pas peser un mois de salaire entier dans le budget.
        ratios = _paie_ratios_mois(_paie_intervalles_annee(contrats_annee, annee), annee)
        employes.append({
            'id': u['id'], 'nom': u['nom'], 'prenom': u['prenom'],
            'pesee': u['pesee'], 'competence': u['competence'],
            'maintien': u['maintien'] if u['maintien'] is not None else 0,
            'temps_hebdo': contrat['temps_hebdo'],
            'type_contrat': contrat['type_contrat'],
            'anciennete': _paie_anciennete_annees(contrat['date_debut'], annee),
            'mois_debut': mb, 'mois_fin': mf, 'mois_ratios': ratios,
        })
    # Ordre d'affichage : CDI, puis CDD, puis les autres contrats (apprentissage…).
    ordre_contrat = {'CDI': 0, 'CDD': 1}
    employes.sort(key=lambda e: (ordre_contrat.get(e['type_contrat'], 2), e['nom'], e['prenom']))
    return employes


def _paie_cee_dates(conn, annee):
    """(mercredis_scolaires, vacances_ouvres) en dates ISO, hors fériés.

    - mercredis_scolaires : mercredis en période scolaire (hors vacances/fériés)
    - vacances_ouvres     : jours ouvrés (lun-ven) en vacances scolaires (hors fériés)
    """
    feries = {r['date'] for r in conn.execute(
        'SELECT date FROM jours_feries WHERE annee = ?', (annee,)).fetchall()}
    jours_vac = set()
    for pv in conn.execute('''
        SELECT date_debut, date_fin FROM periodes_vacances
        WHERE date_debut <= ? AND date_fin >= ?
    ''', (f'{annee}-12-31', f'{annee}-01-01')).fetchall():
        try:
            d0 = max(date.fromisoformat(pv['date_debut']), date(annee, 1, 1))
            d1 = min(date.fromisoformat(pv['date_fin']), date(annee, 12, 31))
        except (ValueError, TypeError):
            continue
        d = d0
        while d <= d1:
            jours_vac.add(d)
            d += timedelta(days=1)
    mercredis, vacances = [], []
    d = date(annee, 1, 1)
    end = date(annee, 12, 31)
    while d <= end:
        if d.weekday() < 5 and d.isoformat() not in feries:
            if d in jours_vac:
                vacances.append(d.isoformat())
            elif d.weekday() == 2:
                mercredis.append(d.isoformat())
        d += timedelta(days=1)
    return mercredis, vacances


def _paie_fermetures_set(fermetures, annee):
    """Ensemble des dates de fermeture de la structure (dans l'année)."""
    fermees = set()
    for f in (fermetures or []):
        if not isinstance(f, dict):
            continue
        deb = (f.get('debut') or '').strip()
        fin = (f.get('fin') or '').strip()
        if not deb or not fin:
            continue
        try:
            d0 = date.fromisoformat(deb)
            d1 = date.fromisoformat(fin)
        except (ValueError, TypeError):
            continue
        if d1 < d0:
            continue
        d = d0
        while d <= d1:
            if d.year == annee:
                fermees.add(d.isoformat())
            d += timedelta(days=1)
    return fermees


def _paie_cee_jours_par_mois(conn, annee, fermetures):
    """{mois: {'mercredis': n, 'vacances': n}} hors périodes de fermeture."""
    mercredis, vacances = _paie_cee_dates(conn, annee)
    fermees = _paie_fermetures_set(fermetures, annee)
    result = {m: {'mercredis': 0, 'vacances': 0} for m in range(1, 13)}
    for iso in mercredis:
        if iso not in fermees:
            result[int(iso[5:7])]['mercredis'] += 1
    for iso in vacances:
        if iso not in fermees:
            result[int(iso[5:7])]['vacances'] += 1
    return result


def _paie_reel_641(conn, secteur_id, compte_num, annee):
    """(last_real_month, montant_reel) du compte brut sur l'année, restreint au
    périmètre du secteur (même filtrage que le budget : codes analytiques +
    comptes rattachés). Évite de compter le réel d'un autre secteur partageant
    le même compte 641."""
    last = mois_arrete(conn, 'actualise', annee, secteur_id, obligatoire=True)
    allowed = _secteur_allowed_codes(conn, secteur_id)
    rows = conn.execute('''
        SELECT mois, code_analytique, montant FROM bilan_fec_donnees
        WHERE compte_num = ? AND annee = ?
    ''', (compte_num, annee)).fetchall()
    by_month = {}
    for r in rows:
        if not _code_allowed(r['code_analytique'], compte_num, allowed):
            continue
        m = r['mois']
        if m and 1 <= m <= 12:
            by_month[m] = by_month.get(m, 0.0) + float(r['montant'] or 0)
    total = round(sum(v for m, v in by_month.items() if m <= last), 2)
    return last, total


def _nombre_budget(value, default=0):
    if value in (None, ''):
        return default
    try:
        nombre = float(value)
        import math
        if not math.isfinite(nombre) or abs(nombre) > 999999999999:
            raise ValueError
        return nombre
    except (ValueError, TypeError, OverflowError):
        raise BudgetRefuse('nombre_simulation_invalide') from None


def _compute_paie(donnees, employes_base, cee_jours, last_real_month, montant_reel):
    """Calcule le brut par salarié et par mois, le coût CEE et le total annuel.

    Brut mensuel = [(socle + pesée × valeur du point) × prorata
                    + (ancienneté + compétences) × valeur du point] / 12,
    puis + maintien (montant fixe non proratisé). Le prorata
    (temps_hebdo / temps plein de référence) ne s'applique qu'au socle et à la
    pesée : les points d'ancienneté et de compétences sont dus à temps plein.
    En budget actualisé, seuls les mois > last_real_month sont simulés ; le total
    intègre le réel (FEC) déjà constaté.
    """
    d = donnees or {}
    socle = _nombre_budget(d.get('salaire_socle'), PAIE_DEFAULTS['salaire_socle'])
    point = _nombre_budget(d.get('valeur_point'), PAIE_DEFAULTS['valeur_point'])
    forfait_cee = _nombre_budget(d.get('forfait_cee'), PAIE_DEFAULTS['forfait_cee'])
    temps_plein = _nombre_budget(d.get('temps_plein'), PAIE_DEFAULTS['temps_plein'])
    cee_mercredi = _nombre_budget(d.get('cee_mercredi'))
    cee_vacances = _nombre_budget(d.get('cee_vacances'))
    overrides = d.get('employes') if isinstance(d.get('employes'), dict) else {}
    ajouts = d.get('ajouts') if isinstance(d.get('ajouts'), list) else []

    start_month = (last_real_month or 0) + 1

    def brut_mensuel(pesee, anciennete, competence, ratio):
        # Prorata sur le socle et la pesée uniquement ; les points
        # d'ancienneté et de compétences restent dus à temps plein.
        return ((socle + pesee * point) * ratio
                + (anciennete + competence) * point) / 12.0

    def ratio_temps(temps_hebdo):
        # Temps inconnu ou non renseigné => temps plein (ratio 1).
        return (temps_hebdo / temps_plein) if (temps_hebdo and temps_hebdo > 0 and temps_plein) else 1.0

    def override_num(ov, key, db_value):
        # Champ présent (même vide) => saisie (vide = 0 dans le scénario) ; champ absent => valeur de la fiche.
        if isinstance(ov, dict) and key in ov:
            return _nombre_budget(ov.get(key), 0)
        return _nombre_budget(db_value, 0)

    monthly_totals = {m: 0.0 for m in range(1, 13)}
    lignes = []
    for e in employes_base:
        ov = overrides.get(str(e['id'])) or overrides.get(e['id']) or {}
        if not isinstance(ov, dict):
            raise BudgetRefuse('formulaire_invalide')
        pesee_act = override_num(ov, 'pesee', e['pesee'])
        nouv = ov.get('nouvelle_pesee')
        pesee_eff = _nombre_budget(nouv) if nouv not in (None, '') else pesee_act
        # Ancienneté et compétences : même mécanique « nouvelle valeur » que la
        # pesée — la valeur simulée prend le pas sans toucher à la fiche.
        anciennete_act = override_num(ov, 'anciennete', e['anciennete'])
        nouv_anc = ov.get('nouvelle_anciennete')
        anciennete = _nombre_budget(nouv_anc) if nouv_anc not in (None, '') else anciennete_act
        competence_act = override_num(ov, 'competence', e['competence'])
        nouv_comp = ov.get('nouvelle_competence')
        competence = _nombre_budget(nouv_comp) if nouv_comp not in (None, '') else competence_act
        maintien = override_num(ov, 'maintien', e.get('maintien'))
        ratio = ratio_temps(override_num(ov, 'temps_hebdo', e.get('temps_hebdo')))
        mois_vals, total_e = {}, 0.0
        ratios_mois = e.get('mois_ratios')
        for m in range(max(start_month, e['mois_debut']), e['mois_fin'] + 1):
            # Part du mois couverte par le contrat (1 pour un mois entier).
            part = 1.0 if ratios_mois is None else ratios_mois.get(m, 0.0)
            if part <= 0:
                continue
            val = (brut_mensuel(pesee_eff, anciennete, competence, ratio) + maintien) * part
            mois_vals[m] = round(val, 2)
            monthly_totals[m] += val
            total_e += val
        lignes.append({
            'id': e['id'], 'nom': e['nom'], 'prenom': e['prenom'],
            'type_contrat': e['type_contrat'], 'pesee_eff': pesee_eff,
            'anciennete': anciennete, 'competence': competence, 'maintien': maintien,
            'mois': mois_vals, 'total': round(total_e, 2),
        })

    ajouts_out = []
    for a in ajouts:
        if not isinstance(a, dict):
            continue
        typ = 'cdd' if a.get('type') == 'cdd' else 'cdi'
        pesee_eff = _nombre_budget(a.get('pesee'))
        anciennete = _nombre_budget(a.get('anciennete'))
        competence = _nombre_budget(a.get('competence'))
        maintien = _nombre_budget(a.get('maintien'))
        ratio = ratio_temps(_nombre_budget(a.get('temps_hebdo'), temps_plein))
        if typ == 'cdd':
            mb = int(_nombre_budget(a.get('mois_debut'), 1)) or 1
            mf = int(_nombre_budget(a.get('mois_fin'), 12)) or 12
        else:
            mb = int(_nombre_budget(a.get('mois_embauche'), 1)) or 1
            mf = 12
        mb = min(max(mb, 1), 12)
        mf = min(max(mf, 1), 12)
        mois_vals, total_a = {}, 0.0
        for m in range(max(start_month, mb), mf + 1):
            val = brut_mensuel(pesee_eff, anciennete, competence, ratio) + maintien
            mois_vals[m] = round(val, 2)
            monthly_totals[m] += val
            total_a += val
        ajouts_out.append({
            'type': typ, 'pesee': pesee_eff, 'anciennete': anciennete,
            'competence': competence, 'maintien': maintien, 'mois_debut': mb, 'mois_fin': mf,
            'mois': mois_vals, 'total': round(total_a, 2),
        })

    cee_mois = {}
    for m in range(start_month, 13):
        cj = cee_jours.get(m) or {'mercredis': 0, 'vacances': 0}
        cout = (cj['mercredis'] * cee_mercredi + cj['vacances'] * cee_vacances) * forfait_cee
        cee_mois[m] = round(cout, 2)
        monthly_totals[m] += cout

    total_simule = sum(monthly_totals[m] for m in range(start_month, 13))
    return {
        'lignes': lignes,
        'ajouts': ajouts_out,
        'cee_mois': cee_mois,
        'monthly_totals': {m: round(v, 2) for m, v in monthly_totals.items()},
        'last_real_month': last_real_month or 0,
        'montant_reel': round(montant_reel or 0, 2),
        'total_simule': round(total_simule, 2),
        'total': round((montant_reel or 0) + total_simule, 2),
        'charges_salaries': calculer_taux(d, lignes, ajouts_out, sum(cee_mois.values())),
    }


def _paie_report_brut(conn, secteur_id, annee, type_budget, brut_compte, total_brut, user_id):
    """Le simulateur reporte le brut de base puis les charges, dans la transaction."""
    total_brut = montant_budget(total_brut)
    data = _compute_budget_previsionnel(conn, type_budget, annee, secteur_id)
    if brut_compte != data['salary_brut_account']:
        raise BudgetRefuse('premier_641_requis')
    conn.execute('''INSERT INTO budget_prev_saisies
        (type_budget, annee, secteur_id, compte_num, valeur_temp, valeur_def, updated_by)
        VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(type_budget, annee, secteur_id, compte_num)
        DO UPDATE SET valeur_temp=excluded.valeur_temp, valeur_def=excluded.valeur_def,
            updated_by=excluded.updated_by, updated_at=CURRENT_TIMESTAMP''',
        (type_budget, annee, secteur_id, brut_compte, total_brut, total_brut, user_id))
    return {brut_compte: total_brut,
            **reporter_automatiques(conn, type_budget, annee, secteur_id, user_id, strict_charges=True)}


@budget_bp.route('/api/budget-previsionnel/paie-context')
@login_required
def api_paie_context():
    """Contexte du simulateur de paie : salariés du secteur + calendrier CEE."""
    if session.get('profil') not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    compte_num = (request.args.get('compte_num') or '').strip()
    type_budget = request.args.get('type_budget', 'initial')
    if not annee or not secteur_id:
        return jsonify({'error': 'Année et secteur requis'}), 400
    conn = get_db()
    try:
        conn.execute('BEGIN')
        annee, secteur_id = contexte_valide(conn, type_budget, annee, secteur_id)
        employes = _paie_employes_secteur(conn, secteur_id, annee)
        mercredis, vacances = _paie_cee_dates(conn, annee)
        if type_budget == 'actualise':
            last_real_month, montant_reel = _paie_reel_641(conn, secteur_id, compte_num, annee)
        else:
            last_real_month, montant_reel = 0, 0.0
        budget = _compute_budget_previsionnel(conn, type_budget, annee, secteur_id)
        return jsonify({
            'employes': employes,
            'mercredis_dates': mercredis,
            'vacances_dates': vacances,
            'last_real_month': last_real_month,
            'montant_reel': montant_reel,
            'defaults': PAIE_DEFAULTS,
            'budget_charges': {
                'brut_base': budget['salary_brut_account'],
                'bruts': [{k: r.get(k) for k in ('compte_num', 'N', 'temp', 'def', 'mode', 'taux')}
                          for r in budget['rows'] if r['compte_num'].startswith('641')],
                'comptes': [r['compte_num'] for r in budget['rows'] if compte_charge(r['compte_num'])],
                'charges_reelles': sum(r['N'] for r in budget['rows'] if compte_charge(r['compte_num'])) if type_budget == 'actualise' else 0,
            },
            'reference_budget': reference_budget(conn, type_budget, annee, secteur_id),
        })
    except BudgetRefuse as exc:
        return jsonify({'error': message_budget(exc.code)}), 409
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/paie-simulation')
@login_required
def api_paie_simulation_get():
    """Récupère la simulation de paie enregistrée (année, secteur, type budget)."""
    if session.get('profil') not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403
    annee = request.args.get('annee', type=int)
    secteur_id = request.args.get('secteur_id', type=int)
    type_budget = request.args.get('type_budget', 'initial')
    if not annee or not secteur_id:
        return jsonify({'error': 'Année et secteur requis'}), 400
    conn = get_db()
    try:
        conn.execute('BEGIN')
        row = conn.execute('''
            SELECT donnees, total, updated_at FROM budget_paie_simulations
            WHERE annee = ? AND secteur_id = ? AND type_budget = ?
        ''', (annee, secteur_id, type_budget)).fetchone()
        if not row:
            return jsonify({'found': False, 'donnees': None})
        try:
            donnees = json.loads(row['donnees']) if row['donnees'] else None
        except (ValueError, TypeError):
            donnees = None
        return jsonify({'found': True, 'donnees': donnees, 'total': row['total'],
                        'reference_budget': reference_budget(conn, type_budget, annee, secteur_id) if type_budget == 'initial' else None,
                        'updated_at': row['updated_at']})
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/paie-simulation/abandonner', methods=['POST'])
@login_required
def api_paie_simulation_abandonner():
    """Abandon explicite de l'initial : conserve saisies, modes et commentaires."""
    data = request.get_json() or {}
    if not isinstance(data, dict) or data.get('type_budget') != 'initial' or data.get('confirmer') is not True:
        return jsonify({'error': 'Confirmez l’abandon de la simulation du budget initial sélectionné.'}), 400
    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        annee, sid = contexte_valide(conn, 'initial', data.get('annee'), data.get('secteur_id'))
        # Ne pas déduire l'abandon du JSON, du total ou de montants vides.
        # Aucun recalcul ni restauration d'anciennes saisies : les valeurs
        # actuelles restent protégées jusqu'à leur modification explicite.
        conn.execute("""DELETE FROM budget_paie_simulations
            WHERE type_budget='initial' AND annee=? AND secteur_id=?""", (annee, sid))
        conn.commit()
        return jsonify({'success': True})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Abandon indisponible. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()


@budget_bp.route('/api/budget-previsionnel/paie-simulation', methods=['POST'])
@login_required
def api_paie_simulation_save():
    """Enregistre la simulation de paie et reporte le brut sur le 641 (+ 63x/64x)."""
    profil = session.get('profil')
    user_id = session.get('user_id')
    if profil not in ['directeur', 'comptable']:
        return jsonify({'error': 'Accès non autorisé'}), 403

    data = request.get_json() or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'Formulaire invalide.'}), 400
    annee = data.get('annee')
    secteur_id = data.get('secteur_id')
    type_budget = data.get('type_budget')
    compte_num = (data.get('compte_num') or '').strip()
    donnees = data.get('donnees') or {}
    if not isinstance(donnees, dict):
        donnees = {}
    if not annee or not secteur_id:
        return jsonify({'error': 'Année et secteur requis'}), 400
    if type_budget not in ('initial', 'actualise'):
        return jsonify({'error': 'Type de budget invalide'}), 400

    conn = get_db()
    try:
        refus = _budget_ecriture(conn, data)
        if refus is not None:
            return refus
        annee, secteur_id = contexte_valide(conn, type_budget, annee, secteur_id)
        employes = _paie_employes_secteur(conn, secteur_id, annee)
        cee_jours = _paie_cee_jours_par_mois(conn, annee, donnees.get('fermetures'))
        if type_budget == 'actualise':
            last_real_month, montant_reel = _paie_reel_641(conn, secteur_id, compte_num, annee)
        else:
            last_real_month, montant_reel = 0, 0.0
        computed = _compute_paie(donnees, employes, cee_jours, last_real_month, montant_reel)
        total = computed['total']

        # Une simulation ne modifie jamais les données de la fiche salarié.
        total = montant_budget(total)
        ancien = simulation_enregistree(conn, type_budget, annee, secteur_id)
        if not compte_num and (taux_actifs(ancien) or taux_actifs(donnees)):
            raise BudgetRefuse('premier_641_requis')
        budget = _compute_budget_previsionnel(conn, type_budget, annee, secteur_id)
        donnees = preparer_transition(conn, donnees, type_budget, annee, secteur_id, user_id,
                                      [r['compte_num'] for r in budget['rows']])

        conn.execute('''
            INSERT INTO budget_paie_simulations
            (annee, secteur_id, type_budget, compte_num, donnees, total, updated_by, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(annee, secteur_id, type_budget) DO UPDATE SET
                compte_num = excluded.compte_num,
                donnees = excluded.donnees,
                total = excluded.total,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (int(annee), int(secteur_id), type_budget, compte_num,
              json.dumps(donnees), total, user_id))

        reports = {}
        if compte_num:
            reports = _paie_report_brut(conn, secteur_id, annee, type_budget,
                                        compte_num, total, user_id)
        conn.commit()
        return jsonify({'success': True, 'total': total, 'computed': computed,
                        'reports': reports})
    except BudgetRefuse as exc:
        conn.rollback()
        return jsonify({'error': message_budget(exc.code)}), 409
    except sqlite3.Error:
        conn.rollback()
        return jsonify({'error': 'Enregistrement indisponible. Rechargez le budget avant de réessayer.'}), 503
    finally:
        conn.close()
