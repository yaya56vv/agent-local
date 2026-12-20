"""Le compteur de chauffe et la pause de la carte du modele.
Seuils faits pour la memoire GDDR6X (RTX 3090) ; une carte sans capteur « GPU Memory Junction » n'est pas mesuree.

Le programme seul mesure, jamais le modele, et rien ne tourne sur la carte (une lecture = ~0,3 s de processeur).
- Source : LibreHardwareMonitor, seul a donner la memoire « GPU Memory Junction » (nvidia-smi : N/A sur les GeForce),
  plus le bridage thermique lu par nvidia-smi. Le compteur ne relance jamais LibreHardwareMonitor.
- Releve : toutes les 3 s (8m, reglage « chauffe_releve_secondes » ; 10 s avant, ~0,1 s par releve), seulement pendant qu'une demande est au modele LOCAL (llm.discuter, seul point d'entree :
  missions, relecture, exploration, reve, banc). Au repos, la jauge est mise a jour au plus une fois par minute
  (app._jauge_chauffe), jamais pendant la veille de ninfer.
- Pause (filet de securite) : avant une demande au modele, memoire >= 100 °C -> attente jusqu'a 90 °C (8m, « chauffe_reprise » ; 94
  avant), 90 s au plus.
- A partir de 94 °C, une ligne de la fin du fil demande au modele de faire court (consigne(), agent._contexte) ;
  dessous, rien n'est ajoute (la reprise de ninfer est gardee).
- Mesure impossible : tout continue, « mesure indisponible ».
"""
import asyncio
import contextlib
import functools
import json
import re
import subprocess
import time
import urllib.request
from datetime import datetime

import memoire
import reglages
from langue import t as tr

URL_LHM = "http://127.0.0.1:8085/data.json"
PAUSE, REPRISE, PAUSE_MAX = 100, 90, 90   # seuils abaisses par l'utilisateur le 29/11/2026, reprise a 90 le 30/11 (8m)
ADAPTER = 94                              # a partir de la, le modele recoit la ligne « carte chaude »
CHAUD = 100                               # le temps passe au-dessus est compte
PAS, PAS_PAUSE, PAS_REPOS = 3, 5, 60      # secondes entre deux releves : au travail (8m ; 10 avant), en pause, au repos
FRAIS = 120                               # un releve plus vieux ne decide de rien (ex. : reveil apres la veille)
NOMS = {"mission": tr("chauffe.une_mission"), "apprentissage": tr("chauffe.la_relecture_de_fin_de"), "exploration": tr("chauffe.l_exploration"),
        "reve": tr("chauffe.le_reve"), "banc": tr("chauffe.le_banc_d_essai")}

SCHEMA = """CREATE TABLE IF NOT EXISTS chauffe (id INTEGER PRIMARY KEY, quand TEXT NOT NULL, travail TEXT NOT NULL,
  duree REAL NOT NULL, mesures INTEGER NOT NULL, memoire REAL, puce REAL, secondes_chaudes REAL NOT NULL DEFAULT 0,
  puissance REAL, bridage INTEGER NOT NULL DEFAULT 0, pauses REAL NOT NULL DEFAULT 0, dans_bilan TEXT);"""


def _cnx():
    c = memoire.connexion()
    c.executescript(SCHEMA)
    return c


def nombre(texte):
    """'72,0 °C' -> 72.0 ; None si illisible (aussi pour l'outil sante)."""
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(texte or ""))
    return float(m.group(0).replace(",", ".")) if m else None


# ---------- la mesure ----------
def lire_lhm():
    """L'arbre des capteurs de LibreHardwareMonitor, ou None s'il ne repond pas (seule lecture de son serveur web)."""
    try:
        with urllib.request.urlopen(URL_LHM, timeout=5) as r:
            return json.loads(r.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


@functools.lru_cache(maxsize=1)
def _nom_carte():
    """Le nom de la carte du modele (« NVIDIA GeForce RTX 3090 »), tel que LibreHardwareMonitor l'affiche ; '' si
    nvidia-smi ne repond pas."""
    import moteurs
    try:
        r = subprocess.run(["nvidia-smi", "-i", moteurs.carte_du_modele(), "--query-gpu=name", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=10, creationflags=moteurs.SANS_FENETRE)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def _capteurs_carte(noeud, dans_carte=False, groupe="", sortie=None):
    sortie = {} if sortie is None else sortie
    dans_carte = dans_carte or _nom_carte() in str(noeud.get("Text", ""))
    if dans_carte and noeud.get("SensorId"):
        sortie[(groupe, noeud.get("Text", ""))] = nombre(noeud.get("Value"))
    for enfant in noeud.get("Children", []):
        _capteurs_carte(enfant, dans_carte, noeud.get("Text", "") if dans_carte else "", sortie)
    return sortie


def _bridage():
    """Un bridage THERMIQUE en cours sur la carte du modele (nvidia-smi, ~75 ms) ; le plafond de puissance, normal en charge, ne
    compte pas. False si nvidia-smi ne repond pas."""
    import moteurs
    try:
        r = subprocess.run(["nvidia-smi", "-i", moteurs.carte_du_modele(),
                            "--query-gpu=clocks_event_reasons.hw_thermal_slowdown,"
                            "clocks_event_reasons.sw_thermal_slowdown", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=10, creationflags=moteurs.SANS_FENETRE)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and "Active" in r.stdout.replace("Not Active", "")


# L'outil donne lui-meme les limites de la carte du modele (jamais celles d'une autre carte) et dit si elle travaille.
TRAVAILLE = 100   # watts : au-dessus, la carte travaille (au repos, modele charge : une quinzaine de watts)
_LIMITES = {"GPU Slowdown Temp": "ralentissement", "GPU Shutdown Temp": "arret", "GPU Max Operating Temp": tr("chauffe.maximum_de_fonctionnement"), "Memory Max Operating Temp": "memoire"}


def _limites():
    """Les limites NVIDIA de la carte du modele seule (nvidia-smi -q, ~75 ms) : {libelle: valeur ou None}, {} si illisible."""
    import moteurs
    try:
        r = subprocess.run(["nvidia-smi", "-q", "-d", "TEMPERATURE", "-i", moteurs.carte_du_modele()],
                           capture_output=True, text=True, timeout=10, creationflags=moteurs.SANS_FENETRE)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    sortie = {}
    for ligne in r.stdout.splitlines() if r.returncode == 0 else []:
        cle, _, valeur = ligne.partition(":")
        if cle.strip() in _LIMITES:
            sortie[_LIMITES[cle.strip()]] = nombre(valeur.replace("C", "").strip())
    return sortie


def releve(donnees=None):
    """{memoire, puce, puissance, bridage, t} de la carte du modele maintenant, ou None si la mesure est impossible."""
    donnees = lire_lhm() if donnees is None else donnees
    if not donnees or not _nom_carte():
        return None
    capteurs = _capteurs_carte(donnees)
    valeur = capteurs.get(("Temperatures", "GPU Memory Junction"))
    if valeur is None:
        return None
    return {"memoire": valeur, "puce": capteurs.get(("Temperatures", "GPU Core")),
            "puissance": capteurs.get(("Powers", "GPU Package")), "bridage": _bridage(), "t": time.monotonic()}


# ---------- le releve pendant le travail ----------
class Compteur:
    def __init__(self, travail):
        self.travail, self.debut, self.essais, self.pauses = travail, time.monotonic(), 0, 0.0
        self.releves, self.chaudes = [], 0.0

    def ajouter(self, r):
        self.essais += 1
        if r:
            # temps au-dessus de 100 °C : l'ecart avec le releve precedent, un pas de releve au plus (rien n'est releve entre deux
            # demandes au modele, pendant les outils)
            ecart = min(PAS, r["t"] - self.releves[-1]["t"]) if self.releves else PAS
            self.chaudes += ecart if r["memoire"] > CHAUD else 0
            self.releves.append(r)


_dernier = None       # le dernier releve (None : jamais mesure, ou mesure impossible)
_ouverts = 0          # demandes au modele local en cours
_tache = None         # la boucle de releve, vivante seulement pendant le travail
_compteurs = set()
_annoncer = None      # app._signaler : la jauge et les lignes du fil
_pauses = 0           # pauses faites depuis le lancement (le banc d'essai se remet a plus tard s'il en a subi une)


def brancher(annoncer):
    global _annoncer
    _annoncer = annoncer


def au_travail_maintenant():
    return _ouverts > 0


def pauses_faites():
    return _pauses


async def _dire(evenement):
    if _annoncer:
        try:
            await _annoncer(evenement)
        except Exception:
            pass


async def relever_une_fois():
    """Un releve, rendu a la jauge et a chaque compteur ouvert."""
    global _dernier
    r = await asyncio.to_thread(releve)
    _dernier = r
    for c in list(_compteurs):
        c.ajouter(r)
    carte = _nom_carte().replace("NVIDIA ", "").replace("GeForce ", "")   # « RTX 3090 », pour la jauge
    await _dire({"type": "chauffe", "carte": carte, **({"memoire": r["memoire"], "puce": r["puce"],
                                                        "puissance": r["puissance"], "pause": PAUSE}
                                                       if r else {"indisponible": True})})
    return r


async def _relever():
    global _tache
    try:
        while _ouverts > 0:
            await relever_une_fois()
            await asyncio.sleep(PAS)
    finally:
        _tache = None


@contextlib.asynccontextmanager
async def au_travail():
    """Autour de chaque demande au modele local (llm.discuter) : la boucle de releve tourne tant qu'il y en a une."""
    global _ouverts, _tache
    _ouverts += 1
    if _tache is None:
        _tache = asyncio.get_running_loop().create_task(_relever())
    elif any(not c.essais for c in _compteurs):   # mission neuve pendant l'attente de la boucle : un releve tout de suite
        asyncio.get_running_loop().create_task(relever_une_fois())
    try:
        yield
    finally:
        _ouverts -= 1


def _chaud(seuil):
    r = _dernier
    return r if r and time.monotonic() - r["t"] <= FRAIS and r["memoire"] >= seuil else None


async def pause_si_chaud():
    """Le filet de securite, tenu par le programme : memoire >= 100 °C -> on attend 94 °C, 90 s au plus, puis on reprend
    de toute facon (la carte se bride d'elle-meme vers 110 °C). Le bouton Stop interrompt l'attente."""
    global _pauses
    r = _chaud(PAUSE)
    if not r:
        return
    _pauses += 1
    debut = time.monotonic()
    await _dire({"type": "chauffe_ligne", "texte": tr("chauffe.pause_de_chauffe_memoire_de", v1=r['memoire'], REPRISE=REPRISE, PAUSE_MAX=PAUSE_MAX)})
    while time.monotonic() - debut < PAUSE_MAX:
        await asyncio.sleep(min(PAS_PAUSE, PAUSE_MAX - (time.monotonic() - debut)))
        r = await relever_une_fois()
        if not r or r["memoire"] <= REPRISE:
            break
    attente = time.monotonic() - debut
    for c in list(_compteurs):
        c.pauses += attente
    etat = tr("chauffe.memoire_a", v1=f"{r['memoire']:.0f}") if r else tr("chauffe.mesure_indisponible")
    await _dire({"type": "chauffe_ligne", "texte": tr("chauffe.reprise_apres_s_de_pause", attente=attente, etat=etat)})


def consigne():
    """La ligne de la fin du fil, a partir de 94 °C seulement (dessous : rien, la reprise de ninfer est gardee)."""
    r = _chaud(ADAPTER)
    if not r:
        return ""
    return (tr("chauffe.carte_graphique_chaude_la_memoire", v1=r['memoire'], PAUSE=PAUSE))


# ---------- un compteur par mission et par travail du temps calme ----------
def commencer(travail):
    c = Compteur(travail)
    _compteurs.add(c)
    return c


def finir(c):
    """Ferme le compteur, le range dans le carnet, et rend la ligne du fil ('' si le modele local n'a pas travaille)."""
    _compteurs.discard(c)
    if not c.essais:
        return ""
    if not c.releves:
        return (tr("chauffe.chauffe_mesure_indisponible_librehardwaremonitor_ne")
                if reglages.OUTILS_ADMIN["sante"].exists() else "")
    m = max(r["memoire"] for r in c.releves)
    puces = [r["puce"] for r in c.releves if r["puce"] is not None]
    puissances = [r["puissance"] for r in c.releves if r["puissance"] is not None]
    chaudes = round(c.chaudes)
    bridage = any(r["bridage"] for r in c.releves)
    puce = max(puces) if puces else None
    puissance = sum(puissances) / len(puissances) if puissances else None
    with _cnx() as cnx:
        cnx.execute("INSERT INTO chauffe(quand, travail, duree, mesures, memoire, puce, secondes_chaudes, puissance, "
                    "bridage, pauses) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (datetime.now().isoformat(timespec="seconds"), c.travail, round(time.monotonic() - c.debut, 1),
                     len(c.releves), m, puce, chaudes, puissance, int(bridage), round(c.pauses, 1)))
    morceaux = [tr("chauffe.memoire_c_au_plus", m=m)]
    if puce is not None:
        morceaux.append(f"puce {puce:.0f} °C")
    morceaux.append(tr("chauffe.environ_s_au_dessus_de_2", chaudes=chaudes, CHAUD=CHAUD) if chaudes else tr("chauffe.jamais_au_dessus_de_c", CHAUD=CHAUD))
    if puissance is not None:
        morceaux.append(tr("chauffe.w_en_moyenne", puissance=puissance))
    if bridage:
        morceaux.append(tr("chauffe.la_carte_s_est_bridee"))
    if c.pauses:
        morceaux.append(tr("chauffe.s_de_pause_de_chauffe", v1=c.pauses))
    return "🌡 Chauffe : " + ", ".join(morceaux) + "."


# ---------- le bilan du cycle et l'outil sante ----------
def _quand(iso):
    d = datetime.fromisoformat(iso)
    return tr("chauffe.du_jour_heure", jour=f"{d:%d/%m}", h=d.hour, m=f"{d:%M}")


def ligne_bilan():
    """Le travail le plus chaud depuis le bilan precedent ('' si rien n'a ete mesure)."""
    with _cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM chauffe WHERE dans_bilan IS NULL")]
    if not lignes:
        return ""
    pire = max(lignes, key=lambda l: l["memoire"])
    pauses = sum(1 for l in lignes if l["pauses"])
    texte = (tr("chauffe.chauffe_travaux_mesures_le_plus", v1=len(lignes), v2=NOMS.get(pire['travail'], pire['travail']), v3=_quand(pire['quand']), v4=pire['memoire']))
    texte += tr("chauffe.environ_s_au_dessus_de", v1=pire['secondes_chaudes'], CHAUD=CHAUD) if pire["secondes_chaudes"] else "."
    if pauses:
        texte += tr("chauffe.pauses_de_chauffe", pauses=pauses)
    return texte


def marquer_bilan():
    with _cnx() as c:
        c.execute("UPDATE chauffe SET dans_bilan=? WHERE dans_bilan IS NULL", (datetime.now().isoformat(timespec="seconds"),))


def ligne_outil(donnees):
    """La tete de l'outil sante__temperatures : la carte du modele maintenant, la pause d'Agent Local et les derniers travaux."""
    r = releve(donnees)
    if not r:
        return tr("chauffe.chauffe_de_la_carte_du_2")
    texte = tr("chauffe.chauffe_de_la_carte_du", v1=r['memoire'])
    if r["puce"] is not None:
        texte += f", puce {r['puce']:g} °C"
    if r["puissance"] is not None:
        texte += f", {r['puissance']:g} W"
    if r["bridage"]:
        texte += tr("chauffe.bridage_thermique_en_cours")
    if r["puissance"] is not None:
        texte += (tr("chauffe.la_carte_travaille_en_ce") if r["puissance"] >= TRAVAILLE else tr("chauffe.carte_au_repos"))
    if (limites := _limites()):
        puce = ", ".join(f"{nom} {v:g} °C" for nom, v in limites.items() if nom != "memoire" and v is not None)
        texte += (tr("chauffe.limites_nvidia_de_la_puce", v1=puce or 'non donnees')
                  + (f"{limites['memoire']:g} °C" if limites.get("memoire") is not None else
                     tr("chauffe.nvidia_ne_donne_aucune_limite"))
                  + tr("chauffe.nvidia_smi_sans_i_montre"))
    texte += (tr("chauffe.pause_automatique_avant_chaque_demande", PAUSE=PAUSE, REPRISE=REPRISE, PAUSE_MAX=PAUSE_MAX) + (tr("chauffe.elle_s_applique_en_ce") if r["memoire"] >= PAUSE else tr("chauffe.pas_en_ce_moment")))
    with _cnx() as c:
        derniers = [dict(l) for l in c.execute("SELECT * FROM chauffe ORDER BY id DESC LIMIT 3")]
    if derniers:
        texte += tr("chauffe.derniers_travaux_mesures") + " ; ".join(
            tr("chauffe.travail_mesure", v1=NOMS.get(l['travail'], l['travail']), v2=_quand(l['quand']),
               v3=f"{l['memoire']:.0f}")
            for l in derniers) + "."
    return texte
