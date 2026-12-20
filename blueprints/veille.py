"""Lecture et réglages de la veille dans le périmètre de la bibliothèque."""
import hashlib
import io
import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for

from assistant_stockage import transaction
from espaces_travail import EspaceErreur, droit_bibliotheque, utilisateur
from identite_centre import texte
from utils import aujourd_hui, login_required, maintenant
import radar
import radar_ia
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
        analyse = conn.execute('SELECT * FROM radar_ia').fetchone() if gestion else None
    return render_template('veille.html', articles=articles, total=total, page=page, pages=pages,
                           filtre=filtre, themes=veille.THEMES,
                           local=local, commune=commune, gestion=gestion, etat=etat, sources=sources,
                           analyse=analyse, maintenant=maintenant(), prochaine=radar_ia.prochaine(analyse) if gestion else None)


def _regler(conn):
    action = request.form.get('action')
    if action == 'options':
        active = request.form.get('active') == '1'
        ia = request.form.get('ia') == '1'
        conn.execute('UPDATE radar_ia SET active=?', (request.form.get('ia_radar') == '1',))
        if active:
            radar.installer_sources(conn)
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
            raise ValueError('Utilisez une adresse HTTPS publique, sans identifiants ni port. Les portails de connexion sont exclus.') from None
        try:
            conn.execute('INSERT INTO veille_sources(nom,url,commune) VALUES (?,?,?)', (nom, url, commune))
        except sqlite3.IntegrityError:
            raise ValueError('Cette source existe déjà.') from None
        return 'Source ajoutée. L’import de PDF est désactivé pour cette source.'
    identifiant = request.form.get('id', type=int)
    if not identifiant or not 1 <= identifiant <= 2**63 - 1:
        abort(400)
    if action == 'retirer':
        conn.execute('DELETE FROM radar_appels WHERE source_id=?', (identifiant,))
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


@veille_bp.route('/veille/publications/<int:article_id>/retirer', methods=['POST'])
@login_required
def retirer_article(article_id):
    with transaction() as conn:
        droit_bibliotheque(conn, utilisateur(conn), True)
        if not 1 <= article_id <= 2**63 - 1:
            abort(404)
        resultat = conn.execute('UPDATE veille_articles SET retire=1 WHERE id=?', (article_id,))
        if not resultat.rowcount:
            abort(404)
    flash('Publication retirée de la veille.', 'success')
    filtre = request.args.get('theme', 'secteur')
    if filtre not in ('secteur', 'tout') and filtre not in veille.THEMES:
        filtre = 'secteur'
    return redirect(url_for('veille_bp.index', theme=filtre,
                            local=int(request.args.get('local') == '1'),
                            page=request.args.get('page', 1, type=int)))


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


@veille_bp.route('/veille/financements')
@login_required
def financements():
    jour = aujourd_hui()
    with transaction() as conn:
        user = utilisateur(conn)
        droit_bibliotheque(conn, user)
        gestion = user['profil'] in ('directeur', 'comptable')
        etat = conn.execute('SELECT * FROM veille_etat').fetchone()
        appels = radar.selection(conn, user, jour)
        types = conn.execute('SELECT id,nom FROM subventions_types ORDER BY ordre').fetchall() if gestion else []
    filtres = {'tous': 'Tous', 'suivis': 'Liés à mes dossiers', 'ouverts': 'Échéances à venir',
               'avenir': 'Ouvertures futures', 'inconnu': 'À vérifier', 'clos': 'Clôturés'}
    filtre = request.args.get('filtre', 'tous')
    if filtre == 'suivis':
        appels = [a for a in appels if a['similaires'] or a['dossier']]
    elif filtre == 'ouverts':
        appels = [a for a in appels if a['etat'] in ('ouvert', 'proche', 'urgent')]
    elif filtre in ('avenir', 'inconnu', 'clos'):
        appels = [a for a in appels if a['etat'] == filtre]
    else:
        filtre = 'tous'
    return render_template('radar.html', appels=appels, etat=etat, filtres=filtres,
                           filtre=filtre, gestion=gestion, types=types, annee=jour.year)


@veille_bp.route('/veille/financements/<int:appel_id>/dossier', methods=['POST'])
@login_required
def dossier(appel_id):
    from blueprints.subventions import creer_dossier, STATUT_DEFAUT

    jour = aujourd_hui()
    with transaction() as conn:
        user = utilisateur(conn)
        droit_bibliotheque(conn, user, True)
        appel = next((a for a in radar.selection(conn, user, jour) if a['id'] == appel_id), None)
        if not appel:
            abort(404)
        if appel['dossier'] or appel['etat'] == 'clos' or request.form.get('version') != appel['modification']:
            flash('Appel modifié, clôturé ou déjà relié. Vérifiez le radar.', 'error')
            return redirect(url_for('veille_bp.financements'))
        if request.form.get('existant'):
            dossier = next((d for d in appel['similaires'] if str(d['id']) == request.form['existant']), None)
            if not dossier:
                abort(400)
            sub_id, annee = dossier['id'], dossier['annee_action']
        else:
            annee = request.form.get('annee', '')
            type_id = request.form.get('type_id') or None
            try:
                nom = texte(request.form.get('nom', ''), 220, 'Nom de la subvention', True)
            except ValueError as exc:
                flash(str(exc), 'error')
                return redirect(url_for('veille_bp.financements'))
            if annee not in {str(jour.year + i) for i in range(3)}:
                abort(400)
            if type_id and not conn.execute('SELECT 1 FROM subventions_types WHERE id=?', (type_id,)).fetchone():
                abort(400)
            sub_id = creer_dossier(conn, nom, STATUT_DEFAUT, annee, type_id)
        conn.execute('UPDATE radar_appels SET subvention_id=? WHERE id=?', (sub_id, appel_id))
    flash('Appel relié au dossier. Vérifiez les échéances auprès du financeur.', 'success')
    return redirect(url_for('subventions_bp.gestion_subventions', annee=annee, _anchor=f'dossier-{sub_id}'))
