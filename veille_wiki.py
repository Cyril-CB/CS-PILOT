"""Tri local des annonces de WikiVilleurbanne, à partir de leur titre."""
import re
from urllib.parse import urlsplit

from radar_web import normaliser

_RESSOURCE = re.compile(r'^(?:guide|fiche pratique|webinaire|formation|appels? a projets?)\b')
_RECRUTEMENT = re.compile(
    r'\b(?:recrute(?:nt)?|recrutons|embauche|postes? a pourvoir|'
    r'offres? (?:d emploi|de stage|en alternance|(?:de|en) service civique)|'
    r'(?:missions?|postes?) (?:de|en) (?:service )?civique)\b'
    r'|^(?:recrutement|stage bac pro)\b'
    r'|^(?:benevolat|benevoles?(?: urgents?)?)$'
    r'|\b(?:recherche(?:nt|ons)?|cherche(?:nt|ons)?|appels? a|devenez|rejoignez)\b'
    r'.{0,85}\b(?:benevoles?|cdi|cdd|tresoriers?|tresorieres?|choristes?)\b'
)
_DON = re.compile(r'\b(?:don (?:de|du|d|pour)|donne|a donner)\b')
_MATERIEL = re.compile(
    r'\b(?:mobilier|equipements?|materiels?|meubles?|chaises?|tables?|armoires?|'
    r'etageres?|fauteuils?|ordinateurs?|ecrans?|imprimantes?|jouets?|livres?|'
    r'appareils?|fournitures?|vaisselle|barnums?)\b'
)


def _est_wiki(url):
    return urlsplit(url).hostname in ('wikilleurbanne.fr', 'www.wikilleurbanne.fr')


def recrutement(url, titre):
    if not _est_wiki(url):
        return False
    texte = normaliser(titre)
    return bool(_RECRUTEMENT.search(texte) and not _RESSOURCE.match(texte))


def don_materiel(url, titre):
    if not _est_wiki(url):
        return False
    texte = normaliser(titre)
    return bool(_DON.search(texte) and _MATERIEL.search(texte)
                and not re.search(r'\b(?:recherche|cherche|appel aux dons)\b', texte))
