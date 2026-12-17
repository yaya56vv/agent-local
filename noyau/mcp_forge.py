"""MCP forge d'Agent Local : les outils que l'agent se forge lui-meme (27/11/2026).

Trois outils FIXES (la liste des outils du modele ne change jamais : pas de relecture de la conversation) :
forger_outil, utiliser_outil, lister_outils_forges. Tout le controle est dans forge.py ; le classement « modifie »
d'un outil qui ecrit est fait par agent.py (garde-fou 11). Les zones interdites et le perimetre des fichiers sont
relus dans config.json, comme mcp_hermes.py le fait : la barriere tient meme si l'appel ne passait pas par l'agent.
"""
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import forge
from langue import t as tr

ICI = Path(__file__).parent
_CONFIG = json.loads((ICI / "config.json").read_text(encoding="utf-8"))
ZONES = _CONFIG["autorisations"]["zones_interdites"]
PERIMETRE = [a for a in _CONFIG["mcp_servers"]["fichiers"]["args"] if a[1:3] == ":\\"]

serveur = FastMCP("forge")


@serveur.tool(description=tr("outil.forge.forger_outil"))
def forger_outil(nom: str, description: str, parametres: dict, code: str, tests: list[dict]) -> str:
    try:
        return forge.forger(nom, description, parametres, code, tests)
    except ValueError as e:
        return f"ERREUR : {e}"


@serveur.tool(description=tr("outil.forge.utiliser_outil"))
def utiliser_outil(nom: str, arguments: dict = {}) -> str:
    try:
        return forge.utiliser(nom, arguments, ZONES, PERIMETRE)
    except PermissionError as e:
        return str(e) if str(e).startswith("REFUS") else f"REFUS : {e}"
    except (ValueError, OSError) as e:
        return f"ERREUR : {e}"


@serveur.tool(annotations=ToolAnnotations(readOnlyHint=True), description=tr("outil.forge.lister_outils_forges"))
def lister_outils_forges() -> str:
    outils = forge.lister()
    if not outils:
        return "Aucun outil forge pour l'instant."
    return "\n".join(f"- {o['nom']} (v{o['version']}{', ecrit un fichier' if o['ecrit'] else ''}) : {o['description']}\n"
                     f"  parametres : {json.dumps(o['parametres']['properties'], ensure_ascii=False)}" for o in outils)


if __name__ == "__main__":
    serveur.run()
