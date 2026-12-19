"""Les deux moteurs du modele local (version 1.1.0).

- llama.cpp : toutes les cartes NVIDIA, modeles au format GGUF.
- ninfer    : NVIDIA GeForce RTX 3090 seulement (https://github.com/ashalliants/ninfer-3090), modele Qwen3.8-27B au
              format .ninfer. Mesure du 26/11/2026 sur une RTX 3090, meme modele : environ 2,5 fois plus rapide que
              llama.cpp (100 contre 57 jetons/s en francais, document de 14 000 jetons lu en 5 s contre 13).

Le lanceur demarre le moteur choisi (lanceur.moteur dans config.json, "llama" par defaut) ; le bouton « Moteur » de la
fenetre bascule de l'un a l'autre quand les deux sont installes. Regle : on n'arrete JAMAIS un programme qu'on n'a pas
lance soi-meme (numero note dans donnees\\moteur.pid).

Ligne de commande (utilisee par lancer_agent_local.ps1) :
  python moteurs.py etat        -> JSON : moteur choisi, installe, deja lance par nous, pret
  python moteurs.py demarrer    -> lance le moteur choisi, affiche son numero de processus
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

import reglages
from langue import t as tr

SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
FICHIER_PID = reglages.DONNEES / "moteur.pid"
ANCIEN_PID = reglages.DONNEES / "llama-server.pid"   # versions 1.0.x
JOURNAUX = {"llama": reglages.DONNEES / "llama-server.log", "ninfer": reglages.DONNEES / "ninfer-serveur.log"}
GABARIT_NINFER = reglages.NOYAU / "gabarit_ninfer_amorce.jinja"
# profil de l'archive officielle (choix du 18/12/2026 : DFlash2, le plus rapide, celui que le projet conseille)
PROFIL_NINFER = Path("profiles") / "qwen38-27b-tuned-dflash2.json"
VEILLE_NINFER = 480   # secondes sans demande avant que ninfer rende la carte (8 min) ; relu depuis le fichier au reveil
RESERVE_NINFER = reglages.DONNEES / "reserve-ninfer"   # par defaut ; "ninfer_reserve" dans le lanceur pour un autre disque
CONTEXTE_MAX_NINFER = 188416   # memoire maximale avec la vision sur une RTX 3090 (24 Go)
NOMS = {"ninfer": "ninfer", "llama": "llama.cpp"}
LOCAUX = tuple(NOMS)   # les moteurs locaux du modele
_VERROU = threading.Lock()   # basculer() et relancer() : jamais deux moteurs charges en meme temps sur la carte
CARTE_OCCUPEE = tr("moteurs.carte_occupee")


def _lanceur():
    return reglages.charger().get("lanceur", {})


def _chemin(valeur):
    return os.path.expandvars(str(valeur or "").strip())


def _taille_reserve(valeur):
    """Taille de la reserve de ninfer en Gio (Reglages) : 20 par defaut, entre 1 et 500."""
    try:
        return min(500, max(1, int(float(valeur))))
    except (TypeError, ValueError):
        return 20


def _fichier(valeur):
    try:
        return bool(valeur) and Path(_chemin(valeur)).is_file()
    except (OSError, ValueError):
        return False


def choisi(lanceur=None):
    lanceur = lanceur if lanceur is not None else _lanceur()
    return lanceur.get("moteur") if lanceur.get("moteur") in NOMS else "llama"


def fichiers(nom, lanceur=None):
    """(programme, modele) du moteur, tels qu'ecrits dans config.json."""
    lanceur = lanceur if lanceur is not None else _lanceur()
    if nom == "ninfer":
        return _chemin(lanceur.get("ninfer_serveur")), _chemin(lanceur.get("ninfer_modele"))
    return _chemin(lanceur.get("llama_server")), _chemin(lanceur.get("modele"))


def installes(lanceur=None):
    lanceur = lanceur if lanceur is not None else _lanceur()
    return {nom: all(_fichier(f) for f in fichiers(nom, lanceur)) for nom in NOMS}


def nom_modele(moteur):
    """Le modele que sert un moteur, tel que l'utilisateur le lit (fenetre, « ou en es-tu ? ») : le nom de son fichier."""
    return Path(fichiers(moteur)[1]).stem or NOMS.get(moteur, moteur)


def _ram_go():
    class Etat(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    e = Etat()
    e.dwLength = ctypes.sizeof(Etat)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
    return e.ullTotalPhys / 2**30


def index_3090():
    """Numero (ordre nvidia-smi) de la premiere RTX 3090, '' si aucune."""
    try:
        sortie = subprocess.run(["nvidia-smi", "--query-gpu=index,name", "--format=csv,noheader"], capture_output=True,
                                text=True, timeout=15, creationflags=SANS_FENETRE).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    for ligne in sortie.splitlines():
        index, _, nom = ligne.partition(",")
        if est_3090(nom):
            return index.strip()
    return ""


def est_3090(nom):
    nom = str(nom).upper()
    return "RTX 3090" in nom and "3090 TI" not in nom


def carte_du_modele(lanceur=None):
    """Numero (ordre nvidia-smi) de la carte qui porte le modele, lu par la chauffe et le banc : celle des reglages,
    sinon la 3090 pour ninfer, sinon la premiere carte."""
    lanceur = lanceur if lanceur is not None else _lanceur()
    carte = str(lanceur.get("carte_principale", "")).strip()
    if carte == "" and choisi(lanceur) == "ninfer":
        carte = index_3090()
    return carte or "0"


def commande(nom, lanceur=None, vision=None):
    """(programme, arguments, dossier, environnement) pour demarrer le moteur."""
    conf = reglages.charger()
    lanceur = lanceur if lanceur is not None else conf.get("lanceur", {})
    if vision is None:
        vision = bool(conf.get("modules", {}).get("vision"))
    exe, modele = fichiers(nom, lanceur)
    hote, port = str(lanceur.get("hote") or "127.0.0.1"), str(lanceur.get("port") or 8090)
    contexte = int(lanceur.get("contexte") or 65536)
    carte = str(lanceur.get("carte_principale", "")).strip()
    # Numerotation des cartes : celle de nvidia-smi (et de l'assistant), pas l'ordre « la plus rapide d'abord » de CUDA.
    env = {**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}
    if nom == "ninfer":
        contexte = min(contexte, CONTEXTE_MAX_NINFER)
        arguments = [modele, "--config", str(Path(exe).parent / PROFIL_NINFER),
                     "--max-context", str(contexte), "--kv-capacity", str(contexte), "--max-concurrency", "1",
                     "--ngram-draft-tokens", "15", "--min-p", "0.03", "--presence-penalty", "0.5",
                     # gabarit de Qwen3.8 avec l'amorce de reflexion dans la langue de l'utilisateur (voir llm_ninfer.py)
                     "--chat-template", str(GABARIT_NINFER), "--host", hote, "--port", port,
                     # veille : apres VEILLE_NINFER s sans demande, la carte est rendue (environ 15 Go) ; la demande
                     # suivante la reprend, poids relus depuis le fichier (aucune memoire vive prise pendant la veille)
                     "--model-suspend", "--sleep-idle-seconds", str(VEILLE_NINFER), "--suspend-weights", "artifact",
                     # une reflexion qui repete les memes passages est close et le modele repond
                     "--reasoning-loop", "conclude"]
        # reserve sur le disque : le debut deja calcule (outils, consigne) et les conversations survivent a un
        # redemarrage (7 jours) ; les sessions d'une autre version ou d'un autre modele sont ignorees et vieillissent
        reserve = Path(_chemin(lanceur.get("ninfer_reserve")) or RESERVE_NINFER)
        try:   # dossier choisi dans les Reglages ; illisible ou relatif : celui d'Agent Local
            if not reserve.is_absolute():
                raise OSError
            reserve.mkdir(parents=True, exist_ok=True)
        except OSError:
            reserve = RESERVE_NINFER
            reserve.mkdir(parents=True, exist_ok=True)
        arguments += ["--context-store", str(reserve),
                      "--context-store-max-gib", str(_taille_reserve(lanceur.get("ninfer_reserve_go"))),
                      "--context-store-ttl-hours", "168", "--context-store-idle-seconds", "30",
                      "--context-store-restore-seconds", "20"]
        if vision:
            arguments += ["--vision", "--vision-residency", "overlay"]
        if _ram_go() >= 48:   # garde l'historique de conversation en memoire vive (8 Gio) : seulement si elle abonde
            arguments += ["--host-context-mib", "8192"]
        env["CUDA_VISIBLE_DEVICES"] = carte if carte != "" else index_3090()   # ninfer : une seule carte, la 3090
    else:
        arguments = ["-m", modele, "-ngl", "99", "-c", str(contexte), "--jinja", "--host", hote, "--port", port,
                     "--cache-type-k", str(lanceur.get("cache_k") or "q8_0"),
                     "--cache-type-v", str(lanceur.get("cache_v") or "q8_0")]
        mmproj = _chemin(lanceur.get("mmproj"))
        if vision and mmproj:
            arguments += ["--mmproj", mmproj]
        if lanceur.get("cartes"):
            arguments += ["--split-mode", "layer", "--tensor-split", str(lanceur["cartes"])]
            if carte != "":
                arguments += ["--main-gpu", carte]
        elif carte != "":
            env["CUDA_VISIBLE_DEVICES"] = carte   # une seule carte : llama.cpp ne voit qu'elle
        arguments += [str(o) for o in (lanceur.get("options_supplementaires") or [])]
    return exe, arguments, str(Path(exe).parent), env


# ---------------------------------------------------------------------------------------------------------------
# Notre processus (et seulement le notre)
def _chemin_processus(pid):
    """Chemin complet du programme d'un processus Windows, '' s'il n'existe plus."""
    noyau32 = ctypes.windll.kernel32
    poignee = noyau32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
    if not poignee:
        return ""
    try:
        code = ctypes.c_ulong()
        if noyau32.GetExitCodeProcess(poignee, ctypes.byref(code)) and code.value != 259:   # 259 = toujours actif
            return ""
        tampon = ctypes.create_unicode_buffer(32768)
        taille = ctypes.c_ulong(len(tampon))
        if noyau32.QueryFullProcessImageNameW(poignee, 0, tampon, ctypes.byref(taille)):
            return tampon.value
        return ""
    finally:
        noyau32.CloseHandle(poignee)


def _note():
    """{"pid", "moteur", "exe"} du moteur que NOUS avons lance, ou None."""
    try:
        note = json.loads(FICHIER_PID.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        note = None
        try:   # versions 1.0.x : un simple numero, toujours llama.cpp
            note = {"pid": int(ANCIEN_PID.read_text().strip()), "moteur": "llama",
                    "exe": fichiers("llama")[0]}
        except (OSError, ValueError):
            return None
    return note if isinstance(note, dict) and note.get("pid") else None


def notre():
    """Le moteur que nous avons lance s'il tourne encore : {"pid", "moteur", "exe"}, sinon None."""
    note = _note()
    if not note:
        return None
    chemin = _chemin_processus(note["pid"])
    if chemin and os.path.normcase(os.path.abspath(chemin)) == os.path.normcase(os.path.abspath(note.get("exe") or "")):
        return note
    return None


def actif(port=None):
    """'ninfer', 'llama' ou None : le moteur qui repond sur le port du modele."""
    port = port or _lanceur().get("port") or 8090
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/v1/models", timeout=3)
        modele = ((r.json().get("data") or [{}]) if r.status_code == 200 else [{}])[0]
    except Exception:
        return None
    ident = str(modele.get("id") or "").lower()
    proprietaire = str(modele.get("owned_by") or "").lower()
    if not ident:
        return None   # le serveur ecoute deja mais charge encore le modele (ninfer repond sans modele pendant ce temps)
    return "llama" if (ident.endswith(".gguf") or proprietaire.startswith("llama")) else "ninfer"


def endormi():
    """True si ninfer est en veille (carte rendue) ; False s'il est eveille, si c'est llama.cpp ou si rien ne repond."""
    if actif() != "ninfer":
        return False
    try:
        port = _lanceur().get("port") or 8090
        return httpx.get(f"http://127.0.0.1:{port}/props", timeout=3).json().get("is_sleeping") is True
    except Exception:
        return False


def _port_pris():
    """Un programme ecoute sur le port du modele (meme s'il ne sert aucun modele reconnu)."""
    try:
        httpx.get(f"http://127.0.0.1:{_lanceur().get('port') or 8090}/v1/models", timeout=3)
        return True
    except Exception:
        return False


def demarrer(nom=None):
    """Lance le moteur (celui de config.json par defaut) ; renvoie son numero de processus."""
    lanceur = _lanceur()
    nom = nom or choisi(lanceur)
    exe, arguments, dossier, env = commande(nom, lanceur)
    reglages.DONNEES.mkdir(parents=True, exist_ok=True)
    journal = open(JOURNAUX[nom], "w", encoding="utf-8", errors="replace")
    p = subprocess.Popen([exe] + arguments, cwd=dossier, env=env, stdout=journal, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=SANS_FENETRE)
    FICHIER_PID.write_text(json.dumps({"pid": p.pid, "moteur": nom, "exe": exe}), encoding="utf-8")
    ANCIEN_PID.unlink(missing_ok=True)
    return p.pid


def arreter():
    """Arrete le moteur que NOUS avons lance (jamais un autre programme)."""
    note = notre()
    if note:
        subprocess.run(["taskkill", "/PID", str(note["pid"]), "/T", "/F"], capture_output=True,
                       creationflags=SANS_FENETRE)
        for _ in range(20):
            if not _chemin_processus(note["pid"]):
                break
            time.sleep(0.5)
    FICHIER_PID.unlink(missing_ok=True)
    ANCIEN_PID.unlink(missing_ok=True)


def attendre(nom, secondes=300):
    debut = time.monotonic()
    while time.monotonic() - debut < secondes:
        if actif() == nom:
            return True
        note = _note()
        if note and not _chemin_processus(note["pid"]):
            return False   # le moteur s'est arrete (erreur au chargement) : inutile d'attendre
        time.sleep(2)
    return False


def basculer(nom):
    """Bouton « Moteur » : arrete notre moteur et charge l'autre. Renvoie (ok, cle_du_message)."""
    if nom not in NOMS:
        return False, "moteur.inconnu"
    if not installes().get(nom):
        return False, "moteur.non_installe"
    if actif() == nom:
        return True, "moteur.deja"
    if actif() and not notre():
        return False, "moteur.pas_le_notre"   # un autre programme tient le port : on n'y touche pas
    with _VERROU:
        arreter()
        time.sleep(3)   # le temps que la carte rende sa memoire
        demarrer(nom)
        return (True, "moteur.pret") if attendre(nom) else (False, "moteur.echec")


def relancer():
    """Le modele ne repond plus pendant une mission : relance une fois le moteur choisi, puis l'autre moteur installe s'il
    ne repart pas. Jamais si un programme que nous n'avons pas lance tient le port (il n'est pas arrete).
    Renvoie (ok, ligne a afficher)."""
    with _VERROU:
        if actif():   # relance deja faite par un autre appel, ou simple coupure passagere
            return True, tr("moteurs.repond_de_nouveau")
        if _port_pris() and not notre():
            return False, CARTE_OCCUPEE
        premier = choisi()
        for nom in [premier] + [n for n in NOMS if n != premier]:
            if not installes().get(nom):
                continue
            arreter()
            time.sleep(3)
            demarrer(nom)
            if attendre(nom, 180):
                return True, (tr("moteurs.relance", nom=NOMS[nom]) if nom == premier
                              else tr("moteurs.repli", premier=NOMS[premier], nom=NOMS[nom]))
        arreter()
        return False, tr("moteurs.ne_repart_pas")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "etat"
    if action == "demarrer":
        print(demarrer(sys.argv[2] if len(sys.argv) > 2 else None))
    else:
        lanceur = _lanceur()
        nom = choisi(lanceur)
        exe, modele = fichiers(nom, lanceur)
        # "repli" : l'autre moteur installe, que le lanceur essaie si le choisi ne demarre pas
        repli = next((n for n, ok in installes(lanceur).items() if ok and n != nom), None)
        print(json.dumps({"moteur": nom, "nom": NOMS[nom], "installe": installes(lanceur)[nom], "exe": exe,
                          "repli": repli, "nom_repli": NOMS.get(repli),
                          "modele": modele, "notre": bool(notre()), "pret": actif() is not None,
                          "journal": str(JOURNAUX[nom]), "port": lanceur.get("port") or 8090}, ensure_ascii=False))
