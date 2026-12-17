"""Ce que le programme sait de l'ecran, sans le modele (reparation 8, decisions de l'utilisateur du 29/11/2026).

- Les fichiers de cles : un Snapshot de Windows-MCP recopie tout le texte d'un document (valeur et chaque mot). Si une
  fenetre ou un onglet au premier plan est un fichier de cles (.env...), ce texte est retire avant d'aller ou que ce
  soit (carnet, modele, cloud) ; une cle reconnaissable est masquee dans tout resultat d'outil.
- Les reperes : un element du Snapshot est une ligne « (x,y) type "nom" ». Un clic par position se rapporte au dernier
  Snapshot ; les numeros (label) n'y figurent jamais.
- Les fenetres : premier plan, et verification qu'une fenetre fermee l'est vraiment.
"""
import ctypes
import json
import os
import re
from ctypes import wintypes

import psutil

import competences

# Un fichier de cles, d'apres son nom (titre de fenetre ou d'onglet, sur le texte sans accents)
FICHIER_DE_CLES = re.compile(r"[\w.-]*\.(?:env|pem|key|pfx|p12|kdbx|ppk)\b|\bid_rsa|\bcle-mcp|\bjeton|\btoken|\bsecret"
                             r"|\bcredential|\bpassword|\bmots? de passe")
# Une cle reconnaissable, dans n'importe quel texte. Le nom de la variable reste, sa valeur est masquee.
_CLES = (
    (re.compile(r"\bsk-or-v1-[0-9a-fA-F]{16,}"), "sk-or-v1-********"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{24,}"), "sk-********"),
    (re.compile(r"\b(\d{8,10}):[A-Za-z0-9_-]{30,}"), r"\1:********"),   # cle de robot Telegram
    (re.compile(r"(?i)\b([A-Z0-9_]*(?:API_?KEY|TOKEN|SECRET|PASSWORD|PASSWD|MOT_DE_PASSE)[A-Z0-9_]*)(\s*[=:]\s*)"
                r"(?!\*{8})[^\s\"'\\]{6,}"), r"\1\2********"),
)
_MOT = re.compile(r"^.*\(\d+,\s*\d+\) word \".*$", re.MULTILINE)
_VALEUR = re.compile(r"\[(value|selected):\"(?:[^\"\\]|\\.)*\"\]")
_ELEMENT = re.compile(r"\((\d+),\s*(\d+)\)\s+(.+?)\s+\"((?:[^\"\\]|\\.)*)\"")
MASQUE = "[contenu masque par Agent Local : fichier de cles]"


def decoder(texte):
    """Un Snapshot arrive de Windows-MCP comme une liste JSON sur une seule ligne (« ["\\n Cursor... bouton \\"Fermer\\""] ») :
    le texte lisible, ligne par ligne, ou le texte tel quel s'il n'est pas sous cette forme (essai reel de la 8b : les
    controles d'ecran attendaient de vraies lignes et de vrais guillemets)."""
    t = texte.strip()
    if t.startswith('["'):
        try:
            morceaux, fin = json.JSONDecoder().raw_decode(t)
        except ValueError:
            return texte
        if isinstance(morceaux, list) and all(isinstance(m, str) for m in morceaux):
            return "\n".join(morceaux) + t[fin:]   # une note ajoutee apres la liste reste a la fin
    return texte


def masquer_cles(texte):
    for motif, remplacement in _CLES:
        texte = motif.sub(remplacement, texte)
    return texte


def fenetre_de_cles(snapshot):
    """Le nom du fichier de cles affiche au premier plan d'une fenetre (fenetre ouverte ou onglet choisi), ou None."""
    for ligne in snapshot.splitlines():
        simple = competences._simple(ligne)
        if not (m := FICHIER_DE_CLES.search(simple)):
            continue
        # une fenetre listee (« openrouter.env – Bloc-notes   2  Normal ... ») ou un onglet choisi
        if "[selected]" in ligne or re.search(r"\s\d+\s+(normal|maximized|minimized)\b", simple):
            return m.group(0)
    return None


def nettoyer_snapshot(texte):
    """Snapshot sans le texte d'un fichier de cles : tous les mots et toutes les valeurs de documents sont retires
    des qu'une fenetre ou un onglet affiche un tel fichier (prudent : sans savoir quelle fenetre porte quel mot)."""
    texte = decoder(texte)
    if fenetre_de_cles(texte):
        texte = _VALEUR.sub(lambda m: f"[{m.group(1)}:\"{MASQUE}\"]", _MOT.sub("", texte))
        texte = re.sub(r"\n(?:[ \t│├└─]*\n)+", "\n", texte)
    return masquer_cles(texte)


_FENETRE_DE_L_ARBRE = re.compile(r"^ {0,8}[├└]── window \"(.*)\"\s*$")


def reduire_snapshot(texte, limite):
    """8i (30/11/2026) : un Snapshot trop long pour son plafond garde son en-tete (fenetre active,
    fenetres ouvertes) et, dans l'arbre, la fenetre active EN ENTIER ; des autres fenetres ne reste que le titre (la
    plus grosse capture du carnet avait le bouton « Fermer » de « Enregistrer sous » tout en bas de la fenetre active :
    une coupe brute l'aurait perdu). Si c'est encore trop long, les mots du document (lignes « word », un par mot du
    texte affiche) sont retires : la meme capture listait 2 000 mots du Bloc-notes avant ses boutons. Rend (texte,
    fenetres reduites, mots retires) ; toujours le meme texte pour la meme capture (reserve de ninfer)."""
    if len(texte) <= limite or "UI Tree:" not in texte:
        return texte, 0, 0
    entete, arbre = texte.split("UI Tree:", 1)
    active = re.search(r"Focused Window:.*?\n-[- ]+\n(.+?)\s{2,}\d", entete, re.DOTALL)
    active = active.group(1).strip() if active else ""
    garde, reduites, dedans = [], 0, None
    for ligne in arbre.split("\n"):
        f = _FENETRE_DE_L_ARBRE.match(ligne)
        if f:
            titre = f.group(1).strip()   # le tableau de l'en-tete peut couper un titre long : son debut suffit
            dedans = (titre == active or (len(active) >= 12 and titre.startswith(active[:40]))) if active \
                else dedans is None
            if not dedans:
                reduites += 1
                if not f.group(1).strip():
                    continue   # fenetre sans titre : rien d'utile
            garde.append(ligne)
        elif dedans is not False:
            garde.append(ligne)
    reduit, mots = entete + "UI Tree:" + "\n".join(garde), 0
    if len(reduit) > limite:
        reduit, mots = _MOT.subn("", reduit)
        reduit = re.sub(r"\n(?:[ \t│├└─]*\n)+", "\n", reduit)
    return reduit, reduites, mots


def element_a(snapshot, x, y, ecart=12):
    """(type, nom) de l'element du Snapshot le plus proche de (x, y), a `ecart` pixels au plus, ou None. Les mots
    d'un document ne comptent pas (on vise un bouton, un onglet, un champ)."""
    meilleur = None
    for m in _ELEMENT.finditer(snapshot or ""):
        sorte = m.group(3).strip()
        if sorte == "word":
            continue
        d = abs(int(m.group(1)) - x) + abs(int(m.group(2)) - y)
        if d <= ecart and (meilleur is None or d < meilleur[0]):
            meilleur = (d, sorte, m.group(4))
    return meilleur[1:] if meilleur else None


def position(loc):
    """[x, y] depuis loc (liste ou texte « [854, 115] »), ou None."""
    if isinstance(loc, (list, tuple)) and len(loc) == 2:
        try:
            return int(loc[0]), int(loc[1])
        except (TypeError, ValueError):
            return None
    nombres = re.findall(r"-?\d+", str(loc or ""))
    return (int(nombres[0]), int(nombres[1])) if len(nombres) == 2 else None


def _user32():
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.IsWindow.argtypes = u.IsWindowVisible.argtypes = [wintypes.HWND]
    return u


def _decrire(u, h):
    pid, titre = wintypes.DWORD(), ctypes.create_unicode_buffer(512)
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    u.GetWindowTextW(h, titre, 512)
    return h, competences._simple(psutil.Process(pid.value).name()), competences._simple(titre.value), titre.value


def premier_plan():
    """(hwnd, programme, titre) de la fenetre au premier plan ; programme et titre en minuscules sans accents, et
    le titre d'origine en 4e position. (None, "", "", "") si illisible."""
    try:
        u = _user32()
        return _decrire(u, u.GetForegroundWindow())
    except Exception:
        return None, "", "", ""


def croix_sous(loc):
    """9G (essai du 16/12/2026 : la croix du Bloc-notes cliquee par ses coordonnees n'etait pas verifiee) : la
    fenetre dont la croix de fermeture est sous ce point (WM_NCHITTEST = HTCLOSE, une lecture), decrite comme
    premier_plan, ou None."""
    try:
        x, y = (int(v) for v in (json.loads(loc) if isinstance(loc, str) else loc))
        u = _user32()
        u.WindowFromPoint.restype = u.GetAncestor.restype = wintypes.HWND
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                          wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        h = u.GetAncestor(u.WindowFromPoint(wintypes.POINT(x, y)), 2)   # 2 = GA_ROOT
        rendu = ctypes.c_size_t()
        if h and u.SendMessageTimeoutW(h, 0x0084, 0, ((y & 0xFFFF) << 16) | (x & 0xFFFF), 0x0002, 500,
                                       ctypes.byref(rendu)) and rendu.value == 20:   # WM_NCHITTEST -> HTCLOSE
            return _decrire(u, h)
    except Exception:
        pass
    return None


NOMS_PROGRAMMES = {"soffice.bin": "LibreOffice", "soffice.exe": "LibreOffice", "excel.exe": "Microsoft Excel",
                    "winword.exe": "Microsoft Word", "notepad.exe": "Bloc-notes", "acrord32.exe": "Adobe Reader",
                    "msedge.exe": "Microsoft Edge", "chrome.exe": "Google Chrome", "explorer.exe": "Explorateur de fichiers",
                    "photos.exe": "Photos",
                    "mspaint.exe": "Paint", "systemsettings.exe": "Paramètres",
                    # 8e : le lanceur de Calc puis soffice.bin sont UN seul programme (« LibreOffice, scalc.exe » faisait
                    # croire a deux lancements)
                    "scalc.exe": "LibreOffice", "swriter.exe": "LibreOffice", "simpress.exe": "LibreOffice"}


def preuve_lancement(arguments, recu, depuis):
    """Par chemin, contrôler le PID rendu par Windows-MCP. Par nom, vérifier le programme au premier plan ou nouvellement ouvert."""
    if str(arguments.get("mode")).lower() == "launch_executable":
        try:
            pid = json.loads(decoder(recu))["pid"]
            chemin = str(arguments["executable"])
            if type(pid) is not int or pid <= 0 or not os.path.isabs(chemin):
                return None
            p = psutil.Process(pid)
            if (p.create_time() >= depuis and os.path.normcase(p.exe()) == os.path.normcase(os.path.normpath(chemin))
                    and p.is_running()):
                return "processus de l’exécutable demandé vérifié, fenêtre non vérifiée"
        except (psutil.Error, OSError, TypeError, KeyError, ValueError):
            pass
        return None
    cible = str(arguments.get("nom") or arguments.get("name") or "")
    h, programme, titre, _ = premier_plan()
    if h and correspond(cible, programme, titre):
        return "fenêtre du programme demandé au premier plan, éventuellement déjà ouverte"
    if cible and _nouvelle_fenetre(cible, depuis):
        return "nouvelle fenêtre du programme demandé en arrière-plan, ne tape rien sans la mettre devant"
    return None


def correspond(cible, programme, titre):
    """Le nom du processus doit correspondre. Un titre de fenêtre seul n'est jamais une preuve."""
    def normaliser(nom):
        return " ".join(re.findall(r"[\w+#]+", competences._simple(nom).removesuffix(".exe")))
    cible = normaliser(cible)
    nom = normaliser(NOMS_PROGRAMMES.get(programme, programme))
    variantes = {nom, normaliser(programme), nom.removeprefix("microsoft "), nom.removeprefix("google ")}
    # Writer et Calc partagent soffice.bin. Le titre seul pourrait être celui d'une page web.
    if nom == "libreoffice":
        for module in ("writer", "calc", "impress", "draw", "base", "math"):
            if normaliser(titre).endswith("libreoffice " + module):
                variantes.update((module, "libreoffice " + module))
    return bool(cible and cible in variantes)


def _nouvelle_fenetre(cible, depuis):
    """Seules les fenêtres visibles d'un processus démarré depuis l'appel, sans changer le focus."""
    u = _user32()
    trouve = False

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visiter(h, _):
        nonlocal trouve
        try:
            if not u.IsWindowVisible(h):
                return True
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            p = psutil.Process(pid.value)
            if p.create_time() < depuis:
                return True
            programme = competences._simple(p.name())
            titre = ctypes.create_unicode_buffer(512)
            if NOMS_PROGRAMMES.get(programme) == "LibreOffice":
                u.GetWindowTextW(h, titre, 512)
            trouve = correspond(cible, programme, titre.value) and p.is_running()
        except (OSError, psutil.Error, ValueError):
            pass
        return not trouve

    u.EnumWindows(visiter, 0)
    return trouve


def encore_ouverte(hwnd):
    """La fenetre existe encore et se voit a l'ecran."""
    try:
        u = _user32()
        return bool(hwnd) and bool(u.IsWindow(hwnd)) and bool(u.IsWindowVisible(hwnd))
    except Exception:
        return False


# 9G : les zones de saisie que WM_GETTEXT sait lire (Bloc-notes de Windows 11 : RichEditD2DPT ; ancien : Edit)
_ZONES_DE_TEXTE = ("RichEditD2DPT", "Edit", "RichEdit20W", "RichEdit50W")
_TEXTE_MAX = 200000


class _InfoClavier(ctypes.Structure):   # GUITHREADINFO de Windows
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


def textes_premier_plan():
    """9G : le texte des zones de saisie visibles de la fenetre au premier plan, lu par WM_GETTEXT (une lecture, rien
    n'est touche) : (titre, [textes], fenetre, zone qui a le clavier ou None), ou None si rien n'est lisible ou si la
    fenetre montre un fichier de cles. 9J (exigence 5) : la fenetre par son identifiant (deux fenetres de meme titre ne
    se confondent pas) et la zone active par GetGUIThreadInfo. Sert seulement de preuve : jamais garde, jamais montre
    au modele."""
    try:
        u = _user32()
        h = u.GetForegroundWindow()
        titre = ctypes.create_unicode_buffer(512)
        u.GetWindowTextW(h, titre, 512)
        if not h or FICHIER_DE_CLES.search(competences._simple(titre.value)):
            return None
        envoyer = u.SendMessageTimeoutW
        envoyer.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT,
                            wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        textes = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visiter(e, _):
            classe = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(e, classe, 64)
            if classe.value in _ZONES_DE_TEXTE and u.IsWindowVisible(e):
                n = ctypes.c_size_t()
                if envoyer(e, 0x000E, 0, 0, 0x0002, 500, ctypes.byref(n)):   # WM_GETTEXTLENGTH, SMTO_ABORTIFHUNG
                    tampon = ctypes.create_unicode_buffer(min(n.value, _TEXTE_MAX) + 1)
                    if envoyer(e, 0x000D, len(tampon), ctypes.addressof(tampon), 0x0002, 500,   # WM_GETTEXT
                               ctypes.byref(ctypes.c_size_t())):
                        textes.append(tampon.value)
                        zones.append(e)
            return True

        zones = []
        u.EnumChildWindows(h, visiter, 0)
        info = _InfoClavier(cbSize=ctypes.sizeof(_InfoClavier))   # 9J : la zone qui a le clavier (lecture)
        actif = info.hwndFocus if u.GetGUIThreadInfo(u.GetWindowThreadProcessId(h, None), ctypes.byref(info)) else None
        if not textes:
            return None
        lecture = (titre.value, textes, h, zones.index(actif) if actif in zones else None)
        # Bloc-notes renomme l'onglet vide à la première frappe. Garder l'identité du champ natif.
        if actif in zones and len(zones) == 1 and _decrire(u, h)[1] == "notepad.exe":
            return (*lecture, actif)
        return lecture
    except Exception:
        return None


def processus_present(nom="", pid=None):
    """9G : un processus de ce numero, ou de ce nom (avec ou sans .exe), tourne encore."""
    nom = competences._simple(str(nom or "")).removesuffix(".exe")
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if (pid and p.info["pid"] == int(pid)) or (
                    nom and competences._simple(p.info["name"] or "").removesuffix(".exe") == nom):
                return True
        except (psutil.Error, TypeError, ValueError):
            continue
    return False
