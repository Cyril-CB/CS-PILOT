"""Pages documentaires et projets partagés, sans droits implicites de gestion."""
from functools import wraps

from flask import (Blueprint, flash, jsonify, make_response, redirect,
                   render_template, request, url_for)
from werkzeug.utils import secure_filename

from assistant_stockage import transaction, acces_autorise
import espaces_travail as espaces
from utils import login_required

espaces_bp = Blueprint('espaces_bp', __name__)


def personnel_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)
    return wrapper


@espaces_bp.errorhandler(espaces.EspaceErreur)
def erreur(exc):
    if request.path.startswith('/api/'):
        return jsonify(error=exc.message), exc.statut
    return render_template('espaces/erreur.html', erreur=exc.message), exc.statut


@espaces_bp.after_request
def prive(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def _formulaire_document():
    data = request.form.to_dict()
    fichier = request.files.get('fichier')
    if fichier and fichier.filename:
        if not fichier.filename.lower().endswith('.md'):
            raise espaces.EspaceErreur('Importez un fichier Markdown .md encodé en UTF-8.')
        contenu = fichier.stream.read(60001)
        if len(contenu) > 60000:
            raise espaces.EspaceErreur('Le fichier Markdown doit peser au maximum 60 Ko.')
        try:
            texte = contenu.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise espaces.EspaceErreur('Ce fichier doit être encodé en UTF-8.') from None
        if data.get('texte', '').strip():
            raise espaces.EspaceErreur('Choisissez le fichier ou le texte, sans remplir les deux.')
        data['texte'] = texte
    return data


@espaces_bp.route('/bibliotheque')
@personnel_required
def bibliotheque():
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        docs = espaces.documents(conn, user)
        pdfs = conn.execute('''SELECT empreinte, titre, source, url, importe FROM veille_pdf
                               ORDER BY importe DESC LIMIT 100''').fetchall()
    return render_template('espaces/bibliotheque.html', documents=docs, pdfs=pdfs,
                           peut_modifier=user['profil'] in ('directeur', 'comptable'))


@espaces_bp.route('/bibliotheque/nouveau', methods=['GET', 'POST'])
@personnel_required
def bibliotheque_nouveau():
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        espaces.droit_bibliotheque(conn, user, True)
        if request.method == 'POST':
            doc_id = espaces.sauver_document(conn, user, _formulaire_document())
            flash('Document ajouté à la bibliothèque.', 'success')
            return redirect(url_for('espaces_bp.bibliotheque_document', doc_id=doc_id))
    return render_template('espaces/document_form.html', document=None)


@espaces_bp.route('/bibliotheque/<uuid:doc_id>')
@personnel_required
def bibliotheque_document(doc_id):
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        doc = espaces.document(conn, user, str(doc_id))
    return render_template('espaces/document.html', document=doc,
                           peut_modifier=user['profil'] in ('directeur', 'comptable'))


@espaces_bp.route('/bibliotheque/<uuid:doc_id>/modifier', methods=['GET', 'POST'])
@personnel_required
def bibliotheque_modifier(doc_id):
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        espaces.droit_bibliotheque(conn, user, True)
        doc = espaces.document(conn, user, str(doc_id))
        if request.method == 'POST':
            espaces.sauver_document(conn, user, _formulaire_document(), str(doc_id), request.form.get('revision'))
            flash('Document actualisé.', 'success')
            return redirect(url_for('espaces_bp.bibliotheque_document', doc_id=doc_id))
    return render_template('espaces/document_form.html', document=doc)


@espaces_bp.route('/bibliotheque/<uuid:doc_id>/markdown')
@personnel_required
def bibliotheque_markdown(doc_id):
    with transaction() as conn:
        doc = espaces.document(conn, espaces.utilisateur(conn), str(doc_id))
    response = make_response(doc['texte'])
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    response.headers['Content-Disposition'] = f'attachment; filename="{secure_filename(doc["titre"]) or "document"}.md"'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@espaces_bp.route('/projets', methods=['GET', 'POST'])
@personnel_required
def projets():
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        if request.method == 'POST':
            projet_id = espaces.sauver_projet(conn, user, request.form, request.form.getlist('participants'))
            flash('Projet créé. Seuls ses participants y ont accès.', 'success')
            return redirect(url_for('espaces_bp.projet_page', projet_id=projet_id))
        liste = espaces.projets(conn, user)
        creation = acces_autorise(conn, user)
        participants = _collaborateurs(conn) if creation else []
    return render_template('espaces/projets.html', projets=liste, creation=creation, collaborateurs=participants)


def _collaborateurs(conn):
    # Annuaire réduit au strict nécessaire pour l'invitation (pas de données RH).
    return conn.execute("SELECT id,nom,prenom FROM users WHERE actif=1 AND profil!='prestataire' ORDER BY nom,prenom").fetchall()


def _choix_references(conn, user):
    docs = espaces.documents(conn, user) if acces_autorise(conn, user) else []
    subventions, benevoles = [], []
    if user['profil'] in ('directeur', 'comptable', 'responsable'):
        if user['profil'] == 'responsable':
            dossiers = conn.execute('''SELECT id FROM subventions WHERE assignee_1_id=? OR assignee_2_id=?
                OR id IN (SELECT subvention_id FROM subventions_sous_elements WHERE assignee_id=?)
                ORDER BY id DESC LIMIT 500''', (user['id'],)*3)
        else:
            dossiers = conn.execute('SELECT id FROM subventions ORDER BY id DESC LIMIT 500')
        for r in dossiers:
            ref = espaces.resoudre_reference(conn, user, {'type':'subvention','cible':str(r['id'])})
            if ref:
                subventions.append({'id':r['id'], **ref})
    from blueprints.benevoles import _acces_repertoire
    acces = _acces_repertoire()
    if acces:
        rows = (conn.execute('SELECT id FROM benevoles WHERE responsable_id=? ORDER BY nom LIMIT 500', (user['id'],))
                if acces == 'rattache' else conn.execute('SELECT id FROM benevoles ORDER BY nom LIMIT 500'))
        for r in rows:
            ref = espaces.resoudre_reference(conn, user, {'type':'benevole','cible':str(r['id'])})
            if ref:
                benevoles.append({'id':r['id'], **ref})
    return {'documents':docs, 'subventions':subventions, 'benevoles':benevoles}


@espaces_bp.route('/projets/<uuid:projet_id>', methods=['GET', 'POST'])
@personnel_required
def projet_page(projet_id):
    projet_id = str(projet_id)
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        p = espaces.projet(conn, user, projet_id)
        if request.method == 'POST':
            action = request.form.get('action')
            if action == 'parametres':
                espaces.sauver_projet(conn, user, request.form, request.form.getlist('participants'),
                                     projet_id, request.form.get('revision'))
            else:
                espaces.contribuer(conn, user, projet_id, request.form.get('revision'), action, request.form)
            flash('Projet actualisé.', 'success')
            return redirect(url_for('espaces_bp.projet_page', projet_id=projet_id))
        membres = espaces.membres(conn, projet_id)
        references = [espaces.resoudre_reference(conn, user, r) for r in p['references']]
        references = [r for r in references if r is not None]
        choix = _choix_references(conn, user)
        collaborateurs = _collaborateurs(conn) if p['proprietaire_id'] == user['id'] else []
        peut_assistant = acces_autorise(conn, user)
    return render_template('espaces/projet.html', projet=p, membres=membres, references=references,
                           choix=choix, collaborateurs=collaborateurs,
                           peut_gerer=p['proprietaire_id'] == user['id'],
                           peut_assistant=peut_assistant)


@espaces_bp.route('/api/assistant/contextes')
@personnel_required
def contextes_disponibles():
    with transaction() as conn:
        user = espaces.utilisateur(conn)
        espaces.droit_bibliotheque(conn, user)
        docs = espaces.documents(conn, user)
        ps = espaces.projets(conn, user)
    return jsonify(documents=[{k:d[k] for k in ('id','titre','categorie','resume','version')} for d in docs],
                   projets=[{k:p[k] for k in ('id','titre','statut')} for p in ps])
