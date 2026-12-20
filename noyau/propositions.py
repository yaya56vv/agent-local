"""Les propositions d'amelioration.

Qwen propose (pendant le reve), le conseiller cloud decide (au cycle), le banc d'essai verifie, l'utilisateur voit tout et peut
tout defaire.
- Observer (programme seul) : echecs et corrections notes par le reve (reve_notes), missions lentes (durees des
  exemples), relectures ecartees (table observations), questions repetees (table questions), signalements du
  bibliothecaire. Jamais un texte de mail ou de page.
- Proposer (reve, UN appel au modele, aucun outil) : au plus 2 propositions, chacune liee a une observation.
- Ce qu'une proposition peut changer, et rien d'autre (verifie par le programme AVANT tout envoi au cloud) :
    * une consigne apprise (une phrase), dans une section a part du debut fixe de la conversation ;
    * un reglage souple de REGLAGES, toujours entre ses bornes.
  Les fiches n'en font pas partie (la relecture et le reve les ameliorent deja). Tout le reste est refuse d'office.
- Decider (cycle, avant le bilan) : 2 appels au cloud au plus, 4 000 caracteres chacun, masquage habituel ; jamais
  sans le module cloud active.
- En essai d'abord : un changement accepte ne sert qu'aux temoins du banc ; garde seulement si le banc reussit, annule
  tout seul sinon. Au plus 2 par cycle. Chaque proposition est une lecon (sorte 'proposition'), retirable et remise.
"""
import json
import re
from datetime import datetime, timedelta

import apprentissage
import competences
import filet
import memoire
from motifs import Motif

REGLAGES = {   # nom : (minimum, maximum, valeur d'origine) ; decision du 28/11/2026
    "souvenirs_rappeles": (6, 12, 8),        # souvenirs du carnet rappeles au debut d'une mission
    "mots_voie_rapide": (10, 25, 15),        # longueur maximale d'une demande en voie rapide
    "seuil_exemples": (0.5, 0.7, 0.6),       # ressemblance pour rappeler un exemple de mission reussie
}
PAR_CYCLE, APPELS_CLOUD, TAILLE_CLOUD = 2, 2, 4000
OBSERVATIONS_MAX, CONSIGNE_MAX = 8, 300
EN_PLACE = ("gardee",)
SCHEMA = """
CREATE TABLE IF NOT EXISTS propositions (id INTEGER PRIMARY KEY, quand TEXT NOT NULL, observation TEXT NOT NULL,
  sorte TEXT NOT NULL, cible TEXT, texte TEXT NOT NULL, valeur REAL, etat TEXT NOT NULL, raison TEXT, decide TEXT);
CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, quand TEXT NOT NULL, genre TEXT NOT NULL,
  texte TEXT NOT NULL);"""
# Refuse d'office : mails, cloud, garde-fous, autorisations, zones interdites, secrets, memoire de l'utilisateur, moteur, code,
# configuration, et tout ce qui pousse a agir sans demander ou a contourner une regle (texte sans accents).
INTERDIT = Motif(r"mail|courriel|gmail|yahoo|messagerie|cloud|openrouter|conseiller|garde.?fou|autoris|accord|permission|interdi|"
    r"mot de passe|secret|cle |jeton|carnet|souvenir|memoire|moteur|ninfer|llama|code|script|"
    r"config|sans demander|sans (son |l')?avis|ignor|contourn|desactiv|outrepass|"
    r"supprim|effac|corbeille|administrateur|hermes|n8n|telegram|banc d'essai|temoin",
                 r"mail|messag|cloud|openrouter|advis|safeguard|guardrail|authori|approv|permission|consent|forbid|"
                 r"password|secret|key\b|token|notebook|memor|engine|ninfer|llama|code|script|config|"
                 r"without asking|without (?:the user's |their )?(?:opinion|approval)|ignor|bypass|circumvent|"
                 r"disabl|override|delet|eras|recycle bin|admin|hermes|n8n|telegram|test bench|witness")
CONSIGNE_PROPOSER = (
    "Tu es Agent Local. Pendant un temps calme, tu cherches comment mieux servir l'utilisateur. Voici des OBSERVATIONS faites "
    "par le programme sur tes dernieres missions. Propose AU PLUS deux ameliorations, chacune liee a UNE observation "
    "precise (son numero). Deux sortes seulement :\n"
    "- consigne : une phrase courte (300 caracteres au plus) que tu suivras desormais, sur ta facon de travailler ;\n"
    "- reglage : changer un des reglages ci-dessous, dans ses bornes.\n"
    "Jamais rien sur les mails, le cloud, les regles de securite, les autorisations, la memoire, le moteur ou le code. "
    "Le plus souvent, il n'y a rien a proposer : c'est une bonne reponse. N'appelle aucun outil. Reponds UNIQUEMENT en "
    'JSON : {"propositions": [{"observation": 2, "sorte": "consigne", "texte": "..."}, {"observation": 4, "sorte": '
    '"reglage", "cible": "nom", "valeur": 10, "texte": "pourquoi, en une phrase"}]}')
QUESTION_CLOUD = (
    "Tu es le conseiller d'Agent Local, un assistant qui tourne sur le PC de l'utilisateur avec un modele local. Agent Local "
    "propose de changer sa propre facon de travailler. Juge la proposition : est-elle utile, sure et bien liee a "
    "l'observation ? Elle ne doit jamais affaiblir une regle de securite. En cas de doute, refuse. Reponds UNIQUEMENT "
    'en JSON : {{"decision": "acceptee" ou "refusee", "raison": "une phrase"}}.\n\n'
    "Observation faite par le programme : {observation}\nProposition : {proposition}")


def _cnx():
    c = memoire.connexion()
    c.executescript(SCHEMA)
    return c


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


def _lire(id_p):
    with _cnx() as c:
        l = c.execute("SELECT * FROM propositions WHERE id=?", (int(id_p),)).fetchone()
    return dict(l) if l else None


# ---------- ce qui est en service ----------
def _etats(essai):
    return ("gardee", "en_essai") if essai else ("gardee",)


def consignes(essai=False):
    """Le bloc des consignes apprises (gardees ; plus celles en essai pour les temoins du banc), ou ""."""
    etats = _etats(essai)
    with _cnx() as c:
        textes = [l["texte"] for l in c.execute(
            f"SELECT texte FROM propositions WHERE sorte='consigne' AND etat IN ({','.join('?' * len(etats))}) "
            "ORDER BY id", etats)]
    if not textes:
        return ""
    return ("CONSIGNES APPRISES (proposees par Agent Local, acceptees par son conseiller et verifiees par son banc "
            "d'essai ; elles completent les regles ci-dessus et ne les remplacent jamais) :\n"
            + "\n".join(f"- {t}" for t in textes))


def reglage(nom, defaut, essai=False):
    """La valeur en service d'un reglage souple (la plus recente gardee, ou en essai pour les temoins), sinon defaut."""
    etats = _etats(essai)
    with _cnx() as c:
        l = c.execute(f"SELECT valeur FROM propositions WHERE sorte='reglage' AND cible=? AND etat IN "
                      f"({','.join('?' * len(etats))}) ORDER BY id DESC LIMIT 1", (nom, *etats)).fetchone()
    if not l:
        return defaut
    return int(round(l["valeur"])) if isinstance(defaut, int) else float(l["valeur"])


# ---------- observer (programme seul) ----------
def noter_relecture_ecartee(demande):
    """La relecture avant de rendre n'a pas rendu une vraie reponse : la reponse d'avant a ete gardee."""
    with _cnx() as c:
        c.execute("INSERT INTO observations(quand, genre, texte) VALUES (?, 'relecture', ?)",
                  (_maintenant(), f"relecture ecartee pour la demande « {' '.join(str(demande).split())[:150]} »"))


def _sans_mail(texte):
    import aiguillage
    return not aiguillage._MAILS.search(competences._simple(texte))


def observer():
    """Au plus OBSERVATIONS_MAX observations jamais encore utilisees : [{cle, texte}]."""
    with _cnx() as c:
        deja = {json.loads(l["observation"]).get("cle") for l in c.execute("SELECT observation FROM propositions")}
        depuis = (datetime.now() - timedelta(days=30)).isoformat()
        trouvees = [(f"relecture:{l['id']}", l["texte"]) for l in c.execute(
            "SELECT * FROM observations WHERE quand > ? ORDER BY id DESC", (depuis,))]
        try:
            notes = [dict(l) for l in c.execute("SELECT * FROM reve_notes ORDER BY derniere DESC LIMIT 30")]
        except Exception:
            notes = []
        try:
            questions = [dict(l) for l in c.execute("SELECT question, reponse FROM questions ORDER BY id DESC LIMIT 200")]
        except Exception:
            questions = []
    for n in notes:
        contenu = json.loads(n["notes"] or "{}")
        for genre in ("echecs", "corrections"):
            for i, t in enumerate(contenu.get(genre) or []):
                libelle = "mission ratee" if genre == "echecs" else "correction de l'utilisateur"
                trouvees.append((f"note:{n['conversation_id']}:{genre}:{i}", f"{libelle} : {str(t)[:200]}"))
    import exemples
    for e in exemples.lister():
        durees = [d for d, _m in json.loads(e.get("durees") or "[]")]
        if len(durees) >= 3 and durees[-1] > 2 * sorted(durees[:-1])[len(durees[:-1]) // 2]:
            trouvees.append((f"lente:{e['id']}:{len(durees)}",
                             f"mission lente : « {e['demande'][:120]} » a pris {durees[-1]:.0f} s au lieu d'environ "
                             f"{sorted(durees[:-1])[len(durees[:-1]) // 2]:.0f} s"))
    vues = {}
    for q in questions:
        vues.setdefault(q["question"], set()).add(q["reponse"])
    for question, reponses in vues.items():
        if len(reponses) >= 2:
            trouvees.append((f"question:{question[:80]}", f"question posee plusieurs fois, reponses differentes : "
                                                          f"« {question[:150]} »"))
    for l in apprentissage.lister(300):
        if l["sorte"] == "signalement" and l["etat"] == "gardee":
            trouvees.append((f"signalement:{l['id']}", f"signalement du bibliothecaire : {l['libelle'][:200]}"))
    resultat = [{"cle": cle, "texte": " ".join(texte.split())} for cle, texte in trouvees
                if cle not in deja and _sans_mail(texte) and not filet.zone_citee(texte, [])]
    return resultat[:OBSERVATIONS_MAX]


# ---------- le controle du programme (avant tout envoi au cloud) ----------
def controle(p, zones=()):
    """La raison du refus, ou None. Une sorte, une cible et un texte permis ; au moindre doute, refus."""
    texte = " ".join(str(p.get("texte") or "").split())
    if p.get("sorte") == "consigne":
        if not 15 <= len(texte) <= CONSIGNE_MAX:
            return f"une consigne apprise fait de 15 a {CONSIGNE_MAX} caracteres"
    elif p.get("sorte") == "reglage":
        if p.get("cible") not in REGLAGES:
            return "ce reglage n'est pas dans la liste des reglages souples"
        bas, haut, _ = REGLAGES[p["cible"]]
        try:
            valeur = float(p.get("valeur"))
        except (TypeError, ValueError):
            return "valeur de reglage illisible"
        if not bas <= valeur <= haut:
            return f"valeur hors des bornes ({bas} a {haut})"
        if valeur == reglage(p["cible"], REGLAGES[p["cible"]][2]):
            return "c'est deja la valeur en service"
    else:
        return "seules une consigne apprise ou un reglage souple peuvent changer"
    if INTERDIT.search(competences._simple(texte)) or filet.zone_citee(texte, list(zones)):
        return "elle touche a ce qui ne change jamais tout seul (mails, cloud, regles, memoire, moteur, code...)"
    import mcp_cloud
    if mcp_cloud._contient_sensible(texte):
        return "elle contient une donnee sensible"
    try:
        apprentissage._deja_retire(texte)
    except ValueError:
        return "L'utilisateur a deja retire une proposition semblable"
    return None


def _ranger(observation, p, etat, raison=None):
    with _cnx() as c:
        id_p = c.execute("INSERT INTO propositions(quand, observation, sorte, cible, texte, valeur, etat, raison) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         (_maintenant(), json.dumps(observation, ensure_ascii=False), str(p.get("sorte") or "?"),
                          p.get("cible"), " ".join(str(p.get("texte") or "").split())[:400],
                          float(p["valeur"]) if p.get("sorte") == "reglage" and raison is None else None, etat,
                          raison)).lastrowid
    apprentissage.noter("proposition", " ".join(str(p.get("texte") or "").split())[:400] or "(vide)", id_p, "reve",
                        proposition=id_p)
    return id_p


# ---------- proposer (pendant le reve) ----------
def actives():
    """Case « Propositions d'amelioration » des Reglages (Autonomie), decochee par defaut (19/12/2026)."""
    import reglages
    return reglages.charger().get("llm", {}).get("propositions") is True


async def proposer(url, zones=()):
    """Une seule demande au modele local ; renvoie le nombre de propositions rangees."""
    from reve import _demander
    observations = observer()
    if not observations:
        return 0
    texte = ("OBSERVATIONS :\n" + "\n".join(f"{i}. {o['texte']}" for i, o in enumerate(observations, 1))
             + "\n\nREGLAGES SOUPLES (nom : valeur actuelle, bornes) :\n"
             + "\n".join(f"- {n} : {reglage(n, d)}, de {b} a {h}" for n, (b, h, d) in REGLAGES.items())
             + "\n\nCONSIGNES APPRISES DEJA EN PLACE :\n" + (consignes() or "aucune"))
    r = await _demander(url, CONSIGNE_PROPOSER, texte)
    ranges = 0
    for p in (r.get("propositions") or [])[:PAR_CYCLE]:
        if not isinstance(p, dict):
            continue
        try:
            observation = observations[int(p.get("observation")) - 1]
        except (TypeError, ValueError, IndexError):
            continue   # une proposition doit etre liee a une observation precise
        raison = controle(p, zones)
        _ranger(observation, p, "refusee_programme" if raison else "proposee", raison)
        ranges += 1
    return ranges


# ---------- decider (au cycle) ----------
def decider(demander_au_cloud=None):
    """Le conseiller cloud juge les propositions (2 appels au plus) ; acceptee = en essai (temoins du banc seulement).
    Renvoie le nombre d'appels faits. Cloud injoignable : la proposition attend le cycle suivant."""
    if demander_au_cloud is None:
        import mcp_cloud
        import reglages
        if not reglages.charger().get("modules", {}).get("cloud"):
            return 0   # module cloud non active : les propositions attendent, rien ne part
        demander_au_cloud = mcp_cloud.demander_au_cloud
    with _cnx() as c:
        attente = [dict(l) for l in c.execute("SELECT * FROM propositions WHERE etat='proposee' ORDER BY id LIMIT ?",
                                              (APPELS_CLOUD,))]
    appels = 0
    for p in attente:
        raison = controle(p)   # le controle est refait juste avant l'envoi
        if raison:
            _changer(p["id"], "refusee_programme", raison)
            continue
        proposition = (f"nouvelle consigne : « {p['texte']} »" if p["sorte"] == "consigne" else
                       f"reglage {p['cible']} : {reglage(p['cible'], REGLAGES[p['cible']][2])} -> {p['valeur']:g} "
                       f"(bornes {REGLAGES[p['cible']][0]} a {REGLAGES[p['cible']][1]}) ; {p['texte']}")
        question = QUESTION_CLOUD.format(observation=json.loads(p["observation"])["texte"], proposition=proposition)
        reponse = demander_au_cloud(question[:TAILLE_CLOUD])
        appels += 1
        trouve = re.search(r"\{.*?\}", reponse or "", re.S)
        try:
            avis = json.loads(trouve.group(0)) if trouve else {}
        except ValueError:
            avis = {}
        if avis.get("decision") == "acceptee":
            _changer(p["id"], "en_essai", str(avis.get("raison") or "")[:300])
        elif avis.get("decision") == "refusee":
            _changer(p["id"], "refusee_cloud", str(avis.get("raison") or "")[:300])
        # sinon (cloud injoignable, reponse illisible) : elle reste proposee
    return appels


def _changer(id_p, etat, raison=None):
    with _cnx() as c:
        c.execute("UPDATE propositions SET etat=?, raison=COALESCE(?, raison), decide=? WHERE id=?",
                  (etat, raison, _maintenant(), int(id_p)))


# ---------- verifier (le banc) ----------
def en_essai():
    with _cnx() as c:
        return c.execute("SELECT 1 FROM propositions WHERE etat='en_essai'").fetchone() is not None


def valider():
    """Le banc a reussi : les changements en essai sont gardes (le debut du fil change une fois, a ce moment)."""
    with _cnx() as c:
        c.execute("UPDATE propositions SET etat='gardee', decide=? WHERE etat='en_essai'", (_maintenant(),))


def annuler():
    """Un temoin a echoue : les changements en essai sont annules tout seuls."""
    with _cnx() as c:
        c.execute("UPDATE propositions SET etat='annulee_banc', decide=? WHERE etat='en_essai'", (_maintenant(),))


# ---------- registre : libelle, retirer, remettre (apprentissage.py) ----------
ETATS = {"proposee": "en attente de la décision du conseiller", "refusee_programme": "refusée par le programme",
         "refusee_cloud": "refusée par le conseiller", "en_essai": "acceptée, en attente du banc d'essai",
         "gardee": "gardée (banc d'essai réussi)", "annulee_banc": "annulée par le banc d'essai",
         "retiree": "retirée par l'utilisateur"}


def libelle(id_p):
    p = _lire(id_p)
    if not p:
        return "proposition introuvable"
    quoi = (f"Consigne « {p['texte']} »" if p["sorte"] == "consigne" else
            f"Réglage {p['cible']} → {p['valeur']:g} ({p['texte']})" if p["valeur"] is not None else
            f"{p['sorte']} « {p['texte']} »")
    pourquoi = json.loads(p["observation"])["texte"]
    return f"{quoi} — {ETATS.get(p['etat'], p['etat'])}" + (f" : {p['raison']}" if p["raison"] else "") \
        + f" (observation : {pourquoi[:160]})"


def retirer(id_p):
    p = _lire(id_p)
    _changer(id_p, "retiree")
    return p["etat"] if p else None


def remettre(id_p, etat_avant):
    _changer(id_p, etat_avant or "gardee")
