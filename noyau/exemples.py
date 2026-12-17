"""Les missions reussies gardees comme exemples (decision du 27/11/2026, MISSION_EXEMPLES.md / PLAN_EXEMPLES.md).

Un exemple est la TRACE de ce qui a marche : la demande, le plan, les outils dans l'ordre, les pieges evites (essais
rates avant le bon outil), le temps. Il est ecrit par le PROGRAMME a partir du fil de la mission (aucun modele : gratuit,
immediat, identique dans tous les modes), juste apres la reponse. Au debut d'une mission, au plus UN exemple, le plus
proche, est rappele au modele s'il ressemble vraiment a la demande.
Place a cote des autres memoires : lecon = fait ou piege (carnet) ; fiche = methode redigee ; outil forge = calcul ;
exemple = chemin reel deja reussi.
Rangement a part dans le carnet (tables exemples / exemples_fts, meme moteur FTS5 que les souvenirs).
Tout passe au registre des lecons (sorte 'exemple'), retirable ; ce que l'utilisateur a retire ne revient jamais tout seul.
Jamais : texte de mail, de page ou de formulaire, secret, mention d'une zone interdite (meme deguisee).
"""
import json
import math
import statistics
from datetime import datetime

import apprentissage
import etats
import filet
import memoire
from mcp_cloud import _contient_sensible, _masquer   # memes refus et meme masquage que pour le cloud

SCHEMA = """
CREATE TABLE IF NOT EXISTS exemples (
  id INTEGER PRIMARY KEY, demande TEXT NOT NULL, etapes TEXT NOT NULL, appels TEXT NOT NULL, pieges TEXT NOT NULL,
  outils TEXT NOT NULL, duree REAL NOT NULL, meilleure_duree REAL NOT NULL, reussites INTEGER NOT NULL DEFAULT 1,
  conversation INTEGER, etat TEXT NOT NULL DEFAULT 'en_place', cree TEXT NOT NULL, maj TEXT NOT NULL,
  durees TEXT NOT NULL DEFAULT '[]');
CREATE VIRTUAL TABLE IF NOT EXISTS exemples_fts USING fts5(
  demande, content='exemples', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS e_ai AFTER INSERT ON exemples BEGIN
  INSERT INTO exemples_fts(rowid, demande) VALUES (new.id, new.demande); END;
CREATE TRIGGER IF NOT EXISTS e_ad AFTER DELETE ON exemples BEGIN
  INSERT INTO exemples_fts(exemples_fts, rowid, demande) VALUES ('delete', old.id, old.demande); END;
CREATE TRIGGER IF NOT EXISTS e_au AFTER UPDATE ON exemples BEGIN
  INSERT INTO exemples_fts(exemples_fts, rowid, demande) VALUES ('delete', old.id, old.demande);
  INSERT INTO exemples_fts(rowid, demande) VALUES (new.id, new.demande); END;"""

# Limites validees par l'utilisateur le 27/11/2026
DEMANDE_MAX, ETAPES_MAX, ARGUMENT_MAX, PIEGES_MAX, TAILLE_MAX, EXEMPLES_MAX = 300, 12, 80, 3, 1500, 200
SEUIL, MOTS_MIN = 0.6, 3              # ressemblance : 60 % des mots importants de la plus courte, et 3 mots au moins
SERVEURS_SANS_ARGUMENTS = ("gmail", "yahoo", "navigateur")   # seul le nom de l'outil est garde
OUTILS_IGNORES = ("plan_mission", "etape_faite", "noter", "poser_question")   # outils internes de suivi
CHAMPS_VERSION = ("demande", "etapes", "appels", "pieges", "outils", "duree", "meilleure_duree", "reussites")
# La duree annoncee (decision du 28/11/2026, MISSION_DUREE_ANNONCEE.md) : colonne « durees » = les DUREES_GARDEES
# dernieres durees de travail reussies [secondes, moteur], hors attente de l'utilisateur. Une mesure, pas un contenu : elle
# n'entre pas dans les versions du registre (CHAMPS_VERSION) et le modele ne la lit pas.
DUREES_GARDEES, MISSION_LONGUE = 5, 180   # secondes : au-dela, « mission longue »


def _cnx():
    c = memoire.connexion()
    c.executescript(SCHEMA)
    colonnes = {l[1] for l in c.execute("PRAGMA table_info(exemples)")}
    if "durees" not in colonnes:   # carnet d'avant le 28/11/2026
        c.execute("ALTER TABLE exemples ADD COLUMN durees TEXT NOT NULL DEFAULT '[]'")
    if "dernier_usage" in colonnes:   # remplace par la table usages du bibliothecaire (28/11/2026)
        c.execute("ALTER TABLE exemples DROP COLUMN dernier_usage")
    return c


def _durees(existantes, travail, moteur):
    """Les dernieres durees de travail, la nouvelle ajoutee (rien a ajouter sans mesure ou sans moteur connu)."""
    durees = json.loads(existantes or "[]")
    if travail is not None and moteur:
        durees.append([round(float(travail), 1), moteur])
    return json.dumps(durees[-DUREES_GARDEES:])


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


def _mots_communs(a, b):
    return len(apprentissage._mots(a) & apprentissage._mots(b))


def proches(a, b, seuil=SEUIL):
    """Deux demandes du meme travail : mots en commun ET meme verbe d'action (L'utilisateur, 28/11/2026 : « Resume le
    fichier... » et « Supprime le fichier... » dans le meme dossier etaient fondus dans un seul exemple)."""
    import aiguillage
    return (apprentissage.semblable(a, b, seuil) and _mots_communs(a, b) >= MOTS_MIN
            and aiguillage._verbe(aiguillage._texte(a)) == aiguillage._verbe(aiguillage._texte(b)))


def _lire(id_e):
    with _cnx() as c:
        l = c.execute("SELECT * FROM exemples WHERE id=?", (int(id_e),)).fetchone()
    return dict(l) if l else None


# ---------- extraire la trace d'une mission ----------
def _propre(texte, zones, maximum):
    """Texte sur une ligne, coupe ; None s'il cite une zone interdite ou contient un secret."""
    texte = " ".join(str(texte).split())
    if not texte or filet.zone_citee(texte, zones) or _contient_sensible(texte):
        return None
    return texte[:maximum]


def _resume_appel(cle, arguments, zones):
    nom = cle.replace("__", " › ")
    if cle.split("__")[0] in SERVEURS_SANS_ARGUMENTS:
        return nom
    morceaux = []
    for k, v in (arguments or {}).items():
        if isinstance(v, (dict, list)) or v in (None, ""):
            continue
        v = _propre(v, zones, ARGUMENT_MAX)
        if v and "\n" not in str(v):
            morceaux.append(f"{k}={v}")
    return f"{nom}({', '.join(morceaux)})" if morceaux else nom


def trace(messages, zones):
    """{demande, etapes, appels, pieges, outils} depuis le fil d'UNE mission (de la demande de l'utilisateur a la reponse),
    ou None s'il n'y a rien a garder. Avec une consigne de l'utilisateur en cours de route, seul le chemin suivi APRES la
    derniere consigne est garde (celui qui a marche)."""
    if not messages or not messages[0].get("content"):
        return None
    demande = _propre(messages[0]["content"], zones, DEMANDE_MAX)
    if not demande:
        return None   # demande qui cite une zone interdite ou un secret : pas d'exemple
    depart = max([i for i, m in enumerate(messages) if m.get("interne") == "consigne"] or [0])
    if depart:
        precision = _propre(messages[depart]["content"], zones, 120)
        if precision:
            demande = f"{demande} (precision de l'utilisateur : {precision})"[:DEMANDE_MAX + 130]
    resultats = {m.get("tool_call_id"): m.get("content") or "" for m in messages if m["role"] == "tool"}
    etapes, appels, pieges, outils = [], [], [], []
    for m in messages[depart:]:
        for a in m.get("tool_calls") or []:
            cle = a["function"]["name"]
            try:
                arguments = json.loads(a["function"].get("arguments") or "{}")
            except ValueError:
                arguments = {}
            if cle == "plan_mission":
                brutes = arguments.get("etapes") or []
                etapes = [e for e in (_propre(x, zones, 120) for x in ([brutes] if isinstance(brutes, str) else brutes)) if e]
            if cle in OUTILS_IGNORES:
                continue
            resultat = resultats.get(a["id"], "")
            if etats.faute(resultat):
                piege = _propre(f"{_resume_appel(cle, arguments, zones)} a echoue : {resultat.strip()[:100]}", zones, 200)
                if piege and len(pieges) < PIEGES_MAX:
                    pieges.append(piege)
            if etats.rate(resultat):   # 8q : seuls les gestes reussis font le chemin (ni attente, ni a confirmer)
                continue
            appels.append(_resume_appel(cle, arguments, zones))
            outils.append(cle)
    if not appels:
        return None   # aucun outil : simple question, rien a refaire
    t = {"demande": demande, "etapes": etapes[:ETAPES_MAX], "appels": appels[:ETAPES_MAX], "pieges": pieges,
         "outils": sorted(set(outils))}
    while len(json.dumps(t, ensure_ascii=False)) > TAILLE_MAX and (t["appels"] or t["pieges"] or t["etapes"]):
        (t["pieges"] or t["appels"] or t["etapes"]).pop()   # on raccourcit par la fin jusqu'a tenir la limite
    return t


# ---------- garder ----------
def _version(e):
    return {k: e[k] for k in CHAMPS_VERSION}


def _ecrire_version(id_e, v):
    with _cnx() as c:
        c.execute(f"UPDATE exemples SET {', '.join(k + '=?' for k in CHAMPS_VERSION)}, maj=? WHERE id=?",
                  [v[k] for k in CHAMPS_VERSION] + [_maintenant(), int(id_e)])


def garder(messages, duree, conversation, zones, travail=None, moteur=None):
    """Apres une mission reussie : cree l'exemple, ou met a jour l'exemple proche (silencieusement si le chemin est
    le meme). Renvoie (id de l'exemple, version d'avant ou None s'il vient d'etre cree), ou (None, None). Ce que l'utilisateur a
    retire ne revient pas. La version d'avant permet d'annuler l'exemple si l'utilisateur corrige la mission (annuler).
    travail : duree sans l'attente de l'utilisateur, gardee avec le moteur pour la duree annoncee."""
    t = trace(messages, zones)
    if not t:
        return None, None
    with _cnx() as c:
        existants = [dict(l) for l in c.execute("SELECT * FROM exemples WHERE etat IN ('en_place', 'retire')")]
    if any(e["etat"] == "retire" and proches(t["demande"], e["demande"]) for e in existants):
        return None, None
    proche = next((e for e in existants if e["etat"] == "en_place" and proches(t["demande"], e["demande"])), None)
    duree = round(float(duree), 1)
    if proche:
        nouvelle = {**_version(proche), "etapes": json.dumps(t["etapes"], ensure_ascii=False),
                    "appels": json.dumps(t["appels"], ensure_ascii=False),
                    "pieges": json.dumps(t["pieges"], ensure_ascii=False), "outils": json.dumps(t["outils"]),
                    "duree": duree, "meilleure_duree": min(proche["meilleure_duree"], duree),
                    "reussites": proche["reussites"] + 1}
        meme_chemin = json.loads(proche["appels"]) and [a.split("(")[0] for a in json.loads(proche["appels"])] == \
            [a.split("(")[0] for a in t["appels"]]
        _ecrire_version(proche["id"], nouvelle)
        with _cnx() as c:
            c.execute("UPDATE exemples SET conversation=?, durees=? WHERE id=?",
                      (conversation, _durees(proche["durees"], travail, moteur), proche["id"]))
        if not meme_chemin:   # chemin different : visible dans le registre et le bilan ; sinon mise a jour silencieuse
            apprentissage.noter("exemple", proche["demande"], proche["id"], "programme", action="maj",
                                precedente=_version(proche), apres=nouvelle)
        return proche["id"], proche
    with _cnx() as c:
        id_e = c.execute("""INSERT INTO exemples(demande, etapes, appels, pieges, outils, duree, meilleure_duree,
                            conversation, cree, maj, durees) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (t["demande"], json.dumps(t["etapes"], ensure_ascii=False),
                          json.dumps(t["appels"], ensure_ascii=False), json.dumps(t["pieges"], ensure_ascii=False),
                          json.dumps(t["outils"]), duree, duree, conversation, _maintenant(), _maintenant(),
                          _durees(None, travail, moteur))).lastrowid
    apprentissage.noter("exemple", t["demande"], id_e, "programme", action="creation",
                        etapes=len(t["appels"]), duree=duree)
    _limiter()
    return id_e, None


def _limiter():
    """200 exemples en place au plus : celui qui n'a pas servi depuis le plus longtemps (rappels comptes par le
    bibliothecaire) est mis de cote (ligne dans le bilan), recuperable."""
    import bibliotheque
    with bibliotheque._cnx() as c:
        en_trop = c.execute("SELECT COUNT(*) FROM exemples WHERE etat='en_place'").fetchone()[0] - EXEMPLES_MAX
        if en_trop > 0:
            dernier = bibliotheque.dernier_usage_sql("exemple", "exemples.id")
            for l in c.execute(f"""SELECT id FROM exemples WHERE etat='en_place'
                                   ORDER BY COALESCE({dernier}, maj) LIMIT ?""", (en_trop,)).fetchall():
                c.execute("UPDATE exemples SET etat='mis_de_cote', maj=? WHERE id=?", (_maintenant(), l["id"]))


def mis_de_cote_depuis(date):
    with _cnx() as c:
        return [l["demande"] for l in c.execute("SELECT demande FROM exemples WHERE etat='mis_de_cote' AND maj > ?",
                                                (date or "",))]


def _effacer(id_e):
    with apprentissage._cnx() as c:   # l'exemple et sa ligne au registre
        c.execute("DELETE FROM lecons WHERE sorte='exemple' AND cible=?", (str(id_e),))
    with _cnx() as c:
        c.execute("DELETE FROM exemples WHERE id=?", (int(id_e),))


def annuler(id_e, avant):
    """L'utilisateur corrige la mission qui a garde cet exemple (28/11/2026) : l'exemple qu'elle a cree est
    efface ; celui qu'elle a mis a jour retrouve sa version d'avant (durees comprises). Ce n'est pas un retrait : un
    bon exemple semblable pourra revenir."""
    if avant is None:
        _effacer(id_e)
        return
    _ecrire_version(id_e, _version(avant))
    with _cnx() as c:
        c.execute("UPDATE exemples SET conversation=?, durees=? WHERE id=?",
                  (avant["conversation"], avant["durees"], int(id_e)))


def rattacher_correction(id_nouveau, demande_precedente, id_precedent=None):
    """La derniere mission CORRIGEAIT ou PRECISAIT la precedente (reconnu par le programme : agent._aiguiller) : son
    chemin (celui qui a marche) remplace celui de l'exemple precedent, et l'exemple de la seule precision disparait.
    Sans exemple precedent (il venait de la mission corrigee et a ete efface), l'exemple de la correction prend la
    demande d'origine : une precision seule (« Seulement les transports. ») est inutilisable."""
    nouveau = _lire(id_nouveau)
    if not nouveau or nouveau["etat"] != "en_place":
        return None
    precision = nouveau["demande"][:120]
    precedent = _lire(id_precedent) if id_precedent else None
    if not precedent or precedent["etat"] != "en_place" or precedent["id"] == nouveau["id"]:
        apres = {**_version(nouveau),
                 "demande": f"{demande_precedente[:DEMANDE_MAX]} (precision de l'utilisateur : {precision})"[:DEMANDE_MAX + 130]}
        _ecrire_version(nouveau["id"], apres)
        return nouveau["id"]
    apres = {**_version(nouveau), "demande": f"{precedent['demande']} (precision de l'utilisateur : {precision})"[:DEMANDE_MAX + 130],
             "reussites": precedent["reussites"], "meilleure_duree": nouveau["duree"]}
    _ecrire_version(precedent["id"], apres)
    _effacer(nouveau["id"])
    apprentissage.noter("exemple", apres["demande"], precedent["id"], "programme", action="maj",
                        precedente=_version(precedent), apres=apres)
    return precedent["id"]


# ---------- utiliser ----------
def chercher(demande, outils_disponibles, seuil=SEUIL):
    """L'exemple en place le plus proche de la demande, ou None (rien d'injecte en dessous du seuil). Un exemple dont
    un outil n'existe plus (outil forge retire, MCP debranche) n'est pas propose. seuil : reglage souple des
    propositions d'amelioration (propositions.REGLAGES) ; le tri des doublons garde toujours SEUIL."""
    requete = memoire._requete_fts(demande or "")
    if not requete:
        return None
    with _cnx() as c:
        lignes = [dict(l) for l in c.execute("""SELECT e.* FROM exemples_fts f JOIN exemples e ON e.id = f.rowid
                                                WHERE exemples_fts MATCH ? AND e.etat='en_place'
                                                ORDER BY bm25(exemples_fts) LIMIT 5""", (requete,))]
    for e in lignes:
        if proches(demande, e["demande"], seuil) and set(json.loads(e["outils"])) <= set(outils_disponibles):
            return e   # le rappel est compte en fin de mission par le bibliothecaire
    return None


def ecrire_duree(secondes):
    """Une duree arrondie, c'est une indication : 5 s pres sous la minute, 30 s pres sous 10 min, puis la minute."""
    def arrondi(pas):   # arrondi habituel (2,5 -> 3), pas celui de Python (2,5 -> 2)
        return pas * math.floor(secondes / pas + 0.5)
    if arrondi(5) < 60:
        return f"{max(10, arrondi(5))} s"
    if arrondi(30) < 600:
        minutes, reste = divmod(arrondi(30), 60)
        return f"{minutes} min {reste}" if reste else f"{minutes} min"
    return f"{arrondi(60) // 60} min"


def annonce(e, moteur):
    """La duree annoncee au debut d'une mission (texte pour la fenetre), ou None : seulement les durees du moteur en
    service ; mediane des dernieres ; fourchette si 3 durees au moins et la plus longue au moins le double de la plus
    courte. Fait par le programme, jamais montre au modele, jamais une limite."""
    durees = [d for d, m in json.loads((e or {}).get("durees") or "[]") if moteur and m == moteur]
    if not durees:
        return None
    mediane = statistics.median(durees)
    texte = f"environ {ecrire_duree(mediane)}"
    if len(durees) >= 3 and max(durees) >= 2 * min(durees) and ecrire_duree(min(durees)) != ecrire_duree(max(durees)):
        texte = f"entre {ecrire_duree(min(durees))} et {ecrire_duree(max(durees))}"
    return f"⏱ mission longue, {texte}" if mediane >= MISSION_LONGUE else f"⏱ {texte}"


def texte_pour_le_modele(e, masquer=False):
    """Le bloc du message systeme. masquer=True (mode secours, chef dans le cloud) : adresses, telephones et chemins
    remplaces par des reperes, comme pour le conseiller cloud."""
    etapes, appels, pieges = json.loads(e["etapes"]), json.loads(e["appels"]), json.loads(e["pieges"])
    texte = (f"EXEMPLE D'UNE MISSION SEMBLABLE QUI A REUSSI ({e['reussites']} fois, en {e['meilleure_duree']:.0f} s au "
             f"mieux) : demande « {e['demande']} »\n"
             + (("Plan suivi : " + " ; ".join(f"{i}. {x}" for i, x in enumerate(etapes, 1)) + "\n") if etapes else "")
             + "Outils, dans l'ordre : " + " ; ".join(appels) + "\n"
             + (("Pieges evites : " + " ; ".join(pieges) + "\n") if pieges else "")
             + "Inspire-toi de ce chemin qui a marche pour aller droit au but, sans le recopier aveuglement : "
               "la demande d'aujourd'hui peut differer.")
    return _masquer(texte)[0] if masquer else texte


# ---------- registre : retirer / remettre / fusionner ----------
def changer_etat(id_e, etat):
    with _cnx() as c:
        c.execute("UPDATE exemples SET etat=?, maj=? WHERE id=?", (etat, _maintenant(), int(id_e)))


def restaurer(id_e, version):
    """Remet une version (dict) ; renvoie la version actuelle, pour revenir en arriere dans l'autre sens."""
    e = _lire(id_e)
    if not e:
        raise ValueError(f"exemple {id_e} introuvable")
    actuelle = _version(e)
    _ecrire_version(id_e, version)
    return actuelle


def lister(etat="en_place"):
    with _cnx() as c:
        return [dict(l) for l in c.execute("SELECT * FROM exemples WHERE etat=? ORDER BY maj DESC", (etat,))]
