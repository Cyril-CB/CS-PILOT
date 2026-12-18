"""Arrêté explicite à partir du BI et projection des comptes saisonnalisés."""
import json
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from budget_initial import repartir
from budget_suivi import (SuiviRefuse, ajuster, ajouter_evenement, comptes_factures,
                         derniers, empreinte, historiques, montant, reference_suivi,
                         texte, verifier_revision)


ZERO = Decimal('0.00')


def ventilations(contenu):
    par_secteur = contenu.get('calcul', {}).get('ventilation', {})
    result = {}
    for ligne in contenu['lignes']:
        if not ligne['compte'].startswith(('6', '86')):
            continue
        calendrier = par_secteur.get(ligne['secteur_id'], {}).get(ligne['compte'], [])
        if len(calendrier) != 12 or any(valeur is None for valeur in calendrier):
            continue
        mois = [montant(valeur) for valeur in calendrier]
        if sum(mois, ZERO) == montant(ligne['montant']):
            result[ligne['id']] = mois
    return result


def dernier_arrete(evenements):
    return next((e['donnees'] for e in reversed(evenements)
                 if e['donnees']['operation'] == 'arrete'), None)


def _codes(conn, contenu):
    from blueprints.budget import _secteur_allowed_codes
    return {sid: _secteur_allowed_codes(conn, int(sid)) for sid in contenu['secteurs']}


def _secteurs_ecriture(codes, code, analytique):
    from blueprints.budget import _code_allowed
    return [sid for sid, autorises in codes.items() if _code_allowed(analytique, code, autorises)]


def preparer_arrete(conn, ref, mois):
    """Lie l'arrêté à l'import BI et au périmètre présentés à la validation."""
    if type(mois) is not int or not 1 <= mois <= 12:
        raise SuiviRefuse('Choisissez un mois de janvier à décembre.')
    annee = ref['annee']
    contenu = json.loads(ref['donnees'])
    codes = _codes(conn, contenu)
    ecritures = conn.execute('''SELECT id, import_id, mois, compte_num, code_analytique, montant
        FROM bilan_fec_donnees WHERE annee=? AND mois BETWEEN 1 AND ?
        AND (compte_num LIKE '6%' OR compte_num LIKE '7%') ORDER BY id''', (annee, mois)).fetchall()
    if not ecritures:
        raise SuiviRefuse('Importez le réalisé BI de l’exercice avant de confirmer l’arrêté.')
    montants = defaultdict(lambda: ZERO)
    a_verifier = defaultdict(int)
    for ligne in ecritures:
        compte = ligne['compte_num']
        secteurs = _secteurs_ecriture(codes, compte, ligne['code_analytique'])
        if len(secteurs) == 1:
            montants[f'{annee}:{secteurs[0]}:{compte}'] += montant(ligne['montant'])
        else:
            a_verifier[(compte, tuple(secteurs))] += 1
    return {
        'operation': 'arrete', 'mois': mois, 'gel_id': ref['id'], 'nb_ecritures': len(ecritures),
        'montants': dict(montants),
        'a_verifier': [{'compte': compte, 'secteurs': list(secteurs), 'nb': nb}
                      for (compte, secteurs), nb in a_verifier.items()],
        'secteurs_sans_codes': [sid for sid, autorises in codes.items() if not autorises],
        'empreinte': empreinte([ref['id'], mois, {sid: sorted(c) for sid, c in codes.items()},
                                 [tuple(l) for l in ecritures]]),
    }


def montant_arrete(arrete, ident, secteur, compte):
    if secteur in arrete['secteurs_sans_codes'] or any(
            a['compte'] == compte and (not a['secteurs'] or secteur in a['secteurs'])
            for a in arrete['a_verifier']):
        return None
    return montant(arrete['montants'].get(ident, ZERO))


def _projection_connue(conn, annee, ident):
    return next((e for e in derniers(historiques(conn, annee)).values()
                 if e['donnees']['source_type'] == 'facture'
                 and e['donnees']['source_id'] == f'compte:{ident}'), None)


def projection_restante(fige, precedent, gel_id, mois):
    mesures = precedent.get('mesures', {}) if precedent and not precedent['annule'] else {}
    repartition = mesures.get('projection_mensuelle')
    if mesures.get('gel_id') == gel_id and repartition is not None:
        return [montant(v) for v in repartition[mois:]]
    return fige[mois:]


def configurer_factures(conn, ref, revision, secteur_id, comptes, auteur):
    verifier_revision(ref, revision)
    contenu = json.loads(ref['donnees'])
    eligibles = ventilations(contenu)
    scope = {l['id'] for l in contenu['lignes'] if secteur_id is None or l['secteur_id'] == secteur_id}
    selection = set(comptes)
    if selection - (eligibles.keys() & scope):
        raise SuiviRefuse('Sélectionnez des comptes du périmètre avec douze mois rapprochés du montant figé.')
    evenements = historiques(conn, ref['annee'])
    actuels = comptes_factures(evenements)
    selection |= actuels - scope
    if selection == actuels:
        return
    for entree in derniers(evenements).values():
        d = entree['donnees']
        compte = f"{ref['annee']}:{d['secteur_id']}:{d['compte']}"
        if not d['annule'] and compte in selection - actuels:
            raise SuiviRefuse('Un compte choisi a déjà un ajustement. Réglez cet ajustement avant de le suivre par les factures.')
    for ident in sorted(actuels - selection):
        precedent = _projection_connue(conn, ref['annee'], ident)
        if precedent and not precedent['donnees']['annule']:
            source = {'type': 'facture', 'id': f'compte:{ident}'}
            actualisee = reference_suivi(conn, ref['annee'])
            ajuster(conn, ref['annee'], actualisee['revision'], auteur, {},
                    ident=precedent['element_id'], annuler=True, source=source)
    actualisee = reference_suivi(conn, ref['annee'])
    ajouter_evenement(conn, actualisee, str(uuid.uuid4()),
                      {'operation': 'comptes_factures', 'comptes': sorted(selection)}, auteur)


def confirmer_arrete(conn, ref, revision, mois, preuve, form, auteur):
    verifier_revision(ref, revision)
    if form.get('confirme') != 'oui':
        raise SuiviRefuse('Confirmez que les imports BI couvrent la période de l’arrêté.')
    journal = historiques(conn, ref['annee'])
    precedent = dernier_arrete(journal)
    if precedent and (mois is None or mois < precedent['mois']):
        raise SuiviRefuse('Choisissez le mois déjà arrêté ou un mois suivant.')
    arrete = preparer_arrete(conn, ref, mois)
    if preuve != arrete['empreinte']:
        raise SuiviRefuse('Les données BI ou leur périmètre ont changé. Préparez à nouveau l’arrêté.')
    contenu = json.loads(ref['donnees'])
    repartitions = ventilations(contenu)
    suivis = comptes_factures(journal)
    if suivis - repartitions.keys():
        raise SuiviRefuse('Vérifiez la ventilation des comptes suivis avant de confirmer.')
    annee = ref['annee']
    for ligne in contenu['lignes']:
        ident = ligne['id']
        if ident not in suivis:
            continue
        reste = montant(form.get(f'reste_{ident}'))
        if mois == 12 and reste not in (None, ZERO):
            raise SuiviRefuse('Après décembre, il ne reste aucun mois à projeter.')
        reprendre_initial = form.get(f'initial_{ident}') == 'oui'
        if reprendre_initial and reste is not None:
            raise SuiviRefuse('Choisissez le nouveau reste prévu ou la reprise de l’initial pour un même compte.')
        deja = _projection_connue(conn, annee, ident)
        ancien = deja['donnees'] if deja else None
        fige = repartitions[ident]
        comparable = ancien and not ancien['annule'] and ancien.get('mesures', {}).get('gel_id') == ref['id']
        projection = projection_restante(fige, ancien if not reprendre_initial else None, ref['id'], mois)
        note = ancien['note'] if comparable and not reprendre_initial and mois < 12 else ''
        if reste is not None and projection:
            poids = {i: abs(v) for i, v in enumerate(fige[mois:])}
            if not any(poids.values()):
                poids = dict.fromkeys(poids, Decimal(1))
            variations = repartir(reste - sum(projection, ZERO), poids)
            projection = [v + variations[i] for i, v in enumerate(projection)]
            note = texte(form.get(f'explication_{ident}', ''))
        reel = montant_arrete(arrete, ident, ligne['secteur_id'], ligne['compte'])
        restant = sum(projection, ZERO)
        valeur = reel + restant if reel is not None else None
        source = {'type': 'facture', 'id': f'compte:{ident}', 'mesures': {
            'mois': mois, 'gel_id': ref['id'], 'reel': reel, 'restant': restant,
            'projection_mensuelle': [None] * mois + projection,
            'prevu_a_date': sum(fige[:mois], ZERO),
        }}
        calculee = reference_suivi(conn, annee)
        ajuster(conn, annee, calculee['revision'], auteur, {
            'libelle': ligne['libelle'] or ligne['compte'], 'nature': 'charge',
            'compte': ligne['compte'], 'secteur_id': ligne['secteur_id'], 'initial_id': ident,
            'montant': valeur, 'etat': 'confirme' if mois == 12 else 'estime',
            'debut': f'{annee}-01-01', 'fin': f'{annee}-12-31',
            'note': note,
        }, ident=deja['element_id'] if deja else None, source=source)
    calculee = reference_suivi(conn, annee)
    if calculee['revision'] != revision or not precedent or empreinte(precedent) != empreinte(arrete):
        ajouter_evenement(conn, calculee, str(uuid.uuid4()), arrete, auteur)


def signaux_factures(conn, ref, suivis, mois):
    """Lecture des écritures locales validées après l'arrêté, affichée à titre indicatif."""
    if not suivis or mois >= 12:
        return {}
    annee = ref['annee']
    contenu = json.loads(ref['donnees'])
    codes = _codes(conn, contenu)
    total = defaultdict(lambda: ZERO)
    pieces = defaultdict(set)
    debut = f'{annee}-{mois + 1:02d}-01'
    fin = f'{annee + 1}-01-01'
    for e in conn.execute('''SELECT e.facture_id, e.date_ecriture, e.compte, e.code_analytique,
        e.debit, e.credit, f.secteur_id FROM ecritures_comptables e
        JOIN factures f ON f.id=e.facture_id WHERE e.statut IN ('validee','exportee')
          AND e.date_ecriture>=? AND e.date_ecriture<? AND e.compte LIKE '6%' ''', (debut, fin)):
        compte = e['compte']
        secteurs = _secteurs_ecriture(codes, compte, e['code_analytique'])
        if not secteurs and e['secteur_id'] is not None and not e['code_analytique']:
            secteurs = [str(e['secteur_id'])]
        if len(secteurs) != 1:
            continue
        ident = f'{annee}:{secteurs[0]}:{compte}'
        if ident not in suivis:
            continue
        try:
            date.fromisoformat(e['date_ecriture'])
            total[ident] += (montant(e['debit']) or ZERO) - (montant(e['credit']) or ZERO)
        except ValueError:
            continue
        pieces[ident].add(e['facture_id'])
    return {ident: {'montant': total[ident], 'nb': len(pieces[ident])} for ident in total}


def etat_mensuel(contenu, lignes, details, evenements, gel_id, confidentiel):
    arrete = dernier_arrete(evenements)
    if arrete is None:
        return None
    secteurs = {l['secteur_id'] for l in lignes}
    comptes = {l['id']: {'secteur_id': l['secteur_id'], 'compte': l['compte'],
                        'libelle': l.get('libelle', ''), 'initial': montant(l['montant']),
                        'variation': ZERO, 'provisoire': False} for l in lignes}
    comptes_hors_budget = set()
    for ident in arrete['montants']:
        _, sid, compte = ident.split(':', 2)
        if sid in secteurs and ident not in comptes:
            comptes_hors_budget.add(ident)
            comptes[ident] = {'secteur_id': sid, 'compte': compte, 'libelle': '',
                              'initial': ZERO, 'variation': ZERO, 'provisoire': False}
    for d in details:
        if d['annule']:
            continue
        ident = f"{contenu['annee']}:{d['secteur_id']}:{d['compte']}"
        ligne = comptes.setdefault(ident, {'secteur_id': d['secteur_id'], 'compte': d['compte'],
                                           'libelle': '', 'initial': ZERO, 'variation': ZERO, 'provisoire': False})
        impact = montant(d['impact'])
        if impact is None:
            ligne['variation'] = None
        else:
            if ligne['variation'] is not None:
                ligne['variation'] += impact
            comptes_hors_budget.discard(ident)
        ligne['provisoire'] |= d['etat'] == 'a_completer'

    anomalies = [a for a in arrete['a_verifier']
                 if (confidentiel and not a['secteurs']) or secteurs.intersection(a['secteurs'])]
    nb_a_verifier = sum(a['nb'] for a in anomalies)
    sans_codes = secteurs.intersection(arrete['secteurs_sans_codes'])
    totaux = dict.fromkeys(('initial', 'reel', 'restant', 'annuel', 'ecart'), ZERO)
    for ident, ligne in comptes.items():
        signe = -1 if ligne['compte'].startswith(('6', '86')) else 1
        reel = montant_arrete(arrete, ident, ligne['secteur_id'], ligne['compte'])
        variation = ligne.pop('variation')
        annuel = (None if variation is None or ident in comptes_hors_budget
                  else ligne['initial'] + signe * variation)
        ecart = variation if annuel is not None else None
        restant = annuel - reel if annuel is not None and reel is not None else None
        ligne.update(reel=reel, annuel=annuel, restant=restant, ecart=ecart,
                     provisoire=ligne['provisoire'] or annuel is None,
                     secteur=contenu['secteurs'][ligne['secteur_id']])
        for cle in ('initial', 'reel', 'restant', 'annuel'):
            if totaux[cle] is not None:
                totaux[cle] = totaux[cle] + signe * ligne[cle] if ligne[cle] is not None else None
        if totaux['ecart'] is not None:
            totaux['ecart'] = totaux['ecart'] + ecart if ecart is not None else None
    if nb_a_verifier or sans_codes:
        totaux['reel'] = totaux['restant'] = None
    return {'mois': arrete['mois'], 'lignes': sorted(comptes.values(), key=lambda l: (l['secteur'], l['compte'])),
            'totaux': totaux, 'nb_a_verifier': nb_a_verifier, 'secteurs_sans_codes': sorted(sans_codes),
            'anomalies': anomalies if confidentiel else [],
            'nb_hors_budget': len(comptes_hors_budget),
            'projection_provisoire': any(l['annuel'] is not None and l['provisoire'] for l in comptes.values()),
            'reference_a_revoir': arrete['gel_id'] != gel_id}
