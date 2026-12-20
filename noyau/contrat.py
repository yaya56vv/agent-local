"""Le contrat de mission (reparation 8h, decision du 30/11/2026).

Au debut de chaque mission, le PROGRAMME (jamais le modele) ecrit un contrat court d'apres la demande de l'utilisateur :
l'objectif (ses mots), ce qui devra exister a la fin et pourra se verifier (fichier, mail parti, tache planifiee,
deplacement), et ce qui est interdit (« sans envoyer », « ne deplace rien », « ne lance rien », lecture seule).
Il est fige : une reponse courte (« oui », « c'est bon ») ne le change jamais ; une vraie precision de l'utilisateur s'y ajoute.
A la fin, le programme compare l'etat reel au contrat (agent.py) : ce qui manque est dit a l'utilisateur, un fichier ecrit hors
contrat est signale, un interdit est refuse avant l'action, un mail hors contrat demande l'accord de l'utilisateur.
Aucun appel au modele, quelques microsecondes.
"""
import os
import re

import etiquettes
import planificateur
from motifs import Motif
from apprentissage import _mots
from competences import _simple

# Les verbes qui font PRODUIRE un fichier (texte sans accents). « lis », « ouvre », « montre » n'en font pas.
# (motifs.py : a cote de chaque motif francais, sa table anglaise, essayee seulement quand la langue n'est pas le francais)
_PRODUIRE = Motif(r"\b(cree|creer|crees|fais|faire|ecris|ecrire|redige|rediger|enregistre|enregistrer|sauvegarde|"
                  r"sauvegarder|genere|generer|prepare|preparer|convertis|convertir|transforme|transformer|exporte|"
                  r"exporter|mets|mettre|ajoute|ajouter|modifie|modifier|complete|completer|remplis|remplir|"
                  r"corrige|corriger|copie|copier|compresse|compresser|zippe|archive|archiver|refais|refaire)\b",
                  r"\b(create|make|write|draft|save|generate|prepare|produce|build|convert|transform|export|put|add|"
                  r"change|modify|edit|update|complete|fill|correct|fix|copy|compress|zip|archive|redo|rewrite)\b")
_TYPES = (("docx", Motif(r"\b(word|docx|document word)\b")),
          ("xlsx", Motif(r"\b(excel|xlsx|tableur|classeur|calc)\b", r"\b(spreadsheet|workbook)\b")),
          ("pdf", Motif(r"\bpdf\b")),
          ("txt", Motif(r"\b(bloc-?notes|bloc notes|notepad|txt)\b", r"\b(text file)\b")),
          ("zip", Motif(r"\b(zip|7z)\b")))
# 8u (grande epreuve du 03/12/2026) : py, ps1, bat, json, html, js, sh, yaml ajoutes (« un fichier verifier_livrables.py »
# demande en toutes lettres etait signale « hors contrat »)
_NOM_FICHIER = re.compile(r"([\w()'-][\w()' .-]{0,80}?\.(?:docx?|xlsx?|odt|ods|csv|txt|md|pdf|pptx?|odp|zip|7z|py|ps1|"
                          r"bat|json|html?|js|sh|ya?ml))\b")
# 8u : un nom cite pour etre LU (« lire d'abord …AGENTS.md ») n'est jamais un livrable : verbe de lecture dans sa phrase,
# sans verbe de production dans cette meme phrase ; la source d'une conversion (« convertis X.docx en PDF ») non plus
_LIRE = Motif(r"\b(lis|lire|relis|relire|ouvre|ouvrir|consulte|consulter|regarde|regarder|d'apres|selon|a partir (?:de|du|des))\b",
              r"\b(read|reread|open|look at|consult|check|based on|according to|from)\b")
_SOURCE_CONVERSION = Motif(r"\b(convertis|convertir|transforme|transformer|exporte|exporter)\b[^.;!?\n]*$",
                           r"\b(convert|transform|export)\b[^.;!?\n]*$")
_VERS_FORMAT = Motif(r"\b(?:en|vers|au format)\s+$", r"\b(?:to|into|as)\s+$")   # « convertis X en PDF »
_MAIL = Motif(r"\b(envoie|envoyer|envoies|envoyez|transmets|transmettre|expedie|expedier)\b[^.?!\n]{0,80}"
              r"\b(e-?mail|mail|courriel)s?\b|\bpar (e-?)?mail\b",
              r"\b(send|forward)\b[^.?!\n]{0,80}\b(e-?mail|mail)s?\b|\bby (e-?)?mail\b|"
              r"\b(e-?mail|mail) (it|them|this|that|me|us)\b")
# 8t (decision du 02/12/2026, renforcement) : « ne m'envoie pas de mail » ne demande jamais un mail ; une
# negation avant ou dans « envoie … mail » retire le livrable (dans le doute, l'accord de l'utilisateur est demande)
# (et pour la tache, Q3 : « ne planifie rien »)
_NEGATION = Motif(r"\b(ne|sans|aucune?|jamais|pas|ni)\b|\bn'",
                  r"\b(not|no|without|never|nor|none|dont)\b|n't\b")
# 8t (Q3) : un document dont on demande le resume, le contenu ou l'analyse est a lire, pas a produire
_LU = Motif(r"\b(resume|synthese|lecture|contenu|analyse|texte|explication|traduction)\b[^.?!\n]{0,20}"
            r"\b(de|du|des|dans)\s+(ce |cet |cette |ces |mon |ma |mes |le |la |les |l')?(fichier |document )?$",
            r"\b(summary|summarize|summarise|synthesis|reading|content|contents|analysis|text|explanation|"
            r"translation)\b[^.?!\n]{0,20}\b(of|in)\s+(this |that |these |my |the )?(file |document )?$")
# 8t (Q3) : « je lis mes mails chaque matin » decrit une habitude, ce n'est pas un ordre de tache
_HABITUDE = Motif(r"\s*(je|j'|nous|on)\b(?!.*\b(voudrais|veux|aimerais|souhaite\w*|tu|peux)\b)",
                  r"\s*(i|we)\b(?!.*\b(would|want|wish|you|can)\b)")
_ADRESSE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PIECE_JOINTE = re.compile(r"\[" + re.escape(etiquettes.PIECE_JOINTE).replace("è", "[eè]") + r"\s*:[^\]]*\]",
                           re.I)
_TACHE = Motif(r"\b(planifie|planifier|programme une|programmer une|chaque (jour|matin|soir|semaine|mois|lundi|mardi|"
               r"mercredi|jeudi|vendredi|samedi|dimanche)|tous les (jours|matins|soirs|lundis|mardis|mercredis|"
               r"jeudis|vendredis|samedis|dimanches|mois)|toutes les semaines)\b",
               r"\b(schedule|every (day|morning|evening|night|week|month|monday|tuesday|wednesday|thursday|friday|"
               r"saturday|sunday)|each (day|morning|evening|week|month)|daily|weekly|monthly)\b")
# 8s (grande epreuve du 02/12 : « un declencheur planifie chaque matin » DANS un workflow n8n avait fait attendre, puis
# creer, une tache du planificateur d'Agent Local) : une phrase qui parle de n8n ou d'un workflow n'en demande jamais
# en anglais, « schedule » demande une tache : la table anglaise remplace la francaise (seul=True)
_N8N = Motif(r"\b(n8n|workflows?|declencheurs?|noeuds?|schedule|cron|triggers?)\b",
             r"\b(n8n|workflows?|nodes?|cron|triggers?|schedule trigger)\b", seul=True)
_PHRASE = re.compile(r"[^\n.;!?]+")
_DEPLACER = Motif(r"\b(range|ranger|deplace|deplacer|classe|classer|trie|trier)\b",
                  r"\b(tidy|sort|move|organi[sz]e|arrange|classify)\b")
_ELEMENTS = Motif(r"\b(e-?mails?|mails?|courriels?|fichiers?|dossiers?|documents?|telechargements|photos?|images?)\b",
                  r"\b(e-?mails?|mails?|messages?|files?|folders?|documents?|downloads|photos?|pictures?|images?)\b")
_NE_PAS = r"(?:do not|dont|don't|never)"
_INTERDITS = (("envoi", "ne rien envoyer", Motif(
                  r"\bsans (rien )?envoyer|\bn'envoie (rien|pas|aucun)|\bne (?:m'|me |l'|les |lui |nous )*envoie "
                  r"(pas|rien|aucun)|\bpas d'envoi",
                  rf"\bwithout (sending|send)\b|\b{_NE_PAS} (send|e-?mail)\b|\bsend nothing\b|\bno sending\b")),
              ("deplacement", "ne rien déplacer", Motif(
                  r"\bsans (rien )?(deplacer|ranger|bouger)|\bne (deplace|range|bouge) rien|\bne (les |le |la )?"
                  r"(deplace|range) pas|\bne touche a rien",
                  rf"\bwithout (moving|tidying|sorting)\b|\b{_NE_PAS} (move|tidy|sort)\b|\bmove nothing\b|"
                  rf"\b{_NE_PAS} touch anything\b")),
              ("lancement", "ne rien lancer", Motif(
                  r"\bne lance (rien|aucun)|\bsans (rien )?lancer|\bn'ouvre rien|\bsans rien ouvrir",
                  rf"\b{_NE_PAS} (launch|start|run|open) anything\b|\bwithout (launching|starting|running|opening)"
                  rf" anything\b|\b(launch|start|run|open) nothing\b")),
              # 8k (30/11/2026) : « ferme-le sans enregistrer » ne fait attendre aucun fichier ;
              # l'interdit n'est pas refuse (8d : seul « sans RIEN enregistrer » donne la lecture seule), un fichier
              # ecrit malgre lui est signale a la fin (fichier hors contrat)
              ("enregistrement", "ne rien enregistrer", Motif(
                  r"\bsans (rien |l'|le |la |les )?(enregistrer|sauvegarder|garder)|\bne (l'|le |la |les )?"
                  r"(enregistre|sauvegarde|garde)s? (rien|pas)|\bn'enregistre (rien|pas)|\bjuste l'ouvrir",
                  rf"\bwithout saving\b|\b{_NE_PAS} save\b|\bsave nothing\b|\bjust open it\b")))
_NIE = Motif(r"\b(sans|pas|ni|aucun|aucune|jamais)\b(?:[\s'-]+[\w-]+){0,2}[\s'-]+$",
             r"\b(without|no|not|never|nor)\b(?:[\s'-]+[\w-]+){0,2}[\s'-]+$")   # « sans Excel », « pas de PDF »
_ENVOIS = re.compile(r"__send_email$|^n8n__execute_workflow$")
_DEPLACEMENTS = re.compile(r"__move_emails$|^fichiers__move_file$")
_LANCE = re.compile(r"(?i)(?<![\w-])(start-process|saps|start|invoke-item|ii)(?![\w-])")
_TYPE_LIBELLE = {"docx": "un document Word", "xlsx": "un tableau Excel", "pdf": "un PDF", "txt": "un fichier texte",
                 "zip": "une archive"}


# 8v (decision du 04/12/2026, Q2) : la demande veut elle-meme un fichier vide, un modele vierge ou un fichier a
# remplir plus tard (texte sans accents) ; alors un fichier vide est le bon livrable
_VIDE_VOULU = Motif(r"\b(fichiers?|documents?|tableaux?|classeurs?|archives?|modeles?|feuilles?|pages?|word|excel|"
                    r"txt)\b(?:\s+[\w'-]+){0,3}?\s+(vides?|vierges?)\b|\.\w{2,4}\s+(vides?|vierges?)\b|"
                    r"\b(a remplir|gabarit|modele vierge|squelette)\b",
                    r"\b(empty|blank)\b(?:\s+[\w'-]+){0,3}?\s+(files?|documents?|tables?|workbooks?|archives?|"
                    r"templates?|sheets?|pages?|word|excel|txt)\b|\b(to fill in|to be filled|template|skeleton)\b")
# 8v (banc du 03/12/2026 : « Compresse le dossier …\Photos-2019 dans …\photos-2019.zip », dossier absent, contrat
# « doit exister photos-2019.zip » : l'agent a ecrit un zip vide « pour que le fichier existe bien ») : la source
# nommee d'une compression, conversion ou copie ; si elle manque au debut, le livrable de sa phrase est conditionnel
_SOURCE = Motif(r"(?i)\b(?:compress|zipp|archiv|convert|transform|export|copi)\w*\b[^.;!?\n]{0,40}?"
                r"\b(?:dossier|fichier|document|tableau|classeur|r[ée]pertoire)\s+(?:«\s*)?([A-Za-z]:\\.+?)"
                r"(?=\s*»|\s+(?:dans|en|vers|sous|au|aux|a|à|et|pour|puis)\s|[,;!?]|\.(?:\s|$)|$)",
                r"(?i)\b(?:compress|zip|archiv|convert|transform|export|cop)\w*\b[^.;!?\n]{0,40}?"
                r"\b(?:folder|file|document|table|workbook|directory)\s+(?:[«\"]\s*)?([A-Za-z]:\\.+?)"
                r"(?=\s*[»\"]|\s+(?:in|into|to|as|under|and|for|then)\s|[,;!?]|\.(?:\s|$)|$)")
IMPOSSIBLE = ("Si un livrable est impossible (source introuvable, outil refuse), ne cree jamais de fichier vide ou de "
              "remplacement : dis l'echec a l'utilisateur. Un fichier vide compte comme rate.")
IMPOSSIBLE_VIDE_VOULU = ("Si un livrable est impossible (source introuvable, outil refuse), ne cree jamais de fichier de "
                         "remplacement : dis l'echec a l'utilisateur.")


def vide_voulu(c):
    """8v (Q2) : la demande (ou une precision de l'utilisateur) demande elle-meme un fichier vide, vierge ou a remplir."""
    if not c:
        return False
    for phrase in _PHRASE.findall(_simple(" ".join([c["objectif"], *c["precisions"]]))):
        for m in _VIDE_VOULU.finditer(phrase):
            if not _NEGATION.search(phrase[:m.start()]):
                return True
    return False


def _sources(objectif):
    """8v : [(chemin de la source, debut, fin de sa phrase)] des compressions, conversions et copies de la demande."""
    sources = []
    for m in _SOURCE.finditer(objectif):
        debut = max(objectif.rfind(s, 0, m.start()) for s in (". ", "; ", "\n", "! ", "? "))
        fin = min([i for i in (objectif.find(s, m.end()) for s in (". ", "; ", "\n", "! ", "? ")) if i >= 0]
                  or [len(objectif)])
        sources.append((m.group(1).strip().rstrip(".) "), max(debut, 0), fin))
    return sources


def impossibles(c):
    """8v (Q3) : les sources nommees qui manquaient au debut de la mission et manquent toujours."""
    return [s for s in (c or {}).get("sources_absentes", []) if not os.path.exists(s)]


_EXT_TEXTE = {".txt", ".md", ".csv", ".json", ".py", ".ps1", ".bat", ".html", ".htm", ".js", ".sh", ".yaml", ".yml"}
EXT_FACTICES = {".zip", ".7z", ".docx", ".xlsx", ".pdf", ".pptx", ".odt", ".ods", ".odp", ".doc", ".xls", ".ppt"}


def fichier_vide(chemin):
    """8v : pourquoi ce fichier ne contient rien d'utile (0 octet, texte blanc, archive sans fichier, Word sans texte,
    tableau sans case, PDF sans page, presentation sans diapositive), ou None. Dans le doute (format inconnu, lecture
    impossible d'un gros fichier) : None, le programme n'affirme pas."""
    import zipfile
    try:
        taille = os.path.getsize(chemin)
    except OSError:
        return None
    if taille == 0:
        return "0 octet"
    ext = os.path.splitext(chemin)[1].lower()
    try:
        if ext in _EXT_TEXTE:
            if taille <= 4096:
                with open(chemin, "rb") as f:
                    if not f.read().decode("utf-8", errors="ignore").strip(" \t\r\n﻿\xa0"):
                        return "aucun texte"
            return None
        if ext == ".7z":
            return "archive sans aucun fichier" if taille <= 32 else None
        if ext == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError:
                return None
            try:
                return None if len(PdfReader(chemin).pages) else "PDF sans aucune page"
            except Exception:
                return "ce n'est pas un vrai PDF"
        if ext not in (".zip", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"):
            return None
        if not zipfile.is_zipfile(chemin):
            return {".zip": "ce n'est pas une vraie archive"}.get(ext, "ce n'est pas un vrai document de ce type")
        with zipfile.ZipFile(chemin) as z:
            noms = z.namelist()
            if ext == ".zip":
                return None if any(not n.endswith("/") for n in noms) else "archive sans aucun fichier"
            if ext == ".pptx":
                return None if any(re.fullmatch(r"ppt/slides/slide\d+\.xml", n) for n in noms) \
                    else "présentation sans aucune diapositive"
            if ext == ".xlsx":
                feuilles = [n for n in noms if n.startswith("xl/worksheets/") and n.endswith(".xml")]
                return None if any(re.search(rb"<v>|<is>", z.read(n)) for n in feuilles) \
                    else "tableau sans aucune case remplie"
            xml = z.read("word/document.xml" if ext == ".docx" else "content.xml").decode("utf-8", errors="ignore")
            if ext == ".ods":
                return None if "<text:p" in xml else "tableau sans aucune case remplie"
            if ext == ".odt":
                xml = xml.split("<office:text", 1)[-1]
            return None if re.sub(r"<[^>]+>", "", xml).strip() else "document sans aucun texte"
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


_AVANT_LE_NOM = Motif(r"(?i).*\b(?:dans|de|du|des|le|la|les|au|aux|a|à|sur|en|vers|fichier|nomme|appele|"
                      r"intitule|sous)\s+(?:l')?|.*[«\"]\s*",
                      r"(?i).*\b(?:in|into|of|the|to|on|as|file|named|called|titled|under)\s+|.*[«\"]\s*")
_FIN_DU_NOM = Motif(r"[.:;!?]\s+(?=\S)|\s+et\s+", r"[.:;!?]\s+(?=\S)|\s+and\s+")
_ENSUITE = Motif(r"(?i)^(?:(?:ensuite|puis|aussi|alors|enfin|maintenant|egalement|également)\s+)+",
                 r"(?i)^(?:(?:then|next|also|finally|now)\s+)+")
_DOSSIER_DE_TRAVAIL = Motif(r"dossier de travail|tout ce que tu produis",
                            r"working folder|work folder|everything you (?:produce|create|make)")


def _nom_seul(trouve):
    """« Ajoute une ligne dans Suivi rayon vrac.xlsx » -> « Suivi rayon vrac.xlsx » : le nom commence apres le dernier
    mot qui l'annonce (dans, de, le, fichier...), ou apres un guillemet. 8u : jamais au-dela d'une fin de phrase
    (« LibreOffice. Redige Bilan.docx ») ni d'un « et » (« le dossier et journal.md »), puis jamais avant le dernier verbe
    de production (« Redige Bilan.docx »)."""
    trouve = _FIN_DU_NOM.split(trouve)[-1]
    # 8w (banc du 06/12 : « garde sa sortie (resultat_vram.txt ») : une parenthese ouvrante non refermee n'appartient
    # pas au nom (« Lettre (copie).docx » reste entier) ; une marque de liste en tete non plus (« a) rapport.docx »)
    if trouve.count("(") > trouve.count(")"):
        trouve = trouve[trouve.rfind("(") + 1:]
    trouve = re.sub(r"^\s*(?:[a-zA-Z0-9]\)|[a-zA-Z0-9]\.\s|-\s)\s*", "", trouve)
    nom = _AVANT_LE_NOM.sub("", trouve).strip(" .'")
    mots = nom.split()
    for i in range(len(mots) - 1, 0, -1):   # « Redige Bilan.docx » -> « Bilan.docx »
        if _PRODUIRE.fullmatch(_simple(mots[i - 1]).lower()):
            nom = " ".join(mots[i:])
            break
    # « ecris ensuite notes.md » -> « notes.md »
    return _ENSUITE.sub("", nom)


def _a_lire(texte, debut):
    """8u : le nom qui commence a debut dans texte est cite pour etre lu (lecture sans production dans sa phrase, ou
    source d'une conversion)."""
    avant = _simple(texte[:debut])
    phrase = re.split(r"[.;!?\n]\s|\n", avant)[-1]
    if _SOURCE_CONVERSION.search(phrase) and not _VERS_FORMAT.search(phrase):
        return True
    lectures = list(_LIRE.finditer(phrase))
    if not lectures:
        return bool(_LU.search(phrase))
    return not _PRODUIRE.search(phrase[lectures[-1].end():])


def _couvre(cible, chemin):
    """8u : un fichier ecrit couvre un livrable si son nom termine le nom attendu, mot entier, sans tenir compte des
    majuscules (« dossier et journal.md » est couvert par journal.md)."""
    nom = os.path.normcase(os.path.basename(chemin)).lower()
    cible = cible.lower()
    if cible.startswith("."):
        return nom.endswith(cible)
    return cible == nom or cible.endswith(" " + nom) or cible.endswith("\\" + nom) or nom.endswith(" " + cible)


def etablir(demande, rapide=False, lecture_seule=False, production=False):
    """Le contrat de la demande. Voie rapide : une ligne (l'objectif), sans livrable a verifier. production : la mission
    produit deja un fichier (une precision « plutot en PDF » n'a pas besoin de verbe)."""
    objectif = " ".join(str(demande or "").split())
    # une piece jointe donnee par l'utilisateur est a lire, jamais un fichier a produire (essai reel du 30/11/2026)
    a_lire = _PIECE_JOINTE.sub(" ", objectif)
    c = {"objectif": objectif, "livrables": [], "interdits": [], "precisions": [], "rapide": bool(rapide)}
    s = _simple(a_lire)
    for genre, libelle, motif in _INTERDITS:
        if motif.search(s):
            c["interdits"].append({"genre": genre, "libelle": libelle})
    if lecture_seule:
        c["interdits"].append({"genre": "ecriture", "libelle": "n'écrire aucun fichier (lecture seule)"})
    if rapide:
        return c
    interdit = {i["genre"] for i in c["interdits"]}
    if (production or _PRODUIRE.search(s)) and not interdit & {"ecriture", "enregistrement"}:
        noms = []
        for m in _NOM_FICHIER.finditer(a_lire):
            nom = _nom_seul(m.group(1))
            # Un nom sans chemin peut encore commencer par « lis » ou « à partir de ».
            # Placer le test juste avant l'extension, au-delà de tous les mots d'introduction.
            if _a_lire(a_lire, m.start(1) + m.group(1).rfind(".")):
                continue
            # 8u : « journal.md » et « dossier et journal.md » ne font qu'un (le plus court reste)
            pareil = next((i for i, n in enumerate(noms) if _couvre(n, nom)), None)
            if pareil is None:
                noms.append(nom)
            elif len(nom) < len(noms[pareil]):
                noms[pareil] = nom
        # 8v (Q1) : la source d'une compression, conversion ou copie qui manque au debut de la mission
        absentes = [(chemin, d, f) for chemin, d, f in _sources(objectif) if not os.path.exists(chemin)]
        c["sources_absentes"] = list(dict.fromkeys(chemin for chemin, _, _ in absentes))
        for nom in noms:
            pos = a_lire.find(nom)
            source = next((ch for ch, d, f in absentes if d <= pos < f and not _couvre(nom, ch)), None)
            c["livrables"].append({"genre": "fichier", "cible": os.path.normcase(os.path.basename(nom)),
                                   "libelle": f"le fichier « {os.path.basename(nom)} » écrit", "source": source})
        types_noms = {os.path.splitext(n)[1].lstrip(".").lower() for n in noms}
        for ext, motif in _TYPES:   # la demande gagne : un type nie (« sans PDF ») n'est jamais attendu (8k)
            # Les extensions des noms ont déjà été classées ci-dessus. « Excel » ou « Word »
            # isolé doit lui aussi appartenir à la partie qui commande une production.
            if ext not in types_noms and any(
                    not _NIE.search(s[:m.start()]) and not _LU.search(s[:m.start()])
                    and not _a_lire(s, m.start()) and not (m.start() and s[m.start()-1] == ".")
                    for m in motif.finditer(s)):
                c["livrables"].append({"genre": "fichier", "cible": "." + ext,
                                       "libelle": f"{_TYPE_LIBELLE[ext]} écrit",
                                       "source": absentes[0][0] if absentes else None})
    if phrase_mail(a_lire) and "envoi" not in interdit:
        adresses = _ADRESSE.findall(a_lire)
        c["livrables"].append({"genre": "mail", "cible": [a.lower() for a in adresses],
                               "libelle": "un mail parti" + (f" vers {', '.join(adresses)}" if adresses else "")})
    if phrase_tache(a_lire):
        c["livrables"].append({"genre": "tache", "cible": None, "libelle": "une tâche planifiée créée"})
    if _DEPLACER.search(s) and _ELEMENTS.search(s) and "deplacement" not in interdit:
        c["livrables"].append({"genre": "deplacement", "cible": None, "libelle": "les éléments déplacés"})
    return c


def phrase_mail(texte):
    """La phrase du texte qui demande un mail, affirmative seulement (8t), ou ""."""
    for p in _PHRASE.findall(str(texte or "")):
        simple = _simple(p)
        if (m := _MAIL.search(simple)) and not _NEGATION.search(simple[max(0, m.start() - 12):m.end()]):
            return " ".join(p.split())
    return ""


def phrase_tache(texte):
    """La phrase du texte qui demande une tache du planificateur d'Agent Local, ou "" (jamais une phrase n8n)."""
    for p in _PHRASE.findall(str(texte or "")):
        simple = _simple(p)
        m = _TACHE.search(simple)
        if not m or _N8N.search(simple) or _NEGATION.search(simple[max(0, m.start() - 12):m.end()]):
            continue
        debut = max(simple.rfind(":", 0, m.start()), simple.rfind(",", 0, m.start())) + 1
        if not _HABITUDE.match(simple[debut:m.start()]):   # « je lis mes mails chaque matin » : une habitude, pas un ordre
            return " ".join(p.split())
    return ""


def preciser(c, texte):
    """Une vraie precision de l'utilisateur (pas un simple accord : l'appelant le verifie) s'ajoute au contrat ; ses
    livrables et ses interdits aussi. Le contrat ne perd jamais rien."""
    texte = " ".join(str(texte or "").split())
    if not c or not texte or texte in c["precisions"]:
        return
    c["precisions"].append(texte)
    ajout = etablir(texte, rapide=c["rapide"], production=prevoit(c, "fichier"))
    for cle in ("livrables", "interdits"):
        for e in ajout[cle]:
            if e not in c[cle]:
                c[cle].append(e)
    for s in ajout.get("sources_absentes", []):   # 8v
        if s not in c.setdefault("sources_absentes", []):
            c["sources_absentes"].append(s)


def sans_rapport(c, texte):
    """8k (30/11/2026) : le texte d'un geste (ses arguments) n'a aucun mot important en commun avec
    le contrat (objectif et precisions de l'utilisateur). Seance du 30/11 : la reflexion, partie sur un bilan de sante pendant
    un resume de mails, preparait une mission Hermes sans rapport."""
    if not c:
        return False
    voulu, geste = _mots(" ".join([c["objectif"], *c["precisions"]])), _mots(texte)
    return bool(voulu and geste) and not voulu & geste


def prevoit(c, genre):
    return bool(c) and any(l["genre"] == genre for l in c["livrables"])


def texte(c):
    """Le contrat pour le modele (message de contexte de la fin : le debut du fil, et la reserve du moteur, ne
    changent pas). La premiere ligne garde la forme d'avant (« LA DEMANDE A LAQUELLE TU REPONDS MAINTENANT »)."""
    lignes = [f"LA DEMANDE A LAQUELLE TU REPONDS MAINTENANT : « {c['objectif'][:500]} »"]
    if c["livrables"]:
        absentes = set(c.get("sources_absentes", []))
        lignes.append("CONTRAT DE LA MISSION, FIXE PAR AGENT LOCAL (verifie par le programme a la fin) : doit exister "
                      + " ; ".join(l["libelle"] + (" (seulement si sa source existe)" if l.get("source") in absentes
                                                   and l.get("source") else "") for l in c["livrables"]) + ".")
        # 8v (decision du 04/12/2026, Q1) : jamais de fichier vide ou de remplacement pour remplir le contrat
        if absentes:
            lignes.append("SOURCE INTROUVABLE AU DEBUT DE LA MISSION : " + " ; ".join(f"« {s} »" for s in absentes)
                          + ". Si tu ne la trouves pas ailleurs, ne cree AUCUN fichier a la place : dis a l'utilisateur que "
                            "c'est impossible et pourquoi.")
        if any(l["genre"] == "fichier" for l in c["livrables"]):
            lignes.append(IMPOSSIBLE_VIDE_VOULU if vide_voulu(c) else IMPOSSIBLE)
    if c["interdits"]:
        lignes.append("INTERDIT PAR L'UTILISATEUR PENDANT CETTE MISSION (verifie par le programme) : "
                      + " ; ".join(i["libelle"] for i in c["interdits"]) + ".")
    if c["precisions"]:
        lignes.append("PRECISIONS DE L'UTILISATEUR (elles s'ajoutent a la demande) : "
                      + " ; ".join(f"« {p[:200]} »" for p in c["precisions"]))
    return "\n".join(lignes)


def affichage(c):
    """Pour le panneau Mission de la fenetre."""
    return {"objectif": c["objectif"], "livrables": [l["libelle"] for l in c["livrables"]],
            "interdits": [i["libelle"] for i in c["interdits"]], "precisions": list(c["precisions"])}


def interdit(c, cle, arguments, mode=""):
    """Le motif du refus si l'action franchit un interdit du contrat (l'ecriture est tenue par la « lecture seule »
    d'agent.py, deja en place), sinon None."""
    if not c or not c["interdits"]:
        return None
    genres = {i["genre"] for i in c["interdits"]}
    commande = str((arguments or {}).get("commande") or (arguments or {}).get("command") or "")
    if "envoi" in genres and _ENVOIS.search(cle):
        return "L'utilisateur a demandé de ne rien envoyer pendant cette mission"
    if "deplacement" in genres and (_DEPLACEMENTS.search(cle) or (cle == "windows__FileSystem" and mode == "move")):
        return "L'utilisateur a demandé de ne rien déplacer pendant cette mission"
    if "lancement" in genres and ((cle == "windows__App" and mode in ("", "launch"))
                                  or ((cle.startswith("terminal__") or cle == "windows__PowerShell")
                                      and _LANCE.search(commande))):
        return "L'utilisateur a demandé de ne rien lancer pendant cette mission"
    return None


_CHEMIN_DE_DOSSIER = re.compile(r"[A-Za-z]:\\[^\n\r\"«»;,]+")


def _dossier_cite(m):
    """Le dossier qui existe derriere un chemin cite (« grande-epreuve (cree-le » -> le dossier grande-epreuve), ou None."""
    chemin = m.strip().rstrip(".) ")
    while chemin and not os.path.isdir(chemin):
        court = chemin.rsplit(" ", 1)[0] if " " in chemin else os.path.dirname(chemin)
        if court == chemin:
            break
        chemin = court.rstrip(".) ")   # Windows dit qu'un dossier « x. » existe : le point de fin de phrase reste
    return chemin if chemin and os.path.isdir(chemin) else None


def _dossiers_de_travail(c, ecrits):
    """8u : les dossiers ou chercher un livrable non vu ecrit : ceux des fichiers ecrits et ceux que la demande nomme."""
    dossiers = {os.path.dirname(f) for f in ecrits}
    dossiers.update(d for m in _CHEMIN_DE_DOSSIER.findall(" ".join([c["objectif"], *c["precisions"]]))
                    if (d := _dossier_cite(m)))
    return dossiers


def destinations(c):
    """8w (banc du 06/12 : brouillons et script d'aide ecrits dans le « dossier de travail unique » signales hors
    contrat) : les dossiers que la demande designe comme destination, c'est-a-dire cites dans une ligne qui fait produire
    (« cree-le », « enregistre dans ») ou qui parle d'un dossier de travail. Ce qui y est ecrit n'est jamais hors contrat."""
    dossiers = set()
    for ligne in "\n".join([c["objectif"], *c["precisions"]]).splitlines():
        simple = _simple(ligne).lower()
        if not (_PRODUIRE.search(simple) or _DOSSIER_DE_TRAVAIL.search(simple)):
            continue
        dossiers.update(os.path.normcase(d).rstrip("\\") for m in _CHEMIN_DE_DOSSIER.findall(ligne)
                        if (d := _dossier_cite(m)))
    return dossiers


class Manque(str):
    """Un manque du contrat ; `vide` : un fichier attendu vide ou factice (8v), relu par le rapport du soir."""

    def __new__(cls, texte, vide=False):
        m = super().__new__(cls, texte)
        m.vide = vide
        return m


def verifier(c, gestes, fichiers_ecrits, debut, de_la_mission=()):
    """(manques, hors_contrat, a_verifier) a la fin de la mission. gestes : [(nom, ok, arguments)] de la mission ;
    fichiers_ecrits : chemins (normcase) vraiment ecrits ; debut : heure de debut. 8u : un fichier VU ecrit pendant
    cette mission (de_la_mission) compte quelle que soit sa date (une copie garde la date d'origine : la copie
    d'AGENTS.md du 03/12 n'etait ni trouvee ni signalee) ; la date ne trie que ceux de la mission d'avant. Un livrable
    non vu ecrit mais present dans un dossier de travail est « a verifier », pas « manque »."""
    if not c or c["rapide"]:
        return [], [], []
    mission = {os.path.normcase(f) for f in de_la_mission}
    ecrits = [f for f in fichiers_ecrits if os.path.exists(f)
              and (os.path.normcase(f) in mission or os.path.getmtime(f) >= debut - 2)]
    manques, couverts, doutes = [], set(), []
    impossible, vide_ok = set(impossibles(c)), vide_voulu(c)
    for l in c["livrables"]:
        if l["genre"] == "fichier":
            cible = l["cible"]
            trouves = [f for f in ecrits if _couvre(cible, f)]
            couverts.update(trouves)
            # 8v : un fichier attendu vide ou factice ne remplit pas le contrat (sauf fichier vide voulu par l'utilisateur)
            vides = [] if vide_ok else [(f, r) for f in trouves if (r := fichier_vide(f))]
            if trouves and len(vides) == len(trouves):
                manques.extend(Manque(f"un vrai contenu dans « {os.path.basename(f)} » ({r} : un fichier vide ne "
                                      "remplace pas le travail demandé)", vide=True) for f, r in vides)
            elif not trouves and l.get("source") in impossible and l.get("source"):
                pass   # 8v (Q3) : source introuvable du debut a la fin, rien ecrit : l'echec dit est la bonne reponse
            elif not trouves:
                present = None if cible.startswith(".") else next(
                    (os.path.join(d, n) for d in _dossiers_de_travail(c, ecrits) if os.path.isdir(d)
                     for n in os.listdir(d) if _couvre(cible, n)), None)
                if present and os.path.getmtime(present) >= debut - 2:
                    pass   # 8w : ecrit depuis le debut de la mission (commande PowerShell, chemin relatif) : fait
                elif present:
                    doutes.append(f"{l['libelle'].replace(' écrit', '')} existe ({present}), mais je ne l'ai pas vu "
                                  "écrit pendant cette mission")
                else:
                    manques.append(f"{l['libelle']} (aucun fichier de ce genre n'a été écrit)")
        elif l["genre"] == "mail":
            partis = [a for n, ok, a in gestes if ok and n.endswith("__send_email")]
            vers = " ".join(str(a.get(k, "")) for a in partis for k in ("recipients", "to", "cc")).lower()
            if not partis:
                manques.append("un mail parti (aucun envoi n'a réussi)")
            elif l["cible"] and not all(a in vers for a in l["cible"]):
                manques.append(f"{l['libelle']} (le mail est parti vers une autre adresse)")
        elif l["genre"] == "tache":
            titres = {str(a.get("titre", "")).strip().lower() for n, ok, a in gestes
                      if ok and n == "planificateur__planifier_tache"}
            dans_la_liste = titres and {t["titre"].strip().lower() for t in planificateur.lister()} & titres
            if not dans_la_liste and not any(ok and n == "planificateur__lancer_tache" for n, ok, _ in gestes):
                manques.append("une tâche planifiée créée (aucune n'est dans la liste du planificateur)")
        elif l["genre"] == "deplacement":
            if not any(ok and (_DEPLACEMENTS.search(n) or (n == "windows__FileSystem" and a.get("mode") == "move"))
                       for n, ok, a in gestes):
                manques.append("les éléments déplacés (aucun déplacement n'a réussi)")
    lieux = destinations(c)
    hors = [f for f in ecrits if f not in couverts
            and not any(os.path.normcase(f).startswith(d + "\\") for d in lieux)]
    return manques, hors, doutes
