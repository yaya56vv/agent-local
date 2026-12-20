"""Les etiquettes fixes d'Agent Local (decision de l'utilisateur du 20/12/2026).

Le programme relit certains de ses propres messages : l'etat d'un geste (etats.py), la reparation ciblee, le juge, les
contrats de fin... Il les reconnait a leurs premiers mots, l'ETIQUETTE. Chaque etiquette est definie ICI seulement, pour
l'ecriture du message comme pour sa reconnaissance, et ne se traduit jamais : en anglais, « ERREUR : » reste
« ERREUR : » ; seul le texte qui la suit se traduit (langues/*.json). Le texte d'une etiquette est celui de la version
personnelle d'Agent Local, a l'identique.
Module sans dependance : les serveurs d'outils (mcp_*.py) l'importent aussi.
"""

# l'issue d'un geste (etats.CAUSES)
ERREUR = "ERREUR"
REFUS = "REFUS"
EN_ATTENTE = "EN ATTENTE"
ETAPE_ATTENDUE = "ETAPE ATTENDUE"
NON_LANCEE = "Action non lancée"
DEJA_FAIT = "DEJA FAIT"
A_CONFIRMER = "À CONFIRMER"
# ce que disent les serveurs d'outils (Hermes, winget, sante, reparation)
EN_COURS = "EN COURS"
ECHEC = "ECHEC"
INTERNET_COUPE = "INTERNET COUPE"
TEMPS_ECOULE = "TEMPS ECOULE"
ATTENTION = "ATTENTION"
# messages de nos serveurs relus par etats.juger (sans accents, comme ils l'ont toujours ete)
MAJ_ECHOUEE = "Pas de mise a jour effectuee"
WINGET_COUPE = "winget n'a pas termine en"
AUCUNE_TACHE = "Aucune tache active"
# le terminal : « Code de sortie : 0 », « ERREUR (code de sortie 1) : », « ERREUR : delai depasse (60 s) : »
SORTIE = "Code de sortie"
CODE_DE_SORTIE = "code de sortie"
DELAI_DEPASSE = "delai depasse"
# precisions fixes entre parentheses : « ERREUR (controle d'Agent Local) : », « REFUS (banc d'essai) : »
CONTROLE = "controle d'Agent Local"
VERIFIE = "vérifié par Agent Local"
BANC = "banc d'essai"
# la piece jointe d'un message : « [Pièce jointe : chemin] » (ecrite par la fenetre et app.py, relue par l'agent, le
# contrat et l'aiguillage ; aussi dans langues/*.json, cle ui.agent_v2.v1_n_n_piece_jointe, pour la fenetre)
PIECE_JOINTE = "Pièce jointe"
# la bureautique : le document vraiment ecrit (etats._RENDU, agent)
WORD_CREE = "Document Word cree"
WORD_MODIFIE = "Document Word modifie"
EXCEL_CREE = "Tableau Excel cree"
EXCEL_MODIFIE = "Tableau Excel modifie"


def tete(etiquette, detail=None, sep=" : "):
    """Le debut fixe d'un message : « ERREUR : », « ERREUR (code de sortie 1) : », « EN COURS »... (sep=" ")."""
    return (f"{etiquette} ({detail})" if detail is not None else etiquette) + sep
