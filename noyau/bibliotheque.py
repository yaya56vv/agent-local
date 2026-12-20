"""Le bibliothecaire d'Agent Local (decision du 28/11/2026).

Il veille sur les piles de savoir : souvenirs, fiches et leurs pieges, exemples, outils forges.
  1. Compter (programme seul, fin de mission, quelques millisecondes) : chaque souvenir non essentiel, fiche et exemple
     rappele, et si la mission a reussi (table usages). Les outils forges gardent leurs propres compteurs (forge.py,
     chaque vrai appel) : ils ne sont pas recomptes ici.
  2. Reperer par le calcul ce qui accompagne souvent un echec ou ne sert plus (examiner).
  3. Comprendre pendant le reve (reve.py) : le modele LOCAL juge des paires du meme sujet (paires_a_juger, au plus
     10 par reve, jamais deux fois la meme) : rien, contradiction, ou le plus recent remplace l'autre (souvenirs dates).
  4. Signaler, jamais decider : chaque signalement est une lecon (sorte 'signalement', origine 'bibliothecaire') du
     volet « Ce que j'ai appris » et du bilan (apres 5 missions de l'utilisateur). Retirer retire l'element vise, Remettre le remet. Une
     contradiction donne un signalement pour CHACUN des deux elements, le plus ancien d'abord (L'utilisateur, 28/11/2026).
Rien ne part au cloud ; aucun garde-fou n'est touche.
"""
import hashlib
import json
from datetime import datetime, timedelta

import apprentissage
import competences
import memoire
from langue import t as tr

SCHEMA = """
CREATE TABLE IF NOT EXISTS usages (id INTEGER PRIMARY KEY, quand TEXT NOT NULL, conversation INTEGER,
  pile TEXT NOT NULL, element TEXT NOT NULL, reussie INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS biblio_paires (cle TEXT PRIMARY KEY, a TEXT NOT NULL, b TEXT NOT NULL, verdict TEXT,
  quand TEXT NOT NULL);"""
# Seuils valides par l'utilisateur le 28/11/2026
RAPPELS_MIN, TAUX_ECHEC, FOIS_LA_MOYENNE = 4, 0.6, 1.5
JOURS_SANS_USAGE, ECHECS_DE_SUITE, JOURS_ENTRE_SIGNALEMENTS = 60, 3, 30
PAIRES_PAR_REVE, MOTS_COMMUNS = 10, 3
# Memoire a dependances (29/11/2026) : deux SOUVENIRS sont compares des qu'ils partagent un mot important long
# (« L'utilisateur cherche un appartement » / « Criteres pour choisir un appartement » n'ont que « appartement » en commun). Chaque paire n'est
# jugee qu'une fois : 16 paires pour le carnet du 28/11 (25 souvenirs), deux reves.
MOT_LONG = 5
NOMS = {"souvenir": tr("bibliotheque.le_souvenir"), "piege": tr("bibliotheque.le_piege"), "fiche": tr("bibliotheque.la_fiche"), "exemple": "l'exemple"}


def _cnx():
    c = memoire.connexion()
    c.executescript(SCHEMA)
    return c


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


# ---------- 1. compter ----------
def noter_mission(conversation, souvenirs, fiches, exemple, reussie):
    """Fin de mission : ce qui a ete rappele, et l'issue. Les souvenirs essentiels, toujours rappeles, ne comptent pas."""
    elements = ([("souvenir", str(s["id"])) for s in souvenirs if not s["essentiel"]]
                + [("fiche", f["nom"]) for f in fiches] + ([("exemple", str(exemple["id"]))] if exemple else []))
    with _cnx() as c:
        c.executemany("INSERT INTO usages(quand, conversation, pile, element, reussie) VALUES (?,?,?,?,?)",
                      [(_maintenant(), conversation, p, e, int(bool(reussie))) for p, e in elements])


def dernier_usage_sql(pile, colonne):
    """Morceau de requete : date du dernier rappel d'un element (exemples._limiter)."""
    return f"(SELECT MAX(quand) FROM usages WHERE pile='{pile}' AND element=CAST({colonne} AS TEXT))"


# ---------- les elements ----------
def _element(pile, element):
    """(texte, date) de l'element s'il est encore en place, sinon None."""
    if pile == "souvenir":
        s = memoire.lire(element)
        return (s["texte"], s["vrai_depuis"] or s["cree"]) if s and not s["vrai_jusqu"] else None
    if pile in ("fiche", "piege"):
        nom, _, ligne = element.partition("|")
        f = competences.lire(nom)
        if not f:
            return None
        if pile == "fiche":
            return f["description"], f["maj"]
        return (ligne, f["maj"]) if "- " + ligne in competences.pieges(f["contenu"]) else None
    if pile == "exemple":
        import exemples
        e = exemples._lire(element)
        return (e["demande"], e["cree"]) if e and e["etat"] == "en_place" else None
    if pile == "outil":
        import forge
        o = forge.lire(element)
        return (f"{o['nom']} : {o['description']}", o["cree"]) if o else None
    return None


def _a_comparer_maintenant():
    """[((pile, element), texte, date)] : les elements qui peuvent se contredire (souvenirs vrais, fiches, pieges)."""
    elements = [(("souvenir", str(s["id"])), s["texte"], s["vrai_depuis"] or s["cree"]) for s in memoire.lister()]
    for f in competences.lister():
        elements.append((("fiche", f["nom"]), f["description"], f["maj"]))
        elements += [(("piege", f"{f['nom']}|{l[2:]}"), l[2:], f["maj"]) for l in competences.pieges(f["contenu"])]
    return elements


# ---------- 4. signaler ----------
def _signaler(pile, element, genre, raison):
    """Une lecon « signalement », sauf si l'element n'est plus en place, si l'utilisateur l'a deja retire par un signalement,
    ou s'il a deja ete signale pour la meme chose depuis moins de 30 jours."""
    trouve = _element(pile, element)
    if not trouve:
        return False
    cible, recent = f"{pile}:{element}", (datetime.now() - timedelta(days=JOURS_ENTRE_SIGNALEMENTS)).isoformat()
    with apprentissage._cnx() as c:
        for l in c.execute("SELECT etat, quand, detail FROM lecons WHERE sorte='signalement' AND cible=?", (cible,)):
            d = json.loads(l["detail"] or "{}")
            if l["etat"] == "retiree":
                return False
            if d.get("genre") == genre and l["quand"] > recent and (genre != "contradiction" or d.get("raison") == raison):
                return False
    apprentissage.noter("signalement", trouve[0][:300], cible, "bibliothecaire", pile=pile, element=element,
                        genre=genre, raison=raison)
    return True


def signaler_contradiction(a, b, explication):
    """Un signalement pour chacun des deux elements, le plus ancien d'abord (il vient en premier dans le bilan)."""
    ea, eb = _element(*a), _element(*b)
    if not ea or not eb:
        return 0
    paire = sorted([(a, ea, eb), (b, eb, ea)], key=lambda x: x[1][1])
    suite = f" ({explication.strip()[:200]})" if explication and explication.strip() else ""
    return sum(_signaler(x[0], x[1], "contradiction", tr("bibliotheque.se_contredit_avec", v1=autre[0][:150], suite=suite))
               for x, _, autre in paire)


def signaler_voisins(ancien, nouveau, ids):
    """Seance 8 du 28/11/2026 : « j'ai trouve un appartement » a remplace le souvenir de la recherche, mais « Criteres
    de l'utilisateur pour choisir un appartement » est reste vrai et revenait dans chaque rappel. Apres un remplacement, les souvenirs
    encore vrais (notes d'exploration exceptees) qui partagent au moins MOTS_COMMUNS mots importants avec l'ancien ou
    le nouveau texte sont signales (Retirer, jamais retires seuls). Renvoie [(id, texte)] signales."""
    import exploration
    mots = (apprentissage._mots(ancien), apprentissage._mots(nouveau))
    voisins = [s for s in memoire.lister() if s["id"] not in ids and s["categorie"] != exploration.CATEGORIE
               and any(len(m & apprentissage._mots(s["texte"])) >= MOTS_COMMUNS for m in mots)]
    raison = tr("bibliotheque.peut_etre_depasse_depuis_le", v1=nouveau.strip()[:150])
    return [(s["id"], s["texte"]) for s in voisins if _signaler("souvenir", str(s["id"]), "voisin", raison)]


# ---------- 2. reperer par le calcul ----------
def examiner():
    """Ce qui accompagne souvent un echec, ou ne sert plus. Calcul seul, sans le modele. Renvoie le nombre de
    nouveaux signalements."""
    maintenant = datetime.now()
    limite = (maintenant - timedelta(days=JOURS_SANS_USAGE)).isoformat()
    with _cnx() as c:
        stats = [dict(l) for l in c.execute("""SELECT pile, element, COUNT(*) AS n, SUM(1 - reussie) AS ratees,
                                               MAX(quand) AS dernier FROM usages GROUP BY pile, element""")]
        total, ratees, debut = c.execute("SELECT COUNT(*), SUM(1 - reussie), MIN(quand) FROM usages").fetchone()
    moyenne = (ratees or 0) / total if total else 0
    nouveaux = 0
    for s in stats:
        if s["n"] >= RAPPELS_MIN and s["ratees"] / s["n"] >= max(TAUX_ECHEC, FOIS_LA_MOYENNE * moyenne):
            nouveaux += _signaler(s["pile"], s["element"], "echec",
                                  tr("bibliotheque.accompagne_souvent_un_echec_missions", v1=s['ratees'], v2=s['n']))
    if debut:   # rien n'est « inutilise » avant que le comptage ait commence
        derniers = {(s["pile"], s["element"]): s["dernier"] for s in stats}
        import exemples
        en_place = ([("souvenir", str(s["id"]), s["vrai_depuis"] or s["cree"]) for s in memoire.lister()
                     if not s["essentiel"]] + [("fiche", f["nom"], f["maj"]) for f in competences.lister()]
                    + [("exemple", str(e["id"]), e["cree"]) for e in exemples.lister()])
        for pile, element, date in en_place:
            if max(derniers.get((pile, element)) or "", date, debut) < limite:
                nouveaux += _signaler(pile, element, "inutile",
                                      tr("bibliotheque.n_a_servi_a_aucune", JOURS_SANS_USAGE=JOURS_SANS_USAGE))
    for s in memoire.lister():   # documents personnels gardes avant le 29/11/2026 : signales, jamais retires seuls
        if memoire.personnel(s["texte"]):
            nouveaux += _signaler("souvenir", str(s["id"]), "personnel",
                                  tr("bibliotheque.cite_des_documents_personnels_sante"))
    import forge   # outils forges : leurs propres compteurs (chaque vrai appel)
    for o in forge.lister():
        if o["echecs_de_suite"] >= ECHECS_DE_SUITE:
            nouveaux += _signaler("outil", o["nom"], "echec", tr("bibliotheque.a_echoue_fois_de_suite", v1=o['echecs_de_suite']))
        elif (o["dernier_usage"] or o["cree"]) < limite:
            nouveaux += _signaler("outil", o["nom"], "inutile", tr("bibliotheque.ne_sert_plus_depuis_jours", JOURS_SANS_USAGE=JOURS_SANS_USAGE))
    return nouveaux


# ---------- 3. paires a juger pendant le reve ----------
def _cle(texte_a, texte_b):
    return hashlib.sha1("\n".join(sorted([texte_a, texte_b])).encode("utf-8")).hexdigest()


def a_comparer(a, b):
    """Un cas douteux des souvenirs dates (apprentissage.ranger_fait) : la paire sera jugee en priorite au reve."""
    ea, eb = _element(*a), _element(*b)
    if ea and eb:
        with _cnx() as c:
            c.execute("INSERT OR IGNORE INTO biblio_paires(cle, a, b, verdict, quand) VALUES (?,?,?,NULL,?)",
                      (_cle(ea[0], eb[0]), ":".join(a), ":".join(b), _maintenant()))


def paires_a_juger():
    """[{cle, a, b, texte_a, texte_b}] (a = le plus ancien) : d'abord les cas douteux en attente, puis les paires du
    MEME sujet (au moins 3 mots importants en commun) jamais jugees. Une paire dont un texte change est rejugee."""
    elements = _a_comparer_maintenant()
    par_cle = {f"{p}:{e}": (t, d) for (p, e), t, d in elements}
    with _cnx() as c:
        juges = {l["cle"]: dict(l) for l in c.execute("SELECT * FROM biblio_paires")}
    paires = []
    for j in juges.values():
        if j["verdict"] is None and j["a"] in par_cle and j["b"] in par_cle:
            actuelle = juges.get(_cle(par_cle[j["a"]][0], par_cle[j["b"]][0]))
            if not actuelle or actuelle["verdict"] is None:   # deja jugee sous ses textes actuels : rien a refaire
                paires.append((j["a"], j["b"]))
    mots = [apprentissage._mots(t) for _, t, _ in elements]
    nouvelles = []
    for i, (a, ta, _) in enumerate(elements):
        for k in range(i + 1, len(elements)):
            b, tb, _ = elements[k]
            if a[0] in ("fiche", "piege") and b[0] in ("fiche", "piege") and a[1].split("|")[0] == b[1].split("|")[0]:
                continue   # une fiche et ses propres pieges
            communs = mots[i] & mots[k]
            deux_souvenirs = a[0] == b[0] == "souvenir"
            proches = len(communs) >= MOTS_COMMUNS or deux_souvenirs and any(len(m) >= MOT_LONG for m in communs)
            if proches and _cle(ta, tb) not in juges:
                nouvelles.append((-len(communs), ":".join(a), ":".join(b)))
    paires += [(a, b) for _, a, b in sorted(nouvelles)]   # le meme sujet d'abord
    resultat, vues = [], set()
    for a, b in paires:
        (ta, da), (tb, db) = par_cle[a], par_cle[b]
        cle = _cle(ta, tb)
        if cle in vues:
            continue
        vues.add(cle)
        if db < da:
            a, b, ta, tb = b, a, tb, ta
        resultat.append({"cle": cle, "a": tuple(a.split(":", 1)), "b": tuple(b.split(":", 1)), "texte_a": ta,
                         "texte_b": tb})
        if len(resultat) >= PAIRES_PAR_REVE:
            break
    return resultat


def juger(paire, verdict, explication="", socle=None):
    """Le reve a eu la reponse du modele. « remplace » ne vaut que si le PROGRAMME le confirme : deux souvenirs, l'ancien
    non essentiel, et le plus recent apporte un nouveau chiffre, une nouvelle date ou une nouvelle version (essai du
    28/11/2026 : sans cette regle, une preference de l'utilisateur contredite etait remplacee au lieu d'etre signalee). Tout le
    reste est signale comme une contradiction : l'utilisateur choisit. Renvoie (texte du remplacement ou None, signalements)."""
    remplacement, signales = None, 0
    nouveaux_chiffres = apprentissage._chiffres(paire["texte_b"]) - apprentissage._chiffres(paire["texte_a"])
    if verdict == "remplace" and paire["a"][0] == paire["b"][0] == "souvenir" and nouveaux_chiffres:
        try:
            remplacement = apprentissage.remplacer_souvenir(int(paire["a"][1]), paire["texte_b"], "reve",
                                                            id_nouveau=int(paire["b"][1]))
        except ValueError:   # souvenir essentiel ou deja remplace : on le signale, jamais en silence
            signales = signaler_contradiction(paire["a"], paire["b"], explication)
    elif verdict in ("contradiction", "remplace"):
        signales = signaler_contradiction(paire["a"], paire["b"], explication)
    if socle and not remplacement:   # memoire a dependances : l'un repose sur l'autre (question a part)
        relier(paire, socle)
    with _cnx() as c:   # le cas douteux en attente est tranche
        c.execute("DELETE FROM biblio_paires WHERE verdict IS NULL AND ((a=? AND b=?) OR (a=? AND b=?))",
                  (":".join(paire["a"]), ":".join(paire["b"]), ":".join(paire["b"]), ":".join(paire["a"])))
        c.execute("INSERT OR REPLACE INTO biblio_paires(cle, a, b, verdict, quand) VALUES (?,?,?,?,?)",
                  (paire["cle"], ":".join(paire["a"]), ":".join(paire["b"]), verdict, _maintenant()))
    return remplacement, signales


def relier(paire, socle):
    """Memoire a dependances : « l'un repose sur l'autre » ne vaut que pour deux souvenirs encore en service ; socle =
    1 ou 2 (le numero donne au modele). Le lien est une lecon (Retirer le defait). Un seul niveau : rien ne se propage."""
    if paire["a"][0] != "souvenir" or paire["b"][0] != "souvenir" or str(socle) not in ("1", "2"):
        return False
    (base, tb), (dependant, td) = ((paire["a"][1], paire["texte_a"]), (paire["b"][1], paire["texte_b"]))
    if str(socle) == "2":
        (base, tb), (dependant, td) = (dependant, td), (base, tb)
    if not _element("souvenir", base) or not _element("souvenir", dependant):
        return False
    memoire.relier(dependant, base)
    apprentissage.noter("lien", td[:300], dependant, "bibliothecaire", socle=int(base), socle_texte=tb[:200])
    return True


# ---------- Retirer / Remettre d'un signalement (apprentissage.retirer et remettre) ----------
def retirer_element(pile, element):
    """Retire l'element signale, sans rien effacer ; renvoie ce qu'il faut pour le remettre."""
    if not _element(pile, element):
        raise ValueError(tr("bibliotheque.n_est_plus_en_place", v1=NOMS.get(pile, 'cet élément')))
    if pile == "souvenir":
        memoire.clore(element)
    elif pile == "piege":
        nom, _, ligne = element.partition("|")
        competences.retirer_piege(nom, ligne)
    elif pile == "fiche":
        return competences.supprimer(element)
    elif pile == "exemple":
        import exemples
        exemples.changer_etat(element, "retire")
    else:
        import forge
        return forge.supprimer(element)
    return None


def remettre_element(pile, element, retrait):
    if pile == "souvenir":
        memoire.rouvrir(element)
    elif pile == "piege":
        nom, _, ligne = element.partition("|")
        competences.ajouter_piege(nom, ligne)
    elif pile == "fiche":
        competences.restaurer(element, retrait)
    elif pile == "exemple":
        import exemples
        exemples.changer_etat(element, "en_place")
    else:
        import forge
        forge.restaurer(element, retrait)
