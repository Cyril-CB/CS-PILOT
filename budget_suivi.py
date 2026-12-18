"""Gel et suivi annuel versionnés. L’appelant détient la transaction d’écriture."""
import hashlib
import io
import json
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from xml.sax.saxutils import escape

from budget_initial import serialisable


class SuiviRefuse(ValueError):
    """Message métier contrôlé, sans données techniques."""


def encoder(value):
    return json.dumps(serialisable(value), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def empreinte(value):
    return hashlib.sha256(encoder(value).encode()).hexdigest()


def montant(value):
    if value is None or value == '':
        return None
    try:
        if isinstance(value, bool) or len(str(value)) > 40:
            raise ValueError
        n = Decimal(str(value).replace(',', '.'))
        if not n.is_finite() or abs(n) > Decimal('999999999.99') or n.as_tuple().exponent < -10:
            raise ValueError
        return n.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    except (ValueError, InvalidOperation):
        raise SuiviRefuse('Montant invalide ou hors limites.') from None


def texte(value, limite=4000):
    if not isinstance(value, str) or len(value) > limite:
        raise SuiviRefuse('Texte invalide ou trop long.')
    return value.strip()


def verifier_initial(conn, annee):
    """Copie les définitifs une seule fois, avec les explications disponibles."""
    from blueprints.budget_initial import _calcul
    from blueprints.budget import _compute_budget_previsionnel
    from budget_initial import preparer_report
    etat, secteurs, _, calcul = _calcul(conn, annee)
    reports, _ = preparer_report(conn, annee, calcul)
    rapprochement = {(p['secteur_id'], p['compte']): p for p in reports}
    lignes, alertes, blocages = [], [], []
    for sid, nom in secteurs.items():
        rows = _compute_budget_previsionnel(conn, 'initial', annee, int(sid))['rows']
        codes = {r['compte_num'] for r in rows}
        for code in calcul['ventilation'].get(sid, {}):
            if code not in codes:
                rows.append({'compte_num': code, 'libelle': code, 'def': None,
                             'temp': None, 'a_recalculer': False, 'commentaire': ''})
        if not rows:
            blocages.append(f'{nom} : aucun compte vérifié. Renseignez les comptes, y compris les zéros explicites.')
        for row in rows:
            code = row['compte_num']
            p = rapprochement.get((sid, code), {})
            retenu = montant(row['def'])
            proposition = montant(p.get('montant', row.get('temp')))
            etats = []
            if retenu is None:
                blocages.append(f'{nom} / {code} : montant définitif manquant.')
                etats.append('À compléter')
            if row.get('a_recalculer'):
                blocages.append(f'{nom} / {code} : calcul à actualiser dans le tableau budgétaire.')
                etats.append('Calcul à actualiser')
            if proposition != retenu:
                etats.append('Proposition différente du retenu')
            if p.get('motif'):
                etats.append(p['motif'])
            elif not p:
                etats.append('Montant du tableau conservé')
            lignes.append({'id': f'{annee}:{sid}:{code}', 'secteur_id': sid, 'secteur': nom,
                           'compte': code, 'libelle': row['libelle'], 'montant': retenu,
                           'proposition': proposition, 'commentaire': row.get('commentaire', ''),
                           'controle': etats})
    if etat['lignes'] and not calcul['complet']:
        blocages.extend(a['message'] for a in calcul['alertes'])
    if not lignes:
        blocages.append('Aucun montant initial à figer.')
    # Capture les méthodes, taux et simulations historiques sans modifier le lot 1.
    sources = {}
    for table in ('budget_prev_saisies', 'budget_parametres', 'budget_modes_comptes',
                  'budget_paie_simulations', 'budget_ps_simulations', 'budget_fiches_travail'):
        sources[table] = [dict(r) for r in conn.execute(
            f"SELECT * FROM {table} WHERE annee=? AND type_budget='initial' ORDER BY secteur_id", (annee,))]
    # Les éléments détaillés ne deviennent des bases d'écart que si leur somme
    # concorde avec le définitif retenu. Une divergence manuelle ne s'invente pas
    # une ventilation : le compte entier reste alors le seul lien disponible.
    elements = {}
    for detail in calcul['lignes']:
        for sid, mois in detail['secteurs'].items():
            parent = f"{annee}:{sid}:{detail['compte']}"
            ligne = next((l for l in lignes if l['id'] == parent), None)
            proposition = rapprochement.get((sid, detail['compte']), {}).get('montant')
            if ligne is None or ligne['montant'] is None or montant(proposition) != ligne['montant'] or any(v is None for v in mois):
                continue
            ident = f"{parent}:{detail['id']}"
            element = elements.setdefault(ident, {'id': ident, 'parent_id': parent,
                'ligne_initiale_id': detail['id'], 'secteur_id': sid,
                'secteur': secteurs[sid], 'compte': detail['compte'],
                'libelle': detail['libelle'], 'montant': Decimal(0)})
            element['montant'] += sum((montant(v) for v in mois), Decimal(0))
    contenu = serialisable({'annee': annee, 'secteurs': secteurs, 'lignes': lignes,
        'construction': etat, 'calcul': calcul, 'sources': sources, 'elements': list(elements.values()),
        'alertes': alertes, 'blocages': blocages})
    return {**contenu, 'empreinte': empreinte(contenu)}


def figer(conn, annee, reference, auteur, motif, confirme):
    if confirme is not True:
        raise SuiviRefuse('Confirmez la vérification de l’exercice complet et de tous les secteurs.')
    motif = texte(motif, 500)
    if not motif:
        raise SuiviRefuse('Indiquez le motif du gel ou de sa correction.')
    controle = verifier_initial(conn, annee)
    if reference != controle['empreinte']:
        raise SuiviRefuse('Le budget a changé. Rechargez et vérifiez avant de figer.')
    if controle['blocages']:
        raise SuiviRefuse('Le gel est bloqué : complétez les montants et actualisez les calculs signalés.')
    precedent = conn.execute('SELECT * FROM budget_gels WHERE annee=? ORDER BY version DESC LIMIT 1', (annee,)).fetchone()
    if precedent and precedent['empreinte'] == reference:
        raise SuiviRefuse('Cette référence est déjà figée.')
    ident = str(uuid.uuid4())
    conn.execute('INSERT INTO budget_gels (id,annee,version,donnees,empreinte,motif,auteur) VALUES (?,?,?,?,?,?,?)',
                 (ident, annee, precedent['version'] + 1 if precedent else 1, encoder(controle), reference, motif, auteur))
    # Une correction crée une version, mais ne déplace JAMAIS le suivi existant.
    conn.execute('INSERT OR IGNORE INTO budget_suivis (annee,gel_id) VALUES (?,?)', (annee, ident))
    return ident


def reference_suivi(conn, annee):
    row = conn.execute('''SELECT s.revision, g.* FROM budget_suivis s
        JOIN budget_gels g ON g.id=s.gel_id WHERE s.annee=?''', (annee,)).fetchone()
    if row is None:
        raise SuiviRefuse('Figez d’abord une référence annuelle complète.')
    return dict(row)


def historiques(conn, annee):
    return [{**dict(r), 'donnees': json.loads(r['donnees'])} for r in conn.execute(
        'SELECT * FROM budget_evenements WHERE annee=? ORDER BY revision', (annee,))]


def derniers(events):
    result = {}
    for event in events:
        if event['donnees']['operation'] == 'ajustement':
            result[event['element_id']] = event
    return result


def verifier_revision(ref, value):
    if type(value) is not int or value != ref['revision']:
        raise SuiviRefuse('Page périmée : rechargez le suivi avant de réessayer.')


def ajouter_evenement(conn, ref, ident, donnees, auteur):
    revision = ref['revision'] + 1
    conn.execute('INSERT INTO budget_evenements (annee,element_id,revision,donnees,auteur) VALUES (?,?,?,?,?)',
                 (ref['annee'], ident, revision, encoder(donnees), auteur))
    conn.execute('UPDATE budget_suivis SET revision=? WHERE annee=?', (revision, ref['annee']))


def montant_prevu(donnees, base):
    part = donnees.get('part_initiale')
    if part is not None:
        return montant(part)
    ligne = base.get(donnees['initial_id'])
    return montant(ligne['montant']) if ligne else Decimal(0)


def _verifier_lien(donnees, base, autres):
    lien = donnees['initial_id']
    if not lien:
        return
    initial = base.get(lien)
    if initial is None or initial['secteur_id'] != donnees['secteur_id'] or initial['compte'] != donnees['compte']:
        raise SuiviRefuse('Le lien prévu doit appartenir au même secteur et au même compte.')

    part = donnees.get('part_initiale')
    total_parts = montant(part) if part is not None else Decimal(0)
    for autre in autres:
        autre_lien = autre['initial_id']
        autre_base = base.get(autre_lien)
        if autre['annule'] or autre_base is None:
            continue
        if autre_lien == lien and part is not None and autre.get('part_initiale') is not None:
            total_parts += montant(autre['part_initiale'])
        elif (autre_lien == lien or autre_base.get('parent_id') == lien
              or initial.get('parent_id') == autre_lien):
            raise SuiviRefuse('Ce montant prévu est déjà suivi. Modifiez son ajustement pour éviter un double impact.')
    if part is not None and total_parts > montant(initial['montant']):
        raise SuiviRefuse('Les parts rattachées dépassent le montant figé du compte.')


def _identite_source(source, ident, ancien, actifs):
    type_source = source.get('type') if isinstance(source, dict) else None
    if type_source not in ('subvention', 'facture', 'contrat', 'ij', 'ps'):
        raise SuiviRefuse('Rattachement de source invalide.')
    source_id = texte(source.get('id', ''), 200)
    if not source_id:
        raise SuiviRefuse('Identifiant de source manquant.')
    if ancien and ancien['source_type'] != 'manuel' and (type_source, source_id) != (
            ancien['source_type'], ancien['source_id']):
        raise SuiviRefuse('La source stable d’un élément déjà raccordé ne peut pas être remplacée.')
    if any(cle != ident and e['donnees'].get('source_type') == type_source
           and e['donnees'].get('source_id') == source_id for cle, e in actifs.items()):
        raise SuiviRefuse('Cette source est déjà rattachée à un élément stable.')
    return type_source, source_id


def ajuster(conn, annee, revision, auteur, data, ident=None, annuler=False, source=None,
            justificatif_id=None):
    """Une révision remplace l'impact. Seuls les services métier fournissent une source."""
    ref = reference_suivi(conn, annee)
    verifier_revision(ref, revision)
    evenements = historiques(conn, annee)
    actifs = derniers(evenements)
    precedent = actifs.get(ident) if isinstance(ident, str) else None
    if ident and precedent is None:
        raise SuiviRefuse('Ajustement introuvable dans cet exercice.')
    ancien = precedent['donnees'] if precedent else None
    if ancien and ancien['source_type'] != 'manuel' and source is None:
        raise SuiviRefuse('Cet élément est piloté par sa source.')
    type_source, source_id = (_identite_source(source, ident, ancien, actifs)
                              if source is not None else ('manuel', None))
    if annuler:
        if not ancien or ancien['annule']:
            raise SuiviRefuse('Ajustement absent ou déjà annulé.')
        d = {**ancien, 'annule': True}
    else:
        if not isinstance(data, dict):
            raise SuiviRefuse('Saisie invalide.')
        d = {k: texte(data.get(k, ''), 500 if k == 'libelle' else 4000)
             for k in ('libelle', 'note', 'justificatif')}
        if not d['libelle']:
            raise SuiviRefuse('Renseignez un libellé.')
        nature = data.get('nature')
        compte = texte(data.get('compte', ''), 20)
        sid = str(data.get('secteur_id', ''))
        contenu = json.loads(ref['donnees'])
        if nature not in ('charge', 'recette') or not compte.isdigit() or not compte.startswith('6' if nature == 'charge' else '7'):
            raise SuiviRefuse('Choisissez un compte de classe 6 pour une charge ou 7 pour une recette.')
        if sid not in contenu['secteurs']:
            raise SuiviRefuse('Secteur absent de la référence annuelle.')
        comptes_figes = {l['compte'] for l in contenu['lignes']}
        if compte not in comptes_figes and not conn.execute('SELECT 1 FROM plan_comptable_general WHERE compte_num=?', (compte,)).fetchone():
            raise SuiviRefuse('Choisissez un compte du plan général.')
        try:
            debut, fin = date.fromisoformat(data.get('debut', '')), date.fromisoformat(data.get('fin', ''))
            if debut.year != annee or fin.year != annee or debut > fin:
                raise ValueError
        except (ValueError, TypeError):
            raise SuiviRefuse('La période doit appartenir à l’exercice, dans l’ordre début puis fin.') from None
        valeur = montant(data.get('montant'))
        etat = data.get('etat')
        if etat not in ('estime', 'confirme', 'a_completer'):
            raise SuiviRefuse('État invalide.')
        lien = texte(data.get('initial_id', ''), 150)
        base = {l['id']: l for l in contenu['lignes'] + contenu['elements']}
        if valeur is not None and valeur < 0 and not lien:
            raise SuiviRefuse('Saisissez un montant positif pour un élément nouveau ; la nature détermine le signe de l’impact.')
        if ancien and (sid != ancien['secteur_id'] or compte != ancien['compte']):
            raise SuiviRefuse('Pour changer le secteur ou le compte, annulez puis créez un nouvel ajustement.')
        d.update(operation='ajustement', nature=nature, compte=compte, secteur_id=sid,
                 debut=debut.isoformat(), fin=fin.isoformat(), montant=valeur,
                 etat='a_completer' if valeur is None else etat, initial_id=lien,
                 annule=False, source_type=type_source, source_id=source_id,
                 remplace_revision=precedent['revision'] if source is not None and precedent else None)
        if source is not None:
            if source.get('mesures') is not None:
                d['mesures'] = source['mesures']
            part = montant(source.get('part_initiale'))
            if part is not None:
                if type_source != 'subvention' or part <= 0 or lien not in base or 'parent_id' in base[lien]:
                    raise SuiviRefuse('Une part positive peut être rattachée à un compte de subvention entier.')
                d['part_initiale'] = part
        elif justificatif_id or (ancien and ancien.get('justificatif_id')):
            d['justificatif_id'] = justificatif_id or ancien['justificatif_id']
        _verifier_lien(d, base, (e['donnees'] for cle, e in actifs.items() if cle != ident))
        if source is None and f'{annee}:{sid}:{compte}' in comptes_factures(evenements):
            raise SuiviRefuse('Utilisez l’arrêté mensuel pour réviser le reste prévu de ce compte suivi par les factures.')
        if ancien and source is not None:
            avant = {**ancien, 'remplace_revision': d['remplace_revision']}
            if encoder(avant) == encoder(d):
                return ident
    ident = ident or str(uuid.uuid4())
    ajouter_evenement(conn, ref, ident, d, auteur)
    return ident


def changer_reference(conn, annee, revision, gel_id, auteur, motif):
    ref = reference_suivi(conn, annee)
    verifier_revision(ref, revision)
    cible = conn.execute('SELECT * FROM budget_gels WHERE id=? AND annee=?', (gel_id, annee)).fetchone()
    motif = texte(motif, 500)
    if not cible or cible['id'] == ref['id'] or not motif:
        raise SuiviRefuse('Choisissez une autre version du même exercice et indiquez le motif.')
    contenu = json.loads(cible['donnees'])
    comptes = {l['id']: l for l in contenu['lignes'] + contenu['elements']}
    evenements = historiques(conn, annee)
    actifs = derniers(evenements)
    for ident, e in actifs.items():
        d = e['donnees']
        if not d['annule'] and (d['secteur_id'] not in contenu['secteurs'] or (d['initial_id'] and d['initial_id'] not in comptes)):
            raise SuiviRefuse('La nouvelle référence ne couvre pas tous les ajustements. Annulez les éléments concernés avant de changer.')
        if not d['annule'] and d.get('part_initiale') is not None:
            _verifier_lien(d, comptes, (a['donnees'] for cle, a in actifs.items() if cle != ident))
    from budget_suivi_mensuel import ventilations
    if comptes_factures(evenements) - ventilations(contenu).keys():
        raise SuiviRefuse('La nouvelle référence doit ventiler les comptes suivis par les factures.')
    comptes_ps = {e['donnees']['initial_id'] for e in actifs.values()
                  if e['donnees']['source_type'] == 'ps' and not e['donnees']['annule']}
    if comptes_ps:
        from budget_suivi_sources import contextes_ps
        ps_valides = {ident for ident, c in contextes_ps(contenu).items() if c['initial']}
        if comptes_ps - ps_valides:
            raise SuiviRefuse('La nouvelle référence doit rapprocher les simulations PSU suivies de leurs comptes figés.')
    ajouter_evenement(conn, ref, str(uuid.uuid4()), {'operation': 'reference', 'avant': ref['id'],
                      'apres': gel_id, 'motif': motif}, auteur)
    conn.execute('UPDATE budget_suivis SET gel_id=? WHERE annee=?', (gel_id, annee))


def comptes_factures(evenements):
    for event in reversed(evenements):
        if event['donnees']['operation'] == 'comptes_factures':
            return set(event['donnees']['comptes'])
    return set()


def suivi(conn, annee, secteur_id=None, confidentiel=True, revision_arrete=None):
    ref = reference_suivi(conn, annee)
    evenements = historiques(conn, annee)
    if revision_arrete is not None:
        arrete = next((e for e in evenements if e['revision'] == revision_arrete
                       and e['donnees']['operation'] == 'arrete'), None)
        if arrete is None:
            raise SuiviRefuse('Arrêté introuvable pour cet exercice.')
        gel = conn.execute('SELECT * FROM budget_gels WHERE annee=? AND id=?',
                           (annee, arrete['donnees']['gel_id'])).fetchone()
        if gel is None:
            raise SuiviRefuse('La référence de cet arrêté est indisponible.')
        ref = {**dict(gel), 'revision': revision_arrete}
        evenements = [e for e in evenements if e['revision'] <= revision_arrete]
    contenu = json.loads(ref['donnees'])
    sid = str(secteur_id) if secteur_id is not None else None
    secteurs = {s: n for s, n in contenu['secteurs'].items() if sid is None or s == sid}
    if sid is not None and sid not in secteurs:
        raise SuiviRefuse('Secteur absent de cette référence.')
    lignes = [dict(l) for l in contenu['lignes'] if l['secteur_id'] in secteurs]
    base = {l['id']: l for l in contenu['lignes'] + contenu['elements']}
    details, incomplets, rubriques = [], 0, {}
    initial = sum((montant(l['montant']) * (-1 if l['compte'].startswith(('6', '86')) else 1) for l in lignes), Decimal(0))
    impact = Decimal(0)
    for ident, e in derniers(evenements).items():
        d = e['donnees']
        if d['secteur_id'] not in secteurs:
            continue
        prevu = montant_prevu(d, base)
        courant = montant(d['montant'])
        if d['source_type'] == 'subvention' and d['etat'] == 'estime':
            courant = prevu
        delta = Decimal(0) if d['annule'] else None if courant is None else (courant - prevu) * (-1 if d['nature'] == 'charge' else 1)
        if not d['annule'] and (delta is None or d['etat'] == 'a_completer'):
            incomplets += 1
        impact += delta or Decimal(0)
        rubrique = rubriques.setdefault(d['compte'][:2], {'impact': Decimal(0), 'incomplet': False})
        rubrique['impact'] += delta or Decimal(0)
        rubrique['incomplet'] |= not d['annule'] and (delta is None or d['etat'] == 'a_completer')
        historique = [dict(h) for h in evenements if h['element_id'] == ident]
        detail = {**d, 'id': ident, 'revision': e['revision'], 'date': e['date'], 'auteur': e['auteur'],
                  'prevu': prevu, 'courant': courant, 'impact': delta, 'historique': historique}
        if not confidentiel:
            # Aucun texte libre, auteur ni détail RH n'est exposé aux responsables,
            # y compris dans l'historique et les PDF.
            detail.update(libelle='Ajustement ' + d['compte'], note='', justificatif='', auteur=None,
                          source_id=None)
            detail.pop('justificatif_id', None)
            detail.pop('mesures', None)
            detail['historique'] = [{'revision': h['revision'], 'date': h['date'],
                'donnees': {k: h['donnees'][k] for k in ('montant', 'etat', 'annule', 'source_type')}} for h in historique]
        details.append(detail)
    if not confidentiel:
        lignes = [{k: l[k] for k in ('id', 'secteur_id', 'secteur', 'compte', 'montant')} for l in lignes]
    changements = [e for e in evenements if e['donnees']['operation'] == 'reference'] if confidentiel else []
    types_actifs = {d['source_type'] for d in details if not d['annule']}
    suivis = comptes_factures(evenements)
    if any(l['id'] in suivis for l in lignes):
        types_actifs.add('facture')
    from budget_suivi_mensuel import etat_mensuel
    mensuel = etat_mensuel(contenu, lignes, details, evenements, ref['id'], confidentiel)
    return serialisable({'annee': annee, 'secteurs': secteurs, 'secteur_id': sid,
        'gel_id': ref['id'], 'version': ref['version'], 'date_gel': ref['date'], 'revision': ref['revision'],
        'date': evenements[-1]['date'] if evenements else ref['date'], 'initial': initial,
        'impact': impact, 'courant': initial + impact, 'incomplets': incomplets,
        'lignes': lignes, 'elements': [l for l in contenu['elements'] if l['secteur_id'] in secteurs] if confidentiel else [], 'details': details, 'rubriques': rubriques, 'changements': changements,
        'tous_secteurs': contenu['secteurs'] if confidentiel else secteurs,
        'sources': {label: ('Raccordée' if cle in types_actifs else 'Non connectée') for cle, label in
                    (('subvention', 'Subventions'), ('facture', 'Factures'), ('ps', 'Crèches'),
                     ('contrat', 'Contrats'), ('ij', 'IJ'))},
        'mensuel': mensuel,
        'construction': contenu['construction'] if confidentiel else None})


def pdf_suivi(data, detail=False):
    """PDF autonome ; les octets sont archivés au moment de l'instantané."""
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    def p(value):
        return Paragraph(escape(str(value)), styles['BodyText'])
    story = [Paragraph('Suivi budgétaire · ' + str(data['annee']), styles['Title']),
             p(f"Instantané {data['instantane_date']} · référence v{data['version']} · révision {data['revision']}"),
             p('Secteurs : ' + ', '.join(data['secteurs'].values())),
             p(f"Résultat initial : {data['initial']} € ; impacts connus : {data['impact']} € ; courant : {data['courant']} €"),
             p(f"Ajustements à compléter : {data['incomplets']}. Les totaux sont provisoires si ce nombre est non nul."),
             p('Sources · ' + ' · '.join(f'{source} {etat.lower()}' for source, etat in data['sources'].items())),
             Spacer(1, 5*mm)]
    rows = [[p('Rubrique'), p('Impact connu (€)')]]
    rows += [[p(k), p(v['impact'] + (' · à compléter' if v['incomplet'] else ''))] for k, v in sorted(data['rubriques'].items())]
    table = Table(rows, colWidths=[80*mm, 90*mm], repeatRows=1)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef2f6')), ('VALIGN',(0,0),(-1,-1),'TOP')]))
    story.append(table)
    if data.get('mensuel'):
        mois = data['mensuel']
        def eur(v):
            return f'{v} €' if v is not None else 'À vérifier'
        story.append(Paragraph(f"État mensuel · {data['annee']}-{mois['mois']:02d}", styles['Heading2']))
        t = mois['totaux']
        story.append(p(f"Initial {eur(t['initial'])} · réalisé BI {eur(t['reel'])} · reste prévu {eur(t['restant'])} "
                       f"· projection annuelle {eur(t['annuel'])} · écart {eur(t['ecart'])}"))
        if mois['reference_a_revoir']:
            story.append(p('L’arrêté demande une nouvelle confirmation depuis le changement de référence.'))
        if mois.get('projection_provisoire'):
            story.append(p('La projection comprend des montants encore à compléter.'))
        if mois['nb_a_verifier'] or mois['secteurs_sans_codes'] or mois['nb_hors_budget']:
            story.append(p(f"{mois['nb_a_verifier']} écriture(s) BI à rapprocher · "
                           f"{len(mois['secteurs_sans_codes'])} secteur(s) sans imputation · "
                           f"{mois['nb_hors_budget']} compte(s) sans projection."))
        if detail:
            for l in mois['lignes']:
                story.append(p(f"{l['secteur']} · {l['compte']} · initial {eur(l['initial'])} "
                               f"· réalisé BI {eur(l['reel'])} · reste {eur(l['restant'])} "
                               f"· projection {eur(l['annuel'])} · écart {eur(l['ecart'])}"))
    if detail:
        story.append(Paragraph('Montants initiaux retenus', styles['Heading2']))
        for l in data['lignes']:
            story.append(p(f"{l['secteur']} · {l['compte']} : {l['montant']} €"))
        for d in data['details']:
            story += [Paragraph(escape(d['libelle']), styles['Heading2']),
                p(f"{data['secteurs'][d['secteur_id']]} · {d['compte']} · {d['debut']} au {d['fin']} · {d['etat']}"),
                p(f"Prévu {d['prevu']} € · courant {d['courant'] if d['courant'] is not None else 'À compléter'} € · impact {d['impact'] if d['impact'] is not None else 'À compléter'} € · origine {d['source_type']} · annulé : {d['annule']}"),
                p(d['note']), p(d['justificatif'])]
            for h in d['historique']:
                story.append(p(f"Révision {h['revision']} · {h['date']} · {encoder(h['donnees'])}"))
        for e in data['changements']:
            story.append(p('Changement de référence : ' + encoder(e)))
    SimpleDocTemplate(buffer, title='Instantané budgétaire', author='CS-PILOT').build(story)
    return buffer.getvalue()
