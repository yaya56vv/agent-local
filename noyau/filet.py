"""Le filet de securite d'Agent Local (12/11/2026).

Avant chaque action qui modifie des fichiers, une copie de chaque fichier vise est rangee dans UN seul dossier
(donnees/copies), jamais a cote des fichiers de l'utilisateur. La marche arriere remet les fichiers dans leur etat
d'avant une mission ou un tour ; un fichier cree depuis part a la Corbeille.
Regles : copies gardees 7 jours, fichiers de plus de 50 Mo jamais copies (l'agent demande alors l'accord de l'utilisateur),
dossier plafonne a 5 Go (les copies les plus anciennes partent d'abord). Nettoyage a chaque lancement.
"""
import fnmatch
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from langue import t as tr

import etats
import etiquettes

DOSSIER = Path(__file__).parent / "donnees" / "copies"
TAILLE_MAX_FICHIER = 50 * 2**20
TAILLE_MAX_DOSSIER = 5 * 2**30
JOURS_GARDES = 7


def chemins(valeur):
    """Les chaines des arguments qui ressemblent a un chemin Windows (casse d'origine conservee)."""
    if isinstance(valeur, str):
        if len(valeur) <= 2 or "\n" in valeur:
            return
        v = valeur.replace("/", "\\")   # « \\/serveur » ou « /\\serveur » : classes une fois les barres ramenees
        if v[1:3] == ":\\":
            yield os.path.abspath(v)
        elif re.match(r"\\\\(?!\s)|\\\?|[A-Za-z]:(?![\\\s])", v) or (
                re.match(r"[A-Za-z]:\s|\\\\\s", v) and "\\" in v[2:]):
            # 1.2.2 : chemin reseau ou de peripherique (\\\\…, \\??\\…) ou relatif a un lecteur (« C:dossier ») :
            # rendu tel quel, le garde-fou 1 le ramene a « X:\\… » ou le refuse par defaut.
            # 1.2.3 : suivi d'un espace et sans aucune barre ensuite, c'est un texte (« A: rendez-vous », « \\\\ note ») ;
            # avec une barre (« C: \\..\\..\\x »), Windows le lit comme un chemin : refuse par defaut
            yield valeur
        elif v[0] == "\\" and v[1] != "\\":
            # chemin depuis la racine du lecteur courant (« \\Users\\… », « /Users/… ») : compte s'il mene a un dossier
            # qui existe sur ce lecteur LOCAL (« /webhook/abc » d'une adresse n'est pas un chemin) ; jamais de test
            # d'existence sur un chemin reseau
            plein = os.path.abspath(v)
            if plein[1:3] != ":\\":
                yield valeur
            elif os.path.exists(os.path.join(plein[:3], plein[3:].split("\\")[0])):
                yield plein
    elif isinstance(valeur, dict):
        for v in valeur.values():
            yield from chemins(v)
    elif isinstance(valeur, list):
        for v in valeur:
            yield from chemins(v)


def _nom_court(chemin):
    """Nom court Windows (8.3) d'un dossier, ex. C:\\Users\\NOM\\DOCUME~1\\AGENTL~1 ; "" s'il n'existe pas."""
    try:
        import ctypes
        tampon = ctypes.create_unicode_buffer(1024)
        return tampon.value if ctypes.windll.kernel32.GetShortPathNameW(str(chemin), tampon, 1024) else ""
    except Exception:
        return ""


def _normaliser(texte):
    """Texte libre en minuscules, variables du profil remplacees, barres et espaces ramenes a une seule forme."""
    profil = os.environ.get("USERPROFILE", "").lower()
    # 1.2.2 : un accent ecrit en deux caracteres (e + accent) est ramene a sa forme habituelle
    t = unicodedata.normalize("NFC", str(texte or "")).lower().replace("/", "\\")
    for forme in ("${env:userprofile}", "$env:userprofile", "%userprofile%", "${home}", "$home",
                  "%homedrive%%homepath%"):
        t = t.replace(forme, profil)
    t = t.replace("%homepath%", profil[2:])
    t = " ".join(t.replace("~\\", profil + "\\").split())   # ~\ en debut de chemin ; espaces repetes ramenes a un seul
    while "\\\\" in t:
        t = t.replace("\\\\", "\\")
    return t


# Commande qui descend dans les sous-dossiers : -Recurse (et ses abreviations), -Depth, dir /s, tree ; et une archive
# (7z a / u, Compress-Archive), qui emporte tout un dossier source meme sans -r (reparation 8, 29/11/2026)
_RECURSIF = re.compile(r"(?<![\w-])(-r|-re|-rec\w*|-depth|/s)(?![\w-])|(?<![\w-])tree(\.com)?(?![\w-])"
                       r"|\b7z(?:\.exe)?['\"]?\s+[au]\b|\bcompress-archive\b", re.IGNORECASE)


def recursion_au_dessus(texte, zones, dossier):
    """Zone interdite traversee par une commande recursive lancee au-dessus d'elle, ou None (renforcement du
    28/11/2026 : Get-ChildItem sur le dossier personnel -Recurse passait sans accord et descendait dans une zone interdite). Sans
    chemin complet dans la commande, c'est le dossier de travail qui compte (par defaut le dossier personnel)."""
    if not _RECURSIF.search(str(texte or "")):
        return None
    t = _normaliser(texte)
    cites = [re.split(r"\s+[-\\]", c)[0].strip(" .") for c in re.findall(r"[a-z]:\\[^'\";|,\n)]*|[a-z]:(?=[\s'\"]|$)", t)]
    for c in cites or [os.path.normcase(os.path.abspath(dossier))]:
        c = re.split(r"[*?\[]", c)[0].rstrip("\\")   # « Documents\* » descend dans tout Documents
        for z in zones:
            if os.path.normcase(os.path.abspath(z)).startswith(c + "\\"):
                return z
    return None


def zone_citee(texte, zones):
    """La zone interdite citee dans un texte libre (commande PowerShell, mission d'Hermes), ou None (20/11/2026,
    accord de l'utilisateur, regle 6). Reconnait les majuscules, / ou \\, les barres doublees, %USERPROFILE%, $env:USERPROFILE,
    $HOME, ~\\, le nom court Windows (PROJET~1) et le nom du dossier ecrit avec _ ou - au lieu de l'espace."""
    t = _normaliser(texte)
    for z in zones:
        zone = os.path.normcase(os.path.abspath(z)).rstrip("\\")
        nom = os.path.basename(zone)
        formes = {zone, nom, nom.replace(" ", "_"), nom.replace(" ", "-")}
        court = _nom_court(zone).lower()
        if court:
            formes.add(court)
            formes.add("\\".join(court.split("\\")[-2:]))   # ex. docume~1\projet~1
        if any(f and f in t for f in formes) or _joker_vers(t, zone):
            return z
    return None


def _joker_vers(t, zone):
    """1.2.2 : un chemin a jokers (*, ?, [..]) de la commande qui peut designer la zone ou un fichier dedans
    (« Documents\\Agent*\\*.json »), compare morceau par morceau avec les regles des jokers."""
    morceaux_zone = zone.split("\\")
    # entre guillemets, un chemin peut avoir des espaces ; sans guillemets, il s'arrete au premier espace
    for c in ("".join(g) for g in re.findall(r"'([a-z]:\\[^']*)'|\"([a-z]:\\[^\"]*)\"|([a-z]:\\[^\s'\";|,)]*)", t)):
        c = c.strip(" .").rstrip("\\")
        if not re.search(r"[*?\[]", c):
            continue
        morceaux = c.split("\\")
        # « Documents\\* » ou « Documents\\Agent* » ne montrent que le nom du dossier : seulement s'ils y descendent
        # (-Recurse, copie…) ; « Documents\\Agent*\\*.json » entre dans la zone
        if (len(morceaux) > len(morceaux_zone) or len(morceaux) == len(morceaux_zone) and _RECURSIF.search(t)) and all(
                fnmatch.fnmatchcase(z, m) for z, m in zip(morceaux_zone, morceaux)):
            return True
    return False


_PHRASES = re.compile(r"[^\n.;!?]+(?:[.;!?](?=\S)[^\n.;!?]*)*")   # « essai.md » ne coupe pas la phrase


def refus_zone_hermes(texte, zones):
    """Le refus d'un ordre a Hermes qui nomme une zone interdite, avec le passage a retirer (8s : l'agent avait recopie
    l'interdit de l'utilisateur dans son ordre ; le message ne disait pas quoi enlever), ou None. Seul texte de ce refus : il sert
    a agent.py (avant l'accord de l'utilisateur) et a mcp_hermes.py (double barriere). Le garde-fou ne change pas."""
    texte = str(texte or "")
    if not zone_citee(texte, zones):
        return None
    passage = next((p.strip() for p in _PHRASES.findall(texte) if zone_citee(p, zones)), "")
    passage = passage if len(passage) <= 160 else passage[:157] + "..."
    return (etiquettes.tete(etiquettes.REFUS) + tr("filet.ton_ordre_a_hermes_nomme") + (tr("filet.dans_ce_passage", passage=passage) if passage
                                                                     else "") +
            tr("filet.rien_n_est_parti_enleve"))


def trop_gros(arguments):
    """Les fichiers vises de plus de 50 Mo : ils ne seront pas copies."""
    return [c for c in chemins(arguments) if os.path.isfile(c) and os.path.getsize(c) > TAILLE_MAX_FICHIER]


def _sig(chemin):
    """Etat d'un chemin : [date de modification, taille] pour un fichier, "dossier", ou None s'il n'existe pas."""
    try:
        s = os.stat(chemin)
    except OSError:
        return None
    return [s.st_mtime_ns, s.st_size] if os.path.isfile(chemin) else ("dossier" if os.path.isdir(chemin) else None)


# Dans le titre d'un point, un chemin se reduit au nom du fichier (« Crée le document Word Note.docx »)
_CHEMIN_DANS_TITRE = re.compile(r"[A-Za-z]:\\(?:[^\\\n:«»\"]{1,80}\\)*")


def copier_avant(id_appel, outil, arguments, mission=None, titre="", tour=None):
    """Copie les fichiers existants vises par l'action et note ceux qu'elle pourrait creer. Renvoie le dossier de
    l'action (pour `noter_apres`), ou None. `mission` : la mission qui fait l'action (« Annule » defait toute la derniere
    mission) ; `titre` (la demande) et `tour` nomment les points de la marche arriere (accord de l'utilisateur du 29/11/2026).
    Un fichier de plus de 50 Mo n'est pas copie : il est note, pour etre dit « non defaisable »."""
    vus, notes, gros = set(), [], []
    for c in chemins(arguments):
        if c.lower() in vus:
            continue
        vus.add(c.lower())
        if os.path.isfile(c):
            if os.path.getsize(c) <= TAILLE_MAX_FICHIER:
                notes.append({"chemin": c, "existait": True})
            else:
                gros.append(c)
        elif not os.path.exists(c) and os.path.isdir(os.path.dirname(c)):
            notes.append({"chemin": c, "existait": False})
    if not notes and not gros:
        return None
    # nanosecondes dans le nom : l'ordre des actions d'une meme seconde est garde (12 deplacements d'un rangement)
    dossier = DOSSIER / f"{datetime.now():%Y%m%d-%H%M%S}-{time.time_ns() % 10**9:09d}_{str(id_appel)[-8:]}"
    dossier.mkdir(parents=True, exist_ok=True)
    for i, n in enumerate(notes):
        if n["existait"]:
            n["copie"] = f"{i}_{os.path.basename(n['chemin'])}"
            shutil.copy2(n["chemin"], dossier / n["copie"])
    _ecrire(dossier, {"quand": datetime.now().isoformat(timespec="seconds"), "outil": outil, "mission": mission,
                      "titre": _CHEMIN_DANS_TITRE.sub("", " ".join(str(titre or "").split()))[:60], "tour": tour,
                      "fichiers": notes,
                      "sans_copie": gros})
    return dossier


def copier_workflow(id_appel, fiche, mission=None):
    """8w (decision du 06/12/2026, renforcement) : avant de modifier ou de restaurer un workflow n8n, sa fiche
    complete (JSON lu par get_workflow_details) est copiee dans copies/n8n. La marche arriere ne sait pas remettre un
    workflow : c'est une preuve et un secours a la main, gardes 7 jours. Leve une exception si l'ecriture echoue (l'action
    est alors refusee)."""
    dossier = DOSSIER / "n8n"
    dossier.mkdir(parents=True, exist_ok=True)
    nom = re.sub(r"[^\w-]", "_", str(fiche.get("id") or "sans-id"))
    chemin = dossier / f"{datetime.now():%Y%m%d-%H%M%S}_{nom}_{str(id_appel)[-8:]}.json"
    chemin.write_text(json.dumps({"quand": datetime.now().isoformat(timespec="seconds"), "mission": mission,
                                  "workflow": fiche}, ensure_ascii=False, indent=1), encoding="utf-8")
    return chemin


def noter_apres(dossier):
    """Juste apres l'action : l'etat de chaque fichier vise. La marche arriere reconnait ainsi un fichier modifie depuis
    par l'utilisateur (jamais ecrase sans son choix), et un fichier que l'action n'a pas change (source d'une conversion)."""
    if dossier:
        action = _lire(dossier)
        for f in action["fichiers"]:
            f["apres"] = _sig(f["chemin"])
        _ecrire(dossier, action)


def _actions():
    """Les actions sauvegardees, la plus recente d'abord."""
    if not DOSSIER.is_dir():
        return []
    return sorted((d for d in DOSSIER.iterdir() if (d / "action.json").is_file()), key=lambda d: d.name, reverse=True)


def _lire(dossier):
    return json.loads((dossier / "action.json").read_text(encoding="utf-8"))


def _ecrire(dossier, action):
    (dossier / "action.json").write_text(json.dumps(action, ensure_ascii=False, indent=1), encoding="utf-8")


def mission_derniere_action():
    """La mission de la derniere action sauvegardee, ou None (« Annule » ne vise que la mission qui vient de finir)."""
    actions = _actions()
    return _lire(actions[0]).get("mission") if actions else None


# Ce que le filet ne sait pas defaire : tout ce qui modifie hors des fichiers copies (L'utilisateur, 28/11/2026 : « il doit dire
# clairement ce qu'il ne peut pas defaire, comme un mail deplace ou envoye »). Lu dans le journal (garde-fou 3).
_INTERNES = ("relecture__", "reve__", "exemple__", "aiguillage__", "question__", "controle__", "banc__", "proposition",
             "regle__", "mission__", "refus__")   # notes du programme, jamais des actions
_LIBELLES = (("move_emails", "mail(s) déplacé(s)"), ("send_email", "mail(s) envoyé(s)"),
             ("mettre_a_la_corbeille", tr("filet.element_s_mis_a_la")),
             ("executer_powershell", "commande(s) PowerShell"), ("windows__PowerShell", "commande(s) PowerShell"),
             ("windows__", tr("filet.action_s_dans_windows")), ("logiciels__", tr("filet.logiciel_s_installe_s_ou")),
             ("navigateur__", tr("filet.action_s_dans_le_navigateur")), ("n8n__", "workflow(s) n8n"),
             ("hermes__", tr("filet.missions_confiees_a_hermes")), ("memoire__", tr("filet.changement_s_du_carnet_a")),
             ("competences__", tr("filet.changement_s_de_fiche_a")))
_LECTURE = re.compile(r"__(chercher|rechercher|lire|lister|search|get|list|read)", re.IGNORECASE)
_SORTES = ((".docx", "Word"), (".doc", "Word"), (".xlsx", "Excel"), (".xls", "Excel"), (".csv", "Tableau"),
           (".pdf", "PDF"), (".txt", "Texte"), (".md", "Texte"), (".png", "Image"), (".jpg", "Image"))


def _journal(journal):
    """Les entrees du journal (garde-fou 3), lues une fois."""
    if not journal or not os.path.isfile(journal):
        return []
    entrees = []
    with open(journal, encoding="utf-8") as j:
        for ligne in j:
            try:
                entrees.append(json.loads(ligne))
            except ValueError:
                continue
    return entrees


def _couvert(outil, arguments):
    """Une action journalisee que le filet a prise en charge : elle vise des fichiers nommes (copies avant elle, meme si
    elle a deja ete defaite). Jamais : le navigateur, la Corbeille (un dossier n'est pas copie) et Windows-MCP hors
    FileSystem (ce qui est fait dans un logiciel ne se defait pas)."""
    if outil.startswith("navigateur__") or "mettre_a_la_corbeille" in outil or \
            (outil.startswith("windows__") and outil != "windows__FileSystem"):
        return False
    return next(chemins(arguments or {}), None) is not None


def _non_defaisable(groupe, entrees, debut, fin=None, mission=None):
    """Ce qui a ete fait depuis `debut` (jusqu'a `fin`) et que le filet ne sait pas defaire : actions journalisees qui
    ne sont pas des fichiers copies, et fichiers de plus de 50 Mo modifies sans copie. `groupe` : [(dossier, action)].
    `mission` : pour la liste, seules les actions notees de cette mission (les anciennes entrees, sans mission, sont
    rangees par l'heure). Les temoins du banc d'essai et les simples recherches ne comptent jamais."""
    comptes = {}
    for e in entrees:
        outil, quand, de = str(e.get("outil", "")), str(e.get("quand", "")), e.get("mission")
        if quand < debut or _couvert(outil, e.get("arguments")) or outil.startswith(_INTERNES) or de == "temoin" \
                or _LECTURE.search(outil):
            continue
        if mission and de and de != mission:
            continue
        if fin and quand >= fin and not (mission and de == mission):
            continue
        if etats.faute(str(e.get("resultat", ""))):
            continue
        libelle = next((l for cle, l in _LIBELLES if cle in outil), f"action(s) {outil}")
        comptes[libelle] = comptes.get(libelle, 0) + 1
    gros = sum(len(a.get("sans_copie") or []) for _, a in groupe)
    if gros:
        comptes["fichier(s) de plus de 50 Mo modifié(s) sans copie"] = gros
    return [f"{n} {l}" for l, n in comptes.items()]


def _change(dossier, f):
    """L'action a-t-elle change ce fichier ? (faux pour la source d'une conversion, relue sans etre modifiee)"""
    if "apres" not in f:   # ancienne action : on ne sait pas, on le suppose
        return f["existait"] or os.path.exists(f["chemin"])
    return f["apres"] != (_sig(dossier / f["copie"]) if f["existait"] else None)


def _ligne(dossier, f):
    """« Word créé : Lettre CAF.docx », ou None si l'action n'a rien change a ce fichier."""
    if not _change(dossier, f):
        return None
    nom = os.path.basename(f["chemin"])
    sorte = tr("filet.dossier") if f.get("apres") == "dossier" else next(
        (s for ext, s in _SORTES if nom.lower().endswith(ext)), tr("filet.fichier"))
    if not f["existait"]:
        return tr("filet.sorte_creee", v1=sorte, v2=nom)
    return f"{sorte} {'déplacé ou mis à la Corbeille' if f.get('apres', 0) is None else 'modifié'} : {nom}"


def heure(quand):
    """2026-11-29T14:32:05 -> « 29/11 à 14 h 32 »."""
    return tr("filet.jour_heure", j=quand[8:10], mois=quand[5:7], h=quand[11:13], m=quand[14:16]) if len(quand) >= 16 else quand


def _missions():
    """Les actions groupees par mission, la plus ancienne d'abord : [{cle, debut, titre, actions: [(dossier, action)]}]."""
    missions = []
    for d in reversed(_actions()):
        a = _lire(d)
        cle = a.get("mission") or d.name   # une ancienne action sans mission notee reste seule
        if not missions or missions[-1]["cle"] != cle:
            debut = min(a["quand"], a["mission"][:19]) if a.get("mission") else a["quand"]
            missions.append({"cle": cle, "debut": debut, "titre": a.get("titre") or "", "actions": []})
        missions[-1]["actions"].append((d, a))
    return missions


def _libelle(m):
    return tr("filet.avant_la_mission_du", v1=heure(m['debut'])) + (f" : « {m['titre']} »" if m["titre"] else "")


def points(journal=None):
    """La liste de la marche arriere (accord de l'utilisateur du 29/11/2026) : chaque mission qui a modifie des fichiers, la plus
    recente d'abord, avec ses tours (actions d'un meme tour du modele regroupees) et ce qui ne peut pas etre defait."""
    missions, entrees, liste = _missions(), _journal(journal), []
    for i, m in enumerate(missions):
        tours = []
        for d, a in m["actions"]:
            lignes = [l for l in (_ligne(d, f) for f in a["fichiers"]) if l]
            lignes += [tr("filet.plus_de_50_mo_sans", v1=os.path.basename(c)) for c in a.get("sans_copie") or []]
            if tours and a.get("tour") is not None and tours[-1]["tour"] == a.get("tour"):
                tours[-1]["lignes"] += lignes
            else:
                tours.append({"tour": a.get("tour"), "point": d.name, "libelle": f"avant {heure(a['quand'])[8:]}",
                              "lignes": lignes})
        fin = missions[i + 1]["debut"] if i + 1 < len(missions) else None
        liste.append({"point": m["actions"][0][0].name, "libelle": _libelle(m)[0].upper() + _libelle(m)[1:],
                      "tours": [t for t in tours if t["lignes"]] or tours[:1],
                      "non_defaisable": _non_defaisable(m["actions"], entrees, m["debut"], fin, m["cle"])})
    return list(reversed(liste))


def point_derniere_mission():
    """Le point « avant la derniere mission qui a modifie des fichiers », ou None."""
    missions = _missions()
    return missions[-1]["actions"][0][0].name if missions else None


def _a_defaire(point):
    """Les actions a defaire pour revenir avant `point`, la plus recente d'abord, et le debut de la periode defaite."""
    groupe = [(d, _lire(d)) for d in _actions() if d.name >= str(point or "~")]
    if not groupe:
        return [], None, 0
    missions = _missions()
    m = next((m for m in missions if any(d.name == point for d, _ in m["actions"])), None)
    debut = m["debut"] if m and m["actions"][0][0].name == point else groupe[-1][1]["quand"]
    suivantes = sum(1 for x in missions if x["actions"][0][0].name > point)
    return groupe, debut, suivantes


def _protege(chemin, zones):
    """Jamais touche par la marche arriere : les zones interdites et les donnees de l'agent (carnet,
    lecons, copies), meme s'ils etaient dans une sauvegarde (double barriere)."""
    c = os.path.normcase(os.path.abspath(chemin))
    return any(c == z or c.startswith(z.rstrip("\\") + "\\")
               for z in [os.path.normcase(os.path.abspath(x)) for x in list(zones) + [str(DOSSIER.parent)]])


def _etats(groupe, zones):
    """Pour chaque fichier, ce que fera le retour : "ok" (remis), "rien" (deja dans l'etat d'avant), "change" (modifie
    depuis la derniere action de l'agent, sans doute par l'utilisateur), "protege". Et s'il existait avant le point."""
    etats = {}
    for d, a in groupe:   # la plus recente d'abord : la premiere rencontre donne l'etat laisse par l'agent
        for f in a["fichiers"]:
            if f.get("annule"):
                continue
            cle = os.path.normcase(f["chemin"])
            if cle not in etats:
                etats[cle] = {"chemin": f["chemin"], "apres": f.get("apres", "?")}
            cible = _sig(d / f["copie"]) if f["existait"] else None
            etats[cle].update(existait=f["existait"], cible=cible)   # la plus ancienne gagne : l'etat d'avant le point
    for e in etats.values():
        actuel = _sig(e["chemin"])
        if _protege(e["chemin"], zones):
            e["etat"] = "protege"
        elif actuel == e["cible"]:
            e["etat"] = "rien"
        elif actuel == e["apres"]:
            e["etat"] = "ok"
        else:
            e["etat"] = "change"
    return etats


def apercu(point, journal=None, zones=()):
    """La phrase montree avant de revenir en arriere, et les fichiers modifies depuis (L'utilisateur choisit pour eux)."""
    groupe, debut, suivantes = _a_defaire(point)
    if not groupe:
        return None
    etats = _etats(groupe, zones)
    remis = [e for e in etats.values() if e["etat"] == "ok" and e["existait"]]
    jetes = [e for e in etats.values() if e["etat"] == "ok" and not e["existait"] and e["apres"] != "dossier"]
    vides = [e for e in etats.values() if e["etat"] == "ok" and not e["existait"] and e["apres"] == "dossier"]
    parts = []
    if remis:
        parts.append(tr("filet.je_remets_fichier_s_comme", v1=len(remis), v2=heure(debut)))
    if jetes:
        parts.append(tr("filet.j_envoie_a_la_corbeille", v1=len(jetes)))
    if vides:
        parts.append(tr("filet.je_retire_dossier_s_cree", v1=len(vides)))
    phrase = (" et ".join(parts) + ".") if parts else tr("filet.aucun_fichier_a_remettre_tout")
    phrase = phrase[0].upper() + phrase[1:]
    if suivantes:
        phrase += tr("filet.cela_defait_aussi_mission_s", suivantes=suivantes)
    non = _non_defaisable(groupe, _journal(journal), debut)
    if non:
        phrase += tr("filet.je_ne_peux_pas_defaire") + " ; ".join(non) + "."
    return {"point": point, "phrase": phrase, "non_defaisable": non,
            "modifies": [e["chemin"] for e in etats.values() if e["etat"] == "change"],
            "fichiers": [e["chemin"] for e in remis + jetes + vides]}


def revenir_avant(point, journal=None, zones=(), remettre=()):
    """La marche arriere (accord de l'utilisateur du 29/11/2026) : remet les fichiers dans leur etat d'avant `point` (une mission
    ou un tour), de la plus recente action a la plus ancienne, missions plus recentes comprises. Un fichier cree depuis
    part a la Corbeille ; un dossier cree depuis est retire s'il est vide. Un fichier modifie depuis la derniere action
    de l'agent (par l'utilisateur) n'est pas touche, sauf s'il est dans `remettre` (« Remettre quand meme ») : sa version part
    alors d'abord a la Corbeille. Rien de protege (zones interdites, donnees de l'agent) n'est jamais touche.

    26/11/2026 (decision de l'utilisateur) : chaque fichier est verifie ; en cas d'echec, la sauvegarde est GARDEE (on peut
    reessayer) et le compte rendu dit, fichier par fichier, ce qui a marche et ce qui a echoue."""
    groupe, debut, _ = _a_defaire(point)
    if not groupe:
        return {"ok": False, "texte": tr("filet.aucune_modification_a_defaire_rien")}
    non_defaisable = _non_defaisable(groupe, _journal(journal), debut)
    etats = _etats(groupe, zones)
    forces = {os.path.normcase(c) for c in remettre or ()}
    titre = tr("filet.retour_avant_le_action_s", v1=heure(debut), v2=len(groupe))
    faits, echecs, dossiers, gardes = [], [], [], set()
    for cle, e in etats.items():
        if e["etat"] == "change" and cle in forces:   # « Remettre quand meme » : la version de l'utilisateur part a la Corbeille
            if os.path.isfile(e["chemin"]):
                raison = _corbeille(e["chemin"])
                if raison:
                    echecs.append(etiquettes.tete(etiquettes.ECHEC) + tr("filet.ta_version_n_a_pas", v1=e['chemin'], raison=raison))
                    gardes.add(cle)
                    continue
                faits.append(tr("filet.ta_version_envoyee_a_la", v1=e['chemin']))
        elif e["etat"] == "change":
            faits.append(tr("filet.pas_touche_modifie_depuis_par", v1=e['chemin']))
            gardes.add(cle)
        elif e["etat"] == "protege":
            faits.append(tr("filet.protege_jamais_touche", v1=e['chemin']))
            gardes.add(cle)
        elif e["etat"] == "rien":
            gardes.add(cle)
    for dossier, action in groupe:   # la plus recente d'abord
        for f in action["fichiers"]:
            if f.get("annule"):   # deja traite lors d'un essai precedent
                continue
            if os.path.normcase(f["chemin"]) in gardes:
                f["annule"] = True
                continue
            try:
                if f["existait"]:
                    os.makedirs(os.path.dirname(f["chemin"]), exist_ok=True)
                    shutil.copy2(dossier / f["copie"], f["chemin"])
                    if os.path.getsize(f["chemin"]) != os.path.getsize(dossier / f["copie"]):
                        raise OSError(tr("filet.la_copie_remise_n_a"))
                    faits.append(tr("filet.remis_comme_avant", v1=f['chemin']))
                elif os.path.isdir(f["chemin"]):
                    dossiers.append(f)   # apres les fichiers : il doit d'abord se vider
                    continue
                elif os.path.exists(f["chemin"]):
                    raison = _corbeille(f["chemin"])
                    if raison:
                        raise OSError(tr("filet.envoi_a_la_corbeille_impossible", raison=raison))
                    faits.append(tr("filet.envoye_a_la_corbeille_cree", v1=f['chemin']))
                f["annule"] = True
            except Exception as ex:
                echecs.append(etiquettes.tete(etiquettes.ECHEC) + f"{f['chemin']} : {ex}")
    for f in dossiers:   # dossiers crees depuis le point : retires seulement s'ils sont vides
        try:
            os.rmdir(f["chemin"])
            faits.append(tr("filet.dossier_vide_retire_cree_depuis", v1=f['chemin']))
        except OSError:
            faits.append(tr("filet.dossier_garde_il_n_est", v1=f['chemin']))
        f["annule"] = True
    for dossier, action in groupe:
        if all(f.get("annule") for f in action["fichiers"]):
            shutil.rmtree(dossier, ignore_errors=True)
        else:
            _ecrire(dossier, action)
    faits = list(dict.fromkeys(faits))   # un fichier touche par plusieurs actions n'est dit qu'une fois
    reste = (tr("filet.je_ne_peux_pas_defaire_2") + " ; ".join(non_defaisable) + ".") if non_defaisable else ""
    if echecs:
        return {"ok": False, "texte": tr("filet.retour_incomplet_la_sauvegarde_est", titre=titre)
                                      + "\n".join(echecs + faits) + reste}
    return {"ok": True, "texte": tr("filet.c_est_fait", titre=titre) +
                                 ("\n".join(faits) or tr("filet.aucun_fichier_a_remettre_deja")) + reste}


_MOTS_VIDES = {"mission", "avant", "les", "des", "une", "pour", "fichier", "cree", "modifie", "the"}


def trouver(texte, journal=None):
    """Les points dont la mission ressemble a `texte` (« avant la lettre CAF ») : mots de 3 lettres ou plus en commun
    avec la demande et les noms de fichiers, les meilleurs d'abord (5 au plus)."""
    def mots(t):
        t = "".join(c for c in unicodedata.normalize("NFKD", str(t).lower()) if not unicodedata.combining(c))
        return {m for m in re.split(r"\W+", t) if len(m) >= 3} - _MOTS_VIDES
    # « avant la mission du 29/11 a 14 h 32 » (la phrase de fin de mission) : l'heure, et la date si elle est donnee
    h = re.search(r"(\d{1,2}) ?(?:h|:) ?(\d{2})", str(texte))
    if h:
        d = re.search(r"(\d{1,2})/(\d{1,2})", str(texte))
        cle = f"{int(h.group(1)):02d} h {h.group(2)}"
        jour = tr("filet.jour_a", j=f"{int(d.group(1)):02d}", mois=f"{int(d.group(2)):02d}") if d else ""
        return [p for p in points(journal) if f"{jour}{cle}" in p["libelle"]][:5]
    cherches, notes = mots(texte), []
    for p in points(journal):
        communs = len(cherches & mots(p["libelle"] + " " + " ".join(l for t in p["tours"] for l in t["lignes"])))
        if communs:
            notes.append((communs, p))
    notes.sort(key=lambda x: -x[0])
    return [p for n, p in notes if n == notes[0][0]][:5] if notes else []


def _corbeille(chemin):
    """Envoie le fichier a la Corbeille. Renvoie None si c'est fait, sinon la raison de l'echec."""
    commande = ("$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName Microsoft.VisualBasic; "
                "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile("
                "$env:FICHIER_A_JETER, 'OnlyErrorDialogs', 'SendToRecycleBin')")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", commande], timeout=30,
                           env={**os.environ, "FICHIER_A_JETER": chemin}, capture_output=True, text=True,
                           encoding="oem", errors="replace",   # PowerShell 5.1 ecrit ses erreurs dans la page OEM
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return str(e)
    if os.path.exists(chemin):   # le seul vrai temoin : le fichier n'est plus la
        erreur = (r.stderr or "").strip()
        return erreur.splitlines()[0][:200] if erreur else tr("filet.toujours_la")
    return None


def oublier_traces(racine, depuis):
    """Apres un banc d'essai (28/11/2026) : retire les traces creees depuis `depuis` dont TOUS les fichiers sont dans
    le dossier d'essai `racine` (deja efface), pour que la marche arriere (et « Annule ») vise toujours la vraie
    derniere modification de l'utilisateur. Une trace qui touche un seul autre fichier est gardee."""
    racine = os.path.normcase(os.path.abspath(racine)).rstrip("\\") + "\\"
    for d in _actions():
        try:
            action = json.loads((d / "action.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if action["quand"] >= depuis and action["fichiers"] and all(
                os.path.normcase(os.path.abspath(f["chemin"])).startswith(racine) for f in action["fichiers"]):
            shutil.rmtree(d, ignore_errors=True)


def nettoyer():
    """Au lancement : retire les copies de plus de 7 jours, puis les plus anciennes au-dela de 5 Go."""
    limite = time.time() - JOURS_GARDES * 86400
    for f in (DOSSIER / "n8n").glob("*.json") if (DOSSIER / "n8n").is_dir() else []:   # 8w : copies de workflows
        if f.stat().st_mtime < limite:
            f.unlink(missing_ok=True)
    restantes = []
    for d in reversed(_actions()):   # de la plus ancienne a la plus recente
        if d.stat().st_mtime < limite:
            shutil.rmtree(d, ignore_errors=True)
        else:
            restantes.append((d, sum(f.stat().st_size for f in d.iterdir() if f.is_file())))
    total = sum(t for _, t in restantes)
    for d, taille in restantes:
        if total <= TAILLE_MAX_DOSSIER:
            break
        shutil.rmtree(d, ignore_errors=True)
        total -= taille
