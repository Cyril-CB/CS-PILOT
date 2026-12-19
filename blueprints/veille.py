"""Lecture et réglages de la veille dans le périmètre de la bibliothèque."""
import hashlib
import io
import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for

from assistant_stockage import transaction
from espaces_travail import EspaceErreur, droit_bibliotheque, utilisateur
from identite_centre import texte
from utils import login_required
import veille
from veille_web import url_publique

veille_bp = Blueprint('veille_bp', __name__)


@veille_bp.errorhandler(EspaceErreur)
def erreur(exc):
    return render_template('espaces/erreur.html', erreur=exc.message), exc.statut


@veille_bp.after_request
def prive(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@veille_bp.route('/veille')
@login_required
def index():
    with transaction() as conn:
        user = utilisateur(conn)
        droit_bibliotheque(conn, user)
        gestion = user['profil'] in ('directeur', 'comptable')
        filtre = request.args.get('theme', 'secteur')
        if filtre not in ('secteur', 'tout') and filtre not in veille.THEMES:
            filtre = 'secteur'
        commune = veille.commune_centre(conn)
        local = bool(commune) and request.args.get('local') == '1'
        articles = veille.selection(conn, user, filtre, local)
        total = len(articles)
        pages = max(1, (total + 19) // 20)
        page = min(pages, max(1, request.args.get('page', 1, type=int)))
        articles = articles[(page - 1) * 20:page * 20]
        etat = conn.execute('SELECT * FROM veille_etat').fetchone()
        sources = conn.execute('SELECT * FROM veille_sources ORDER BY nom').fetchall() if gestion else []
    return render_template('veille.html', articles=articles, total=total, page=page, pages=pages,
                           filtre=filtre, themes=veille.THEMES,
                           local=local, commune=commune, gestion=gestion, etat=etat, sources=sources)


def _regler(conn):
    action = request.form.get('action')
    if action == 'options':
        active = request.form.get('active') == '1'
        ia = request.form.get('ia') == '1'
        conn.execute('UPDATE veille_etat SET active=?, ia=?, demande=?', (active, ia, active))
        return 'Veille activée. Collecte programmée dans la minute.' if active else 'Veille suspendue.'
    if action == 'ajouter':
        if conn.execute('SELECT count(*) FROM veille_sources').fetchone()[0] >= 15:
            raise ValueError('Limite de 15 sources atteinte.')
        nom = texte(request.form.get('nom', ''), 80, 'Nom', True)
        commune = texte(request.form.get('commune', ''), 100, 'Commune')
        try:
            url = url_publique(request.form.get('url', '').strip())
        except ValueError:
            raise ValueError('Utilisez une adresse HTTPS publique, sans identifiants ni port.') from None
        try:
            conn.execute('INSERT INTO veille_sources(nom,url,commune) VALUES (?,?,?)', (nom, url, commune))
        except sqlite3.IntegrityError:
            raise ValueError('Cette source existe déjà.') from None
        return 'Source ajoutée. L’import de PDF est désactivé pour cette source.'
    identifiant = request.form.get('id', type=int)
    if not identifiant or not 1 <= identifiant <= 2**63 - 1:
        abort(400)
    if action == 'retirer':
        resultat = conn.execute('DELETE FROM veille_sources WHERE id=?', (identifiant,))
    elif action in ('autoriser', 'bloquer'):
        resultat = conn.execute('UPDATE veille_sources SET confiance=? WHERE id=?',
                                (action == 'autoriser', identifiant))
    else:
        abort(400)
    if not resultat.rowcount:
        abort(404)
    return 'Sources mises à jour. Les publications déjà collectées sont conservées.'


@veille_bp.route('/veille/reglages', methods=['POST'])
@login_required
def reglages():
    with transaction() as conn:
        droit_bibliotheque(conn, utilisateur(conn), True)
        try:
            message = _regler(conn)
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('veille_bp.index'))
        else:
            flash(message, 'success')
    return redirect(url_for('veille_bp.index', _anchor='sources'))


@veille_bp.route('/veille/pdf/<empreinte>')
@login_required
def pdf(empreinte):
    with transaction() as conn:
        droit_bibliotheque(conn, utilisateur(conn))
        doc = conn.execute('SELECT contenu FROM veille_pdf WHERE empreinte=?', (empreinte,)).fetchone()
    if not doc or hashlib.sha256(doc[0]).hexdigest() != empreinte:
        abort(404)
    rep = send_file(io.BytesIO(doc[0]), as_attachment=True,
                    download_name=f'veille-{empreinte[:12]}.pdf', mimetype='application/pdf')
    rep.headers['X-Content-Type-Options'] = 'nosniff'
    return rep
