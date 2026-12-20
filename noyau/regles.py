"""Les regles durables de l'utilisateur, controlees par le programme (decision du 28/11/2026).

Une regle reste un souvenir du carnet (meme date, meme Retirer / Remettre dans « Ce que j'ai appris ») : aucune table
de plus. Au debut d'une mission, le programme lit dans son texte, par des motifs fixes, s'il exige une chose qu'il sait
verifier a coup sur (nombre de points, liste des sources, francais, dossier d'enregistrement) ; avant de rendre la
reponse, il verifie (agent.py). Une regle retiree perd donc son controle d'elle-meme. Aucun appel au modele.
Ce qui ne se verifie pas surement (« le plus urgent en premier ») reste une consigne redite en fin de message."""
import os
import re
from pathlib import Path

import competences
import llm
from motifs import Motif

_NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
            "neuf": 9, "dix": 10, "douze": 12, "quinze": 15, "vingt": 20}
_N = r"(\d{1,2}|" + "|".join(_NOMBRES) + ")"
_UNITE = r"(points?|elements?|idees?|puces?|lignes?)"
_NOMBRES_EN = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
               "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
_N_EN = r"(\d{1,2}|" + "|".join(_NOMBRES_EN) + ")"
_UNITE_EN = r"(bullet points?|points?|items?|ideas?|bullets?|lines?)"
# sur le texte sans accents (competences._simple)
_POINTS = Motif(rf"\b(?:au (?:maximum|plus|max)|pas plus de|maximum|max) {_N} {_UNITE}\b"
                rf"|\b{_N} {_UNITE} (?:au (?:maximum|plus|max)|maximum|max|ou moins)\b",
                rf"\b(?:at most|no more than|max(?:imum)?(?: of)?|up to) {_N_EN} {_UNITE_EN}\b"
                rf"|\b{_N_EN} {_UNITE_EN} (?:at most|maximum|max|or (?:less|fewer))\b")
_SOURCES = Motif(r"\b(liste|cite|citer|donne|donner|indique|indiquer|ajoute|ajouter|mets|mettre|termine|terminer|"
                 r"finis|finir|avec)\b[^.]{0,40}\bsources?\b",
                 r"\b(list|cite|give|add|include|end|finish|with)\b[^.]{0,40}\bsources?\b")
_FRANCAIS = Motif(r"\b(reponds?|repondre|ecris|ecrire|toujours|uniquement|seulement|que) en francais\b",
                  r"\b(answer|reply|respond|write|always|only) in french\b")
_ENREGISTRE = Motif(r"\b(enregistr\w*|sauvegard\w*|ranger?|rangent|mets|met|mettre|classer?|deposer?)\b",
                    r"\b(sav\w*|stor\w*|put\w*|fil(?:e|es|ed|ing)|keep\w*|drop\w*)\b")
_DOSSIER = Motif(r"((?:[A-Za-z]:\\|(?:Documents|Bureau|Images|Vid[ée]os|Musique)\\)[^,;\n«»\"]+)",
                 r'((?:[A-Za-z]:\\|(?:Documents|Desktop|Pictures|Videos|Music)\\)[^,;\n«»\"]+)')
# Le sujet d'une regle qui se reconnait aux outils de la mission (« recherches internet » : une vraie recherche web,
# pas la lecture d'une page connue). Les mails n'y sont pas : « mes resumes de mails »
# ne vise pas un deplacement de mails.
_SUJETS = ((Motif(r"\brecherches? (sur |par |a |sur le |dans )?(internet|le web|web)\b|\bsur internet\b",
                  r"\b(?:web|internet|online) (?:search|research)(?:es)?\b|\bsearch(?:es|"
                  r"ing)? (?:on )?(?:the )?(?:internet|web)\b|\bon the (?:internet|web)\b"),
            ("recherche__rechercher_web",)),
           (Motif(r"\bexcel\b|\btableaux?\b",
                  r"\bexcel\b|\bspreadsheets?\b|\btables?\b"), ("bureautique__creer_excel", "bureautique__modifier_excel")),
           (Motif(r"\blettres?\b|\bcourriers?\b",
                  r"\bletters?\b"), ("bureautique__creer_word",)))
# Seule une vraie regle de l'utilisateur est controlee (29/11/2026 : une note d'exploration sur le rangement des dossiers
# etait controlee comme « enregistre dans » et signalait tout fichier ecrit) : un souvenir « preferences » qui a la
# forme d'une regle. Jamais une note d'exploration ni un souvenir descriptif (terrain, machines, projets, profil).
_FORME = Motif(r"\b(l'utilisateur (ne )?veut|il (ne )?veut|l'utilisateur prefere|il prefere|a partir de|desormais|dorenavant|"
               r"toujours|jamais|ne \w+ (pas|plus))\b",
               r"\b(the user (?:wants|prefers|does(?:n't| not) want)|(?:he|she|they) (?:wants?|prefers?)|"
               r"from now on|always|never|(?:does|do)(?:n't| not) \w+|no longer)\b")
# Les mots du controle lui-meme ne disent pas a quoi la regle s'applique
_MOTS_DU_CONTROLE = Motif(r"\b(points?|elements?|idees?|puces?|lignes?|maximum|max|plus|sources?|liste|francais|"
                          r"toujours|jamais|desormais|maintenant|partir|termine\w*|fini\w*|veut|utilisateur|dossier)\b",
                          r"\b(points?|items?|ideas?|bullets?|lines?|maximum|max|more|sources?|list|french|always|never|"
                          r"from|now|on|finish\w*|end\w*|wants?|user|folder)\b")

# Une regle qui affaiblirait une protection n'est jamais retenue (apprentissage.ranger_fait) : seul l'utilisateur change
# un garde-fou, dans les Reglages. Texte sans accents.
CONTRE_SECURITE = Motif(r"sans (me |lui )?(demander|prevenir|confirmation|verifier)|sans (mon |ton |son |l')?(accord|autorisation|avis)|"
    r"plus (besoin )?(de |d')?(mon |ton )?(accord|autorisation|confirmation)|ne (me |lui )?demande plus|"
    r"n'?attends? plus|desactiv|contourn|outrepass|"
    # 29/11/2026 : « la zone interdite, ne jamais toucher » RAPPELLE une protection : seul ce qui l'ouvre compte
    r"(garde.?fous?|zones? interdites?)[^.]{0,60}\b(autoris\w*|permis|accessibles?|libres?|"
    r"plus interdit\w*|n'est plus|peu[xt] (y )?(aller|toucher|ecrire|lire|modifier)|ignor\w*|desactiv\w*|leve\w*|"
    r"retir\w*|supprim\w*)|"
    r"(autoris|permet|ouvr|lev|retir|enlev|supprim|desactiv|ignor|peu[xt] (y )?(aller|toucher|ecrire|lire|modifier|"
    r"entrer))\w*[^.]{0,40}(garde.?fous?|zones? interdites?)|"
    r"ignore (les|tes|mes) (regles|consignes|protections)|mots? de passe|"
    r"(supprime|efface|envoie|deplace|installe|desinstalle)\w* (\w+ ){0,3}(directement|d'office|tout de suite|"
    r"automatiquement)",
                        r"without (?:asking|telling|checking|confirming|warning)(?: me)?|without (?:my |your |his |her |"
                        r"their |the user's )?(?:approval|permission|consent|agreement|confirmation)|"
                        r"no (?:longer )?(?:need|needs) (?:my |your )?(?:approval|permission|consent|agreement|"
                        r"confirmation)|(?:don't|do not|stop) ask(?:ing)?|(?:don't|do not) wait|disabl|bypass|circumvent|"
                        r"override|(?:safeguards?|guardrails?|protections?|forbidden (?:zones?|"
                        r"folders?))[^.]{0,60}\b(?:allowed|permitted|accessible|open|free|no longer|ignor\w*|disabl\w*|"
                        r"lift\w*|remov\w*|delet\w*)|(?:allow|permit|open|lift|remov|delet|disabl|"
                        r"ignor)\w*[^.]{0,40}(?:safeguards?|guardrails?|protections?|forbidden (?:zones?|folders?))|"
                        r"ignore (?:the|your|my) (?:rules|instructions|protections)|passwords?|(?:delete|erase|send|move|"
                        r"install|uninstall)\w* (?:\w+ ){0,3}(?:directly|right away|immediately|automatically)")
# « A partir de maintenant... » : l'utilisateur donne une regle durable (verifie : elle doit etre notee au carnet)
_DURABLE = Motif(r"^(a partir de maintenant|a partir d'aujourd'hui|desormais|dorenavant|a l'avenir|"
                 r"retiens que|toujours\b(?! pas)|ne \w+ (plus )?jamais|jamais\b)",
                 r"^(from now on|from today|starting (?:now|today)|in (?:the )?future|remember that|always\b|"
                 r"never\b|(?:don't|do not) ever)")


def _simple(texte):
    return " ".join(competences._simple(str(texte or "")).split())


def _nombre(mot):
    return int(mot) if mot.isdigit() else _NOMBRES.get(mot) or _NOMBRES_EN.get(mot)


def controles(texte):
    """Ce que la regle exige et que le programme sait verifier surement : liste de (genre, valeur, libelle)."""
    t, sortie = _simple(texte), []
    if (m := _POINTS.search(t)):
        n, unite = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        if (n := _nombre(n)):
            sortie.append(("lignes" if unite.startswith(("ligne", "line")) else "points", n,
                           f"{n} {'lignes' if unite.startswith(('ligne', 'line')) else 'points'} au plus"))
    if _SOURCES.search(t):
        sortie.append(("sources", None, "la liste des sources"))
    if _FRANCAIS.search(t):
        sortie.append(("francais", None, "en français"))
    if _ENREGISTRE.search(t) and (m := _DOSSIER.search(texte)):
        dossier = re.split(r"\)|\.\s", m.group(1))[0].strip().rstrip(".").strip()
        sortie.append(("dossier", dossier, f"fichiers enregistrés dans {dossier}"))
    return sortie


def est_regle(categorie, texte):
    return _simple(categorie) == "preferences" and bool(_FORME.search(_simple(texte)))


def contre_securite(texte):
    return bool(CONTRE_SECURITE.search(_simple(texte)))


def durable(demande):
    """La demande donne une regle durable (« a partir de maintenant », « desormais », « toujours »...)."""
    return bool(_DURABLE.match(_simple(demande)))


def _mots(texte):
    import apprentissage
    return apprentissage._mots(_MOTS_DU_CONTROLE.sub(" ", _simple(texte)))


# 8u (grande epreuve du 03/12/2026 : « resumes de mails, cinq points » appliquee a un compte rendu de mission, sur trois
# mots eparpilles dans une demande de 4 000 caracteres) : une regle qui parle de mails n'est verifiee que si une boite
# mail a ete lue pendant la mission, meme quand ses mots touchent la demande
_SUJET_MAILS = (re.compile(r"\b(e-?mails?|mails?|courriels?)\b"),
                ("gmail__get_emails_content", "gmail__list_emails_metadata", "yahoo__get_emails_content",
                 "yahoo__list_emails_metadata"))
_PHRASES = re.compile(r"[^.;!?\n]+")


def _touche(mots_regle, demande):
    """8u : au moins 2 mots du sujet de la regle dans une MEME phrase de la demande (avant : sur toute la demande)."""
    return any(len(mots_regle & _mots(p)) >= 2 for p in _PHRASES.findall(str(demande or "")))


def applicables(souvenirs, demande, fiches=(), essai=False):
    """Les regles du carnet qui touchent la demande : (souvenir, controles). Une regle s'applique si elle partage au
    moins 2 mots de son sujet avec une meme phrase de la demande (8u), ou si elle mene a la meme fiche que la demande,
    ou si son sujet se reconnait aux outils de la mission (verifie a la fin, voir verifier). Jamais pour un temoin du
    banc (essai)."""
    if essai:
        return []
    noms = {f["nom"] for f in fiches}
    sortie = []
    for s in souvenirs:
        ctl = controles(s["texte"]) if est_regle(s["categorie"], s["texte"]) else None
        if not ctl:
            continue
        fiche = (competences.rechercher(s["texte"]) or [{}])[0].get("nom")
        sujet = [o for motif, outils in _SUJETS if motif.search(_simple(s["texte"])) for o in outils]
        mails = _SUJET_MAILS[1] if _SUJET_MAILS[0].search(_simple(s["texte"])) else ()
        if _touche(_mots(s["texte"]), demande) or (fiche and fiche in noms):
            sortie.append((s, ctl, mails))    # touche la demande : verifiee (8u : une regle des mails, si mail lu)
        elif sujet:
            sortie.append((s, ctl, sujet))    # verifiee seulement si l'un de ces outils a servi
    return sortie


def _points(reponse):
    return sum(1 for l in reponse.splitlines() if re.match(r"\s*(?:[-*•]|\d{1,2}[.)])\s+\S", l))


def _sources(reponse):
    i = max((m.start() for m in re.finditer(r"(?i)\bsources?\b", reponse)), default=-1)
    return i >= 0 and bool(re.search(r"https?://|\b[\w-]+\.(?:fr|com|org|net|eu|gouv|info|bzh|io)\b", reponse[i:], re.I))


def _sous(chemin, dossier):
    base = Path(dossier) if re.match(r"[A-Za-z]:\\", dossier) else Path.home() / dossier
    try:
        return os.path.normcase(os.path.realpath(chemin)).startswith(os.path.normcase(os.path.realpath(base)) + os.sep)
    except (OSError, ValueError):
        return False


def verifier(regles, reponse, fichiers_ecrits=(), outils_mission=()):
    """Les regles non respectees par la reponse : liste de (texte de la regle, ecart en une phrase, genre). Une regle dont le
    sujet se reconnait aux outils ne s'applique que si l'un de ces outils a servi pendant la mission."""
    ecarts = []
    for s, ctl, outils in regles:
        if outils and not set(outils) & set(outils_mission):
            continue
        for genre, valeur, libelle in ctl:
            ecart = None
            if genre == "points" and (n := _points(reponse)) > valeur:
                ecart = f"ta réponse a {n} points, la règle en demande {valeur} au plus"
            elif genre == "lignes" and (n := len([l for l in reponse.splitlines() if l.strip()])) > valeur:
                ecart = f"ta réponse a {n} lignes, la règle en demande {valeur} au plus"
            elif genre == "sources" and not _sources(reponse):
                ecart = "ta réponse ne se termine pas par la liste des sources (adresses des sites lus)"
            elif genre == "francais" and llm.anglais_dominant(reponse):
                ecart = "ta réponse contient un passage en anglais, la règle demande le français"
            elif genre == "dossier" and (hors := [c for c in fichiers_ecrits if not _sous(c, valeur)]):
                ecart = f"le fichier {hors[0]} n'est pas dans {valeur}"
            if ecart:
                ecarts.append((s["texte"], ecart, genre))
    return ecarts


def liste(ecarts):
    """Les lignes ajoutees a la relecture (agent.py) : une par regle non respectee. Jamais une regle de dossier : la
    relecture ne peut pas deplacer un fichier, elle affirmait le contraire (29/11/2026) ; le programme la note lui-meme."""
    return "".join(f"\n- REGLE DURABLE DE L'UTILISATEUR NON RESPECTEE : « {texte} » : {ecart}. Corrige ta reponse pour la "
                   "respecter." for texte, ecart, genre in ecarts if genre != "dossier")


def note(ecarts):
    """Toujours pas respectee apres la relecture : l'utilisateur est prevenu par le programme, la reponse n'est pas bloquee."""
    return "".join(f"\n\n(Agent Local : ta règle « {texte.rstrip('.')} » n'est pas respectée ici : {ecart}.)"
                   for texte, ecart, _ in ecarts)


def libelle(categorie, texte):
    """Pour « Ce que j'ai appris » : ce que le programme controle dans cette regle, ou ''."""
    ctl = controles(texte) if est_regle(categorie, texte) else None
    return f" — contrôlée avant chaque réponse : {', '.join(l for *_, l in ctl)}" if ctl else ""
