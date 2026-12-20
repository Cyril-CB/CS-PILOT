"""Composition déterministe de l'accueil : droits, échéances puis temporalité."""
from collections import defaultdict
from contextlib import closing
from datetime import timedelta

from flask import request, session, url_for

from app_options import get_option_bool
from assistant_stockage import acces_autorise, encoder, decoder, instant
from database import get_db
from espaces_travail import EspaceErreur, projets
from utils import aujourd_hui


def active(user_id=None):
    import interface_flux
    uid = user_id or session.get('user_id')
    if not uid or not get_option_bool('espace_vivant_actif') or interface_flux.est_telephone():
        return False
    if interface_flux.preference_utilisateur(uid) is False:
        return False
    with closing(get_db()) as conn:
        user = conn.execute('SELECT id,profil,secteur_id FROM users WHERE id=? AND actif=1', (uid,)).fetchone()
        return bool(user and acces_autorise(conn, user))


def contexte_interface():
    """L'iframe ne change que l'habillage, jamais une autorisation métier."""
    if not active():
        return None
    import interface_flux
    carte = interface_flux.carte_pour_utilisateur(session['profil'], session['user_id'])
    return {'ui_flux': False, 'ui_flux_eligible': True,
            'ui_workspace': request.endpoint == 'espace_bp.accueil',
            'ui_module': request.headers.get('Sec-Fetch-Dest') == 'iframe',
            'nav_carte': carte, 'nav_identite': interface_flux._identite(session['profil'], session['user_id']),
            'nav_recherche_globale': interface_flux.recherche_globale_autorisee(session['profil'])}


def pages_carte(carte):
    pages = {}
    for groupe in carte['zones'] + carte['directs']:
        for page in groupe['pages']:
            # Une variante de site ne doit pas remplacer l'accès générique.
            pages.setdefault(page['endpoint'], page)
    return pages


def preferences(conn, uid):
    row = conn.execute('SELECT * FROM espace_preferences WHERE user_id=?', (uid,)).fetchone()
    prefs = decoder(row['contenu']) if row else {'favoris': [], 'briques': [], 'fige': False, 'masques': []}
    prefs.setdefault('masques', [])
    return prefs, row


def sauver_preferences(conn, uid, data, autorises):
    if (not isinstance(data, dict) or set(data) not in ({'favoris','briques','fige'}, {'favoris','briques','fige','masques'})
            or not isinstance(data['fige'], bool)):
        raise EspaceErreur('Préférences invalides.')
    for key, limite, allowed in [('favoris', 8, autorises), ('briques', 12, IDS_BRIQUES)]:
        values = data[key]
        if (not isinstance(values, list) or len(values) > limite
                or any(not isinstance(v, str) or v not in allowed for v in values)
                or len(set(values)) != len(values)):
            raise EspaceErreur('Choix de disposition invalide.')
    masques = data.get('masques', [])
    if (not isinstance(masques, list) or len(masques) > 30
            or any(not isinstance(v, str) or v not in autorises for v in masques)):
        raise EspaceErreur('Favoris masqués invalides.')
    conn.execute('''INSERT INTO espace_preferences(user_id,contenu) VALUES(?,?)
        ON CONFLICT(user_id) DO UPDATE SET contenu=excluded.contenu''', (uid, encoder(data)))


def noter_visite(conn, uid, endpoint, autorises):
    if not isinstance(endpoint, str) or endpoint not in autorises:
        raise EspaceErreur('Page non autorisée.', 403)
    jour = aujourd_hui().isoformat()
    conn.execute('DELETE FROM espace_visites WHERE user_id=? AND jour<?',
                 (uid, (aujourd_hui()-timedelta(days=29)).isoformat()))
    conn.execute('''INSERT INTO espace_visites(user_id,jour,endpoint,nombre,derniere) VALUES(?,?,?,1,?)
        ON CONFLICT(user_id,jour,endpoint) DO UPDATE SET nombre=nombre+1,derniere=excluded.derniere
        WHERE espace_visites.derniere<=?''', (uid, jour, endpoint, instant(), instant()-600))


def frequences(conn, uid, jour):
    return {r['endpoint']: r['total'] for r in conn.execute('''SELECT endpoint,SUM(nombre) AS total
        FROM espace_visites WHERE user_id=? AND jour BETWEEN ? AND ? GROUP BY endpoint''',
        (uid, (jour-timedelta(days=29)).isoformat(), jour.isoformat()))}


def temporalite(jour):
    if jour.day <= 8:
        periode, titre, zones = 0, 'Clôturer le mois précédent', ('validations','comptabilite')
    elif jour.day <= 16:
        periode, titre, zones = 1, 'Faire avancer les dossiers', ('financier','vie_associative')
    elif jour.day <= 24:
        periode, titre, zones = 2, 'Préparer la paie et les plannings', ('rh','temps')
    else:
        periode, titre, zones = 3, 'Terminer le mois et préparer le suivant', ('validations','temps')
    saisons = ['Bilans et budgets', 'Bilans et budgets', 'Subventions et bilans', 'Subventions et bilans',
               'Préparer l’été', 'Préparer l’été', 'Équipes et activités d’été', 'Équipes et activités d’été',
               'Rentrée et budget à venir', 'Rentrée et budget à venir', 'Budget et échéances de fin d’année',
               'Budget et échéances de fin d’année']
    return {'periode': periode, 'titre': titre, 'zones': zones, 'saison': saisons[jour.month-1]}


def menu(conn, user, carte, prefs, jour):
    pages = pages_carte(carte)
    freq = frequences(conn, user['id'], jour)
    favoris = [pages[e] for e in prefs['favoris'] if e in pages]
    for e in sorted(freq, key=lambda e: (-freq[e], e)):
        if (e in pages and e not in prefs.get('masques', []) and freq[e] >= 3
                and e not in {p['endpoint'] for p in favoris} and len(favoris) < 5):
            favoris.append({**pages[e], 'appris':True})
    quotidien = ['accueil_bp.mon_espace', 'validation_bp.vue_mensuelle', 'forfait_bp.dashboard_forfait_jour',
                 'planificateur_bp.planificateur', 'mon_equipe_bp.mon_equipe',
                 'commandes_salaries_bp.commandes_salaries', 'entretien_bp.liste', 'salles_bp.salles',
                 'validation_bp.vue_ensemble_validation', 'recup_bp.validation_demandes_recup',
                 'stagiaires_bp.liste', 'administration_bp.options', 'espaces_bp.projets']
    fixes = [pages[e] for e in quotidien if e in pages]
    if user['profil'] == 'salarie' and 'presence_effectif_bp.presence_effectif' in pages:
        fixes.append(pages['presence_effectif_bp.presence_effectif'])
    if user['profil'] == 'salarie' and 'benevoles_bp.gestion_benevoles' in pages:
        fixes.append(pages['benevoles_bp.gestion_benevoles'])
    groupes = carte['zones'] + carte['directs']
    calendrier = temporalite(jour)
    choix = []
    recents = [r[0] for r in conn.execute('''SELECT endpoint FROM espace_visites WHERE user_id=?
        AND jour BETWEEN ? AND ? ORDER BY derniere DESC LIMIT 3''',
        (user['id'], (jour-timedelta(days=29)).isoformat(), jour.isoformat()))]
    travail_budget = any('budget' in e for e in recents)
    deja = {p['endpoint'] for p in fixes + favoris}
    for g in groupes:
        for p in g['pages']:
            if p['endpoint'] in deja:
                continue
            score = (30 if g['id'] in calendrier['zones'] else 0) + min(20, freq.get(p['endpoint'], 0))
            # Rotation quotidienne déterministe et personnelle, sans pistage.
            score += (sum(map(ord, p['endpoint'])) + jour.toordinal() + user['id']) % 17
            raison = calendrier['titre'] if g['id'] in calendrier['zones'] else 'À découvrir'
            if p['endpoint'] in recents:
                score += 35
                raison = 'Reprendre votre travail récent'
            elif travail_budget and any(mot in p['endpoint'] for mot in ('subventions', 'bilan_secteurs')):
                score += 40
                raison = 'En lien avec votre travail sur le budget'
            choix.append({**p, 'score':score, 'raison':raison})
    choix.sort(key=lambda p: (-p['score'], p['endpoint']))
    return {'favoris':favoris, 'fixes':fixes, 'suggestions':choix[:12], 'groupes':groupes}


def equipe_du_jour(conn, user, jour):
    from blueprints.mon_equipe import _get_equipe, _construire_grille
    secteur = conn.execute('SELECT nom FROM secteurs WHERE id=?', (user['secteur_id'],)).fetchone()
    resultat = {'secteur': secteur['nom'] if secteur else 'Mon équipe', 'personnes': [], 'jour':jour.isoformat()}
    if jour.weekday() >= 5:
        resultat['message'] = 'Week-end : consultez vos plannings pour les horaires de ce jour.'
        return resultat
    membres = _get_equipe(conn, user['id'], aujourdhui=jour)
    grille = _construire_grille(conn, membres, jour-timedelta(days=jour.weekday()))
    for row in grille:
        info = row['jours'][jour.weekday()]
        creneaux = (info['matin'], info['aprem'], info['soir'])
        horaires = ['–'.join(p) for p in creneaux if p and all(p)]
        absent = info['type_saisie'] in ('absence', 'recup')
        jour_non_travaille = info['planning_applicable'] and not any(p and any(p) for p in creneaux)
        statut = ('Absence signalée' if absent else 'Jour férié' if info['ferie']
                  else 'Planning prévisionnel' if info['type_saisie'] == 'theorique' and horaires
                  else 'Horaires renseignés' if horaires
                  else 'Ne travaille pas aujourd’hui' if jour_non_travaille
                  else 'Sans horaire renseigné')
        resultat['personnes'].append({'nom':f"{row['prenom']} {row['nom']}",
                                     'initiales':(row['prenom'][:1]+row['nom'][:1]).upper(),
                                     'horaires':' · '.join(horaires), 'absent':absent, 'statut':statut})
    return resultat


IDS_BRIQUES = {'equipe','agenda','subvention','facture','demande','validation','rh','stagiaire',
               'autres','projets','veille','bibliotheque','paie','budget','reception'}


def briques(conn, user, carte, jour):
    from blueprints.accueil import _fil_du_profil
    from assistant_outils import _planificateur
    actions = _fil_du_profil(conn, user['profil'], user['id'], user['secteur_id'])
    groupes = defaultdict(list)
    for a in actions:
        if a['type'] == 'fin_cdd':
            continue  # La consigne figure déjà en clair sur l’accueil.
        cat = a.get('type') if a.get('type') in ('demande', 'stagiaire') else a.get('categorie')
        groupes[cat if cat in ('subvention','facture','demande','validation','rh','stagiaire') else 'autres'].append(a)
    titres = {'subvention':'Subventions et étapes à suivre', 'facture':'Factures à suivre',
              'demande':'Demandes de mon équipe', 'validation':'Fiches et validations',
              'rh':'Points de vigilance RH', 'stagiaire':'Accueil des stagiaires', 'autres':'Mes autres priorités'}
    pool = []
    for key, elements in groupes.items():
        urgent = any(a.get('urgence') in ('retard','urgent') for a in elements)
        pool.append({'id':key, 'titre':titres[key], 'icone':elements[0].get('icone','◈'),
                     'raison':'Échéance ou décision à traiter' if urgent else 'Votre travail en cours',
                     'lignes':[{'titre':a['titre'],'detail':a.get('detail',''),'lien':a.get('lien','')} for a in elements[:3]],
                     'lien':url_for('espace_bp.priorites'), 'action':'Toutes mes priorités',
                     'score':300 if urgent else 140, 'stable':urgent})
    team = equipe_du_jour(conn, user, jour)
    pool.append({'id':'equipe','titre':'Mon équipe aujourd’hui','icone':'◉', 'raison':'Le quotidien de mon secteur',
                 'equipe':team, 'lignes':[], 'score':90, 'stable':False,
                 'lien':url_for('espace_bp.equipe'), 'action':'Voir mon secteur aujourd’hui'})
    agenda = _planificateur(conn, user)
    pool.append({'id':'agenda','titre':'Mon planificateur','icone':'◷','raison':'Mes rendez-vous et mes tâches',
                 'lignes':agenda[:3], 'lien':url_for('planificateur_bp.planificateur'),
                 'action':'Ouvrir mon planificateur','score':160 if agenda else 50, 'stable':bool(agenda)})
    ps = projets(conn, user)
    if ps:
        pool.append({'id':'projets','titre':'Mes projets partagés','icone':'◇', 'raison':'Garder le fil ensemble',
                     'lignes':[{'titre':p['titre'], 'detail':p['fin'] or 'Planning partagé',
                                'lien':url_for('espaces_bp.projet_page', projet_id=p['id'])} for p in ps[:3]],
                     'lien':url_for('espaces_bp.projets'), 'action':'Tous mes projets','score':100, 'stable':False})
    else:
        pool.append({'id':'projets','titre':'Un espace pour vos projets','icone':'◇','raison':'À découvrir',
                     'lignes':[{'titre':'Réunir les bonnes personnes', 'detail':'Documents, étapes et planning dans un espace privé.'}],
                     'lien':url_for('espaces_bp.projets'), 'action':'Découvrir les projets','score':35,'stable':False})
    pages = pages_carte(carte)
    from veille import apercu
    articles = apercu(conn, user)
    if articles is not None:
        pool.append({'id': 'veille', 'titre': 'Veille du centre', 'icone': '◎',
                     'raison': 'Sélection pour votre secteur', 'score': 95 if articles else 30, 'stable': False,
                     'lignes': [{'titre': a['titre'], 'detail': a['source'],
                                 'lien': (url_for('veille_bp.financements', _anchor=f"appel-{a['id']}")
                                          if a.get('radar') else url_for('veille_bp.index', _anchor=f"article-{a['id']}"))}
                                for a in articles] or [{'titre': 'Aucune nouveauté pour le moment.', 'detail': ''}],
                     'lien': url_for('veille_bp.index'), 'action': 'Explorer la veille'})
    decouverte = [('bibliotheque','Bibliothèque du centre','▤','espaces_bp.bibliotheque','Retrouver les textes de référence et les ajouter à vos questions.'),
                  ('paie','Préparer la paie','▦','prepa_paie_bp.prepa_paie','Contrôler les informations dans le circuit habituel.'),
                  ('budget','Budget et suivi','◴','budget_bp.budget_previsionnel','Retrouver vos budgets et leur suivi dans le module complet.'),
                  ('reception','Mes documents à traiter','↓','assistant_bp.assistant','Déposer un PDF original, avec ou sans commentaire.')]
    for key,titre,icone,endpoint,detail in decouverte:
        if endpoint not in pages:
            continue
        score = 80 if (key == 'paie' and 17 <= jour.day <= 24) else 30
        if key == 'budget' and jour.month >= 9:
            score += 20
        pool.append({'id':key,'titre':titre,'icone':icone, 'raison':temporalite(jour)['titre'] if score >= 80 else 'À découvrir',
                     'lignes':[{'titre':detail,'detail':''}], 'lien':pages[endpoint]['lien'],
                     'action':'Ouvrir le module','score':score,'stable':False})
    return sorted(pool, key=lambda b:(-b['score'], b['id']))
