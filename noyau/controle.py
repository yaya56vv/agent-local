"""Le controle des donnees sans source (decision du 28/11/2026).

Avant d'afficher une reponse, le PROGRAMME (pas le modele) verifie que chaque donnee precise de la reponse figure dans
ce que la mission a reellement lu. Cas d'origine (28/11/2026) : un numero de telephone invente et un jour
d'ouverture dit absent alors que la page lue le donnait.

Donnees controlees : telephones, montants (EUR, $), pourcentages, heures, dates, versions, adresses web, temperatures
(°C) et tailles (Mo, Go, To) — ces deux dernieres demandees par l'utilisateur pour les bilans de sante. Laisses de cote : les
nombres sans unite (« 3 magasins »), les durees (« 47 h », « 1 h 27 min ») et les calculs que le programme peut
refaire. Aucun appel au modele : quelques dixiemes de seconde au plus.
"""
import re
import unicodedata
from datetime import date, timedelta

import motifs
from motifs import Motif

MOIS = {m: i for i, m in enumerate("janvier fevrier mars avril mai juin juillet aout septembre octobre novembre "
                                   "decembre".split(), 1)}
MOIS.update({"janv": 1, "fevr": 2, "fev": 2, "avr": 4, "juil": 7, "sept": 9, "oct": 10, "nov": 11, "dec": 12})
_NOMS_MOIS = "|".join(sorted(MOIS, key=len, reverse=True))
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
# en anglais (seance 6f) : mois, jours, « 1st, 2nd, 3rd, 4th »
MOIS_EN = {m: i for i, m in enumerate("january february march april may june july august september october november "
                                      "december".split(), 1)}
MOIS_EN.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
                "nov": 11, "dec": 12})
_NOMS_MOIS_EN = "|".join(sorted(MOIS_EN, key=len, reverse=True))
JOURS_EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_EME = r"(?:st|nd|rd|th)?"
REPERE = " (non vérifié)"
REPERE_MAIN = " (écrit à la main, à vérifier)"   # 8g, libelle choisi par l'utilisateur le 30/11/2026
# taille en Mo selon l'unite (base 1000 ; la base 1024 est essayee aussi a la comparaison)
_UNITES = {"o": 1e-6, "octets": 1e-6, "bytes": 1e-6, "ko": 1e-3, "kb": 1e-3, "kio": 1e-3, "mo": 1, "mb": 1, "mio": 1,
           "go": 1e3, "gb": 1e3, "gio": 1e3, "to": 1e6, "tb": 1e6, "tio": 1e6}
_TAILLE = r"(?:octets|bytes|[kmgt]i?o|[kmgt]b)"
_NOMBRE = r"\d+(?:[ .]\d{3})*(?:[,.]\d+)?"

_RE = {
    # reparation 8 (29/11/2026, fiche « rayon vrac ») : « reglement INCO, article 25 » attribue sans qu'aucune page lue
    # ne le donne. Article de code (L120-2, R. 412-3), article numerote, reglement ou directive (1169/2011), decret.
    "référence": Motif(r"\b(?:art(?:icle|\.)s?\s?)?([lrd])\.?\s?(\d{3,4}-\d+(?:-\d+)?)\b"
                            r"|\bart(?:icle|\.)s?\s?(\d+)\b"
                            r"|\b(?:reglement|directive)s?\s(?:\((?:ue|ce)\)\s)?(?:n°\s?|no\s)?(\d{2,4}/\d{2,4})\b"
                            r"|\bdecret\s(?:n°\s?|no\s)?(\d{2,4}-\d+)\b",
                         r"\b(?:art(?:icle|\.)s?\s?)?([lrd])\.?\s?(\d{3,4}-\d+(?:-\d+)?)\b|\bart(?:icle|\.)s?\s?(\d+)\b|"
                         r"\b(?:regulation|directive)s?\s(?:\((?:eu|ec)\)\s)?(?:no\.?\s)?(\d{2,4}/\d{2,4})\b|"
                         r"\bdecree\s(?:no\.?\s)?(\d{2,4}-\d+)\b"),
    # reparation 8c (29/11/2026) : « Fn + F9 » pour le pave tactile, dit de memoire (la fiche du fabricant donne Fn + F10). Une
    # touche propre a l'ordinateur ne vaut que si une source lue la donne.
    "touche": Motif(r"\bfn\s?\+\s?(f\d{1,2}|[a-z]|echap|esc|suppr|fleche \w+|espace)\b",
                    r"\bfn\s?\+\s?(f\d{1,2}|[a-z]|esc|del|delete|space|(?:up|down|left|right)(?: arrow)?)\b"),
    "téléphone": Motif(r"(?<![\d.])(?:\+33\s?(?:\(0\)\s?)?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\d)",
                         r"(?<![\d.])(?:\+[1-9]\d{0,2}[\s.-]?(?:\(\d{1,4}\)[\s.-]?)?\d{2,4}(?:[\s.-]?\d{2,4}){1,4}|"
                         r"\(\d{3}\)\s?\d{3}[\s.-]\d{4}|\d{3}[.-]\d{3}[.-]\d{4})(?!\d)"),
    "adresse web": Motif(r"\b(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:fr|com|org|net|bzh|eu|io|be|ch)"
                         r"\b(?:/[^\s)\]»,;*|]*)?",
                         r"\b(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:fr|com|org|net|bzh|eu|io|be|ch|uk|us|"
                         r"ca|au|nz|ie|gov|edu|info)\b(?:/[^\s)\]»,;*|]*)?"),
    "montant": Motif(r"(?<![\d,.])\d{1,3}(?:[ .]\d{3})*(?:,\d+|\.\d{1,2})?\s?(?:€|euros?\b|\$|dollars?\b)"
                     r"|[$€]\s?\d+(?:[,.]\d+)?",
                     r"(?<![\d,.])\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?\s?(?:€|£|\$|euros?\b|dollars?\b|pounds?\b|usd\b|"
                     r"eur\b|gbp\b)|[$€£]\s?\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|£\s?\d+(?:\.\d{1,2})?|"
                     r"(?<![\d,.])\d+(?:\.\d{1,2})?\s?(?:£|pounds?\b|usd\b|gbp\b)"),
    "pourcentage": re.compile(r"(?<![\d,.])\d+(?:[,.]\d+)?\s?%"),
    "température": Motif(r"(?<![\d,.])(-?\d+(?:[,.]\d+)?)\s?(?:°\s?c\b|°|\s?degres?\b)",
                          r"(?<![\d,.])(-?\d+(?:[,.]\d+)?)\s?(?:°\s?[cf]\b|\s?degrees?\b)"),
    "taille": Motif(r"(?<![\d,.])(" + _NOMBRE + r")\s?(" + _TAILLE + r")\b",
                    r"(?<![\d,.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?)\s?(" + _TAILLE + r")\b"),
    "date": Motif(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"
                  r"|(?<![\d/.])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d/])"
                  r"|(?<![\d.-])(\d{1,2})[.-](\d{1,2})[.-](\d{4})(?!\d)"
                  r"|(?<![\d,.])(\d{1,2}|1er)\s(" + _NOMS_MOIS + r")\b\.?(?:\s(\d{4}))?",
                  r"\b(" + _NOMS_MOIS_EN + r")\.?\s(\d{1,2})" + _EME + r"\b(?:,?\s(\d{4}))?"
                  r"|(?<![\d,.])(\d{1,2})" + _EME + r"\s(?:of\s)?(" + _NOMS_MOIS_EN + r")\b\.?(?:,?\s(\d{4}))?"),
    # heure avec minutes (13h30, 13:30, 13 h 30) ; sans minutes seulement apres « a, de, des, jusqu'a, vers... », un
    # tiret de plage, ou devant un tiret (« 10h-17h ») : « 47 h » ou « 3 h » seuls sont des durees
    "heure": Motif(r"(?<![\d:.,])([01]?\d|2[0-3])\s?(?:h|:)\s?([0-5]\d)(?!\d|,\d)"
                   r"|(?:\b(?:a|de|des|jusqu'a|vers|avant|apres|entre|et)\s|-\s?)([01]?\d|2[0-3])\s?h\b(?!\s?\d)"
                   r"|(?<![\d:.,])([01]?\d|2[0-3])\s?h(?=\s?-\s?\d)",
                   r"(?<![\d:.,])(1[0-2]|0?[1-9])(?::([0-5]\d))?\s?([ap])\.?m\b\.?"),
    "version": re.compile(r"(?<![\d.,])v?\d+(?:\.\d+){2,3}(?![\d,])|\bv\d+\.\d+\b|(?<=version )\d+\.\d+\b"),
}
_ORDRE = ("référence", "touche", "téléphone", "adresse web", "montant", "pourcentage", "température", "taille", "date", "heure", "version")
# une duree, pas une heure : « 4 jours 1 h 27 », « depuis 2 h 30 », « 1 h 27 min »
_AVANT_DUREE = Motif(r"(?:depuis|pendant|soit|environ|en|uptime|duree|\d\s?j|jours?,?|fonctionnement :?|≈|~)\s?$",
                     r"(?:during|uptime|duration|running|\d\s?d|days?,?|≈|~)\s?$", seul=True)
_LIGNE_MONTANT = Motif(r"€|\$|\beur|prix|tarif|montant|cout|total|budget|salaire|brut|\bnet\b|depense|facture|ttc|\bht\b",
                       r"€|\$|£|\busd|price|cost|amount|total|budget|salary|gross|\bnet\b|expense|spend|bill|invoice|"
                       r"fee|\bvat\b")
_LIGNE_POURCENT = Motif(r"%|pourcent|taux", r"%|percent|rate")
_ECARTS = Motif(r"(\d+)\s(jours?|semaines?)", r"(\d+)\s(days?|weeks?)")
_ECART_TEMPERATURE = Motif(r"\b(ecart|difference)\b|°\s?c? de (plus|moins)\b",
                           r"\b(gap|difference)\b|°\s?[cf]? (more|less|higher|lower)\b")
_PAS_DES_NOMS_EN = {"the", "this", "it", "its", "their", "on", "opening", "hours", "website", "page", "site"}
_APRES_DUREE = Motif(r"^\s?(?:min|mn)\b",
                     r"^\s?(?:mins?|minutes?|hrs?|hours?)\b")
_ABSENCE = Motif(r"ne (?:donne|precise|indique|mentionne|communique|affiche|fournit) (?:pas|aucun)|pas d'horaires?\b|"
                 r"aucun (?:horaire|prix|tarif|numero)|non (?:indique|precise|communique|renseigne)|"
                 r"n'(?:est|sont) pas (?:indique|precise|communique|renseigne)|introuvable|pas trouve",
                 r"does(?:n't| not) (?:give|specify|state|mention|list|show|provide)|no (?:opening )?hours\b|"
                 r"no (?:price|fee|phone number|number)\b|not (?:specified|given|listed|mentioned|stated|provided)|"
                 r"not found|could(?:n't| not) find")


def simple(texte):
    """Minuscules sans accents, CARACTERE PAR CARACTERE : les positions restent celles du texte d'origine (le repere
    « (non verifie) » est place juste apres la donnee)."""
    sortie = []
    for c in texte or "":
        d = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)).lower()
        sortie.append(d[0] if len(d) == 1 else c.lower() if len(c.lower()) == 1 else c)
    return ("".join(sortie).replace(" ", " ").replace("\xa0", " ").replace("–", "-").replace("—", "-")
            .replace("’", "'"))


def _nombre(s):
    s = re.sub(r"[^\d,.]", "", s.replace(" ", ""))
    s = re.sub(r"\.(?=\d{3}(?:\D|$))", "", s).replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


_MILLIERS_EN = re.compile(r"\d,\d{3}(?!\d)")


def _nombre_lu(s):
    """En anglais, « 1,234.56 » : la virgule suivie de trois chiffres separe les milliers. En francais : _nombre."""
    if motifs.anglais() and _MILLIERS_EN.search(s):
        try:
            return float(re.sub(r"[^\d.]", "", s))
        except ValueError:
            return None
    return _nombre(s)


def _anglaise(genre, m):
    """La donnee a ete trouvee par la table anglaise de son motif (ses groupes sont les siens)."""
    return m.re is getattr(_RE[genre], "en", None)


def _cle(genre, m):
    """La valeur normalisee d'une donnee, comparable quelle que soit son ecriture (None = pas une donnee)."""
    s, g = m.group(0), m.groups()
    if genre == "touche":   # « Fn + F10 » = « fn+f10 »
        return "fn+" + g[0]
    if genre == "référence":   # « article L. 120-2 » = « L120-2 » ; « art. 25 » = « article 25 »
        return (g[0] + g[1]) if g[1] else f"article {g[2]}" if g[2] else g[3] or g[4]
    if genre == "téléphone":
        n = re.sub(r"\D", "", s)
        if _anglaise(genre, m):   # « +1 555 123 4567 » = « (555) 123-4567 »
            return None if len(n) < 8 else n[1:] if len(n) == 11 and n.startswith("1") else n
        return "0" + n[2:].lstrip("0") if n.startswith("33") else n
    if genre == "adresse web":
        return re.sub(r"^(https?://)?(www\.)?", "", s).rstrip("/.").split("/")[0]
    if genre in ("montant", "pourcentage"):
        return _nombre_lu(s)
    if genre == "température":
        return _nombre(g[0]) if "-" not in g[0] else -(_nombre(g[0]) or 0)
    if genre == "taille":
        n = _nombre_lu(g[0])
        return None if n is None else n * _UNITES.get(g[1], 1)
    if genre == "heure" and _anglaise(genre, m):   # « 3:30 pm », « 9 am »
        return (int(g[0]) % 12 + (12 if g[2] == "p" else 0)) * 60 + int(g[1] or 0)
    if genre == "heure":
        h = g[0] or g[2] or g[3]
        return int(h) * 60 + int(g[1] or 0)
    if genre == "date" and _anglaise(genre, m):   # « March 3, 2026 », « 3rd of March »
        j, mo = int(g[1] or g[3]), MOIS_EN[g[0] or g[4]]
        return (j, mo) if 1 <= j <= 31 else None
    if genre == "date":
        if g[0]:
            j, mo = int(g[2]), int(g[1])
        elif g[3]:   # en anglais, un mois au-dela de 12 dit l'ordre americain (12/20)
            j, mo = (int(g[4]), int(g[3])) if int(g[4]) > 12 and motifs.anglais() else (int(g[3]), int(g[4]))
        elif g[6]:
            j, mo = int(g[6]), int(g[7])
        else:
            j, mo = (1 if g[9] == "1er" else int(g[9])), MOIS[g[10]]
        return (j, mo) if 1 <= j <= 31 and 1 <= mo <= 12 else None
    return s.lstrip("v")


def _decimales(brut):
    m = re.search(r"[,.](\d+)\s?\D*$", brut.strip())
    return len(m.group(1)) if m and not re.search(r"\d[ .]\d{3}\D*$", brut.strip()) else 0


def donnees(texte):
    """Les donnees risquees d'un texte : (genre, ecriture d'origine, valeur, debut, fin, decimales)."""
    t, pris, res = simple(texte), [], []
    for genre in _ORDRE:
        for m in _RE[genre].finditer(t):
            if any(a < m.end() and m.start() < b for a, b in pris):
                continue
            debut = m.start()
            if genre == "heure":   # le debut de l'heure elle-meme, sans « a » ni le tiret qui la precedent
                debut = m.start(next(i for i in (1, 3, 4) if m.group(i)))
            if genre == "heure" and (_AVANT_DUREE.search(t[max(0, debut - 20):debut])
                                     or _APRES_DUREE.search(t[m.end():m.end() + 5])):
                continue   # une duree
            k = _cle(genre, m)
            if k is not None:
                pris.append((m.start(), m.end()))
                brut = texte[debut:m.end()].strip()
                res.append((genre, brut, k, debut, m.end(), _decimales(brut)))
    return res, t


class Sources:
    """Tout ce que la mission a lu : resultats d'outils, messages de l'utilisateur, souvenirs, fiche,
    exemple, et l'heure et la date donnees a chaque etape (de `debut` a `fin`)."""

    def __init__(self, textes, debut=None, fin=None, crees=()):
        # `crees` : ce que l'agent a ecrit dans un outil de creation reussi. Source pour tout (seance 6), SAUF pour une
        # reference de loi : un texte de loi cite dans un Word n'est pas prouve par ce Word (reparation 8).
        self.references = {k for x in textes for genre, _, k, *_ in donnees(x or "")[0] if genre == "référence"}
        textes = list(textes) + list(crees)
        self.textes = [simple(x) for x in textes if x]
        self.texte = "\n".join(self.textes)
        self.valeurs = {}
        for x in textes:
            for genre, _, k, *_ in donnees(x or "")[0]:
                self.valeurs.setdefault(genre, set()).add(k)
        heures = self.valeurs.setdefault("heure", set())
        for m in re.finditer(r"(?<![\d:.,])([01]?\d|2[0-3])\s?h\b(?!\s?\d)", self.texte):   # « depart 9 h »
            heures.add(int(m.group(1)) * 60)
        self.nombres = [n for n in (_nombre(x) for x in re.findall(r"\d+(?:[,.]\d+)?", self.texte)) if n is not None]
        self._ensemble = set(self.nombres)
        # Un nombre seul ne vaut pour un montant ou un pourcentage que sur une ligne qui en parle (seance 6 du
        # 28/11/2026 : « 25 € » passait grace a un « 25 » quelconque de la consigne, « 120 € » non).
        def sur_les_lignes(motif):
            return {n for ligne in self.texte.splitlines() if motif.search(ligne)
                    for n in (_nombre(x) for x in re.findall(r"\d+(?:[ .]\d{3})*(?:[,.]\d+)?", ligne)) if n is not None}
        self.montants = set(self.valeurs.get("montant", set())) | sur_les_lignes(_LIGNE_MONTANT)
        # un tableau cree par la mission donne ses montants sans « € » sur la ligne (« ["Courses", 86.5] », l'unite est
        # dans l'en-tete) : ses nombres comptent comme montants (seance 6 ; essai reel de la reparation 8)
        self.montants |= {n for x in crees for n in (_nombre(v) for v in re.findall(r"\d+(?:[,.]\d+)?", x or ""))
                          if n is not None}
        self.pourcentages = set(self.valeurs.get("pourcentage", set())) | sur_les_lignes(_LIGNE_POURCENT)
        # temperatures : tous les nombres d'une ligne qui parle de temperature (« 57 °C (min 48, max 92) »)
        self.temperatures = {float(x.replace(",", ".")) for ligne in self.texte.splitlines()
                             if "°" in ligne or "temp" in ligne for x in re.findall(r"-?\d+(?:[,.]\d+)?", ligne)}
        # tailles en Mo ; un tableau donne souvent l'unite dans l'en-tete (« TailleGo LibreGo » puis « 1861,9 1303 ») :
        # tout nombre lu compte donc dans les unites courantes, et les grands nombres nus comme des octets
        self.tailles = (set(self.valeurs.get("taille", set())) | {n / 1e6 for n in self.nombres if n >= 1e6}
                        | {n * f for n in self._ensemble for f in (1, 1e3, 1e6)})
        if debut and fin:
            dates = self.valeurs.setdefault("date", set())
            t = debut
            while t <= fin + timedelta(minutes=1):
                dates.add((t.day, t.month))
                heures.add(t.hour * 60 + t.minute)
                t += timedelta(minutes=1)
        self.annee = (debut or fin or date.today()).year

    def _proche(self, v, candidats, decimales, relatif=0.0):
        marge = 0.5 * 10 ** -decimales + 1e-9
        return any(abs(c - v) <= max(marge, relatif * abs(v)) for c in candidats)

    def connue(self, genre, k, decimales=0):
        if genre == "référence":
            return k in self.references
        valeurs = self.valeurs.get(genre, set())
        if k in valeurs:
            return True
        if genre == "heure":   # 09:23:59 arrondi a 9 h 24
            return any(abs(k - c) <= 1 for c in valeurs)
        if genre == "adresse web":
            return k in self.texte
        if genre == "version":   # 32.0.16 pour 32.0.16.2114
            return k in self.texte or any(isinstance(c, str) and c.startswith(k + ".") for c in valeurs)
        if genre == "montant":
            return k in self.montants
        if genre == "pourcentage":
            return k in self.pourcentages
        if genre == "température":
            return self._proche(k, self.temperatures, decimales)
        if genre == "taille":   # meme taille en base 1000 ou 1024, arrondie comme dans la reponse
            return any(self._proche(k * f, self.tailles, 0, 0.006) for f in (1, 1.024, 1.048576, 1.073741824,
                                                                             1 / 1.024, 1 / 1.048576, 1 / 1.073741824))
        return False

    def calcul(self, genre, k, phrase):
        """Un calcul simple que le programme refait avec ce qui est ecrit dans la meme phrase ou la meme ligne de
        tableau (`phrase`) : date = date lue + N jours ou semaines ; pourcentage, montant = rapport, somme,
        difference ou produit de deux nombres lus ; taille = somme ou difference de deux tailles lues (« utilise =
        total - libre ») ; temperature = ecart entre deux temperatures lues."""
        if genre == "date":
            ecarts = [int(n) * (7 if u.startswith(("semaine", "week")) else 1)
                      for n, u in _ECARTS.findall(phrase)]
            for g2, _, k2, *_ in donnees(phrase)[0]:
                if g2 == "date" and k2 != k and k2 in self.valeurs.get("date", set()):
                    for e in ecarts:
                        try:
                            d = date(self.annee, k2[1], k2[0])
                        except ValueError:
                            continue
                        if any(((d + timedelta(days=s * e)).day, (d + timedelta(days=s * e)).month) == k for s in (1, -1)):
                            return True
            return False
        if genre in ("pourcentage", "montant"):
            ns = [n for n in (_nombre(x) for x in re.findall(r"\d+(?:[ .]\d{3})*(?:[,.]\d+)?", phrase))
                  if n is not None and n in self._ensemble]
            # un calcul ecrit (« 120 + 60 + 25 = 205 € ») ou la somme des montants lus de la ligne
            for expr in re.finditer(r"(\d+(?:[,.]\d+)?(?:\s*[+\-x×*]\s*\d+(?:[,.]\d+)?)+)\s*=\s*(\d+(?:[ .]\d{3})*(?:[,.]\d+)?)",
                                    phrase):
                termes = [_nombre(x) for x in re.findall(r"\d+(?:[,.]\d+)?", expr.group(1))]
                ops = re.findall(r"[+\-x×*]", expr.group(1))
                if None in termes or _nombre(expr.group(2)) != k or not all(t in self._ensemble for t in termes):
                    continue
                total = termes[0]
                for op, t in zip(ops, termes[1:]):
                    total = total + t if op == "+" else total - t if op == "-" else total * t
                if abs(total - k) <= 0.01 * max(k, 1):
                    return True
            if genre == "montant" and len(ns) >= 3 and abs(sum(n for n in ns if n != k) - k) <= 0.01 * k:
                return True
            for a in ns:
                for b in ns:
                    if genre == "pourcentage" and b and (abs(a / b * 100 - k) <= 1 or abs(100 - a / b * 100 - k) <= 1):
                        return True
                    if genre == "montant" and any(abs(r - k) <= 0.01 * k for r in (a * b, a + b, abs(a - b))):
                        return True
            return False
        # Essai reel du 28/11/2026 : avec toutes les tailles ou temperatures lues, presque n'importe quelle valeur est
        # la difference de deux d'entre elles (« 97 °C » invente etait accepte). Les operandes viennent donc de la
        # meme ligne de la reponse, ou la phrase doit parler d'un ecart.
        if genre == "taille":
            lues = [k2 for g2, _, k2, _, _, d2 in donnees(phrase)[0] if g2 == "taille" and self.connue(g2, k2, d2)]
            return any(abs(r - k) <= max(0.006 * k, 0.051 * 10 ** (len(str(int(k))) - 4))
                       for a in lues for b in lues if a != b for r in (a + b, abs(a - b)))
        if genre == "température" and _ECART_TEMPERATURE.search(phrase):
            t = sorted(self.temperatures)[:300]
            return any(abs(abs(a - b) - k) <= 1 for a in t for b in t)
        return False


def _phrase(t, pos):
    """(debut, texte) de la phrase, ou de la case de tableau, qui contient la position `pos`."""
    a = max(t.rfind(". ", 0, pos), t.rfind("\n", 0, pos), t.rfind("|", 0, pos), -1) + 1
    fins = [x for x in (t.find(". ", pos), t.find("\n", pos), t.find("|", pos)) if x != -1]
    return a, t[a:min(fins) if fins else len(t)]


def _ligne(t, pos):
    a = t.rfind("\n", 0, pos) + 1
    b = t.find("\n", pos)
    return t[a:b if b != -1 else len(t)]


def sans_source(texte, sources):
    """Les donnees de `texte` qui ne figurent dans aucune source : liste de (genre, ecriture d'origine, debut, fin).
    Un pourcentage peut aussi etre le rapport de deux nombres lus que la reponse cite ailleurs (« C : 1 303 Go libres
    sur 1 861,9 » puis « encore ~70 % d'espace libre »)."""
    res, t = donnees(texte)
    cites = " ".join(brut for genre, brut, *_ in res if genre in ("taille", "montant"))
    return [(genre, brut, debut, fin) for genre, brut, k, debut, fin, dec in res
            if not sources.connue(genre, k, dec)
            and not sources.calcul(genre, k, _ligne(t, debut) + (" " + cites if genre == "pourcentage" else ""))]


def absences(texte, sources):
    """« L'information manque » alors qu'une page lue la donne (un samedi d'ouverture) : pour chaque phrase qui dit qu'un
    horaire manque, le jour cite et un nom propre de la meme phrase sont cherches ensemble dans une source.
    Liste de (phrase, extrait de la source)."""
    t, res = simple(texte), []
    for m in _ABSENCE.finditer(t):
        debut, phrase = _phrase(t, m.start())
        origine = texte[debut:debut + len(phrase)]   # memes positions (simple garde la longueur)
        noms = {simple(n) for n in re.findall(r"\b[A-ZÉÈÀÂÎÔ][\wéèêàâçîôû-]{2,}", origine)}
        jours = JOURS + (JOURS_EN if motifs.anglais() else ())
        noms -= set(jours) | {"la", "le", "les", "page", "site"} | (_PAS_DES_NOMS_EN if motifs.anglais() else set())
        for jour in (j for j in jours if re.search(rf"\b{j}\b", phrase)):
            motif = re.compile(rf"\b{jour}\b\s?:?\s?(\d{{1,2}}\s?(?:h|:)\s?\d{{0,2}}[^\n]{{0,40}})" if jour in JOURS else
                               rf"\b{jour}s?\b\s?:?\s?(\d{{1,2}}(?::\d{{2}})?\s?(?:h|:|[ap]\.?m)[^\n]{{0,40}})")
            trouve = next((x.group(0).strip() for s in sources.textes for x in motif.finditer(s)
                           if any(n in s[max(0, x.start() - 1500):x.end() + 200] for n in noms)), None)
            if trouve:
                res.append((origine.strip(" .-*"), trouve))
    return res


def liste(manques, faux_absents, dates=(), recopies=()):
    """Le texte donne au modele pour la relecture ciblee (vide = rien a signaler)."""
    lignes = [f"- {brut} ({genre}) : absent de tout ce que tu as lu pendant cette mission"
              + (" ; « fait bien connu » n'est pas une source : retire l'attribution, ou dis que ce texte n'a pas ete "
                 "lu" if genre == "référence" else "") + "." for genre, brut, *_ in manques]
    lignes += [f"- tu dis « {phrase} », or un resultat lu donne : « {extrait} »." for phrase, extrait in faux_absents]
    lignes += [f"- « {brut} » : {explication}." for _, brut, _, _, explication in dates]
    lignes += [f"- « {l.strip()[:120]} » : texte recopie d'AELF, protege. Retire-le : d'AELF, seules les references "
               "se donnent." for l in recopies]
    if not lignes:
        return ""
    return ("\nDONNEES A VERIFIER (controle d'Agent Local, fait par le programme) :\n" + "\n".join(dict.fromkeys(lignes))
            + "\nPour chacune : corrige-la d'apres le resultat brut qui la donne, ou retire-la si aucun resultat ne la "
              "donne. Un calcul de ta part est permis s'il est ecrit dans la phrase (« 10 jours apres le 14/11 »).")


def marquer(reponse, manques, repere=REPERE):
    """Le repere « (non verifie) » juste apres chaque donnee restee sans source, sans rien effacer. Sur un formulaire
    scanne regarde (8g), la donnee lue seulement a l'oeil recoit REPERE_MAIN."""
    for _, _, _, fin in sorted(manques, key=lambda x: x[3], reverse=True):
        if not reponse[fin:fin + len(repere) + 1].strip().startswith(repere.strip()):
            reponse = reponse[:fin] + repere + reponse[fin:]
    return reponse


# ---------- coherence des jours et des dates (seance 5 du 28/11/2026 : « demain mercredi 2 decembre » un samedi 28/11)
_DECALAGES = {"aujourd'hui": 0, "aujourdhui": 0, "ce jour": 0, "demain": 1, "apres-demain": 2, "apres demain": 2,
              "hier": -1, "avant-hier": -2}
_RE_JOUR_DATE = re.compile(rf"\b({'|'.join(JOURS)})\s+(\d{{1,2}}|1er)\s+({_NOMS_MOIS})\b\.?(?:\s+(\d{{4}}))?")
_RE_RELATIF = re.compile(r"\b(apres-demain|apres demain|avant-hier|aujourd'hui|aujourdhui|demain|hier)\b")


def _date_du_texte(jour, mois, annee, maintenant, noms=MOIS):
    """La date ecrite ; sans annee, celle qui tombe le plus pres de maintenant (« 2 janvier » en decembre = l'an
    prochain)."""
    j = 1 if jour == "1er" else int(jour)
    if annee:
        try:
            return date(int(annee), noms[mois], j)
        except ValueError:
            return None
    candidats = []
    for a in (maintenant.year - 1, maintenant.year, maintenant.year + 1):
        try:
            candidats.append(date(a, noms[mois], j))
        except ValueError:
            pass
    return min(candidats, key=lambda d: abs((d - maintenant.date()).days)) if candidats else None


def incoherences(texte, maintenant):
    """Les jours et les dates faux d'un texte, en francais, et en anglais aussi quand Agent Local parle anglais."""
    return _incoherences_fr(texte, maintenant) + (_incoherences_en(texte, maintenant) if motifs.anglais() else [])


_DECALAGES_EN = {"today": 0, "tomorrow": 1, "day after tomorrow": 2, "yesterday": -1, "day before yesterday": -2}
_RE_JOUR_DATE_EN = re.compile(rf"\b(?P<jour>{'|'.join(JOURS_EN)}),?\s+(?:(?P<mois>{_NOMS_MOIS_EN})\.?\s+(?P<n>\d{{1,2}}){_EME}\b"
                              rf"|(?:the\s+)?(?P<n2>\d{{1,2}}){_EME}\s+(?:of\s+)?(?P<mois2>{_NOMS_MOIS_EN})\b\.?)"
                              rf"(?:,?\s+(?P<an>\d{{4}}))?")
_RE_RELATIF_EN = re.compile(r"\b(day after tomorrow|day before yesterday|today|tomorrow|yesterday)\b")


def _incoherences_en(texte, maintenant):
    """« Wednesday, December 2, 2026 » qui n'est pas un mercredi ; « tomorrow is Friday » qui ne l'est pas."""
    t, res, mois = simple(texte), [], list(MOIS_EN)[:12]
    for m in _RE_JOUR_DATE_EN.finditer(t):
        d = _date_du_texte(m["n"] or m["n2"], m["mois"] or m["mois2"], m["an"], maintenant, MOIS_EN)
        if d and JOURS_EN[d.weekday()] != m["jour"]:
            res.append(("jour", texte[m.start():m.end()], m.start(), m.end(),
                        f"{mois[d.month - 1].capitalize()} {d.day}, {d.year} is a {JOURS_EN[d.weekday()].capitalize()}, "
                        f"not a {m['jour'].capitalize()}"))
    for m in _RE_RELATIF_EN.finditer(t):
        attendu = maintenant.date() + timedelta(days=_DECALAGES_EN[m.group(1)])
        jour = re.match(rf"[\s,(]*(?:is |it's |it is |we're |we are )?({'|'.join(JOURS_EN)})\b", t[m.end():m.end() + 40])
        if jour and jour.group(1) != JOURS_EN[attendu.weekday()]:
            fin = m.end() + jour.end()
            res.append(("jour", texte[m.start():fin].strip(), m.start(), fin,
                        f"today is {JOURS_EN[maintenant.weekday()].capitalize()}, {mois[maintenant.month - 1].capitalize()} "
                        f"{maintenant.day}: {m.group(1)} is {JOURS_EN[attendu.weekday()].capitalize()}"))
    return res


def _incoherences_fr(texte, maintenant):
    """Les jours de la semaine faux (« mercredi 2 decembre 2026 » doit etre un mercredi) et les « demain »,
    « aujourd'hui », « hier »... qui ne correspondent pas a la date du programme. Liste de (genre, ecriture d'origine,
    debut, fin, explication)."""
    t, res = simple(texte), []
    for m in _RE_JOUR_DATE.finditer(t):
        d = _date_du_texte(m.group(2), m.group(3), m.group(4), maintenant)
        if d and JOURS[d.weekday()] != m.group(1):
            res.append(("jour", texte[m.start():m.end()], m.start(), m.end(),
                        f"le {d.day} {list(MOIS)[d.month - 1]} {d.year} est un {JOURS[d.weekday()]}, pas un {m.group(1)}"))
    for m in _RE_RELATIF.finditer(t):
        attendu = maintenant.date() + timedelta(days=_DECALAGES[m.group(1)])
        suite = t[m.end():m.end() + 40]
        jour = re.match(rf"[\s,(]*(?:c'est |nous sommes |le |on est )?({'|'.join(JOURS)})\b", suite)
        date_m = _RE_JOUR_DATE.match(suite.lstrip(" ,(")) or re.match(
            rf"[\s,(]*(?:le )?(\d{{1,2}}|1er)\s+({_NOMS_MOIS})\b", suite)
        fin = m.end()
        faux = []
        if jour and jour.group(1) != JOURS[attendu.weekday()]:
            faux.append(f"{m.group(1)}, c'est {JOURS[attendu.weekday()]}")
            fin = m.end() + jour.end()
        if date_m:
            g = date_m.groups()
            d = _date_du_texte(g[1], g[2], g[3], maintenant) if len(g) == 4 else _date_du_texte(g[0], g[1], None, maintenant)
            if d and d != attendu:
                faux.append(f"{m.group(1)}, c'est le {attendu.day} {list(MOIS)[attendu.month - 1]}")
                fin = max(fin, m.end() + date_m.end())
        if faux:
            res.append(("jour", texte[m.start():fin].strip(), m.start(), fin,
                        f"nous sommes le {JOURS[maintenant.weekday()]} {maintenant.day} "
                        f"{list(MOIS)[maintenant.month - 1]} : {faux[0]}"))
    return res


# ---------- dates et montants classes (8g, 30/11/2026 : deux dates de peremption citees dans le
# mauvais ordre par le message Telegram d'une tache) : l'ordre et les « dans les N jours » sont refaits par le
# programme, jamais laisses au modele.
_RE_DATE_COMPLETE = Motif(rf"(?<![\d/.])(\d{{1,2}})/(\d{{1,2}})/(\d{{4}}|\d{{2}})(?![\d/])|(?<!\d)(\d{{4}})-(\d{{2}})-(\d{{2}})(?!\d)"
                          rf"|(?<![\d,.])(\d{{1,2}}|1er)\s({_NOMS_MOIS})\s(\d{{4}})\b",
                          rf"(?<![\d,.])\b({_NOMS_MOIS_EN})\.?\s(\d{{1,2}}){_EME},?\s(\d{{4}})\b"
                          rf"|(?<![\d,.])(\d{{1,2}}){_EME}\s(?:of\s)?({_NOMS_MOIS_EN})\b\.?,?\s(\d{{4}})\b")
_CROISSANT = Motif(r"\b(?:les? plus proches?|la plus proche|le plus tot|la plus tot|les plus tot|en premier|d'abord|"
                   r"les? prochaines?|la prochaine|par ordre chronologique|du plus proche)\b",
                   r"\b(?:the (?:nearest|soonest|earliest|next|closest)|soonest|earliest|first|next|"
                   r"in chronological order|from (?:the )?(?:nearest|soonest|earliest))\b")
_DECROISSANT_DATES = Motif(r"\b(?:les? plus (?:lointaine?s?|tardi(?:f|ve)s?)|la plus lointaine|le plus tard|"
                           r"du plus lointain)\b",
                           r"\b(?:the (?:latest|furthest|farthest)|from (?:the )?(?:latest|furthest|farthest))\b")
_DANS_N_JOURS = Motif(r"\bdans les (\d{1,3}) (?:prochains |prochaines )?jours\b",
                      r"\b(?:within|in|over)(?: the)? (?:next |coming )?(\d{1,3}) days\b")
_AUCUN = Motif(r"\b(?:aucun|aucune|rien|pas de|personne|ne \w+ (?:pas|jamais))\b",
               r"\b(?:no|none|nothing|nobody|not|never)\b|n't\b")
_MONTANT_DECROISSANT = Motif(r"\b(?:le plus cher|la plus chere|les plus chers|le plus eleve|la plus elevee|"
                             r"les plus eleves|le plus gros|la plus grosse|du plus cher|du plus eleve|"
                             r"ordre decroissant)\b",
                             r"\b(?:the most expensive|the highest|the largest|the biggest|from (?:the )?(?:most expensive|"
                             r"highest)|descending order)\b")
_MONTANT_CROISSANT = Motif(r"\b(?:le moins cher|la moins chere|les moins chers|le plus bas|la plus basse|"
                           r"du moins cher|du plus bas|ordre croissant)\b",
                           r"\b(?:the cheapest|the least expensive|the lowest|from (?:the )?(?:cheapest|lowest)|"
                           r"ascending order)\b")


def _dates_completes(t, debut, fin):
    res = []
    for m in _RE_DATE_COMPLETE.finditer(t, debut, fin):
        g = m.groups()
        try:
            if m.re is _RE_DATE_COMPLETE.en:   # « March 3, 2026 », « 3rd of March 2026 »
                d = date(int(g[2] or g[5]), MOIS_EN[g[0] or g[4]], int(g[1] or g[3]))
            elif g[0]:   # en anglais, un mois au-dela de 12 dit l'ordre americain (12/20/2026)
                a, mo, j = int(g[2]) + (2000 if len(g[2]) == 2 else 0), int(g[1]), int(g[0])
                d = date(a, j, mo) if mo > 12 and motifs.anglais() else date(a, mo, j)
            elif g[3]:
                d = date(int(g[3]), int(g[4]), int(g[5]))
            else:
                d = date(int(g[8]), MOIS[g[7]], 1 if g[6] == "1er" else int(g[6]))
        except ValueError:
            continue
        res.append((d, m.start(), m.end()))
    return res


def _ecrite(d):
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def classements(texte, maintenant):
    """Les phrases qui classent des dates ou des montants dans le mauvais ordre, et les « dans les N jours » que les
    dates citees contredisent. Liste de (genre, ecriture d'origine, debut, fin, explication), comme incoherences."""
    t, res, aujourd_hui = simple(texte), [], maintenant.date()
    for p in re.finditer(r"[^.!?\n]+(?:[.!?](?=\S)[^.!?\n]*)*", t):   # une phrase (« 30/06/2027 » ne la coupe pas)
        phrase = p.group(0)
        dates = _dates_completes(t, p.start(), p.end())
        if len(dates) >= 2 and (_CROISSANT.search(phrase) or _DECROISSANT_DATES.search(phrase)):
            sens = 1 if _CROISSANT.search(phrase) else -1
            for (a, _, _), (b, _, fin_b) in zip(dates, dates[1:]):
                if (b - a).days * sens < 0:
                    res.append(("ordre", texte[dates[0][1]:fin_b], dates[0][1], fin_b,
                                f"ordre faux : le {_ecrite(min(a, b))} vient avant le {_ecrite(max(a, b))}"))
                    break
        n = _DANS_N_JOURS.search(phrase)
        if n and dates:
            limite = aujourd_hui + timedelta(days=int(n.group(1)))
            aucun = bool(_AUCUN.search(phrase[:n.start()]))
            for d, debut, fin in dates:
                dedans = aujourd_hui <= d <= limite
                if aucun and dedans:
                    res.append(("ordre", texte[debut:fin], debut, fin,
                                f"le {_ecrite(d)} tombe dans les {n.group(1)} prochains jours (jusqu'au {_ecrite(limite)})"))
                    break
                if not aucun and not dedans and not _CROISSANT.search(phrase) and d >= aujourd_hui:
                    res.append(("ordre", texte[debut:fin], debut, fin,
                                f"le {_ecrite(d)} ne tombe pas dans les {n.group(1)} prochains jours (jusqu'au "
                                f"{_ecrite(limite)})"))
                    break
        if _MONTANT_DECROISSANT.search(phrase) or _MONTANT_CROISSANT.search(phrase):
            montants = [(_nombre_lu(m.group(0)), m.start(), m.end()) for m in _RE["montant"].finditer(t, p.start(), p.end())]
            montants = [x for x in montants if x[0] is not None]
            sens = -1 if _MONTANT_DECROISSANT.search(phrase) else 1
            for (a, _, _), (b, _, fin_b) in zip(montants, montants[1:]):
                if (b - a) * sens < 0:
                    res.append(("ordre", texte[montants[0][1]:fin_b], montants[0][1], fin_b,
                                f"ordre faux : {a:g} et {b:g} ne sont pas classés dans l'ordre annoncé".replace(".", ",")))
                    break
    return res


# ---------- texte protege (28/11/2026 : un refrain recopie depuis AELF, dont les textes sont proteges)
PROTEGES = ("aelf.org",)   # sites dont le texte est protege : jamais recopie, seulement les references
COPIE = 25   # mots d'affilee identiques a une page protegee : une vraie copie, pas une tournure commune


def proteges(texte, pages):
    """Les lignes de la reponse recopiees d'une page protegee (`pages` : textes des resultats d'outils venus d'un site
    de PROTEGES) : une ligne « R/ » dont le texte est sur la page, ou COPIE mots d'affilee de la page (essai reel du 28/11/2026 : avec 12, deux traductions differentes d'un meme
    texte partageaient une suite de mots et la traduction libre etait retiree a tort). Liste de lignes."""
    if not pages:
        return []
    source = " ".join(simple(p) for p in pages)
    source_mots = re.findall(r"\w+", source)
    suites = {" ".join(source_mots[i:i + COPIE]) for i in range(max(0, len(source_mots) - COPIE + 1))}
    res = []
    for ligne in texte.splitlines():
        l = simple(ligne)
        refrain = re.match(r"\W*r\s*/\s*:?\s*(.+)", l)
        if refrain and len(re.findall(r"\w+", refrain.group(1))) >= 2 and \
                " ".join(re.findall(r"\w+", refrain.group(1))) in " ".join(source_mots):
            res.append(ligne)
            continue
        mots = re.findall(r"\w+", l)
        if any(" ".join(mots[i:i + COPIE]) in suites for i in range(max(0, len(mots) - COPIE + 1))):
            res.append(ligne)
    return res


def retirer_proteges(reponse, lignes):
    """Apres la relecture : les lignes protegees restantes sont retirees, avec une mention visible (decision de l'utilisateur
    du 28/11/2026)."""
    if not lignes:
        return reponse
    garde = [l for l in reponse.splitlines() if l not in set(lignes)]
    return "\n".join(garde).rstrip() + "\n\n(Agent Local : texte d'AELF retiré, il est protégé — seules les " \
                                      "références d'AELF peuvent être données.)"
