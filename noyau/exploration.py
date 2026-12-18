"""L'exploration du terrain.

Pendant un temps calme (5 min apres la fin d'une mission et de sa relecture, verifie par app.py), Agent Local decouvre
son terrain : les logiciels installes et l'organisation des dossiers de l'utilisateur. Il en garde UNE note courte par terrain,
dans le carnet (souvenir date, categorie « terrain », origine « exploration ») : visible dans « Ce que j'ai appris » et
le bilan, retirable et remise, comptee par le bibliothecaire.
Le PROGRAMME lit : noms de dossiers, nombre de fichiers par type et leurs dates, liste des logiciels du registre de
Windows. Il n'ouvre jamais un fichier, ne lance rien, ne sort jamais du PC. Le modele LOCAL resume, SANS aucun outil
(llm.discuter, outils vides) ; le programme verifie la note et l'ecrit (apprentissage.ranger_fait).
Jamais : les zones interdites, les mails (ni le dossier des pieces jointes), un nom de fichier, le contenu d'un document,
les liens et jonctions. Telechargements (contenu exterieur, sas) : note ecrite par le programme seul, sans aucun nom.
Chaque terrain une seule fois (table terrains) ; une nouvelle version d'un logiciel est un terrain nouveau.
"""
import asyncio
import json
import os
import re
import sqlite3
import time
import winreg
from collections import Counter
from datetime import datetime

import apprentissage
import filet
import memoire
from mcp_cloud import _contient_sensible

# Reglages valides par l'utilisateur le 28/11/2026
APRES = 3 * 60            # secondes apres la fin de la derniere mission (L'utilisateur, 29/11/2026 ; avant : 5 min)
ECART_TACHE = 5           # minutes : pas d'exploration si une tache planifiee arrive avant
DUREE_MAX = 3 * 60        # secondes par seance
TERRAINS_MAX = 5          # terrains par seance, une note chacun
ELEMENTS_MAX = 2000       # elements releves par terrain
PROFONDEUR = 2            # niveaux de sous-dossiers releves
NOTE_MAX = 300
CATEGORIE = "terrain"
TELECHARGEMENTS = os.path.join(os.path.expanduser("~"), "Downloads")
REPARSE = 0x400           # lien, jonction : jamais suivis
SANS_INTERET = re.compile(r"redistributable|runtime|\bupdate\b|correctif|hotfix|\bsdk\b|driver|pilote|\bkb\d+|"
                          r"language pack|module linguistique|bootstrap|helper|prerequisite|"
                          # outils de programmeur, inutiles a la plupart des utilisateurs (ils passaient avant
                          # leurs dossiers)
                          r"nsight|cuda|toolkit|physx|\bcli\b|visual studio|build tools|\bpython\b|\bnode\.?js\b|\bgit\b|cmake|"
                          r"inno setup|programming language|software development kit|\bninja\b|ripgrep|oneapi|asp\.net|"
                          r"clr types|^vs_|compatibility fix",
                          re.I)

SCHEMA = """CREATE TABLE IF NOT EXISTS terrains (cle TEXT PRIMARY KEY, genre TEXT NOT NULL, nom TEXT NOT NULL,
  empreinte TEXT, quand TEXT NOT NULL)"""
CONSIGNE = (
    "Tu es Agent Local. Tu decouvres l'ordinateur de l'utilisateur pour etre plus rapide et plus juste dans tes prochaines "
    "missions. Le programme a releve ci-dessous UN element (un dossier ou un logiciel). Ecris UNE note courte "
    f"({NOTE_MAX} caracteres au plus), en francais : ce que c'est, ou c'est (le chemin exact, tel qu'il est ecrit), et "
    "a quoi ca sert ou ce qu'on y range. N'invente rien : pour un logiciel que tu ne connais pas, dis seulement ce qui "
    "est releve. N'ecris « vide » que si le releve dit DOSSIER VIDE. N'appelle aucun outil. Reponds UNIQUEMENT en JSON : {\"note\": \"...\"}, ou {\"note\": \"\"} s'il n'y "
    "a rien d'utile a retenir.")


def _cnx():
    c = memoire.connexion()
    c.execute(SCHEMA)
    return c


def _dedans(chemin, racine):
    chemin, racine = os.path.normcase(os.path.abspath(chemin)), os.path.normcase(os.path.abspath(racine)).rstrip("\\")
    return chemin == racine or chemin.startswith(racine + "\\")


def _interdit(chemin, perimetre):
    return any(_dedans(chemin, z) for z in perimetre["zones"] + perimetre["exclus"]) \
        or filet.zone_citee(chemin, perimetre["zones"]) is not None


# ---------- les terrains ----------
def _logiciels():
    """Logiciels du registre de Windows (lecture seule) : {nom, version, editeur, dossier, date}."""
    vus, resultat = set(), []
    for racine, chemin in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                           (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
        try:
            cle = winreg.OpenKey(racine, chemin)
        except OSError:
            continue
        with cle:
            for i in range(winreg.QueryInfoKey(cle)[0]):
                try:
                    with winreg.OpenKey(cle, winreg.EnumKey(cle, i)) as s:
                        v = {}
                        for champ in ("DisplayName", "DisplayVersion", "Publisher", "InstallLocation", "InstallDate",
                                      "SystemComponent", "ParentKeyName", "ReleaseType"):
                            try:
                                v[champ] = winreg.QueryValueEx(s, champ)[0]
                            except OSError:
                                pass
                except OSError:
                    continue
                nom = str(v.get("DisplayName") or "").strip()
                if (not nom or v.get("SystemComponent") == 1 or v.get("ParentKeyName") or v.get("ReleaseType")
                        or SANS_INTERET.search(nom) or nom.lower() in vus):
                    continue
                vus.add(nom.lower())
                resultat.append({"nom": nom, "version": str(v.get("DisplayVersion") or ""),
                                 "editeur": str(v.get("Publisher") or ""),
                                 "dossier": str(v.get("InstallLocation") or "").strip().strip('"').rstrip("\\"),
                                 "date": str(v.get("InstallDate") or "")})
    return resultat


def _dossiers(perimetre):
    """Les dossiers personnels et leurs sous-dossiers de premier niveau (Telechargements : un seul terrain)."""
    resultat = []
    for racine in perimetre["personnels"]:
        # regle 53 (17/12/2026) : un dossier prive (Perso, Sante...) n'est jamais un terrain
        if not os.path.isdir(racine) or _interdit(racine, perimetre) or memoire.dossier_prive(racine):
            continue
        resultat.append(racine)
        if _dedans(racine, TELECHARGEMENTS):
            continue
        try:
            for e in os.scandir(racine):
                if (e.is_dir(follow_symlinks=False) and not e.name.startswith(".")
                        and not e.stat(follow_symlinks=False).st_file_attributes & REPARSE
                        and not _interdit(e.path, perimetre) and not memoire.dossier_prive(e.name)):
                    resultat.append(e.path)
        except OSError:
            continue
    return resultat


def _court(nom):
    """« LibreOffice 25.8.2.2 (x64) » -> « libreoffice » : ce qu'une mission cite pour parler du logiciel."""
    mots = [m for m in re.findall(r"[a-zA-Z][\w+\-]*", nom) if not re.search(r"\d", m)]
    return " ".join(mots[:2]).lower()


def indices(messages):
    """Fin de mission (quelques millisecondes) : chemins et textes des outils appeles, pour explorer d'abord ce qui
    touche a la mission qui vient de finir."""
    chemins, textes = [], []
    for m in messages:
        for a in m.get("tool_calls") or []:
            arguments = a["function"].get("arguments") or ""
            textes.append(a["function"]["name"] + " " + arguments)
            try:
                chemins += list(filet.chemins(json.loads(arguments or "{}")))
            except ValueError:
                pass
    return {"chemins": chemins, "texte": " ".join(textes).lower()[:20000]}


def a_explorer(indices_mission, perimetre):
    """Les terrains jamais explores (ou un logiciel dans une nouvelle version), dans l'ordre : ceux de la mission qui
    vient de finir, les logiciels installes depuis 30 jours, les dossiers, puis les autres logiciels."""
    with _cnx() as c:
        faits = {l["cle"]: l["empreinte"] for l in c.execute("SELECT cle, empreinte FROM terrains")}
    terrains = []
    for chemin in _dossiers(perimetre):
        cle = "dossier:" + os.path.normcase(chemin)
        if cle not in faits:
            terrains.append({"cle": cle, "genre": "dossier", "nom": chemin, "empreinte": None,
                             "mission": any(_dedans(p, chemin) for p in indices_mission["chemins"]),
                             "rang": 1})   # dossiers avant les logiciels (L'utilisateur, 28/11/2026)
    recent = (datetime.now().toordinal() - 30)
    for l in _logiciels():
        cle = "logiciel:" + l["nom"].lower()
        if faits.get(cle, "\0") == l["version"] or (l["dossier"] and _interdit(l["dossier"], perimetre)):
            continue
        court = _court(l["nom"])
        try:
            nouveau = datetime.strptime(l["date"][:8], "%Y%m%d").toordinal() >= recent
        except ValueError:
            nouveau = False
        terrains.append({"cle": cle, "genre": "logiciel", "nom": l["nom"], "empreinte": l["version"], "infos": l,
                         "mission": len(court) >= 4 and court in indices_mission["texte"], "rang": 2 if nouveau else 3})
    # ceux de la mission d'abord, le plus precis en tete (un sous-dossier avant son dossier personnel)
    return sorted(terrains, key=lambda t: (0, -len(t["nom"])) if t["mission"] else (t["rang"], 0))


# ---------- le plan des dossiers (programme seul) ----------
# Decision de l'utilisateur du 28/11/2026 (seance 8) : un plan LEGER de ses dossiers personnels, noms seulement, jamais le
# contenu ; ni zone interdite, ni pieces jointes, ni banc d'essai (perimetre["exclus"]), ni liens ou jonctions, et jamais
# Telechargements (un nom venu d'Internet peut porter un piege). Releve au plus une fois par jour pendant l'exploration,
# sans modele ; il n'entre jamais en entier dans la conversation : seuls les noms qui ressemblent a une demande qui
# parle d'un fichier rejoignent la ligne « mes fichiers recents » (agent._fichiers_recents).
PLAN_MAX = 20000          # fichiers releves au plus
PLAN_PROPOSES = 5         # noms ajoutes a la fin du fil, au plus
PLAN_MOT_COMMUN = 100     # un mot present dans plus de noms que cela ne designe aucun fichier
SCHEMA_PLAN = """CREATE TABLE IF NOT EXISTS plan_fichiers (chemin TEXT PRIMARY KEY, simple TEXT NOT NULL,
  modifie TEXT NOT NULL, releve TEXT NOT NULL)"""


def _cnx_plan():
    c = memoire.connexion()
    c.execute(SCHEMA_PLAN)
    return c


def relever_plan(perimetre):
    """Le plan, au plus une fois par jour : le nombre de fichiers releves, ou None s'il est deja du jour."""
    aujourd_hui = datetime.now().date().isoformat()
    with _cnx_plan() as c:
        if (c.execute("SELECT max(releve) FROM plan_fichiers").fetchone()[0] or "") >= aujourd_hui:
            return None
    fichiers, pile = [], [r for r in perimetre["personnels"]
                          if os.path.isdir(r) and not _dedans(r, TELECHARGEMENTS) and not _interdit(r, perimetre)]
    while pile and len(fichiers) < PLAN_MAX:
        try:
            entrees = list(os.scandir(pile.pop()))
        except OSError:
            continue
        for e in entrees:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_file_attributes & REPARSE or e.name.startswith(".") or e.name.lower() == "desktop.ini":
                continue
            if e.is_dir(follow_symlinks=False):
                if not _dedans(e.path, TELECHARGEMENTS) and not _interdit(e.path, perimetre) \
                        and not memoire.dossier_prive(e.name):   # dossier prive : aucun nom releve (29/11/2026)
                    pile.append(e.path)
            elif len(fichiers) < PLAN_MAX and not memoire.personnel(e.name):
                fichiers.append((e.path, _simple_nom(e.path),
                                 datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"), aujourd_hui))
    with _cnx_plan() as c:
        c.execute("DELETE FROM plan_fichiers")
        c.executemany("INSERT OR REPLACE INTO plan_fichiers VALUES (?,?,?,?)", fichiers)
    return len(fichiers)


def _simple_nom(chemin):
    """Le nom du fichier et celui de son dossier, sans accents (« Lettre.docx » dans « Archives »)."""
    import competences
    return competences._simple(os.path.basename(os.path.dirname(chemin)) + " " + os.path.splitext(
        os.path.basename(chemin))[0])


def chercher_plan(demande, exclus=()):
    """Les fichiers du plan dont le nom ressemble a la demande : [(chemin, modifie)], le plus ressemblant puis le plus
    recent d'abord ; un mot present dans trop de noms ne compte pas. Seulement ceux qui existent encore."""
    import competences
    mots = {m for m in re.findall(r"\w+", competences._simple(demande)) if len(m) >= 4 and m not in memoire.MOTS_VIDES}
    try:   # lecture seule : sans plan encore releve, rien (la table n'est creee que par relever_plan)
        return _chercher_plan(mots, exclus)
    except sqlite3.OperationalError:
        return []


def _chercher_plan(mots, exclus):
    with memoire.connexion() as c:
        utiles = [m for m in mots
                  if 0 < c.execute("SELECT count(*) FROM plan_fichiers WHERE simple LIKE ?", (f"%{m}%",)).fetchone()[0]
                  <= PLAN_MOT_COMMUN]
        if not utiles:
            return []
        lignes = c.execute("SELECT chemin, simple, modifie FROM plan_fichiers WHERE "
                           + " OR ".join("simple LIKE ?" for _ in utiles), [f"%{m}%" for m in utiles]).fetchall()
    notes = sorted(((sum(m in l["simple"] for m in utiles), l["modifie"], l["chemin"]) for l in lignes), reverse=True)
    return [(chemin, modifie) for _, modifie, chemin in notes
            if os.path.isfile(chemin) and not _dedans(chemin, TELECHARGEMENTS)
            and not any(_dedans(chemin, z) for z in exclus)][:PLAN_PROPOSES]


# ---------- relever (programme seul) ----------
def _releve(dossier, perimetre):
    """{sous-dossier relatif: (Counter des types, annee min, annee max)} sur PROFONDEUR niveaux ; jamais un nom de
    fichier, jamais un lien ou une jonction, jamais une zone interdite."""
    resultat, vus, pile = {}, 0, [(dossier, 0)]
    while pile and vus < ELEMENTS_MAX:
        courant, niveau = pile.pop()
        types, annees = Counter(), []
        try:
            entrees = list(os.scandir(courant))
        except OSError:
            continue
        for e in entrees:
            vus += 1
            if vus > ELEMENTS_MAX:
                break
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_file_attributes & REPARSE or e.name.startswith(".") or e.name.lower() == "desktop.ini":
                continue
            if e.is_dir(follow_symlinks=False):
                if memoire.dossier_prive(e.name):   # dossier prive : ni nomme ni decrit (regle 53, 17/12/2026)
                    continue
                if niveau < PROFONDEUR and not _interdit(e.path, perimetre):
                    pile.append((e.path, niveau + 1))
            else:
                types[os.path.splitext(e.name)[1].lower() or "(sans extension)"] += 1
                annees.append(datetime.fromtimestamp(st.st_mtime).year)
        resultat[os.path.relpath(courant, dossier)] = (types, min(annees, default=None), max(annees, default=None))
    return resultat


def _decrire_types(types, n=4):
    return ", ".join(f"{ext} {nb}" for ext, nb in types.most_common(n))


def _description(t, perimetre):
    if t["genre"] == "logiciel":
        l = t["infos"]
        programmes = []
        if l["dossier"] and os.path.isdir(l["dossier"]):
            try:
                programmes = sorted(e.name for e in os.scandir(l["dossier"]) if e.name.lower().endswith(".exe"))[:15]
            except OSError:
                pass
        return (f"LOGICIEL : {l['nom']}\nversion : {l['version'] or '?'}\nediteur : {l['editeur'] or '?'}\n"
                f"dossier d'installation : {l['dossier'] or '?'}\nprogrammes dans ce dossier : "
                f"{', '.join(programmes) or '?'}")
    lignes = [f"DOSSIER : {t['nom']}"]
    releves = _releve(t["nom"], perimetre)
    # 29/11/2026 : « 0 fichier(s) dans le dossier lui-meme » devenait « dossier vide, mais contenant 71 fichiers » :
    # le programme ecrit lui-meme le total, et « vide » seulement quand c'est vrai (verifier refuse le reste)
    t["total"] = sum(sum(v[0].values()) for v in releves.values())
    sous = len([r for r in releves if r != "."])
    lignes.append("TOTAL : DOSSIER VIDE (aucun fichier, aucun sous-dossier)" if not t["total"] and not sous else
                  f"TOTAL : {t['total']} fichier(s) en tout, dans le dossier et ses {sous} sous-dossier(s) releves"
                  + (" ; aucun fichier pose directement dans le dossier lui-meme (tout est range dans ses sous-dossiers)"
                     if t["total"] and not sum(releves.get(".", (Counter(),))[0].values()) else "")
                  + (" ; aucun fichier (seulement des sous-dossiers vides)" if not t["total"] else ""))
    for rel, releve in sorted(releves.items()):
        types, de, a = releve
        nb = sum(types.values())
        dates = f", {de}" + (f" a {a}" if a != de else "") if de else ""
        lignes.append(f"- {'(dans le dossier lui-meme)' if rel == '.' else rel} : {nb} fichier(s)"
                      + (f" ({_decrire_types(types)}){dates}" if nb else ""))
    return "\n".join(lignes[:120])


def _note_telechargements(t, perimetre):
    """Contenu exterieur (sas) : note ecrite par le programme seul, sans le modele et sans aucun nom."""
    releve = _releve(t["nom"], perimetre)
    types = sum((v[0] for v in releve.values() if v), Counter())
    if not types:
        return None
    n = sum(types.values())
    return (f"Le dossier Telechargements ({t['nom']}) contient {n} fichier{'s' if n > 1 else ''}, surtout des "
            f"{', '.join(ext for ext, _ in types.most_common(3))} (releve du {datetime.now():%d/%m/%Y}).")


# ---------- verifier ----------
CHEMIN = re.compile(r"[A-Za-z]:\\[^\n,;()«»\"]*")


def _chemins_justes(note, racine):
    """Chaque chemin cite existe et appartient au terrain explore (le modele ne doit rien inventer)."""
    for m in CHEMIN.finditer(note):
        texte = m.group(0)
        # le chemin peut contenir des espaces (C:\Program Files\...) : on garde le plus long debut qui existe, coupe a
        # une espace seulement (couper a un \ accepterait un sous-dossier invente : ...\Administratif\Impots)
        coupes = [i for i, ch in enumerate(texte) if ch == " " and i > 3] + [len(texte)]
        trouve = next((texte[:i].rstrip(" .:") for i in reversed(coupes) if os.path.exists(texte[:i].rstrip(" .:"))),
                      None)
        if not trouve or not racine or not _dedans(trouve, racine):
            return False
    return True


def verifier(note, t, perimetre):
    """La note propre, ou None si elle est fausse ou interdite."""
    note = " ".join(str(note or "").split())
    if not 10 <= len(note) <= NOTE_MAX or filet.zone_citee(note, perimetre["zones"]) or _contient_sensible(note):
        return None
    racine = t["infos"]["dossier"] if t["genre"] == "logiciel" else t["nom"]
    if not _chemins_justes(note, racine):
        return None
    if t.get("total") and re.search(r"\bvides?\b", note.lower()):   # « vide » alors qu'il y a des fichiers
        return None
    nom = _court(t["nom"]) if t["genre"] == "logiciel" else os.path.basename(t["nom"]).lower()
    if not nom or nom.split()[0] not in note.lower():   # la note parle bien de ce terrain
        return None
    return note


def _marquer(t):
    with _cnx() as c:
        c.execute("INSERT OR REPLACE INTO terrains(cle, genre, nom, empreinte, quand) VALUES (?,?,?,?,?)",
                  (t["cle"], t["genre"], t["nom"], t["empreinte"], datetime.now().isoformat(timespec="seconds")))


# ---------- la seance ----------
async def explorer(url, terrains, perimetre, signaler, complete=False):
    """Une seance : au plus TERRAINS_MAX terrains et DUREE_MAX secondes. Chaque terrain est marque juste apres sa
    note : une seance coupee par une demande de l'utilisateur reprend plus tard au terrain suivant.
    complete (« Fais ton exploration complete », decision du 29/11/2026) : tous les terrains restants, sans ces
    deux limites, avec une ligne d'avancement et un resume ; memes regles pour tout le reste. La pause de chauffe joue
    avant chaque terrain (chaque note est une demande au modele, llm.discuter)."""
    from reve import _demander   # meme appel au modele que le reve : JSON, aucun outil
    debut, notes, ecartees, faits = time.monotonic(), [], 0, 0
    a_faire = terrains if complete else terrains[:TERRAINS_MAX]
    await signaler({"type": "exploration", "etat": "debut", "complete": complete, "total": len(a_faire)})
    try:
        for t in a_faire:
            if not complete and time.monotonic() - debut > DUREE_MAX:
                break
            if complete:
                await signaler({"type": "exploration", "etat": "avancement", "numero": faits + 1,
                                "total": len(a_faire), "nom": t["infos"]["nom"] if t["genre"] == "logiciel"
                                else os.path.basename(t["nom"])})
            note, du_modele = await _une_note(t, perimetre, url, _demander)
            if note:
                try:
                    # une note du modele qui ressemble a ce que l'utilisateur a retire ne revient pas ; la phrase fixe du
                    # programme (dossier personnel, Telechargements) ressemblait par ses seuls mots de chemin a un plan
                    # oublie (29/11/2026) : elle n'est jamais redite, son terrain etant marque fait
                    if du_modele:
                        apprentissage._deja_retire(note)
                    apprentissage.ranger_fait(note, CATEGORIE, "exploration")
                    notes.append(note)
                except ValueError:   # deja su, refuse ou retire par l'utilisateur : rien de plus a noter
                    ecartees += 1
            else:
                ecartees += 1
            _marquer(t)
            faits += 1
    except asyncio.CancelledError:   # une demande de l'utilisateur : ce qui est fait reste fait
        if complete:
            await signaler({"type": "exploration", "etat": "fin", "complete": True, "notes": notes,
                            "ecartees": ecartees, "restants": len(a_faire) - faits})
        raise
    await signaler({"type": "exploration", "etat": "fin", "notes": notes, "complete": complete, "ecartees": ecartees,
                    "restants": len(a_faire) - faits, "duree": round(time.monotonic() - debut)})
    return notes


async def _une_note(t, perimetre, url, _demander):
    """(note du terrain ou None, ecrite par le modele ?) ; None : rien d'utile, refusee par le controle, zone interdite."""
    if t["genre"] == "dossier" and _dedans(t["nom"], TELECHARGEMENTS):
        return await asyncio.to_thread(_note_telechargements, t, perimetre), False
    description = await asyncio.to_thread(_description, t, perimetre)
    if filet.zone_citee(description, perimetre["zones"]):
        return None, False
    reponse = await _demander(url, CONSIGNE, description)
    return await asyncio.to_thread(verifier, reponse.get("note"), t, perimetre), True
