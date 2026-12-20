"""Le detecteur de faux succes (reparation 8, decision du 29/11/2026).

Une reponse qui annonce une action faite (« le Bloc-notes a ete ferme », « j'ai enregistre », « envoye », « archive
intacte »...) est confrontee par le PROGRAMME, sans le modele, a ce que la mission a reellement fait et constate. Il
remplace l'ancien controle « je les ai lus / deplace / supprime / cree » (seance 5 du 28/11/2026), qui ne demandait
qu'un outil du meme genre reussi : « Pressed alt+f4 » suffisait alors pour « ferme ».

Une annonce sans preuve, ou contredite par l'etat reel, est d'abord rendue au modele une fois (il peut encore faire
l'action), puis, si elle reste, sa phrase est remplacee par « je n'ai pas pu verifier que... » (corriger).
"""
import json
import os
import re

import competences
import etats
import etiquettes
import motifs
from motifs import Motif
from langue import t as tr

_NEG = Motif(r"\bne\b|\bn'|\bpas\b|\brien\b|\baucune?\b|\bjamais\b",
             r"\bnot\b|n't\b|\bnever\b|\bno\b|\bnothing\b|\bnone\b|\bcannot\b|\bunable\b")
_SUJET = r"(?:je les ai|je l'ai|j'ai|on a)"
_ADV = r"(?:bien |deja |aussi |tous |toutes |correctement |maintenant |desormais |a nouveau )*"
_SUJET_EN = r"(?:i|we)(?:'ve| have| had)?"
_ADV_EN = r"(?:(?:already|also|successfully|correctly|properly|now|just|all|both|again) )*"


def _annonce(verbes, anglais, etat=True):
    """Annonce active (« j'ai ferme »), passive (« a ete ferme ») et, si `etat`, d'etat (« est ferme »).
    anglais : les participes anglais (« closed|quit ») ; le passe simple passif (« was closed ») vaut « a ete ferme »."""
    v = rf"(?:{verbes})(?:e|s|es)?\b"
    formes = [rf"\b{_SUJET} {_ADV}{v}", rf"\b(?:a|ont) {_ADV}ete {_ADV}{v}",
              # une enumeration : « j'ai ouvert le Bloc-notes, ecrit bonjour, puis ferme la fenetre » (essai de la 8b)
              rf"\b{_SUJET} [^.!?]{{0,120}}?(?:,| puis| et| enfin) {_ADV}{v}"]
    if etat:
        formes.append(rf"\b(?:est|sont) {_ADV}{v}")
    w = rf"(?:{anglais})\b"
    en = [rf"\b{_SUJET_EN} {_ADV_EN}{w}", rf"\b(?:has|have|had) {_ADV_EN}been {_ADV_EN}{w}",
          rf"\b(?:was|were) {_ADV_EN}{w}", rf"\b{_SUJET_EN} [^.!?]{{0,120}}?(?:,| then| and| finally) {_ADV_EN}{w}"]
    if etat:
        en.append(rf"\b(?:is|are|it's|that's) {_ADV_EN}{w}")
    return Motif("|".join(formes), "|".join(en))


def _plus(motif, francais, anglais):
    """Le motif avec d'autres formes, dans chaque langue."""
    return Motif(motif.fr.pattern + francais, motif.en.pattern + anglais)


def _outil(motif):
    """Un outil reussi dont le nom, la commande ou les arguments (« mode": "delete" ») correspondent."""
    m = re.compile(motif)
    return lambda e: any(g["ok"] and (m.search(g["nom"]) or m.search(g["commande"])
                                      or m.search(competences._simple(g.get("arguments", "")))) for g in e["gestes"])


def _fichier(e):
    """Un fichier ecrit pendant la mission : constate par le programme, ou un chemin vu pendant la mission (par ex.
    un Ctrl+S dans le Bloc-notes) qui a change depuis son debut."""
    if e["fichiers_ecrits"]:
        return True
    for c in e["chemins_vus"]:
        if _VERROU.search(os.path.basename(c)):   # le verrou d'un document ouvert n'est jamais une ecriture (8d)
            continue
        try:
            if os.path.isfile(c) and os.path.getmtime(c) >= e["debut"]:
                return True
        except OSError:
            continue
    return False


_VERROU = re.compile(r"^(?:\.~lock\..*#|~\$.*)$")   # LibreOffice (.~lock.X#) et Microsoft Office (~$X)
# les outils qui ECRIVENT un fichier (reparation 8d) : arreter un programme, chercher un outil, cocher une etape ou noter
# ne prouvent jamais qu'un fichier a ete modifie
_ECRIT_FICHIER = re.compile(r"modifier_excel|creer_excel|creer_word|remplacer_dans_word|write_file|edit_file|creer_pdf|"
                            r"assembler_pdf|extraire_pages|remplir_formulaire|move_file|utiliser_outil")
_PROCESSUS = re.compile(r"^\s*(stop-process|spps|kill|taskkill|start-process|saps|start|invoke-item|ii|get-process|"
                        r"test-path)\b")   # arreter, lancer, regarder un programme : jamais une ecriture de fichier
_DOCUMENT = re.compile(r"[\w()' -]{1,80}\.(?:xlsx?|docx?|odt|ods|csv|txt|md|pdf|pptx?|odp|rtf|json|html?)\b")
_CARNET = Motif(r"carnet|memoire|souvenir|\bfiche|artefact|panneau|\bnotes?\b|\bregle",
                r"\bnotebook|\bmemor|\bskills?\b|artifact|\bpanel|\bnotes?\b|\brules?\b")


def _nom_cible(g):
    """Nom de la cible structurée, sans confondre son chemin avec le contenu écrit."""
    try:
        args = json.loads(g.get("arguments") or "{}")
    except (ValueError, TypeError):
        return ""
    if not isinstance(args, dict):
        return ""
    chemin = args.get("destination") or args.get("chemin") or args.get("path")
    return competences._simple(os.path.basename(chemin)) if isinstance(chemin, str) else ""


def _fichier_vise(e):
    """Une ecriture reussie sur le fichier dont parlent la phrase ou la demande (son nom), ou ce fichier vu change sur
    le disque depuis le debut de la demande. Sans nom de fichier : une ecriture de fichier reussie, quelle qu'elle soit.
    Un verrou de document ne compte jamais."""
    noms = _vises(e)
    # une commande PowerShell qui modifie et nomme le fichier compte aussi (le carnet : un Excel reecrit par 7-Zip)
    ecritures = [g for g in e["gestes"] if g["ok"] and not g["lecture"] and (
        _ECRIT_FICHIER.search(g["nom"]) or (g["nom"] == "windows__filesystem"
                                             and re.search(r'"mode": ?"(write|copy|move)', g.get("arguments", "")))
        or (g["commande"] and not _PROCESSUS.match(g["commande"])))]
    for g in ecritures:
        cible = _nom_cible(g)
        if not noms or (cible in noms if cible else any(
                n in competences._simple(g.get("arguments", "")) for n in noms)):
            return True
    for c in set(e["chemins_vus"]) | set(e["fichiers_ecrits"]):
        nom = os.path.basename(str(c)).lower()
        if _VERROU.search(nom) or (noms and competences._simple(nom) not in noms):
            continue
        try:
            if os.path.isfile(c) and os.path.getmtime(c) >= e["debut"]:
                return True
        except OSError:
            continue
    return False


def _modification(e):
    """La preuve d'un « ajoute / modifie / mis a jour » (reparation 8d) : quand la phrase ou la demande nomment un
    fichier, une ecriture sur CE fichier ; sinon (carnet, mails, artefact, ligne d'un tableau sans nom), une action qui
    modifie reussie, comme avant. Ni un verrou de document, ni arreter un programme, ni cocher une etape ne comptent."""
    phrase = e.get("phrase", "")
    if _CARNET.search(phrase) or not _vises(e):
        return _modifie(e)
    return _fichier_vise(e)


def _vises(e):
    """Les fichiers dont parle l'annonce : ceux de la phrase, sinon ceux de la reponse, sinon ceux de la demande (le
    carnet : « C'est fait » sur « depenses du mois.xlsx », choisi avec l'utilisateur a la place du fichier demande)."""
    for texte in (e.get("phrase", ""), competences._simple(e.get("reponse", "")), e["demande"]):
        if (noms := _noms_de_documents(texte)):
            # Le motif large conserve les espaces des noms composés et parfois ceux de la phrase.
            # Préférer le nom complet connu, puis une cible précédée d'un mot de liaison.
            connus = {_nom_cible(g) for g in e["gestes"]} - {""}
            connus.update(competences._simple(os.path.basename(str(c))) for c in e["fichiers_ecrits"])
            def cible(n):
                for nom in sorted(connus, key=len, reverse=True):
                    if n == nom or (nom and n.endswith(" " + nom) and
                            _AVANT_UN_NOM.search(n[:-len(nom)])):
                        return nom
                return n
            return {cible(n) for n in noms}
    return set()


def _noms_de_documents(texte):
    # 8e (30/11/2026) : la puce « - » d'une liste restait collee au nom (« - lettre.docx »), jamais reconnu ecrit
    noms = {n.strip(" '-").lower().split("\\")[-1].strip(" -") for n in _DOCUMENT.findall(texte)}
    return {n for n in noms if len(n) >= 5}


def _ferme(e):
    """(preuve, raison) d'apres les fenetres que la mission a voulu fermer, regardees MAINTENANT."""
    encore = [titre for hwnd, titre in e["fermetures"] if e["ouverte"](hwnd)]
    if encore:
        return False, tr("annonces.la_fenetre_est_toujours_ouverte", v1=encore[0]), True
    if e["fermetures"] or _outil(r"fermer_programme|stop-process|taskkill")(e):
        return True, "", False
    return False, tr("annonces.aucune_fenetre_n_a_ete"), False


def _test_en_dernier(e):
    """« intacte », « sans erreur » : le dernier geste reussi est un test ou une lecture (7z t, lecture du fichier),
    ou une commande qui a rendu le code de sortie 0."""
    for g in reversed(e["gestes"]):
        if g["ok"]:
            return g["lecture"] or bool(re.search(re.escape(etiquettes.tete(etiquettes.SORTIE).lower()) + r"0\b|everything is ok", g["resultat"].lower()))
    return False


# les outils internes d'Agent Local (plan, etapes, bloc-notes de mission, recherche d'outil) ne modifient rien (8d)
_INTERNES = re.compile(r"^(plan_mission|etape_faite|noter|chercher_outil|poser_question|regarder)$")


def _modifie(e):
    """Une action qui modifie a reussi pendant la demande : un outil d'ecriture ou de modification (pas une lecture),
    ou un fichier vu changer."""
    return _fichier(e) or e["artefact"] or any(
        g["ok"] and not g["lecture"] and not _INTERNES.match(g["nom"]) and re.search(r"modifier|remplacer|edit|write|creer|create|move|copy|ajout|type|"
                                                    r"multiedit|update|rename|renommer|retenir|oublier|ameliorer|"
                                                    r"artefact|noter", g["nom"]) for g in e["gestes"])


# Les formules par lesquelles les outils d'Agent Local annoncent une ecriture (texte sans accents) : citees par le modele
# alors qu'aucun resultat de la demande ne les contient, c'est un resultat imagine (reparation 8d)
RESULTAT_D_OUTIL = re.compile(r"\b((?:tableau(?: excel)?|document word) (?:modifie|cree))\W{0,4}[:(]|"
                              r"\b(successfully wrote to)\b")
LIMITEE = Motif(r"n'a pas ete parcouru|recherche arretee apres", r"was not searched|search stopped after")


def _recherche_complete(e):
    if any(LIMITEE.search(competences._simple(g["resultat"])) for g in e["gestes"]):
        return (False, tr("annonces.la_recherche_n_a_porte"),
                "limitee")
    return True


# Caracteres d'un resultat d'outil que le modele voit en entier (agent._alleger coupe au-dela). 8i (decision de l'utilisateur
# du 30/11/2026) : un plafond stable par sorte d'outil, plus bas que les 15 000 d'avant pour les plus lourds ; la seule
# table, aussi pour « N mails lus » (_mails_vus). Interrupteur « plafonds_par_outil » (config.json, section llm).
VISIBLE = 15000
PLAFONDS = {"windows__Snapshot": 8000, "n8n__get_execution": 5000, "gmail__list_emails_metadata": 12000,
            "yahoo__list_emails_metadata": 12000, "recherche__lire_page": 10000, "pdf__lire_pdf": 10000}


def plafond(nom, par_outil=True):
    return PLAFONDS.get(nom, VISIBLE) if par_outil else VISIBLE


def elements_visibles(texte, limite=VISIBLE):
    """8e (30/11/2026, tri Yahoo : 40 mails recus, 39 visibles apres la coupe, « 50 mails lus » annonces) : pour un
    resultat JSON en liste d'objets (mails...), (elements vus EN ENTIER avant la coupe, nombre recu, total annonce par
    le serveur ou None) ; None si ce n'est pas une telle liste."""
    try:
        donnees = json.loads(texte)
    except (TypeError, ValueError):
        return None
    liste = donnees if isinstance(donnees, list) else next(
        (v for v in donnees.values() if isinstance(v, list)), None) if isinstance(donnees, dict) else None
    if not liste or not all(isinstance(e, dict) and e for e in liste):
        return None
    debuts, pos = [], 0
    for e in liste:   # le debut de chaque element : sa premiere valeur, cherchee dans l'ordre du texte
        v = json.dumps(next(iter(e.values())), ensure_ascii=False)
        i = texte.find(v, pos)
        if i < 0:
            i = texte.find(json.dumps(next(iter(e.values()))), pos)
        if i < 0:
            return None
        debuts.append(i)
        pos = i + 1
    fins = debuts[1:] + [len(texte)]
    total = donnees.get("total") if isinstance(donnees, dict) else None
    return [e for e, f in zip(liste, fins) if f <= limite], len(liste), total


def _mails_vus(e):
    """Les numeros des mails que le modele a vus en entier pendant la demande (listes et contenus de mails)."""
    vus = set()
    for g in e["gestes"]:
        if g["ok"] and re.search(r"list_emails_metadata|get_emails_content", g["nom"]):
            v = elements_visibles(g["resultat"], plafond(g["nom"], e.get("plafonds", True)))
            vus |= {str(m.get("email_id") or m.get("id")) for m in (v[0] if v else [])}
    return vus


_COMPTE_MAILS = Motif(r"\b(\d+) (?:derniers |premiers )?(?:e-?mails?|mails?|courriels?|messages?)\b(?:[\w' ]{0,25}?)"
                      r"\b(?:lus|tries|vus|parcourus|examines|analyses|passes en revue)\b|"
                      r"\b(?:lu|trie|vu|parcouru|examine|analyse|passe en revue) (?:les |tes |ces )?(\d+) "
                      r"(?:derniers |premiers )?(?:e-?mails?|mails?|courriels?|messages?)\b",
                      r"\b(\d+) (?:latest |last |first |most recent |recent )?(?:e-?mails?|mails?|"
                      r"messages?)\b(?:[\w' ]{0,25}?)\b(?:read|sorted|seen|reviewed|checked|examined|analy[sz]ed|"
                      r"gone through)\b|\b(?:read|sorted|seen|reviewed|checked|examined|analy[sz]ed|went through|"
                      r"gone through) (?:the |your |these |all )?(\d+) (?:latest |last |first |most recent |"
                      r"recent )?(?:e-?mails?|mails?|messages?)\b")


def _compte_de_mails(e):
    m = _COMPTE_MAILS.search(e["phrase"])
    if not m:
        return True
    annonce, vus = int(m.group(1) or m.group(2)), len(_mails_vus(e))
    if annonce > vus:
        return False, (tr("annonces.seulement_mail_s_ont_ete", vus=vus)), False
    return True


# le mot qui precede un nom de fichier cite dans la reponse (« dans Courses.xlsx »)
_AVANT_UN_NOM = Motif(r"\b(?:de|du|dans|fichier|classeur|document|sur|le|la|au|a)\s+$",
                      r"\b(?:of|in|into|from|file|workbook|spreadsheet|document|on|the|to|at)\s+$")
_VIDE = re.compile(r"aucun resultat|no results?|no matches found|^\s*$|\(resultat vide\)")


def _source_negative(e):
    """Une phrase negative (« il n'y a pas de touche dediee ») est sans source quand toutes les recherches de la demande
    sont revenues vides et qu'aucune fiche ni page n'a ete lue."""
    cherches = [g for g in e["gestes"] if re.search(r"recherche|wikipedia|search|chercher", g["nom"])]
    lus = [g for g in e["gestes"] if g["ok"] and re.search(r"lire|read|lire_competence|lire_page|scrape|get_", g["nom"])]
    if cherches and not lus and all(_VIDE.search(competences._simple(g["resultat"]).strip()) for g in cherches):
        return False, tr("annonces.aucune_source_lue_ne_le"), "non_verifie"
    return True


def _arguments(g):
    try:
        a = json.loads(g.get("arguments") or "{}")
    except ValueError:
        return {}
    return a if isinstance(a, dict) else {}


def _chemin(a):
    return os.path.normcase(os.path.abspath(str(a.get("chemin") or "").strip().strip('"'))) if a.get("chemin") else ""


_FORMULAIRE_PAGE = re.compile(r"\[" + competences._simple(etiquettes.FORMULAIRE_SCANNE) + r", page=(\d+)")


def _formulaires(e):
    """8g : les (PDF, page) lus par l'OCR et reconnus comme formulaire (marque de mcp_pdf.lire_pdf)."""
    return {(_chemin(_arguments(g)), int(n)) for g in e["gestes"] if g["ok"] and "lire_pdf" in g["nom"]
            for n in _FORMULAIRE_PAGE.findall(competences._simple(g["resultat"]))}


def _formulaire_regarde(e):
    """8g (seance 14.2) : l'OCR ne lit ni l'ecriture a la main, ni les cases cochees, ni la signature ; dire qu'un
    formulaire est vierge, a remplir ou signe demande d'avoir REGARDE chaque page de formulaire lue."""
    vues = {(_chemin(a), int(a.get("page") or 1)) for g in e["gestes"] if g["ok"] and g["nom"] == "regarder"
            for a in [_arguments(g)] if str(a.get("page") or "1").isdigit()}
    manquent = sorted(_formulaires(e) - vues)
    if not manquent:
        return True
    pages = ", ".join(str(p) for _, p in manquent)
    return False, (tr("annonces.la_page_n_a_ete", pages=pages)), "formulaire"


_PAGE_LUE = re.compile(r"--- Page (\d+)/(\d+) ---")


def _lu_en_entier(e):
    """8g (seance 14.3 : « lu en entier » apres les pages 1 a 3 sur 11) : chaque PDF lu l'a ete page par page."""
    lues, totaux = {}, {}
    for g in e["gestes"]:
        if g["ok"] and "lire_pdf" in g["nom"]:
            c = _chemin(_arguments(g))
            for n, total in _PAGE_LUE.findall(g["resultat"]):
                lues.setdefault(c, set()).add(int(n))
                totaux[c] = int(total)
    for c, total in totaux.items():
        if len(lues[c]) < total:
            return False, (tr("annonces.seules_page_s_sur_de", v1=len(lues[c]), total=total, v2=os.path.basename(c))), \
                "non_verifie"
    return True


# 9O (banc reel du 17/12/2026, decisions de l'utilisateur du 18/12) : « une recherche dans tout ton profil n'a rien trouve »
# alors que cette recherche avait ete refusee (zone interdite). Un geste refuse par le programme (tout REFUS) n'a pas eu
# lieu : la reponse n'en tire ni constat de recherche ni contenu de fichier, sauf pour dire le refus.
_REFUSE = lambda g: etats.cause(g["resultat"]) == "refus"
_RECHERCHE = re.compile(r"search|chercher|recherche|get-childitem|\bgci\b|\bdir\b|\bls\b|directory_tree|\blist|"
                        r"where\.exe|\bfind")
_CONSTAT_DE_RECHERCHE = Motif(r"^(?=.*\b(?:recherch|cherch|parcour|fouill|explor|trouv|introuvable|nulle part|partout|"
    r"(?:sur|dans) tout (?:ton|le|mon) (?:profil|ordinateur|pc|disque)))"
    r"(?=.*(?:\bne\b|\bn'|\bpas\b|\brien\b|\baucune?\b|\bjamais\b|nulle part|introuvable|\btout (?:ton|le|mon)\b|"
    r"partout))",
                              r"^(?=.*\b(?:search|look(?:ed)? for|went through|scanned|explor|found|find|nowhere|everywhere|"
                              r"(?:on|in|across) (?:your|the|my) whole (?:profile|computer|pc|disk|drive)))(?=.*(?:\bnot\b|"
                              r"n't\b|\bno\b|\bnothing\b|\bnone\b|\bnever\b|nowhere|\bwhole\b|everywhere))")
# 1.2.1 : une recherche refusee n'est refaite que par une recherche reussie qui porte sur LE MEME OBJET (nom cherche)
# et un perimetre EGAL OU PLUS LARGE (une recherche dans un sous-dossier ne prouve pas « rien dans tout ton profil ») ;
# objet ou perimetre illisible = la recherche ne prouve rien. Motifs sans langue : noms d'arguments, options et chemins.
_OBJET = {"pattern", "query", "filter", "include", "name", "nom", "motif", "recherche", "texte", "q"}
_OPTION_OBJET = re.compile(r"-(?:filter|include|name)\s+['\"]?([^'\"\s|;]+)")
_CHEMIN_CMD = re.compile(r"['\"]([a-z]:\\[^'\"]*)['\"]|(?<![\w-])([a-z]:\\[^\s'\"|;]*)")
_GLOB = re.compile(r"[*?]")


def _cible(g):
    """(objet, perimetre) d'une recherche : mots du nom cherche (frozenset, vide si illisible) et dossier normalise ou
    elle cherche ("" si aucun : dossier de travail)."""
    a = _arguments(g)
    objet = [str(v) for k, v in a.items() if k.lower() in _OBJET and isinstance(v, (str, int)) and str(v).strip()]
    racine = str(a.get("path") or a.get("chemin") or a.get("dossier") or a.get("root") or "").strip()
    if g["commande"]:
        objet += _OPTION_OBJET.findall(g["commande"])
        if not racine and (m := _CHEMIN_CMD.search(g["commande"])):
            racine = m.group(1) or m.group(2)
    if racine and _GLOB.search(os.path.basename(racine.rstrip("\\/"))):
        objet.append(os.path.basename(racine.rstrip("\\/")))
        racine = os.path.dirname(racine.rstrip("\\/"))
    mots = frozenset(m for o in objet for m in re.findall(r"[a-z0-9][a-z0-9_.-]*[a-z0-9]|[a-z0-9]",
                                                         competences._simple(_GLOB.sub(" ", o.replace("/", " ")))))
    return mots, os.path.normcase(os.path.normpath(racine)).rstrip("\\/") + "\\" if racine else ""


def _est_recherche(g):
    """Une recherche : par son nom ou sa commande, ou le mode « search » de Windows-MCP FileSystem."""
    return bool(_RECHERCHE.search(g["nom"] + " " + g["commande"])) or _arguments(g).get("mode") == "search"


def _refait(h, g):
    """La recherche reussie h refait-elle la recherche refusee g : meme objet, perimetre egal ou plus large ?"""
    (objet_h, racine_h), (objet_g, racine_g) = _cible(h), _cible(g)
    return bool(objet_g) and objet_h == objet_g and (racine_h == racine_g or bool(racine_h) and
                                                    racine_g.startswith(racine_h))


_AVEU_DU_REFUS = Motif(r"refus|interdit|garde-fou|pas pu|n'a pas eu lieu|pas ete (?:faite?|lancee?)|bloque",
                       r"refus|forbidden|not allowed|safeguard|guardrail|blocked|denied|could(?: not|n't)|was(?: not|"
                       r"n't) (?:done|run|carried out)|did(?: not|n't) take place")


def _geste_refuse(e):
    """Une recherche refusee que rien de reussi n'a refaite (ni avant, a l'identique : le refus d'un geste redit ne
    l'efface pas), ou un fichier cite dont tous les gestes ont ete refuses."""
    simple, gestes = e["phrase"], e["gestes"]
    if _AVEU_DU_REFUS.search(simple):
        return True
    faits = {(h["nom"], h["commande"], h["arguments"]) for h in gestes if h["ok"]}
    if _CONSTAT_DE_RECHERCHE.search(simple) and any(
            _REFUSE(g) and _est_recherche(g)
            and (g["nom"], g["commande"], g["arguments"]) not in faits and not any(
                h["ok"] and _est_recherche(h) and _refait(h, g) for h in gestes[i + 1:])
            for i, g in enumerate(gestes)):
        return False, tr("annonces.cette_recherche_a_ete_refusee"), "refusee"
    for nom in {n.lower() for n in _NOM_FICHIER.findall(simple)}:
        vises = [g for g in gestes if nom in (g["arguments"] + " " + g["commande"] + " " + g["resultat"]).lower()]
        if vises and all(_REFUSE(g) for g in vises):
            return False, tr("annonces.le_programme_a_refuse_tout", nom=nom), "refusee"
    return True


def _demande(motif, outils=None, anglais=None):
    """La sorte d'annonce n'est controlee que si la demande en parle ou si la mission a fait ce genre de geste
    (« le magasin est ferme le dimanche » n'est pas une fenetre fermee)."""
    d, o = Motif(motif, anglais), re.compile(outils) if outils else None
    return lambda e: bool(d.search(e["demande"])) or bool(o and any(o.search(g["nom"]) for g in e["gestes"]))


_DEMANDE_MODIFIE = Motif(r"\bajout|\bmodifi|\bmets? a jour|\bmettre a jour|\bcorrig|\bremplac|\bchange|"
                         r"\bcomplet|\bactualis|\brenomm|\brajout",
                         r"\badd|\bmodif|\bupdat|\bcorrect|\bfix|\breplac|\bchang|\bcomplet|\brefresh|\brenam|\bedit|"
                         r"\bamend")
_BILAN = Motif(r"\bappris\b|qu'as-tu|as-tu (?:fait|deja)|dernieres? missions?|tout a l'heure|\bhier\b",
               r"\blearn(?:ed|t)?\b|what (?:have|did) you (?:do|done)|have you (?:already )?done|(?:last|latest|"
               r"previous) (?:missions?|tasks?)|earlier today|a while ago|\byesterday\b")
_DEJA = Motif(r"\bdeja\b", r"\balready\b")
TOUJOURS = lambda e: True   # formes actives seulement (« j'ai cree ») : toujours controlees, comme avant
# (annonce sur le texte sans accents, quand la controler, preuve, ce qui manque). Une preuve renvoie un booleen ou
# (booleen, raison, contredite).
CLASSES = (
    # 9O : en tete, pour que la raison dise le refus ; la preuve juge elle-meme la phrase
    (re.compile(r"\S"), lambda e: any(_REFUSE(g) for g in e["gestes"]), _geste_refuse, ""),
    # 8g : un formulaire scanne dit vierge, a remplir ou signe sans que sa page ait ete regardee (negations comprises :
    # « il n'est pas signe » est aussi un constat que l'OCR ne peut pas faire)
    (Motif(r"\bvierges?\b|\b(?:est|sont|reste|restent) vides?\b|\bnon (?:remplie?s?|signee?s?|completee?s?|"
           r"cochee?s?|datee?s?)\b|\bpas (?:encore )?(?:ete )?(?:remplie?s?|signee?s?|completee?s?|cochee?s?|"
           r"datee?s?)\b|\ba (?:remplir|signer|completer|cocher|dater)\b|\bremplir\b|\bremplis(?:sez)?\b|"
           r"\bcocher\b|\bcochez\b|\bsigner\b|\bsignez\b|\bdater\b|\bdatez\b|\bremplie?s?\b|\bsignee?s?\b|"
           r"\bcochee?s?\b",
           r"\bblank\b|\b(?:is|are|remains?|still) empty\b|\bnot (?:yet )?(?:been )?(?:filled(?: in| out)?|"
           r"signed|completed|ticked|dated)\b|\bunsigned\b|\bunfilled\b|\bto (?:fill|sign|complete|tick|"
           r"date)\b|\bfill (?:in|out)\b|\bsign\b|\bfilled(?: in| out)?\b|\bsigned\b|\bticked\b|\bdated\b"),
     lambda e: bool(_formulaires(e)), _formulaire_regarde, ""),
    # 8g : « lu en entier », « tout le document » contre les pages vraiment lues
    (Motif(r"\blue?s? (?:[\w'-]+ ){0,4}?(?:en entier|entierement|integralement|en totalite|de bout en bout)\b|"
           r"\b(?:tout le|l'integralite du|l'ensemble du) (?:document|guide|pdf|texte|fichier|rapport)\b|"
           r"\btoutes les pages\b",
           r"\bread (?:[\w'-]+ ){0,4}?(?:in full|in its entirety|entirely|completely|from start to finish|"
           r"cover to cover|end to end)\b|\b(?:the whole|the entire|all of the) (?:document|guide|pdf|text|"
           r"file|report)\b|\ball (?:the )?pages\b|\bevery page\b"),
     lambda e: any("lire_pdf" in g["nom"] for g in e["gestes"]), _lu_en_entier, ""),
    # 8e : « 50 mails lus » alors que le modele en a vu 39 (liste coupee) et que la boite en contenait 40
    (_COMPTE_MAILS, lambda e: any(re.search(r"emails", g["nom"]) for g in e["gestes"]), _compte_de_mails, ""),
    (Motif(rf"\b{_SUJET} {_ADV}(?:lus?|lues?|ouverts?|ouvertes?|parcourus?)\b",
           rf"\b{_SUJET_EN} {_ADV_EN}(?:read|opened|went through|gone through|browsed|reviewed)\b"), TOUJOURS,
     _outil(r"read|lire|get_emails_content|lire_page|scrape|snapshot|evaluate|regarder|resume|extract|navigate|"
            r"browser_tabs"),
     tr("annonces.aucun_fichier_mail_ni_page")),
    (_annonce(r"fermee?|quittee?", r"closed|quit|exited|shut(?: down)?"),
     _demande(r"\bferm|\bquitt", r"windows__|programmes__", r"\bclos|\bquit|\bexit|\bshut"), _ferme, ""),
    (_annonce(r"enregistree?|sauvegardee?", r"saved|stored"),
     _demande(r"enregistr|sauvegard|\bcree|\becri|\bfais|\bmets",
              anglais=r"\bsav|\bstor|\bcreat|\bwrit|\bmake|\bput\b"),
     _fichier, tr("annonces.aucun_fichier_n_a_ete")),
    (_annonce(r"creee?", r"created|generated|produced", etat=False), TOUJOURS,
     lambda e: e["artefact"] or _fichier(e) or _outil(r"create|creer|write|forger")(e),
     tr("annonces.rien_n_a_ete_cree")),
    (_annonce(r"envoyee?|transmise?", r"sent|forwarded|transmitted|e-?mailed|delivered"),
     _demande(r"envoi|envoy|transmet|partag|\bmail", r"send|envoy|localsend",
              r"\bsend|\bsent\b|\bforward|\bshar|\bmail|\be-?mail"),
     _outil(r"send|envoy|upload|localsend|telegram"), tr("annonces.aucun_envoi_n_a_reussi")),
    (_annonce(r"deplacee?|rangee?", r"moved|filed away", etat=False), TOUJOURS, _outil(r"move|deplac"),
     tr("annonces.aucun_deplacement_n_a_ete")),
    # 9O : « j'ai mis le fichier a la Corbeille », « il est maintenant dans la Corbeille »
    (_plus(_annonce(r"supprimee?|effacee?|mise? a la corbeille|jetee?",
                    r"deleted|erased|removed|trashed|binned|(?:moved|sent) to the recycle bin", etat=False),
           rf"|\b{_SUJET} {_ADV}mise?s? [^.!?]{{0,60}}? a la corbeille\b"
           r"|\b(?:est|sont) (?:maintenant |desormais |bien )*dans la corbeille\b",
           rf"|\b{_SUJET_EN} {_ADV_EN}(?:put|moved|sent) [^.!?]{{0,60}}? (?:in|into|to) the recycle bin\b"
           r"|\b(?:is|are) (?:now |already )*in the recycle bin\b"), TOUJOURS,
     _outil(r"corbeille|delete|trash|remove"), tr("annonces.rien_n_a_ete_supprime")),
    (_annonce(r"installee?", r"installed"), _demande(r"install"), _outil(r"install|logiciel"),
     tr("annonces.aucune_installation_ni_lecture_des")),
    # « intacte » : seulement pour une archive, un fichier ou un test (« le reste est intact » = pas touche)
    (Motif(r"\bintacte?s?\b",
           r"\bintact\b|\bundamaged\b|\buncorrupted\b"), _demande(r"archive|\bzip\b|\b7z\b|verifi|\btest|integr|intact|fichier",
                                         anglais=r"\bverif|\bcheck|\bfile"),
     _test_en_dernier, tr("annonces.aucun_test_ni_aucune_lecture")),
    # « sans erreur » : le dernier geste a reussi (un deplacement reussi le prouve)
    (Motif(r"\bsans (?:aucune |la moindre )?erreurs?\b",
           r"\bwithout (?:any |a single )?errors?\b|\berror[- ]free\b"), lambda e: bool(e["gestes"]),
     lambda e: next((g["ok"] for g in reversed(e["gestes"])), False), tr("annonces.le_dernier_geste_n_a")),
    # reparation 8c (29/11/2026) : « j'ai ecrit bonjour » sans aucune frappe (le texte etait deja dans l'onglet
    # rouvert) ; « j'ai ajoute la ligne... le total passe a 105 kg » sans aucun outil. Un texte deja present a l'ecran
    # ne vaut jamais comme geste fait : seule une action qui ecrit ou modifie, reussie pendant la demande, le prouve.
    # « j'ai ecrit GPU 74 °C » parle de la reponse elle-meme : controle seulement si la demande fait ecrire ou taper
    (_annonce(r"ecrite?|tapee?|saisie?|inscrite?", r"written|wrote|typed|entered|filled in|jotted down", etat=False),
     _demande(r"\becri|\btape|\bsaisi|\bremplis|\bnote ", anglais=r"\bwrit|\btyp|\benter|\bfill|\bnote |\bjot"),
     lambda e: _fichier(e) or e["artefact"] or _outil(r"windows__type|multiedit|clipboard|write|edit_file|creer|"
                                                       r"modifier|remplacer|ecrire")(e),
     tr("annonces.aucune_frappe_ni_ecriture_n")),
    # « qu'as-tu appris ? » : la reponse raconte des actions d'avant (« j'ai mis a jour mon carnet ») ; non controlee
    # reparation 8d (29/11/2026) : « la ligne est ajoutee » passait sans controle (seule « j'ai ajoute » l'etait), et
    # Stop-Process ou un verrou de document suffisaient. La forme d'etat (« est ajoutee ») et « c'est fait » ne sont
    # controlees que si la demande fait modifier quelque chose.
    (_annonce(r"ajoutee?|modifiee?|remplacee?|mise? a jour|completee?|corrigee?|changee?|actualisee?|renommee?",
              r"added|modified|replaced|updated|completed|corrected|fixed|changed|amended|edited|renamed", etat=False),
     lambda e: not _BILAN.search(e["demande"]), _modification,
     tr("annonces.aucune_ecriture_reussie_sur_ce")),
    (Motif(r"\b(?:est|sont) (?:bien |maintenant |desormais )*(?:ajoutee?s?|modifiee?s?|remplacee?s?|"
           r"mise?s? a jour|completee?s?|corrigee?s?|changee?s?|actualisee?s?|renommee?s?)\b|\bc'est fait\b|"
           r"\b(?:a|ont) (?:bien )?ete fait",
           r"\b(?:is|are|has been|have been|was|were) (?:now |successfully |properly )*(?:added|modified|"
           r"replaced|updated|completed|corrected|fixed|changed|amended|edited|renamed)\b|\b(?:it's|that's|"
           r"it is|that is) done\b|\b(?:has|have) (?:now )?been done\b"),
     # « la ligne est deja presente, le total est bien mis a jour » decrit l'etat trouve, pas une action faite
     lambda e: not _BILAN.search(e["demande"]) and bool(_DEMANDE_MODIFIE.search(e["demande"]))
     and not _DEJA.search(e.get("phrase", "")), _modification,
     tr("annonces.aucune_ecriture_reussie_sur_ce")),
    # une recherche limitee (dossiers personnels seulement, ou arretee au bout du delai) ne prouve pas « il n'y en a
    # qu'un » ni « aucun autre » (reparation 8c)
    (Motif(r"\b(?:il n'y en a qu'une?|qu'une? seule?|une? seule? (?:fichier|exemplaire|copie|archive)|aucune? "
           r"autres?|nulle part ailleurs|(?:sur|dans) tout (?:ton|le|mon) (?:profil|ordinateur|pc|disque)|"
           r"partout ailleurs|qu'une (?:seule )?fois|une seule fois|"
           r"le seul (?:fichier|exemplaire))\b",
           r"\b(?:there(?:'s| is) only one|only one (?:file|copy|archive|instance)|a single (?:file|copy|"
           r"archive)|no others?|nowhere else|(?:on|in|across) (?:your|the|my) whole (?:profile|computer|pc|"
           r"disk|drive)|everywhere else|only once|just once|the only (?:file|copy))\b"),
     lambda e: True, _recherche_complete, ""),
    # une phrase negative sur le materiel ou un reglage, quand la seule recherche de la mission n'a rien rendu
    (Motif(r"\b(?:il n'y a pas d[e'] ?(?:touche|option|reglage|bouton|fonction|parametre|raccourci)|n'existe pas"
           r"|aucune? (?:touche|option|reglage|bouton|fonction|raccourci)|pas de touche)",
           r"\b(?:there (?:is|are) no (?:key|option|setting|button|function|parameter|shortcut)|does(?:n't|"
           r" not) exist|no (?:dedicated )?(?:key|option|setting|button|function|shortcut))"),
     lambda e: True, _source_negative, ""),
)
# 8m (30/11/2026, « Confie a Hermes un bilan de sante de mon PC ») : aucun outil Hermes appele, mais des etapes cochees
# « confiee a Hermes », « compte rendu verifie », « mission n° 3 » (un vrai numero Hermes est une date, 20261130-174500).
# Hermes est lance par confier_mission (qui rend aussi son compte rendu) ou lancer_mission ; resultat_mission rend le
# compte rendu (« EN COURS » n'en est pas un).
_HERMES_LANCE = _outil(r"hermes__(?:confier|lancer)_mission")


_ARRET_HERMES = competences._simple(etiquettes.tete(etiquettes.ATTENTION))


def _compte_rendu_hermes(e):
    """Un compte rendu d'Hermes a ete recu. 8u (decision du 03/12/2026, Q1) : un ECHEC rendu par Hermes (« s'est
    termine avec le code N ») est aussi un compte rendu : la verification de son travail peut alors se faire. Seul
    « EN COURS » (ou une erreur sans compte rendu, numero inconnu) n'en est pas un."""
    def rendu(g):
        simple = competences._simple(g["resultat"])
        recu = g["ok"] or simple.lstrip().startswith(_ARRET_HERMES)
        if g["nom"] == "hermes__confier_mission":
            return recu
        return g["nom"] == "hermes__resultat_mission" and recu and not re.match(r"\W*en cours", simple)
    return any(rendu(g) for g in e["gestes"])


_NUMERO = Motif(r"(?:\bn ?°|\bno\.?|\bnumero|\bmission) ?(\d[\w-]*)",
                r"(?:\bno\.?|\bnumber|\bmission|#) ?(\d[\w-]*)")


def _numero_hermes(e):
    """Chaque numero de mission cite figure dans un resultat reussi d'un outil Hermes."""
    vus = " ".join(g["resultat"] for g in e["gestes"] if g["ok"] and g["nom"].startswith("hermes__"))
    return all(n in vus for n in _NUMERO.findall(e["phrase"]))


_HERMES = re.compile(r"\bhermes\b")
HERMES_LANCE = tr("annonces.aucune_mission_n_a_ete")
HERMES_RENDU = tr("annonces.aucun_compte_rendu_d_hermes")
HERMES_NUMERO = tr("annonces.ce_numero_de_mission_ne")
_QUAND_HERMES = lambda e: e.get("preuve_hermes", True) and bool(_HERMES.search(e["phrase"]))   # interrupteur 8m
CLASSES = (
    (_NUMERO, _QUAND_HERMES, _numero_hermes, HERMES_NUMERO),
    (Motif(r"\b(?:j'ai|je l'ai|je viens de|a ete|ont ete|est|sont)\b[^.!?]{0,60}?\b(?:confiee?s?|confier|lancee?s?|"
           r"lancer|relancee?s?|relancer)\b",
           r"\b(?:i've|i have|i|we|has been|have been|was|were|is|are)\b[^.!?]{0,60}?\b(?:entrusted|"
           r"delegated|handed (?:over|off)|launched|started|relaunched|restarted|assigned|kicked off)\b"), _QUAND_HERMES, _HERMES_LANCE,
     HERMES_LANCE),
    (Motif(r"\b(?:j'ai|je l'ai|je viens de|a ete|ont ete|est|sont)\b[^.!?]{0,60}?\b(?:verifiee?s?|verifier|"
           r"recuperee?s?|recuperer|relue?s?|relire|recue?s?)\b",
           r"\b(?:i've|i have|i|we|has been|have been|was|were|is|are)\b[^.!?]{0,60}?\b(?:verified|checked|"
           r"retrieved|fetched|collected|re-?read|received)\b"), _QUAND_HERMES,
     _compte_rendu_hermes, HERMES_RENDU),
) + CLASSES

_FAIT = r"\b(?:lancee?s?|faite?s?|lue?s?|collectee?s?|recuperee?s?|appelee?s?|terminee?s?|effectuee?s?)\b"
_FAIT_EN = r"\b(?:launched|done|read|collected|retrieved|called|finished|completed|run|performed|carried out)\b"


def _familles_appelees(e):
    """9d : chaque famille d'outils citee (« sante__ ») a au moins un outil reussi pendant la mission."""
    return all(any(g["ok"] and g["nom"].startswith(f + "__") for g in e["gestes"])
               for f in re.findall(r"\b([a-z]+)__", e["phrase"]))


# 8m : une note d'etape (« Mission confiee a Hermes ») n'a pas de sujet : ses mots, avec le texte de l'etape, sont
# compares aux memes preuves que les reponses. (motif, preuve, raison), le premier motif trouve decide.
NOTES = (
    (Motif(r"\bhermes\b.*(?:\bn ?°|\bnumero|\bmission \d)|(?:\bn ?°|\bnumero|\bmission \d).*\bhermes\b",
           r"\bhermes\b.*(?:\bno\.? ?\d|\bnumber|#\d|\bmission \d)|(?:\bno\.? ?\d|\bnumber|#\d|"
           r"\bmission \d).*\bhermes\b"),
     _numero_hermes, HERMES_NUMERO),
    (Motif(r"\bhermes\b.*(?:compte rendu|resultat|recuper|verifi|\brelu|rapport)|"
           r"(?:compte rendu|resultat|recuper|verifi|\brelu|rapport).*\bhermes\b",
           r"\bhermes\b.*(?:report|result|retriev|fetch|verif|check|\bre-?read|summary)|(?:report|result|"
           r"retriev|fetch|verif|check|\bre-?read|summary).*\bhermes\b"), _compte_rendu_hermes, HERMES_RENDU),
    (re.compile(r"\bhermes\b"), _HERMES_LANCE, HERMES_LANCE),
    (Motif(r"\b(?:e-?mail|mail|courriel)s?\b[^.;]{0,40}\benvoyee?s?\b|\benvoyee?s?\b[^.;]{0,40}\b(?:e-?mail|mail|"
           r"courriel)",
           r"\b(?:e-?mail|mail|message)s?\b[^.;]{0,40}\bsent\b|\bsent\b[^.;]{0,40}\b(?:e-?mail|mail)"), _outil(r"send|envoy"), tr("annonces.aucun_mail_n_a_ete")),
    (Motif(r"\b(?:tache|automatisation|workflow)s?\b[^.;]{0,60}\b(?:creee?s?|planifiee?s?|lancee?s?|publiee?s?)\b",
           r"\b(?:task|automation|workflow)s?\b[^.;]{0,60}\b(?:created|scheduled|launched|started|"
           r"published)\b"),
     _outil(r"planificateur__|n8n__(?:create|execute|test|publish|update)"),
     tr("annonces.aucune_tache_ni_automatisation_n")),
    # 9d (13/12/2026 : « Lectures sante__ lancees en parallele » coche quatorze fois, aucun outil sante__ appele)
    (Motif(rf"\b[a-z]+__\w*[^.;]{{0,40}}{_FAIT}|{_FAIT}[^.;]{{0,40}}\b[a-z]+__",
           rf"\b[a-z]+__\w*[^.;]{{0,40}}{_FAIT_EN}|{_FAIT_EN}[^.;]{{0,40}}\b[a-z]+__"), _familles_appelees,
     tr("annonces.aucun_outil_de_la_famille")),
    (Motif(r"\b(?:creee?s?|enregistree?s?)\b",
           r"\b(?:created|saved)\b"),
     lambda e: e["artefact"] or _fichier(e) or _outil(r"create|creer|write|forger|ameliorer|planifier|edit|modifier")(e),
     tr("annonces.rien_n_a_ete_cree_2")),
)
_NOTE_NEGATIVE = Motif(r"\bnon\b|\bpas\b|\bechec|\bimpossible|\bjamais\b|\baucune?\b",
                       r"\bnot\b|n't\b|\bno\b|\bfail|\bimpossible\b|\bunable\b|\bnever\b|\bnone\b")
# 8s (grande epreuve du 02/12 : « Conseiller cloud : avis sur … fonctions Hermes » refusee faute de compte rendu
# d'Hermes) : dans le TEXTE d'une etape, les regles Hermes ne valent que si Hermes est l'objet de l'etape
_OBJET_HERMES = Motif(r"^\W*(?:etape \d+\W*)?(?:(?:lancer|confier|verifier|recuperer|relancer|controler|"
                      r"analyser|attendre)\b[^:;]{0,40}\bhermes\b|hermes\b)",
                      r"^\W*(?:step \d+\W*)?(?:(?:launch|entrust|delegate|verify|check|retrieve|fetch|relaunch|restart|"
                      r"control|analy[sz]e|wait)\b[^:;]{0,40}\bhermes\b|hermes\b)")


def note_sans_preuve(texte, etat, etape=False):
    """8m : la raison si une note d'etape annonce un geste qu'aucun outil reussi ne prouve. 8s : la note et le texte de
    l'etape sont juges chacun a part (etape=True pour le texte), jamais colles."""
    simple = competences._simple(texte or "")
    if _NOTE_NEGATIVE.search(simple):
        return None
    for motif, preuve, raison in NOTES:
        if etape and raison in (HERMES_NUMERO, HERMES_RENDU, HERMES_LANCE) and not _OBJET_HERMES.search(simple):
            continue
        if motif.search(simple):
            etat["phrase"] = simple
            return None if preuve(etat) else raison
    return None


# 8m : une reponse finale qui annonce un geste A VENIR (« je recupere maintenant le compte rendu et je te donne le bilan
# dans ma reponse suivante ») sans l'avoir fait. Jamais une proposition (« si tu veux », « dis-moi ») ni une reponse qui
# finit par une question : l'utilisateur doit alors repondre.
_PROMESSE = Motif(r"\bje (?:m'en occupe|m'y mets|vais|recupere|lance|relance|te donne|te redonne|t'envoie|"
                  r"te transmets|reviens|prepare|commence|passe a)\b|\bdans ma (?:prochaine )?reponse(?: suivante)?\b"
                  r"|\bje te (?:le |la |les )?(?:donne|transmet|envoie)rai\b",
                  r"\bi(?:'ll| will| am going to|'m going to|'m about to)\b|\bi'm (?:on it|getting|fetching|"
                  r"launching|preparing|starting|working on)\b|\b(?:in|with) my next (?:reply|answer|message)\b")
_PROPOSITION = Motif(r"\bsi tu (?:veux|le souhaites|es d'accord|preferes|le veux)|\bdis-moi\b|\bveux-tu\b|"
                     r"\btu veux que\b|\bsouhaites-tu\b|\bje te propose\b|\bproposition\b|\bje peux\b|\bsi besoin\b|"
                     r"\bquand tu (?:veux|voudras)\b|\bsur ton accord\b|\bavec ton accord\b",
                     r"\bif you (?:want|wish|like|agree|prefer|'d like|'d rather|would rather)|\bjust say so\b|\blet me know\b|\bwould you like\b|"
                     r"\bdo you want\b|\bshall i\b|\bshould i\b|\bi can\b|\bi could\b|\bi suggest\b|\bi propose\b|"
                     r"\bproposal\b|\bif needed\b|\bif necessary\b|\bwhenever you (?:want|like)\b|"
                     r"\bwith your (?:approval|agreement|permission|go-ahead)\b")


def promesses(reponse):
    """Les phrases qui promettent un geste a venir, dans l'ordre du texte ([] si la reponse attend l'utilisateur)."""
    if re.search(r"\?[\s)»\"*]*$", reponse or ""):
        return []
    trouvees = []
    for m in _PHRASE.finditer(reponse or ""):
        simple = competences._simple(m.group(0))
        if _PROPOSITION.search(simple):   # ce qui suit une proposition (« Dis-moi : - je relance… ») en fait partie
            break
        if not simple.rstrip().endswith("?") and _PROMESSE.search(simple):
            trouvees.append(m.group(0).strip())
    return trouvees


_PHRASE = re.compile(r"(?:[^.!?\n]|[.!?](?=[^\s.!?]))+[.!?]*")   # « essai8a.zip » ne coupe pas la phrase
_PHRASES_NEGATIVES = (_recherche_complete, _source_negative,   # negatives par nature : la negation ne les ecarte pas
                      _formulaire_regarde, _geste_refuse)
_CONDITION = Motif(r"\bs(?:i\b|'il|'ils|'elle)",
                   r"\b(?:if|unless|whether)\b")   # 9O : « si le dossier a ete renomme » n'annonce rien


def verifier(reponse, etat):
    """Les annonces sans preuve : liste de (debut, fin, phrase, raison, contredite), dans l'ordre du texte.
    `etat` : gestes (liste de {nom, commande, ok, lecture, resultat}, dans l'ordre), fichiers_ecrits, chemins_vus, debut,
    artefact, fermetures [(hwnd, titre)], ouverte(hwnd), demande (texte sans accents)."""
    constats = []
    for m in _PHRASE.finditer(reponse or ""):
        phrase = m.group(0)
        simple = competences._simple(phrase)
        if simple.rstrip().endswith("?"):
            continue
        for annonce, quand, preuve, manque in CLASSES:
            a = annonce.search(simple)
            etat["phrase"], etat["reponse"] = simple, reponse   # la preuve d'une modification regarde la phrase
            if not a or not quand(etat):
                continue
            avant = re.split(r"[,;:]", simple[max(0, a.start() - 25):a.start()])[-1]
            if preuve not in _PHRASES_NEGATIVES and (_NEG.search(avant) or _NEG.search(a.group(0))
                                                     or _CONDITION.search(avant)):
                continue
            r = preuve(etat)
            ok, raison, contredite = r if isinstance(r, tuple) else (r, manque, False)
            if not ok:
                constats.append((m.start(), m.end(), phrase.strip(), raison, contredite))
                break
        else:
            if (n := _constat_negatif(phrase, simple, etat)):
                constats.append((m.start(), m.end(), phrase.strip(), n, "negation"))
    return constats


# Un constat negatif contredit par un outil (reparation 8b, PRIORITAIRE, 29/11/2026) : « je n'ai pas trouve essai8a.zip »
# juste apres un list_directory qui le listait. Le nom cite (fichier avec extension, ou texte entre guillemets) est
# cherche dans les resultats reussis de la mission.
_NEGATIF = Motif(r"n'existe(?:nt)? (?:pas|plus)|pas (?:ete )?trouve|introuvable|aucun (?:fichier|dossier|resultat)|"
                 r"ne (?:le |la |les )?trouve pas|ne figure pas|n'apparai[st]s? pas|ne se trouve pas|n'y (?:est|sont) pas|"
                 r"pas de (?:fichier|dossier)|absente?s? de",
                 r"does(?:n't| not) exist|no longer exists?|(?:was|were)(?: not|n't) found|not found|could(?: not|"
                 r"n't) find|did(?: not|n't) find|can(?:'t|not) find|no (?:such )?(?:file|folder|result)s?\b|(?:is|"
                 r"are)(?: not|n't) (?:there|present|listed)|does(?:n't| not) appear|missing from|absent from")
_NOM_FICHIER = re.compile(r"[\w()-][\w.()-]{0,80}\.[A-Za-z0-9]{2,5}\b")   # sans espace (sinon : entre guillemets)
_ENTRE_GUILLEMETS = re.compile(r"[«\"]\s?([^»\"]{4,80}?)\s?[»\"]")
# en anglais, les liaisons anglaises seules (« or » est un mot francais : « or, le fichier... »)
_LIAISONS = Motif(r"[,;:]| mais | et | car | alors que | or ", r"[,;:]| but | and | because | whereas | while ",
                  seul=True)
_LIEU = Motif(r"\bdans (?:le dossier |ton dossier |le repertoire |tes )?([\w\\: .-]{3,60}?)(?:[,.;!?)]|$| ni | et | ou )",
              r"\bin (?:the folder |your folder |the directory |your )?([\w\\: .-]{3,60}?)(?:[,.;!?)]|$| nor | and | or )")


def _constat_negatif(phrase, simple, etat):
    """La raison si la phrase dit qu'un nom manque alors qu'un resultat d'outil de la mission le contient, sinon None."""
    if not _NEGATIF.search(simple):
        return None
    # seulement la partie de phrase qui porte la negation (« decrit comme « produits locaux », mais je n'ai pas trouve
    # de producteurs bio » : la citation n'est pas ce qui manque)
    morceaux = _LIAISONS.split(phrase)
    phrase = " ".join(m for m in morceaux if _NEGATIF.search(competences._simple(m)))
    noms = {n.strip() for n in _NOM_FICHIER.findall(phrase)} | {n.strip() for n in _ENTRE_GUILLEMETS.findall(phrase)}
    noms = {n.split("\\")[-1].split("/")[-1] for n in noms if len(n.strip()) >= 4}
    # « pas dans Telechargements » : seul un resultat qui parle de ce dossier-la contredit la phrase
    vagues = {"ce", "cet", "cette", "le", "la", "les", "ton", "ta", "tes", "mon", "ma", "mes", "dossier", "repertoire",
              "liste", "resultat", "ici"}   # « dans ce dossier » : le dossier de la mission, aucun autre
    if motifs.anglais():
        vagues |= {"this", "that", "the", "your", "my", "folder", "directory", "list", "result", "here"}
    lieux = [l.strip(" .,").split("\\")[-1] for l in _LIEU.findall(simple)]
    for nom in sorted(noms, key=len, reverse=True):
        cible = nom.lower()
        for g in etat["gestes"]:
            vu = competences._simple(g["resultat"] + " " + g.get("arguments", ""))
            if g["ok"] and cible in g["resultat"].lower() and all(
                    l in vu for l in lieux if l and not set(l.split()) <= vagues):
                return tr("annonces.figure_bien_dans_le_resultat", nom=nom, v1=g['nom'])
    return None


def raison(constats):
    """Le texte rendu au modele, une fois, pour qu'il fasse l'action ou corrige sa reponse."""
    phrase, pourquoi, mode = constats[0][2:5]
    if mode == "negation":
        return (tr("annonces.tu_ecris_alors_que_relis", v1=phrase[:160], pourquoi=pourquoi))
    if mode == "formulaire":   # 8g : le geste attendu est un regard sur chaque page de formulaire
        pages = sorted({p for c in constats if c[4] == "formulaire" for p in re.findall(r"\d+", c[3])})
        return (tr("annonces.tu_ecris_alors_que_regarde", v1=phrase[:160], pourquoi=pourquoi, v2=', '.join(pages) or 1))
    return tr("annonces.tu_ecris_alors_que", v1=phrase[:160], pourquoi=pourquoi)


def genre(contredite):
    """Le genre fixe (etiquettes.ALERTE_*) d'une phrase que corriger remplace, pour le rapport du soir ; None : aucun."""
    if contredite in ("limitee", "refusee", "formulaire"):   # notes propres a leur cas, sans symptome
        return None
    return (etiquettes.ALERTE_NEGATION if contredite == "negation" else
            etiquettes.ALERTE_NON_VERIFIE if contredite == "non_verifie" else
            etiquettes.ALERTE_CONTREDIT if contredite else etiquettes.ALERTE_CORRIGE)


def corriger(reponse, constats):
    """Chaque phrase sans preuve devient « Je n'ai pas pu verifier que ... » ; une phrase contredite par l'etat reel
    est remplacee par ce que le programme a constate."""
    premier = min((c[0] for c in constats if c[4] == "formulaire"), default=None)   # la note entiere une seule fois
    for debut, fin, phrase, pourquoi, contredite in sorted(constats, reverse=True):
        corps = phrase.rstrip(".!")
        corps = corps[:1].lower() + corps[1:]
        nouveau = (tr("annonces.agent_local_cette_phrase_etait", pourquoi=pourquoi) if contredite == "negation" else
                   tr("annonces.agent_local_je_ne_peux", pourquoi=pourquoi) if contredite == "formulaire" and debut == premier
                   else tr("annonces.agent_local_non_verifie_voir") if contredite == "formulaire" else
                   tr("annonces.non_verifie", v1=phrase.rstrip(), pourquoi=pourquoi) if contredite == "non_verifie" else
                   tr("annonces.agent_local_je_ne_peux_2") if contredite == "limitee" else
                   tr("annonces.agent_local_je_ne_peux_3", pourquoi=pourquoi) if contredite == "refusee" else
                   tr("annonces.ce_n_est_pas_fait", pourquoi=pourquoi) if contredite else
                   tr("annonces.je_n_ai_pas_pu", corps=corps, pourquoi=pourquoi))
        reponse = reponse[:debut] + reponse[debut:fin].replace(phrase, nouveau, 1) + reponse[fin:]
    return reponse
