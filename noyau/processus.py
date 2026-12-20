"""Le seul lanceur de programmes des serveurs MCP d'Agent Local (mission 8e, 30/11/2026).

Avant : subprocess.run(..., timeout=N). Sous Windows, au delai, Python arretait le programme lance (PowerShell) puis
attendait SANS FIN que sa sortie se ferme ; un programme qu'il avait lance a son tour (python, soffice...) la gardait
ouverte : le 30/11, une commande est restee figee 7 minutes malgre son delai de 120 s. Ici :
- l'entree est fermee (le programme ne lit jamais celle du serveur MCP), sauf des octets donnes par `entree`
  (8j : une image pour Tesseract), ecrits puis fermes ;
- au delai, ou si l'appel est annule (bouton Stop), TOUT l'arbre des programmes est arrete (taskkill /T /F) ;
- l'attente de la sortie apres l'arret est elle-meme bornee : rien ne peut rester fige.
"""
import asyncio
import subprocess
from langue import t as tr

SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FIN_APRES_ARRET = 5   # secondes d'attente de la sortie, une fois l'arbre arrete


class DelaiDepasse(Exception):
    """Le delai est passe : l'arbre des programmes a ete arrete. `sortie` = ce qui avait ete ecrit avant."""

    def __init__(self, delai, sortie=""):
        super().__init__(tr("processus.delai_depasse_s", delai=delai))
        self.delai, self.sortie = delai, sortie


def arreter_arbre(pid):
    """Arrete un programme et tous ceux qu'il a lances."""
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=15, creationflags=SANS_FENETRE)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _ouvrir(args, cwd, env, fenetre, entree=None):
    return subprocess.Popen(args, stdin=subprocess.PIPE if entree is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                            env=env, creationflags=0 if fenetre else SANS_FENETRE)


def _attendre(p, delai, texte, entree=None):
    try:
        sortie, erreurs = p.communicate(input=entree, timeout=delai)
    except subprocess.TimeoutExpired:
        arreter_arbre(p.pid)
        try:
            sortie, erreurs = p.communicate(timeout=FIN_APRES_ARRET)
        except subprocess.TimeoutExpired:   # un programme detache garde encore la sortie : on ne l'attend plus
            sortie, erreurs = b"", b""
        raise DelaiDepasse(delai, _decoder(sortie, texte) or "") from None
    return subprocess.CompletedProcess(p.args, p.returncode, _decoder(sortie, texte), _decoder(erreurs, texte))


def _decoder(octets, texte):
    if not texte or octets is None:
        return octets
    return octets.decode("utf-8", errors="replace").replace("\r\n", "\n")


def lancer(args, delai, cwd=None, env=None, texte=True, fenetre=False, entree=None):
    """Lance `args`, attend `delai` secondes au plus ; rend un CompletedProcess (sortie en texte UTF-8 si `texte`).
    Leve DelaiDepasse apres avoir arrete tout l'arbre."""
    return _attendre(_ouvrir(args, cwd, env, fenetre, entree), delai, texte, entree)


async def lancer_async(args, delai, cwd=None, env=None, texte=True):
    """Comme lancer(), sans bloquer le serveur MCP ; si l'appel est annule (Stop dans la fenetre d'Agent Local), l'arbre
    est arrete aussitot."""
    p = _ouvrir(args, cwd, env, False)
    try:
        return await asyncio.to_thread(_attendre, p, delai, texte)
    except asyncio.CancelledError:
        arreter_arbre(p.pid)
        raise
