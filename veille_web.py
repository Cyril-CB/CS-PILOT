"""Lecture bornée de pages et de flux publics, sans cookie ni navigation externe."""
from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPSConnection
import ipaddress
import re
import socket
import time
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

MIO = 1024 ** 2


def _domaine_valide(hote):
    """Contrôler chaque libellé séparément, sans motif imbriqué sur le nom entier."""
    if not hote or len(hote) > 253 or not hote.isascii():
        return False
    parties = hote.split('.')
    suffixe = parties[-1]
    if len(parties) < 2 or not 2 <= len(suffixe) <= 63 or not suffixe.isalpha():
        return False
    return all(1 <= len(partie) <= 63 and partie[0].isalnum() and partie[-1].isalnum()
               and all(c.isalnum() or c == '-' for c in partie) for partie in parties[:-1])


def url_publique(url):
    if (not url or len(url) > 1024 or not url.isascii() or '\\' in url
            or any(ord(c) <= 32 or ord(c) == 127 for c in url)):
        raise ValueError
    p = urlsplit(url)
    if (p.scheme != 'https' or p.netloc.lower() != p.hostname
            or not _domaine_valide(p.hostname)
            or p.hostname.endswith(('.localhost', '.local', '.internal'))):
        raise ValueError
    return p._replace(netloc=p.hostname, fragment='').geturl()


class _Connexion(HTTPSConnection):
    def connect(self):
        # Une seule résolution. Épingler l’adresse vérifiée en conservant SNI et certificat.
        adresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        for adresse in adresses:
            ip = ipaddress.ip_address(adresse[4][0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local:
                raise ValueError
        famille, genre, proto, _, destination = adresses[0]
        with socket.socket(famille, genre, proto) as sock:
            sock.settimeout(self.timeout)
            sock.connect(destination)
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def lire(url, pdf=False):
    limite = (5 if pdf else 2) * MIO
    origine = urlsplit(url_publique(url)).hostname
    debut = time.monotonic()
    for _ in range(3):
        p = urlsplit(url_publique(url))
        if p.hostname != origine:
            raise ValueError
        with closing(_Connexion(origine, timeout=6)) as client:
            chemin = p.path or '/'
            client.request('GET', chemin + ('?' + p.query if p.query else ''),
                           headers={'User-Agent': 'CS-PILOT/1.0 (veille documentaire)'})
            with client.getresponse() as rep:
                if rep.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, rep.getheader('Location', ''))
                    continue
                if rep.status != 200 or (pdf and rep.headers.get_content_type() != 'application/pdf'):
                    raise ValueError
                contenu = bytearray()
                while len(contenu) <= limite and time.monotonic() - debut < 20:
                    bloc = rep.read1(65536)
                    if not bloc:
                        return bytes(contenu), url
                    contenu.extend(bloc)
                raise ValueError
    raise ValueError


def pdf_verifie(url):
    data, _ = lire(url, pdf=True)
    if (not data.startswith(b'%PDF-') or not data.rstrip().endswith(b'%%EOF')
            or b'startxref' not in data or b'/Root' not in data
            or re.search(rb'/(?:JS|JavaScript|Launch|EmbeddedFile|OpenAction|Encrypt|RichMedia)\b', data)):
        raise ValueError
    return data


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.liens = []
        self.href = ''
        self.texte = []
        self.ignore = 0
        self.article = None
        self.paragraphe = False
        self.libelle = ''

    def handle_starttag(self, tag, attrs):
        if tag in ('nav', 'footer', 'script', 'style'):
            self.ignore += 1
        if self.ignore:
            return
        if tag == 'article':
            self.article = []
        if tag == 'p':
            self.paragraphe = True
        if tag == 'a':
            attributs = dict(attrs)
            self.href = attributs.get('href')
            self.libelle = attributs.get('aria-label') or attributs.get('title') or ''
            self.texte = []

    def handle_data(self, data):
        if not self.ignore:
            if self.href:
                self.texte.append(data)
            elif self.paragraphe and self.article is not None and len(self.article) < 20:
                self.article.append(data[:900])

    def handle_endtag(self, tag):
        if tag in ('nav', 'footer', 'script', 'style'):
            self.ignore = max(0, self.ignore - 1)
        if tag == 'article':
            self.article = None
        if tag == 'p':
            self.paragraphe = False
        if tag == 'a' and self.href:
            if len(self.liens) < 1200:
                titre = ' '.join(self.texte).strip() or self.libelle
                self.liens.append((self.href, titre, self.article))
            self.href = ''

    def publications(self):
        for href, titre, paragraphes in self.liens:
            yield href, titre, ' '.join(paragraphes or [])[:900]


def _flux(texte):
    if '<!DOCTYPE' in texte or '<!ENTITY' in texte or '\x00' in texte:
        raise ValueError
    racine = ElementTree.fromstring(texte)
    for element in racine.iter():
        element.tag = element.tag.split('}')[-1]
    for item in racine.iter():
        if item.tag not in ('item', 'entry'):
            continue
        titre = item.findtext('title') or ''
        extrait = item.findtext('description') or item.findtext('summary') or item.findtext('content') or ''
        for lien in item:
            if lien.tag in ('link', 'enclosure') and lien.get('rel', 'alternate') in ('alternate', 'enclosure'):
                yield lien.get('href') or lien.get('url') or lien.text, titre, extrait
        if '<a ' in extrait:
            page = _Page()
            page.feed(extrait[:20000])
            for href, libelle, _ in page.publications():
                if '.pdf' in href.lower():
                    yield href, f'{titre} — {libelle}', extrait


def publications(url):
    data, base = lire(url)
    texte = data.decode('utf-8-sig', 'replace').strip()
    if re.match(r'<(?:\?xml|rss|feed|rdf:RDF)\b', texte):
        liens = _flux(texte)
    else:
        page = _Page()
        page.feed(texte)
        liens = page.publications()
    vus = {base, url}
    for href, titre, extrait in liens:
        if not href or href.startswith('#'):
            continue
        try:
            cible = url_publique(urljoin(base, href))
        except ValueError:
            continue
        titre = ' '.join(titre.split())[:220]
        if urlsplit(cible).path.lower().endswith('.pdf') and (len(titre) < 6 or titre.casefold() == 'télécharger'):
            titre = urlsplit(cible).path.rsplit('/', 1)[-1][:220].replace('-', ' ').replace('_', ' ')
        if len(titre) < 6 or cible in vus:
            continue
        vus.add(cible)
        extrait = ' '.join(re.sub('<[^>]*>', ' ', extrait[:5000]).split())[:900]
        yield cible, titre, extrait
        if len(vus) >= 300:
            break
