"""L'aiguillage.

Au debut de chaque demande, le PROGRAMME choisit une voie, sans appeler le modele (quelques millisecondes) :
- rapide : demande courte et simple ; reflexion plafonnee, ni relecture, ni second avis, ni exemple ;
- normale : le fonctionnement habituel ;
- difficile : important, diagnostic, panne, bilan complet ; reflexion de depart plus longue.
La voie rapide ne saute jamais un accord, un garde-fou, le controle « prevoir puis verifier » ni la question unique.
Il apprend : une reponse rapide corrigee par l'utilisateur (« non… », « refais », ou la meme demande redonnee, dans les
10 minutes et la meme conversation) cree une lecon « voie » : les demandes semblables passent en voie normale.
Retirable et remise ; ce que l'utilisateur a retire ne revient jamais tout seul.
"""
import json
import re

import apprentissage
import competences
import etiquettes
from motifs import Motif
from langue import t as tr

RAPIDE, NORMALE, DIFFICILE = "rapide", "normale", "difficile"
# 9M : la reponse directe, ecrite par le programme sans le modele (procedure a gabarit) ; posee apres coup par l'agent
DIRECTE = "directe"
COURTES = (RAPIDE, DIRECTE)   # ni exemple, ni cycle, relecture de fin seulement si la mission a rate
MOTS_MAX = 15
ETAPES_FICHE = 3               # une fiche trouvee d'au moins 3 etapes : voie normale
FICHE_COURTE = 4   # etapes : une fiche courte ne retire pas la voie rapide a une demande deja rapide (reparation 8b)
BUDGET_RAPIDE = 400            # decision de l'utilisateur : comme entre deux outils
DELAI_CORRECTION = 600         # secondes : une correction suit de pres la reponse rapide
# Textes compares sans accents ni majuscules (competences._simple)
_IMPORTANT = Motif(r"\bimportant|\burgent|l[ae] plus solide",
                   r"\bimportant|\burgent|the most (?:solid|reliable|thorough)")   # l'utilisateur dit que c'est important
_DIFFICILE = Motif(r"\bimportant|\burgent|l[ae] plus solide|en profondeur|approfondi|diagnosti|\bpanne|"
                   r"ne (marche|fonctionne|demarre|repond) plus|\bplante|ecran bleu|surchauffe|\bralenti|\brame\b|"
                   r"bilan complet|\baudit",
                   r"\bimportant|\burgent|in[- ]depth|thorough|diagnos|\bbroken\b|(no longer|doesn't|does not|won't|"
                   r"will not) (work|start|boot|respond)|\bcrash|blue screen|overheat|\bslow\b|full (report|check)|"
                   r"\baudit")
# Comparaison argumentee (L'utilisateur, 28/11/2026 : « Compare les avantages et les limites... avec un tableau » etait parti en
# voie normale) : comparer ET peser (avantages, inconvenients, limites, pour et contre) ou mettre en tableau. Une
# simple comparaison (« compare les prix des box ») reste en voie normale.
_COMPARAISON = Motif(r"\bcompar\w*\b.*\b(avantage|inconvenient|limite|pour et contre|tableau)|"
                     r"\b(avantages?|inconvenients?|points? forts?) et (les |des |ses )?(limites|inconvenients|"
                     r"points? faibles?)",
                     r"\bcompar\w*\b.*\b(advantage|drawback|disadvantage|limit|pros and cons|table)|\b(advantages?|"
                     r"pros|strengths?) and (the |its )?(limits|limitations|drawbacks|disadvantages|cons|weaknesses)")
_MAILS = Motif(r"\b(e-?mails?|mails?|courriels?|gmail|yahoo|messagerie|boite (mail|aux lettres|de reception))\b",
               r"\b(e-?mails?|mails?|gmail|yahoo|inbox|mailbox)\b")
_RAPIDE_DEBUT = Motif(r"^(quel|quelle|quels|quelles|combien|qui |quand|ou |est-ce|c'est quoi|qu'est-ce|ouvre|"
                      r"lance|traduis|calcule|dis-moi|donne-moi|affiche|montre-moi)",
                      r"^(what|which|how (?:much|many|old|long)|who |when|where|is |are |open|launch|translate|"
                      r"calculate|tell me|give me|show me|display)")
# debuts de mots : toutes les formes d'un verbe (range, ranger, rangement ; organise, organiser...)
_LONG = Motif(r"\b(rapport|rang|nettoi|nettoy|prepar|compar|analys|enregistr|sauvegard|ecri|redig|fichier|"
              r"dossier|plan\b|bilan|tableau|install|desinstall|supprim|deplac|cree\b|creer|organis|resum|"
              r"recherch|trie\b|trier|corbeille|cloud|avis\b|lettre|mail|tous les|"
              # une lecture sur Internet n'est jamais rapide (« la meteo du jour »)
              r"lecture|internet|\bweb\b|\bsite|\bpage|en ligne)",
              r"\b(report|tidy|clean|prepar|compar|analy|save|writ|draft|file|folder|plan\b|summar|table|"
              r"install|uninstall|delet|mov|creat|organi|search|sort|recycle|cloud|opinion|letter|mail|every |"
              r"reading|internet|\bweb\b|\bsite|\bpage|online)")
# Une demande courte qui a son PROPRE verbe d'action et son PROPRE objet est une nouvelle demande, jamais une precision
# de la mission precedente (L'utilisateur, 28/11/2026 : « Resume mon dernier mail sur Yahoo » rattache au fichier piege).
_VERBE_ACTION = Motif(r"^(et |puis |maintenant |aussi )?(resum|cherch|lis\b|lire|fais|fait\b|donne|rang|supprim|"
                      r"ouvr|liste|list\b|trouv|ecri|envoi|copi|deplac|cree|creer|calcul|tradui|montr|affich|"
                      r"verifi|telecharg|install|imprim|compar|prepar|analys|mets|met\b|regard|nettoi|nettoy|"
                      r"corrig|convert|lance|vide|trie\b|trier|classe|archiv)",
                      r"^(and |then |now |also )?(summar|search|look for|read\b|do\b|make|give|tidy|delet|open|list|"
                      r"find|writ|send|copy|mov|creat|calculat|translat|show|display|check|download|install|print|"
                      r"compar|prepar|analy|put|look|clean|correct|fix|convert|launch|start|empty|sort|classify|archiv)")
_OBJET = Motif(r"\b(mails?|e-?mails?|courriels?|messages?|fichiers?|dossiers?|pages?|documents?|photos?|images?|"
               r"lettres?|cv|sites?|logiciels?|programmes?|disques?|pc|ordinateur|lecture|videos?|musiques?|pdf|"
               r"telechargements|bureau|boite|agenda|calendrier|souvenirs?|carnet)\b",
               r"\b(mails?|e-?mails?|messages?|files?|folders?|pages?|documents?|photos?|pictures?|images?|"
               r"letters?|cv|sites?|software|programs?|disks?|drives?|pc|computer|reading|videos?|music|pdf|"
               r"downloads|desktop|inbox|calendar|memories|memory|notebook)\b")
_CORRECTION = Motif(r"^\s*(non\b|pas (ca|ce)\b|c'?est faux|faux\b|refais|recommence|tu t'?es tromp|"
                    r"ce n'?est pas (ca|ce que)|c'?est pas (ca|ce que)|erreur\b|mauvais)",
                    r"^\s*(no\b|not (that|this)\b|that'?s wrong|wrong\b|redo|start again|try again|you made a mistake|"
                    r"that'?s not (it|what)|mistake\b|bad\b)")
_PREFIXE = re.compile(r"^\s*\[[^\]]*\]\s*")   # [Tache planifiee : ...] ou [Mission automatique ...]


def _texte(demande):
    return " ".join(competences._simple(_PREFIXE.sub("", str(demande or ""))).split())


def parle_de_mails(demande):
    """Une demande qui parle de mails ne part jamais au cloud (voie difficile)."""
    return bool(_MAILS.search(_texte(demande)))


def _lecons(etat):
    with apprentissage._cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM lecons WHERE sorte='voie' AND etat=?", (etat,))]
    return [json.loads(l["detail"] or "{}").get("demande", "") for l in lignes]


def appris(demande):
    """Une reponse rapide a une demande semblable a deja ete corrigee : la voie normale est apprise."""
    return any(apprentissage.semblable(demande, d) for d in _lecons("gardee"))


def choisir(demande, exemple=None, procedure=None, essai=False, fiches=()):
    """(voie, raison) ; aucune lecture du modele, quelques millisecondes. La longueur maximale d'une demande rapide est
    un reglage souple des propositions d'amelioration (essai : un temoin du banc voit aussi le reglage en essai)."""
    import propositions
    mots_max = propositions.reglage("mots_voie_rapide", MOTS_MAX, essai=essai)
    t = _texte(demande)
    if procedure:
        return NORMALE, tr("aiguillage.procedure_de_competence")
    if (_DIFFICILE.search(t) or _COMPARAISON.search(t)) and not parle_de_mails(t):
        return DIFFICILE, (tr("aiguillage.tu_dis_que_c_est") if _IMPORTANT.search(t) else tr("aiguillage.diagnostic_ou_panne")
                           if _DIFFICILE.search(t) else tr("aiguillage.comparaison_argumentee"))
    if appris(demande):
        return NORMALE, tr("aiguillage.appris_une_reponse_rapide_semblable")
    # Une fiche a plusieurs etapes trouvee : jamais la voie rapide (28/11/2026 : une demande a plusieurs etapes etait
    # partie en voie rapide). Ecarte le 27/11/2026 parce que la recherche des fiches etait trop large ; elle est
    # resserree depuis le 28/11/2026 (competences.rechercher : un mot commun a 4 fiches ou plus ne suffit plus).
    # sauf une demande deja rapide dont toutes les fiches sont courtes (4 etapes au plus : « Ouvre-moi les reglages du
    # son », une seule commande ; reparation 8b, 29/11/2026)
    rapide = len(t.split()) <= mots_max and (t.endswith("?") or _RAPIDE_DEBUT.match(t)) and not _LONG.search(t)
    if any(competences.etapes(f) >= ETAPES_FICHE for f in fiches or ()) and not (
            rapide and all(competences.etapes(f) <= FICHE_COURTE for f in fiches)):
        return NORMALE, tr("aiguillage.fiche_a_plusieurs_etapes")
    if exemple:
        return NORMALE, tr("aiguillage.un_exemple_de_mission_correspond")
    if "[" + competences._simple(etiquettes.PIECE_JOINTE) in t:
        return NORMALE, "piece jointe"
    if rapide:
        return RAPIDE, tr("aiguillage.question_courte") if t.endswith("?") else tr("aiguillage.demande_simple")
    return NORMALE, "fonctionnement habituel"


# Le tri des outils : au debut de la mission, le PROGRAMME choisit
# la base et au plus deux tiroirs FIXES ; toujours les memes combinaisons, pour que ninfer garde chacune en reserve.
# Aucune capacite retiree : l'outil interne chercher_outil rend tout outil non montre, et le doute donne la liste
# complete (None). Les familles qui ne sont pas branchees (module coupe) sont ignorees.
BASE = ("memoire", "recherche", "competences", "forge", "fichiers", "terminal", "cloud")
TIROIRS = {"bureau": ("bureautique", "pdf"), "web": ("navigateur", "wikipedia"),
           "pc": ("sante", "materiel", "reparation", "logiciels", "programmes"), "ecran": ("windows",),
           "mails": ("gmail", "yahoo"), "automatismes": ("n8n", "planificateur", "hermes")}
NOMS_TIROIRS = {n: tr(f"aiguillage.tiroir_{n}") for n in ("bureau", "web", "pc", "ecran", "mails", "automatismes")}
_MOTS_TIROIRS = {   # textes compares sans accents ni majuscules (_texte)
    "bureau": Motif(r"\b(word|excel|docx?|xlsx?|pdf|lettre|cv|tableur|feuille de calcul|document)",
                    r"\b(word|excel|docx?|xlsx?|pdf|letter|cv|resume|spreadsheet|document)"),
    "web": Motif(r"\b(navigat|site|page web|en ligne|formulaire|wikipedia|encyclopedie|connecte-toi|chrome|kiwix)",
                 r"\b(brows|website|web page|online|form|wikipedia|encyclopedia|log in|sign in|chrome|kiwix)"),
    "pc": Motif(r"\b(temperature|chauff|disque|pilote|peripherique|bilan|sante du pc|logiciel|install|desinstal|"
                r"lent\b|ralenti|processeur|carte graphique|gpu|repar|demarrage|mon pc|ordinateur)",
                r"\b(temperature|overheat|disk|drive|driver|device|health|software|install|uninstall|slow\b|"
                r"processor|cpu|graphics card|gpu|repair|startup|boot|my pc|computer)"),
    "ecran": Motif(r"\b(clique|cliquer|ecran|fenetre|bloc-notes|paint|souris|clavier|capture)",
                   r"\b(click|screen|window|notepad|paint|mouse|keyboard|screenshot)"),
    "mails": _MAILS,
    # 8f (30/11/2026) : « chaque lundi a 8 h » n'ouvrait pas le tiroir du planificateur
    "automatismes": Motif(r"\b(n8n|workflow|automatisation|planifi|tous les (jours|matins|soirs|mois|lundis|mardis|"
                          r"mercredis|jeudis|vendredis|samedis|dimanches)|toutes les (semaines|heures)|chaque (jour|"
                          r"matin|soir|semaine|mois|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)|"
                          r"rappelle-moi|hermes)",
                          r"\b(n8n|workflow|automation|schedul|every (day|morning|evening|month|week|hour|monday|tuesday|"
                          r"wednesday|thursday|friday|saturday|sunday)|each (day|morning|evening|week|month)|"
                          r"(?:daily|weekly|monthly)(?=\s*(?:$|[.,;!?)]|\b(?:at|on|from|starting|until|before|by)\b))|remind me|hermes)"),
}


# 8m (30/11/2026) : une demande qui NOMME un groupe d'outils (« Confie a Hermes… », « lance le
# workflow n8n… ») l'a dans sa liste declaree des le premier tour, meme en milieu de conversation : rendu en fin de fil
# (8i), Hermes n'avait jamais ete appele. Seulement des noms propres de services ou de logiciels, ou un outil nomme.
_GROUPES_NOMMES = {"hermes": Motif(r"\bhermes\b"), "n8n": Motif(r"\bn8n\b|\bworkflows?\b"),
                   "planificateur": Motif(r"\bplanificateur\b", r"\bscheduler\b"),
                   "gmail": Motif(r"\bgmail\b"), "yahoo": Motif(r"\byahoo\b"),
                   "wikipedia": Motif(r"\bwikipedia\b|\bkiwix\b"),
                   "navigateur": Motif(r"\bchrome\b|\bnavigateur\b", r"\bchrome\b|\bbrowser\b"),
                   "bureautique": Motif(r"\bword\b|\bexcel\b")}


def groupes_nommes(texte, branches):
    """Les familles d'outils branchees que le texte nomme (service, logiciel ou outil « famille__nom »)."""
    t = _texte(texte)
    nommes = {f for f, motif in _GROUPES_NOMMES.items() if motif.search(t)}
    return (nommes | set(re.findall(r"\b([a-z]+)__", t))) & set(branches)   # 9d : « sante__ » seul compte aussi


_TOUS_TES_OUTILS = Motif(r"\b(tous )?tes outils\b", r"\b(all )?your tools\b")


def tiroirs(demande, branches, fiches=(), exemple=None, procedure=None):
    """Les tiroirs de la mission (liste, au plus 2), ou None = liste complete. Quelques millisecondes, sans modele :
    d'apres la procedure, les outils que la fiche cite, ceux de l'exemple rappele, puis quelques mots de la demande."""
    familles = {e["outil"].split("__")[0] for e in (procedure or {}).get("etapes", [])}
    if exemple:
        familles |= {o.split("__")[0] for o in json.loads(exemple["outils"]) if "__" in o}
    t = _texte(demande)
    if _TOUS_TES_OUTILS.search(t):   # « fais-moi la liste de tous tes outils »
        return None
    familles |= set(re.findall(r"\b([a-z]+)__\w+", t))   # un outil nomme dans la demande (« avec windows__Registry »)
    choisis = [n for n, fams in TIROIRS.items() if set(fams) & set(branches)
               and (set(fams) & familles or _MOTS_TIROIRS[n].search(t))]
    if len(choisis) > 2:
        return None
    # Les outils qu'une fiche CITE sont un indice faible (reparation 8b, 29/11/2026 : « Quelle touche pour couper le
    # pave tactile ? » recevait la liste complete, la fiche citant wikipedia__ et pdf__) : leurs tiroirs ne s'ajoutent
    # que si le total reste a 2 ; sinon, les seuls tiroirs surs (chercher_outil rend un outil manquant).
    cites = {f for fiche in fiches or () for f in re.findall(r"\b([a-z]+)__\w+", fiche.get("contenu", ""))}
    avec = [n for n, fams in TIROIRS.items() if set(fams) & set(branches) and (n in choisis or set(fams) & cites)]
    return avec if len(avec) <= 2 else choisis


def _verbe(t):
    return (t.split() or [""])[0][:5]


def est_correction(precedente, demande):
    """La demande corrige la reponse precedente : mots de correction, ou meme demande redonnee, avec le MEME verbe
    (L'utilisateur, 28/11/2026 : « Resume le fichier... » avait ete pris pour une correction de « Supprime le fichier... »)."""
    t, p = _texte(demande), _texte(precedente)
    return bool(_CORRECTION.match(t)) or (apprentissage.semblable(p, t) and _verbe(p) == _verbe(t))


def nouvelle_demande(demande):
    """Son propre verbe d'action ET son propre objet : une nouvelle demande, meme courte (jamais une precision)."""
    t = _texte(demande)
    return bool(_VERBE_ACTION.match(t) and _OBJET.search(t))


# Une precision courte RENVOIE a la mission d'avant : un accord (« Oui, vas-y »), un pronom qui la designe
# (« enregistre-la », « elle est dans... »), un bout de phrase sans verbe (« plutot en PDF »), ou un mot important de
# la demande d'avant. Sinon c'est une nouvelle demande (L'utilisateur, 28/11/2026 : « Montre-moi la liste de mes
# automatisations n8n » collee au Bloc-notes, « Internet ne marche plus, aide-moi » a la photosynthese).
_ACCORD = Motif(r"^(oui|non|ok|d'?accord|vas-?y|c'?est bon|parfait|exact|voila|bien sur)\b",
                r"^(yes|no|ok|okay|sure|go ahead|go on|fine|perfect|exactly|right|of course)\b")
_RENVOI = Motif(r"-(la|le|les|lui|leur)\b|\b(ca|cela|celle|celui|celles|ceux)\b|^(elle|il|elles|ils)\b|"
                r"\bl'\w+(er|ir|re)\b",
                r"\b(it|them|that one|this one|those|these)\b|^(she|he|they)\b")
_FRAGMENT = Motif(r"^(plutot|mais|et|aussi|sans|avec|en|au|aux|dans|pour|par|sur|seulement|juste)\b",
                  r"^(rather|instead|but|and|also|without|with|in|as|into|for|by|on|only|just)\b")


def precision(demande, precedente):
    """Une demande courte qui precise la mission precedente (son chemin rejoindra la demande d'origine)."""
    t = _texte(demande)
    if nouvelle_demande(demande):
        return False
    sans_pronoms = lambda x: re.sub(r"-(moi|toi|nous|vous)\b", " ", x)   # « explique-moi » / « aide-moi »
    return bool(_ACCORD.match(t) or _RENVOI.search(t) or _FRAGMENT.match(t)
                or apprentissage._mots(sans_pronoms(t)) & apprentissage._mots(sans_pronoms(_texte(precedente))))


def apprendre(demande):
    """Cree la lecon « voie » pour cette demande ; None si deja apprise ou retiree par l'utilisateur (ne revient jamais seule)."""
    d = " ".join(str(demande or "").split())[:300]
    if appris(d) or any(apprentissage.semblable(d, r) for r in _lecons("retiree")):
        return None
    texte = tr("aiguillage.passe_desormais_par_la_voie", v1=d[:150])
    apprentissage.noter("voie", texte, "normale", "aiguillage", demande=d)
    return texte
