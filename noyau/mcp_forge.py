"""MCP forge d'Agent Local : les outils que l'agent se forge lui-meme (27/11/2026).

Trois outils FIXES (la liste des outils du modele ne change jamais : pas de relecture de la conversation) :
forger_outil, utiliser_outil, lister_outils_forges. Tout le controle est dans forge.py ; le classement « modifie »
d'un outil qui ecrit est fait par agent.py (garde-fou 13). Les zones interdites et le perimetre des fichiers sont
relus par reglages.charger(), comme mcp_hermes.py le fait : la barriere tient meme si l'appel ne passait pas par l'agent.
"""
import json

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import forge
import reglages
from langue import t as tr
import etiquettes

_CONFIG = reglages.charger()
ZONES = _CONFIG["autorisations"]["zones_interdites"]
PERIMETRE = [a for a in _CONFIG["mcp_servers"]["fichiers"]["args"] if a[1:3] == ":\\"]

serveur = FastMCP("forge")


@serveur.tool(description=tr("outil.forge.forger_outil"))
def forger_outil(nom: str, description: str, parametres: dict, code: str, tests: list[dict]) -> str:
    try:
        return forge.forger(nom, description, parametres, code, tests)
    except ValueError as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"{e}"


@serveur.tool(description=tr("outil.forge.utiliser_outil"))
def utiliser_outil(nom: str, arguments: dict = {}) -> str:
    try:
        return forge.utiliser(nom, arguments, ZONES, PERIMETRE)
    except PermissionError as e:
        return str(e) if str(e).startswith(etiquettes.REFUS) else etiquettes.tete(etiquettes.REFUS) + f"{e}"
    except (ValueError, OSError) as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"{e}"


@serveur.tool(annotations=ToolAnnotations(readOnlyHint=True), description=tr("outil.forge.lister_outils_forges"))
def lister_outils_forges() -> str:
    outils = forge.lister()
    if not outils:
        return tr("mcp_forge.aucun_outil_forge_pour_l")
    return "\n".join(f"- {o['nom']} (v{o['version']}{', ecrit un fichier' if o['ecrit'] else ''}) : {o['description']}\n"
                     f"  parametres : {json.dumps(o['parametres']['properties'], ensure_ascii=False)}" for o in outils)


if __name__ == "__main__":
    serveur.run()
