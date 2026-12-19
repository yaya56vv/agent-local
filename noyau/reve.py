"""Le reve d'Agent Local (decision du 27/11/2026, MISSION_REVE.md / PLAN_REVE.md).

Peu apres chaque exploration du temps calme qui a note du neuf (decision du 29/11/2026 ; conditions verifiees
par app.py), le modele LOCAL relit
ses conversations et range sa memoire, par petits morceaux interruptibles :
  1. notes d'une conversation a la fois (gardees dans reve_notes : le reve suivant ne les refait pas) ;
  2. doublons reperes par le programme (souvenirs, pieges d'une fiche, fiches, exemples de missions reussies),
     confirmes un par un par le modele ;
  3. le bibliothecaire (bibliotheque.py, MISSION_BIBLIOTHECAIRE.md) : ce qui accompagne un echec ou ne sert plus
     (calcul seul), puis des paires du meme sujet jugees par le modele (contradiction -> signalement ; fait plus
     recent -> remplacement date d'un souvenir) ;
  4. synthese sur plusieurs conversations : souvenir contredit -> remplacement ; habitude ou erreur qui revient dans
     au moins deux conversations -> lecon.
Le modele propose (JSON, aucun outil) ; apprentissage.py verifie et ecrit, tout entre dans le registre (origine
'reve'), retirable. Une demande de l'utilisateur annule la tache (app._abandonner_fond) : seul le morceau en cours est perdu.
Jamais : souvenirs essentiels, garde-fous, configuration, ce que l'utilisateur a retire.
"""
import json
import re
import time
from datetime import datetime

import apprentissage
import bibliotheque
import competences
import etats
import memoire
import propositions
from llm import discuter

ECART_TACHE = 20              # minutes : pas de reve si une tache planifiee arrive avant
DUREE_MAX = 20 * 60           # secondes ; au-dela, arret propre, la suite au reve suivant
MAX_CHANGEMENTS = 5
MAX_FUSIONS_FICHES = 1
MAX_CONVERSATIONS = 20
TEXTE_MAX = 12000             # caracteres relus par conversation
NOTES_SYNTHESE = 60           # conversations notees donnees a la synthese, les plus recentes
SEUIL_DOUBLON = 0.5           # candidats seulement : le modele confirme

SCHEMA = """
CREATE TABLE IF NOT EXISTS reve_notes (conversation_id INTEGER PRIMARY KEY, nb_messages INTEGER NOT NULL,
  derniere TEXT NOT NULL, notes TEXT NOT NULL, quand TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reve_etat (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);"""

CONSIGNE_NOTES = (
    "Tu es Agent Local. Tu relis une conversation passee entre l'utilisateur et toi pour ta memoire a long terme. "
    "Note en phrases tres courtes, en francais : ce que l'utilisateur a demande ; ce qu'il a corrige ou precise sur ce qu'il "
    "veut ; ce qui a rate ; les faits durables sur lui ou ses decisions. Pas de chiffres ni de resultats propres a "
    "cette fois-ci. N'appelle aucun outil. Reponds UNIQUEMENT par un objet JSON : "
    '{"demandes": [], "corrections": [], "echecs": [], "faits": []} (listes vides s\'il n\'y a rien).')
CONSIGNE_DOUBLON = (
    "Tu es Agent Local et tu ranges ta memoire. Dis si les elements ci-dessous disent VRAIMENT la meme chose. "
    "Si oui, ecris UNE seule phrase qui garde TOUTES leurs informations, sans rien inventer. En cas de doute, non. "
    'N\'appelle aucun outil. Reponds UNIQUEMENT en JSON : {"meme": true, "texte": "..."} ou {"meme": false}.')
CONSIGNE_FICHES = (
    "Tu es Agent Local et tu ranges tes fiches de savoir-faire. Ces deux fiches servent-elles VRAIMENT au meme usage ? "
    "En cas de doute, non. Si oui, choisis la plus complete et ecris une description commune (a quoi elle sert et "
    'quand). N\'appelle aucun outil. Reponds UNIQUEMENT en JSON : {"meme": true, "garde": "nom-exact", '
    '"description": "..."} ou {"meme": false}.')
CONSIGNE_PAIRE = (
    "Tu es Agent Local et tu verifies ta memoire. Voici deux elements de ton savoir sur le meme sujet, le plus ancien "
    "d'abord, avec leur date. Se CONTREDISENT-ils (ils ne peuvent pas etre vrais tous les deux) ? Si le second est un "
    "fait plus recent qui rend le premier perime (nouvelle version, nouveau chiffre, situation qui a change), reponds "
    "remplace. S'ils peuvent etre vrais ensemble, ou en cas de doute, rien. A PART, dis aussi si l'un des deux n'est "
    "utile ou vrai que TANT QUE l'autre reste vrai (si l'autre change, il devient sans objet) : par exemple « criteres "
    "pour choisir un appartement » repose sur « L'utilisateur cherche un appartement », et l'abonnement a un club repose sur « L'utilisateur "
    "frequente ce club ». socle = le numero (1 ou 2) de celui qui sert de base, ou 0 s'ils ne dependent pas l'un de "
    "l'autre. N'appelle aucun outil. Reponds UNIQUEMENT en JSON : {\"verdict\": \"rien\", \"socle\": 0}, ou avec "
    "\"contradiction\" ou \"remplace\" et \"explication\": \"une phrase courte\".")
CONSIGNE_SYNTHESE = (
    "Tu es Agent Local. Pendant un temps calme, tu relis tes notes sur plusieurs conversations avec l'utilisateur, ton carnet "
    "et tes fiches. Propose SEULEMENT :\n"
    "- des remplacements : un souvenir du carnet (non essentiel) CONTREDIT par une conversation plus recente ; donne "
    "son numero, la phrase juste, et les conversations qui le prouvent ;\n"
    "- des lecons qui REVIENNENT dans au moins DEUX conversations differentes (une habitude, une demande repetee, une "
    "erreur qui se reproduit), de sorte fait, piege (fiche existante, ecrit comme une regle courte) ou methode.\n"
    "Le plus souvent il n'y a rien : c'est une bonne reponse. Ne propose rien de ce qui est deja dans le carnet ou "
    "les fiches, ni rien de semblable a ce que l'utilisateur a retire. {quota} propositions au plus.\n"
    "N'appelle aucun outil. Reponds UNIQUEMENT en JSON :\n"
    '{{"remplacements": [{{"souvenir": 12, "texte": "...", "preuves": [31]}}], "lecons": [{{"sorte": "fait", '
    '"categorie": "preferences", "texte": "...", "preuves": [12, 31]}}, {{"sorte": "piege", "fiche": "nom", '
    '"texte": "...", "preuves": [3, 8]}}, {{"sorte": "methode", "nom": "...", "description": "...", "quand": "...", '
    '"etapes": ["...", "..."], "pieges": [], "preuves": [5, 9]}}]}}')


# ---------- etat ----------
def _paroles(conversations):
    """Ce que l'utilisateur a dit lui-meme dans ces conversations (demandes et guidage) : un fait du reve doit en venir
    (apprentissage.dit_par_utilisateur, decision du 28/11/2026)."""
    return [m.get("content") or "" for i in sorted(conversations) for m in memoire.lire_conversation(i)
            if m["role"] == "user" and m.get("interne") in (None, False, "consigne") and not m.get("image")]


def _cnx():
    c = memoire.connexion()
    c.executescript(SCHEMA)
    return c


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


def _etat():
    with _cnx() as c:
        return {l["cle"]: l["valeur"] for l in c.execute("SELECT * FROM reve_etat")}


def _poser(cle, valeur):
    with _cnx() as c:
        c.execute("INSERT OR REPLACE INTO reve_etat(cle, valeur) VALUES (?,?)", (cle, json.dumps(valeur)))


def _lire(cle, defaut=None):
    v = _etat().get(cle)
    return json.loads(v) if v is not None else defaut


def _a_noter():
    """Conversations nouvelles ou continuees depuis leur derniere note, la plus recente d'abord."""
    with _cnx() as c:
        lignes = c.execute("""SELECT m.conversation_id AS id, COUNT(*) AS nb, MAX(m.ts) AS derniere
                              FROM messages m LEFT JOIN reve_notes n ON n.conversation_id = m.conversation_id
                              GROUP BY m.conversation_id HAVING n.nb_messages IS NULL OR COUNT(*) != MAX(n.nb_messages)
                              ORDER BY derniere DESC LIMIT ?""", (MAX_CONVERSATIONS,)).fetchall()
    return [dict(l) for l in lignes]


def du(exploration_neuve):
    """Faut-il rever ? Un reve interrompu reprend ; sinon, peu apres chaque exploration du temps calme, sauf si elle n'a
    rien note de nouveau (decision du 29/11/2026 : l'ancienne regle d'un reve par 24 h est supprimee)."""
    return _lire("commence", "") > _lire("fini", "") or bool(exploration_neuve)


# ---------- appels au modele ----------
async def _demander(url, consigne, texte):
    message = None
    async for genre, donnee in discuter(url, [{"role": "system", "content": consigne},
                                              {"role": "user", "content": texte}], [], 0.3):
        if genre == "fin":
            message = donnee
    trouve = re.search(r"\{.*\}", (message or {}).get("content") or "", re.S)
    try:
        resultat = json.loads(trouve.group(0)) if trouve and not message["tool_calls"] else {}
    except ValueError:
        resultat = {}
    return resultat if isinstance(resultat, dict) else {}


def _texte_conversation(cid):
    """Demandes, reponses finales, noms d'outils et echecs : jamais les resultats bruts (pages, mails)."""
    lignes = []
    for m in memoire.lire_conversation(cid):
        contenu = (m.get("content") or "").strip()
        if m.get("interne") not in (None, "consigne") or m.get("image"):
            continue
        if m["role"] == "user" and contenu:
            lignes.append(f"L'UTILISATEUR : {contenu}")
        elif m["role"] == "assistant":
            if m.get("tool_calls"):
                lignes.append("(outils : " + ", ".join(a["function"]["name"] for a in m["tool_calls"]) + ")")
            if contenu:
                lignes.append(f"AGENT : {contenu}")
        elif m["role"] == "tool" and etats.faute(m):
            lignes.append(f"ECHEC D'OUTIL : {contenu[:200]}")
    texte = "\n".join(lignes)
    return texte if len(texte) <= TEXTE_MAX else texte[:TEXTE_MAX // 2] + "\n[...]\n" + texte[-TEXTE_MAX // 2:]


# ---------- doublons (reperes par le programme) ----------
def _grouper(elements, texte):
    groupes, pris = [], set()
    for i, a in enumerate(elements):
        if i in pris:
            continue
        g = [i] + [j for j in range(i + 1, len(elements)) if j not in pris
                   and apprentissage.semblable(texte(a), texte(elements[j]), SEUIL_DOUBLON)]
        if len(g) > 1:
            pris.update(g)
            groupes.append([elements[k] for k in g[:4]])
    return groupes


def _doublons():
    """[(cle, sorte, donnees)] ; les groupes deja juges differents par un reve precedent sont sautes."""
    refuses = set(_lire("refuses", []))
    candidats = []
    for g in _grouper([s for s in memoire.lister() if not s["essentiel"]], lambda s: s["texte"]):
        candidats.append(("s:" + ",".join(str(s["id"]) for s in g), "souvenirs", g))
    fiches = competences.lister()
    for f in fiches:
        for g in _grouper(competences.pieges(f["contenu"]), lambda l: l):
            candidats.append((f"p:{f['nom']}:" + "|".join(g), "pieges", (f["nom"], g)))
    for g in _grouper(fiches, lambda f: f["description"]):
        candidats.append((f"f:{g[0]['nom']}|{g[1]['nom']}", "fiches", g[:2]))
    import exemples   # exemples de missions reussies presque identiques (MISSION_EXEMPLES.md)
    for g in _grouper(exemples.lister("en_place"), lambda e: e["demande"]):
        candidats.append(("e:" + ",".join(str(e["id"]) for e in g), "exemples", g))
    return [c for c in candidats if c[0] not in refuses]


# ---------- le reve ----------
async def rever(url, signaler):
    debut = time.monotonic()
    _poser("commence", _maintenant())
    await signaler({"type": "reve", "etat": "debut"})
    bilan = {"notes": 0, "changements": [], "signalements": 0, "propositions": 0, "termine": False}

    def reste():
        return time.monotonic() - debut < DUREE_MAX

    def ecrit(texte, outil, details):
        bilan["changements"].append(texte)
        memoire.journaliser(f"reve__{outil}", details, texte)

    # 1. notes, une conversation a la fois (chaque note est gardee aussitot)
    for conv in _a_noter():
        if not reste():
            break
        texte = _texte_conversation(conv["id"])
        notes = await _demander(url, CONSIGNE_NOTES, texte) if texte else {}
        with _cnx() as c:
            c.execute("INSERT OR REPLACE INTO reve_notes VALUES (?,?,?,?,?)",
                      (conv["id"], conv["nb"], conv["derniere"], json.dumps(notes, ensure_ascii=False), _maintenant()))
        bilan["notes"] += 1

    # 2. doublons, un groupe a la fois
    fiches_fusionnees = 0
    for cle, sorte, donnees in _doublons():
        if not reste() or len(bilan["changements"]) >= MAX_CHANGEMENTS:
            break
        if sorte == "fiches" and fiches_fusionnees >= MAX_FUSIONS_FICHES:
            continue
        if sorte == "souvenirs":
            r = await _demander(url, CONSIGNE_DOUBLON, "\n".join(f"- {s['texte']}" for s in donnees))
        elif sorte == "pieges":
            r = await _demander(url, CONSIGNE_DOUBLON, f"Pieges de la fiche {donnees[0]} :\n" + "\n".join(donnees[1]))
        elif sorte == "exemples":
            r = await _demander(url, CONSIGNE_DOUBLON, "Demandes de missions passees qui ont reussi :\n"
                                + "\n".join(f"- {e['demande']}" for e in donnees))
        else:
            r = await _demander(url, CONSIGNE_FICHES, "\n\n".join(
                f"FICHE {f['nom']} ({f['description']})\n{f['contenu'][:4000]}" for f in donnees))
        if r.get("meme") is not True:
            # seul un « non » net du modele classe le groupe ; une reponse inexploitable sera reposee au reve suivant
            if r.get("meme") is False:
                _poser("refuses", sorted(set(_lire("refuses", [])) | {cle}))
            continue
        try:
            if sorte == "souvenirs":
                ecrit(apprentissage.fusionner_souvenirs([s["id"] for s in donnees], r.get("texte")), "fusion",
                      {"souvenirs": [s["id"] for s in donnees]})
            elif sorte == "pieges":
                ecrit(apprentissage.fusionner_pieges(donnees[0], donnees[1], r.get("texte")), "fusion",
                      {"fiche": donnees[0]})
            elif sorte == "exemples":
                ecrit(apprentissage.fusionner_exemples([e["id"] for e in donnees]), "fusion",
                      {"exemples": [e["id"] for e in donnees]})
            else:
                noms = [f["nom"] for f in donnees]
                garde = r.get("garde") if r.get("garde") in noms else noms[0]
                autre = noms[1] if garde == noms[0] else noms[0]
                ecrit(apprentissage.fusionner_fiches(garde, autre, r.get("description")), "fusion",
                      {"fiches": noms})
                fiches_fusionnees += 1
        except (ValueError, OSError):   # refuse par le programme (essentiel, deja retire...) : pas redemande
            _poser("refuses", sorted(set(_lire("refuses", [])) | {cle}))

    # 3. le bibliothecaire : calcul seul, puis des paires du meme sujet (signaler, jamais decider)
    bilan["signalements"] = bibliotheque.examiner()
    for paire in bibliotheque.paires_a_juger():
        if not reste() or len(bilan["changements"]) >= MAX_CHANGEMENTS:
            break
        r = await _demander(url, CONSIGNE_PAIRE, f"1. ({paire['a'][0]}) {paire['texte_a']}\n"
                                                 f"2. ({paire['b'][0]}) {paire['texte_b']}")
        if r.get("verdict") not in ("rien", "contradiction", "remplace"):
            continue   # reponse inexploitable : la paire sera reposee au reve suivant
        remplacement, signales = bibliotheque.juger(paire, r["verdict"], str(r.get("explication") or ""),
                                                    r.get("socle"))
        bilan["signalements"] += signales
        if remplacement:
            ecrit(remplacement, "remplacement", {"souvenirs": [paire["a"][1], paire["b"][1]]})

    # 3 bis. les propositions d'amelioration (MISSION_PROPOSITIONS.md) : UN appel, au plus 2 propositions, jugees
    # ensuite par le conseiller cloud au cycle ; rien n'est applique ici
    if reste() and propositions.actives():
        bilan["propositions"] = await propositions.proposer(url)

    # 4. synthese sur plusieurs conversations
    quota = MAX_CHANGEMENTS - len(bilan["changements"])
    if reste() and quota > 0:
        await _synthese(url, quota, ecrit)
    if reste():
        bilan["termine"] = True
        _poser("fini", _maintenant())
    await signaler({"type": "reve", "etat": "fin", "bilan": bilan})
    return bilan


async def _synthese(url, quota, ecrit):
    with _cnx() as c:
        notes = [dict(l) for l in c.execute("SELECT * FROM reve_notes WHERE notes != '{}' ORDER BY derniere DESC "
                                            "LIMIT ?", (NOTES_SYNTHESE,))]
    if not notes:
        return
    dates = {n["conversation_id"]: n["derniere"] for n in notes}
    souvenirs = memoire.lister()
    with apprentissage._cnx() as c:
        retirees = [l["texte"] for l in c.execute("SELECT texte FROM lecons WHERE etat='retiree' AND sorte != 'lien'")]
    texte = ("NOTES SUR LES CONVERSATIONS (numero, date) :\n"
             + "\n".join(f"[conversation {n['conversation_id']}, {n['derniere'][:10]}] {n['notes']}" for n in notes)
             + "\n\nCARNET MODIFIABLE (numero, mise a jour) :\n"
             + "\n".join(f"[{s['id']}, {s['maj'][:10]}] {s['texte']}" for s in souvenirs if not s["essentiel"])
             + "\n\nCARNET ESSENTIEL (a ne jamais modifier) :\n"
             + "\n".join(f"- {s['texte']}" for s in souvenirs if s["essentiel"])
             + "\n\nFICHES : " + "; ".join(f"{f['nom']} ({f['description'][:120]})" for f in competences.lister())
             + "\n\nRETIRE PAR L'UTILISATEUR (ne rien proposer de semblable) :\n" + ("\n".join(f"- {t}" for t in retirees) or "rien"))
    r = await _demander(url, CONSIGNE_SYNTHESE.format(quota=quota), texte)
    faits = 0
    for p in (r.get("remplacements") or [])[:quota]:
        try:
            preuves = {int(i) for i in p.get("preuves") or [] if int(i) in dates}
            souvenir = next((s for s in souvenirs if s["id"] == int(p.get("souvenir", 0))), None)
            # contredit par une conversation PLUS RECENTE que le souvenir
            if not souvenir or not any(dates[i] > souvenir["maj"] for i in preuves):
                raise ValueError("aucune conversation plus recente ne le prouve")
            apprentissage.dit_par_utilisateur(str(p.get("texte") or ""), _paroles(preuves))   # jamais une deduction
            ecrit(apprentissage.remplacer_souvenir(souvenir["id"], p.get("texte"), "reve", sorted(preuves)), "remplacement",
                  {"souvenir": souvenir["id"], "preuves": sorted(preuves)})
            faits += 1
        except (ValueError, TypeError, OSError):
            continue
    for l in (r.get("lecons") or []):
        if faits >= quota:
            break
        try:
            preuves = {int(i) for i in l.get("preuves") or [] if int(i) in dates}
        except (ValueError, TypeError):
            continue
        if len(preuves) < 2:   # une habitude, c'est au moins deux conversations differentes
            continue
        for res in apprentissage.appliquer([l], origine="reve", maximum=1, paroles=_paroles(preuves)):
            if res["ecrit"]:
                ecrit(res["texte"], res["sorte"], {"preuves": sorted(preuves)})
                faits += 1
