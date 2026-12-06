"""Raccordements métier du suivi annuel. Les écritures partagent la transaction appelante."""
import json
import uuid

from budget_suivi import (SuiviRefuse, ajuster, derniers, historiques, montant, montant_prevu,
                         reference_suivi, verifier_revision)


def lien_subvention(conn, subvention_id):
    return conn.execute('''SELECT annee, element_id FROM budget_suivi_subventions
        WHERE subvention_id=?''', (subvention_id,)).fetchone()


def _etat_subvention(subvention, prevu):
    statut = subvention['groupe']
    if statut == 'refusee':
        return 'confirme', 0
    if statut == 'acceptee':
        accorde = montant(subvention['montant_accorde'])
        return ('confirme', accorde) if accorde and accorde > 0 else ('a_completer', None)
    return 'estime', prevu


def _ecrire_subvention(conn, ref, subvention, imputation, auteur, precedent=None):
    contenu = json.loads(ref['donnees'])
    base = {l['id']: l for l in contenu['lignes'] + contenu['elements']}
    etat, valeur = _etat_subvention(subvention, montant_prevu(imputation, base))
    ident = precedent['element_id'] if precedent else None
    source_id = imputation.get('source_id') or f"{subvention['id']}:{uuid.uuid4()}"
    return ajuster(conn, ref['annee'], ref['revision'], auteur, {
        'libelle': subvention['nom'][:500],
        'nature': 'recette', 'compte': imputation['compte'], 'secteur_id': imputation['secteur_id'],
        'initial_id': imputation['initial_id'], 'montant': valeur, 'etat': etat,
        'debut': f"{ref['annee']}-01-01", 'fin': f"{ref['annee']}-12-31",
    }, ident=ident, source={'type': 'subvention', 'id': source_id,
        'part_initiale': imputation.get('part_initiale'),
        'mesures': {'dossier': subvention['id'], 'statut': subvention['groupe'],
                    'notification': subvention['date_notification']}})


def rattacher_subvention(conn, subvention, annee, revision, auteur, form):
    ref = reference_suivi(conn, annee)
    verifier_revision(ref, revision)
    if lien_subvention(conn, subvention['id']):
        raise SuiviRefuse('Ce dossier est déjà rattaché à un exercice. Détachez-le avant de créer un autre lien.')
    contenu = json.loads(ref['donnees'])
    choix = form.get('initial_id', '')
    part = montant(form.get('part_initiale'))
    if choix == 'nouveau':
        if part is not None:
            raise SuiviRefuse('Un nouveau financement a un prévu initial de zéro.')
        imputation = {'initial_id': '', 'compte': form.get('compte', ''),
                      'secteur_id': form.get('secteur_id', '')}
    else:
        ligne = next((l for l in contenu['lignes'] + contenu['elements'] if l['id'] == choix), None)
        if not ligne or not ligne['compte'].startswith('7') or montant(ligne['montant']) < 0:
            raise SuiviRefuse('Choisissez une recette figée ou indiquez que la subvention était imprévue.')
        imputation = {'initial_id': choix, 'compte': ligne['compte'],
                      'secteur_id': ligne['secteur_id'], 'part_initiale': part}
    ident = _ecrire_subvention(conn, ref, subvention, imputation, auteur)
    conn.execute('INSERT INTO budget_suivi_subventions (subvention_id,annee,element_id) VALUES (?,?,?)',
                 (subvention['id'], annee, ident))


def actualiser_subvention(conn, subvention_id, lien, auteur):
    ref = reference_suivi(conn, lien['annee'])
    precedent = derniers(historiques(conn, ref['annee'])).get(lien['element_id'])
    if precedent is None:
        raise SuiviRefuse('Le lien budgétaire de cette subvention doit être vérifié.')
    subvention = conn.execute('SELECT * FROM subventions WHERE id=?', (subvention_id,)).fetchone()
    _ecrire_subvention(conn, ref, subvention, precedent['donnees'], auteur, precedent)


def detacher_subvention(conn, subvention_id, annee, revision, auteur):
    lien = lien_subvention(conn, subvention_id)
    if not lien or lien['annee'] != annee:
        raise SuiviRefuse('Rechargez la fiche. Le rattachement a changé.')
    ref = reference_suivi(conn, annee)
    verifier_revision(ref, revision)
    precedent = derniers(historiques(conn, annee)).get(lien['element_id'])
    if precedent is None:
        raise SuiviRefuse('Le lien budgétaire de cette subvention doit être vérifié.')
    ajuster(conn, annee, revision, auteur, {}, ident=lien['element_id'], annuler=True,
            source={'type': 'subvention', 'id': precedent['donnees']['source_id']})
    conn.execute('DELETE FROM budget_suivi_subventions WHERE subvention_id=?', (subvention_id,))


def contextes_ps(contenu):
    """Retrouve uniquement les simulations EAJE de la référence active."""
    from blueprints.budget import _compute_ps_eaje

    par_compte = {(str(s['secteur_id']), s['compte_num']): s
                  for s in contenu.get('sources', {}).get('budget_ps_simulations', ()) if s['type_ps'] == 'eaje'}
    contextes = {}
    for ligne in contenu['lignes']:
        simulation = par_compte.get((ligne['secteur_id'], ligne['compte']))
        if simulation is None:
            continue
        contexte = {'ligne': ligne, 'donnees': None, 'initial': None}
        try:
            donnees = json.loads(simulation['donnees'])
            mois = donnees.get('mois') if isinstance(donnees, dict) else None
            if (isinstance(mois, list) and len(mois) == 12 and all(isinstance(m, dict) for m in mois)):
                calcul = _compute_ps_eaje(donnees)
                if montant(calcul['total']) == montant(ligne['montant']) == montant(simulation['total']):
                    contexte.update(donnees=donnees, initial=calcul)
        except (ValueError, TypeError):
            pass
        contextes[ligne['id']] = contexte
    return contextes


CHAMPS_PSU = ('heures_facturees', 'heures_realisees', 'participation')


def _simuler_ps(donnees, reels):
    from blueprints.budget import _compute_ps_eaje

    mois = [{**hypothese, **reels[str(i)], 'prev_reel': 'reel'} if str(i) in reels else hypothese
            for i, hypothese in enumerate(donnees['mois'], 1)]
    calcule = _compute_ps_eaje({**donnees, 'mois': mois})
    return {cle: montant(calcule[cle]) for cle in
            ('total', 'ps_prepa', 'bonus_mixite', 'journees_peda', 'bonus_attractivite')} | {
                'psu': montant(calcule['totaux']['psu_participation']),
            }


def enregistrer_reel_ps(conn, ref, revision, ident, form, auteur):
    verifier_revision(ref, revision)
    contexte = contextes_ps(json.loads(ref['donnees'])).get(ident)
    if not contexte or contexte['donnees'] is None:
        raise SuiviRefuse('Rapprochez les douze mois de la simulation PSU du montant initial figé.')
    reels = {}
    mois_valides = {str(n) for n in range(1, 13)}
    for mois in form.getlist('mois_reel'):
        if mois not in mois_valides or mois in reels:
            raise SuiviRefuse('Sélection de mois invalide.')
        valeurs = {cle: montant(form.get(f'{cle}_{mois}')) for cle in CHAMPS_PSU}
        if any(v is None or v < 0 for v in valeurs.values()):
            raise SuiviRefuse('Renseignez les deux volumes horaires et les participations pour chaque mois confirmé. Saisissez zéro explicitement.')
        reels[mois] = valeurs
    precedent = next((e for e in derniers(historiques(conn, ref['annee'])).values()
                      if e['donnees']['source_type'] == 'ps' and e['donnees']['source_id'] == ident), None)
    if not reels:
        if precedent and not precedent['donnees']['annule']:
            ajuster(conn, ref['annee'], revision, auteur, {}, ident=precedent['element_id'],
                    annuler=True, source={'type': 'ps', 'id': ident})
        return
    calcul = _simuler_ps(contexte['donnees'], reels)
    ligne = contexte['ligne']
    annee = ref['annee']
    ajuster(conn, annee, revision, auteur, {
        'libelle': f"PSU et bonus · {ligne['secteur']}", 'nature': 'recette', 'compte': ligne['compte'],
        'secteur_id': ligne['secteur_id'], 'initial_id': ident, 'montant': calcul['total'],
        'etat': 'estime', 'debut': f'{annee}-01-01', 'fin': f'{annee}-12-31',
    }, ident=precedent['element_id'] if precedent else None, source={'type': 'ps', 'id': ident,
        'mesures': {'reels': reels, 'calcul': calcul, 'gel_id': ref['id']}})
