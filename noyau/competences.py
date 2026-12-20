"""Le classeur de competences d'Agent Local : des fiches de savoir-faire reutilisables.

Format standard (le meme qu'Hermes / agentskills) : un dossier par competence,
contenant un SKILL.md qui commence par un en-tete name / description.
Une competence supprimee part dans _corbeille (jamais effacee) ; une competence remplacee y laisse sa version
precedente (dossier <nom>_<date>_avant).
"""
import re
import shutil
import unicodedata
from datetime import datetime
from pathlib import Path

from memoire import MOTS_VIDES
from motifs import Mots
from langue import t as tr

CLASSEUR = Path(__file__).parent / "competences"
CORBEILLE = CLASSEUR / "_corbeille"
NOM_VALIDE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
# le titre de la section des pieges, dans les deux langues des fiches d'exemple (le reve et le bibliothecaire les lisent)
TITRES_PIEGES = ("## pieges", "## pitfalls")


EXEMPLES_SERVIS = CLASSEUR / "_exemples.json"   # les langues dont les fiches d'exemple ont deja ete donnees


def installer_exemples(code_langue):
    """A chaque lancement. Classeur vide (premier lancement) : toutes les fiches d'exemple de la langue choisie.
    Langue jamais servie (l'utilisateur en a change) : seulement les fiches de cette langue qui lui manquent ; les
    siennes ne sont jamais touchees, et une fiche mise a la corbeille ne revient pas. Rend le nombre de fiches ajoutees.
    Un classeur d'avant la 1.2.0 (sans _exemples.json) est compte comme servi dans la langue du moment."""
    import json
    source = Path(__file__).parent / "competences-exemples" / code_langue
    if not source.exists():
        code_langue, source = "en", Path(__file__).parent / "competences-exemples" / "en"
    vide = not (CLASSEUR.exists() and any(CLASSEUR.glob("*/SKILL.md")))
    try:
        servies = json.loads(EXEMPLES_SERVIS.read_text(encoding="utf-8")).get("langues", [])
    except (OSError, ValueError, AttributeError):
        servies = None
    if not vide and (servies is None or code_langue in servies):
        if servies is None:
            _noter_servie([code_langue])
        return 0
    jetees = {d.name for d in CORBEILLE.iterdir()} if CORBEILLE.is_dir() else set()
    ajoutees = 0
    for fiche in sorted(d for d in source.iterdir() if d.is_dir()):
        if (CLASSEUR / fiche.name).exists() or any(j == fiche.name or j.startswith(fiche.name + "_") for j in jetees):
            continue
        shutil.copytree(fiche, CLASSEUR / fiche.name)
        ajoutees += 1
    _noter_servie(([] if vide else servies or []) + [code_langue])
    return ajoutees


def _noter_servie(langues):
    import json
    CLASSEUR.mkdir(parents=True, exist_ok=True)
    EXEMPLES_SERVIS.write_text(json.dumps({"langues": sorted(set(langues))}), encoding="utf-8")


_APOSTROPHES = str.maketrans("’‘ʼ", "'''")   # 8t : « n’envoie rien » tape au telephone = « n'envoie rien »


def _simple(texte):
    t = unicodedata.normalize("NFKD", texte.lower().translate(_APOSTROPHES))
    return "".join(c for c in t if not unicodedata.combining(c))


def nom_propre(nom):
    """'Ranger les Téléchargements' -> 'ranger-les-telechargements'"""
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", _simple(nom))).strip("-")[:60]


def _lire_fichier(dossier):
    fichier = dossier / "SKILL.md"
    if not fichier.exists():
        return None
    texte = fichier.read_text(encoding="utf-8")
    entete, corps = {}, texte
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", texte, flags=re.S)
    if m:
        for ligne in m.group(1).splitlines():
            if ":" in ligne:
                cle, valeur = ligne.split(":", 1)
                entete[cle.strip()] = valeur.strip().strip('"')
        corps = m.group(2)
    return {"nom": entete.get("name", dossier.name), "description": entete.get("description", ""),
            # la carte d'identite (reparation 8c) : de vraies demandes de l'utilisateur, et ce que la fiche ne fait pas
            "quand": entete.get("quand", ""), "pas_pour": entete.get("pas_pour", ""),
            "maj": datetime.fromtimestamp(fichier.stat().st_mtime).isoformat(timespec="seconds"),
            "contenu": corps.strip()}


def lister():
    CLASSEUR.mkdir(exist_ok=True)
    fiches = [_lire_fichier(d) for d in sorted(CLASSEUR.iterdir()) if d.is_dir() and not d.name.startswith("_")]
    return [f for f in fiches if f]


def lire(nom):
    return _lire_fichier(CLASSEUR / nom_propre(nom))


def assembler(quand, etapes, pieges):
    texte = f"{tr('competences.titre_quand')}\n{quand.strip()}\n\n{tr('competences.titre_etapes')}\n"
    texte += "\n".join(f"{i}. {e.strip()}" for i, e in enumerate(etapes, 1) if str(e).strip())
    if pieges:
        texte += f"\n\n{tr('competences.titre_pieges')}\n" + "\n".join(f"- {p.strip()}" for p in pieges if str(p).strip())
    return texte


def _mettre_de_cote(n, suffixe=""):
    """Copie le dossier d'une fiche dans la corbeille du classeur et renvoie le chemin de la copie (27/11/2026 :
    avant, une fiche amelioree perdait sa version precedente). Rien n'est jamais efface : une lecon retiree ou remise
    s'appuie sur ces copies."""
    CORBEILLE.mkdir(parents=True, exist_ok=True)
    copie = CORBEILLE / f"{n}_{datetime.now():%Y%m%d-%H%M%S-%f}{suffixe}"
    shutil.copytree(CLASSEUR / n, copie)
    return str(copie)


def ecrire(nom, description, contenu):
    """Cree ou remplace une competence ; la version remplacee part d'abord dans la corbeille.
    Renvoie (nom_propre, cree: bool, chemin de la version precedente ou None)."""
    n = nom_propre(nom)
    if not NOM_VALIDE.match(n):
        raise ValueError(tr("competences.nom_de_competence_invalide_lettres"))
    dossier = CLASSEUR / n
    cree = not (dossier / "SKILL.md").exists()
    autres = [] if cree else _autres_lignes_entete(dossier / "SKILL.md")
    precedente = None if cree else _mettre_de_cote(n, "_avant")
    dossier.mkdir(parents=True, exist_ok=True)
    description = " ".join(description.split()).replace('"', "'")
    entete = "\n".join(["---", f"name: {n}", f'description: "{description}"', *autres, "---"])
    (dossier / "SKILL.md").write_text(f"{entete}\n\n{contenu.strip()}\n", encoding="utf-8")
    return n, cree, precedente


def _autres_lignes_entete(fichier):
    """Les lignes de l'en-tete autres que name et description, gardees telles quelles quand la relecture ou le reve
    reecrivent la fiche (29/11/2026 : elles etaient effacees ; import des aptitudes)."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*(\n|$)", fichier.read_text(encoding="utf-8"), flags=re.S)
    garde, saute = [], False
    for ligne in m.group(1).splitlines() if m else []:
        if re.match(r"(name|description)\s*:", ligne):
            saute = True
        elif not (saute and ligne[:1] in (" ", "\t")):   # suite d'une valeur sur plusieurs lignes de name/description
            saute = False
            garde.append(ligne)
    return garde


def restaurer(nom, copie):
    """Remet une version mise de cote ; la version actuelle part a son tour dans la corbeille (chemin renvoye),
    pour pouvoir revenir en arriere dans l'autre sens."""
    n = nom_propre(nom)
    if not Path(copie).is_dir() or Path(copie).parent != CORBEILLE:
        raise ValueError(tr("competences.version_introuvable_dans_la_corbeille"))
    actuelle = _mettre_de_cote(n, "_avant") if (CLASSEUR / n).is_dir() else None
    shutil.rmtree(CLASSEUR / n, ignore_errors=True)
    shutil.copytree(copie, CLASSEUR / n)
    return actuelle


def ajouter_piege(nom, piege):
    """Ajoute une ligne a la section Pieges a eviter, sans toucher au reste de la fiche."""
    f = lire(nom)
    if not f:
        raise ValueError(tr("competences.aucune_competence_nommee", nom=nom))
    ligne = "- " + " ".join(piege.split())
    lignes = f["contenu"].splitlines()
    titre = next((i for i, l in enumerate(lignes) if _simple(l).strip().startswith(TITRES_PIEGES)), None)
    if titre is None:
        lignes += ["", tr("competences.titre_pieges"), ligne]
    else:
        fin = next((i for i in range(titre + 1, len(lignes)) if lignes[i].startswith("## ")), len(lignes))
        while fin > titre + 1 and not lignes[fin - 1].strip():
            fin -= 1
        lignes.insert(fin, ligne)
    return ecrire(f["nom"], f["description"], "\n".join(lignes))


def pieges(contenu):
    """Les lignes « - ... » de la section Pieges a eviter d'une fiche (reve et bibliothecaire)."""
    lignes, dedans = [], False
    for l in contenu.splitlines():
        if l.startswith("## "):
            dedans = _simple(l).startswith(TITRES_PIEGES)
        elif dedans and l.startswith("- "):
            lignes.append(l)
    return lignes


def retirer_piege(nom, piege):
    f = lire(nom)
    ligne = "- " + " ".join(piege.split())
    if not f or ligne not in f["contenu"].splitlines():
        return False
    ecrire(f["nom"], f["description"], "\n".join(l for l in f["contenu"].splitlines() if l != ligne))
    return True


def supprimer(nom):
    """La fiche part dans la corbeille du classeur ; renvoie le chemin de la copie (ou None si elle n'existe pas)."""
    n = nom_propre(nom)
    dossier = CLASSEUR / n
    if not dossier.is_dir():
        return None
    CORBEILLE.mkdir(parents=True, exist_ok=True)
    copie = CORBEILLE / f"{n}_{datetime.now():%Y%m%d-%H%M%S}"
    shutil.move(str(dossier), str(copie))
    return str(copie)


# Les mots qui disent la FORME de la reponse (« avec un tableau », « en une phrase ») et non son sujet ne choisissent
# jamais une fiche (28/11/2026 : « tableau » faisait proposer une fiche sans rapport pour une question de chauffage).
FORME_DE_REPONSE = Mots(("table", "liste", "phras", "ligne", "resum", "court", "detai", "forma"),
                        ("list", "lists", "sente", "line", "lines", "summa", "short", "bulle"))


def _trouve(m, mots):
    """Le mot de la demande est dans la fiche : identique, ou memes 5 premieres lettres entre deux mots longs (6 lettres
    ou plus : « avant » ne se confond plus avec « avantages », 28/11/2026)."""
    # reparation 8b (29/11/2026) : au plus 3 lettres d'ecart (« librehardwaremonitor » n'est pas « libreoffice »), et
    # « marchee » (le lieu) ne ressemble jamais a « marche » (le verbe) : la protection de l'accent tient enfin
    return any(x == m or (len(x) >= 6 and len(m) >= 6 and x[:5] == m[:5] and abs(len(x) - len(m)) <= 3
                          and x.startswith("marchee") == m.startswith("marchee")) for x in mots)


MOT_COMMUN = 4   # un mot present dans le nom ou la description de 4 fiches ou plus ne designe aucune fiche a lui seul


# Seance 5 du 28/11/2026 : « Trouve le prochain marche bio » proposait remplir-un-formulaire-web et panne-internet.
# Les verbes de demande ne designent aucune fiche, et « marche » (le lieu) n'est pas « marche » (le verbe de « Internet
# ne marche plus ») : l'accent est garde, pour la recherche seulement.
# seances 6 et 7 du 28/11/2026 : « vérifie » faisait proposer verifier-espace-disque pour une copie de lettre, et
# « cherche » recherche-internet pour une recherche dans le coffre « Mes idées »
VERBES_DE_DEMANDE = Mots({"trouve", "trouver", "trouves", "enregistre", "enregistrer", "enregistres", "enregistrez",
                     "verifie", "verifier", "verifies", "verifiez", "cherche", "chercher", "cherches", "cherchez"},
                         {"find", "finds", "save", "saves", "check", "checks", "search", "searches", "look"})
# Seance 8 du 28/11/2026 : « A partir de maintenant, mes resumes de mails font cinq points au maximum, le plus urgent
# en premier » faisait proposer des fiches sans rapport (« partir », « urgent »). Ces mots disent QUAND ou DANS QUEL
# ORDRE, jamais le sujet : ils ne designent aucune fiche. « emploi » non plus (« mon nouvel emploi » dans une lettre).
MOTS_SANS_SUJET = Mots({"emploi", "emplois", "partir", "maintenant", "desormais", "dorenavant", "urgent", "urgente", "urgents", "urgentes",
                   "urgence", "premier", "premiere", "premiers", "maximum", "minimum", "seulement",
                   # reparation 8b : « quelles sont… », « chacune avec sa source », « aussi en PDF »
                   "quelles", "quels", "quelle", "quel", "chacune", "chacun", "aussi"},
                       {"job", "jobs", "now", "onwards", "urgent", "urgently", "first", "maximum", "minimum", "only",
                        "which", "what", "each", "also"})
DEMANDE_LONGUE = 20   # mots significatifs : une longue demande touche beaucoup de fiches par hasard (reparation 8b)
PROCHE = 0.7          # une seconde fiche n'est proposee que si sa note atteint 70 % de la meilleure
_MARCHE = re.compile(r"(?i)\bmarch[ée]s?\b")


def _pour_recherche(texte):
    """Le texte sans accents, sauf ce que l'accent distingue (« marche » / « marchee » pour le lieu)."""
    return _simple(_MARCHE.sub(lambda m: m.group(0).lower().replace("é", "ee") if "é" in m.group(0).lower()
                               else m.group(0), texte or ""))


def _premier_mot(m, premier):
    """Le mot de la demande est le premier mot du nom de la fiche (« range » / « ranger », « lecture »)."""
    court, long_ = sorted((m, premier), key=len)
    return m == premier or (len(court) >= 5 and long_.startswith(court) and len(long_) - len(court) <= 2)


def rechercher(texte, limite=2, seuil=2):
    """Competences les plus proches d'une demande (mots en commun, le nom et la description comptent double).
    Une fiche n'est proposee que si la demande touche son NOM ou sa DESCRIPTION : deux mots plus rares, ou deux mots
    de son nom, ou un mot rare de son nom, ou le premier mot de son nom, ou un mot qui n'appartient qu'a elle.
    L'utilisateur, 28/11/2026 : « compare », « avantages », « tableau » faisaient proposer le bilan de sante pour une question de
    chauffage ; puis « lecture », « jour », « documents », « agent », « fichier », « dossier », presents dans la
    description de 4 a 6 fiches (« lecture seule », « mise a jour »), faisaient proposer l'audit pour la lecture du jour
    ou le resume d'un fichier : un mot commun a MOT_COMMUN fiches ou plus ne suffit plus. Mesure sur les 32 demandes de
    reference : 30 sur 32 (29 avant), plus aucune fiche hors sujet pour ces demandes."""
    mots = {m for m in re.findall(r"\w+", _pour_recherche(texte)) if len(m) > 2 and m not in MOTS_VIDES
            and m[:5] not in FORME_DE_REPONSE and m not in VERBES_DE_DEMANDE and m not in MOTS_SANS_SUJET}
    if not mots:
        return []
    fiches = lister()
    # les cartes d'identite (quand, pas_pour) ne comptent pas ici : elles servent au chef (catalogue) ; mesure du
    # 29/11/2026 : lues par le trieur, 94 -> 106/130, mais des fiches en trop sur des demandes qui n'en veulent aucune
    vues = [(re.findall(r"\w+", _pour_recherche(f["nom"].replace("-", " "))),
             set(re.findall(r"\w+", _pour_recherche(f["nom"].replace("-", " ") + " " + f["description"]))),
             set(re.findall(r"\w+", _pour_recherche(f["contenu"]))),
             set(re.findall(r"\w+", _pour_recherche(f["description"])))) for f in fiches]
    combien = {m: sum(_trouve(m, tete) for _, tete, _, _ in vues) for m in mots}   # dans combien de fiches
    # reparation 8b : une longue demande doit toucher 3 mots rares de la fiche, pas 2 (le rayon vrac touchait 14 fiches)
    rares_voulus = 3 if len(mots) >= DEMANDE_LONGUE else 2
    tous = set(re.findall(r"\w+", _simple(texte)))   # « tableau » compris : il departage deux fiches a egalite
    notes = []
    for f, (nom, tete, corps, desc) in zip(fiches, vues):
        dans_tete = [m for m in mots if _trouve(m, tete)]
        # un mot du nom ne compte que s'il est aussi dans la description (« rapide » de writer-pdf-rapide est un
        # adjectif du nom, pas un sujet : il faisait proposer cette fiche pour un repérage d'idées)
        dans_nom = [m for m in mots if _trouve(m, set(nom)) and _trouve(m, desc)]
        note = sum(2 if m in dans_tete else (1 if _trouve(m, corps) else 0) for m in mots)
        if note >= seuil and (sum(combien[m] < MOT_COMMUN for m in dans_tete) >= rares_voulus or len(dans_nom) >= 2
                              or any(combien[m] < MOT_COMMUN for m in dans_nom)
                              or any(_premier_mot(m, nom[0]) for m in mots)
                              # mot propre a cette fiche : le mot EXACT (« calcule » trouvait « calcul »), d'au moins
                              # 6 lettres, que la fiche emploie aussi dans son corps (29/11/2026 : « combien »,
                              # « jours », « excel », « tri » faisaient proposer une fiche pour « 12 fois 7 »)
                              or any(combien[m] == 1 and m in tete and len(m) >= 6 and _trouve(m, corps)
                                     for m in dans_tete)):
            notes.append((note, sum(_trouve(m, set(nom)) for m in tous), f))
    notes.sort(key=lambda x: (-x[0], -x[1]))
    trouvees = [f for note, _, f in notes[:limite] if note >= PROCHE * notes[0][0]]
    return trouvees


CATALOGUE = (
    tr("competences.fiches_de_methode_catalogue_fixe"))


SEUIL_CARTE = 0.7   # mesure du 29/11/2026 : aucune indication sur les 60 demandes sans fiche du banc et du carnet


def carte_proche(texte):
    """La fiche dont une demande de la carte d'identite ressemble NETTEMENT a celle-ci (70 % des mots importants de
    la plus longue des deux), ou None. Sert a l'indication de fiche (reparation 8d), jamais au trieur."""
    import apprentissage   # import tardif : apprentissage importe competences
    mots = apprentissage._mots(texte)
    meilleure = (0, None)
    for f in lister():
        for exemple in (f.get("quand") or "").split("|"):
            autres = apprentissage._mots(exemple)
            if mots and autres:
                taux = len(mots & autres) / max(len(mots), len(autres))
                if taux >= SEUIL_CARTE and taux > meilleure[0]:
                    meilleure = (taux, f["nom"])
    return meilleure[1]


# Indication par le SENS (decision du 01/12/2026) : quand les mots ne trouvent rien,
# la demande est comparee aux exemples des cartes par le modele embeddinggemma d'Ollama, sur le PROCESSEUR SEUL.
# Mesure (190 demandes, carte du modele a 0 Mo) : 147 justes contre 136 par les mots, aucun nouveau rate, seuil 0,85 a 0,87
# stable ; 180 ms (456 au pire) modele charge. bge-m3 ecarte (nouveaux rates a tout seuil). L'index est calcule au
# lancement et apres une mission, jamais pendant ; Ollama n'est jamais lance pendant une mission. Index perime, Ollama
# absent ou lent : l'indication reste celle des mots. Retour arriere : "indication_par_le_sens": false (section llm).
MODELE_SENS, SEUIL_SENS = "embeddinggemma", 0.86
OLLAMA = "http://127.0.0.1:11434"
_SUR_LE_PROCESSEUR = {"CUDA_VISIBLE_DEVICES": "-1", "GGML_VK_VISIBLE_DEVICES": "-1", "OLLAMA_VULKAN": "0",
                      "OLLAMA_LLM_LIBRARY": "cpu"}   # cacher les cartes a CUDA ne suffit pas : Vulkan les voit
_index_sens = {"exemples": None, "vecteurs": []}


def _exemples_des_cartes():
    return [(f["nom"], q.strip()) for f in lister() for q in (f.get("quand") or "").split("|") if q.strip()]


def _vecteurs(textes, delai):
    import httpx
    r = httpx.post(f"{OLLAMA}/api/embed", json={"model": MODELE_SENS, "input": textes}, timeout=delai)
    r.raise_for_status()
    sortie = []
    for v in r.json()["embeddings"]:
        n = sum(x * x for x in v) ** 0.5 or 1
        sortie.append([x / n for x in v])
    return sortie


def indexer_cartes():
    """Au lancement et apres chaque mission (app.py, hors de la boucle) : demarre Ollama sur le processeur s'il est
    eteint, puis calcule l'index du sens si les exemples des cartes ont change. Sans Ollama ou sans le modele : rien."""
    import os
    import subprocess
    import time
    import httpx
    exemples = _exemples_des_cartes()
    if _index_sens["exemples"] == exemples:
        return
    try:
        httpx.get(f"{OLLAMA}/api/tags", timeout=2)
    except Exception:
        exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        if not exe.exists():
            return
        subprocess.Popen([str(exe), "serve"], env={**os.environ, **_SUR_LE_PROCESSEUR}, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        time.sleep(3)
    try:
        _index_sens.update(vecteurs=_vecteurs([q for _, q in exemples], 120), exemples=exemples)
    except Exception:
        pass


def carte_par_le_sens(texte):
    """La fiche dont un exemple de la carte est le plus proche par le sens (SEUIL_SENS), ou None. Appelee hors de la
    boucle, seulement quand les mots n'ont rien trouve ; n'indexe jamais et ne lance jamais Ollama."""
    exemples = _index_sens["exemples"]
    if not exemples or exemples != _exemples_des_cartes():   # index perime (fiche changee) : les mots seuls
        return None
    try:
        (v,) = _vecteurs([texte], 10)
    except Exception:
        return None
    meilleure = (SEUIL_SENS, None)
    for (nom, _), e in zip(exemples, _index_sens["vecteurs"]):
        note = sum(a * b for a, b in zip(v, e))
        if note >= meilleure[0]:
            meilleure = (note, nom)
    return meilleure[1]


def _carte_propre(texte):
    """Une ligne de carte d'identite pour le catalogue : espaces et caracteres de controle ramenes a un espace, signes
    du sas et des balises retires, 400 caracteres au plus (coupee sur un mot)."""
    texte = re.sub(r"[\s\x00-\x1f\x7f]+", " ", str(texte or "")).strip()
    texte = re.sub(r"[⟦⟧<>`]", "", texte)
    return texte if len(texte) <= 400 else texte[:400].rsplit(" ", 1)[0] + "…"


def catalogue():
    """Le catalogue des fiches, au debut fixe de chaque mission (choix des fiches par le chef, reparation 8c,
    29/11/2026). Toujours dans l'ordre alphabetique, une carte courte par fiche : il ne change que si une fiche change,
    la reserve de ninfer le garde."""
    lignes = [carte(f) for f in lister()]
    return CATALOGUE + "\n" + "\n".join(lignes) if lignes else ""


def carte(f):
    """La ligne d'une fiche au catalogue du chef."""
    # la premiere idee de la description, 110 caracteres au plus, coupee sur un mot (le catalogue tient en ~2 500 jetons)
    description = re.split(r"\s(?:[:;(]|—)\s?|(?<=\.)\s", f["description"].strip(), maxsplit=1)[0]
    if len(description) > 110:
        description = description[:110].rsplit(" ", 1)[0] + "…"
    ligne = f"- {f['nom']} : {description.rstrip('.')}."
    # en-tete reecrivable par la relecture ou le reve : une seule ligne, sans signes de commande, 400 caracteres
    for cle, titre in (("quand", "Demandes"), ("pas_pour", "Pas pour")):
        if (valeur := _carte_propre(f.get(cle, ""))):
            ligne += f" {titre} : {valeur}."
    return ligne


def etapes(fiche):
    """Nombre d'etapes numerotees d'une fiche (l'aiguillage : une fiche d'au moins 3 etapes n'est jamais rapide)."""
    return len(re.findall(r"(?m)^\s*\d+[.)]\s", fiche.get("contenu") or ""))
