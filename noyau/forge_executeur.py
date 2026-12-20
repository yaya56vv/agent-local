"""Le vigile des outils forges (decision du 27/11/2026).

Lance par forge.py dans un processus a part : `python -I -B forge_executeur.py`, dossier de travail vide, delai limite.
Recoit sur l'entree standard {"code": ..., "arguments": {...}} et rend sur la sortie standard
{"ok": true, "resultat": ...} ou {"ok": false, "erreur": "..."}.

Un outil forge est un CALCUL : il ne lit ni n'ecrit rien lui-meme (c'est mcp_forge.py qui lit et ecrit pour lui,
avec les barrieres habituelles). Deux verrous ici, derriere le controle du code fait par forge.verifier_code :
  - un crochet d'audit de Python (sys.addaudithook), pose AVANT l'execution du code de l'outil et que ce code ne
    peut pas retirer : ouverture de fichier hors des modules de Python, lancement de programme, reseau, ctypes,
    registre, liste de dossiers, suppression... sont arretes net ;
  - les importations hors de la liste blanche sont refusees.
Limite connue : du code C appele par une bibliotheque peut ouvrir un fichier sans passer par Python ; c'est pour cela
que forge.verifier_code refuse les fonctions de fichier de numpy, et que l'outil ne recoit jamais de chemin.
"""
import json
import os
import sys
from langue import t as tr

# Bibliotheques permises a un outil forge (liste unique, reprise par forge.verifier_code)
MODULES_PERMIS = {
    "re", "json", "math", "statistics", "datetime", "collections", "itertools", "functools", "csv", "string",
    "textwrap", "unicodedata", "decimal", "fractions", "difflib", "html", "hashlib", "base64", "calendar", "random",
    "bisect", "heapq", "operator", "dataclasses", "typing", "enum", "copy", "io", "numpy",
}
# Evenements d'audit toujours refuses une fois le vigile arme (prefixes)
EVENEMENTS_REFUSES = (
    "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile", "os.kill", "os.remove", "os.rename",
    "os.rmdir", "os.mkdir", "os.chmod", "os.symlink", "os.link", "os.truncate", "os.putenv", "os.unsetenv",
    "os.chdir", "os.listdir", "os.scandir", "os.listdrives", "os.listvolumes", "os.listmounts", "os.utime",
    "os.chown", "os.walk", "glob.", "shutil.", "subprocess.", "_winapi.", "socket.", "ctypes.", "winreg.", "msvcrt.",
    "_wmi.", "urllib.", "http.", "ftplib.", "smtplib.", "webbrowser.", "code.__new__", "function.__new__",
    "sys._getframe", "sys.addaudithook", "sys.setprofile", "sys.settrace", "cpython.", "marshal.", "pickle.",
    "builtins.input",
)
# Modules internes que meme une bibliotheque permise ne charge pas pour un outil forge
INTERNES_REFUSES = {"_ctypes", "_winapi", "_socket", "_ssl", "_overlapped", "_multiprocessing", "_posixsubprocess",
                    "_testcapi", "_testinternalcapi", "_interpreters", "_xxsubinterpreters", "_wmi", "_lzma", "_bz2"}
# Seuls les fichiers de code de Python peuvent etre relus (importations), jamais un fichier de donnees
EXTENSIONS_CODE = (".py", ".pyc", ".pyd", ".dll")


def _armer(dossiers_permis):
    """Pose le vigile, arme pour de bon : il n'a pas d'interrupteur, et son seul etat (une execution permise) vit
    dans sa fermeture, hors de portee du code de l'outil (pas de cadre d'execution ni de variable qui y mene)."""
    exec_permis = [1]

    def vigile(evenement, args):
        if evenement == "exec":   # une seule execution : celle du code de l'outil, lancee par ce fichier
            if exec_permis[0]:
                exec_permis[0] -= 1
                return
            raise PermissionError(tr("forge_executeur.execution_de_code_refusee"))
        if evenement == "open":
            chemin, mode = args[0], args[1] if len(args) > 1 else "r"
            if isinstance(chemin, int) or any(c in str(mode or "r") for c in "wax+"):
                raise PermissionError(tr("forge_executeur.un_outil_forge_n_ouvre"))
            reel = os.path.normcase(os.path.realpath(os.fspath(chemin)))
            if not (reel.endswith(EXTENSIONS_CODE) and any(reel.startswith(d) for d in dossiers_permis)):
                raise PermissionError(tr("forge_executeur.un_outil_forge_n_ouvre"))
            return
        if evenement == "import":
            racine = str(args[0]).split(".")[0]
            if racine in INTERNES_REFUSES or not (racine in MODULES_PERMIS or racine in sys.modules
                                                  or racine.startswith("_")):
                raise PermissionError(tr("forge_executeur.bibliotheque_non_permise", racine=racine))
            return
        if evenement.startswith(EVENEMENTS_REFUSES):
            raise PermissionError(tr("forge_executeur.action_refusee_a_un_outil", evenement=evenement))

    sys.addaudithook(vigile)


def principal():
    demande = json.loads(sys.stdin.read())
    # Les modules de Python lui-meme peuvent etre relus (importations) ; rien d'autre.
    permis = tuple({os.path.normcase(os.path.realpath(p)) + os.sep for p in (sys.prefix, sys.base_prefix)})
    # Les bibliotheques permises (et leurs dependances internes) sont chargees AVANT d'armer le vigile
    import importlib
    for nom in sorted(MODULES_PERMIS) + ["numpy.linalg", "numpy.random", "numpy.fft", "numpy.polynomial"]:
        importlib.import_module(nom)
    code = compile(demande["code"], "<outil forge>", "exec")
    arguments = demande.get("arguments", {})
    del demande
    _armer(permis)   # a partir d'ici, jusqu'a la fin du processus
    espace = {"__name__": "outil_forge"}
    try:
        exec(code, espace)
        if not callable(espace.get("executer")):
            raise ValueError(tr("forge_executeur.le_code_doit_definir_une"))
        resultat = espace["executer"](**arguments)
        texte = json.dumps({"ok": True, "resultat": resultat}, ensure_ascii=False, default=str)
    except BaseException as e:   # tout finit en message lisible, jamais en plantage silencieux
        texte = json.dumps({"ok": False, "erreur": f"{type(e).__name__} : {e}"[:2000]}, ensure_ascii=False)
    sys.stdout.write(texte)   # la sortie standard etait ouverte avant le vigile : rien a ouvrir


if __name__ == "__main__":
    principal()
