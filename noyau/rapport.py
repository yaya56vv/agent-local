"""Le rapport de defauts du soir.

Chaque soir a 21 h 30 (fenetre ouverte), et au lancement suivant pour un soir manque, le PROGRAMME ecrit
Documents\\Agent Local\\rapports\\AAAA-MM-JJ.md : un resume chiffre de la journee, puis chaque mission qui a eu un
probleme (inachevee, faux succes attrape, contradiction du relecteur, boucle arretee, accord repete, outil en erreur,
pause de chauffe, reponse hors sujet...), avec l'heure, la demande en une ligne, le symptome, deux ou trois lignes de
journal et une piste quand elle est evidente. Aucun modele : la carte graphique n'est jamais reveillee pour cela.

Le rapport peut etre lu par un assistant dans le cloud. Filtre par LISTE BLANCHE : il ne contient que des textes
ecrits par le programme, des noms d'outils et de fiches, et la demande passee au filtre (`neutre`) ; jamais un resultat
d'outil, un contenu de mail ou de courrier. Une demande personnelle (mails, courrier, sante, argent, identite) devient
« (demande personnelle : ...) ». Tout nombre de deux chiffres ou plus, toute adresse, tout telephone, tout chemin, tout
nom de fichier et tout nom propre inconnu sont retires.
"""
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

import etats
import etiquettes
import memoire
import moteurs
import reglages
from competences import _simple
from mcp_cloud import _masquer

HEURE = (21, 30)
JOURS_RATTRAPES = 7   # au lancement : les soirs manques de la semaine
JOURNAL = reglages.DONNEES / "journal.jsonl"

# ---------- le filtre de vie privee ----------
_FICHIER = re.compile(r"[\w()' .-]{0,80}\.(?:docx?|xlsx?|odt|ods|csv|txt|md|pdf|pptx?|odp|zip|7z|png|jpe?g|json|py|"
                      r"ps1|exe|msi|html?)\b", re.I)
_MONTANT = re.compile(r"\d[\d\s.,]*\s?(?:€|\$|euros?)", re.I)
_CHIFFRES = re.compile(r"\d{2,}")
_URL = re.compile(r"https?://([^/\s'\"]+)\S*")   # une adresse web : seulement le nom du site
_MOT = re.compile(r"\b[A-ZÀ-Ý][\w'’-]+")
# Noms qu'Agent Local emploie lui-meme (logiciels, services) : gardes tels quels ; tout autre nom propre est retire
SURS = {"agent", "local", "word", "excel", "pdf", "calc", "libreoffice", "telegram", "gmail", "yahoo", "windows",
        "chrome", "bloc-notes", "notepad", "paint", "qwen", "ninfer", "n8n", "internet", "wikipedia", "stirling",
        "docker", "hermes", "powershell", "openrouter", "explorateur", "documents", "bureau",
        "telechargements", "images", "musique", "videos", "outlook", "firefox", "edge", "google", "kiwix", "whisper",
        # mots courants qu'une phrase du programme ou d'un outil met en tete (ce ne sont pas des noms)
        "erreur", "error", "refus", "rien", "aucun", "aucune", "reparation", "d'agent", "le", "la", "les", "un", "une",
        "des", "ce", "cette", "il", "elle", "je", "tu", "on", "nous", "vous", "page", "fichier", "dossier", "outil",
        "notes", "mission", "etape", "attendue", "accord", "pendant", "avant", "apres", "pas", "ne", "si", "dis",
        "verification", "controle", "lecture", "seule", "yes", "no", "file", "not", "found", "client", "server"}
# Ce qui rend une demande personnelle : elle n'est jamais recopiee, seulement sa categorie
_CATEGORIES = (("mails", re.compile(r"\b(e-?mails?|mails?|courriels?|boite de reception|gmail|yahoo)\b")),
               ("courrier", re.compile(r"\b(courriers?|lettres?|formulaires?|france travail|caf|impots?|"
                                       r"administration|dossier|attestation|contrat)\b")),
               ("santé", re.compile(r"\b(sante|medec\w*|medic\w*|malad\w*|docteur|hopital|soins?|ordonnance|"
                                    r"mutuelle|pharmac\w*|rendez-vous medical)\b")),
               ("argent", re.compile(r"\b(banques?|bancaires?|comptes?|argent|salaire|allocations?|factures?|"
                                     r"paiements?|budget|depenses?|impayes?|rib|iban|euros?)\b")),
               ("identité", re.compile(r"\b(adresse|telephone|identite|passeport|permis|naissance|famille)\b")))
_OUTILS_PERSONNELS = re.compile(r"^(gmail|yahoo)__|^pdf__lire_pdf$")


def categorie_personnelle(demande, outils=()):
    """La categorie personnelle de la demande (mails, courrier, sante, argent, identite), sinon None."""
    s = _simple(demande)
    if any(o.startswith(("gmail__", "yahoo__")) for o in outils):
        return "mails"
    if any(_OUTILS_PERSONNELS.search(o) for o in outils):   # un PDF lu : souvent un courrier
        return "courrier"
    for nom, motif in _CATEGORIES:
        if motif.search(s):
            return nom
    if memoire.personnel(demande):
        return "santé, identité ou banque"
    return None


def neutre(texte, limite=140):
    """Un texte sans donnee personnelle : adresses, telephones et chemins masques, fichiers, montants, nombres de deux
    chiffres ou plus et noms propres inconnus retires."""
    t = _URL.sub(r"[site \1]", " ".join(str(texte or "").split()))
    t = _masquer(t)[0]
    t = re.sub(r"\[(CHEMIN|ADRESSE|TELEPHONE)_\d+\]", lambda m: f"[{m.group(1).lower()}]", t)
    t = _FICHIER.sub(" [fichier]", t)
    t = _MONTANT.sub("[montant]", t)
    t = _CHIFFRES.sub("#", t)
    t = _MOT.sub(lambda m: m.group(0) if _simple(m.group(0)).strip("'’-") in SURS else "[nom]", t)
    t = " ".join(t.split())
    return t[:limite] + ("…" if len(t) > limite else "")


def demande_neutre(demande, outils=()):
    cat = categorie_personnelle(demande, outils)
    if cat:
        return f"(demande personnelle : {cat})"
    texte = re.sub(r"^\[(Tache planifiee|Mission automatique lancee par n8n)[^\]]*\]\s*", "", str(demande or ""))
    premier, _, reste = texte.strip().partition(" ")
    return neutre(premier.lower() + " " + reste, 120)   # le premier mot est un verbe (« Crée ») : jamais un nom


# ---------- les missions du jour ----------
# Seance 6f : le symptome vient du genre que le programme a enregistre (alertes de mission__bilan), jamais du texte
# des notes, qui change avec la langue. Les missions d'avant la 6f n'ont pas ces genres : leurs symptomes manquent.
_PISTE_FAUX_SUCCES = "le modèle annonce avant de vérifier : voir la fiche suivie ou le détecteur de faux succès"
_ALERTES = {   # genre : (symptome, piste)
    etiquettes.ALERTE_FAUX_ACTION: ("faux succès attrapé (action annoncée sans preuve)", _PISTE_FAUX_SUCCES),
    etiquettes.ALERTE_FAUX_FICHIER: ("fichier annoncé qui n'existait pas", None),
    etiquettes.ALERTE_FAUX_CARNET: ("carnet annoncé sans écriture", None),
    etiquettes.ALERTE_FAUX_PROMESSE: ("geste promis sans outil appelé (rappel du programme)", None),
    etiquettes.ALERTE_FAUX_REGLE: ("règle durable non notée au carnet (rappel du programme)", None),
    etiquettes.ALERTE_REDITE: ("réponse qui redisait la mission précédente", None),
    etiquettes.ALERTE_ETAPE_OUBLIEE: ("étape de fiche oubliée (rappel du programme)", None),
    etiquettes.ALERTE_PLAN: ("plan non terminé (rappel du programme)", None),
    etiquettes.ALERTE_HORS_SUJET: ("réponse hors sujet (rappel du programme)",
                              "relire le contrat de la mission ; la fiche lue correspondait-elle ?"),
    etiquettes.ALERTE_RELECTEUR: ("contradiction relevée par le relecteur", None),
    etiquettes.ALERTE_REGLE_RELUE: ("règle durable non respectée (relecture)", None),
    etiquettes.ALERTE_DONNEES: ("données sans source (relecture ciblée)", None),
    etiquettes.ALERTE_INACHEVEE: ("mission inachevée", None),
    etiquettes.ALERTE_A_VERIFIER: ("point laissé « à vérifier » par le programme (8u)", None),
    etiquettes.ALERTE_FICHIER_VIDE: ("fichier attendu vide ou factice (8v)", None),
    etiquettes.ALERTE_BOUCLE: ("boucle arrêtée par le programme", None),
    etiquettes.ALERTE_PROMESSE: ("geste promis jamais fait (8m)", None),
    etiquettes.ALERTE_CLOUD: ("relecture du cloud non suivie (8w)", None),
    etiquettes.ALERTE_CONTREDITE: ("contradiction maintenue après relecture", None),
    etiquettes.ALERTE_CORRIGE: ("faux succès corrigé par le programme", None),
    etiquettes.ALERTE_CONTREDIT: ("faux succès contredit", None),
    etiquettes.ALERTE_NEGATION: ("constat négatif faux corrigé", None),
    etiquettes.ALERTE_NON_VERIFIE: ("donnée sans source laissée (non vérifié)", None),
    etiquettes.ALERTE_HORS_SUJET_MAINTENU: ("réponse hors sujet", None),
    etiquettes.ALERTE_PANNE: ("panne répétée (réparation ciblée à sa limite)", None),
    etiquettes.ALERTE_REGLE: ("règle durable non respectée", None),
    etiquettes.ALERTE_EN_ATTENTE: ("action restée en attente de ton accord", None),
    etiquettes.ALERTE_IMAGE: ("valeurs d'une image non retrouvées par la lecture du texte (8l)", None),
}


def _extra(ligne):
    try:
        return json.loads(ligne["extra"]) if ligne["extra"] else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _missions(messages):
    """Les missions : chaque demande de l'utilisateur (message user sans marque interne) jusqu'a la suivante, par conversation."""
    missions, en_cours = [], {}
    for m in messages:
        extra = _extra(m)
        if m["role"] == "user" and not extra.get("interne") and not extra.get("image") and (m["contenu"] or "").strip():
            en_cours[m["conversation_id"]] = {"debut": m["ts"], "demande": m["contenu"], "messages": [],
                                              "conversation": m["conversation_id"]}
            missions.append(en_cours[m["conversation_id"]])
        elif m["conversation_id"] in en_cours:
            en_cours[m["conversation_id"]]["messages"].append((m, extra))
    for i, mi in enumerate(missions):
        suivante = next((x["debut"] for x in missions[i + 1:] if x["conversation"] == mi["conversation"]), None)
        mi["fin"] = suivante or (mi["messages"][-1][0]["ts"] if mi["messages"] else mi["debut"])
    return missions


def _examiner(mi, journal, chauffes):
    """(symptomes, lignes de journal, pistes, outils) d'une mission : textes du programme seulement."""
    appels, symptomes, lignes, pistes, accords = {}, [], [], [], Counter()
    for m, extra in mi["messages"]:
        for a in extra.get("tool_calls") or []:
            appels[a["id"]] = a["function"]["name"]
    outils = list(dict.fromkeys(appels.values()))
    for m, extra in mi["messages"]:
        if m["role"] == "tool":
            nom = appels.get(extra.get("tool_call_id"), "outil")
            if extra.get("accord"):
                accords[nom] += 1
            # 8q : l'etat fixe par le programme (marque du carnet, ou a defaut le texte)
            message = {"content": m["contenu"], **({"etat": extra["etat"]} if extra.get("etat") else {})}
            etiquette = "geste à vérifier" if etats.etat(message) == "a_confirmer" else {
                "erreur": "outil en erreur", "refus": "action refusée", "etape": "étape de fiche sautée"}.get(
                etats.cause(message))
            if etiquette:
                symptomes.append(f"{etiquette} ({nom})")
                lignes.append(f"`{nom}` → {neutre((m['contenu'] or '').strip(), 110)}")
    for nom, n in accords.items():
        if n >= 2:
            symptomes.append(f"accord demandé {n} fois ({nom})")
    for e in journal:
        if mi["debut"] <= e.get("quand", "") < mi["fin"] or (mi["debut"] <= e.get("quand", "") and mi["fin"] == mi["debut"]):
            outil = str(e.get("outil", ""))
            if outil == "relecture__ecartee":
                symptomes.append("relecture écartée (réponse d'avant gardée)")
                lignes.append(f"`relecture__ecartee` → {neutre(str((e.get('arguments') or {}).get('raison', '')))}")
            elif outil == "mission__bilan":
                a = e.get("arguments") or {}
                for manque in a.get("manques") or []:
                    symptomes.append(f"contrat non tenu : {neutre(manque, 80)}")
                for g, _, o in a.get("relecteur") or []:
                    symptomes.append(f"relecteur : phrase {g.replace('_', ' ')}" + (f" ({o})" if o else ""))
                for alerte in a.get("alertes") or []:
                    genre = etiquettes.ALERTE_RELECTEUR if alerte.startswith(etiquettes.ALERTE_RELECTEUR + " :") else alerte
                    symptome, piste = _ALERTES.get(genre, (None, None))
                    if symptome:
                        symptomes.append(symptome)
                    if piste:
                        pistes.append(piste)
                if a.get("hors_contrat"):
                    symptomes.append("fichier écrit hors contrat")
            elif outil == "mission__arretee":
                symptomes.append("mission arrêtée par toi")
            elif outil == "moteur__relance":
                symptomes.append("moteur relancé pendant la mission")
    for c in chauffes:
        if mi["debut"] <= c["quand"] < mi["fin"] and (c["pauses"] or 0) > 0:
            symptomes.append(f"pause de chauffe ({round(c['pauses'])} s, mémoire à {round(c['memoire'] or 0)} °C)")
            pistes.append("mission lourde pour la carte graphique : réflexion plus courte ou travail découpé")
    fiches = [json.loads(a.get("function", {}).get("arguments") or "{}").get("nom")
              for m, extra in mi["messages"] for a in extra.get("tool_calls") or []
              if a["function"]["name"] == "competences__lire_competence"]
    fiches = [f for f in fiches if f and re.fullmatch(r"[a-z0-9-]{3,60}", f)]
    if fiches and any(s.startswith(("faux succès", "étape de fiche", "réponse hors sujet")) for s in symptomes):
        pistes.append(f"fiche suivie : « {fiches[-1]} » (à revoir)")
    erreurs = Counter(s for s in symptomes if s.startswith("outil en erreur"))
    for s, n in erreurs.items():
        if n >= 2:
            pistes.append(f"{s} {n} fois : vérifier les paramètres donnés à l'outil")
    return list(dict.fromkeys(symptomes)), lignes[:3], list(dict.fromkeys(pistes)), outils


def _journal_du(jour):
    if not JOURNAL.exists():
        return []
    entrees = []
    with open(JOURNAL, encoding="utf-8") as j:
        for ligne in j:
            if ligne.startswith('{"quand": "' + jour):
                try:
                    entrees.append(json.loads(ligne))
                except json.JSONDecodeError:
                    pass
    return entrees


_REQUETE = re.compile(r"req#\d+ done \| openai-chat \| .*?\| prompt ([\d,]{1,12}) \| .*?"
                       r"\| cache ([\d,]{1,12}) .*?\| TTFT (\d{1,8}(?:\.\d+)?)\s*(ms|s)\b")


def ligne_reprise(jour, journal=None):
    """Journaux encore disponibles, essais inclus. Une lecture à froid n'est pas forcément une panne."""
    delais = {False: [], True: []}
    refus = 0
    for chemin in (journal or moteurs.JOURNAUX["ninfer"],):
        try:
            with Path(chemin).open(encoding="utf-8", errors="replace") as f:
                for ligne in f:
                    if not ligne.startswith(jour + " "):
                        continue
                    refus += "checkpoint not kept |" in ligne
                    if m := _REQUETE.search(ligne):
                        taille, repris, delai, unite = m.groups()
                        if not all(x.replace(",", "").isdigit() for x in (taille, repris)):
                            continue
                        n, k = (int(x.replace(",", "")) for x in (taille, repris))
                        if 0 <= k <= n and n:
                            delais[k > 0].append(float(delai) / (1000 if unite == "ms" else 1))
        except (OSError, ValueError):
            continue
    groupes = [f"{len(t)} {'avec' if reprise else 'sans'} reprise ({median(t):.2f} s)"
               for reprise, t in delais.items() if t]
    if groupes:
        return ("- ninfer, journaux disponibles, essais inclus. Délai médian jusqu'au premier jeton, "
                + ", ".join(groupes) + f". Points de reprise non conservés : {refus}.")


_SORTES_DE_TOURS = (("depart", "départ"), ("apres_outil", "après un outil"), ("rattrapage", "après une erreur ou un refus"),
                    ("relance", "relance du programme"), ("relecture", "relecture"), ("image", "après une image"),
                    ("consigne", "après un message de l'utilisateur"))


def _s(x):
    return f"{x:.0f} s"


def ou_part_le_temps(journal):
    """9M (Q1.1, Q3.3) : le chronometre des missions du jour (cle « temps » des lignes mission__bilan) et le demarrage
    des serveurs (demarrage__branchement). Seulement des durees, des comptes et des noms d'outils ou de serveurs."""
    temps = [(e.get("arguments") or {}) for e in journal if e.get("outil") == "mission__bilan"]
    mesures = [(b.get("voie"), b["temps"]) for b in temps if isinstance(b.get("temps"), dict)]
    lignes = []
    if mesures:
        total = sum(t.get("total", 0) for _, t in mesures) or 1
        parts = {k: sum(t.get(k, 0) for _, t in mesures) for k in
                 ("modele", "outils", "programme", "attente_utilisateur", "pauses_chauffe")}
        lignes.append(f"- {len(mesures)} mission(s) mesurée(s), {_s(total)} en tout : modèle {_s(parts['modele'])} "
                      f"({100 * parts['modele'] / total:.0f} %), outils {_s(parts['outils'])} "
                      f"({100 * parts['outils'] / total:.0f} %), programme {_s(parts['programme'])} "
                      f"({100 * parts['programme'] / total:.0f} %), attente de l'utilisateur {_s(parts['attente_utilisateur'])}, "
                      f"pauses de chauffe {_s(parts['pauses_chauffe'])}")
        tours = Counter(), Counter()
        for _, t in mesures:
            for sorte, (n, s) in (t.get("tours") or {}).items():
                tours[0][sorte] += n
                tours[1][sorte] += s
        if tours[0]:
            lignes.append("- Tours du modèle : " + " ; ".join(
                f"{nom} {tours[0][k]} ({_s(tours[1][k])})" for k, nom in _SORTES_DE_TOURS if tours[0][k]))
        outils = Counter()
        for _, t in mesures:
            outils.update(t.get("par_outil") or {})
        if outils:
            lignes.append("- Outils les plus longs : " + ", ".join(f"`{o}` {_s(s)}" for o, s in outils.most_common(5)))
        relances = Counter()
        for _, t in mesures:
            relances.update(t.get("relances") or {})
        ecarts = {k: sum(t.get(k, 0) for _, t in mesures) for k in ("refus", "deja_fait", "erreurs")}
        if relances or any(ecarts.values()):
            lignes.append("- Relances du programme : " + (" ; ".join(f"{k} × {n}" for k, n in relances.most_common())
                                                         or "aucune")
                          + f" ; résultats REFUS {ecarts['refus']}, DEJA FAIT {ecarts['deja_fait']}, "
                            f"ERREUR {ecarts['erreurs']}")
        if (directes := [t for voie, t in mesures if voie == "directe"]):
            lignes.append(f"- Réponses directes (sans le modèle) : {len(directes)}, "
                          f"{max(t.get('total', 0) for t in directes):.1f} s au plus".replace(".", ","))
    for e in journal:
        if e.get("outil") == "demarrage__branchement":
            a = e.get("arguments") or {}
            lents = sorted((a.get("serveurs") or {}).items(), key=lambda x: -x[1])[:3]
            lignes.append(f"- Démarrage de {e['quand'][11:16]} : serveurs branchés en {_s(a.get('total', 0))}"
                          + (" ; les plus lents : " + ", ".join(f"{n} {_s(s)}" for n, s in lents) if lents else ""))
    return lignes


def contenu(jour):
    """Le texte du rapport du jour (AAAA-MM-JJ), ou None s'il n'y a eu aucune mission."""
    with memoire.connexion() as c:
        messages = c.execute("SELECT conversation_id, role, contenu, extra, ts FROM messages WHERE ts LIKE ? "
                             "ORDER BY id", (jour + "%",)).fetchall()
        try:
            chauffes = [dict(r) for r in c.execute("SELECT quand, travail, memoire, pauses FROM chauffe WHERE quand "
                                                   "LIKE ? ORDER BY quand", (jour + "%",))]
        except Exception:
            chauffes = []
    missions = _missions(messages)
    if not missions:
        return None
    journal = _journal_du(jour)
    problemes, sortes = [], Counter()
    for mi in missions:
        symptomes, lignes, pistes, outils = _examiner(mi, journal, chauffes)
        if symptomes:
            problemes.append((mi, symptomes, lignes, pistes, outils))
            sortes.update(s.split(" (")[0].split(" :")[0] for s in symptomes)
    chauffe_max = max((c["memoire"] or 0 for c in chauffes), default=0)
    j = datetime.strptime(jour, "%Y-%m-%d")
    sortie = [f"# Rapport de défauts d'Agent Local — {j:%d/%m/%Y}", "",
              "Écrit par le programme, sans le modèle. Aucun contenu de mail, de courrier ni de fichier ; les "
              "demandes personnelles sont remplacées par leur catégorie.", "",
              "## Résumé", "",
              f"- Missions : {len(missions)} ; sans problème relevé : {len(missions) - len(problemes)} ; "
              f"avec problème : {len(problemes)}",
              f"- Chauffe maximale de la mémoire de la carte graphique : {round(chauffe_max)} °C" if chauffe_max else
              "- Chauffe : aucune mesure ce jour-là"]
    if sortes:
        sortie.append("- Problèmes par sorte : " + " ; ".join(f"{s} × {n}" for s, n in sortes.most_common()))
    gestes = Counter()   # 8q : l'etat de chaque geste, compte par la ligne mission__bilan de chaque mission
    for e in journal:
        if e.get("outil") == "mission__bilan":
            gestes.update((e.get("arguments") or {}).get("gestes") or {})
    if gestes:
        sortie.append(f"- Gestes : {etats.en_mots(gestes)}")
    refus = Counter(str(e["outil"])[7:].replace("_", " ") for e in journal   # 8t (Q8) : refus decides par Agent Local
                    if str(e.get("outil", "")).startswith("refus__") and e.get("mission") != "temoin")
    if refus:
        sortie.append("- Refus du programme : " + " ; ".join(f"{s} × {n}" for s, n in refus.most_common()))
    if reprise := ligne_reprise(jour):
        sortie.append(reprise)
    verifs = [e.get("arguments") or {} for e in journal if e.get("outil") == "mission__verif_cloud"]
    if verifs:   # 8w : la verification finale par le cloud des missions importantes
        faites = [v for v in verifs if v.get("issue") == "fait"]
        sortie.append(f"- Vérifications par le cloud : {len(faites)} faite(s), "
                      f"{sum(int(v.get('points') or 0) for v in faites)} point(s) relevé(s), coût "
                      f"{sum(float(v.get('cout') or 0) for v in verifs):.3f} $"
                      + (f", {len(verifs) - len(faites)} non faite(s)" if len(verifs) > len(faites) else ""))
    if (temps := ou_part_le_temps(journal)):   # 9M (Q1.1)
        sortie += ["", "## Où part le temps", ""] + temps
    sortie += ["", "## Missions à problème", ""] if problemes else ["", "Aucune mission à problème."]
    for mi, symptomes, lignes, pistes, outils in problemes:
        sortie.append(f"### {mi['debut'][11:16]} — {demande_neutre(mi['demande'], outils)}")
        sortie.append("")
        sortie += [f"- Symptôme : {s}" for s in symptomes]
        if outils:
            sortie.append("- Outils : " + ", ".join(f"`{o}`" for o in outils[:12]))
        sortie += [f"- Journal : {l}" for l in lignes]
        sortie += [f"- Piste : {p}" for p in pistes]
        sortie.append("")
    return "\n".join(sortie).rstrip() + "\n"


def ecrire(jour, dossier):
    """Ecrit le rapport du jour ; rend son chemin, ou None s'il n'y avait aucune mission."""
    texte = contenu(jour)
    if texte is None:
        return None
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"{jour}.md"
    temporaire = chemin.with_suffix(".tmp")
    temporaire.write_text(texte, encoding="utf-8")
    os.replace(temporaire, chemin)
    return str(chemin)


def a_ecrire(dossier, maintenant=None):
    """Les jours dont le rapport manque : aujourd'hui apres 21 h 30, et les soirs manques des 7 derniers jours (Agent
    Local ferme a 21 h 30 : rattrapes au lancement suivant)."""
    maintenant = maintenant or datetime.now()
    jours = [(maintenant.date() - timedelta(days=n)).isoformat() for n in range(JOURS_RATTRAPES, 0, -1)]
    if (maintenant.hour, maintenant.minute) >= HEURE:
        jours.append(maintenant.date().isoformat())
    return [j for j in jours if not (Path(dossier) / f"{j}.md").exists()]


def ecrire_les_manquants(dossier, maintenant=None, deja=None):
    """Ecrit les rapports qui manquent (un jour sans mission n'en a pas) ; rend les chemins ecrits. deja : jours deja
    regardes depuis le lancement, pour qu'un jour sans mission ne soit pas relu toutes les 30 secondes."""
    if not dossier:
        return []
    ecrits = []
    for j in a_ecrire(dossier, maintenant):
        if deja is not None:
            if j in deja:
                continue
            deja.add(j)
        if (c := ecrire(j, dossier)):
            ecrits.append(c)
    return ecrits
