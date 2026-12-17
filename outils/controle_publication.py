"""Controle avant publication d'Agent Local : cles, jetons et donnees personnelles.

Usage (depuis la racine du depot) :
    python outils/controle_publication.py [--fichiers | --index | --historique | --message FICHIER]
                                          [--liste-rouge CHEMIN]

  --fichiers    fichiers suivis et fichiers nouveaux non ignores (par defaut)
  --index       ce qui va etre valide (crochet pre-commit)
  --historique  tout l'historique : contenus, messages de commit et d'etiquette, identites (crochet pre-push)
  --message     un message de commit (crochet commit-msg)

La liste rouge (les donnees personnelles du mainteneur : prenom, compte, ville...) est lue HORS du depot, sinon la liste
publierait elle-meme ces donnees. Chemin : --liste-rouge ou la variable AGENT_LOCAL_LISTE_ROUGE. Un terme par ligne,
casse ignoree, mot entier ; « re: » devant = expression reguliere ; « # » = commentaire. Un chemin donne et absent est
une erreur (jamais de controle a moitie).

Les exceptions sont dans outils/controle_publication_exceptions.json : chacune vise UN fichier (ou un motif de fichier)
et UN texte exact, avec sa raison ; jamais un motif seul. Code de sortie : 0 rien trouve, 1 trouve, 2 erreur.
"""
import argparse
import fnmatch
import json
import os
import pathlib
import re
import subprocess
import sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
EXCEPTIONS = pathlib.Path(__file__).with_name("controle_publication_exceptions.json")

SECRETS = {
    "cle OpenRouter": r"sk-or-v1-[0-9a-f]{20,}",
    "cle Anthropic": r"sk-ant-[A-Za-z0-9_-]{20,}",
    "cle OpenAI": r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}",
    "cle Tavily": r"\btvly-[A-Za-z0-9_-]{20,}",
    "jeton GitHub": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})",
    "cle Google": r"\bAIza[0-9A-Za-z_-]{35}",
    "jeton Hugging Face": r"\bhf_[A-Za-z0-9]{30,}",
    "jeton Telegram": r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b",
    "cle AWS": r"\bAKIA[0-9A-Z]{16}\b",
    "cle privee": r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----",
}
PERSONNEL = {
    "SID Windows": r"\bS-1-5-21-\d{6,}-\d{6,}-\d{6,}(?:-\d+)?",
    "identifiant de carte graphique": r"\bGPU-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-",
    "telephone": r"(?<![\d.,])(?:\+33 ?|0)[1-9](?:[ .-]?\d{2}){4}(?![\d.,])",
}
MAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
DOMAINES_PERMIS = ("example.com", "example.org", "example.net", "example", "users.noreply.github.com",
                   "noreply.github.com", "localhost", "invalid", "test")
COMPTE = re.compile(r"[A-Za-z]:(?:\\\\|\\|/)users(?:\\\\|\\|/)([^\\/\s\"'`<>|:*?,;)\]}]+)", re.I)
COMPTES_GENERIQUES = {"nom", "name", "public", "default", "default user", "all users", "utilisateur", "user",
                      "username", "<compte>", "<user>", "<nom>", "<utilisateur>", "...", "…", "%username%",
                      "$env:username", "{user}", "{compte}", "exemple", "example", "prenom", "you", "toi", "x"}
BINAIRE = (b"\0",)


def charger_liste_rouge(chemin):
    motifs = []
    for ligne in pathlib.Path(chemin).read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        # bornes : ni lettre ni chiffre autour ; le tiret bas en est une (ADRESSES_DE_<PRENOM> doit etre vu)
        brut = ligne[3:] if ligne.startswith("re:") else r"(?<![^\W_])" + re.escape(ligne) + r"(?![^\W_])"
        motifs.append(("liste rouge", re.compile(brut, re.I)))
    return motifs


def charger_exceptions():
    if not EXCEPTIONS.exists():
        return []
    donnees = json.loads(EXCEPTIONS.read_text(encoding="utf-8"))
    for e in donnees.get("exceptions", []):
        if not e.get("fichier") or not e.get("texte") or not e.get("raison"):
            raise ValueError("chaque exception demande « fichier », « texte » et « raison »")
    return donnees.get("exceptions", [])


def masquer(sorte, texte):
    return texte[:6] + "…" if sorte in SECRETS else texte


class Controle:
    def __init__(self, liste_rouge):
        self.motifs = [(s, re.compile(m)) for s, m in {**SECRETS, **PERSONNEL}.items()] + liste_rouge
        self.exceptions = charger_exceptions()
        self.trouves = []

    def permis(self, chemin, texte):
        return any(texte == e["texte"] and fnmatch.fnmatch(chemin, e["fichier"]) for e in self.exceptions)

    def noter(self, chemin, numero, sorte, texte):
        if not self.permis(chemin, texte):
            self.trouves.append(f"{chemin}:{numero}: {sorte} : {masquer(sorte, texte)}")

    def lire(self, chemin, contenu: bytes):
        # un fichier binaire (image...) est lu octet pour octet : ses metadonnees texte sont controlees aussi
        texte = contenu.decode("latin-1") if any(b in contenu for b in BINAIRE) else contenu.decode("utf-8", "replace")
        for numero, ligne in enumerate(texte.splitlines(), 1):
            for sorte, motif in self.motifs:
                for m in motif.finditer(ligne):
                    self.noter(chemin, numero, sorte, m.group(0))
            for m in MAIL.finditer(ligne):
                domaine = m.group(1).lower()
                if m.group(0).lower().split("@")[0] in ("noreply", "no-reply"):
                    continue   # adresse « noreply » (attribution des commits) : jamais personnelle
                if not any(domaine == d or domaine.endswith("." + d) for d in DOMAINES_PERMIS):
                    self.noter(chemin, numero, "adresse mail", m.group(0))
            for m in COMPTE.finditer(ligne):
                if m.group(1).strip().lower() not in COMPTES_GENERIQUES:
                    self.noter(chemin, numero, "dossier d'un compte Windows", m.group(0))


def git(*args) -> bytes:
    return subprocess.run(["git", "-C", str(RACINE), *args], capture_output=True, check=True).stdout


def fichiers(controle):
    for chemin in git("ls-files", "-z", "-co", "--exclude-standard").decode("utf-8").split("\0"):
        if chemin and (RACINE / chemin).is_file():
            controle.lire(chemin, (RACINE / chemin).read_bytes())


def index(controle):
    for chemin in git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").decode("utf-8").split("\0"):
        if chemin:
            controle.lire(chemin, git("show", f":{chemin}"))


def historique(controle):
    vus = set()
    for ligne in git("rev-list", "--objects", "--all").decode("utf-8").splitlines():
        objet, _, chemin = ligne.partition(" ")
        if not chemin or objet in vus or git("cat-file", "-t", objet).strip() != b"blob":
            continue
        vus.add(objet)
        controle.lire(f"{chemin}@{objet[:8]}", git("cat-file", "blob", objet))
    separateur = "\x1e"
    journal = git("log", "--all", f"--format=%H%n%an <%ae>%n%cn <%ce>%n%B{separateur}").decode("utf-8", "replace")
    for bloc in filter(str.strip, journal.split(separateur)):
        commit = bloc.strip().split("\n", 1)[0]
        controle.lire(f"commit {commit[:8]}", bloc.strip().encode("utf-8"))
    etiquettes = git("for-each-ref", "refs/tags", "--format=%(refname:short)%0a%(taggername) %(taggeremail)%0a"
                     "%(contents)%1e").decode("utf-8", "replace")
    for bloc in filter(str.strip, etiquettes.split(separateur)):
        controle.lire(f"etiquette {bloc.strip().splitlines()[0]}", bloc.strip().encode("utf-8"))


def main():
    p = argparse.ArgumentParser(description="Controle avant publication (cles, jetons, donnees personnelles).")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--fichiers", action="store_true")
    mode.add_argument("--index", action="store_true")
    mode.add_argument("--historique", action="store_true")
    mode.add_argument("--message")
    p.add_argument("--liste-rouge", default=os.environ.get("AGENT_LOCAL_LISTE_ROUGE"))
    a = p.parse_args()
    try:
        if a.liste_rouge:
            liste_rouge = charger_liste_rouge(a.liste_rouge)
        else:
            liste_rouge = []
            print("Attention : aucune liste rouge (--liste-rouge ou AGENT_LOCAL_LISTE_ROUGE) : "
                  "seuls les cles et les motifs generiques sont controles.", file=sys.stderr)
        controle = Controle(liste_rouge)
        if a.message:
            controle.lire("message de commit", pathlib.Path(a.message).read_bytes())
        elif a.index:
            index(controle)
        elif a.historique:
            historique(controle)
        else:
            fichiers(controle)
    except (OSError, ValueError, re.error, subprocess.CalledProcessError) as e:
        print(f"ERREUR du controle : {e}", file=sys.stderr)
        return 2
    for ligne in controle.trouves:
        print(ligne)
    print(f"{len(controle.trouves)} trouvaille(s).", file=sys.stderr)
    return 1 if controle.trouves else 0


if __name__ == "__main__":
    sys.exit(main())
