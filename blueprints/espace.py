"""Accueil vivant expérimental ; modules complets conservés dans leur circuit."""
from functools import wraps

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from assistant_stockage import transaction, encoder
from assistant_fournisseurs import contexte_modeles
import espace_vivant as espace
from espaces_travail import EspaceErreur, utilisateur
from interface_flux import carte_pour_utilisateur
from utils import aujourd_hui, login_required, NOMS_MOIS

espace_bp = Blueprint('espace_bp', __name__)


def espace_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if not espace.active():
            if request.path.startswith('/api/'):
                return jsonify(error='Le nouvel espace est désactivé ou inaccessible.'), 403
            return redirect(url_for('dashboard_bp.dashboard'))
        return fn(*args, **kwargs)
    return wrapper


@espace_bp.errorhandler(EspaceErreur)
def erreur(exc):
    return jsonify(error=exc.message), exc.statut


@espace_bp.after_request
def prive(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def _etat(conn, user):
    jour = aujourd_hui()
    carte = carte_pour_utilisateur(user['profil'], user['id'])
    prefs, row = espace.preferences(conn, user['id'])
    pool = espace.briques(conn, user, carte, jour)
    autorises = espace.pages_carte(carte)
    prefs['favoris'] = [e for e in prefs['favoris'] if e in autorises]
    prefs['masques'] = [e for e in prefs['masques'] if e in autorises]
    disponibles = {b['id'] for b in pool}
    prefs['briques'] = [e for e in prefs['briques'] if e in disponibles]
    team = next(b['equipe'] for b in pool if b['id'] == 'equipe')
    return {'menu':espace.menu(conn, user, carte, prefs, jour), 'preferences':prefs,
            'briques':pool, 'equipe':team, 'equipe_a_voir':not row or row['jour_equipe'] != jour.isoformat(),
            'temporalite':espace.temporalite(jour), 'date':jour.isoformat()}


@espace_bp.route('/espace')
@espace_required
def accueil():
    from fiches_echeance import rappel_accueil
    rappel_fiche, redirection = rappel_accueil()
    if redirection is not None:
        return redirection

    from rappels_fin_cdd import cartes as cartes_fin_cdd
    with transaction() as conn:
        user = utilisateur(conn)
        if user['profil'] in ('directeur', 'comptable'):
            # Même clôture administrative que l'accueil remplacé, sans nouvelle
            # règle RH et sans déplacement du circuit de validation.
            from fiches_absences import cloturer_mois_absences_completes
            today = aujourd_hui()
            cloturer_mois_absences_completes(conn, today.month-1 or 12,
                today.year if today.month > 1 else today.year-1, aujourdhui=today)
        etat = _etat(conn, user)
        rappels_cdd = cartes_fin_cdd(conn, user['profil'], user['id'], aujourd_hui())
    jour = aujourd_hui()
    date_texte = f"{jour.day} {NOMS_MOIS[jour.month].lower()} {jour.year}"
    return render_template('espace/accueil.html', etat=etat,
                           rappel_fiche=rappel_fiche, rappels_cdd=rappels_cdd,
                           bonjour=session.pop('espace_bonjour', False), date_texte=date_texte,
                           **contexte_modeles())


@espace_bp.route('/api/espace/etat')
@espace_required
def etat():
    with transaction() as conn:
        return jsonify(_etat(conn, utilisateur(conn)))


@espace_bp.route('/api/espace/preferences', methods=['POST'])
@espace_required
def preferences():
    with transaction() as conn:
        user = utilisateur(conn)
        carte = carte_pour_utilisateur(user['profil'], user['id'])
        espace.sauver_preferences(conn, user['id'], request.get_json(silent=True), espace.pages_carte(carte))
    return jsonify(ok=True)


@espace_bp.route('/api/espace/visite', methods=['POST'])
@espace_required
def visite():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'endpoint'}:
        raise EspaceErreur('Visite invalide.')
    with transaction() as conn:
        user = utilisateur(conn)
        carte = carte_pour_utilisateur(user['profil'], user['id'])
        espace.noter_visite(conn, user['id'], data['endpoint'], espace.pages_carte(carte))
    return jsonify(ok=True)


@espace_bp.route('/api/espace/equipe-vue', methods=['POST'])
@espace_required
def equipe_vue():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'jour'} or data['jour'] != aujourd_hui().isoformat():
        raise EspaceErreur('La journée a changé. Actualisez votre accueil.', 409)
    with transaction() as conn:
        uid = utilisateur(conn)['id']
        prefs, _ = espace.preferences(conn, uid)
        conn.execute('''INSERT INTO espace_preferences(user_id,contenu,jour_equipe) VALUES(?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET jour_equipe=excluded.jour_equipe''',
            (uid, encoder(prefs), data['jour']))
    return jsonify(ok=True)


@espace_bp.route('/espace/equipe')
@espace_required
def equipe():
    with transaction() as conn:
        team = espace.equipe_du_jour(conn, utilisateur(conn), aujourd_hui())
    return render_template('espace/equipe.html', equipe=team)


@espace_bp.route('/espace/priorites')
@espace_required
def priorites():
    from blueprints.accueil import _fil_du_profil
    with transaction() as conn:
        user = utilisateur(conn)
        actions = _fil_du_profil(conn, user['profil'], user['id'], user['secteur_id'])
    return render_template('espace/priorites.html', actions=actions)
