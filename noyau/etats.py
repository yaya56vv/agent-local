"""L'etat d'un geste, fixe par le PROGRAMME, jamais par le modele (8p puis 8q, decisions de l'utilisateur du 01/12/2026).

Chaque geste a un etat et un seul :
- « reussi » : l'ordinateur en donne la preuve (code de sortie 0, reponse du service, fichier ecrit...) ;
- « echoue » : erreur, refus, code non nul d'une commande qui modifie, echec dit par le service, preuve contraire ;
- « a_confirmer » : le geste est parti, aucun recu n'est revenu (delai depasse, Stop, plantage, service muet).
Un geste a confirmer n'est jamais presente comme fait, ni refait sans l'accord de l'utilisateur ; le programme cherche d'abord
sa preuve (confirmer) et le passe en reussi ou echoue s'il la trouve.

Une seule table de lecture (CAUSES, puis juger par famille, serveurs inchanges) ; une seule marque `etat` posee a un
seul endroit (agent._retour_outil), gardee dans le carnet, retiree avant l'envoi au modele. Tout le noyau lit rate() ou
faute(). Le texte vu par le modele est produit d'apres l'etat : « ERREUR (…) : » ou « À CONFIRMER : ».
"""
import asyncio
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
import etiquettes

# premiers mots d'un resultat qui n'a pas abouti, et leur cause : la seule liste du noyau
# (etiquettes.py : les etiquettes ne se traduisent jamais, seul le texte qui les suit)
A_CONFIRMER = etiquettes.A_CONFIRMER
CAUSES = ((etiquettes.ERREUR, "erreur"), (etiquettes.REFUS, "refus"), (etiquettes.EN_ATTENTE, "attente"),
          (etiquettes.ETAPE_ATTENDUE, "etape"), (etiquettes.NON_LANCEE, "non_lance"), (etiquettes.DEJA_FAIT, "non_lance"),
          (A_CONFIRMER, "a_confirmer"))
# le geste est parti et a rate (reparation ciblee, mission ratee, pieges, journal) ; les autres causes : rien n'est
# parti (attente, etape, non lance) ou rien n'est sur (a confirmer) : ce n'est pas une panne (decision de l'utilisateur du
# 27/11/2026 : la reparation ne regarde que ERREUR et REFUS)
FAUTES = ("erreur", "refus")
_TERMINAL = re.compile(r"\s*" + re.escape(etiquettes.tete(etiquettes.SORTIE)) + r"(-?\d+)")
_WINDOWS = re.compile(r"\nStatus Code: ([^\n]+?)\s*\Z")
_REDIT = re.compile(re.escape(f"{etiquettes.ERREUR} ({etiquettes.CODE_DE_SORTIE} ") + r"([^)]+)\)")
_DELAI = re.compile(re.escape(etiquettes.tete(etiquettes.ERREUR) + etiquettes.DELAI_DEPASSE))
# echecs dits par nos serveurs ou par ceux des autres, sans le mot ERREUR (8q : ils passaient pour reussis)
_ECHECS = (
    (re.compile(r"hermes__"), re.compile("|".join(map(re.escape, (
        etiquettes.ECHEC, etiquettes.INTERNET_COUPE, etiquettes.TEMPS_ECOULE, etiquettes.tete(etiquettes.ATTENTION))))),
     "Hermès : échec"),
    (re.compile(r"logiciels__"), re.compile(re.escape(etiquettes.ECHEC) + "|" + re.escape(etiquettes.MAJ_ECHOUEE)),
     "winget : échec"),
    (re.compile(r"planificateur__"), re.compile(re.escape(etiquettes.AUCUNE_TACHE)), "planificateur"),
    (re.compile(r"windows__"), re.compile(r"(Failed|Error|Invalid)\b"), "Windows-MCP"),
    (re.compile(r"windows__App$"), re.compile(r".+ not found in start menu\.$"), "programme introuvable"),
    (re.compile(r"windows__App$"), re.compile(r"No "), "Windows-MCP : la fenêtre n'est pas passée devant"),
    (re.compile(r"navigateur__"), re.compile(r"(### Error|Error:)"), "navigateur"),
)
_WINGET_COUPE = re.compile(re.escape(etiquettes.WINGET_COUPE))


def code_de_sortie(texte):
    """Le code d'une commande : en tete pour le terminal, a la fin pour Windows-MCP (« timed out » compris), ou None."""
    t = str(texte or "")
    m = _TERMINAL.match(t) or _WINDOWS.search(t) or _REDIT.match(t.lstrip())
    return m.group(1).strip() if m else None


def a_confirmer(raison, texte):
    """Le texte vu par le modele pour un geste parti sans recu : il ne doit ni le dire fait, ni le refaire."""
    return (f"{A_CONFIRMER} : {raison} ; ce geste a peut-être été fait. Ne le présente jamais comme fait. Ne le refais "
            "pas de toi-même : le programme cherche sa preuve, et le refaire demande l'accord de l'utilisateur. Dis-lui ce qui "
            f"est à vérifier.\n{texte}")


def _n8n(texte):
    """Statut d'un lancement ou d'un test n8n (execute_workflow, test_workflow) : (numero, statut) ou (None, None)."""
    try:
        d = json.loads(texte)
    except (TypeError, ValueError):
        return None, None
    return (str(d.get("executionId") or "") or None, str(d.get("status") or "")) if isinstance(d, dict) else (None, None)


def execution(texte):
    """Le numero d'une execution n8n dans un resultat, apres les lignes ajoutees par le programme (« À CONFIRMER… »,
    « ERREUR (n8n…) ») ; None s'il n'y en a pas (jamais devine)."""
    return next((n for l in reversed(str(texte or "").splitlines()) if (n := _n8n(l.strip())[0])), None)


def reference(cle, texte):
    """9J : ce qui est garde d'un geste a confirmer pour chercher sa preuve plus tard, et rien d'autre : le numero
    d'une execution n8n ; "" pour les autres (leur preuve se cherche par leurs arguments)."""
    numero = execution(texte) if cle == "n8n__execute_workflow" else None
    return json.dumps({"executionId": numero}) if numero else ""


def juger(cle, texte, modifie):
    """Le texte d'un resultat d'apres son etat, pour le modele et pour tout le noyau (8p : commandes ; 8q : toutes les
    familles). Inchange si l'outil a reussi, ou si son texte dit deja son etat."""
    t = str(texte or "")
    debut = t.lstrip()
    if modifie and _DELAI.match(debut):   # 8q, decision 6 : il a pu agir avant d'etre arrete
        return a_confirmer("le délai est dépassé et aucun reçu n'est revenu", t)
    if cause(t):
        return t
    code = code_de_sortie(t)
    if modifie and code == "timed out":
        return a_confirmer("la commande a dépassé son délai, elle a pu agir en partie", t)
    if modifie and code not in (None, "0"):
        return (etiquettes.tete(etiquettes.ERREUR, f"{etiquettes.CODE_DE_SORTIE} {code}") + f"la commande n'a pas abouti ; rien ne prouve qu'elle a fait son "
                f"effet. Ne dis pas que c'est fait.\n{t}")
    if cle.startswith("logiciels__") and _WINGET_COUPE.search(t):
        return a_confirmer("winget n'a pas terminé dans son délai", t)
    if cle in ("n8n__execute_workflow", "n8n__test_workflow") and modifie:
        numero, statut = _n8n(debut)
        if statut in ("error", "crashed", "canceled"):
            return etiquettes.tete(etiquettes.ERREUR, f"n8n : exécution {numero} en « {statut} »") + f"le workflow n'a pas abouti.\n{t}"
        # 8x (veille du 06/12 : quatre tests « error » notes reussis) : un test rend sa fin dans sa reponse ; seul son
        # echec change d'etat, la fin inconnue (a confirmer) ne vaut que pour un lancement
        if cle == "n8n__execute_workflow" and (not numero or statut not in ("success",)):
            return a_confirmer(f"l'exécution n8n {numero or 'sans numéro'} est « {statut or 'inconnue'} », sa fin "
                               "n'est pas connue", t)
    for outil, motif, nom in _ECHECS:
        if outil.match(cle) and motif.match(debut):
            return etiquettes.tete(etiquettes.ERREUR, f"{nom}") + f"ce geste n'a pas abouti. Ne dis pas que c'est fait.\n{t}"
    return t


def cause(x):
    """None si le geste a abouti ; sinon sa cause (erreur, refus, attente, etape, non_lance, ou celle d'un geste a
    confirmer). x : un message du fil (sa marque, ou a defaut son texte) ou un texte de resultat."""
    if isinstance(x, dict):
        e = x.get("etat")
        if isinstance(e, dict):
            return None if e.get("etat") == "reussi" else e.get("cause") or (
                "a_confirmer" if e.get("etat") == "a_confirmer" else "erreur")
        x = x.get("content")
    debut = str(x or "").lstrip()
    # Anciens fils de la 9K. Ne pas apprendre la suspension comme un échec d'outil.
    if debut.startswith((etiquettes.tete(etiquettes.REFUS) + "action non lancée, attente d’une reprise sûre.",
                         etiquettes.tete(etiquettes.REFUS) + "action non lancée, reprise du bureau.")):
        return "non_lance"
    return next((c for prefixe, c in CAUSES if debut.startswith(prefixe)), None)


def etat(x):
    """« reussi », « echoue » ou « a_confirmer »."""
    if isinstance(x, dict) and isinstance(x.get("etat"), dict):
        return x["etat"].get("etat") or "echoue"
    c = cause(x)
    return "reussi" if c is None else "a_confirmer" if c == "a_confirmer" else "echoue"


def rate(x):
    """Le geste n'est pas prouve fait, quelle qu'en soit la raison (a confirmer compris)."""
    return cause(x) is not None


def faute(x):
    """Le geste est parti et a rate : une erreur ou un refus (ni une attente, ni une etape, ni un geste a confirmer)."""
    return cause(x) in FAUTES


def marque(texte, preuve=None):
    """La marque d'un message de resultat, calculee une fois, a sa naissance (agent._retour_outil)."""
    c, code, e = cause(texte), code_de_sortie(texte), etat(texte)
    return {"etat": e, **({"cause": c} if c else {}), **({"code": code} if code else {}),
            **({"preuve": preuve} if preuve else {})}


def compter(fil, tardifs=None):
    """{reussi, echoue, a_confirmer} des resultats d'outils d'un morceau de fil (bilan de mission, « tu en es ou ») :
    les tentatives. 9J : tardifs, l'etat d'un appel prouve apres coup (son numero -> etat), qui l'emporte sur la marque
    posee a sa naissance (jamais reecrite)."""
    n = {"reussi": 0, "echoue": 0, "a_confirmer": 0}
    for m in fil:
        if m.get("role") == "tool":
            e = (tardifs or {}).get(m.get("tool_call_id")) or etat(m)
            n[e] = n.get(e, 0) + 1
    return n


def en_mots(n):
    """« 3 faits, 1 raté, 1 à vérifier » (ce que voit l'utilisateur)."""
    return ", ".join(f"{v} {mot}{'s' if v > 1 and mot != 'à vérifier' else ''}"
                     for v, mot in ((n.get("reussi", 0), "fait"), (n.get("echoue", 0), "raté"),
                                    (n.get("a_confirmer", 0), "à vérifier")) if v) or "aucun geste"


# --- La recherche d'une preuve, sans le modele et sans rien refaire (une seule lecture par famille) ------------------

# 9G (essai reel du 16/12/2026) : le serveur de mail encode lui-meme les accents (UTF-7 d'IMAP) ; un nom deja encode
# (« envoy&AOk-s ») l'etait deux fois et aucune boite n'etait trouvee. Chaque fournisseur essaie d'abord la sienne : une
# boite absente coute 12 s chez Yahoo
_ENVOYES = {"gmail": ("[Gmail]/Messages envoyés", "[Gmail]/Sent Mail"), "yahoo": ("Sent", "Envoyés")}


def cible(arguments):
    """Ce que vise un geste, sans son contenu (ligne geste__depart du journal, decision 8 de l'utilisateur) : destinataires,
    workflow, logiciel, tache, fichiers ; jamais le texte d'un mail, d'une mission ou d'une commande."""
    a = arguments if isinstance(arguments, dict) else {}
    for champ in ("recipients", "workflowId", "identifiant", "id_tache", "titre", "action", "numero"):
        if a.get(champ):
            return a[champ] if isinstance(a[champ], (list, int)) else str(a[champ])[:120]
    from filet import chemins   # les fichiers nommes par la commande ou l'outil
    return list(chemins(a))[:3]


def _utc(t):
    return datetime.fromtimestamp(t, timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


async def confirmer(pupitre, cle, arguments, texte, depuis):
    """La preuve d'un geste a confirmer, cherchee par une LECTURE (aucun garde-fou touche, rien de montre au modele) :
    ("reussi" | "echoue", phrase) si elle est trouvee, sinon None (le geste reste a confirmer, l'utilisateur decide).
    depuis : l'heure (time.time) ou le geste est parti."""
    a = arguments if isinstance(arguments, dict) else {}
    famille = cle.split("__")[0]
    try:
        if cle == "programmes__lancer_programme" or (cle == "windows__App" and
                str(a.get("mode") or "launch").lower() in ("launch", "launch_executable")):
            import ecran
            preuve = await asyncio.to_thread(ecran.preuve_lancement, a, texte, depuis)
            return ("reussi", preuve) if preuve else None
        if cle.endswith("__send_email") and famille in ("gmail", "yahoo"):
            # 9J (lecture du code du serveur fige, Q4 de l'utilisateur) : la liste des Envoyes donne To et Cc ensemble dans
            # « recipients », jamais les copies cachees
            sujet, a_qui = str(a.get("subject") or ""), _adresses(a.get("recipients"), a.get("cc"))
            for boite in _ENVOYES[famille]:
                # 9H (Q4) : une minute avant le depart, pas cinq (un autre mail parti juste avant ne prouve rien)
                lu = await pupitre.appeler(f"{famille}__list_emails_metadata", {
                    "account_name": a.get("account_name"), "mailbox": boite, "page_size": 10,
                    "since": _utc(depuis - 60), **({"subject": sujet[:80]} if sujet else {})})
                if cause(lu):
                    continue   # cette boite n'existe pas chez ce fournisseur
                # 9G (essai reel du 16/12/2026) : la reponse recopie l'objet cherche, meme sans aucun mail : seule la
                # liste des mails rendus compte (objet et destinataires du mail lui-meme)
                if not sujet or not (trouves := _mails_trouves(lu, sujet, a_qui)):
                    return None   # boite lue, mail absent : peut-etre encore en route, l'utilisateur decide
                verdicts = {await _pieces_du_mail(pupitre, famille, a, boite, e, sujet) for e in trouves}
                if len(verdicts) != 1 or None in verdicts:
                    return None   # detail illisible, ou deux candidats qui ne disent pas la meme chose : le doute
                verdict = verdicts.pop()
                if verdict[0] == "reussi" and a.get("bcc"):   # une copie cachee ne se voit jamais dans les Envoyes
                    return None
                return verdict
        if cle == "n8n__execute_workflow":
            if (numero := execution(texte)):
                lu = await pupitre.appeler("n8n__get_execution", {"workflowId": a.get("workflowId"),
                                                                  "executionId": numero})
                statut = str(((json.loads(lu) if not cause(lu) else {}).get("execution") or {}).get("status") or "")
                if statut == "success":
                    return "reussi", f"l'exécution n8n {numero} a fini en « success »"
                if statut in ("error", "crashed", "canceled"):
                    return "echoue", f"l'exécution n8n {numero} a fini en « {statut} »"
            return None
        if famille == "logiciels" and a.get("identifiant") and "installer" in cle:
            lu = await pupitre.appeler("logiciels__logiciels_installes", {"filtre": str(a["identifiant"]).split(".")[-1]})
            present = str(a["identifiant"]).lower() in lu.lower()
            if cle.endswith("desinstaller_logiciel"):
                return ("reussi", "le logiciel n'est plus dans la liste des logiciels installés") if not present else \
                    ("echoue", "le logiciel est toujours installé")
            return ("reussi", "le logiciel est dans la liste des logiciels installés") if present else None
        if cle in RELUS:   # 9G : le contenu relu par la lecture de son serveur ; jamais la seule date du fichier
            return await RELUS[cle](pupitre, a, str(texte or ""))
        if cle == "windows__Type":   # 9H : apres coup, sans le texte d'avant la frappe, la fenetre ne prouve rien
            return None
        from filet import chemins
        for c in list(chemins(a))[:3]:   # fichiers vises : ecrits depuis le depart du geste
            if os.path.isfile(c) and os.path.getmtime(c) >= depuis - 1:
                quand = datetime.fromtimestamp(os.path.getmtime(c))
                return "reussi", f"le fichier {os.path.basename(c)} a été écrit à {quand:%H h %M}"
    except Exception:
        return None   # une lecture ratee ne decide rien
    return None


# --- 9G (reponses de l'utilisateur du 16/12/2026 : Q1, Q3 et Q4 oui) : la preuve par le contenu, cherchee par le programme ---
# Chaque preuve est une LECTURE deja permise (le serveur qui a ecrit relit), sans tour de modele ni accord. Elle rend
# ("reussi" | "echoue", phrase courte) ou None (rien de lisible : le geste reste a confirmer). Le contenu relu ne sort
# jamais d'ici : seule la phrase est montree.

_COUPE = ("[... coupe]", "[... lignes suivantes non affichees]")
_RENDU = re.compile("(?:" + "|".join(re.escape(e) for e in (etiquettes.WORD_CREE, etiquettes.WORD_MODIFIE,
                                                               etiquettes.EXCEL_CREE, etiquettes.EXCEL_MODIFIE))
                    + r") : (.+?\.(?:docx|xlsx))\b", re.IGNORECASE)


def sans_marques(ligne):
    """Une ligne sans la mise en forme du texte simple (titre #, puce -, *, gras **) ni espaces en trop : le texte que
    creer_word met vraiment dans le document (partage avec mcp_bureautique)."""
    return " ".join(re.sub(r"^\s*(?:#{1,6}|[-*•])\s+", "", str(ligne)).replace("**", "").split())


def _espaces(texte):
    return " ".join(str(texte or "").split())


def _motif(attendu):
    """9H (reponse de l'utilisateur du 16/12/2026, Q1) : un texte attendu se cherche comme un tout, avec une limite de mot de
    chaque cote : « Total 10 » n'est ni dans « Total 100 », ni « 15 » dans « 2015 » ou « 15,5 »."""
    debut = r"(?<!\w)(?<!\d[.,])" if re.match(r"\w", attendu) else ""
    fin = r"(?!\w)(?![.,]\d)" if re.search(r"\w$", attendu) else ""
    return re.compile(debut + re.escape(attendu) + fin)


def _contient(texte, attendu):
    return bool(_motif(attendu).search(texte))


def _fichier_rendu(a, texte, extension):
    """Le fichier vraiment ecrit : celui que nomme la reponse de l'outil, sinon celui demande."""
    if (m := _RENDU.search(texte)):
        return m.group(1).strip()
    c = os.path.abspath(str(a.get("chemin") or "").strip().strip('"'))
    return c if c.lower().endswith(extension) else c + extension


def _et_autres(liste):
    return f" (et {len(liste) - 1} autre(s))" if len(liste) > 1 else ""


def _word_demande(contenu):
    """9J : (paragraphes, tableaux) tels que creer_word les ecrit (meme decoupage que mcp_bureautique.creer_word :
    une ligne qui commence par « | » est une ligne de tableau, les lignes de tirets sont sautees, toute autre ligne
    ferme le tableau)."""
    paragraphes, tableaux, tableau = [], [], []
    for ligne in str(contenu or "").splitlines():
        brut = ligne.rstrip()
        if brut.startswith("|"):
            cases = [c.strip() for c in brut.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cases if c):
                tableau.append([sans_marques(c) for c in cases])
            continue
        if tableau:
            tableaux.append(tableau)
            tableau = []
        if (s := sans_marques(brut)):
            paragraphes.append(s)
    return paragraphes, tableaux + ([tableau] if tableau else [])


def _word_relu(texte):
    """9J : (paragraphes, tableaux) de la sortie de lire_word : les paragraphes, puis chaque « [Tableau n] » et ses
    lignes, cases separees par « | » (creer_word n'en met jamais dans une case)."""
    paragraphes, tableaux = [], []
    for ligne in texte.splitlines():
        if re.fullmatch(r"\[Tableau \d+\]", ligne.strip()):
            tableaux.append([])
        elif ligne.strip():
            (tableaux[-1] if tableaux else paragraphes).append(
                [sans_marques(c) for c in ligne.split("|")] if tableaux else sans_marques(ligne))
    return paragraphes, tableaux


def _ecart_word(voulu, relu, coupe):
    """9J : l'ecart entre le document demande et le document relu, ou "" s'il n'y en a pas, ou "?" si la lecture
    coupee ne permet pas de le dire. Chaque paragraphe demande a son propre paragraphe relu, dans l'ordre (deux
    « Versement » demandes = deux paragraphes) ; chaque tableau est compare ligne par ligne et colonne par colonne
    (les cases vides ajoutees en fin de ligne par creer_word sont tolerees) : une valeur ailleurs ne compense rien."""
    (vp, vt), (rp, rt) = voulu, relu
    i = 0
    for k, p in enumerate(vp):
        j = next((j for j in range(i, len(rp)) if rp[j] == p), None)
        if j is None:
            return "?" if coupe else f"« {p[:80]} » n'y est pas" + (" autant de fois que demandé" if p in vp[:k] else "")
        i = j + 1
    for n, tableau in enumerate(vt):
        if n >= len(rt):
            return "?" if coupe else f"le tableau {n + 1} n'y est pas"
        lignes, dernier = rt[n], coupe and n == len(rt) - 1   # le dernier tableau visible peut etre coupe
        for l, ligne in enumerate(tableau):
            if l >= len(lignes):
                return "?" if dernier else f"tableau {n + 1} : la ligne {l + 1} n'y est pas"
            vue = lignes[l]
            for c, case in enumerate(ligne):
                if (lue := vue[c] if c < len(vue) else "") != case:
                    return "?" if dernier and l == len(lignes) - 1 else (
                        f"tableau {n + 1}, ligne {l + 1}, colonne {c + 1} : attendu « {case[:40]} », "
                        f"relu « {lue[:40] or 'vide'} »")
            if any(vue[len(ligne):]):
                return f"tableau {n + 1}, ligne {l + 1} : une case de plus que demandé"
        if len(lignes) > len(tableau):
            return f"tableau {n + 1} : une ligne de plus que demandé"
    return ""


async def _relire_word(pupitre, a, texte):
    """creer_word : chaque ligne demandee est dans le document ; remplacer_dans_word : le nouveau texte y est, l'ancien
    n'y est plus (sauf s'il fait partie du nouveau)."""
    chemin = _fichier_rendu(a, texte, ".docx")
    lu = str(await pupitre.appeler("bureautique__lire_word", {"chemin": chemin}))
    if cause(lu):
        return None
    relu, coupe, nom = _espaces(lu.replace(_COUPE[0], "")), lu.rstrip().endswith(_COUPE[0]), os.path.basename(chemin)
    if "contenu" in a:
        voulu = _word_demande(a.get("contenu"))
        ecart = _ecart_word(voulu, _word_relu(lu.replace(_COUPE[0], "")), coupe)
        if not ecart:
            n = len(voulu[0]) + sum(1 for t in voulu[1] for l in t for c in l if c)
            return "reussi", f"{nom} relu, les {n} ligne(s) demandée(s) y sont"
        return None if ecart == "?" else ("echoue", f"{nom} relu : {ecart}")
    nouveau = [s for l in str(a.get("nouveau") or "").splitlines() if (s := sans_marques(l))]
    ancien = _espaces(" ".join(sans_marques(l) for l in str(a.get("ancien") or "").splitlines()))
    manquent = [n for n in nouveau if not _contient(relu, n)]
    reste = bool(ancien) and not _contient(" ".join(nouveau), ancien) and _contient(relu, ancien)
    if not manquent and not reste:
        return "reussi", f"{nom} relu, le nouveau texte y est et l'ancien n'y est plus"
    if coupe:
        return None
    return "echoue", (f"{nom} relu : « {manquent[0][:80]} » n'y est pas{_et_autres(manquent)}" if manquent
                      else f"{nom} relu : l'ancien texte « {ancien[:80]} » y est encore")


def _lettre(colonne):
    lettres = ""
    while colonne:
        colonne, reste = divmod(colonne - 1, 26)
        lettres = chr(65 + reste) + lettres
    return lettres


def _meme_case(voulu, relu):
    """La case relue (texte de lire_excel) vaut ce qui a ete ecrit : nombres compares comme nombres, formule comparee a
    la formule. 9H (reponse de l'utilisateur du 16/12/2026, Q2) : juste apres l'ecriture, openpyxl ne garde aucune valeur
    calculee, lire_excel montre donc la formule ; une case vide n'a pas la formule ; une valeur (fichier recalcule et
    enregistre par Excel depuis) ne se compare pas : None, le geste reste a confirmer."""
    relu = relu.strip()
    if isinstance(voulu, bool):
        return relu == str(voulu)
    if isinstance(voulu, (int, float)):
        try:
            return abs(float(relu.replace(",", ".")) - float(voulu)) < 1e-9
        except ValueError:
            return False
    voulu = str(voulu).strip()
    if voulu.startswith("="):
        if not relu or not relu.startswith("="):
            return False if not relu else None
        if _formule(voulu) == _formule(relu):
            return True
        # 9J : ne differe que par un espace entre deux references (intersection) : l'equivalence ne s'etablit pas
        return None if _formule(voulu, espaces=False) == _formule(relu, espaces=False) else False
    return relu == voulu


# 9J : une chaine "…" ou un nom de feuille '…' (guillemets doubles comptes), garde tel quel
_LITTERAL = re.compile(r"\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*'")


def _formule(f, espaces=True):
    """9J : une formule comparable. Hors des chaines et des noms de feuille entre apostrophes (gardes tels quels,
    espaces et casse compris) : majuscules, et espaces retires autour des operateurs et des parentheses, ou ils ne
    changent rien. Un espace entre deux references (intersection) est garde ; espaces=False le retire aussi."""
    morceaux, fin = [], 0
    for m in list(_LITTERAL.finditer(f)) + [None]:
        hors = f[fin:m.start() if m else len(f)].upper()
        hors = re.sub(r"\s*([-+*/^&=<>(),;:!%])\s*", r"\1", hors) if espaces else re.sub(r"\s+", "", hors)
        morceaux += [hors, m.group(0) if m else ""]
        fin = m.end() if m else fin
    return "".join(morceaux).strip()


async def _relire_excel(pupitre, a, texte):
    """creer_excel, modifier_excel : chaque case ecrite est relue et comparee."""
    chemin = _fichier_rendu(a, texte, ".xlsx")
    lignes = [r if isinstance(r, list) else [r] for r in a.get("lignes") or []]
    lu = str(await pupitre.appeler("bureautique__lire_excel", {"chemin": chemin, "feuille": str(a.get("feuille") or ""),
                                                               "lignes_max": len(lignes) + 2}))
    if cause(lu):
        return None
    lues = {int(m.group(1)): m.group(2).split(" | ") for m in re.finditer(r"^(\d+): (.*)$", lu, re.MULTILINE)}
    coupe, nom, cases, doute = any(c in lu for c in _COUPE), os.path.basename(chemin), 0, False
    ecarts = []
    for l, ligne in enumerate(lignes, 1):
        for c, voulu in enumerate(ligne, 1):
            if voulu is None or (isinstance(voulu, str) and not voulu.strip()):
                continue
            cases += 1
            relu = (lues.get(l) or [])[c - 1] if c <= len(lues.get(l) or []) else ""
            if (pareil := _meme_case(voulu, relu)) is None:
                doute = True
            elif not pareil:
                ecarts.append((l, f"{_lettre(c)}{l} : attendu {voulu}, relu {relu.strip() or 'vide'}"))
    if not ecarts:
        return None if doute else ("reussi", f"{nom} relu, les {cases} case(s) écrites ont la bonne valeur")
    if coupe and all(l not in lues for l, _ in ecarts):
        return None
    return "echoue", f"{nom} relu : {ecarts[0][1]}{_et_autres(ecarts)}"


async def _relire_formulaire(pupitre, a, texte):
    """remplir_formulaire : chaque champ demande a sa valeur dans le PDF ecrit (case a cocher : cochee ou non)."""
    m = re.search(r"Formulaire rempli : (.+?\.pdf) \(", texte, re.IGNORECASE)
    chemin = m.group(1) if m else str(a.get("chemin_sortie") or "")
    lu = str(await pupitre.appeler("pdf__infos_pdf", {"chemin": chemin}))
    if cause(lu):
        return None
    champs = {}
    for m in re.finditer(r"^- page \d+ : '(.*)' \((.*?)\) = '(.*)'$", lu, re.MULTILINE):
        champs.setdefault(m.group(1), []).append((m.group(2), m.group(3)))
    ecarts = []
    for nom, voulu in (a.get("valeurs") or {}).items():
        if nom not in champs:
            ecarts.append(f"champ « {nom} » introuvable")
        elif not any((v not in ("Off", "", "None", "False")) == (str(voulu).lower() in ("oui", "true", "1", "x"))
                     if "check" in t.lower() else v.strip() == str(voulu).strip() for t, v in champs[nom]):
            ecarts.append(f"champ « {nom} » sans la valeur demandée")
    if not ecarts:
        return "reussi", f"{os.path.basename(chemin)} relu, les {len(a.get('valeurs') or {})} champ(s) ont leur valeur"
    return "echoue", f"{os.path.basename(chemin)} relu : {ecarts[0]}{_et_autres(ecarts)}"


RELUS = {"bureautique__creer_word": _relire_word, "bureautique__remplacer_dans_word": _relire_word,
         "bureautique__creer_excel": _relire_excel, "bureautique__modifier_excel": _relire_excel,
         "pdf__remplir_formulaire": _relire_formulaire}


def _fois(textes, motif):
    return sum(len(motif.findall(_espaces(t))) for t in textes)


def preuve_saisie(a, recu, fenetre):
    """windows__Type : la relecture du champ par Windows-MCP (« Field reads back »), sinon le texte de la fenetre au
    premier plan (ecran.textes_premier_plan : (titre, textes des zones, fenetre, zone qui a le clavier)). Rien de
    lisible : None. 9H : le texte tape est cherche comme un tout (Q1). La fenetre n'est comparee qu'a elle-meme, lue
    juste avant la frappe (a["fenetre_avant"], agent._executer) : sans cette lecture (apres coup, ou illisible avant),
    ou si ce n'est plus la meme fenetre (9J, exigence 5 : meme titre ne suffit pas, meme fenetre), elle ne prouve rien.
    9J : la zone visee est celle qui a le clavier (ou la seule zone) ; avec clear, elle doit avoir change et contenir
    exactement le texte tape ; sans clear, le montrer une fois de plus qu'avant. Zone visee inconnue : une frappe ne se
    prouve pas par une autre zone (avec clear, rien ne se prouve)."""
    tape = _espaces(a.get("text"))
    if not tape:
        return None
    motif = _motif(tape)
    if "Warning: focus moved" in recu:
        return "echoue", "pendant la frappe, le clavier est passé ailleurs : le texte a pu partir dans une autre fenêtre"
    if re.search(r"Warning: the field reads back '.*', not the typed text", recu, re.DOTALL):
        return "echoue", "le champ relu ne contient pas le texte tapé"
    if (m := re.search(r"Field reads back '(.*)'\.", recu, re.DOTALL)):
        if motif.search(_espaces(m.group(1))):
            return "reussi", "le champ relu contient le texte tapé"
        if not m.group(1).endswith("…"):
            return "echoue", "le champ relu ne contient pas le texte tapé"
    avant = a.get("fenetre_avant")
    if not fenetre or not avant or _champ(avant, 2) != _champ(fenetre, 2):
        return None
    if avant[0] != fenetre[0]:
        # Seul le renommage automatique d'un onglet neuf de Bloc-notes est explicable.
        if not (a.get("onglet_neuf_verifie") and _champ(avant, 2) and _champ(avant, 4)
                and _champ(avant, 4) == _champ(fenetre, 4) and avant[1] == [""]
                and len(fenetre[1]) == 1 and _espaces(fenetre[1][0]) == tape):
            return None
    titre, efface = fenetre[0][:50], str(a.get("clear")).lower() in ("true", "1")
    zones_avant, zones = list(avant[1]), list(fenetre[1])
    vise = _champ(fenetre, 3)
    if vise is None and len(zones) == len(zones_avant) == 1:
        vise = 0
    if vise is not None and (len(zones) != len(zones_avant) or vise >= len(zones)):
        return None   # les zones ont change : celle d'avant n'est pas surement celle d'apres
    if vise is None:   # zone visee inconnue : sans effacement, la regle 9H (une fois de plus, n'importe ou)
        if efface:
            return None
        if _fois(zones, motif) > _fois(zones_avant, motif):
            return "reussi", f"le texte tapé est apparu dans la fenêtre « {titre} »"
        return "echoue", f"le texte tapé n'est pas apparu dans la fenêtre « {titre} »"
    apres, avant_vise = _espaces(zones[vise]), _espaces(zones_avant[vise])
    ailleurs = any(len(motif.findall(_espaces(z))) > len(motif.findall(_espaces(zones_avant[i])))
                   for i, z in enumerate(zones) if i != vise)
    if efface and apres == tape and avant_vise != apres:
        return "reussi", f"le texte tapé est apparu dans la fenêtre « {titre} »"
    if not efface and len(motif.findall(apres)) > len(motif.findall(avant_vise)):
        return "reussi", f"le texte tapé est apparu dans la fenêtre « {titre} »"
    if ailleurs or (efface and motif.search(apres)):
        return None   # apparu dans une autre zone que celle qui a le clavier, ou champ inchange : le doute
    return "echoue", ("le champ visé ne contient pas le texte tapé" if efface
                      else f"le texte tapé n'est pas apparu dans la fenêtre « {titre} »")


def _champ(fenetre, i):
    """Un element facultatif d'une lecture de fenetre (identifiant, zone qui a le clavier) ; None s'il manque."""
    return fenetre[i] if len(fenetre) > i else None


def fichier_lisible(chemin):
    """Un fichier telecharge est complet et du type annonce par son extension : None, sinon ce qui ne va pas."""
    ext = os.path.splitext(chemin)[1].lower()
    taille = os.path.getsize(chemin)
    with open(chemin, "rb") as f:
        debut = f.read(1024)
        f.seek(max(0, taille - 2048))
        fin = f.read()
    if ext not in (".html", ".htm") and re.search(rb"(?i)<!doctype html|<html", debut[:512]):
        return "c'est une page web, pas le fichier attendu (le lien a sans doute rendu une page d'erreur)"
    if ext == ".pdf":
        return None if debut.startswith(b"%PDF") and b"%%EOF" in fin else "le PDF est incomplet ou n'en est pas un"
    if ext in (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".zip"):
        import zipfile
        try:
            with zipfile.ZipFile(chemin) as z:
                # revue de securite du 16/12/2026 : un fichier d'Internet peut etre une « bombe » de decompression ;
                # le sommaire (lu sans rien decompresser) doit rester raisonnable avant testzip
                elements = z.infolist()
                total = sum(i.file_size for i in elements)
                if len(elements) > 10000 or total > 200 * 2 ** 20 or total > 200 * max(1, taille):
                    return "le document annonce une taille anormale une fois décompressé : il n'a pas été ouvert"
                return None if z.testzip() is None else "le document est abîmé"
        except (zipfile.BadZipFile, OSError):
            return "le document est incomplet ou n'en est pas un"
    if ext == ".png":
        return None if debut.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in fin else "l'image est incomplète"
    if ext in (".jpg", ".jpeg"):
        return None if debut.startswith(b"\xff\xd8") and b"\xff\xd9" in fin else "l'image est incomplète"
    if ext in (".txt", ".csv") and b"\x00" in debut:
        return "ce n'est pas un fichier texte"
    return None


_ADRESSE = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def _adresses(*listes):
    """Les adresses de listes de destinataires (« Paul <paul@example.com> » compris, liste ou texte), en minuscules."""
    return {m.lower() for l in listes for d in ([l] if isinstance(l, str) else l or [])
            for m in _ADRESSE.findall(str(d))}


def _mails_trouves(lu, sujet, a_qui):
    """Les mails de cet objet envoyes a ces destinataires, dans une liste de list_emails_metadata ([] s'il n'y en a
    pas ou si la liste ne se lit pas). 9H : l'objet est egal (pas contenu), chaque adresse est une adresse entiere ;
    9J : les memes adresses, ni plus ni moins (un mail parti aussi a B ne prouve pas l'envoi demande pour A seul)."""
    try:
        mails = json.loads(lu).get("emails") or []
    except (TypeError, ValueError, AttributeError):
        return []
    return [e for e in mails if isinstance(e, dict) and a_qui
            and _espaces(sujet).lower() == _espaces(e.get("subject")).lower()
            and a_qui == _adresses(e.get("recipients"))]


async def _pieces_du_mail(pupitre, famille, a, boite, mail, sujet):
    """Le verdict d'un mail retrouve d'apres ses pieces jointes : chaque piece demandee par son nom (copie sous ce nom
    pour le conteneur), ni plus ni moins (9H). La liste des Envoyes ne lit que les en-tetes, ses « attachments » sont
    toujours vides (vrai mail du 16/12/2026) : les noms viennent de la lecture du mail (sans le marquer lu, corps
    limite a 1 caractere, jamais garde ni montre). 9J (Q2 de l'utilisateur) : lue aussi quand aucune piece n'est demandee ;
    illisible ou sans numero : None, une liste vide d'en-tetes ne prouve jamais l'absence de piece. Complement 2 de
    Codex : la reponse doit avoir la forme du serveur fige (EmailContentBatchResponse : « emails », liste de mails
    portant chacun « email_id » et la liste « attachments ») et contenir CE mail, une seule fois ; une reponse vide,
    un autre numero ou une liste de pieces absente laissent le doute."""
    if not (numero := mail.get("email_id")):
        return None
    lu = await pupitre.appeler(f"{famille}__get_emails_content", {
        "account_name": a.get("account_name"), "email_ids": [numero], "mailbox": boite,
        "mark_as_read": False, "max_body_length": 1})
    try:
        donnees = json.loads(lu) if not cause(lu) else None
    except (TypeError, ValueError):
        donnees = None
    emails = donnees.get("emails") if isinstance(donnees, dict) else None
    lus = [e for e in emails if isinstance(e, dict) and str(e.get("email_id")) == str(numero)] \
        if isinstance(emails, list) else []
    if len(lus) != 1 or not isinstance(lus[0].get("attachments"), list):
        return None
    detail = lus[0]
    voulues = Counter(os.path.basename(str(p).replace("\\", "/")) for p in a.get("attachments") or [])
    parties = Counter(os.path.basename(str(p.get("filename") or p.get("name") or "") if isinstance(p, dict) else str(p))
                      for p in detail.get("attachments") or [])
    if (manque := list((voulues - parties).elements())):
        return "echoue", (f"le mail « {sujet[:60]} » est dans tes Envoyés, mais sans la pièce jointe "
                          f"{manque[0]}{_et_autres(manque)}")
    if (trop := list((parties - voulues).elements())):
        return "echoue", (f"le mail « {sujet[:60]} » est déjà parti, avec une pièce jointe non demandée : "
                          f"{trop[0]}{_et_autres(trop)}")
    return "reussi", f"le mail « {sujet[:60]} » est dans tes Envoyés"


def apres_confirmation(nouvel, preuve, texte):
    """Le texte d'un geste dont la preuve a ete trouvee aussitot (delai depasse) : il ne commence plus par
    « À CONFIRMER » ; la marque suit le texte."""
    brut = re.sub(rf"^{A_CONFIRMER}[^\n]*\n", "", str(texte or "").lstrip())
    if nouvel == "reussi":
        return f"Fait, vérifié par Agent Local après coup : {preuve}.\n{brut}"
    return etiquettes.tete(etiquettes.ERREUR, f"{etiquettes.VERIFIE} : {preuve}") + f"ce geste n'a pas abouti.\n{brut}"


def depuis_journal(quand):
    """L'heure (time.time) d'une ligne du journal ; illisible : maintenant (aucune preuve ancienne ne compte)."""
    try:
        return datetime.fromisoformat(str(quand)).timestamp()
    except ValueError:
        return datetime.now().timestamp()
