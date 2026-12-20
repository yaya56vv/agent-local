"""Ce que l'agent apprend tout seul (decision du 27/11/2026).

Un registre unique (table lecons du carnet) note chaque lecon : celles de la relecture de fin de mission
(origine 'relecture') et ce que l'agent ecrit lui-meme pendant une mission (origine 'mission', depuis les MCP
memoire et competences). Toute lecon se retire et se remet : seul l'utilisateur le fait (fenetre ou Telegram).
Sortes : fait (carnet), piege (ligne ajoutee a une fiche), methode (nouvelle fiche), fiche (fiche amelioree),
et depuis le reve (origine 'reve') : fusion (souvenirs, pieges d'une fiche ou deux fiches) et
remplacement (souvenir contredit). Le reve ne touche jamais un souvenir essentiel.
Outils forges (forge.py) : sorte outil (creation ou amelioration), retirable et remise.
Question unique (questions.py) : sorte choix (origine 'question'), un souvenir comme un fait.
Aiguillage (aiguillage.py) : sorte voie (origine 'aiguillage'), lue par l'aiguillage seul.
Bibliothecaire (bibliotheque.py) : sorte signalement (origine 'bibliothecaire') ; Retirer
retire l'element signale, Remettre le remet. Souvenirs dates : un remplacement ajoute le nouveau souvenir et clot
l'ancien, garde comme historique.
Le modele propose ; ce module verifie (doublons, format) et ecrit. Une lecon automatique n'est jamais essentielle,
et ce que l'utilisateur a retire ne revient jamais tout seul.
"""
import json
import re
from datetime import datetime, timedelta

import chauffe
import competences
import memoire
import reglages
from motifs import Motif

SCHEMA = """CREATE TABLE IF NOT EXISTS lecons (
  id INTEGER PRIMARY KEY, quand TEXT NOT NULL, sorte TEXT NOT NULL, origine TEXT NOT NULL, cible TEXT NOT NULL,
  texte TEXT NOT NULL, detail TEXT, etat TEXT NOT NULL DEFAULT 'gardee', bilan TEXT, numero INTEGER)"""
CATEGORIES = ("profil", "preferences", "projets", "machines", "decisions", "divers")
MAX_PAR_MISSION = 2
BILAN_VALABLE = timedelta(days=7)   # « retire 2 » ne vaut que pour le dernier bilan, pendant une semaine
RETRAIT = Motif(r"^\s*(?:retire|enl[eè]ve|supprime)s?\s+((?:n[°o]\s*)?\d+(?:\s*(?:,|et|&|\s)\s*(?:n[°o]\s*)?\d+)*)"
                r"\s*[.!]?\s*$",
                r"^\s*(?:remove|delete|drop|forget)\s+((?:no\.?\s*|#\s*)?\d+(?:\s*(?:,|and|&|\s)\s*(?:no\.?\s*|"
                r"#\s*)?\d+)*)\s*[.!]?\s*$", re.I)


def _cnx():
    c = memoire.connexion()
    c.execute(SCHEMA)
    return c


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


def noter(sorte, texte, cible, origine, **detail):
    with _cnx() as c:
        return c.execute("INSERT INTO lecons(quand, sorte, origine, cible, texte, detail) VALUES (?,?,?,?,?,?)",
                         (_maintenant(), sorte, origine, str(cible), " ".join(str(texte).split()),
                          json.dumps(detail, ensure_ascii=False))).lastrowid


def _lire(id_lecon):
    with _cnx() as c:
        l = c.execute("SELECT * FROM lecons WHERE id=?", (int(id_lecon),)).fetchone()
    return dict(l) if l else None


def libelle(l):
    if l["sorte"] in ("fait", "choix") and l["etat"] == "gardee":   # souvenirs dates : plus presente comme vrai
        s = memoire.lire(l["cible"])
        if s and s["vrai_jusqu"]:
            return f"{l['texte']} (remplacé depuis)"
        import regles   # regle durable que le programme verifie avant de rendre (28/11/2026)
        return l["texte"] + (regles.libelle(s["categorie"], s["texte"]) if s else "")
    if l["sorte"] == "piege":
        return f"(fiche {l['cible']}) {l['texte']}"
    if l["sorte"] == "methode":
        return f"Nouvelle fiche : {l['texte']}"
    if l["sorte"] == "fiche":
        return f"Fiche améliorée : {l['texte']}"
    d = json.loads(l.get("detail") or "{}")
    if l["sorte"] == "fusion":
        if d.get("objet") == "souvenirs":
            return f"{len(d['origines'])} souvenirs fusionnés en : {l['texte']}"
        if d.get("objet") == "pieges":
            return f"(fiche {l['cible']}) pièges fusionnés en : {l['texte']}"
        if d.get("objet") == "exemples":
            return f"{len(d['autres']) + 1} exemples fusionnés en : « {l['texte']} »"
        return f"Fiches fusionnées : {l['texte']}"
    if l["sorte"] == "remplacement":
        return f"Remplacé : « {d.get('ancien', '')} » → « {l['texte']} »"
    if l["sorte"] == "oubli":
        return (f"Oublié à ta demande : « {l['texte']} » (Retirer le fait revenir)" if l["etat"] == "gardee" else
                f"Revenu dans le carnet : « {l['texte']} »")
    if l["sorte"] == "lien":   # memoire a dependances : trouve par le bibliothecaire pendant le reve
        return f"🧷 « {l['texte']} » repose sur « {d.get('socle_texte', '')} »"
    if l["sorte"] == "a_revoir":
        etat = ("en attente de ta décision (Garder ou Retirer)" if d.get("en_attente") else
                "revenu de lui-même (le fait d'origine a été remis)" if d.get("revenu") else "gardé")
        return f"⏸ À revoir : « {l['texte']} » — il reposait sur « {d.get('socle_texte', '')} », qui a changé ; {etat}"
    if l["sorte"] == "signalement":
        quoi = {"souvenir": "Souvenir", "piege": f"Piège de la fiche {d['element'].split('|')[0]}", "fiche": "Fiche",
                "exemple": "Exemple", "outil": "Outil forgé"}.get(d.get("pile"), "Élément")
        return f"{quoi} « {l['texte']} » : {d.get('raison', '')}"
    if l["sorte"] == "proposition":   # propositions d'amelioration : l'etat du moment (decision, banc, retrait)
        import propositions
        return propositions.libelle(l["cible"])
    if l["sorte"] == "outil":
        return f"{'Outil amélioré' if d.get('action') == 'amelioration' else 'Nouvel outil'} : {l['texte']}"
    if l["sorte"] == "exemple":
        if d.get("action") == "maj":
            return f"Exemple mis à jour (nouveau chemin) : « {l['texte']} »"
        return f"Exemple gardé : « {l['texte']} » ({d.get('etapes', '?')} outils, {d.get('duree', 0):.0f} s)"
    return l["texte"]


def lister(limite=200):
    with _cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM lecons ORDER BY id DESC LIMIT ?", (limite,))]
    for l in lignes:
        l["libelle"] = libelle(l)
        # souvenir a revoir en attente : la fenetre montre Garder a cote de Retirer (memoire a dependances)
        l["en_attente"] = l["sorte"] == "a_revoir" and l["etat"] == "gardee" and bool(
            json.loads(l["detail"] or "{}").get("en_attente"))
    return lignes


# ---------- doublons ----------
def _prenom():
    """Le prenom de l'utilisateur (reglages), en forme simple : jamais un mot distinctif."""
    return competences._simple(reglages.brut().get("utilisateur", {}).get("prenom", ""))


def _mots(texte):
    prenom = _prenom()
    return {m[:5] for m in re.findall(r"\w+", competences._simple(texte))
            if len(m) > 2 and m not in memoire.MOTS_VIDES and m != prenom}


def semblable(a, b, seuil=0.6):
    """Deux phrases qui partagent l'essentiel de leurs mots (60 % des mots de la plus courte)."""
    ma, mb = _mots(a), _mots(b)
    return bool(ma and mb) and len(ma & mb) / min(len(ma), len(mb)) >= seuil


# ---------- ecriture des lecons proposees par la relecture ----------
def _propre(valeur, minimum=10, maximum=400):
    texte = " ".join(str(valeur or "").split())
    if not minimum <= len(texte) <= maximum:
        raise ValueError(f"texte de {len(texte)} caracteres (attendu {minimum} a {maximum})")
    return texte


def _deja_retire(texte):
    """Decision de l'utilisateur du 27/11/2026 : ce qu'il a retire ne revient jamais tout seul (relecture comme reve).
    S'il veut le revoir, il clique sur Remettre."""
    with _cnx() as c:
        # un lien retire (memoire a dependances) ne retire pas le souvenir lui-meme
        # un oubli retire (le souvenir est revenu) non plus ; un oubli en place, si (29/11/2026)
        retirees = [r["texte"] for r in c.execute(
            "SELECT texte FROM lecons WHERE (etat='retiree' AND sorte NOT IN ('lien', 'oubli')) "
            "OR (etat='gardee' AND sorte='oubli')")]
    if any(semblable(texte, r) for r in retirees):
        raise ValueError("L'utilisateur l'a retiré : cela ne revient pas tout seul")


def dit_par_utilisateur(texte, paroles):
    """Un fait propose par la relecture ou le reve ne vient que de ce que l'utilisateur a dit ou confirme (decision de l'utilisateur du
    28/11/2026 : « La mutuelle de l'utilisateur est CPMS » avait ete deduit d'un mail, l'utilisateur avait seulement dit « ma
    mutuelle »). Ses mots distinctifs (noms propres, sigles, chiffres ; pas le premier mot ni « L'utilisateur ») doivent figurer
    dans les paroles de l'utilisateur. Un fait sans aucun mot distinctif passe (limite connue). Leve ValueError sinon."""
    if paroles is None:
        return
    mots, prenom = re.findall(r"[\w'’-]+", texte), _prenom()
    distinctifs = {m for i, m in enumerate(mots) if competences._simple(m) != prenom and m.strip("'’-")
                   and (any(c.isdigit() for c in m) or (i > 0 and any(c.isupper() for c in m)))}
    dit = competences._simple(" ".join(paroles))
    absents = [m for m in distinctifs if not re.search(rf"(?<!\w){re.escape(competences._simple(m))}(?!\w)", dit)]
    if absents:
        raise ValueError(f"L'utilisateur ne l'a pas dit (absent de ses messages : {', '.join(sorted(absents))}) : "
                         "une deduction n'est pas un souvenir")


# Une preference ne s'apprend que si l'utilisateur l'a dite DURABLE (reparation 8b, 29/11/2026 : « sans phrase de regle » et
# « en trois phrases », deux consignes d'une seule demande chacune, etaient devenues « L'utilisateur veut des reponses courtes »)
_DIT_DURABLE = Motif(r"a partir de maintenant|a partir d'aujourd'hui|desormais|dorenavant|a l'avenir|retiens|"
                     r"toujours|jamais|chaque fois|a chaque|je prefere|j'aime (?:pas |mieux )?que|je veux que tu|"
                     r"je ne veux plus|n'oublie pas|souviens-toi|en general|d'habitude|la prochaine fois",
                     r"from now on|from today|starting (?:now|today)|in (?:the )?future|remember|always|never|"
                     r"every time|each time|i prefer|i(?:'d| would) rather|i like (?:it )?(?:when|better)|"
                     r"i want you to|i (?:don't|do not) want|don't forget|do not forget|in general|usually|next time")


def _fait(l, origine, paroles=None):
    texte = _propre(l.get("texte"))
    categorie = competences._simple(str(l.get("categorie") or "")).strip()
    categorie = categorie if categorie in CATEGORIES else "divers"
    if categorie == "preferences" and paroles is not None and not _DIT_DURABLE.search(
            competences._simple(" ".join(paroles))):
        raise ValueError("consigne donnee pour une demande, pas une preference durable : l'utilisateur ne l'a pas dite pour "
                         "toujours (« a partir de maintenant », « toujours », « je prefere »...)")
    dit_par_utilisateur(texte, paroles)
    _deja_retire(texte)
    _, ancien = ranger_fait(texte, categorie, origine)   # jamais essentiel : rappele quand il touche a la demande
    return f"{texte} (remplace : « {ancien['texte']} »)" if ancien else texte


# ---------- ranger un fait : souvenirs dates (decision du 28/11/2026) ----------
CHIFFRES = re.compile(r"\d+(?:[.,:/h-]\d+)*")   # versions, dates, heures, montants
SEUIL_PROCHE = 0.5


def _chiffres(texte):
    return set(CHIFFRES.findall(texte))


def _sans_chiffres(texte):
    return {m for m in _mots(texte) if not any(ch.isdigit() for ch in m)}


def ranger_fait(texte, categorie, origine, essentiel=False):
    """Le seul chemin d'un fait nouveau vers le carnet (relecture, reve, outil memoire), sans aucun modele.
    Renvoie (id du souvenir, souvenir remplace ou None) ; leve ValueError pour un doublon.
      - memes mots importants, chiffres compris : doublon, refuse (un mot en plus ou change peut inverser le sens,
        « ne veut jamais » : c'est alors un cas douteux ; une simple reformulation est fusionnee par le reve) ;
      - memes mots une fois les chiffres enleves, meme categorie, chiffres differents : meme sujet, sur -> le nouveau
        remplace l'ancien (clos, garde comme historique), lecon « remplacement » retirable ;
      - ressemblant sans etre sur : le nouveau est garde, l'ancien n'est pas touche, la paire part au reve
        (bibliotheque.a_comparer), qui tranche ou la signale au bilan. Jamais de remplacement en silence.
    Un souvenir essentiel n'est jamais remplace ici : la paire part au reve."""
    import bibliotheque
    import regles
    if regles.contre_securite(texte):   # renforcement (28/11/2026) : une regle ne peut pas affaiblir une protection
        raise ValueError("Refusé : ce souvenir affaiblirait une protection d'Agent Local (accord, garde-fou, zone "
                         "interdite). Seul Claude Code peut changer une protection, avec l'accord de l'utilisateur")
    if memoire.personnel(texte):   # documents personnels (29/11/2026) : jamais gardes au carnet
        raise ValueError("Refusé : ce souvenir cite des documents personnels (santé, identité, banque ou codes). "
                         "Ils ne sont jamais notés au carnet (règle 53), ni leur nom, ni leur contenu")
    categorie = categorie.strip().lower() or "divers"
    if categorie == "terrain":   # une note de lieu n'est jamais essentielle : rappelee seulement quand on en parle
        essentiel = False
    proches =[s for s in memoire.rechercher(texte, 10) if semblable(texte, s["texte"], SEUIL_PROCHE)]
    for s in proches:   # « Firefox » devenu « Chrome » n'est pas un doublon : c'est peut-etre un fait qui a change
        if _mots(texte) == _mots(s["texte"]) and _chiffres(texte) == _chiffres(s["texte"]):
            raise ValueError(f"Deja dans le carnet (souvenir {s['id']}) : {s['texte'].rstrip('.')}")
    mots = _sans_chiffres(texte)
    sur = next((s for s in proches if competences._simple(s["categorie"]) == competences._simple(categorie)
                and not s["essentiel"] and len(mots) >= 3 and _sans_chiffres(s["texte"]) == mots
                and _chiffres(s["texte"]) and _chiffres(texte)), None)
    id_s = memoire.retenir(texte, categorie, essentiel)
    if sur:
        remplacer_souvenir(sur["id"], texte, origine, id_nouveau=id_s)
        return id_s, sur
    noter("fait", texte, id_s, origine, categorie=categorie)
    for s in proches:
        bibliotheque.a_comparer(("souvenir", str(s["id"])), ("souvenir", str(id_s)))
    return id_s, None


def _piege(l, origine):
    fiche = competences.lire(str(l.get("fiche") or ""))
    if not fiche:
        raise ValueError(f"fiche inconnue : {l.get('fiche')}")
    texte = _propre(l.get("texte"))
    _deja_retire(texte)
    if any(semblable(texte, ligne) for ligne in fiche["contenu"].splitlines() if len(ligne.strip()) > 10):
        raise ValueError(f"deja dans la fiche {fiche['nom']}")
    n, _, precedente = competences.ajouter_piege(fiche["nom"], texte)
    noter("piege", texte, n, origine, precedente=precedente)
    return f"(fiche {n}) {texte}"


def _methode(l, origine):
    nom = competences.nom_propre(str(l.get("nom") or ""))
    description = _propre(l.get("description"), 15, 300)
    etapes = [str(e) for e in l.get("etapes") or [] if str(e).strip()]
    if len(etapes) < 2:
        raise ValueError("une methode a au moins 2 etapes")
    _deja_retire(description)
    if competences.lire(nom) or any(semblable(description, f["description"]) for f in competences.lister()):
        raise ValueError("une fiche proche existe deja")
    pieges = [str(p) for p in l.get("pieges") or [] if str(p).strip()]
    n, _, _ = competences.ecrire(nom, description,
                                 competences.assembler(_propre(l.get("quand"), 5, 400), etapes, pieges))
    noter("methode", f"{n} : {description}", n, origine)
    return f"Nouvelle fiche : {n}"


def appliquer(lecons, origine="relecture", maximum=MAX_PAR_MISSION, paroles=None):
    """Les lecons proposees (relecture : deux au plus ; reve : son quota restant) -> [{sorte, texte, ecrit, raison}].
    paroles : ce que l'utilisateur a dit dans les conversations concernees (un fait doit en venir, dit_par_utilisateur)."""
    resultats = []
    for l in [l for l in lecons if isinstance(l, dict)][:maximum]:
        sorte = str(l.get("sorte") or "").lower()
        ecrire = {"fait": _fait, "piege": _piege, "methode": _methode}.get(sorte)
        if ecrire is None:
            continue
        try:
            resultats.append({"sorte": sorte, "texte": ecrire(l, origine, paroles) if sorte == "fait"
                              else ecrire(l, origine), "ecrit": True})
        except (ValueError, OSError) as e:
            resultats.append({"sorte": sorte, "texte": str(l.get("texte") or l.get("nom") or "")[:300],
                              "ecrit": False, "raison": str(e)})
    return resultats


# ---------- changements du reve : le reve propose, ces fonctions verifient et ecrivent ----------
def _souvenir_modifiable(id_s):
    s = memoire.lire(id_s)
    if not s or s["vrai_jusqu"]:
        raise ValueError(f"souvenir {id_s} introuvable (ou deja remplace)")
    if s["essentiel"]:
        raise ValueError(f"souvenir {id_s} essentiel : il ne change qu'avec l'accord de l'utilisateur (oublier, puis retenir)")
    return s


def fusionner_souvenirs(ids, texte):
    """Le premier souvenir prend le texte fusionne, les autres quittent le carnet (textes gardes ici)."""
    ids = list(dict.fromkeys(int(i) for i in ids))
    if len(ids) < 2:
        raise ValueError("une fusion réunit au moins 2 souvenirs")
    origines = [_souvenir_modifiable(i) for i in ids]
    texte = _propre(texte)
    _deja_retire(texte)
    memoire.modifier(ids[0], texte)
    for s in origines[1:]:
        memoire.transferer_liens(s["id"], ids[0])
        memoire.oublier(s["id"])
    noter("fusion", texte, ids[0], "reve", objet="souvenirs",
          origines=[{"id": s["id"], "texte": s["texte"], "categorie": s["categorie"]} for s in origines])
    return f"{len(ids)} souvenirs fusionnés en : {texte}"


def fusionner_pieges(nom, lignes, texte):
    """Plusieurs pieges d'une meme fiche deviennent une seule ligne (la fiche garde sa version precedente)."""
    f = competences.lire(nom)
    if not f:
        raise ValueError(f"fiche inconnue : {nom}")
    contenu = f["contenu"].splitlines()
    lignes = list(dict.fromkeys("- " + " ".join(str(l).strip().lstrip("-").split()) for l in lignes))
    if len(lignes) < 2 or any(l not in contenu for l in lignes):
        raise ValueError(f"pièges introuvables dans la fiche {f['nom']}")
    texte = _propre(texte)
    _deja_retire(texte)
    premier = contenu.index(lignes[0])
    nouveau = ["- " + texte if i == premier else l for i, l in enumerate(contenu) if i == premier or l not in lignes]
    n, _, precedente = competences.ecrire(f["nom"], f["description"], "\n".join(nouveau))
    noter("fusion", texte, n, "reve", objet="pieges", precedente=precedente)
    return f"(fiche {n}) pièges fusionnés en : {texte}"


def fusionner_fiches(garde, autre, description):
    """Deux fiches presque identiques : la seconde est recopiee EN ENTIER a la fin de la premiere (rien n'est
    perdu, c'est le programme qui assemble), puis part a la corbeille."""
    a, b = competences.lire(garde), competences.lire(autre)
    if not a or not b or a["nom"] == b["nom"]:
        raise ValueError("fiches introuvables")
    description = _propre(description, 15, 300)
    contenu = f"{a['contenu']}\n\n## Complements (ancienne fiche {b['nom']} : {b['description']})\n{b['contenu']}"
    n, _, precedente = competences.ecrire(a["nom"], description, contenu)
    copie_autre = competences.supprimer(b["nom"])
    texte = f"« {b['nom']} » réunie dans « {n} »"
    noter("fusion", texte, n, "reve", objet="fiches", precedente=precedente, autre=b["nom"], copie_autre=copie_autre)
    return f"Fiches fusionnées : {texte}"


def fusionner_exemples(ids):
    """Exemples de missions presque identiques : le plus recent est garde (son chemin est le plus a jour), il recoit
    les reussites des autres et le meilleur temps ; les autres sont mis a l'ecart (remis si l'utilisateur retire la fusion)."""
    import exemples
    tous = [e for e in (exemples._lire(i) for i in dict.fromkeys(int(i) for i in ids)) if e and e["etat"] == "en_place"]
    if len(tous) < 2:
        raise ValueError("une fusion réunit au moins 2 exemples en place")
    garde = max(tous, key=lambda e: (e["maj"], e["id"]))   # le plus recent ; meme seconde : le dernier cree
    autres = [e for e in tous if e["id"] != garde["id"]]
    precedente = exemples._version(garde)
    exemples._ecrire_version(garde["id"], {**precedente, "reussites": sum(e["reussites"] for e in tous),
                                           "meilleure_duree": min(e["meilleure_duree"] for e in tous)})
    for e in autres:
        exemples.changer_etat(e["id"], "fusionne")
    noter("fusion", garde["demande"], garde["id"], "reve", objet="exemples", precedente=precedente,
          autres=[e["id"] for e in autres])
    return f"{len(tous)} exemples fusionnés en : « {garde['demande']} »"


def oublier_souvenir(id_s):
    """L'outil « oublier » (decision du 29/11/2026, regle 6) : le souvenir est FERME, jamais efface ; il
    n'est plus rappele, et une lecon « oubli » permet a l'utilisateur de le faire revenir (Retirer). Plus d'accord demande :
    c'est reparable. Renvoie son texte, ou None s'il n'existe pas ou n'etait plus en service."""
    s = memoire.lire(id_s)
    if not s or s.get("vrai_jusqu"):
        return None
    memoire.clore(int(id_s))
    noter("oubli", s["texte"], int(id_s), "mission", categorie=s["categorie"])
    return s["texte"]


def remplacer_souvenir(id_s, texte, origine, preuves=(), id_nouveau=None, voisins=None):
    """Souvenirs dates (28/11/2026) : un fait plus recent sur le meme sujet REMPLACE l'ancien au lieu de l'ecraser.
    Le nouveau souvenir est cree (ou deja la : id_nouveau) ; l'ancien est clos, garde dans le carnet comme historique,
    et n'est plus jamais presente comme vrai. La lecon vise le nouveau souvenir. Reve, programme et outil memoire
    remplacer_souvenir : jamais un souvenir essentiel, jamais ce que l'utilisateur a retire."""
    s = _souvenir_modifiable(id_s)
    if id_nouveau is None:
        import regles
        if regles.contre_securite(texte):   # comme ranger_fait (28/11/2026)
            raise ValueError("Refusé : ce souvenir affaiblirait une protection d'Agent Local. Seul Claude Code peut "
                             "changer une protection, avec l'accord de l'utilisateur")
        texte = _propre(texte)
        _deja_retire(texte)
        id_nouveau = memoire.retenir(texte, s["categorie"])
    memoire.clore(s["id"], id_nouveau)
    noter("remplacement", texte, id_nouveau, origine, ancien=s["texte"], ancien_id=s["id"], preuves=list(preuves))
    import bibliotheque   # les souvenirs voisins peut-etre depasses : signales, jamais retires seuls (28/11/2026)
    trouves = bibliotheque.signaler_voisins(s["texte"], texte, (s["id"], id_nouveau))
    if voisins is not None:   # l'outil de la mission les montre au modele (le reve et le programme, non)
        voisins.extend(trouves)
    return f"Remplacé : « {s['texte']} » → « {texte} »"


# ---------- retirer / remettre (L'utilisateur seulement) ----------
def _changer(l, etat, cible, detail):
    with _cnx() as c:
        c.execute("UPDATE lecons SET etat=?, cible=?, detail=? WHERE id=?",
                  (etat, str(cible), json.dumps(detail, ensure_ascii=False), l["id"]))


def retirer(id_lecon):
    """Renvoie la phrase a montrer a l'utilisateur. Un souvenir retire garde son texte ici, pour pouvoir le remettre."""
    l = _lire(id_lecon)
    if not l or l["etat"] != "gardee":
        raise ValueError("cette leçon n'est plus en place")
    d = json.loads(l["detail"] or "{}")
    if l["sorte"] in ("fait", "choix"):   # choix : question unique (questions.py), un souvenir comme un fait
        memoire.oublier(int(l["cible"]))
    elif l["sorte"] == "piege":
        if not competences.retirer_piege(l["cible"], l["texte"]):
            raise ValueError(f"la ligne n'est plus dans la fiche {l['cible']}")
    elif l["sorte"] == "methode":
        d["copie"] = competences.supprimer(l["cible"])
    elif l["sorte"] == "oubli":   # retirer un oubli = le souvenir revient
        memoire.rouvrir(int(l["cible"]))
    elif l["sorte"] == "remplacement":   # l'ancien souvenir redevient vrai, le nouveau est clos
        memoire.rouvrir(d["ancien_id"])
        memoire.clore(l["cible"])
    elif l["sorte"] == "a_revoir":   # le souvenir a revoir est retire (clos, garde comme historique)
        memoire.clore(l["cible"])
        d["en_attente"] = False
    elif l["sorte"] == "lien":   # le lien est defait ; le souvenir lui-meme ne change pas
        memoire.delier(l["cible"], d["socle"])
    elif l["sorte"] == "signalement":   # bibliothecaire : l'element signale est retire (rien n'est efface)
        import bibliotheque
        d["retrait"] = bibliotheque.retirer_element(d["pile"], d["element"])
    elif l["sorte"] == "proposition":   # consigne apprise ou reglage : n'est plus en service (ni en essai)
        import propositions
        d["etat_avant"] = propositions.retirer(l["cible"])
    elif l["sorte"] == "voie":   # aiguillage : la lecon retiree n'est plus lue, rien d'autre a defaire
        pass
    elif l["sorte"] == "exemple":   # exemple : cache (plus jamais propose ni recree), ou retour a son chemin precedent
        import exemples
        if d.get("action") == "maj":
            d["apres"] = exemples.restaurer(l["cible"], d["precedente"])
        else:
            exemples.changer_etat(l["cible"], "retire")
    elif d.get("objet") == "exemples":   # fusion d'exemples : chacun revient
        import exemples
        d["apres"] = exemples.restaurer(l["cible"], d["precedente"])
        for i in d["autres"]:
            exemples.changer_etat(i, "en_place")
    elif l["sorte"] == "outil":   # outil forge : a la corbeille du dossier, ou retour a sa version precedente
        import forge
        if d.get("action") == "amelioration":
            d["apres"] = forge.restaurer(l["cible"], d["precedente"])
        else:
            d["copie"] = forge.supprimer(l["cible"])
    elif d.get("objet") == "souvenirs":   # fusion de souvenirs : chacun retrouve son texte
        _remettre_texte(l["cible"], d["origines"][0]["texte"])
        for o in d["origines"][1:]:
            o["id"] = memoire.retenir(o["texte"], o["categorie"])
    else:   # fiche amelioree, pieges fusionnes ou fiches fusionnees : la version precedente revient
        d["apres"] = competences.restaurer(l["cible"], d["precedente"])
        if d.get("objet") == "fiches":
            competences.restaurer(d["autre"], d["copie_autre"])
    _changer(l, "retiree", l["cible"], d)
    return f"Retiré : {libelle(l)}"


def remettre(id_lecon):
    l = _lire(id_lecon)
    if not l or l["etat"] != "retiree":
        raise ValueError("cette leçon n'a pas été retirée")
    d, cible = json.loads(l["detail"] or "{}"), l["cible"]
    if l["sorte"] in ("fait", "choix"):
        cible = memoire.retenir(l["texte"], d.get("categorie", "divers"))
    elif l["sorte"] == "piege":
        competences.ajouter_piege(l["cible"], l["texte"])
    elif l["sorte"] == "methode":
        if not d.get("copie"):
            raise ValueError("la fiche n'avait pas de copie dans la corbeille")
        competences.restaurer(l["cible"], d["copie"])
    elif l["sorte"] == "oubli":
        memoire.clore(int(cible))
    elif l["sorte"] == "remplacement":
        memoire.rouvrir(l["cible"])
        memoire.clore(d["ancien_id"], int(l["cible"]))
    elif l["sorte"] == "a_revoir":   # remis en service (L'utilisateur a change d'avis)
        memoire.rouvrir(l["cible"])
    elif l["sorte"] == "lien":
        memoire.relier(l["cible"], d["socle"])
    elif l["sorte"] == "signalement":
        import bibliotheque
        bibliotheque.remettre_element(d["pile"], d["element"], d.get("retrait"))
    elif l["sorte"] == "proposition":
        import propositions
        propositions.remettre(l["cible"], d.get("etat_avant"))
    elif l["sorte"] == "voie":
        pass
    elif l["sorte"] == "exemple":
        import exemples
        if d.get("action") == "maj":
            d["precedente"] = exemples.restaurer(l["cible"], d["apres"])
        else:
            exemples.changer_etat(l["cible"], "en_place")
    elif d.get("objet") == "exemples":
        import exemples
        exemples.restaurer(l["cible"], d["apres"])
        for i in d["autres"]:
            exemples.changer_etat(i, "fusionne")
    elif l["sorte"] == "outil":
        import forge
        if d.get("action") == "amelioration":
            d["precedente"] = forge.restaurer(l["cible"], d["apres"])
        else:
            if not d.get("copie"):
                raise ValueError("l'outil n'avait pas de copie dans la corbeille")
            forge.restaurer(l["cible"], d["copie"])
    elif d.get("objet") == "souvenirs":
        _remettre_texte(l["cible"], l["texte"])
        for o in d["origines"][1:]:
            memoire.oublier(o["id"])
    else:
        d["precedente"] = competences.restaurer(l["cible"], d["apres"])
        if d.get("objet") == "fiches":
            d["copie_autre"] = competences.supprimer(d["autre"])
    _changer(l, "gardee", cible, d)
    return f"Remis : {libelle(l)}"


# ---------- memoire a dependances (decision du 29/11/2026) ----------
def noter_a_revoir(ids, id_socle, texte_socle):
    """memoire._socle_change : une lecon « a revoir » par souvenir, en attente de l'utilisateur (Garder ou Retirer)."""
    for i in ids:
        s = memoire.lire(i)
        if s:
            noter("a_revoir", s["texte"], i, "socle", socle=id_socle, socle_texte=texte_socle[:200],
                  en_attente=True)


def a_revoir_par(id_socle):
    """[(id, texte)] des souvenirs passes a revoir a cause de ce socle et encore en attente : l'outil du carnet le dit
    une fois dans la reponse."""
    with _cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM lecons WHERE sorte='a_revoir' AND etat='gardee'")]
    return [(int(l["cible"]), l["texte"]) for l in lignes
            if json.loads(l["detail"] or "{}").get("socle") == id_socle and json.loads(l["detail"] or "{}").get("en_attente")]


def socle_revenu(id_socle):
    """Le socle redevient vrai (Remettre) : ce qui etait passe a revoir a cause de lui, sans decision de l'utilisateur, revient."""
    with _cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM lecons WHERE sorte='a_revoir' AND etat='gardee'")]
    for l in lignes:
        d = json.loads(l["detail"] or "{}")
        if d.get("socle") == id_socle and d.get("en_attente"):
            memoire.remettre_en_service(l["cible"])
            d.update(en_attente=False, revenu=True)
            _changer(l, "gardee", l["cible"], d)


def garder(id_lecon):
    """Garder (L'utilisateur) : le souvenir a revoir est de nouveau presente, et le lien vers le socle qui a change est oublie
    (il ne repassera pas a revoir pour la meme raison)."""
    l = _lire(id_lecon)
    d = json.loads((l or {}).get("detail") or "{}")
    if not l or l["sorte"] != "a_revoir" or l["etat"] != "gardee" or not d.get("en_attente"):
        raise ValueError("ce souvenir n'est plus en attente de ta décision")
    memoire.remettre_en_service(l["cible"])
    memoire.delier(l["cible"], d["socle"])
    d["en_attente"] = False
    _changer(l, "gardee", l["cible"], d)
    return f"Gardé : « {l['texte']} »"


def _remettre_texte(id_s, texte):
    if memoire.modifier(int(id_s), texte) is None:
        raise ValueError(f"le souvenir {id_s} n'est plus dans le carnet")


# ---------- le cycle (decision du 28/11/2026, remplace le bilan du dimanche) ----------
# Le cycle part au premier temps calme apres MISSIONS_PAR_CYCLE missions de l'utilisateur (fenetre ou Telegram) ; ne comptent
# pas : la voie rapide, les missions n8n, les taches planifiees, les temoins du banc d'essai, une mission arretee.
# Aujourd'hui le cycle = le bilan ; ensuite le compteur repart a zero. Plus aucune heure fixe.
MISSIONS_PAR_CYCLE = 5


def _cnx_cycle():
    c = memoire.connexion()
    c.execute("CREATE TABLE IF NOT EXISTS cycle_etat (cle TEXT PRIMARY KEY, valeur INTEGER NOT NULL)")
    return c


def compter_mission():
    with _cnx_cycle() as c:
        c.execute("INSERT INTO cycle_etat VALUES ('missions', 1) ON CONFLICT(cle) DO UPDATE SET valeur = valeur + 1")


def cycle_du():
    with _cnx_cycle() as c:
        l = c.execute("SELECT valeur FROM cycle_etat WHERE cle='missions'").fetchone()
    return bool(l) and l["valeur"] >= MISSIONS_PAR_CYCLE


def cycle_fait():
    with _cnx_cycle() as c:
        c.execute("INSERT OR REPLACE INTO cycle_etat VALUES ('missions', 0)")


# ---------- le bilan du cycle ----------
def preparer_bilan():
    """(texte, ids) : les lecons gardees qui n'ont encore figure dans aucun bilan, numerotees dans l'ordre, puis les
    signalements du bibliothecaire (recalcules juste avant : ce qui accompagne un echec ou ne sert plus), puis la ligne
    du banc d'essai (banc.py) et celle de la chauffe (chauffe.py)."""
    import banc
    import bibliotheque
    import exemples
    bibliotheque.examiner()
    with _cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM lecons WHERE etat='gardee' AND bilan IS NULL ORDER BY id")]
        dernier = c.execute("SELECT MAX(bilan) FROM lecons").fetchone()[0]
    appris = [l for l in lignes if l["sorte"] not in ("signalement", "proposition", "a_revoir")]
    # les souvenirs a revoir attendent la decision de l'utilisateur, comme les signalements (memoire a dependances, 29/11/2026)
    signales = [l for l in lignes if l["sorte"] in ("signalement", "a_revoir")]
    proposees = [l for l in lignes if l["sorte"] == "proposition"]   # propositions d'amelioration (28/11/2026)
    ecartes = exemples.mis_de_cote_depuis(dernier)   # limite de 200 exemples atteinte
    # la ligne du banc d'essai, puis celle de la chauffe de la carte (travail le plus chaud, 29/11/2026)
    essai = "\n".join(l for l in (banc.lignes_bilan(), chauffe.ligne_bilan()) if l)
    if not lignes and not ecartes:
        return "📘 Rien de nouveau appris depuis le dernier bilan." + (f"\n\n{essai}" if essai else ""), []
    texte = (f"📘 Depuis le dernier bilan, j'ai retenu {len(appris)} chose{'s' if len(appris) > 1 else ''} :\n"
             + "\n".join(f"{i}. {libelle(l)[:300]}" for i, l in enumerate(appris, 1)) if appris
             else "📘 Rien de nouveau appris depuis le dernier bilan.")
    if signales:
        texte += ("\n\n🔎 À regarder (je ne retire rien sans toi) :\n"
                  + "\n".join(f"{i}. {libelle(l)[:400]}" for i, l in enumerate(signales, len(appris) + 1)))
    if proposees:
        texte += ("\n\n💡 Propositions (le conseiller décide, le banc d'essai vérifie) :\n"
                  + "\n".join(f"{i}. {libelle(l)[:450]}"
                              for i, l in enumerate(proposees, len(appris) + len(signales) + 1)))
    if ecartes:
        texte += ("\n\n🧭 Limite de 200 exemples atteinte, mis de côté (ceux qui servaient le moins) : "
                  + " ; ".join(f"« {d[:80]} »" for d in ecartes[:10]))
    if essai:
        texte += f"\n\n{essai}"
    texte += "\n\nPour en retirer, réponds par exemple « retire 2 ». Sans réponse, je garde tout."
    return texte, [l["id"] for l in appris + signales + proposees]


def marquer_bilan(ids):
    import banc
    quand = _maintenant()
    with _cnx() as c:
        for numero, id_l in enumerate(ids, 1):
            c.execute("UPDATE lecons SET bilan=?, numero=? WHERE id=?", (quand, numero, id_l))
    banc.marquer_bilan()   # les bancs montres dans ce bilan ne le seront plus
    chauffe.marquer_bilan()


def numeros_a_retirer(texte):
    """« retire 2 et 4 » -> [2, 4] si un bilan date de moins d'une semaine ; sinon None (c'est une mission)."""
    m = RETRAIT.match(texte or "")
    if not m:
        return None
    with _cnx() as c:
        dernier = c.execute("SELECT MAX(bilan) FROM lecons").fetchone()[0]
    if not dernier or datetime.fromisoformat(dernier) < datetime.now() - BILAN_VALABLE:
        return None
    return sorted({int(n) for n in re.findall(r"\d+", m.group(1))})


def retirer_du_bilan(numeros):
    with _cnx() as c:
        dernier = c.execute("SELECT MAX(bilan) FROM lecons").fetchone()[0]
        ids = {l["numero"]: l["id"] for l in c.execute("SELECT id, numero FROM lecons WHERE bilan=?", (dernier,))}
    lignes = []
    for n in numeros:
        try:
            lignes.append(f"{n}. " + (retirer(ids[n]) if n in ids else "ce numéro n'est pas dans le dernier bilan"))
        except (ValueError, OSError) as e:
            lignes.append(f"{n}. {e}")
    return "\n".join(lignes)
