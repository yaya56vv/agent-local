"""MCP memoire d'Agent Local : donne a l'agent l'acces a son carnet.

Outils : retenir, remplacer_souvenir, rechercher_souvenirs, lister_souvenirs, lecons_recentes (libres) ; oublier (sur
autorisation).
"""
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import apprentissage
import memoire
from langue import t as tr
import etiquettes

serveur = FastMCP("memoire")
LECTURE = ToolAnnotations(readOnlyHint=True)


def _format(souvenirs):
    if not souvenirs:
        return tr("mcp_memoire.aucun_souvenir_trouve")
    return "\n".join(f"[{s['id']}] ({s['categorie']}{', essentiel' if s['essentiel'] else ''}) {s['texte']}"
                     for s in souvenirs)


@serveur.tool(description=tr("outil.memoire.retenir"))
def retenir(texte: str, categorie: str = "divers", essentiel: bool = False) -> str:
    # Le code refuse le doublon (27/11/2026) ; un fait plus recent sur le meme sujet remplace l'ancien, garde comme
    # historique (souvenirs dates, 28/11/2026). Visible dans le bilan, retirable.
    try:
        id_s, ancien = apprentissage.ranger_fait(texte, categorie, "mission", essentiel)
    except ValueError as e:
        return tr("mcp_memoire.rien_de_nouveau_a_noter", e=e)
    if ancien:
        return (tr("mcp_memoire.souvenir_note_il_remplace_le", id_s=id_s, texte=texte, v1=ancien['id'], v2=ancien['texte']))
    return f"Souvenir {id_s} note : {texte}"


@serveur.tool(description=tr("outil.memoire.remplacer_souvenir"))
def remplacer_souvenir(numero: int, texte: str) -> str:
    # Souvenirs dates (28/11/2026) : meme chemin et memes protections que les remplacements du reve (jamais un souvenir
    # essentiel, jamais ce que l'utilisateur a retire). L'outil passe sans accord : il ne doit donc rien pouvoir de plus.
    try:
        voisins = []
        fait = apprentissage.remplacer_souvenir(numero, texte, "mission", voisins=voisins)
    except ValueError as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"{e}."
    if voisins:   # un fait change, ses voisins restaient vrais (signales, jamais retires seuls)
        fait += (tr("mcp_memoire.souvenirs_voisins_peut_etre_depasses")
                 + " ; ".join(f"[{i}] {t[:120]}" for i, t in voisins)
                 + tr("mcp_memoire.demande_a_l_utilisateur_dans"))
    return fait + _a_revoir(numero)


def _a_revoir(socle):
    """Memoire a dependances (29/11/2026) : ce qui reposait sur le fait qui vient de changer est passe a revoir (le
    programme l'a fait) ; l'agent le dit UNE fois, dans cette reponse, sans insister."""
    ids = apprentissage.a_revoir_par(socle)
    if not ids:
        return ""
    return (tr("mcp_memoire.passes_a_revoir_ils_reposaient")
            + " ; ".join(f"[{i}] {t[:120]}" for i, t in ids)
            + tr("mcp_memoire.dis_le_a_l_utilisateur"))


@serveur.tool(annotations=LECTURE, description=tr("outil.memoire.rechercher_souvenirs"))
def rechercher_souvenirs(question: str, limite: int = 8) -> str:
    return _format(memoire.rechercher(question, limite))


@serveur.tool(annotations=LECTURE, description=tr("outil.memoire.lister_souvenirs"))
def lister_souvenirs(categorie: str = "") -> str:
    return _format(memoire.lister(categorie or None))


SORTES = {"fait": tr("mcp_memoire.fait_retenu"), "piege": tr("mcp_memoire.piege_ajoute_a_une_fiche"), "methode": tr("mcp_memoire.methode"), "fiche": tr("mcp_memoire.fiche"),
          "exemple": tr("mcp_memoire.exemple_de_mission_reussie"), "remplacement": tr("mcp_memoire.souvenir_corrige"), "fusion": "fusion",
          "signalement": tr("mcp_memoire.a_regarder"), "proposition": tr("mcp_memoire.proposition"),
          "outil": tr("mcp_memoire.outil_forge"), "choix": tr("mcp_memoire.choix_appris"), "voie": tr("mcp_memoire.voie_apprise"), "lien": tr("mcp_memoire.lien_entre_deux_souvenirs"),
          "a_revoir": tr("mcp_memoire.souvenir_a_revoir")}


@serveur.tool(annotations=LECTURE, description=tr("outil.memoire.lecons_recentes"))
def lecons_recentes(jours: int = 7) -> str:
    # « Qu'as-tu appris de nos dernieres missions ? » ne voyait que la conversation en cours et annoncait des notes
    # jamais ecrites. Lecture seule ; le meme registre et les memes libelles que le volet.
    from datetime import datetime, timedelta
    depuis = (datetime.now() - timedelta(days=max(1, min(int(jours), 60)))).isoformat()
    lignes = [l for l in apprentissage.lister(300) if l["quand"] >= depuis and l["etat"] != "retiree"][:80]
    if not lignes:
        return tr("mcp_memoire.aucune_lecon_enregistree_depuis_jours", jours=jours)
    return "\n".join(f"- {l['quand'][8:10]}/{l['quand'][5:7]} ({SORTES.get(l['sorte'], l['sorte'])}"
                     f"{', exploration' if l['origine'] == 'exploration' else ''}) {' '.join(l['libelle'].split())[:170]}"
                     for l in lignes)


@serveur.tool(description=tr("outil.memoire.oublier"))
def oublier(id_souvenir: int) -> str:
    texte = apprentissage.oublier_souvenir(id_souvenir)
    return (tr("mcp_memoire.souvenir_oublie_il_n_est", id_souvenir=id_souvenir, texte=texte) + _a_revoir(int(id_souvenir)) if texte
            else tr("mcp_memoire.aucun_souvenir_numero", id_souvenir=id_souvenir))


if __name__ == "__main__":
    serveur.run()
