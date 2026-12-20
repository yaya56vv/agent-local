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

# un outil qui ne rend rien (pupitre_mcp) ; relu par agent (liste de dossier) et annonces._VIDE
RESULTAT_VIDE = "(resultat vide)"

# une page de PDF lue par reconnaissance de texte (mcp_pdf.lire_pdf) : « [FORMULAIRE SCANNE, page=2, OCR] ... »,
# relue par annonces (formulaire a regarder), juge (l'OCR ne prouve rien) et agent (REPERE_MAIN)
FORMULAIRE_SCANNE = "FORMULAIRE SCANNE"
PAGE_SCANNEE = "PAGE SCANNEE"


def marque_ocr(etiquette, page):
    return f"[{etiquette}, page={page}, OCR] "


# genres des alertes d'une mission (cle « alertes » de mission__bilan), relus par le rapport du soir (seance 6f)
ALERTE_BOUCLE = "boucle arretee"
ALERTE_RELECTURE_ECARTEE = "relecture ecartee"
ALERTE_REDITE = "reponse qui redit la mission precedente"
ALERTE_ETAPE_OUBLIEE = "etape de la fiche oubliee"
ALERTE_HORS_SUJET = "hors sujet"
ALERTE_HORS_SUJET_MAINTENU = "hors sujet apres le rappel"
ALERTE_PLAN = "plan inacheve"
ALERTE_RELECTEUR = "relecteur"   # « relecteur : 2 point(s) »
ALERTE_DONNEES = "donnees sans source"
ALERTE_REGLE_RELUE = "regle relue"
ALERTE_REGLE = "regle non respectee"
ALERTE_FAUX_ACTION = "faux succes : action"
ALERTE_FAUX_FICHIER = "faux succes : fichier"
ALERTE_FAUX_CARNET = "faux succes : carnet"
ALERTE_FAUX_PROMESSE = "faux succes : promesse"
ALERTE_FAUX_REGLE = "faux succes : regle non notee"
ALERTE_CORRIGE = "faux succes corrige"
ALERTE_CONTREDIT = "faux succes contredit"
ALERTE_NEGATION = "constat negatif corrige"
ALERTE_NON_VERIFIE = "donnee non verifiee"
ALERTE_PROMESSE = "promesse sans geste"
ALERTE_PANNE = "panne repetee"
ALERTE_CONTREDITE = "contredite apres relecture"
ALERTE_CLOUD = "verification du cloud non suivie"
ALERTE_INACHEVEE = "mission inachevee"
ALERTE_A_VERIFIER = "a verifier"
ALERTE_FICHIER_VIDE = "fichier vide"
ALERTE_EN_ATTENTE = "en attente de l'accord"
ALERTE_IMAGE = "valeurs d'image non retrouvees"
ALERTE_GESTE = "geste à vérifier"   # « geste à vérifier : <cible> »
ALERTE_SANS_RAPPORT = "geste sans rapport avec la demande"   # « ... : <cible> »


def tete(etiquette, detail=None, sep=" : "):
    """Le debut fixe d'un message : « ERREUR : », « ERREUR (code de sortie 1) : », « EN COURS »... (sep=" ")."""
    return (f"{etiquette} ({detail})" if detail is not None else etiquette) + sep
