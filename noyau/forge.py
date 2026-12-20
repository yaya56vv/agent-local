"""La boite a outils forges par Agent Local (decision du 27/11/2026).

Un outil forge est un petit CALCUL ecrit par le modele : une fonction `executer(**arguments)` qui recoit des donnees
et rend un resultat. Le programme garde la main :
  - controle du code (importations permises, aucune fonction de fichier, de programme ni de reseau) ;
  - au moins deux tests fournis avec le code, executes a part (forge_executeur.py, le vigile) : un seul echec et
    l'outil n'est pas garde ;
  - rangement dans outils_forges/<nom>/ (outil.py + outil.json), version precedente dans outils_forges/_corbeille ;
  - inscription au registre des lecons (sorte 'outil'), retirable et remise ; ce que l'utilisateur a retire ne revient pas.
L'outil ne lit ni n'ecrit RIEN lui-meme : un parametre "x-fichier": "lecture" est lu ici (barrieres des zones
interdites et perimetre de l'outil fichiers) ; un parametre "x-fichier": "ecriture" designe un NOUVEAU fichier ecrit
ici avec le resultat (outil classe « modifie » par le garde-fou 13 d'agent.py : accord de l'utilisateur, comme le terminal).
"""
import ast
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import competences
import filet
import memoire
from forge_executeur import MODULES_PERMIS
import etiquettes

ICI = Path(__file__).parent
DOSSIER = ICI / "outils_forges"
CORBEILLE = DOSSIER / "_corbeille"
EXECUTEUR = ICI / "forge_executeur.py"

# Limites validees par l'utilisateur le 27/11/2026
LIGNES_MAX = 200
TESTS_MIN, TESTS_MAX = 2, 10
DELAI_TEST, DELAI_TESTS, DELAI_EXECUTION = 10, 60, 30   # secondes
FICHIER_MAX = 5 * 2**20                                # octets lus pour un parametre fichier
RESULTAT_MAX = 20000                                   # caracteres rendus au modele
CREATIONS_SEMAINE, AMELIORATIONS_SEMAINE, OUTILS_MAX = 5, 10, 30
# Le signalement au bilan (echecs de suite, outil qui ne sert plus) est fait par le bibliothecaire (bibliotheque.py)
# a partir des compteurs ci-dessous (usages, echecs, echecs_de_suite, dernier_usage).

TYPES = {"string", "number", "integer", "boolean", "array", "object"}
NOMS_REFUSES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr",
                "delattr", "breakpoint", "input", "help", "exit", "quit", "memoryview"}
# Attributs refuses : fonctions de fichier de numpy (certaines passent par du code C, hors de portee du vigile),
# acces aux modules du systeme et a la mecanique interne de Python (cadres d'execution, code compile...)
ATTRIBUTS_REFUSES = {"load", "save", "savez", "savez_compressed", "savetxt", "loadtxt", "genfromtxt", "fromfile",
                     "tofile", "memmap", "fromregex", "DataSource", "ctypeslib", "ctypes", "lib", "f2py", "distutils",
                     "testing", "os", "sys", "system", "popen", "open", "subprocess", "shutil", "builtins", "modules",
                     "import_module", "reload", "loader", "spec"}
PREFIXES_REFUSES = ("_", "f_", "gi_", "cr_", "ag_", "tb_", "co_", "func_")


# ---------- controle du code ----------
def verifier_code(code):
    """Leve ValueError avec la liste des problemes ; ne renvoie rien si le code est acceptable."""
    if len(code.splitlines()) > LIGNES_MAX:
        raise ValueError(f"code trop long ({len(code.splitlines())} lignes, {LIGNES_MAX} au plus)")
    try:
        arbre = ast.parse(code)
    except SyntaxError as e:
        raise ValueError(f"code invalide : {e}")
    problemes = []
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            problemes += [f"importation non permise : {a.name}" for a in n.names
                          if a.name.split(".")[0] not in MODULES_PERMIS]
        elif isinstance(n, ast.ImportFrom):
            if n.level or not n.module or n.module.split(".")[0] not in MODULES_PERMIS:
                problemes.append(f"importation non permise : {n.module}")
            problemes += [f"nom non permis : {a.name}" for a in n.names
                          if a.name in ATTRIBUTS_REFUSES or a.name.startswith(PREFIXES_REFUSES) or a.name == "*"]
        elif isinstance(n, ast.Name) and (n.id in NOMS_REFUSES or n.id.startswith("__")):
            problemes.append(f"fonction non permise : {n.id}")
        elif isinstance(n, ast.Attribute) and (n.attr in ATTRIBUTS_REFUSES or n.attr.startswith(PREFIXES_REFUSES)):
            problemes.append(f"attribut non permis : .{n.attr}")
    if not any(isinstance(n, ast.FunctionDef) and n.name == "executer" for n in arbre.body):
        problemes.append("le code doit definir une fonction executer(...) au premier niveau")
    if problemes:
        raise ValueError("code refuse : " + " ; ".join(dict.fromkeys(problemes)))


def verifier_signature(code, entrees):
    """8w (banc du 06/12 : un parametre « csv » qui masquait le module csv, puis executer(contenu) au lieu de csv) :
    avant tout test, executer(...) doit recevoir exactement les parametres declares (hors fichier ecrit), et aucun
    parametre ne doit porter le nom d'un module importe. Leve ValueError avec un message qui dit quoi corriger."""
    arbre = ast.parse(code)
    f = next(n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "executer")
    a = f.args
    noms = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    sans_defaut = noms[:len(a.posonlyargs + a.args) - len(a.defaults)] \
        + [x.arg for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is None]
    problemes = []
    if not a.kwarg:
        manquants = [e for e in entrees if e not in noms]
        if manquants:
            problemes.append("les arguments de executer doivent porter exactement le nom des parametres declares : "
                             f"{', '.join(entrees)} (tu as ecrit : {', '.join(noms) or 'aucun'})")
    inconnus = [n for n in sans_defaut if n not in entrees]
    if inconnus and not problemes:
        problemes.append(f"executer attend {', '.join(inconnus)}, qui n'est pas un parametre declare : declare-le dans "
                         "parametres ou donne-lui une valeur par defaut")
    modules = {(al.asname or al.name).split(".")[0] for n in ast.walk(arbre) if isinstance(n, (ast.Import, ast.ImportFrom))
               for al in n.names}
    problemes += [f"le parametre {e} masque le module importe {e} : renomme-le (par exemple {e}_texte) dans parametres "
                  "ET dans executer" for e in entrees if e in modules]
    if problemes:
        raise ValueError("code refuse : " + " ; ".join(problemes))


# ---------- execution a part (le vigile) ----------
def _executer(code, arguments, delai):
    """(ok, resultat ou message d'erreur) ; processus a part, dossier vide, environnement reduit, delai limite."""
    with tempfile.TemporaryDirectory(prefix="forge_") as travail:
        env = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"), "PYTHONIOENCODING": "utf-8"}
        try:
            r = subprocess.run([sys.executable, "-I", "-B", str(EXECUTEUR)],
                               input=json.dumps({"code": code, "arguments": arguments}, ensure_ascii=False),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=delai,
                               cwd=travail, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            return False, f"delai depasse ({delai:.0f} s)"
    try:
        sortie = json.loads(r.stdout)
    except ValueError:
        return False, (r.stderr or r.stdout or "aucune sortie").strip()[-600:]
    return bool(sortie.get("ok")), sortie.get("resultat") if sortie.get("ok") else sortie.get("erreur")


def _lignes(texte):
    """8w (banc du 06/12 : deux tests refuses pour l'alignement d'une colonne) : un texte compare ligne par ligne, chaque
    suite d'espaces comptee comme une seule, espaces de bord et lignes vides de la fin ignores."""
    return [" ".join(ligne.split()) for ligne in texte.strip().splitlines()]


def _egal(obtenu, attendu):
    if isinstance(obtenu, bool) or isinstance(attendu, bool):
        return obtenu == attendu
    if isinstance(obtenu, (int, float)) and isinstance(attendu, (int, float)):
        return math.isclose(obtenu, attendu, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(obtenu, str) and isinstance(attendu, str):
        return _lignes(obtenu) == _lignes(attendu)
    if isinstance(obtenu, list) and isinstance(attendu, list):
        return len(obtenu) == len(attendu) and all(_egal(a, b) for a, b in zip(obtenu, attendu))
    if isinstance(obtenu, dict) and isinstance(attendu, dict):
        return obtenu.keys() == attendu.keys() and all(_egal(obtenu[k], attendu[k]) for k in obtenu)
    return obtenu == attendu


def tester(code, tests):
    """La liste des echecs (vide = tous les tests passent)."""
    debut, echecs = time.monotonic(), []
    for i, t in enumerate(tests, 1):
        reste = DELAI_TESTS - (time.monotonic() - debut)
        if reste <= 1:
            echecs.append(f"test {i} : plus de temps ({DELAI_TESTS} s pour tous les tests)")
            break
        ok, resultat = _executer(code, t["arguments"], min(DELAI_TEST, reste))
        if not ok:
            echecs.append(f"test {i} : erreur {resultat}")
        elif not _egal(resultat, t["attendu"]):
            echecs.append(f"test {i} : attendu {json.dumps(t['attendu'], ensure_ascii=False)[:300]}, "
                          f"obtenu {json.dumps(resultat, ensure_ascii=False, default=str)[:300]}")
    return echecs


# ---------- description des parametres ----------
def _parametres(p):
    """Accepte un JSON Schema {"type": "object", "properties": ...} ou la forme courte {"nom": {"type": ...}}."""
    if not isinstance(p, dict):
        raise ValueError("parametres : un objet JSON est attendu")
    proprietes = p.get("properties") if "properties" in p else p
    if not isinstance(proprietes, dict) or not proprietes:
        raise ValueError("parametres : au moins un parametre est attendu")
    for nom, d in proprietes.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", nom) or not isinstance(d, dict) or d.get("type") not in TYPES:
            raise ValueError(f"parametre {nom} : nom en minuscules et type parmi {sorted(TYPES)}")
        if d.get("x-fichier") not in (None, "lecture", "ecriture") or (d.get("x-fichier") and d["type"] != "string"):
            raise ValueError(f"parametre {nom} : x-fichier vaut lecture ou ecriture, sur un parametre texte")
    if sum(d.get("x-fichier") == "ecriture" for d in proprietes.values()) > 1:
        raise ValueError("un seul parametre x-fichier: ecriture")
    requis = p.get("required", list(proprietes)) if "properties" in p else list(proprietes)
    return {"type": "object", "properties": proprietes, "required": [r for r in requis if r in proprietes]}


def _sorties(schema):
    return {k for k, d in schema["properties"].items() if d.get("x-fichier") == "ecriture"}


# ---------- le dossier ----------
def lire(nom):
    dossier = DOSSIER / competences.nom_propre(str(nom or ""))
    if not (dossier / "outil.json").is_file():
        return None
    meta = json.loads((dossier / "outil.json").read_text(encoding="utf-8"))
    meta["code"] = (dossier / "outil.py").read_text(encoding="utf-8")
    return meta


def lister():
    if not DOSSIER.is_dir():   # aucun outil forge pour l'instant (le dossier nait avec le premier outil)
        return []
    return [o for o in (lire(d.name) for d in sorted(DOSSIER.iterdir()) if d.is_dir() and not d.name.startswith("_"))
            if o]


def _ecrire_meta(meta):
    meta = {k: v for k, v in meta.items() if k != "code"}
    (DOSSIER / meta["nom"] / "outil.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def _mettre_de_cote(nom, suffixe=""):
    CORBEILLE.mkdir(parents=True, exist_ok=True)
    copie = CORBEILLE / f"{nom}_{datetime.now():%Y%m%d-%H%M%S-%f}{suffixe}"
    shutil.copytree(DOSSIER / nom, copie)
    return str(copie)


def supprimer(nom):
    """L'outil part dans la corbeille du dossier ; renvoie le chemin de la copie (ou None)."""
    n = competences.nom_propre(nom)
    if not (DOSSIER / n).is_dir():
        return None
    copie = _mettre_de_cote(n)
    shutil.rmtree(DOSSIER / n)
    return copie


def restaurer(nom, copie):
    """Remet une version de la corbeille ; la version actuelle y part a son tour (chemin renvoye)."""
    n = competences.nom_propre(nom)
    if not Path(copie).is_dir() or Path(copie).parent != CORBEILLE:
        raise ValueError("version introuvable dans la corbeille des outils")
    actuelle = _mettre_de_cote(n, "_avant") if (DOSSIER / n).is_dir() else None
    shutil.rmtree(DOSSIER / n, ignore_errors=True)
    shutil.copytree(copie, DOSSIER / n)
    return actuelle


def rechercher(texte, limite=3):
    """Les outils les plus proches d'une demande (mots en commun avec le nom et la description)."""
    mots = {m[:5] for m in re.findall(r"\w+", competences._simple(texte)) if len(m) > 2 and m not in memoire.MOTS_VIDES}
    notes = []
    for o in lister():
        tete = {m[:5] for m in re.findall(r"\w+", competences._simple(o["nom"].replace("-", " ") + " " + o["description"]))}
        note = len(mots & tete)
        if note >= 2:
            notes.append((note, o))
    return [o for _, o in sorted(notes, key=lambda x: -x[0])[:limite]]


# ---------- forger ----------
def _compte(action):
    import apprentissage
    depuis = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
    with apprentissage._cnx() as c:
        details = [l["detail"] for l in c.execute("SELECT detail FROM lecons WHERE sorte='outil' AND quand > ?", (depuis,))]
    return sum(json.loads(d or "{}").get("action") == action for d in details)


def forger(nom, description, parametres, code, tests, origine="mission"):
    """Cree (ou ameliore, meme nom) un outil ; leve ValueError si quelque chose manque ou si un test echoue."""
    import apprentissage
    n = competences.nom_propre(str(nom or ""))
    if not competences.NOM_VALIDE.match(n):
        raise ValueError("nom invalide (lettres, chiffres et tirets, 2 a 60 caracteres)")
    description = " ".join(str(description or "").split())
    if not 15 <= len(description) <= 400:
        raise ValueError("description de 15 a 400 caracteres : a quoi sert l'outil et quand l'utiliser")
    schema = _parametres(parametres)
    verifier_code(str(code or ""))
    if not isinstance(tests, list) or not TESTS_MIN <= len(tests) <= TESTS_MAX:
        raise ValueError(f"de {TESTS_MIN} a {TESTS_MAX} tests : [{{\"arguments\": {{...}}, \"attendu\": ...}}, ...]")
    sorties = _sorties(schema)
    verifier_signature(str(code), [k for k in schema["properties"] if k not in sorties])
    prets = []
    for t in tests:
        if not isinstance(t, dict) or not isinstance(t.get("arguments"), dict) or "attendu" not in t:
            raise ValueError("chaque test : {\"arguments\": {...}, \"attendu\": resultat attendu}")
        prets.append({"arguments": {k: v for k, v in t["arguments"].items() if k not in sorties}, "attendu": t["attendu"]})
    if len({json.dumps(t["arguments"], sort_keys=True, ensure_ascii=False) for t in prets}) < 2:
        raise ValueError("au moins deux tests avec des entrees differentes")
    existe = (DOSSIER / n / "outil.json").is_file()
    if existe:
        action = "amelioration"
        if _compte(action) >= AMELIORATIONS_SEMAINE:
            raise ValueError(f"deja {AMELIORATIONS_SEMAINE} ameliorations d'outils cette semaine")
    else:
        action = "creation"
        apprentissage._deja_retire(f"{n} : {description}")
        # seuil plus haut que pour les souvenirs : « fichier », « texte », « lignes » reviennent dans bien des outils
        proche = next((o for o in lister() if apprentissage.semblable(description, o["description"], 0.75)), None)
        if proche:
            raise ValueError(f"un outil proche existe deja : {proche['nom']} ({proche['description']}). Ameliore-le "
                             f"en le forgeant de nouveau sous le nom {proche['nom']}, sans creer de doublon.")
        if len(lister()) >= OUTILS_MAX:
            raise ValueError(f"deja {OUTILS_MAX} outils forges : ameliore un outil existant")
        if _compte(action) >= CREATIONS_SEMAINE:
            raise ValueError(f"deja {CREATIONS_SEMAINE} nouveaux outils cette semaine")
    echecs = tester(code, prets)
    if echecs:
        raise ValueError("outil NON garde, des tests echouent : " + " | ".join(echecs))
    precedente = _mettre_de_cote(n, "_avant") if existe else None
    (DOSSIER / n).mkdir(parents=True, exist_ok=True)
    (DOSSIER / n / "outil.py").write_text(code, encoding="utf-8")
    ancien = lire(n) if existe else {}
    maintenant = datetime.now().isoformat(timespec="seconds")
    _ecrire_meta({"nom": n, "description": description, "parametres": schema, "tests": prets, "ecrit": bool(sorties),
                  "version": (ancien.get("version") or 0) + 1, "cree": ancien.get("cree") or maintenant, "maj": maintenant,
                  "usages": 0, "echecs": 0, "echecs_de_suite": 0, "dernier_usage": None})
    apprentissage.noter("outil", f"{n} : {description}", n, origine, action=action, precedente=precedente)
    return (f"Outil « {n} » {'ameliore' if existe else 'forge'} : {len(prets)} tests passes. Utilise-le avec "
            f"forge__utiliser_outil(nom=\"{n}\", arguments={{...}}).")


# ---------- utiliser ----------
def chemin_sur(chemin, zones, perimetre):
    """Le chemin reel, s'il est permis : jamais dans une zone interdite (meme deguise : nom court, lien, jonction),
    toujours dans le perimetre de l'outil fichiers (ses dossiers permis)."""
    brut = str(chemin or "").strip().strip('"')
    if len(brut) < 3 or brut[1:3] not in (":\\", ":/"):
        raise ValueError(f"chemin complet attendu (ex. C:\\Users\\...\\fichier.csv), pas « {brut} »")
    reel = os.path.realpath(brut)
    if filet.zone_citee(brut, zones) or filet.zone_citee(reel, zones):
        raise PermissionError(etiquettes.tete(etiquettes.REFUS) + f"{brut} est dans une zone interdite. N'y touche pas.")
    if not any(os.path.normcase(reel).startswith(os.path.normcase(p)) for p in perimetre):
        raise PermissionError(etiquettes.tete(etiquettes.REFUS) + f"{brut} est hors des disques permis ({', '.join(perimetre)}).")
    return reel


def _lire_fichier(chemin, zones, perimetre):
    reel = chemin_sur(chemin, zones, perimetre)
    if not os.path.isfile(reel):
        raise ValueError(f"le fichier {chemin} n'existe pas")
    if os.path.getsize(reel) > FICHIER_MAX:
        raise ValueError(f"le fichier {chemin} depasse {FICHIER_MAX // 2**20} Mo")
    brut = Path(reel).read_bytes()
    try:
        return brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        return brut.decode("cp1252", errors="replace")


def utiliser(nom, arguments, zones, perimetre):
    meta = lire(nom)
    if not meta:
        raise ValueError(f"aucun outil forge nomme « {nom} » (vois forge__lister_outils_forges)")
    arguments = arguments if isinstance(arguments, dict) else {}
    proprietes = meta["parametres"]["properties"]
    inconnus = [k for k in arguments if k not in proprietes]
    manquants = [k for k in meta["parametres"].get("required", []) if k not in arguments]
    if inconnus or manquants:
        raise ValueError(f"arguments de « {meta['nom']} » : {json.dumps(proprietes, ensure_ascii=False)}"
                         + (f" ; inconnus : {inconnus}" if inconnus else "") + (f" ; manquants : {manquants}" if manquants else ""))
    appel, sortie = {}, None
    for k, v in arguments.items():
        genre = proprietes[k].get("x-fichier")
        if genre == "lecture":
            appel[k] = _lire_fichier(v, zones, perimetre)
        elif genre == "ecriture":
            sortie = chemin_sur(v, zones, perimetre)
            if os.path.exists(sortie) or not os.path.isdir(os.path.dirname(sortie)):
                raise ValueError(f"{v} : il faut un NOUVEAU fichier dans un dossier qui existe (jamais d'ecrasement)")
        else:
            appel[k] = v
    ok, resultat = _executer(meta["code"], appel, DELAI_EXECUTION)
    meta.update(usages=meta["usages"] + 1, dernier_usage=datetime.now().isoformat(timespec="seconds"),
                echecs=meta["echecs"] + (not ok), echecs_de_suite=0 if ok else meta["echecs_de_suite"] + 1)
    _ecrire_meta(meta)
    if not ok:
        # 8s (grande epreuve du 02/12 : « JSONDecodeError : Invalid \escape » sur un chemin outils\x.py dans un texte JSON)
        aide = (" Dans un texte JSON passe en argument, ecris les chemins avec / (outils/x.py) ou double chaque \\."
                if "JSONDecodeError" in str(resultat) and "escape" in str(resultat) else "")
        return etiquettes.tete(etiquettes.ERREUR) + f"l'outil « {meta['nom']} » a echoue : {resultat}{aide}"
    texte = resultat if isinstance(resultat, str) else json.dumps(resultat, ensure_ascii=False, indent=1)
    if sortie:
        with open(sortie, "x", encoding="utf-8") as f:   # "x" : creation seulement, jamais d'ecrasement
            f.write(texte)
        return f"Resultat de « {meta['nom']} » enregistre dans {sortie} ({len(texte)} caracteres)."
    return texte if len(texte) <= RESULTAT_MAX else texte[:RESULTAT_MAX] + "\n[... resultat coupe a 20 000 caracteres]"
