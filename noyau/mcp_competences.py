"""MCP competences d'Agent Local : l'agent lit, cree et ameliore ses fiches de savoir-faire.

Libres : lister_competences, lire_competence, creer_competence, ameliorer_competence.
Sur autorisation : supprimer_competence (la fiche part dans la corbeille du classeur).
"""
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import apprentissage
import competences
from langue import t as tr
import etiquettes

serveur = FastMCP("competences")
LECTURE = ToolAnnotations(readOnlyHint=True)


@serveur.tool(annotations=LECTURE, description=tr("outil.competences.lister_competences"))
def lister_competences() -> str:
    fiches = competences.lister()
    if not fiches:
        return tr("mcp_competences.aucune_competence_pour_l_instant")
    return "\n".join(f"- {f['nom']} : {f['description']}" for f in fiches)


@serveur.tool(annotations=LECTURE, description=tr("outil.competences.lire_competence"))
def lire_competence(nom: str) -> str:
    f = competences.lire(nom)
    return f"# {f['nom']}\n{f['description']}\n\n{f['contenu']}" if f else tr("mcp_competences.aucune_competence_nommee", nom=nom)


@serveur.tool(description=tr("outil.competences.creer_competence"))
def creer_competence(nom: str, description: str, quand: str, etapes: list[str], pieges: list[str] = []) -> str:
    existante = competences.lire(nom)
    if existante:
        return tr("mcp_competences.la_competence_existe_deja_utilise", v1=existante['nom'])
    try:
        n, _, _ = competences.ecrire(nom, description, competences.assembler(quand, etapes, pieges))
    except ValueError as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"{e}"
    apprentissage.noter("methode", f"{n} : {description}", n, "mission")   # visible dans le bilan, retirable
    return f"Competence '{n}' creee."


@serveur.tool(description=tr("outil.competences.ameliorer_competence"))
def ameliorer_competence(nom: str, description: str, quand: str, etapes: list[str], pieges: list[str] = []) -> str:
    if not competences.lire(nom):
        return tr("mcp_competences.aucune_competence_nommee_utilise_creer", nom=nom)
    n, _, precedente = competences.ecrire(nom, description, competences.assembler(quand, etapes, pieges))
    apprentissage.noter("fiche", f"{n} : {description}", n, "mission", precedente=precedente)
    return f"Competence '{n}' amelioree (version precedente gardee dans la corbeille du classeur)."


@serveur.tool(description=tr("outil.competences.supprimer_competence"))
def supprimer_competence(nom: str) -> str:
    return f"Competence '{nom}' retiree (corbeille)." if competences.supprimer(nom) else tr("mcp_competences.aucune_competence_nommee_2", nom=nom)


if __name__ == "__main__":
    serveur.run()
