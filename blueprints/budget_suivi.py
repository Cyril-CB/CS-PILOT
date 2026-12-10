"""Parcours du gel annuel, des ajustements et des arrêtés budgétaires."""
import io
import json
import sqlite3
import uuid
from datetime import date, datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session, url_for, Response
from werkzeug.utils import secure_filename
from database import get_db
from utils import NOMS_MOIS, login_required
from sessions_securite import verifier_action
from budget_initial import InitialRefuse
from budget_calculs import BudgetRefuse
from budget_suivi import (SuiviRefuse, ajuster, changer_reference, comptes_factures, derniers,
                         encoder, figer, historiques, pdf_suivi, reference_suivi,
                         suivi, verifier_initial)
from budget_suivi_mensuel import (configurer_factures, confirmer_arrete, dernier_arrete,
                                  montant_arrete, preparer_arrete, projection_restante,
                                  signaux_factures, ventilations)
from budget_suivi_sources import CHAMPS_PSU, contextes_ps, enregistrer_reel_ps

budget_suivi_bp = Blueprint('budget_suivi_bp', __name__)
MAX_JUSTIFICATIF = 5 * 1024 * 1024


def _ajouter_justificatif(conn, fichier):
    if not fichier or not fichier.filename:
        return None
    nom = secure_filename(fichier.filename)[:240]
    contenu = fichier.stream.read(MAX_JUSTIFICATIF + 1)
    if len(contenu) > MAX_JUSTIFICATIF:
        raise SuiviRefuse('Le justificatif doit faire au maximum 5 Mo.')
    if not fichier.filename.lower().endswith('.pdf') or not contenu.startswith(b'%PDF-'):
        raise SuiviRefuse('Sélectionnez un justificatif PDF.')
    if not nom.lower().endswith('.pdf'):
        nom = 'justificatif.pdf'
    ident = str(uuid.uuid4())
    conn.execute('INSERT INTO budget_suivi_justificatifs (id,nom,pdf) VALUES (?,?,?)',
                 (ident, nom, contenu))
    return ident


def _annee():
    raw = request.values.get('annee', str(date.today().year))
    if not raw.isdigit() or not 1900 <= int(raw) <= 2200:
        abort(400)
    return int(raw)


def _gestion():
    return session.get('profil') in ('directeur', 'comptable')


def _perimetre(conn):
    if not _gestion() and session.get('profil') != 'responsable':
        abort(403)
    sid = request.values.get('secteur_id') or None
    if sid is not None and (not sid.isdigit() or len(sid) > 18):
        abort(400)
    if session.get('profil') == 'responsable':
        user = conn.execute('SELECT secteur_id FROM users WHERE id=?', (session['user_id'],)).fetchone()
        if not user or not user['secteur_id'] or (sid is not None and int(sid) != user['secteur_id']):
            abort(403)
        sid = str(user['secteur_id'])
    return sid


def _versions(conn, annee):
    return [dict(r) for r in conn.execute('SELECT id,version,motif,date,auteur FROM budget_gels WHERE annee=? ORDER BY version DESC', (annee,))]


@budget_suivi_bp.route('/budget/gel', methods=['GET', 'POST'])
@login_required
def gel():
    if not _gestion():
        abort(403)
    if request.args.get('type_budget', 'initial') != 'initial' or request.form.get('type_budget', 'initial') != 'initial':
        abort(400, description='Seul le budget initial peut être figé.')
    annee = _annee()
    conn = get_db()
    try:
        conn.execute('BEGIN IMMEDIATE' if request.method == 'POST' else 'BEGIN')
        if request.method == 'POST':
            refus = verifier_action(conn)
            if refus is not None:
                return refus
            if not _gestion():
                abort(403)
            figer(conn, annee, request.form.get('empreinte'), session['user_id'],
                  request.form.get('motif', ''), request.form.get('confirme') == 'oui')
            conn.commit()
            flash('Version figée. Une correction ne remplace pas la référence du suivi : ce choix reste explicite.', 'success')
            return redirect(url_for('.direct', annee=annee))
        archive = None
        if request.args.get('version'):
            archive = conn.execute('SELECT * FROM budget_gels WHERE id=? AND annee=?',
                                   (request.args['version'], annee)).fetchone()
            if archive is None:
                abort(404)
        controle = json.loads(archive['donnees']) if archive else verifier_initial(conn, annee)
        return render_template('budget_gel.html', annee=annee, controle=controle,
                               archive=archive, versions=_versions(conn, annee))
    except (SuiviRefuse, InitialRefuse, BudgetRefuse) as exc:
        conn.rollback()
        message = str(exc) if isinstance(exc, SuiviRefuse) else 'Construction à vérifier dans l’initial détaillé.'
        flash(message, 'error')
        return render_template('budget_gel.html', annee=annee, controle=None, versions=_versions(conn, annee)), 409
    except sqlite3.Error:
        conn.rollback()
        flash('Gel indisponible. Rechargez avant de réessayer.', 'error')
        return render_template('budget_gel.html', annee=annee, controle=None, versions=[]), 503
    finally:
        conn.close()


@budget_suivi_bp.route('/budget/suivi', methods=['GET', 'POST'])
@login_required
def direct():
    annee = _annee()
    conn = get_db()
    status, erreur = 200, None
    try:
        conn.execute('BEGIN IMMEDIATE' if request.method == 'POST' else 'BEGIN')
        sid = _perimetre(conn)
        if request.method == 'POST':
            if not _gestion():
                abort(403)
            refus = verifier_action(conn)
            if refus is not None:
                return refus
            if not _gestion():
                abort(403)
            try:
                revision = request.form.get('revision', '')
                revision = int(revision) if revision.isdigit() and len(revision) < 15 else None
                action = request.form.get('action')
                if action == 'ajuster':
                    ajuster(conn, annee, revision, session['user_id'], request.form.to_dict(),
                            ident=request.form.get('element_id') or None,
                            justificatif_id=_ajouter_justificatif(conn, request.files.get('pdf_justificatif')))
                elif action == 'annuler':
                    ajuster(conn, annee, revision, session['user_id'], {},
                            ident=request.form.get('element_id'), annuler=True)
                elif action == 'reference':
                    changer_reference(conn, annee, revision, request.form.get('gel_id'),
                                      session['user_id'], request.form.get('motif', ''))
                elif action == 'instantane':
                    data = suivi(conn, annee, sid)
                    if revision != data['revision']:
                        raise SuiviRefuse('Page périmée : rechargez avant de créer l’instantané.')
                    # BEGIN IMMEDIATE couvre recherche et insertion : deux requêtes
                    # concurrentes ne peuvent pas archiver le même état. IS traite
                    # aussi le périmètre consolidé (secteur_id NULL).
                    archive = conn.execute('''SELECT id FROM budget_instantanes
                        WHERE annee=? AND gel_id=? AND revision=? AND secteur_id IS ?
                        LIMIT 1''', (annee, data['gel_id'], revision, sid)).fetchone()
                    if archive is None:
                        data['instantane_date'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
                        ident = str(uuid.uuid4())
                        conn.execute('''INSERT INTO budget_instantanes
                            (id,annee,secteur_id,gel_id,revision,donnees,pdf_synthese,pdf_detail,auteur,date)
                            VALUES (?,?,?,?,?,?,?,?,?,?)''', (ident, annee, sid, data['gel_id'], revision,
                            encoder(data), pdf_suivi(data), pdf_suivi(data, True), session['user_id'], data['instantane_date']))
                else:
                    raise SuiviRefuse('Action inconnue.')
                conn.commit()
                flash('Enregistrement effectué.', 'success')
                return redirect(url_for('.direct', annee=annee, secteur_id=sid))
            except SuiviRefuse as exc:
                conn.rollback()
                conn.execute('BEGIN')
                erreur, status = str(exc), 409
        try:
            data = suivi(conn, annee, sid, confidentiel=_gestion())
        except SuiviRefuse as exc:
            data, erreur = None, str(exc)
        versions = _versions(conn, annee) if _gestion() else []
        # PDF archivés complets réservés à direction/comptabilité. Les responsables
        # consultent le suivi sectoriel expurgé, jamais une archive nominative.
        archives = [dict(r) for r in conn.execute('SELECT id,date,secteur_id,revision FROM budget_instantanes WHERE annee=? ORDER BY date DESC,id', (annee,))] if _gestion() else []
        comptes = [r['compte_num'] for r in conn.execute("SELECT compte_num FROM plan_comptable_general WHERE compte_num LIKE '6%' OR compte_num LIKE '7%' ORDER BY compte_num")] if _gestion() else []
        return render_template('budget_suivi.html', annee=annee, data=data, erreur=erreur,
                               gestion=_gestion(), versions=versions, archives=archives, comptes=comptes), status
    except sqlite3.Error:
        conn.rollback()
        return 'Enregistrement indisponible. Rechargez avant de réessayer.', 503
    finally:
        conn.close()


@budget_suivi_bp.route('/budget/suivi/mensuel', methods=['GET', 'POST'])
@login_required
def mensuel():
    annee = _annee()
    conn = get_db()
    erreur, status = None, 200
    try:
        conn.execute('BEGIN IMMEDIATE' if request.method == 'POST' else 'BEGIN')
        sid = _perimetre(conn)
        if request.method == 'POST':
            if not _gestion():
                abort(403)
            refus = verifier_action(conn)
            if refus is not None:
                return refus
            if not _gestion():
                abort(403)
            try:
                ref = reference_suivi(conn, annee)
                revision = request.form.get('revision', type=int)
                action = request.form.get('action')
                if action == 'comptes':
                    configurer_factures(conn, ref, revision, sid, request.form.getlist('compte_suivi'),
                                        session['user_id'])
                    flash('Comptes suivis enregistrés.', 'success')
                elif action == 'arrete' and sid is None:
                    confirmer_arrete(conn, ref, revision, request.form.get('mois', type=int),
                                     request.form.get('empreinte'), request.form, session['user_id'])
                    flash('Arrêté mensuel confirmé.', 'success')
                else:
                    raise SuiviRefuse('Confirmez l’arrêté depuis la vue de tous les secteurs.')
                conn.commit()
                return redirect(url_for('.mensuel', annee=annee, secteur_id=sid))
            except SuiviRefuse as exc:
                conn.rollback()
                conn.execute('BEGIN')
                erreur, status = str(exc), 409

        data, config, apercu = None, [], None
        revision_arrete = request.args.get('arrete', type=int)
        evenements = historiques(conn, annee)
        arretes = [e for e in reversed(evenements) if e['donnees']['operation'] == 'arrete']
        try:
            data = suivi(conn, annee, sid, confidentiel=_gestion(), revision_arrete=revision_arrete)
        except SuiviRefuse as exc:
            erreur = str(exc)
        if data and _gestion() and revision_arrete is None:
            ref = reference_suivi(conn, annee)
            arrete = dernier_arrete(evenements)
            actifs = comptes_factures(evenements)
            repartitions = ventilations(json.loads(ref['donnees']))
            mois_clos = arrete['mois'] if arrete else 0
            visibles = {l['id'] for l in data['lignes']}
            signaux = signaux_factures(conn, ref, actifs & visibles, mois_clos)
            config = [{**l, 'actif': l['id'] in actifs, 'signal': signaux.get(l['id'])}
                      for l in data['lignes'] if l['id'] in repartitions]
            numero = (request.args.get('mois_a_preparer', type=int)
                      or request.form.get('mois', type=int))
            if numero and sid is None:
                try:
                    if numero < mois_clos:
                        raise SuiviRefuse('Choisissez le mois déjà arrêté ou un mois suivant.')
                    apercu = preparer_arrete(conn, ref, numero)
                    for l in config:
                        l['reste_initial'] = sum(repartitions[l['id']][numero:])
                        l['reel'] = montant_arrete(apercu, l['id'], l['secteur_id'], l['compte'])
                        ancien = next((d for d in data['details'] if d['initial_id'] == l['id']
                                       and d['source_type'] == 'facture' and not d['annule']), None)
                        l['reste_projete'] = sum(projection_restante(
                            repartitions[l['id']], ancien, ref['id'], numero))
                        l['explication'] = ancien['note'] if ancien and l['reste_projete'] != l['reste_initial'] else ''
                except SuiviRefuse as exc:
                    erreur = str(exc)
        return render_template('budget_suivi_mensuel.html', annee=annee, data=data, erreur=erreur,
                               gestion=_gestion(), mois_noms=NOMS_MOIS, config=config, apercu=apercu,
                               arretes=arretes, revision_arrete=revision_arrete), status
    except sqlite3.Error:
        conn.rollback()
        return 'L’arrêté budgétaire est indisponible. Rechargez la page.', 503
    finally:
        conn.close()


@budget_suivi_bp.route('/budget/suivi/creches', methods=['GET', 'POST'])
@login_required
def creches():
    if not _gestion():
        abort(403)
    annee = _annee()
    conn = get_db()
    erreur, status = None, 200
    try:
        conn.execute('BEGIN IMMEDIATE' if request.method == 'POST' else 'BEGIN')
        sid = _perimetre(conn)
        ref, contextes = None, {}
        try:
            ref = reference_suivi(conn, annee)
            contextes = {ident: c for ident, c in contextes_ps(json.loads(ref['donnees'])).items()
                         if sid is None or c['ligne']['secteur_id'] == sid}
        except SuiviRefuse as exc:
            erreur = str(exc)
        ident = request.values.get('compte_ps', '') or next(iter(contextes), '')
        if request.method == 'POST':
            refus = verifier_action(conn)
            if refus is not None:
                return refus
            if not _gestion():
                abort(403)
            try:
                if ident not in contextes:
                    raise SuiviRefuse('Choisissez un compte PSU rattaché à ce secteur et à cet exercice.')
                enregistrer_reel_ps(conn, ref, request.form.get('revision', type=int), ident,
                                     request.form, session['user_id'])
                conn.commit()
                flash('Projection PSU du suivi mise à jour.', 'success')
                return redirect(url_for('.creches', annee=annee, secteur_id=sid, compte_ps=ident))
            except SuiviRefuse as exc:
                conn.rollback()
                conn.execute('BEGIN')
                erreur, status = str(exc), 409
        precedent = next((e['donnees'] for e in derniers(historiques(conn, annee)).values()
                          if e['donnees']['source_type'] == 'ps' and e['donnees']['source_id'] == ident
                          and not e['donnees']['annule']), None)
        return render_template('budget_suivi_creches.html', ref=ref, annee=annee, secteur_id=sid,
                               contextes=contextes, compte_ps=ident, contexte=contextes.get(ident),
                               precedent=precedent, erreur=erreur, mois_noms=NOMS_MOIS, champs=CHAMPS_PSU), status
    except sqlite3.Error:
        conn.rollback()
        return 'Le suivi PSU est indisponible. Rechargez la page.', 503
    finally:
        conn.close()


@budget_suivi_bp.route('/budget/justificatifs/<uuid:ident>')
@login_required
def justificatif(ident):
    if not _gestion():
        abort(403)
    conn = get_db()
    try:
        row = conn.execute('SELECT nom,pdf FROM budget_suivi_justificatifs WHERE id=?', (str(ident),)).fetchone()
        if row is None:
            abort(404)
        reponse = send_file(io.BytesIO(row['pdf']), mimetype='application/pdf',
                            as_attachment=True, download_name=row['nom'])
        reponse.headers['Cache-Control'] = 'private, no-store'
        return reponse
    finally:
        conn.close()


@budget_suivi_bp.route('/budget/instantanes/<ident>/<mode>.pdf')
@login_required
def pdf(ident, mode):
    if not _gestion():
        abort(403)
    if mode not in ('synthese', 'detail'):
        abort(404)
    conn = get_db()
    try:
        row = conn.execute('SELECT * FROM budget_instantanes WHERE id=?', (ident,)).fetchone()
        if not row:
            abort(404)
        # La colonne provient de la liste fermée ci-dessus, jamais de SQL dynamique.
        return Response(row['pdf_' + mode], mimetype='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="budget-{row["annee"]}-{mode}.pdf"',
            'Cache-Control': 'private, no-store'})
    finally:
        conn.close()
