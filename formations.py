"""Règles des demandes, du financement et des pièces de formation."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

import database
from identite_centre import texte
from propositions import MAX_FICHIER, PropositionInvalide, lire_pieces
from stockage_restaure import chemin_relatif_sur

DECISIONS = {'demandee': 'Demandée', 'accord': 'Accord', 'ajournement': 'Ajournement', 'refus': 'Refus'}
ETATS = {'en_cours': 'En cours', 'realisee': 'Réalisée', 'remboursee': 'Remboursée'}
INSCRIPTION = {'devis': 'Devis au nom du centre', 'programme': 'Programme détaillé',
               'convention': 'Convention'}
PRESENCE = {'certificat': 'Certificat de réalisation', 'emargement': 'Feuilles d’émargement'}
PIECES = {**INSCRIPTION, **PRESENCE, 'facture': 'Facture'}


def centimes(valeur, libelle, minimum=0):
    valeur = valeur.strip().replace(',', '.')
    if re.fullmatch(r'[0-9]{1,8}(?:\.[0-9]{1,2})?', valeur):
        nombre = int(Decimal(valeur) * 100)
        if nombre >= minimum:
            return nombre
    raise ValueError(f'{libelle} invalide. Saisissez un nombre à deux décimales au maximum.')


def email_valide(adresse):
    """Contrôler séparément chaque partie de l’adresse, en temps linéaire."""
    if len(adresse) > 254 or not adresse.isascii():
        return False
    local, separateur, domaine = adresse.partition('@')
    if not separateur or not 1 <= len(local) <= 64:
        return False
    if local.startswith('.') or local.endswith('.') or '..' in local:
        return False
    if not all(c.isalnum() or c in ".!#$%&'*+/=?^_~|-" for c in local):
        return False
    labels = domaine.split('.')
    if len(labels) < 2 or not (2 <= len(labels[-1]) <= 63 and labels[-1].isalpha()):
        return False
    return all(1 <= len(label) <= 63 and label[0].isalnum() and label[-1].isalnum()
               and all(c.isalnum() or c == '-' for c in label) for label in labels[:-1])


def valider(form):
    champs = {cle: texte(form.get(cle, ''), taille, nom, requis)
              for cle, taille, nom, requis in (
                  ('intitule', 160, 'L’intitulé', True), ('organisme', 160, 'L’organisme', True),
                  ('lieu', 180, 'Le lieu', True), ('objectifs', 2000, 'Le champ Objectifs', True),
                  ('commentaire', 2000, 'Le commentaire', False), ('email', 254, 'L’e-mail', False))}
    mail = champs['email']
    if mail and not email_valide(mail):
        raise ValueError('Vérifiez l’adresse e-mail ou laissez-la vide.')
    for cle in ('debut', 'fin'):
        try:
            jour = date.fromisoformat(form.get(cle, ''))
            if not 1900 <= jour.year <= 9999 or jour.isoformat() != form[cle]:
                raise ValueError
        except ValueError:
            raise ValueError('Renseignez les dates de début et de fin.') from None
        champs[cle] = jour.isoformat()
    if champs['fin'] < champs['debut']:
        raise ValueError('La fin doit être postérieure ou égale à la date de début.')
    champs['centiemes'] = centimes(form.get('duree', ''), 'Durée', 1)
    champs['centimes'] = centimes(form.get('cout', ''), 'Coût')
    if form.get('hebergement') not in ('oui', 'non'):
        raise ValueError('Précisez le besoin d’hébergement.')
    for cle in ('repas', 'nuits'):
        valeur = '0' if cle == 'nuits' and form['hebergement'] == 'non' else form.get(cle, '')
        if not re.fullmatch('[0-9]{1,5}', valeur) or (cle == 'nuits' and not int(valeur)
                                                     and form['hebergement'] == 'oui'):
            raise ValueError(f'Vérifiez le nombre de {cle}.')
        champs[cle] = int(valeur)
    return champs


def tarif(dossier, effectif, plafond):
    """Calcul en euros par heure et par personne. Comparaison avant arrondi."""
    diviseur = dossier['centiemes'] * effectif
    taux = Decimal(dossier['centimes']) / diviseur
    return (taux.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
            plafond is not None and dossier['centimes'] * 100 > plafond * diviseur)


def attendues(dossier, contact, jour, apres_seulement=False):
    """Les pièces communes sont rattachées à l’organisateur, même non participant."""
    if dossier['decision'] != 'accord' or dossier['etat'] == 'remboursee':
        return []
    recues = contact['pieces']
    communes = contact['user_id'] == dossier['demandeur_id']
    manquent = []
    if (communes and dossier['demander_inscription'] and not apres_seulement
            and not dossier['prise_en_charge_le']):
        manquent.extend(libelle for cle, libelle in INSCRIPTION.items() if cle not in recues)
    if dossier['demander_fin'] and dossier['fin'] < jour:
        if contact['participant'] and not PRESENCE.keys() & recues.keys():
            manquent.append('Certificat de réalisation et/ou feuilles d’émargement')
        if communes and not dossier['facture_compta'] and 'facture' not in recues:
            manquent.append('Facture à déposer ou à remettre à la comptabilité')
    return manquent


def chemin_piece(relatif):
    if not re.fullmatch(r'formations/[a-f0-9]{32}\.pdf', relatif):
        raise ValueError('Référence invalide.')
    return Path(chemin_relatif_sur(database.DATA_DIR, 'documents/' + relatif, 'documents/formations'))


def enregistrer_piece(conn, fichiers, dossier_id, cible, nature, auteur, ecrits):
    if len(fichiers) != 1 or not (fichiers[0].filename or '').lower().endswith('.pdf'):
        raise ValueError('Choisissez un fichier PDF.')
    try:
        piece = lire_pieces(fichiers)[0]
    except PropositionInvalide as exc:
        raise ValueError(next(iter(exc.erreurs.values()))) from exc
    if not piece['contenu'].rstrip().endswith(b'%%EOF') or b'startxref' not in piece['contenu'][-4096:]:
        raise ValueError('Le PDF est incomplet ou illisible.')
    relatif = f"formations/{piece['id']}.pdf"
    chemin = chemin_piece(relatif)
    chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with chemin.open('xb') as sortie:
        ecrits.append(chemin)
        os.chmod(chemin, 0o600)
        sortie.write(piece['contenu'])
        sortie.flush()
        os.fsync(sortie.fileno())
    conn.execute("""INSERT INTO formation_pieces
        (id, formation_id, user_id, nature, nom, fichier_path, taille, sha256, ajoute_par)
        VALUES (?,?,?,?,?,?,?,?,?)""",
        (piece['id'], dossier_id, cible, nature, piece['nom'], relatif,
         piece['taille'], piece['sha256'], auteur))


def lire_piece(piece):
    with chemin_piece(piece['fichier_path']).open('rb') as fichier:
        contenu = fichier.read(MAX_FICHIER + 1)
    if len(contenu) != piece['taille'] or hashlib.sha256(contenu).hexdigest() != piece['sha256']:
        raise ValueError('Document indisponible.')
    return BytesIO(contenu)


def date_fr(iso):
    return date.fromisoformat(iso[:10]).strftime('%d/%m/%Y')


def courrier(dossier, personne, centre):
    """Courrier nominatif préparé pour une remise ou un envoi extérieur à CS PILOT."""
    fichier = BytesIO()
    doc = SimpleDocTemplate(fichier, pagesize=A4, title='Décision de formation', author=centre,
                            leftMargin=58, rightMargin=58, topMargin=55, bottomMargin=50)
    elements = []

    def ajouter(contenu, taille=11, gras=False, droite=False, marge=12):
        style = ParagraphStyle('courrier', fontName='Helvetica-Bold' if gras else 'Helvetica',
                               alignment=2 if droite else 0, fontSize=taille, leading=taille * 1.45,
                               spaceAfter=marge, textColor='#183451' if gras else '#23364A')
        elements.append(Paragraph(escape(contenu).replace('\n', '<br/>'), style))

    ajouter(centre, 16, True)
    ajouter('Direction  /  Formation professionnelle', 10)
    ajouter(f"{personne['prenom']} {personne['nom']}", 11, True, True, 3)
    if personne['adresse']:
        ajouter(personne['adresse'], droite=True)
    ajouter('Le ' + date_fr(dossier['decision_le']), droite=True, marge=25)
    ajouter(f"Demande de formation n° {dossier['id']}  —  {DECISIONS[dossier['decision']]}", 14, True)
    ajouter('Madame, Monsieur,')
    ajouter(f"Votre demande concerne la formation « {dossier['intitule']} » proposée par "
            f"{dossier['organisme']} à {dossier['lieu']}, du {date_fr(dossier['debut'])} "
            f"au {date_fr(dossier['fin'])}.")
    if dossier['decision'] == 'accord':
        ajouter('La direction donne son accord. Vous pouvez désormais vous inscrire à cette formation.', gras=True)
        if dossier['collective']:
            ajouter('Coordonnez votre inscription avec la personne qui organise la session. '
                    'Elle doit déposer une seule fois les pièces communes dans son espace CS PILOT.')
        else:
            ajouter('Merci de déposer les trois documents suivants au format PDF dans votre espace CS PILOT, rubrique Formations.')
        ajouter('1. Le devis impérativement au nom du centre et non à votre nom.\n'
                '2. Le programme détaillé de la formation.\n'
                '3. La convention à faire signer par la direction.')
        ajouter('Une fois la convention signée, renvoyez-la à l’organisme pour confirmer votre inscription.')
    elif dossier['decision'] == 'ajournement':
        ajouter('La direction ajourne sa décision. Merci d’attendre la réponse définitive avant de vous inscrire.')
    else:
        ajouter('Après examen de votre demande, la direction ne peut pas donner son accord pour cette formation.')
    elements.append(Spacer(1, 10))
    ajouter('Veuillez recevoir, Madame, Monsieur, nos salutations distinguées.')
    ajouter('La direction', gras=True, droite=True)
    doc.build(elements)
    fichier.seek(0)
    return fichier
