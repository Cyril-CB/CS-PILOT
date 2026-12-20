"""Recherche locale dans les publications publiques. Aucun dossier n’est envoyé au Web ou à l’IA."""
from datetime import date, timedelta
import hashlib
from http.client import HTTPException
import json
import re
from urllib.parse import urlsplit

from radar_web import calendrier, normaliser
import veille_web
import veille_wiki

VILLE = 'https://www.villeurbanne.fr/'
METRO = 'https://www.grandlyon.com/mes-services-au-quotidien/etre-aide-en-tant-quassociation-ou-acteur-public/'
PREF = 'https://www.rhone.gouv.fr/Actualites/Appel-a-projets'
INDEX_VILLE = VILLE + 'mon-quotidien/mon-emploi-mon-entreprise/appel-a-projets-a-candidature'
SOURCES = {
    INDEX_VILLE:
        ('ville', 'Villeurbanne · Appels à projets'),
    VILLE + 'je-participe/villeurbanne-cite-educative/appel-a-projet-cite-educative':
        ('ville', 'Villeurbanne · Cité éducative'),
    VILLE + 'demarches/associations/demander-une-subvention-pour-une-association':
        ('ville', 'Villeurbanne · Subventions aux associations'),
    METRO + 'les-appels-a-projets-et-avis-de-publicite': ('metro', 'Métropole de Lyon · Appels à projets'),
    METRO + 'faire-une-demande-de-subvention': ('metro', 'Métropole de Lyon · Subventions'),
    PREF: ('rhone', 'Préfecture du Rhône · Appels à projets'),
}
APPEL = re.compile(r'\b(?:appels? a (?:des? )?(?:projets?|candidatures?|manifestation)|aap|ami|'
                   r'subventions?|financements?|fonds de|fdva|mildeca|fipd|quartiers d ete)\b')
IGNORES = set('avec dans pour ville lyon metropole rhone quartier quartiers centre social centres sociaux '
              'des les une aux projet projets subvention subventions appel appels association associations '
              'aide aides action actions financement financements dispositif demande annuel'.split())


def zones(fiche):
    ville = normaliser(fiche['commune'])
    zones = set()
    if ville == 'villeurbanne':
        zones.add('ville')
    if (ville == 'villeurbanne' or normaliser(fiche['intercommunalite']) in
            ('metropole de lyon', 'grand lyon', 'lyon', 'metropole lyon', 'grandlyon')):
        zones.add('metro')
    if 'metro' in zones or normaliser(fiche['departement']) in ('69', 'rhone', '69 rhone', 'rhone 69', '69m'):
        zones.add('rhone')
    return zones


def convenable(conn, source):
    if veille_web.portail(source['url']):
        return False
    if source['url'] not in SOURCES:
        return True
    auto = conn.execute('SELECT 1 FROM radar_sources WHERE source_id=?', (source['id'],)).fetchone()
    return not auto or SOURCES[source['url']][0] in zones(conn.execute('SELECT * FROM identite_centre').fetchone())


def installer_sources(conn):
    """Enregistrer une seule fois les sources pertinentes. Respecter les retraits."""
    territoires = zones(conn.execute('SELECT * FROM identite_centre').fetchone())
    for url, (zone, nom) in SOURCES.items():
        if zone not in territoires or conn.execute('SELECT 1 FROM radar_sources WHERE url=?', (url,)).fetchone():
            continue
        if conn.execute('SELECT count(*) FROM veille_sources').fetchone()[0] >= 15:
            break
        cur = conn.execute('INSERT OR IGNORE INTO veille_sources(nom,url,commune) VALUES (?,?,?)',
                           (nom, url, 'Villeurbanne' if zone == 'ville' else ''))
        conn.execute('INSERT INTO radar_sources(url,source_id) VALUES (?,?)',
                     (url, cur.lastrowid if cur.rowcount else 0))


def dossiers(conn, annee, user=None):
    """N et N−1 par année d’action. Sans utilisateur, calcul nocturne interne uniquement."""
    sql = '''SELECT id, nom, annee_action, groupe FROM subventions WHERE annee_action IN (?,?)'''
    params = [str(annee), str(annee - 1)]
    if user and user['profil'] == 'responsable':
        sql += ''' AND (assignee_1_id=? OR assignee_2_id=? OR id IN
                  (SELECT subvention_id FROM subventions_sous_elements WHERE assignee_id=?))'''
        params.extend([user.get('id') or user['user_id']] * 3)
    elif user and user['profil'] not in ('directeur', 'comptable'):
        return []
    return [dict(d, mots=mots(d['nom'])) for d in conn.execute(sql + ' ORDER BY annee_action DESC', params)]


def mots(texte):
    t = normaliser(texte)
    for nom, sigle in (('metropole quartiers d ete', 'mqe'),
                       ('fonds pour le developpement de la vie associative', 'fdva'),
                       ('fonds interministeriel de prevention de la delinquance', 'fipd'),
                       ('contrat local d accompagnement a la scolarite', 'clas')):
        if nom in t:
            t += ' ' + sigle
    return {m for m in t.split() if len(m) >= 3 and not m.isdigit()} - IGNORES


def correspond(dossier, termes):
    cles = dossier['mots']
    if cles & termes & {'mqe', 'fdva', 'fipd', 'clas'}:
        return True
    return bool(cles) and (cles <= termes or len(cles & termes) >= max(2, (len(cles) + 1) // 2))


def _detail(url, budget):
    page = veille_web.publications(url)
    # La préfecture intercale parfois une rubrique du même nom avant la fiche.
    if url.startswith(PREF + '/') and budget['details']:
        enfant = url + '/' + url.rsplit('/', 1)[-1]
        if any(lien == enfant for lien, _, _ in page):
            budget['details'] -= 1
            page = veille_web.publications(enfant)
            url = enfant
    return url, page.blocs.texte() if page.blocs else ''


def chercher(source, blocs, liens, budget):
    """Relire les sections à URL fixe et cibler les fiches publiques du même hôte."""
    resultats = {}
    base = source['url']

    def ajouter(cle, url, titre, texte, cible):
        if veille_wiki.recrutement(url, titre):
            return
        ouverture, cloture, ferme = calendrier(texte)
        contenu = (titre, texte[:2400], ouverture, cloture, ferme)
        empreinte = hashlib.sha256(json.dumps(contenu, ensure_ascii=False).encode()).hexdigest()
        resultats[cle] = (url, *contenu, cible, empreinte)

    # Les index municipaux et préfectoraux reprennent le titre des fiches en en-tête.
    index = (INDEX_VILLE, PREF)
    if blocs and base not in index:
        for titre, ancre, texte in blocs.sections(lambda t: APPEL.search(normaliser(t))):
            if not texte:
                continue
            public = APPEL.search(normaliser(titre)) or (ancre and APPEL.search(normaliser(texte)))
            termes = mots(titre)
            if not public and not any(correspond(d, termes) for d in budget['dossiers']):
                continue
            url = base + ('#' + ancre if re.fullmatch('[a-zA-Z0-9_-]{1,90}', ancre) else '')
            ajouter('section:' + normaliser(titre), url, titre, texte, not public)
    candidats = []
    for url, titre, extrait in liens:
        p = urlsplit(url)
        if p.path.lower().endswith(('.pdf', '.docx', '.xlsx', '.zip', '.doc')):
            continue
        public = APPEL.search(normaliser(titre))
        termes = mots(titre + ' ' + extrait)
        cible = any(correspond(d, termes) for d in budget['dossiers'])
        if not (public or cible):
            continue
        if base.startswith(VILLE) and not p.path.startswith(urlsplit(base).path + '/'):
            continue
        if base == PREF and not url.startswith(PREF + '/'):
            continue
        if base.startswith(METRO) and blocs and resultats and not cible:
            continue
        candidats.append((not cible, url, titre, extrait, not public))
    for secondaire, url, titre, extrait, prive in sorted(candidats, key=lambda c: c[0])[:30]:
        cle = url
        if (budget['details'] and urlsplit(url).hostname == urlsplit(base).hostname
                and (base in SOURCES or not secondaire) and not urlsplit(url).query):
            budget['details'] -= 1
            try:
                url, contenu = _detail(url, budget)
                extrait = contenu or extrait
            except veille_web.ConnexionRequise:
                budget['portails'].add(cle)
                continue
            except (OSError, ValueError, HTTPException):
                pass
        ajouter(cle, url, titre, extrait, prive)
    return resultats


def enregistrer(conn, source, resultats, instant):
    # Une campagne échue remplacée par une nouvelle année ne reprend pas l’ancien dossier.
    for cle, valeurs in resultats.items():
        conn.execute('''INSERT INTO radar_appels
            (source_id,cle,url,titre,extrait,ouverture,cloture,ferme,cible,empreinte,verifie,modification)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(source_id,cle) DO UPDATE SET
            modification=CASE WHEN extrait<>excluded.extrait OR titre<>excluded.titre
                OR cloture IS NOT excluded.cloture OR ouverture IS NOT excluded.ouverture
                OR ferme<>excluded.ferme THEN excluded.modification ELSE modification END,
            subvention_id=CASE WHEN substr(cloture,1,4) <> substr(excluded.cloture,1,4)
                AND cloture < substr(excluded.verifie,1,10) THEN NULL ELSE subvention_id END,
            empreinte=excluded.empreinte, url=excluded.url, titre=excluded.titre, extrait=excluded.extrait, ouverture=excluded.ouverture,
            cloture=excluded.cloture, ferme=excluded.ferme, cible=excluded.cible, verifie=excluded.verifie''',
            (source['id'], cle, *valeurs, instant, instant))
    conn.execute('DELETE FROM radar_appels WHERE source_id=? AND verifie<>? AND subvention_id IS NULL',
                 (source['id'], instant))


def statut(a, jour):
    if a['ferme'] or (a['cloture'] and a['cloture'] < jour.isoformat()):
        return 'clos', 'Clôturé'
    if a['verifie'][:10] < (jour - timedelta(days=7)).isoformat():
        return 'inconnu', 'À revérifier'
    if a['ouverture'] and a['ouverture'] > jour.isoformat():
        return 'avenir', 'Ouverture prochaine'
    if not a['cloture']:
        return 'inconnu', 'Calendrier à vérifier'
    reste = (date.fromisoformat(a['cloture']) - jour).days
    if reste == 0:
        return 'urgent', 'Dernier jour · vérifier l’heure'
    if reste <= 30:
        return ('urgent' if reste <= 7 else 'proche'), f'Clôture dans {reste} j'
    return 'ouvert', 'Candidatures ouvertes' if a['ouverture'] else 'Clôture annoncée'


def selection(conn, user, jour):
    fiche = conn.execute('SELECT * FROM identite_centre').fetchone()
    territoire = [fiche['commune'], fiche['intercommunalite'], fiche['departement'],
                  *re.split('[,;]', fiche['quartiers'])]
    termes = [t for t in map(normaliser, territoire) if len(t) > 2]
    secteur = zones(fiche)
    suivis = dossiers(conn, jour.year, user)
    sources = {s['id']: s for s in conn.execute('SELECT * FROM veille_sources')
               if convenable(conn, s) and (not s['commune'] or normaliser(s['commune']) == normaliser(fiche['commune']))}
    appels = []
    for ligne in conn.execute('''SELECT a.*, r.analyse, r.jour AS analyse_le
            FROM radar_appels a LEFT JOIN radar_analyses r ON a.empreinte=r.empreinte
            ORDER BY a.modification DESC, a.id DESC'''):
        s = sources.get(ligne['source_id'])
        if not s or veille_wiki.recrutement(ligne['url'], ligne['titre']):
            continue
        a = dict(ligne)
        texte = a['titre'] + ' ' + a['extrait']
        cles = mots(texte)
        a['similaires'] = [d for d in suivis if correspond(d, cles)]
        if a['cible'] and not a['similaires']:
            continue
        a['source'] = s['nom']
        zone = SOURCES.get(s['url'], ('',))[0]
        lieu = ' ' + normaliser(texte) + ' '
        a['local'] = bool(s['commune'] or zone in secteur or any(f' {t} ' in lieu for t in termes))
        a['etat'], a['statut'] = statut(a, jour)
        a['dossier'] = None
        if a['subvention_id'] and user['profil'] in ('directeur', 'comptable'):
            a['dossier'] = conn.execute('SELECT id, nom, annee_action, groupe FROM subventions WHERE id=?',
                                        (a['subvention_id'],)).fetchone()
        appels.append(a)
    return sorted(appels, key=lambda a: (a['etat'] == 'clos', not a['similaires'],
                  a['cloture'] or '9999', not a['local']))
