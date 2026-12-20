"""Reglages d'Agent Local : la seule porte d'entree de la configuration.

Lit noyau/config.json (ecrit par l'assistant de premier lancement et la page Reglages ; a defaut, config.example.json),
remplace les marqueurs de chemins, ne garde que les modules actives et applique le niveau d'autonomie choisi.
Les cles et jetons ne sont JAMAIS dans config.json : ils vivent dans le dossier de secrets (SECRETS), hors du dossier
d'installation, lisible par le seul compte de l'utilisateur.

Marqueurs reconnus dans les chaines de config.json :
  {INSTALLATION}  dossier d'Agent Local          {NOYAU}    dossier noyau        {DONNEES}  noyau\\donnees
  {PYTHON}        Python de l'environnement      {SECRETS}  dossier de secrets   {SORTIE}   dossier de sortie
  %VARIABLE%      variables d'environnement Windows (%USERPROFILE%, %APPDATA%...)
"""
import json
import os
import sys
from pathlib import Path

NOYAU = Path(__file__).resolve().parent
INSTALLATION = NOYAU.parent
DONNEES = NOYAU / "donnees"
CONFIG = NOYAU / "config.json"
EXEMPLE = NOYAU / "config.example.json"
SECRETS = Path(os.environ.get("APPDATA") or Path.home()) / "AgentLocal" / "secrets"
PYTHON_VENV = NOYAU / ".venv" / "Scripts" / "python.exe"
SORTIE_PAR_DEFAUT = r"%USERPROFILE%\Documents\Agent Local"
DOSSIERS_PERSONNELS = [rf"%USERPROFILE%\{d}" for d in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]

# Regles communes aux trois niveaux : ce qui envoie des donnees a un tiers ou efface demande toujours l'accord.
_TOUJOURS = {
    "cloud__demander_au_cloud": "demander",
    "n8n__execute_workflow": "demander",
    "planificateur__supprimer_tache": "demander",
    "terminal__executer_powershell": "demander",
    "terminal__mettre_a_la_corbeille": "demander",
    "terminal__executer_en_administrateur": "demander",
    "programmes__fermer_programme": "demander",
    "logiciels__installer_logiciel": "demander",
    "logiciels__mettre_a_jour_logiciel": "demander",
    "logiciels__desinstaller_logiciel": "demander",
    "competences__supprimer_competence": "demander",
    "hermes__confier_mission": "demander",
    "hermes__lancer_mission": "demander",
    "reparation__lancer_reparation": "demander",
    "memoire__retenir": "auto",
    # remplacer un souvenir : l'ancien est garde comme historique, le programme exige un fait nouveau (chiffre, date...)
    "memoire__remplacer_souvenir": "auto",
    # messagerie : l'envoi demande toujours l'accord (jamais « Toujours » apres un contenu exterieur, accords.py) ;
    # un mail a ses propres adresses part sans accord au niveau Autonome seulement (agent.py)
    "gmail__send_email": "demander", "yahoo__send_email": "demander",
    # construction n8n (module n8n, outils seulement dans leur tiroir) : les lectures sont libres ; mettre en service,
    # arreter ou archiver un workflow demande toujours l'accord
    "n8n__search_nodes": "auto", "n8n__get_node_types": "auto", "n8n__get_workflow_best_practices": "auto",
    "n8n__validate_workflow": "auto", "n8n__validate_node_config": "auto", "n8n__get_sdk_reference": "auto",
    "n8n__list_credentials": "auto", "n8n__prepare_test_pin_data": "auto", "n8n__get_workflow_history": "auto",
    "n8n__publish_workflow": "demander", "n8n__unpublish_workflow": "demander", "n8n__archive_workflow": "demander",
    # Windows-MCP : outils qui ne font que regarder ou attendre
    "windows__Snapshot": "auto", "windows__Screenshot": "auto", "windows__Wait": "auto", "windows__WaitFor": "auto",
    "windows__DisplayInventory": "auto", "windows__Scroll": "auto", "windows__Move": "auto",
    "windows__Notification": "auto",
    # Windows-MCP : tries mode par mode dans agent.py (garde-fou 10) : lecture libre, modification sur accord
    "windows__FileSystem": "auto", "windows__Registry": "auto", "windows__Clipboard": "auto", "windows__Process": "auto",
    # Navigateur : se deplacer et lire est libre ; cliquer et taper dependent du niveau
    "navigateur__browser_navigate": "auto", "navigateur__browser_navigate_back": "auto",
    "navigateur__browser_tabs": "auto", "navigateur__browser_wait_for": "auto", "navigateur__browser_resize": "auto",
}

# Outils neufs de la 1.2.0 (classement valide par l'utilisateur le 19/12/2026), et creer un document : comme ecrire
# un fichier (Prudent : accord ; Equilibre : libre dans le dossier de sortie ; Autonome : libre dans les dossiers
# personnels ; ailleurs, le garde-fou 7 redemande l'accord).
_ECRIRE_DES_DOCUMENTS = ("bureautique__creer_word", "bureautique__creer_excel", "bureautique__modifier_excel",
                         "bureautique__remplacer_dans_word", "pdf__creer_pdf", "pdf__assembler_pdf", "pdf__extraire_pages",
                         "pdf__remplir_formulaire", "pdf__convertir_en_pdf")
# brouillons n8n : le programme redemande l'accord pour un workflow en service ou un test qui agit pour de vrai
_BROUILLONS_N8N = ("n8n__create_workflow_from_code", "n8n__update_workflow", "n8n__restore_workflow_version",
                   "n8n__test_workflow")


def _neufs(niveau):
    """Regles des outils neufs : « demander » au niveau Prudent, « auto » au-dessus, sauf forger (accord en Equilibre)."""
    libre = "demander" if niveau == "prudent" else "auto"
    return {**{cle: libre for cle in _ECRIRE_DES_DOCUMENTS + _BROUILLONS_N8N},
            "memoire__oublier": libre,             # ferme le souvenir (Retirer le fait revenir)
            "planificateur__lancer_tache": libre,  # une tache deja acceptee ; refusee dans une mission sans l'utilisateur
            "forge__utiliser_outil": libre,        # un outil qui ecrit garde l'accord (garde-fou 13)
            "forge__forger_outil": "auto" if niveau == "autonome" else "demander"}


# allegements : archive neuve, document public telecharge, Corbeille et ecrasement d'un fichier que le filet copie,
# nouveau fichier par Windows-MCP, remplacer un Word ou un Excel, gestes legers (docker start...). Aucun au niveau
# Prudent ; dans le dossier de sortie au niveau Equilibre, dans les dossiers personnels au niveau Autonome.
# « Je m'absente » : au niveau Autonome, tout passe d'office sauf ce qui garde l'accord de l'utilisateur (sur Telegram) ;
# aux niveaux Prudent et Equilibre, chaque accord part sur Telegram et la mission continue sans l'attendre.
# Accord de mission (« Toute la mission ») : niveaux Equilibre et Autonome.
NIVEAUX = {
    # Prudent (par defaut) : il lit librement ; il demande avant de modifier, de cliquer pour l'utilisateur ou
    # d'envoyer quoi que ce soit.
    "prudent": {
        "serveurs_libres": [],
        "dossiers_personnels": ["{SORTIE}"],
        "suppression_windows": "interdit",
        "taches_planifiees_lecture_seule": True,
        "allegements": False, "absent_d_office": False, "accord_de_mission": False,
        "regles": {
            **_neufs("prudent"),
            "windows__PowerShell": "interdit",   # doublon de terminal__executer_powershell
            "windows__Scrape": "interdit",       # doublon de recherche__lire_page
            "fichiers__write_file": "demander", "fichiers__edit_file": "demander",
            "fichiers__create_directory": "demander", "fichiers__move_file": "demander",
            "programmes__lancer_programme": "demander",
            "competences__creer_competence": "demander", "competences__ameliorer_competence": "demander",
        },
    },
    # Equilibre : il ecrit seul dans son dossier de sortie et pilote le navigateur ; il demande pour le reste.
    "equilibre": {
        "serveurs_libres": ["navigateur"],
        "dossiers_personnels": ["{SORTIE}"],
        "suppression_windows": "corbeille",
        "taches_planifiees_lecture_seule": True,
        "allegements": True, "absent_d_office": False, "accord_de_mission": True,
        "regles": {
            **_neufs("equilibre"),
            "fichiers__write_file": "auto", "fichiers__edit_file": "auto",
            "fichiers__create_directory": "auto", "fichiers__move_file": "auto",
            "programmes__lancer_programme": "demander",
            "competences__creer_competence": "demander", "competences__ameliorer_competence": "demander",
        },
    },
    # Autonome : il agit seul dans les dossiers personnels et les logiciels ; il demande pour supprimer, agir en
    # administrateur ou envoyer des donnees.
    "autonome": {
        "serveurs_libres": ["navigateur", "windows"],
        "dossiers_personnels": DOSSIERS_PERSONNELS,
        "suppression_windows": "corbeille",
        "taches_planifiees_lecture_seule": False,
        "allegements": True, "absent_d_office": True, "accord_de_mission": True,
        "regles": {
            **_neufs("autonome"),
            "fichiers__write_file": "auto", "fichiers__edit_file": "auto",
            "fichiers__create_directory": "auto", "fichiers__move_file": "auto",
            "programmes__lancer_programme": "auto",
            "competences__creer_competence": "auto", "competences__ameliorer_competence": "auto",
        },
    },
}


_PROTECTRICES = ("demander_si_le_fichier_existe", "zones_interdites")


def _completer(conf, exemple):
    """Mise a niveau (1.2.0) : ce que config.example.json a gagne depuis l'installation (cles, serveurs, regles) est
    ajoute ; rien de ce que l'utilisateur a regle n'est remplace. Ordre de l'exemple d'abord (outils toujours ranges
    de la meme facon), puis ce qui n'est qu'a l'utilisateur. Une liste reste celle de l'utilisateur, sauf les listes
    qui protegent (_PROTECTRICES : un element de plus = plus de protection), completees de ce que l'exemple ajoute."""
    for cle, valeur in exemple.items():
        if isinstance(conf.get(cle), dict) and isinstance(valeur, dict):
            _completer(conf[cle], valeur)
        elif cle in _PROTECTRICES and isinstance(conf.get(cle), list) and isinstance(valeur, list):
            conf[cle] = conf[cle] + [v for v in valeur if v not in conf[cle]]
    neuf = {cle: conf.get(cle, valeur) for cle, valeur in exemple.items()}
    neuf.update((cle, valeur) for cle, valeur in conf.items() if cle not in neuf)
    conf.clear()
    conf.update(neuf)
    return conf


def brut():
    """La configuration telle qu'elle est ecrite (pour la page Reglages et l'assistant), completee par la mise a niveau :
    la prochaine sauvegarde l'ecrit entiere."""
    exemple = json.loads(EXEMPLE.read_text(encoding="utf-8"))
    if not CONFIG.exists():
        return exemple
    return _completer(json.loads(CONFIG.read_text(encoding="utf-8")), exemple)


def enregistrer(conf):
    """Ecrit config.json (page Reglages, assistant). Jamais de secret ici : voir enregistrer_secret."""
    temporaire = CONFIG.with_suffix(".json.tmp")
    temporaire.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
    temporaire.replace(CONFIG)


def _developper(valeur, marques):
    if isinstance(valeur, str):
        for cle, remplacement in marques.items():
            valeur = valeur.replace(cle, remplacement)
        return os.path.expandvars(valeur)
    if isinstance(valeur, list):
        return [_developper(v, marques) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _developper(v, marques) for k, v in valeur.items()}
    return valeur


# module -> fichier ecrit par son script d'installation, dans un dossier protege (lisible par tous). Chemins ecrits en
# dur, comme dans mcp_sante.py et mcp_reparation.py : jamais deduits de variables d'environnement. Ce temoin ne fait
# que DEMARRER le MCP ; chaque geste reste soumis a votre accord, aux droits administrateur et a la fenetre de
# confirmation du repartiteur. Pour retirer ces modules : Reglages > Outils admin > Desinstaller.
OUTILS_ADMIN = {
    "sante": Path(r"C:\Program Files\AgentLocal\Outils\lancer_autoruns.ps1"),
    "reparation": Path(r"C:\ProgramData\AgentLocal\Reparation\scripts\repartiteur.ps1"),
}


def charger() -> dict:
    """Configuration prete a l'emploi : chemins developpes, modules filtres, niveau d'autonomie applique."""
    conf = brut()
    utilisateur = conf.setdefault("utilisateur", {})
    sortie = os.path.expandvars(utilisateur.get("dossier_sortie") or SORTIE_PAR_DEFAUT)
    utilisateur["dossier_sortie"] = sortie
    marques = {"{INSTALLATION}": str(INSTALLATION), "{NOYAU}": str(NOYAU), "{DONNEES}": str(DONNEES),
               "{SECRETS}": str(SECRETS), "{SORTIE}": sortie,
               "{PYTHON}": str(PYTHON_VENV if PYTHON_VENV.exists() else Path(sys.executable))}
    modules = dict(conf.get("modules", {}))
    # Outils administrateur : installes = actifs. Leur installation passe par un script administrateur qui ne peut pas
    # ecrire dans votre config.json, et la page Modules n'a pas de case pour eux (test du 21/11/2026 : MCP absents).
    for module, temoin in OUTILS_ADMIN.items():
        if temoin.exists():
            modules[module] = True
    conf["mcp_servers"] = {nom: serveur for nom, serveur in conf.get("mcp_servers", {}).items()
                           if "module" not in serveur or modules.get(serveur["module"]) is True}
    auth = conf.setdefault("autorisations", {})
    niveau = NIVEAUX.get(auth.get("mode"), NIVEAUX["prudent"])
    auth["mode"] = next(n for n, v in NIVEAUX.items() if v is niveau)
    # Regles ecrites dans config.json (interdits de la messagerie, de n8n...) : elles l'emportent sur le niveau.
    auth["regles"] = {**_TOUJOURS, **niveau["regles"], **auth.get("regles", {})}
    for cle in ("serveurs_libres", "dossiers_personnels", "suppression_windows", "taches_planifiees_lecture_seule",
                "allegements", "absent_d_office", "accord_de_mission"):
        auth[cle] = niveau[cle]
    auth.setdefault("zones_interdites", ["{INSTALLATION}"])
    return {cle: _developper(valeur, marques) for cle, valeur in conf.items()}


def zones_interdites():
    return charger()["autorisations"]["zones_interdites"]


def chemin_secret(nom):
    """Chemin d'un fichier du dossier de secrets (ex. chemin_secret("openrouter.env"))."""
    return SECRETS / nom


def lire_env(nom):
    """Lit un fichier CLE=valeur du dossier de secrets ; {} s'il n'existe pas."""
    valeurs = {}
    chemin = chemin_secret(nom)
    if chemin.exists():
        for ligne in chemin.read_text(encoding="utf-8").splitlines():
            if "=" in ligne and not ligne.lstrip().startswith("#"):
                cle, valeur = ligne.split("=", 1)
                valeurs[cle.strip()] = valeur.strip().strip('"')
    return valeurs


def enregistrer_secret(nom, contenu):
    """Ecrit un secret dans SECRETS, dossier reserve au compte de l'utilisateur (heritage coupe par icacls)."""
    neuf = not SECRETS.exists()
    SECRETS.mkdir(parents=True, exist_ok=True)
    if neuf and os.name == "nt":
        import subprocess
        utilisateur = os.environ.get("USERNAME", "")
        subprocess.run(["icacls", str(SECRETS), "/inheritance:r", "/grant:r", f"{utilisateur}:(OI)(CI)F",
                        "*S-1-5-18:(OI)(CI)F"], capture_output=True)
    chemin = chemin_secret(nom)
    chemin.write_text(contenu, encoding="utf-8")
    return chemin
