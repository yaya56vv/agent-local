"""Le carnet d'Agent Local : souvenirs durables + fil des conversations (SQLite).

Recherche plein texte en francais (FTS5, insensible aux accents et majuscules),
sans aucun modele a charger. Utilise a la fois par le noyau et par le MCP memoire.
"""
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from langue import t as tr

import etats
from motifs import Motif, Mots

BASE = Path(__file__).parent / "donnees" / "memoire.db"
MOTS_VIDES = Mots("""le la les un une des de du au aux et ou mais donc or ni car que qui quoi dont ce cet
cette ces mon ma mes ton ta tes son sa ses notre nos votre vos leur leurs je tu il elle on nous vous ils
elles me te se lui y en ne pas plus est sont suis es etre avoir ai as a avons avez ont fait faire dans
sur sous pour par avec sans chez vers comme tout tous toute toutes bien tres peux peut veux veut""".split(),
                  """the and or but nor for of to in on at by with without from into as is are was were be
been being am do does did have has had this that these those it its my your his her our their me you he she we they
them not no can could will would should may might must just also very all any some""".split())

# Documents personnels (decision du 29/11/2026 : un plan de dossiers avait garde au carnet le nom de documents
# de sante, de pieces d'identite, de coordonnees bancaires et de codes de secours) : jamais gardes au carnet, jamais
# envoyes au cloud. PERSONNEL : les documents eux-memes ; DOSSIER_PRIVE : un dossier dont le contenu n'est pas detaille
# (exploration, plan des dossiers). Textes sans accents ; le nom d'un dossier (« Sante ») reste permis dans une note.
PERSONNEL = Motif(r"\b(ordonnances?|comptes? rendus? (medicaux|medical)|dossier medical|analyses? (de sang|medicales?)|radiographies?|"
    r"carte vitale|securite sociale|mutuelle|carte d'identite|pieces? d'identite|\bcni\b|passeports?|permis de conduire|"
    r"titre de sejour|livret de famille|acte de naissance|\brib\b|\biban\b|releves? (de compte|bancaires?)|"
    r"cartes? bancaires?|banques?|bancaires?|codes? (de secours|de recuperation|de sauvegarde|backup|pin|2fa)|"
    r"recovery|backup codes?|mots? de passe|passwords?)\b",
                  r"\b(prescriptions?|medical (reports?|records?)|blood tests?|x-rays?|health insurance card|"
                  r"social security|national insurance|identity cards?|id cards?|passports?|driving licen[cs]e|"
                  r"driver'?s license|residence permit|birth certificate|bank statements?|bank details|bank cards?|"
                  r"credit cards?|banks?|banking|(?:recovery|backup|pin|2fa) codes?|recovery|passwords?)\b")
DOSSIER_PRIVE = Motif(r"\b(sante|medic\w*|perso|personnel|prive|identite|papiers|banques?|codes?|secu)\b",
                      r"\b(health|medic\w*|personal|private|identity|papers|banks?|codes?|insurance)\b")
_CHEMIN_WINDOWS = re.compile(r"[A-Za-z]:\[^\n,;()«»\"]*")


def _sans_accents(texte):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(texte or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def personnel(texte):
    """Le texte cite un document personnel (sante, identite, banque, codes), hors chemins de dossiers."""
    return bool(PERSONNEL.search(_sans_accents(_CHEMIN_WINDOWS.sub(" ", str(texte or "")))))


def dossier_prive(chemin, racine=""):
    """Un des dossiers de chemin (sous racine) est prive : son contenu n'est ni releve ni decrit."""
    rel = os.path.relpath(chemin, racine) if racine else chemin
    return any(DOSSIER_PRIVE.search(_sans_accents(p)) for p in re.split(r"[\/]", rel) if p not in ("", "."))


def document_personnel(chemin):
    """8t (Q9) : le nom du fichier ou un de ses dossiers (sous le dossier personnel) dit un document de la vie de l'utilisateur
    (sante, identite, banque, organismes, emploi...)."""
    nom = _sans_accents(os.path.basename(chemin))
    dossier = os.path.dirname(chemin)
    racine = os.path.expanduser("~")
    sous = os.path.normcase(dossier).startswith(os.path.normcase(racine))
    return bool(PERSONNEL.search(nom) or SUJETS_PRIVES.search(nom)
                or dossier_prive(dossier, racine if sous else ""))


# Le plan par le cloud (decision du 01/12/2026) : un texte qui parle de la vie de
# l'utilisateur (sante, organismes, argent, emploi, foi) ou qui contient une valeur de son identite ne part jamais au cloud.
# Juge a chaque envoi sur le texte du moment : une fiche reecrite par la relecture, le reve ou Claude Desktop est donc
# revérifiee d'elle-meme. Une fausse alerte n'a pas de cout (le texte reste en local). Textes sans accents.
SUJETS_PRIVES = Motif(r"\b(mutuelles?|cpms|securite sociale|carte vitale|caf|allocations?|allocataires?|impots?|banques?|bancaires?|"
    r"employeurs?|embauches?|cdi|cdd|salaires?|france travail|pole emploi|candidatures?|recruteurs?|interim|"
    r"messes?|evangiles?|foi (et|chretienne|catholique)|vie spirituelle|prieres?|eglises?|medic\w*|medecins?|"
    r"ordonnances?|maladies?|mots? de passe y sont)\b",
                      r"\b(health insurance|social security|benefits?|allowances?|tax(?:es)?|banks?|banking|employers?|"
                      r"hiring|salary|salaries|job applications?|recruiters?|temp agency|church|mass|gospel|faith|"
                      r"prayers?|spiritual|medic\w*|doctors?|prescriptions?|illness(?:es)?|diseases?)\b")
_CHEMIN_COMPLET = re.compile(r"[A-Za-z]:\\[^\s,;()«»\"]*")   # masque pour le cloud ([CHEMIN_1]) : ne compte pas ici
_SOUVENIR_D_IDENTITE = Motif(r"\b(nom complet|adresse|e-?mail|habite|vit a|travaille|employeur|cdi|cdd|embauche|"
                             r"mutuelle|telephone|nee? le)\b",
                             r"\b(full name|address|e-?mail|lives in|works (?:at|for)|employer|permanent contract|fixed-term|"
                             r"hired|insurance|phone|born on)\b")
_RE_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def valeurs_identite():
    """Les mots qui identifient l'utilisateur, lus dans ses souvenirs de profil ou de coordonnees (noms propres de 4 lettres ou
    plus hors debut de phrase, adresses mail, codes postaux), sans accents. Lus a chaque envoi, jamais envoyes."""
    valeurs = set()
    for s in lister():
        texte = s["texte"]
        if _sans_accents(s["categorie"]) == "profil" or _SOUVENIR_D_IDENTITE.search(_sans_accents(texte)):
            valeurs |= set(re.findall(r"\b\d{5}\b", texte))
            valeurs |= {_sans_accents(m.group(1)) for m in re.finditer(r"(?<![.!?]\s)(?<!^)\b([A-ZÀ-Ý][a-zà-ÿ]{3,})",
                                                                         texte)}
    return valeurs


def masquer_identite(texte, valeurs):
    """Le texte d'une FICHE pour le cloud : chaque valeur de l'identite de l'utilisateur (sa ville dans un exemple de carte…)
    devient [MASQUE]. Un exemple garde ainsi la ville pour la recherche des fiches en local (banc du 01/12/2026 : sans
    elle, 147 -> 142 demandes bien indiquees) sans qu'elle parte. La demande, elle, ne part pas du tout (prive)."""
    return re.sub(r"\w+", lambda m: "[MASQUE]" if _sans_accents(m.group(0)) in valeurs else m.group(0), str(texte or ""))


def prive(texte, valeurs=()):
    """Pourquoi ce texte ne part pas au cloud (sujet de la vie de l'utilisateur, adresse mail, valeur de son identite), ou None."""
    t = _sans_accents(_CHEMIN_COMPLET.sub(" ", str(texte or "")))
    if (m := SUJETS_PRIVES.search(t)):
        return tr("memoire.sujet_personnel", v1=m.group(0))
    if _RE_MAIL.search(t):
        return tr("memoire.adresse_mail")
    if set(re.findall(r"\w+", t)) & set(valeurs):
        return "identite"
    return None


SCHEMA = """
CREATE TABLE IF NOT EXISTS souvenirs (
  id INTEGER PRIMARY KEY, texte TEXT NOT NULL, categorie TEXT NOT NULL DEFAULT 'divers',
  essentiel INTEGER NOT NULL DEFAULT 0, cree TEXT NOT NULL, maj TEXT NOT NULL,
  vrai_depuis TEXT, vrai_jusqu TEXT, remplace_par INTEGER, a_revoir TEXT);
CREATE TABLE IF NOT EXISTS socles (souvenir INTEGER NOT NULL, socle INTEGER NOT NULL, quand TEXT NOT NULL,
  PRIMARY KEY (souvenir, socle));
CREATE VIRTUAL TABLE IF NOT EXISTS souvenirs_fts USING fts5(
  texte, categorie, content='souvenirs', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS s_ai AFTER INSERT ON souvenirs BEGIN
  INSERT INTO souvenirs_fts(rowid, texte, categorie) VALUES (new.id, new.texte, new.categorie); END;
CREATE TRIGGER IF NOT EXISTS s_ad AFTER DELETE ON souvenirs BEGIN
  INSERT INTO souvenirs_fts(souvenirs_fts, rowid, texte, categorie) VALUES ('delete', old.id, old.texte, old.categorie); END;
CREATE TRIGGER IF NOT EXISTS s_au AFTER UPDATE ON souvenirs BEGIN
  INSERT INTO souvenirs_fts(souvenirs_fts, rowid, texte, categorie) VALUES ('delete', old.id, old.texte, old.categorie);
  INSERT INTO souvenirs_fts(rowid, texte, categorie) VALUES (new.id, new.texte, new.categorie); END;
CREATE TABLE IF NOT EXISTS conversations (id INTEGER PRIMARY KEY, debut TEXT NOT NULL, titre TEXT);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id),
  role TEXT NOT NULL, contenu TEXT, extra TEXT, ts TEXT NOT NULL);
"""


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


def journaliser(outil, arguments, resultat, mission=None, etat=None):
    """Garde-fou 3 : journal de tout ce qui modifie (donnees/journal.jsonl), pour pouvoir retracer ou defaire.
    `mission` : la mission de l'action (« temoin » pour le banc d'essai), lue par la marche arriere (29/11/2026).
    `etat` (8q) : reussi, echoue ou a_confirmer, fixe par le programme (etats.py) ; il survit a la conversation."""
    BASE.parent.mkdir(exist_ok=True)
    with open(BASE.parent / "journal.jsonl", "a", encoding="utf-8") as j:
        j.write(json.dumps({"quand": _maintenant(), "outil": outil, "arguments": arguments,
                            "resultat": str(resultat)[:300], **({"mission": mission} if mission else {}),
                            **({"etat": etat} if etat else {})},
                           ensure_ascii=False) + "\n")


def trace_du_geste(outil, arguments, heures=48):
    """8p : la derniere ligne du journal pour ce geste exact (meme outil, memes arguments, moins de 48 h), ou None. Le
    journal est ecrit APRES l'action : une ligne trouvee dit que le geste a eu lieu (et comment il a fini).
    8q : outil « geste__depart » et arguments = le numero de l'appel : la ligne ecrite AVANT le geste."""
    cle, limite = json.dumps(arguments, sort_keys=True, ensure_ascii=False), \
        (datetime.now() - timedelta(hours=heures)).isoformat(timespec="seconds")
    try:
        lignes = (BASE.parent / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for ligne in reversed(lignes):
        try:
            e = json.loads(ligne)
        except ValueError:
            continue
        if str(e.get("quand", "")) < limite:
            return None
        if e.get("outil") == outil and (json.dumps(e.get("arguments"), sort_keys=True, ensure_ascii=False) == cle
                                        or outil == "geste__depart" and isinstance(e.get("arguments"), dict)
                                        and e["arguments"].get("appel") == arguments):
            return e
    return None


_SERVEURS_FICHIERS = ("fichiers", "bureautique", "pdf", "windows", "forge")
_RE_FICHIER = re.compile(r"[A-Za-z]:\\[^\n:*?\"<>|]+?\.[A-Za-z0-9]{2,5}\b")


def fichiers_recents(nombre=10, jours=30):
    """Les derniers fichiers ecrits par l'agent, d'apres le journal (L'utilisateur, 28/11/2026 : une lettre creee une heure avant
    n'avait pas ete retrouvee) : [(chemin, quand)], le plus recent d'abord, seulement ceux qui existent encore."""
    limite, vus = (datetime.now() - timedelta(days=jours)).isoformat(timespec="seconds"), {}
    try:
        lignes = (BASE.parent / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for ligne in lignes:
        try:
            d = json.loads(ligne)
        except ValueError:
            continue
        resultat, args = str(d.get("resultat", "")), d.get("arguments") or {}
        if (str(d.get("quand", "")) < limite or str(d.get("outil", "")).split("__")[0] not in _SERVEURS_FICHIERS
                or etats.faute(resultat) or not isinstance(args, dict)):
            continue
        cibles = [args["destination"]] if args.get("destination") else [args.get(k) for k in ("path", "chemin_sortie", "chemin")]
        for c in [c for c in cibles if isinstance(c, str)] + _RE_FICHIER.findall(resultat):
            c = os.path.abspath(c.strip().strip('"'))
            if os.path.isfile(c):
                vus[os.path.normcase(c)] = (c, d["quand"])
    return sorted(vus.values(), key=lambda x: x[1], reverse=True)[:nombre]


def connexion(initialiser=True):
    BASE.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(BASE)
    c.row_factory = sqlite3.Row
    if not initialiser:   # file 9K déjà initialisée, WAL persistant
        return c
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    if not any(l[1] == "vrai_depuis" for l in c.execute("PRAGMA table_info(souvenirs)")):   # carnet d'avant le 28/11/2026
        for colonne in ("vrai_depuis TEXT", "vrai_jusqu TEXT", "remplace_par INTEGER"):
            c.execute(f"ALTER TABLE souvenirs ADD COLUMN {colonne}")
        c.execute("UPDATE souvenirs SET vrai_depuis = cree")   # date de depart, textes inchanges
        c.commit()
    if not any(l[1] == "a_revoir" for l in c.execute("PRAGMA table_info(souvenirs)")):   # carnet d'avant le 29/11/2026
        c.execute("ALTER TABLE souvenirs ADD COLUMN a_revoir TEXT")
        c.commit()
    return c


# ---------- souvenirs ----------
# Souvenirs dates (decision du 28/11/2026) : un souvenir est vrai depuis vrai_depuis
# et, s'il a ete remplace ou retire, jusqu'a vrai_jusqu (remplace_par : le souvenir qui le remplace). Un souvenir clos
# reste dans le carnet comme historique, mais n'est plus jamais presente (rappel, recherche, liste, reve).
VALIDE = "vrai_jusqu IS NULL"
# La memoire a dependances (decision du 29/11/2026) : un souvenir peut reposer
# sur un autre (table socles, liens trouves par le bibliothecaire pendant le reve). Quand ce socle est clos ou efface,
# les souvenirs qui reposent sur lui passent « a revoir » (a_revoir = date) : ils restent dans le carnet mais ne sont
# plus presentes (rappel, recherche, liste, reve, regles) tant que l'utilisateur n'a pas decide (Garder ou Retirer, dans « Ce
# que j'ai appris »). Un seul niveau : un souvenir a revoir ne met pas les siens a revoir. Rien n'est retire seul.
EN_SERVICE = VALIDE + " AND a_revoir IS NULL"


def retenir(texte, categorie="divers", essentiel=False):
    with connexion() as c:
        maintenant = _maintenant()
        cur = c.execute("INSERT INTO souvenirs(texte, categorie, essentiel, cree, maj, vrai_depuis) VALUES (?,?,?,?,?,?)",
                        (texte.strip(), categorie.strip().lower() or "divers", int(essentiel), maintenant, maintenant,
                         maintenant))
        return cur.lastrowid


def lire(id_souvenir):
    with connexion() as c:
        ligne = c.execute("SELECT * FROM souvenirs WHERE id=?", (int(id_souvenir),)).fetchone()
    return dict(ligne) if ligne else None


def clore(id_souvenir, remplace_par=None):
    """Le souvenir cesse d'etre vrai (remplace, ou retire par l'utilisateur) ; il reste dans le carnet comme historique. Ceux
    qui reposaient sur lui passent a revoir."""
    with connexion() as c:
        clos = c.execute(f"UPDATE souvenirs SET vrai_jusqu=?, remplace_par=? WHERE id=? AND {VALIDE}",
                         (_maintenant(), remplace_par, int(id_souvenir))).rowcount
        texte = c.execute("SELECT texte FROM souvenirs WHERE id=?", (int(id_souvenir),)).fetchone()
    if clos:
        _socle_change(int(id_souvenir), texte["texte"])


def rouvrir(id_souvenir):
    """Le souvenir redevient vrai (et n'est plus a revoir) ; ceux qui etaient passes a revoir a cause de lui, sans
    decision de l'utilisateur, reviennent d'eux-memes."""
    with connexion() as c:
        c.execute("UPDATE souvenirs SET vrai_jusqu=NULL, remplace_par=NULL, a_revoir=NULL WHERE id=?",
                  (int(id_souvenir),))
    import apprentissage
    apprentissage.socle_revenu(int(id_souvenir))


def _socle_change(id_socle, texte_socle):
    """Les souvenirs encore en service qui reposent sur ce socle passent a revoir (programme seul, quelques ms)."""
    with connexion() as c:
        ids = [l["id"] for l in c.execute(f"""SELECT s.id FROM socles l JOIN souvenirs s ON s.id = l.souvenir
                                              WHERE l.socle=? AND s.{VALIDE} AND s.a_revoir IS NULL""", (id_socle,))]
        for i in ids:
            c.execute("UPDATE souvenirs SET a_revoir=? WHERE id=?", (_maintenant(), i))
    if ids:
        import apprentissage
        apprentissage.noter_a_revoir(ids, id_socle, texte_socle)
    return ids


def relier(souvenir, socle):
    """Le souvenir repose sur le socle (un seul niveau : le lien ne se propage pas)."""
    with connexion() as c:
        c.execute("INSERT OR IGNORE INTO socles(souvenir, socle, quand) VALUES (?,?,?)",
                  (int(souvenir), int(socle), _maintenant()))


def delier(souvenir, socle):
    with connexion() as c:
        c.execute("DELETE FROM socles WHERE souvenir=? AND socle=?", (int(souvenir), int(socle)))


def transferer_liens(ancien, nouveau):
    """Fusion de souvenirs : les liens de l'ancien passent au souvenir fusionne (sinon l'oubli de l'ancien mettrait a
    revoir ce qui reposait sur lui)."""
    with connexion() as c:
        c.execute("UPDATE OR IGNORE socles SET socle=? WHERE socle=?", (int(nouveau), int(ancien)))
        c.execute("UPDATE OR IGNORE socles SET souvenir=? WHERE souvenir=?", (int(nouveau), int(ancien)))
        c.execute("DELETE FROM socles WHERE socle=? OR souvenir=? OR souvenir=socle", (int(ancien), int(ancien)))


def remettre_en_service(id_souvenir):
    """Garder (L'utilisateur) : le souvenir a revoir est de nouveau presente."""
    with connexion() as c:
        c.execute("UPDATE souvenirs SET a_revoir=NULL WHERE id=?", (int(id_souvenir),))


def modifier(id_souvenir, texte):
    """Change le texte d'un souvenir (fusion, remplacement : 27/11/2026) ; renvoie l'ancien texte, ou None."""
    with connexion() as c:
        ligne = c.execute("SELECT texte FROM souvenirs WHERE id=?", (id_souvenir,)).fetchone()
        if not ligne:
            return None
        c.execute("UPDATE souvenirs SET texte=?, maj=? WHERE id=?", (texte.strip(), _maintenant(), id_souvenir))
        return ligne["texte"]


def oublier(id_souvenir):
    with connexion() as c:
        ligne = c.execute("SELECT texte, vrai_jusqu FROM souvenirs WHERE id=?", (id_souvenir,)).fetchone()
        if not ligne:
            return None
        c.execute("DELETE FROM souvenirs WHERE id=?", (id_souvenir,))
        c.execute("DELETE FROM socles WHERE souvenir=?", (id_souvenir,))
    if not ligne["vrai_jusqu"]:
        _socle_change(int(id_souvenir), ligne["texte"])
    return ligne["texte"]


# Tout ce que l'agent a appris, range dans le carnet par les modules de l'apprentissage : vide par « Mes donnees ».
# Une table nee plus tard et oubliee ici garderait ce qu'elle a appris apres « Effacer tout » : a ajouter avec elle.
APPRIS = ("socles", "souvenirs",          # le carnet et les liens entre souvenirs
          "lecons",                       # « Ce que j'ai appris » (textes des souvenirs, des fiches, des choix)
          "exemples",                     # missions reussies rappelees comme exemples
          "terrains", "plan_fichiers",    # exploration du PC et plan des dossiers
          "reve_notes", "reve_etat",      # notes et avancement du reve
          "questions",                    # choix appris par la question unique
          "usages", "biblio_paires",      # le bibliothecaire
          "observations", "propositions",  # propositions d'amelioration
          "accords_permanents",           # « Toujours pour ce geste »
          "cycle_etat")                   # compteur du cycle de 5 missions
# Les lecons qui citent un souvenir par son numero (cible) : effacees avec lui par « Mes donnees ».
_LECONS_D_UN_SOUVENIR = ("fait", "oubli", "remplacement", "a_revoir", "choix", "lien")


def _tables(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def effacer_souvenir(id_souvenir):
    """Rubrique « Mes donnees » : efface un souvenir pour de bon, et les lecons qui le citent (son texte n'y reste pas).
    Les mecanismes internes (fusions) passent par oublier(), qui garde leurs lecons."""
    texte = oublier(id_souvenir)
    if texte is not None:
        with connexion() as c:
            if "lecons" in _tables(c):
                marques = ",".join("?" * len(_LECONS_D_UN_SOUVENIR))
                c.execute(f"DELETE FROM lecons WHERE (sorte IN ({marques}) AND cible=?) "
                          "OR json_extract(detail, '$.ancien_id')=?",
                          (*_LECONS_D_UN_SOUVENIR, str(id_souvenir), int(id_souvenir)))
    return texte


def oublier_tout():
    """Rubrique « Mes donnees » des Reglages : efface tout ce que l'agent a appris (APPRIS), apres confirmation dans la
    fenetre. Les fiches de competence et les outils forges ont leurs propres volets ; les reglages ne bougent pas."""
    with connexion() as c:
        presentes = _tables(c)
        n = c.execute("SELECT COUNT(*) FROM souvenirs").fetchone()[0]
        for table in APPRIS:
            if table in presentes:
                c.execute(f"DELETE FROM {table}")
    return n


def vider_conversations():
    """Rubrique « Mes donnees » des Reglages : efface l'historique des conversations, les artefacts qu'elles ont
    produits et les missions finies de la file (apres confirmation). Une mission en file ou en cours reste."""
    with connexion() as c:
        presentes = _tables(c)
        n = c.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        c.execute("DELETE FROM messages")
        c.execute("DELETE FROM conversations")
        if "artefacts" in presentes:
            c.execute("DELETE FROM artefacts")
        if "file_missions" in presentes:
            c.execute("DELETE FROM file_missions WHERE etat IN ('terminee', 'annulee', 'erreur')")
    return n


def _requete_fts(texte):
    mots = {m for m in re.findall(r"\w+", texte.lower()) if len(m) > 2 and m not in MOTS_VIDES}
    return " OR ".join(f'"{m}"*' for m in sorted(mots)) if mots else None


def rechercher(texte, limite=8, sauf=None):
    """Les souvenirs en service les plus proches ; sauf : une categorie ecartee de la recherche elle-meme (notes de
    lieux, 29/11/2026 : elles prenaient les places des vrais souvenirs)."""
    requete = _requete_fts(texte)
    if not requete:
        return []
    with connexion() as c:
        lignes = c.execute("""SELECT s.* FROM souvenirs_fts f JOIN souvenirs s ON s.id = f.rowid
                              WHERE souvenirs_fts MATCH ? AND s.vrai_jusqu IS NULL AND s.a_revoir IS NULL
                              AND s.categorie != ? ORDER BY bm25(souvenirs_fts) LIMIT ?""",
                           (requete, sauf or "", limite)).fetchall()
    return [dict(l) for l in lignes]


def lister(categorie=None):
    with closing(connexion()) as c, c:
        if categorie:
            lignes = c.execute(f"SELECT * FROM souvenirs WHERE categorie=? AND {EN_SERVICE} ORDER BY maj DESC",
                               (categorie.lower(),))
        else:
            lignes = c.execute(f"SELECT * FROM souvenirs WHERE {EN_SERVICE} ORDER BY categorie, maj DESC")
        return [dict(l) for l in lignes.fetchall()]


def essentiels():
    with closing(connexion()) as c, c:
        return [dict(l) for l in c.execute(f"SELECT * FROM souvenirs WHERE essentiel=1 AND {EN_SERVICE} ORDER BY categorie, id")]


# ---------- fil des conversations ----------
def nouvelle_conversation():
    with closing(connexion()) as c, c:
        return c.execute("INSERT INTO conversations(debut) VALUES (?)", (_maintenant(),)).lastrowid


def enregistrer_message(conversation_id, message):
    # interne (relecture), image (outil regarder) et exterieur (marque du sas) sont gardes pour qu'une conversation
    # reprise soit relue a l'identique ; etat (8p) : l'etat du geste, pour la reprise et le reve
    extra = {k: v for k, v in message.items()
             if k in ("tool_calls", "tool_call_id", "interne", "image", "accord", "exterieur", "etat")}
    with closing(connexion()) as c, c:
        c.execute("INSERT INTO messages(conversation_id, role, contenu, extra, ts) VALUES (?,?,?,?,?)",
                  (conversation_id, message["role"], message.get("content"),
                   json.dumps(extra) if extra else None, _maintenant()))
        if message["role"] == "user" and not extra and message.get("content"):   # titre = premiere demande de l'utilisateur
            c.execute("UPDATE conversations SET titre=? WHERE id=? AND titre IS NULL",
                      (_titre(message["content"]), conversation_id))


def _titre(texte):
    texte = re.sub(r"^\[Tache planifiee : [^\]]*\]\s*", "", " ".join(str(texte).split()))
    return texte[:80] + ("…" if len(texte) > 80 else "")


# ---------- historique des conversations (12/11/2026) ----------
def lister_conversations(limite=200):
    """Les conversations qui contiennent au moins un message, la plus recemment utilisee d'abord. Les anciennes,
    sans titre enregistre, prennent leur premiere demande comme titre."""
    with closing(connexion()) as c, c:
        lignes = c.execute("""
            SELECT co.id, co.debut, co.titre, COUNT(m.id) AS nombre, MAX(m.ts) AS derniere,
                   (SELECT contenu FROM messages WHERE conversation_id = co.id AND role = 'user' AND extra IS NULL
                    ORDER BY id LIMIT 1) AS premiere
            FROM conversations co JOIN messages m ON m.conversation_id = co.id
            GROUP BY co.id ORDER BY derniere DESC LIMIT ?""", (limite,)).fetchall()
    return [{"id": l["id"], "debut": l["debut"], "derniere": l["derniere"], "nombre": l["nombre"],
             "titre": l["titre"] or (_titre(l["premiere"]) if l["premiere"] else tr("memoire.sans_demande"))} for l in lignes]


def lire_conversation(conversation_id):
    """Les messages d'une conversation, sous la forme exacte que l'agent garde dans son historique."""
    with closing(connexion()) as c, c:
        lignes = c.execute("SELECT role, contenu, extra FROM messages WHERE conversation_id=? ORDER BY id",
                           (conversation_id,)).fetchall()
    return [{"role": l["role"], "content": l["contenu"], **(json.loads(l["extra"]) if l["extra"] else {})}
            for l in lignes]


def mission_interrompue(exclure=None, heures=48, avec_file=False):
    """Reprise apres plantage (12/11/2026) : la derniere conversation utilisee, si sa mission
    ne s'est pas terminee (le dernier message n'est pas une reponse finale du chef) et date de moins de 48 h."""
    with closing(connexion()) as c, c:
        # Garder accessible la dernière mission ancienne, même si la file contient des reprises.
        avec_file = avec_file or c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='file_missions'").fetchone()
        filtre = (" AND conversation_id NOT IN (SELECT conversation FROM file_missions "
                  "WHERE conversation IS NOT NULL)" if avec_file else "")
        co = c.execute("SELECT conversation_id, MAX(ts) AS derniere FROM messages WHERE conversation_id != ?"
                       + filtre + " GROUP BY conversation_id ORDER BY derniere DESC LIMIT 1", (exclure or 0,)).fetchone()
        if not co or datetime.fromisoformat(co["derniere"]) < datetime.now() - timedelta(hours=heures):
            return None
        dernier = c.execute("SELECT role, extra FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 1",
                            (co["conversation_id"],)).fetchone()
        if dernier["role"] == "assistant" and "tool_calls" not in json.loads(dernier["extra"] or "{}"):
            return None   # mission terminee normalement
        demande = c.execute("""SELECT contenu FROM messages WHERE conversation_id=? AND role='user' AND extra IS NULL
                               ORDER BY id DESC LIMIT 1""", (co["conversation_id"],)).fetchone()
    if not demande or not demande["contenu"]:
        return None
    return {"id": co["conversation_id"], "demande": demande["contenu"], "quand": co["derniere"]}
