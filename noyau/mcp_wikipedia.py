"""MCP wikipedia d'Agent Local : la bibliotheque HORS LIGNE (decision du 11/11/2026 : que l'agent reste utile si
Internet est coupe), en lecture seule, ni serveur, ni Docker, ni Internet.
- Wikipedia : fichier ZIM de Kiwix (config.json, rubrique wikipedia.fichier_zim, ou premier argument), lu par la
  bibliotheque officielle libzim.
- Les autres collections du catalogue bibliotheque_hors_ligne.json (s'il existe), rangees dans le meme dossier :
  ZIM de Kiwix, documentations en Markdown (archives .zip), PDF.
Module FACULTATIF : libzim est sous licence GPL-3.0 (installee a part : requirements-wikipedia.txt) ; les PDF sont lus
par pypdf (BSD-3), deja parmi les dependances d'Agent Local.
Outils : lister_sources, chercher_wikipedia, lire_article.
"""
import json
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime
from functools import cached_property
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit
from zipfile import BadZipFile, ZipFile

from libzim.reader import Archive
from libzim.search import Query, Searcher
from libzim.suggestion import SuggestionSearcher
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import reglages
from langue import t as tr

serveur = FastMCP("wikipedia")
LECTURE = ToolAnnotations(readOnlyHint=True)
SOURCES = {}
TRANCHE = 12000   # caracteres d'article renvoyes a la fois
MOTS_VIDES = set("au aux avec dans de des du en et le la les pour sur une un comment quel quels "
                 "quelle quelles est the a an of in on for to how and what is".split())


class _Texte(HTMLParser):
    """HTML d'article -> texte lisible (titres et paragraphes sur leur ligne, sans scripts ni styles)."""
    IGNORES = {"script", "style", "sup", "nav", "footer"}
    BLOCS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "dd", "dt", "pre"}

    def __init__(self):
        super().__init__()
        self.morceaux, self.ignore = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORES:
            self.ignore += 1
        elif tag in self.BLOCS:
            self.morceaux.append("\n")
        elif tag in ("td", "th") and not self.ignore:
            self.morceaux.append(" | ")
        if tag in ("h2", "h3") and not self.ignore:
            self.morceaux.append("## " if tag == "h2" else "### ")
        if tag == "li" and not self.ignore:
            self.morceaux.append("- ")

    def handle_endtag(self, tag):
        if tag in self.IGNORES and self.ignore:
            self.ignore -= 1
        elif tag in self.BLOCS:
            self.morceaux.append("\n")

    def handle_data(self, data):
        if not self.ignore:
            self.morceaux.append(data)


def _en_texte(contenu):
    p = _Texte()
    p.feed(contenu)
    # Les espaces et tabulations à l'intérieur d'une ligne comptent dans DevDocs.
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", "".join(p.morceaux)).strip()


def _mots(texte):
    normalise = unicodedata.normalize("NFKD", texte.casefold())
    plat = "".join(c for c in normalise if not unicodedata.combining(c))
    mots = re.findall(r"[^\W_]+", plat)
    return list(dict.fromkeys(mot for mot in mots if mot not in MOTS_VIDES))


class _Zim:
    def __init__(self, fichier):
        self.archive = Archive(str(fichier))

    def _suggestions(self, requete, nombre):
        if not self.archive.has_title_index:
            return []
        return list(SuggestionSearcher(self.archive).suggest(requete).get_results(0, nombre))

    def chercher(self, requete, nombre):
        chemins = self._suggestions(requete, min(3, nombre))
        if self.archive.has_fulltext_index:
            recherche = Searcher(self.archive).search(Query().set_query(requete))
            chemins.extend(getattr(r, "path", r) for r in recherche.get_results(0, nombre * 2))
        return [(chemin, self.archive.get_entry_by_path(chemin).title)
                for chemin in list(dict.fromkeys(chemins))[:nombre]]

    def lire(self, cle, autoriser_suggestion):
        for chemin in (cle, cle.replace(" ", "_"), "A/" + cle.replace(" ", "_")):
            if self.archive.has_entry_by_path(chemin):
                return self._lire_entree(self.archive.get_entry_by_path(chemin))
        if autoriser_suggestion and self.archive.has_entry_by_title(cle):
            return self._lire_entree(self.archive.get_entry_by_title(cle))
        if autoriser_suggestion:
            chemins = self._suggestions(cle, 1)
            if chemins:
                return self._lire_entree(self.archive.get_entry_by_path(chemins[0]))
        return None

    @staticmethod
    def _lire_entree(entree):
        if entree.is_redirect:
            entree = entree.get_redirect_entry()
        item = entree.get_item()
        if not item.mimetype.startswith("text/") and item.mimetype != "application/xhtml+xml":
            return None
        contenu = bytes(item.content).decode("utf-8", "replace")
        texte = _en_texte(contenu) if item.mimetype in ("text/html", "application/xhtml+xml") else contenu
        return entree.path, entree.title, texte


class _Documents:
    """Un index FTS en mémoire, construit une fois à la première recherche de ce fonds."""

    def __init__(self, fichier, dossiers):
        self.documents = sqlite3.connect(":memory:", check_same_thread=False)
        self.documents.execute(
            "CREATE VIRTUAL TABLE articles USING fts5(chemin UNINDEXED, titre, corps, "
            "tokenize='unicode61 remove_diacritics 2')"
        )
        insertion = "INSERT INTO articles VALUES (?, ?, ?)"
        self.revision = ""
        if fichier.suffix == ".pdf":
            self.documents.executemany(insertion, self._pages_pdf(fichier))
        else:
            with ZipFile(fichier) as archive:
                self.revision = archive.comment.decode("ascii", "ignore").strip()
                self.documents.executemany(insertion, self._articles(archive, dossiers))
        self.documents.commit()

    @staticmethod
    def _pages_pdf(fichier):
        from pypdf import PdfReader

        document = PdfReader(fichier)
        sommaire = {}

        def parcourir(entrees):   # le sommaire de pypdf : une liste, les enfants en liste juste apres leur parent
            for entree in entrees:
                if isinstance(entree, list):
                    parcourir(entree)
                elif (numero := document.get_destination_page_number(entree)) is not None:
                    sommaire[numero + 1] = entree.title or ""

        parcourir(document.outline)
        for numero, page in enumerate(document.pages, 1):
            texte = (page.extract_text() or "").strip()
            titre = sommaire.get(numero) or next(
                (ligne.strip() for ligne in texte.splitlines()
                 if 7 <= len(ligne.strip()) <= 140 and any(c.isalpha() for c in ligne)), ""
            )
            titre = re.sub(r"^(?:slide|投影片)\s+\d+\s*:\s*", "", titre, flags=re.I)
            page_pdf = f"Page {numero}"
            yield f"page-{numero}", f"{titre} · {page_pdf}" if titre else page_pdf, (
                texte or tr("mcp_wikipedia.cette_page_contient_des_elements")
            )

    @staticmethod
    def _articles(archive, dossiers):
        for membre in archive.infolist():
            _, _, chemin = membre.filename.partition("/")
            if not chemin.endswith(".md") or not any(chemin.startswith(d + "/") for d in dossiers):
                continue
            brut = archive.read(membre).decode("utf-8-sig", "replace")
            en_tete = re.match(r"^---\s*\n(.*?)\n---\s*\n", brut, flags=re.S)
            titre = re.search(r"^title:\s*(.+)$", en_tete[1], flags=re.M) if en_tete else None
            corps = brut[en_tete.end():] if en_tete else brut
            if not titre or titre[1].strip() in (">", ">-", "|", "|-"):
                titre = re.search(r"^#\s+(.+)$", corps, flags=re.M)
            if corps.strip():
                nom = titre[1].strip().strip('"\'') if titre else Path(chemin).stem.replace("-", " ")
                yield chemin, nom, corps.strip()

    def chercher(self, requete, nombre):
        mots = _mots(requete)[:16]
        if not mots:
            return []
        expressions = [f'"{mot}"' for mot in mots]
        sql = ("SELECT chemin, titre FROM articles WHERE articles MATCH ? "
               "ORDER BY bm25(articles, 0, 5, 1) LIMIT ?")
        resultats = self.documents.execute(sql, (" AND ".join(expressions), nombre)).fetchall()
        if len(resultats) < nombre and len(mots) > 1:
            resultats.extend(self.documents.execute(sql, (" OR ".join(expressions), nombre)))
        return list(dict.fromkeys(resultats))[:nombre]

    def lire(self, cle, autoriser_suggestion):
        document = self.documents.execute(
            "SELECT chemin, titre, corps FROM articles WHERE chemin = ?", (cle,)
        ).fetchone()
        if document is None and autoriser_suggestion:
            document = self.documents.execute(
                "SELECT chemin, titre, corps FROM articles WHERE titre = ? COLLATE NOCASE LIMIT 1", (cle,)
            ).fetchone()
        return document


class _Fonds:
    def __init__(self, identifiant, fichier, titre, langue, date="", dossiers=(), origine=""):
        self.identifiant, self.fichier, self.titre = identifiant, fichier, titre
        self.langue, self.date, self.dossiers, self.origine = langue, date, dossiers, origine

    @cached_property
    def lecteur(self):
        return _Zim(self.fichier) if self.fichier.suffix == ".zim" else _Documents(self.fichier, self.dossiers)

    def _mention(self):
        date = self.date or datetime.fromtimestamp(self.fichier.stat().st_mtime).strftime("%Y-%m-%d")
        return tr("mcp_wikipedia.archive_locale", v1=self.titre, v2=self.langue, date=date)

    def source(self, chemin):
        indication = self._mention()
        if self.fichier.suffix == ".pdf":
            numero = chemin.removeprefix("page-")
            origine = self.origine
            if urlsplit(origine).path.lower().endswith(".pdf"):
                origine += f"#page={numero}"
            return tr("mcp_wikipedia.pdf_local_page_original", indication=indication, v1=self.fichier.name, numero=numero, origine=origine)
        if self.origine:
            origine = self.origine
            if re.fullmatch(r"[a-f0-9]{40}", self.lecteur.revision):
                origine = origine.replace("/blob/main/", f"/blob/{self.lecteur.revision}/")
            indication += f"\nOriginal {origine}{quote(chemin)}"
        return indication


def _catalogue(wikipedia):
    wikipedia = wikipedia.resolve()
    date = re.search(r"\d{4}-\d{2}", wikipedia.name)
    fonds = {"wikipedia": _Fonds("wikipedia", wikipedia, "Wikipédia", "français", date[0] if date else "")}
    catalogue = Path(__file__).with_name("bibliotheque_hors_ligne.json")
    manifest = json.loads(catalogue.read_text(encoding="utf-8")) if catalogue.is_file() else {}
    for cle, definition in manifest.items():
        donnees = {k: v for k, v in definition.items() if k != "url"}
        fichier = wikipedia.parent / donnees.pop("fichier")
        if fichier.suffix == ".pdf":
            donnees["origine"] = definition["url"]
        fonds[cle] = _Fonds(cle, fichier, **donnees)
    return fonds


def _extrait(texte, requete):
    mots = set(_mots(requete))
    paragraphes = [ligne.strip() for ligne in texte[:60000].splitlines() if ligne.strip()]
    # Dans les sites archivés, la première ligne est souvent du texte de navigation.
    passage = max(paragraphes, key=lambda ligne: len(mots & set(_mots(ligne))), default="")
    return passage[:220].strip() + ("…" if len(passage) > 220 else "")


@serveur.tool(annotations=LECTURE, description=tr("outil.wikipedia.lister_sources"))
def lister_sources() -> str:
    presentes = sum(fonds.fichier.is_file() for fonds in SOURCES.values())
    # le total en tete (reparation 8b, 29/11/2026) : la relecture recomptait 21 lignes mot a mot, et se trompait
    return f"{len(SOURCES)} collections ({presentes} presentes, {len(SOURCES) - presentes} absentes) :\n" + "\n".join(
        f"- {cle} · {fonds._mention()}" if fonds.fichier.is_file()
        else f"- {cle} · {fonds.titre} · archive absente"
        for cle, fonds in SOURCES.items()
    )


@serveur.tool(annotations=LECTURE, description=tr("outil.wikipedia.chercher_wikipedia"))
def chercher_wikipedia(requete: str, nombre: int = 8, source: str = "") -> str:
    requete, source = requete.strip()[:300], source.strip().lower()
    if not requete:
        return tr("mcp_wikipedia.indique_un_sujet")
    fonds_a_chercher = [fonds for cle, fonds in SOURCES.items()
                        if not source or cle == source or cle.startswith(source + "-")]
    if source and not fonds_a_chercher:
        return tr("mcp_wikipedia.source_inconnue", source=source)
    nombre = max(1, min(int(nombre or 8), 20))
    candidats, indisponibles = [], []
    mots = set(_mots(requete))
    for fonds in fonds_a_chercher:
        try:
            mots_fonds = set(_mots(fonds.titre))
            for rang, (chemin, titre) in enumerate(fonds.lecteur.chercher(requete, nombre)):
                qualite = len(mots & (set(_mots(titre)) | mots_fonds))
                candidats.append(((-qualite, rang), fonds, chemin, titre))
        except (OSError, RuntimeError, BadZipFile, sqlite3.Error):
            indisponibles.append(fonds.titre)
    lignes = []
    for _, fonds, chemin, titre in sorted(candidats, key=lambda resultat: resultat[0])[:nombre]:
        try:
            article = fonds.lecteur.lire(chemin, False)
            extrait = _extrait(article[2], requete) if article else ""
        except (OSError, RuntimeError, BadZipFile, sqlite3.Error):
            extrait = ""
        lignes.append(f"- {titre} ({fonds._mention()})\n  Référence {fonds.identifiant}::{chemin}"
                      + (f"\n  {extrait}" if extrait else ""))
    absents = tr("mcp_wikipedia.fonds_indisponibles") + ", ".join(indisponibles) if indisponibles else ""
    if not lignes:
        return tr("mcp_wikipedia.aucun_article_trouve_pour_essaie", requete=requete) + absents
    return tr("mcp_wikipedia.resultats_pour", requete=requete) + "\n".join(lignes) + absents


@serveur.tool(annotations=LECTURE, description=tr("outil.wikipedia.lire_article"))
def lire_article(titre: str, debut: int = 0, source: str = "") -> str:
    titre = titre.strip()
    identifiant, separateur, chemin = titre.partition("::")
    reference = bool(separateur and identifiant in SOURCES)
    cle = identifiant if reference else (source.strip().lower() or "wikipedia")
    fonds = SOURCES.get(cle)
    if fonds is None:
        return tr("mcp_wikipedia.source_inconnue", source=cle)
    try:
        document = fonds.lecteur.lire(chemin if reference else titre, not reference)
    except (OSError, RuntimeError, BadZipFile, sqlite3.Error):
        return tr("mcp_wikipedia.fonds_indisponible", titre=fonds.titre)
    if document is None:
        return tr("mcp_wikipedia.article_introuvable_utilise_d_abord", titre=titre)
    chemin, nom, texte = document
    debut = max(0, int(debut or 0))
    morceau = texte[debut:debut + TRANCHE]
    suite = (tr("mcp_wikipedia.suite_de_l_article_rappelle", v1=debut + TRANCHE, v2=len(texte))
             if debut + TRANCHE < len(texte) else tr("mcp_wikipedia.fin_de_l_article"))
    return f"# {nom}\n{fonds.source(chemin)}\n" + tr("mcp_wikipedia.reference", cle=cle, chemin=chemin) + f"\n\n{morceau}{suite}"


if __name__ == "__main__":
    SOURCES = _catalogue(Path(sys.argv[1] if len(sys.argv) > 1 else reglages.charger()["wikipedia"]["fichier_zim"]))
    serveur.run()
