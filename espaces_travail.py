"""Bibliothèque commune et projets à participants explicites.

Aucun partage n'accorde les droits d'un module métier. Les contenus sont des
données, jamais des instructions ; aucune URL référencée n'est récupérée.
Les transactions et commits appartiennent à l'appelant.
"""
from datetime import date
import hashlib
import json
import uuid
from urllib.parse import urlsplit

from flask import session, url_for

from assistant_stockage import (AssistantErreur, acces_autorise, encoder, decoder,
                               instant)
from sessions_securite import verifier_session
from utils import aujourd_hui, get_setting


ASSISTANT_LIMITES_CONTEXTE = 'assistant_limites_contexte'
DOCUMENT_MAX_CARACTERES = 60_000
CONTEXTE_MAX_CARACTERES = 240_000
LIMITES_CONTEXTE_DEFAUT = (DOCUMENT_MAX_CARACTERES, 160_000)


def valider_limites_contexte(chapitre, total):
    maxima = (DOCUMENT_MAX_CARACTERES, CONTEXTE_MAX_CARACTERES)
    limites = (chapitre, total)
    if any(not isinstance(v, str) or not v.isascii() or not v.isdecimal()
           or len(v) > len(str(maximum)) or not 1 <= int(v) <= maximum
           for v, maximum in zip(limites, maxima)):
        raise ValueError('Plafonds invalides')
    chapitre, total = map(int, limites)
    if total < chapitre:
        raise ValueError('Plafond total trop bas')
    return chapitre, total


def limites_contexte():
    reglage = get_setting(ASSISTANT_LIMITES_CONTEXTE) or ''
    chapitre, _, total = reglage.partition(':')
    try:
        return valider_limites_contexte(chapitre, total)
    except ValueError:
        return LIMITES_CONTEXTE_DEFAUT


def _afficher_limite(limite):
    return f'{limite:,}'.replace(',', ' ')


class EspaceErreur(AssistantErreur):
    pass


def utilisateur(conn):
    if not verifier_session(conn) or session.get('force_password_change'):
        raise EspaceErreur('Votre session a changé. Reconnectez-vous.', 403)
    row = conn.execute('SELECT id, profil, secteur_id FROM users WHERE id=? AND actif=1',
                       (session.get('user_id'),)).fetchone()
    if not row or row['profil'] == 'prestataire':
        raise EspaceErreur('Accès réservé au personnel du centre.', 403)
    return dict(row)


def droit_bibliotheque(conn, user, ecriture=False):
    if not acces_autorise(conn, user) or (ecriture and user['profil'] not in ('directeur', 'comptable')):
        raise EspaceErreur('Bibliothèque : accès non autorisé.', 403)


def texte(value, nom, maximum, obligatoire=True):
    if not isinstance(value, str) or '\x00' in value or len(value.strip()) > maximum:
        raise EspaceErreur(f'{nom} invalide (maximum {maximum} caractères).')
    value = value.strip()
    if obligatoire and not value:
        raise EspaceErreur(f'{nom} obligatoire.')
    return value


def identifiant(value):
    try:
        if str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise EspaceErreur('Identifiant invalide.') from None
    return value


def entier(value, nom='Choix'):
    if isinstance(value, bool):
        raise EspaceErreur(f'{nom} invalide.')
    try:
        number = int(value)
        if str(number) != str(value) or number < 1:
            raise ValueError()
    except (TypeError, ValueError):
        raise EspaceErreur(f'{nom} invalide.') from None
    return number


def date_valide(value, nom='Date', facultatif=True):
    if not value and facultatif:
        return ''
    try:
        d = date.fromisoformat(value)
        if d.isoformat() != value or not 2000 <= d.year <= 2100:
            raise ValueError()
    except (ValueError, TypeError):
        raise EspaceErreur(f'{nom} invalide.') from None
    return value


def revision_attendue(row, revision):
    if entier(revision, 'Révision') != row['revision']:
        raise EspaceErreur('Cette page a changé. Rechargez-la avant d’enregistrer.', 409)


def document(conn, user, doc_id):
    droit_bibliotheque(conn, user)
    row = conn.execute('SELECT * FROM bibliotheque_documents WHERE id=?', (identifiant(doc_id),)).fetchone()
    if not row:
        raise EspaceErreur('Document introuvable.', 404)
    return {**dict(row), **decoder(row['contenu'])}


def documents(conn, user):
    droit_bibliotheque(conn, user)
    docs = [{**dict(r), **decoder(r['contenu'])} for r in conn.execute(
        'SELECT * FROM bibliotheque_documents ORDER BY actualise_le DESC, id LIMIT 500')]
    return sorted(docs, key=lambda d: (d['categorie'].casefold(), d['titre'].casefold()))


def sauver_document(conn, user, data, doc_id=None, revision=None):
    droit_bibliotheque(conn, user, ecriture=True)
    categorie = texte(data.get('categorie'), 'Catégorie', 150)
    parties = [p.strip() for p in categorie.split('/')]
    if len(parties) > 4 or any(not p or p in ('.', '..') or len(p) > 60 for p in parties):
        raise EspaceErreur('Indiquez une à quatre catégories, séparées par /, sans dossier vide.')
    payload = {
        'titre': texte(data.get('titre'), 'Titre', 160),
        'categorie': ' / '.join(parties),
        'resume': texte(data.get('resume'), 'Résumé', 1500),
        'texte': texte(data.get('texte'), 'Contenu Markdown', DOCUMENT_MAX_CARACTERES),
        'source': texte(data.get('source', ''), 'Référence de la source', 300, False),
        'version': texte(data.get('version', ''), 'Date ou version de la source', 100, False),
    }
    if doc_id:
        row = document(conn, user, doc_id)
        revision_attendue(row, revision)
        conn.execute('UPDATE bibliotheque_documents SET contenu=?, revision=revision+1, actualise_le=? WHERE id=?',
                     (encoder(payload), instant(), doc_id))
    else:
        if conn.execute('SELECT COUNT(*) FROM bibliotheque_documents').fetchone()[0] >= 500:
            raise EspaceErreur('Cette première version accepte 500 documents.', 409)
        doc_id = str(uuid.uuid4())
        conn.execute('INSERT INTO bibliotheque_documents(id,contenu,auteur_id,actualise_le) VALUES(?,?,?,?)',
                     (doc_id, encoder(payload), user['id'], instant()))
    return doc_id


def projet(conn, user, projet_id):
    row = conn.execute('''SELECT p.* FROM projets p JOIN projet_membres m ON m.projet_id=p.id
        WHERE p.id=? AND m.user_id=?''', (identifiant(projet_id), user['id'])).fetchone()
    if not row:
        # Même réponse pour un projet absent et un projet privé d'autrui.
        raise EspaceErreur('Projet introuvable ou inaccessible.', 404)
    return {**dict(row), **decoder(row['contenu'])}


def projets(conn, user):
    return [{**dict(r), **decoder(r['contenu'])} for r in conn.execute('''
        SELECT p.* FROM projets p JOIN projet_membres m ON m.projet_id=p.id
        WHERE m.user_id=? ORDER BY p.actualise_le DESC, p.id LIMIT 100''', (user['id'],))]


def membres(conn, projet_id):
    return [dict(r) for r in conn.execute('''SELECT u.id,u.nom,u.prenom,u.actif FROM users u
        JOIN projet_membres m ON m.user_id=u.id WHERE m.projet_id=? ORDER BY u.nom,u.prenom''', (projet_id,))]


def _participants(conn, values, owner):
    if not isinstance(values, list) or len(values) > 50:
        raise EspaceErreur('Choisissez au maximum 50 participants.')
    ids = {entier(i, 'Participant') for i in values} | {owner}
    if len(ids) > 50:
        raise EspaceErreur('Choisissez au maximum 50 participants, créateur compris.')
    for uid in ids:
        if not conn.execute("SELECT 1 FROM users WHERE id=? AND actif=1 AND profil!='prestataire'", (uid,)).fetchone():
            raise EspaceErreur('Un participant est indisponible. Rechargez la liste.')
    return ids


def _champs_projet(data):
    debut = date_valide(data.get('debut', ''), 'Date de début')
    fin = date_valide(data.get('fin', ''), 'Date de fin')
    if debut and fin and fin < debut:
        raise EspaceErreur('La fin du projet précède son début.')
    statut = data.get('statut', 'preparation')
    if statut not in ('preparation', 'en_cours', 'termine', 'archive'):
        raise EspaceErreur('Statut de projet invalide.')
    return {'titre': texte(data.get('titre'), 'Titre', 160),
            'description': texte(data.get('description', ''), 'Présentation', 12000, False),
            'debut': debut, 'fin': fin, 'statut': statut}


def sauver_projet(conn, user, data, participants, projet_id=None, revision=None):
    if projet_id:
        row = projet(conn, user, projet_id)
        if row['proprietaire_id'] != user['id']:
            raise EspaceErreur('Seul le créateur gère les paramètres et les participants.', 403)
        revision_attendue(row, revision)
        payload = {k: row[k] for k in ('etapes', 'references')}
    else:
        if not acces_autorise(conn, user):
            raise EspaceErreur('La création de projets est réservée aux utilisateurs de l’assistant.', 403)
        if len(projets(conn, user)) >= 100:
            raise EspaceErreur('Cette première version accepte 100 projets par participant.', 409)
        projet_id = str(uuid.uuid4())
        payload = {'etapes': [], 'references': []}
    ids = _participants(conn, participants, user['id'])
    payload.update(_champs_projet(data))
    # Une affectation à un ancien participant ne reste pas active.
    for etape in payload['etapes']:
        if etape.get('assignee') not in ids:
            etape['assignee'] = None
    if not conn.execute('SELECT 1 FROM projets WHERE id=?', (projet_id,)).fetchone():
        conn.execute('INSERT INTO projets(id,proprietaire_id,contenu,actualise_le) VALUES(?,?,?,?)',
                     (projet_id, user['id'], encoder(payload), instant()))
    else:
        _ecrire_projet(conn, projet_id, payload)
    conn.execute('DELETE FROM projet_membres WHERE projet_id=?', (projet_id,))
    conn.executemany('INSERT INTO projet_membres(projet_id,user_id) VALUES(?,?)', [(projet_id, i) for i in sorted(ids)])
    return projet_id


def _ecrire_projet(conn, projet_id, payload):
    conn.execute('UPDATE projets SET contenu=?, revision=revision+1, actualise_le=? WHERE id=?',
                 (encoder({k: payload[k] for k in ('titre','description','debut','fin','statut','etapes','references')}),
                  instant(), projet_id))


def contribuer(conn, user, projet_id, revision, action, data):
    p = projet(conn, user, projet_id)
    revision_attendue(p, revision)
    if p['statut'] == 'archive':
        raise EspaceErreur('Ce projet est archivé. Son créateur peut le rouvrir.', 409)
    if action == 'etape':
        if len(p['etapes']) >= 50:
            raise EspaceErreur('Ce projet contient déjà 50 étapes.', 409)
        assignee = entier(data['assignee'], 'Participant') if data.get('assignee') else None
        if assignee and not conn.execute('''SELECT 1 FROM projet_membres m JOIN users u ON u.id=m.user_id
            WHERE m.projet_id=? AND m.user_id=? AND u.actif=1''', (projet_id, assignee)).fetchone():
            raise EspaceErreur('L’étape doit être affectée à un participant actif du projet.')
        heure = data.get('heure', '')
        if heure:
            import re
            if not isinstance(heure, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', heure):
                raise EspaceErreur('Heure invalide.')
        jour = date_valide(data.get('date', ''), 'Date de l’étape')
        if heure and not jour:
            raise EspaceErreur('Ajoutez une date pour cet horaire.')
        p['etapes'].append({'id': str(uuid.uuid4()), 'titre': texte(data.get('titre'), 'Étape', 200),
                            'date': jour, 'heure': heure, 'assignee': assignee, 'fait': False})
    elif action == 'etat_etape':
        etape = next((e for e in p['etapes'] if e['id'] == data.get('etape_id')), None)
        if not etape or data.get('fait') not in ('0', '1'):
            raise EspaceErreur('Étape introuvable ou choix invalide.')
        etape['fait'] = data['fait'] == '1'
    elif action == 'reference':
        if len(p['references']) >= 50:
            raise EspaceErreur('Ce projet contient déjà 50 références.', 409)
        type_ref = data.get('type')
        if type_ref in ('bibliotheque', 'subvention', 'benevole'):
            cible = data.get('cible')
            ref = {'type': type_ref, 'cible': str(cible)}
            if resoudre_reference(conn, user, ref) is None:
                raise EspaceErreur('Référence indisponible dans votre périmètre.', 403)
        elif type_ref == 'lien':
            url = texte(data.get('url'), 'Lien HTTPS', 1000)
            try:
                parsed = urlsplit(url)
            except ValueError:
                raise EspaceErreur('Lien HTTPS invalide.') from None
            if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                    or '\\' in url or any(ord(c) < 33 for c in url)):
                raise EspaceErreur('Indiquez un lien HTTPS sans identifiants.')
            ref = {'type': 'lien', 'url': url, 'titre': texte(data.get('titre'), 'Titre du lien', 160)}
        elif type_ref == 'note':
            ref = {'type': 'note', 'titre': texte(data.get('titre'), 'Titre', 160),
                   'texte': texte(data.get('texte'), 'Document Markdown', 20000)}
        else:
            raise EspaceErreur('Type de référence invalide.')
        if ref in [{k:v for k,v in r.items() if k != 'id'} for r in p['references']]:
            raise EspaceErreur('Cette référence est déjà attachée au projet.', 409)
        p['references'].append({'id': str(uuid.uuid4()), **ref})
    else:
        raise EspaceErreur('Contribution inconnue.')
    _ecrire_projet(conn, projet_id, p)


def resoudre_reference(conn, user, ref):
    """Ne jamais exposer le nom ou le contenu d'une cible interdite au lecteur."""
    if ref['type'] == 'bibliotheque':
        if not acces_autorise(conn, user):
            return None
        try:
            d = document(conn, user, ref['cible'])
        except EspaceErreur:
            return None
        return {'titre': d['titre'], 'url': url_for('espaces_bp.bibliotheque_document', doc_id=d['id']), 'type': ref['type']}
    if ref['type'] in ('subvention', 'benevole'):
        try:
            cible = entier(ref['cible'])
        except EspaceErreur:
            return None
        if ref['type'] == 'subvention':
            from blueprints.subventions import _refus_acces_subvention
            if _refus_acces_subvention(conn, cible) is not None:
                return None
            r = conn.execute('SELECT nom,annee_action FROM subventions WHERE id=?', (cible,)).fetchone()
            annee = str(r['annee_action'] or '')
            courante = aujourd_hui().year
            if not (annee.isdigit() and courante-3 <= int(annee) <= courante+2):
                annee = 'toutes'
            return {'titre': r['nom'], 'url': url_for('subventions_bp.gestion_subventions', annee=annee), 'type': ref['type']}
        from blueprints.benevoles import _acces_repertoire
        acces = _acces_repertoire()
        if not acces:
            return None
        r = conn.execute('SELECT nom,responsable_id FROM benevoles WHERE id=?', (cible,)).fetchone()
        if not r or (acces == 'rattache' and r['responsable_id'] != user['id']):
            return None
        return {'titre': r['nom'] or 'Bénévole',
                'url': url_for('benevoles_bp.gestion_benevoles'), 'type': ref['type']}
    return {k:v for k,v in ref.items() if k != 'id'}


def contextes(conn, user, selection):
    """Sélection humaine bornée ; empreinte contrôlée à chaque phase d'un tour."""
    if not isinstance(selection, dict) or set(selection) - {'documents', 'projet'}:
        raise EspaceErreur('Contexte invalide.')
    if 'projet' in selection:
        identifiant(selection['projet'])
    ids = selection.get('documents', [])
    if not isinstance(ids, list) or len(ids) > 3 or len(set(str(i) for i in ids)) != len(ids):
        raise EspaceErreur('Sélectionnez au maximum trois documents distincts.')
    maximum_chapitre, maximum_total = limites_contexte()
    items, sources, revisions = [], [], []
    for doc_id in ids:
        d = document(conn, user, identifiant(doc_id))
        if len(d['texte']) > maximum_chapitre:
            raise EspaceErreur(f'Un chapitre sélectionné dépasse le plafond de '
                               f'{_afficher_limite(maximum_chapitre)} caractères par chapitre.')
        sid = f'C{len(items)+1}'
        items.append({'id': sid, 'titre': d['titre'], 'categorie': d['categorie'], 'version': d['version'],
                      'source': d['source'], 'resume': d['resume'], 'texte': d['texte']})
        sources.append({'id': sid, 'titre': d['titre'], 'url': url_for('espaces_bp.bibliotheque_document', doc_id=doc_id)})
        revisions.append(('document', doc_id, d['revision']))
    if selection.get('projet'):
        p = projet(conn, user, identifiant(selection['projet']))
        sid = f'C{len(items)+1}'
        # Seules les références encore visibles au compte sont transmises.
        refs = [resoudre_reference(conn, user, r) for r in p['references']]
        refs = [r for r in refs if r is not None]
        items.append({'id': sid, **{k:p[k] for k in ('titre','description','debut','fin','statut','etapes')},
                      'references': refs})
        sources.append({'id': sid, 'titre': p['titre'], 'url': url_for('espaces_bp.projet_page', projet_id=p['id'])})
        revisions.append(('projet', p['id'], p['revision'], refs))
    serialise = json.dumps(items, ensure_ascii=False)
    if len(serialise) > maximum_total:
        limite = _afficher_limite(maximum_total)
        raise EspaceErreur(f'Le contexte sélectionné dépasse {limite} caractères après mise en forme. '
                           'Retirez un document ou le projet, puis réessayez.')
    empreinte = hashlib.sha256(json.dumps(revisions, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return items, sources, empreinte
