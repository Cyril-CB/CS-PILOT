"""Lecture de blocs publics et repérage de dates françaises explicites."""
from datetime import date
from html.parser import HTMLParser
import re
import unicodedata


def normaliser(texte):
    simple = unicodedata.normalize('NFKD', texte.casefold())
    return re.sub('[^a-z0-9]+', ' ', ''.join(c for c in simple if not unicodedata.combining(c))).strip()


MOIS = 'janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre'.split()
DATE = re.compile(r'\b(\d{1,2})(?: ?er)? (\d{1,2}|' + '|'.join(MOIS) + r') (20\d\d)\b')
DEBUT = re.compile(r'\b(?:ouverture|ouvrira|mise en ligne de l appel|a partir du|ouvert(?:e)? (?:depuis le|du)|des le)\b')
FIN = re.compile(r'\b(?:cloture|limite|jusqu au|au plus tard|avant le|date butoir|fin des depots)\b')


def _completer_ouverture(t, fin):
    # « Ouverte du mardi 27 octobre au vendredi 12 février 2027 »
    # Une seule année est indiquée. Vérifier aussi les jours de semaine annoncés.
    jours = 'lundi mardi mercredi jeudi vendredi samedi dimanche'.split()
    intervalle = re.search(
        r'\b(?:ouverte?s?|candidatures?|depots?) du (\w+ )?(\d{1,2})(?: ?er)? (\w+) au (\w+ )?'
        r'(\d{1,2})(?: ?er)? (\w+) (20\d\d)\b', t)
    if not intervalle:
        return None
    j1, d1, m1, j2, d2, m2, an = intervalle.groups()
    try:
        dernier = date(int(an), MOIS.index(m2) + 1, int(d2))
        mois = MOIS.index(m1) + 1
        premier = date(dernier.year - int(mois > dernier.month), mois, int(d1))
    except ValueError:
        return None
    if (dernier.isoformat() != fin or premier > dernier
            or (j1 and j1.strip() != jours[premier.weekday()])
            or (j2 and j2.strip() != jours[dernier.weekday()])):
        return None
    return premier.isoformat()


def calendrier(texte):
    """En cas de doute, laisser la date vide. La date de publication ne suffit pas."""
    debut = fin = None
    t = normaliser(texte)
    fermeture = max(t.rfind(m) for m in ('appel a projets est clos', 'appel a projets clos',
                                 'demande de subvention close', 'candidatures closes',
                                 'appel a projet cloture', 'campagne close', 'depots clos'))
    ferme = fermeture >= 0
    precedent = 0
    for m in DATE.finditer(t):
        j, mois, an = m.groups()
        try:
            d = date(int(an), int(mois) if mois.isdigit() else MOIS.index(mois) + 1, int(j))
        except ValueError:
            continue
        contexte = t[max(precedent, m.start() - 85):m.start()]
        precedent = m.end()
        if FIN.search(contexte) or re.search(
                r'(?:ouverte?s?|candidatures?|depots?) du (?:\w+ )?\d{1,2}(?: ?er)? \w+ au (?:\w+ )?$', contexte
        ) or (debut and re.fullmatch(
                r'(au|et le)( (lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche))?', contexte.strip())):
            fin = d.isoformat()
            break
        ouverture = DEBUT.search(contexte)
        if ouverture and 'ouvrira' in ouverture[0] and m.start() > fermeture:
            ferme = False
        if ouverture or re.search(r'(?:^|depots? |candidatures? |dossiers? )du $', contexte):
            debut = d.isoformat()
    if debut and fin and debut > fin:
        debut = fin = None
    if fin and not debut:
        debut = _completer_ouverture(t, fin)
    return debut, fin, ferme


class Blocs(HTMLParser):
    """Isoler le contenu principal et chaque accordéon sans mélanger leurs échéances."""

    def __init__(self):
        super().__init__()
        self.blocs = []
        self.principal = []
        self.ignore = 0
        self.titre = None
        self.fini = False

    def handle_starttag(self, tag, attrs):
        if tag in ('nav', 'footer', 'script', 'style', 'svg'):
            self.ignore += 1
        if self.ignore or self.fini:
            return
        if tag == 'main':
            self.principal.clear()
            self.blocs.clear()
        if tag in ('h1', 'h2', 'h3', 'summary') and len(self.blocs) < 100:
            attr = dict(attrs)
            self.titre = []
            self.ancre = attr.get('id') or ''
            self.accordeon = tag == 'summary' or 'accordion-header' in (attr.get('class') or '')
            self.niveau = tag

    def handle_data(self, data):
        if self.ignore or self.fini:
            return
        if self.titre is not None:
            self.titre.append(data)
        elif self.blocs:
            self.blocs[-1][-1].append(data)
        self.principal.append(data)

    def handle_endtag(self, tag):
        if tag in ('nav', 'footer', 'script', 'style', 'svg'):
            self.ignore = max(0, self.ignore - 1)
        if tag == 'main':
            self.fini = True
        if self.titre is not None and tag == self.niveau:
            titre = ' '.join(' '.join(self.titre).split())[:220]
            self.blocs.append((titre, self.ancre, self.accordeon, self.niveau, []))
            self.titre = None

    def texte(self):
        return ' '.join(' '.join(self.principal).split())[:24000]

    def sections(self, annonce=None):
        accord = any(b[2] for b in self.blocs)
        for i, (titre, ancre, accordeon, niveau, corps) in enumerate(self.blocs):
            if not titre or accord != accordeon:
                continue
            parties = list(corps)
            for sous_titre, _, autre, niveau_suivant, suite in self.blocs[i + 1:]:
                # Les accordéons peuvent contenir des h2 de même niveau que leur titre.
                # Sur une page ordinaire, h1 englobe h2 et h3, et h2 englobe h3.
                if autre or (not accord and niveau_suivant <= niveau):
                    break
                if not accord and annonce and annonce(sous_titre):
                    # Un index ne doit pas hériter de la date de sa première annonce.
                    break
                parties.append(sous_titre)
                parties.extend(suite)
            yield titre, ancre, ' '.join(' '.join(parties).split())[:16000]


def analyser(texte):
    page = Blocs()
    page.feed(texte)
    page.close()
    return page
