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
        return f"{e}. Rien de nouveau a noter."
    if ancien:
        return (f"Souvenir {id_s} note : {texte} Il remplace le souvenir {ancien['id']} "
                f"(« {ancien['texte']} »), qui n'est plus presente comme vrai.")
    return f"Souvenir {id_s} note : {texte}"


@serveur.tool()
def remplacer_souvenir(numero: int, texte: str) -> str:
    """Corrige un souvenir devenu faux ou depasse (ex. « le rendez-vous est confirme » remplace « rendez-vous a
    confirmer »). Donne le numero du souvenir (lister_souvenirs ou rechercher_souvenirs) et la phrase juste, complete
    et autonome. L'ancien souvenir n'est pas efface : il est garde dans l'historique et n'est plus presente comme vrai ;
    l'utilisateur peut defaire le changement. Un souvenir essentiel ne se remplace pas ainsi : utilise oublier
    (l'utilisateur donne son accord) puis retenir. Pour retirer un souvenir sans le remplacer, utilise oublier."""
    # Souvenirs dates (28/11/2026) : meme chemin et memes protections que les remplacements du reve (jamais un souvenir
    # essentiel, jamais ce que l'utilisateur a retire). L'outil passe sans accord : il ne doit donc rien pouvoir de plus.
    try:
        voisins = []
        fait = apprentissage.remplacer_souvenir(numero, texte, "mission", voisins=voisins)
    except ValueError as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"{e}."
    if voisins:   # un fait change, ses voisins restaient vrais (signales, jamais retires seuls)
        fait += ("\nSouvenirs voisins peut-etre depasses (signales a l'utilisateur dans « Ce que j'ai appris ») : "
                 + " ; ".join(f"[{i}] {t[:120]}" for i, t in voisins)
                 + ". Demande a l'utilisateur, dans ta reponse, s'il faut les retirer ; ne les retire pas toi-meme.")
    return fait + _a_revoir(numero)


def _a_revoir(socle):
    """Memoire a dependances (29/11/2026) : ce qui reposait sur le fait qui vient de changer est passe a revoir (le
    programme l'a fait) ; l'agent le dit UNE fois, dans cette reponse, sans insister."""
    ids = apprentissage.a_revoir_par(socle)
    if not ids:
        return ""
    return ("\nPasses a revoir (ils reposaient sur ce fait ; ils ne sortiront plus de tes rappels tant que "
            "l'utilisateur n'a pas choisi Garder ou Retirer dans « Ce que j'ai appris ») : "
            + " ; ".join(f"[{i}] {t[:120]}" for i, t in ids)
            + ". Dis-le a l'utilisateur en une phrase dans ta reponse, une seule fois ; ne les retire pas toi-meme.")


@serveur.tool(annotations=LECTURE, description=tr("outil.memoire.rechercher_souvenirs"))
def rechercher_souvenirs(question: str, limite: int = 8) -> str:
    return _format(memoire.rechercher(question, limite))


@serveur.tool(annotations=LECTURE, description=tr("outil.memoire.lister_souvenirs"))
def lister_souvenirs(categorie: str = "") -> str:
    return _format(memoire.lister(categorie or None))


SORTES = {"fait": "fait retenu", "piege": "piège ajouté à une fiche", "methode": "méthode", "fiche": "fiche",
          "exemple": "exemple de mission réussie", "remplacement": "souvenir corrigé", "fusion": "fusion",
          "signalement": "à regarder (bibliothécaire)", "proposition": "proposition d'amélioration",
          "outil": "outil forgé", "choix": "choix appris", "voie": "voie apprise", "lien": "lien entre deux souvenirs",
          "a_revoir": "souvenir à revoir"}


@serveur.tool(annotations=LECTURE)
def lecons_recentes(jours: int = 7) -> str:
    """Ce que tu as REELLEMENT appris ces derniers jours : le registre des lecons (faits retenus, pieges, exemples de
    missions reussies, notes d'exploration, propositions d'amelioration, signalements), tel que l'utilisateur le voit
    dans « Ce que j'ai appris ». A utiliser quand l'utilisateur demande ce que tu as appris ou retenu. N'annonce comme
    appris que ce que cet outil ou ton carnet contient, rien d'autre."""
    # « Qu'as-tu appris de nos dernieres missions ? » ne voyait que la conversation en cours et annoncait des notes
    # jamais ecrites. Lecture seule ; le meme registre et les memes libelles que le volet.
    from datetime import datetime, timedelta
    depuis = (datetime.now() - timedelta(days=max(1, min(int(jours), 60)))).isoformat()
    lignes = [l for l in apprentissage.lister(300) if l["quand"] >= depuis and l["etat"] != "retiree"][:80]
    if not lignes:
        return f"Aucune leçon enregistrée depuis {jours} jours."
    return "\n".join(f"- {l['quand'][8:10]}/{l['quand'][5:7]} ({SORTES.get(l['sorte'], l['sorte'])}"
                     f"{', exploration' if l['origine'] == 'exploration' else ''}) {' '.join(l['libelle'].split())[:170]}"
                     for l in lignes)


@serveur.tool(description=tr("outil.memoire.oublier"))
def oublier(id_souvenir: int) -> str:
    texte = apprentissage.oublier_souvenir(id_souvenir)
    return (f"Souvenir {id_souvenir} oublié (il n'est plus rappelé ; l'utilisateur peut le faire revenir dans « Ce que "
            f"j'ai appris ») : {texte}" + _a_revoir(int(id_souvenir)) if texte
            else tr("mcp_memoire.aucun_souvenir_numero", id_souvenir=id_souvenir))


if __name__ == "__main__":
    serveur.run()
