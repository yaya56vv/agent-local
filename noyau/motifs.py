"""Les motifs a deux tables (decision de l'utilisateur du 20/12/2026).

Un motif qui lit la demande de l'utilisateur ou la reponse du modele a sa table francaise et, a cote, sa table
anglaise. Le francais est toujours essaye en premier, exactement comme avant ; l'anglais n'est essaye que quand la
langue d'Agent Local n'est pas le francais. En francais, le programme fait donc exactement ce qu'il faisait.
Les deux tables gardent les memes groupes, dans le meme ordre : l'appelant lit group(1) sans savoir laquelle a trouve.
La langue est lue une fois par lancement (comme la consigne).
"""
import re

import langue

_LANGUE = []


def anglais():
    """Vrai quand la langue d'Agent Local n'est pas le francais (lue une fois)."""
    if not _LANGUE:
        _LANGUE.append(langue.code() != "fr")
    return _LANGUE[0]


class Motif:
    """re.compile(francais) a cote de re.compile(anglais), avec les memes methodes que re.Pattern."""

    def __init__(self, francais, anglais=None, flags=0, seul=False):
        """seul : en anglais, la table anglaise remplace la francaise (quand un mot de la table francaise a un autre
        sens en anglais, comme « schedule » parmi les mots de n8n)."""
        self.fr = re.compile(francais, flags)
        self.en = re.compile(anglais, flags) if anglais else None
        self.seul = seul

    def _tables(self):
        if self.en is None or not anglais():
            return (self.fr,)
        return (self.en,) if self.seul else (self.fr, self.en)

    def _premier(self, methode, *args, **kw):
        for table in self._tables():
            if (m := getattr(table, methode)(*args, **kw)) is not None:
                return m
        return None

    def search(self, *args, **kw):
        return self._premier("search", *args, **kw)

    def match(self, *args, **kw):
        return self._premier("match", *args, **kw)

    def fullmatch(self, *args, **kw):
        return self._premier("fullmatch", *args, **kw)

    def finditer(self, texte, *args, **kw):
        """Les trouvailles des deux tables, dans l'ordre du texte, sans chevauchement (la premiere gagne)."""
        tables = self._tables()
        if len(tables) == 1:
            return tables[0].finditer(texte, *args, **kw)
        trouves, fin = [], -1
        for m in sorted((m for t in tables for m in t.finditer(texte, *args, **kw)),
                        key=lambda m: (m.start(), -m.end())):
            if m.start() >= fin:
                trouves.append(m)
                fin = max(m.end(), m.start() + 1)
        return iter(trouves)

    def findall(self, texte, *args, **kw):
        if len(tables := self._tables()) == 1:
            return tables[0].findall(texte, *args, **kw)
        return [m.group(0) if not m.re.groups else m.group(1) if m.re.groups == 1 else m.groups()
                for m in self.finditer(texte, *args, **kw)]

    def sub(self, remplacement, texte, count=0):
        for table in self._tables():
            texte = table.sub(remplacement, texte, count=count)
        return texte

    def split(self, texte, maxsplit=0):
        morceaux = [texte]
        for table in self._tables():
            morceaux = [p for m in morceaux for p in table.split(m, maxsplit=maxsplit)]
        return morceaux


class Mots:
    """Une liste de mots francais et, a cote, ses mots anglais : « mot in Mots(...) » comme pour un ensemble. Les mots
    anglais ne comptent que quand la langue d'Agent Local n'est pas le francais."""

    def __init__(self, francais, anglais_=()):
        self.fr, self.en = frozenset(francais), frozenset(anglais_)

    def __contains__(self, mot):
        return mot in self.fr or (mot in self.en and anglais())
