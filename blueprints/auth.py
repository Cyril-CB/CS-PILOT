"""
Blueprint Authentification : login, logout, index, setup initial.
"""
import hashlib
import hmac
import html
import logging
import secrets
from urllib.parse import urlsplit

from flask import Blueprint, current_app, render_template, request, redirect, url_for, session, flash
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from access_log import (
    EVT_CONNEXION_REUSSIE,
    EVT_SESSION_REVOQUEE,
    EVT_ECHEC_CONNEXION,
    EVT_MOT_DE_PASSE_MODIFIE,
    EVT_REINITIALISATION_DEMANDEE,
    enregistrer_acces,
)
from database import get_db
from email_service import envoyer_email, get_base_url, is_email_configured
from extensions import limiter
from utils import validate_password_strength
from sessions_securite import (actualiser_session, charger_compte, verifier_session,
                                session_expiree)

auth = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)
RESET_TOKEN_TTL = 30 * 60


def _has_any_user():
    """Vérifie s'il existe au moins un utilisateur dans la base."""
    conn = get_db()
    try:
        row = conn.execute('SELECT COUNT(*) as nb FROM users').fetchone()
        return row['nb'] > 0
    finally:
        conn.close()


def _verify_password(conn, user, password):
    """Vérifie un mot de passe avec l'algorithme de hachage sécurisé stocké."""
    stored = user['password']
    return check_password_hash(stored, password)


def _populate_session(user):
    """Charge les informations essentielles de l'utilisateur en session."""
    session.clear()
    session['user_id'] = user['id']
    session['session_version'] = user['session_version']
    actualiser_session(user)
    session['espace_bonjour'] = True


def _redirect_after_login(profil):
    """Redirige vers la page d'accueil du profil."""
    if profil == 'prestataire':
        return redirect(url_for('prepa_paie_bp.prepa_paie'))
    return redirect(url_for('dashboard_bp.dashboard'))


def _reset_serializer():
    return URLSafeTimedSerializer(
        current_app.secret_key, salt='cspilot-password-reset-v1',
        signer_kwargs={'digest_method': hashlib.sha256},
    )


def _email_binding(email):
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode()
    return hmac.new(key, ('password-reset-email:' + email).encode(), hashlib.sha256).hexdigest()


def _reset_token(user):
    # Le compteur est modifié par le trigger après un changement du mot de
    # passe ou une désactivation. Un lien ne survit pas à ces opérations.
    return _reset_serializer().dumps({
        'uid': user['id'], 'version': user['session_version'],
        'email': _email_binding(user['email']), 'nonce': secrets.token_urlsafe(24),
    })


def _reset_user(conn, token):
    if not token or len(token) > 2048:
        return None
    try:
        data = _reset_serializer().loads(token, max_age=RESET_TOKEN_TTL)
        user = conn.execute(
            'SELECT id, login, email, password, session_version FROM users '
            'WHERE id = ? AND actif = 1', (data['uid'],),
        ).fetchone()
        if (user and user['email'] and user['session_version'] == data['version']
                and hmac.compare_digest(_email_binding(user['email']), data['email'])):
            return user
    except (BadData, KeyError, TypeError, ValueError):
        pass
    return None


def _reset_base_url():
    # Aucun repli sur Host ou X-Forwarded-Host : ils ne constituent pas une
    # destination de confiance pour un lien porteur d'un jeton secret.
    base = get_base_url()
    if not base:
        return None
    try:
        parsed = urlsplit(base)
        if (parsed.scheme == 'https' and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment
                and not any(c.isspace() or c == '\\' for c in base)):
            return base
    except ValueError:
        pass
    return None


@auth.before_app_request
def actualiser_compte_connecte():
    """La base fait autorité avant les contrôles de rôle de chaque endpoint."""
    if 'user_id' not in session:
        return None
    user_id = session['user_id']
    conn = get_db()
    try:
        valide = verifier_session(conn)
    finally:
        conn.close()
    if not valide:
        enregistrer_acces(EVT_SESSION_REVOQUEE, user_id=user_id)
        return session_expiree()
    return None


@auth.before_app_request
def enforce_password_change():
    """Force le changement du mot de passe initial avant tout autre accès."""
    if 'user_id' not in session or not session.get('force_password_change'):
        return None

    endpoint = request.endpoint or ''
    allowed_endpoints = {
        'auth.changer_mot_de_passe',
        'auth.reinitialiser_mot_de_passe',
        'auth.logout',
        'static',
    }
    if endpoint in allowed_endpoints:
        return None

    if endpoint != 'auth.login':
        flash('Veuillez définir votre mot de passe personnel avant de continuer.', 'warning')
    return redirect(url_for('auth.changer_mot_de_passe'))


@auth.route('/')
def index():
    """Page d'accueil - redirige selon le profil"""
    if not _has_any_user():
        return redirect(url_for('auth.setup'))
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    return _redirect_after_login(session.get('profil'))


@auth.route('/login', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    """Page de connexion"""
    if not _has_any_user():
        return redirect(url_for('auth.setup'))

    if request.method == 'POST':
        login_val = request.form.get('login', '').strip()
        password = request.form.get('password', '')

        if not login_val or not password:
            flash('Identifiants incorrects', 'error')
            return render_template('login.html')

        conn = get_db()
        try:
            user = conn.execute(
                'SELECT id, nom, prenom, profil, password, force_password_change, secteur_id, session_version '
                'FROM users WHERE login = ? AND actif = 1',
                (login_val,)
            ).fetchone()

            password_ok = user is not None and _verify_password(conn, user, password)
            if password_ok:
                conn.commit()
        finally:
            conn.close()

        if password_ok:
            _populate_session(user)
            enregistrer_acces(EVT_CONNEXION_REUSSIE, login_saisi=login_val, user_id=user['id'])
            flash(f'Bienvenue {user["prenom"]} {user["nom"]} !', 'success')
            if user['force_password_change']:
                flash('Votre mot de passe temporaire doit être remplacé avant de continuer.', 'warning')
                return redirect(url_for('auth.changer_mot_de_passe'))
            return _redirect_after_login(user['profil'])

        enregistrer_acces(EVT_ECHEC_CONNEXION, login_saisi=login_val)
        flash('Identifiants incorrects', 'error')

    return render_template('login.html')


@auth.route('/setup', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def setup():
    """Configuration initiale - création du premier compte administrateur."""
    if _has_any_user():
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        nom = request.form.get('nom', '').strip()
        prenom = request.form.get('prenom', '').strip()
        login_val = request.form.get('login', '').strip()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')

        errors = []
        if not nom or not prenom or not login_val:
            errors.append('Tous les champs sont obligatoires')

        if not password:
            errors.append('Le mot de passe est obligatoire')
        else:
            errors.extend(validate_password_strength(password))

        if password != password_confirm:
            errors.append('Les mots de passe ne correspondent pas')

        if errors:
            for err in errors:
                flash(err, 'error')
            return render_template('setup.html')

        conn = get_db()
        try:
            row = conn.execute('SELECT COUNT(*) as nb FROM users').fetchone()
            if row['nb'] > 0:
                flash('Un compte existe déjà. Veuillez vous connecter.', 'warning')
                return redirect(url_for('auth.login'))

            password_hash = generate_password_hash(password)
            conn.execute('''
                INSERT INTO users (nom, prenom, login, password, profil)
                VALUES (?, ?, ?, ?, ?)
            ''', (nom, prenom, login_val, password_hash, 'directeur'))
            conn.commit()
        finally:
            conn.close()

        flash('Compte administrateur créé avec succès. Vous pouvez maintenant vous connecter.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('setup.html')


@auth.route('/changer_mot_de_passe', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def changer_mot_de_passe():
    """Permet à l'utilisateur connecté de définir son mot de passe personnel."""
    if 'user_id' not in session:
        flash('Veuillez vous connecter', 'warning')
        return redirect(url_for('auth.login'))

    conn = get_db()
    try:
        if request.method == 'POST':
            conn.execute('BEGIN IMMEDIATE')
            if not verifier_session(conn):
                return session_expiree()
        user = conn.execute(
            'SELECT id, nom, prenom, profil, password, force_password_change, login '
            'FROM users WHERE id = ? AND actif = 1',
            (session['user_id'],)
        ).fetchone()
        if not user:
            session.clear()
            flash('Votre session a expiré. Veuillez vous reconnecter.', 'warning')
            return redirect(url_for('auth.login'))

        if request.method == 'POST':
            current_password = request.form.get('current_password', '')
            new_password = request.form.get('new_password', '')
            password_confirm = request.form.get('password_confirm', '')

            errors = []
            if not _verify_password(conn, user, current_password):
                errors.append('Le mot de passe actuel est incorrect')

            errors.extend(validate_password_strength(new_password))

            if new_password != password_confirm:
                errors.append('Les mots de passe ne correspondent pas')

            if current_password and current_password == new_password:
                errors.append("Le nouveau mot de passe doit être différent de l'actuel")

            if errors:
                for err in errors:
                    flash(err, 'error')
                return render_template('changer_mot_de_passe.html', force_change=bool(user['force_password_change']))

            conn.execute(
                'UPDATE users SET password = ?, force_password_change = 0 WHERE id = ?',
                (generate_password_hash(new_password), user['id'])
            )
            compte_actualise = charger_compte(conn, user['id'])
            conn.commit()
            # Seule la session qui vient de prouver l'ancien mot de passe
            # reçoit la nouvelle version ; les autres doivent se reconnecter.
            _populate_session(compte_actualise)
            enregistrer_acces(
                EVT_MOT_DE_PASSE_MODIFIE,
                login_saisi=user['login'],
                user_id=user['id'],
            )
            flash('Votre mot de passe a été mis à jour.', 'success')
            return _redirect_after_login(user['profil'])
    finally:
        conn.close()

    return render_template('changer_mot_de_passe.html', force_change=bool(user['force_password_change']))


@auth.route('/mot-de-passe-oublie', methods=['GET', 'POST'])
@limiter.limit("3 per hour", methods=["POST"])
def mot_de_passe_oublie():
    """Envoie un lien de récupération sans modifier le compte ni ses sessions."""
    if not _has_any_user():
        return redirect(url_for('auth.setup'))

    if request.method == 'POST':
        login_val = request.form.get('login', '').strip()
        if not login_val:
            flash('Veuillez saisir votre identifiant.', 'error')
            return render_template('forgot_password.html')

        base = _reset_base_url()
        if not is_email_configured() or base is None:
            flash("La récupération par email n'est pas disponible. Contactez la direction.", 'error')
            return render_template('forgot_password.html')

        conn = get_db()
        try:
            user = conn.execute(
                'SELECT id, login, prenom, email, session_version FROM users '
                'WHERE login = ? AND actif = 1', (login_val,),
            ).fetchone()
        finally:
            conn.close()

        if user and user['email']:
            token = _reset_token(user)
            lien = html.escape(base + url_for('auth.reinitialiser_mot_de_passe', token=token), quote=True)
            contenu = f"""
            <h3 style="color:#667eea;margin:0 0 12px;font-size:16px;">Réinitialisation de votre mot de passe</h3>
            <p>Pour définir un nouveau mot de passe, ouvrez ce lien valable 30 minutes :</p>
            <p><a href="{lien}">Définir un nouveau mot de passe</a></p>
            <p>Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.
            Votre mot de passe actuel reste valide tant que vous n'avez pas confirmé le changement.</p>
            """
            ok, _ = envoyer_email(user['email'], 'Réinitialisation de votre mot de passe',
                                 contenu, user['prenom'])
            if ok:
                enregistrer_acces(EVT_REINITIALISATION_DEMANDEE, login_saisi=user['login'],
                                 user_id=user['id'])
            else:
                # Ne pas journaliser un détail SMTP susceptible de contenir le lien.
                logger.warning("Échec d'envoi d'un lien de récupération")

        # Même réponse pour un compte inexistant, sans email ou en échec SMTP.
        flash("Si un compte actif avec une adresse email existe pour cet identifiant, "
              "un lien de réinitialisation vous sera envoyé.", 'info')
        return redirect(url_for('auth.login'))

    return render_template('forgot_password.html')


@auth.route('/reinitialiser-mot-de-passe', methods=['GET', 'POST'])
@limiter.limit("5 per minute", methods=["POST"])
def reinitialiser_mot_de_passe():
    """Le GET n'utilise pas le lien ; seul un POST CSRF valide change le mot de passe."""
    token = request.form.get('token', '') if request.method == 'POST' else request.args.get('token', '')
    conn = get_db()
    try:
        # Deux confirmations concurrentes ne peuvent pas consommer le même
        # compteur de version. Le recontrôle est effectué sous verrou SQLite.
        if request.method == 'POST':
            conn.execute('BEGIN IMMEDIATE')
        user = _reset_user(conn, token)
        if user is None:
            return render_template('reset_password.html', token=None), 400

        if request.method == 'POST':
            new_password = request.form.get('new_password', '')
            errors = validate_password_strength(new_password)
            if new_password != request.form.get('password_confirm', ''):
                errors.append('Les mots de passe ne correspondent pas')
            if not errors and check_password_hash(user['password'], new_password):
                errors.append("Le nouveau mot de passe doit être différent de l'actuel")
            if errors:
                for err in errors:
                    flash(err, 'error')
                return render_template('reset_password.html', token=token), 400

            conn.execute('UPDATE users SET password = ?, force_password_change = 0 WHERE id = ?',
                         (generate_password_hash(new_password), user['id']))
            conn.commit()
            # Le trigger révoque toutes les sessions et tous les autres liens
            # signés pour l'ancienne version. Aucune connexion automatique.
            session.clear()
            enregistrer_acces(EVT_MOT_DE_PASSE_MODIFIE, login_saisi=user['login'],
                             user_id=user['id'])
            flash('Votre mot de passe a été modifié. Vous pouvez vous reconnecter.', 'success')
            return redirect(url_for('auth.login'))
        return render_template('reset_password.html', token=token)
    finally:
        conn.close()


@auth.route('/logout')
def logout():
    """Déconnexion"""
    session.clear()
    flash('Vous êtes déconnecté', 'info')
    return redirect(url_for('auth.login'))
