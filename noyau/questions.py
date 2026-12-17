"""La question unique (decision du 27/11/2026, MISSION_QUESTION.md / PLAN_QUESTION.md).

Devant une demande vraiment floue, le modele peut poser UNE question a l'utilisateur (outil interne poser_question) ; agent.py
garantit le reste (une seule par mission, aucune apres une action qui modifie, aucune sur une question courte, aucune
pendant une mission sans l'utilisateur). Ce module garde chaque question et sa reponse (table questions du carnet) et apprend
un choix quand les DEUX DERNIERES reponses de l'utilisateur a une meme question sont identiques : lecon « choix » (souvenir du
carnet, categorie preferences), retirable et remise comme les autres. Ce que l'utilisateur a retire ne revient jamais tout seul.
Ce n'est PAS une demande d'accord : les accords (app._demander) restent a part, inchanges.
"""
import json
import re
from datetime import datetime

import apprentissage
import memoire

SCHEMA = """CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, quand TEXT NOT NULL, conversation INTEGER, demande TEXT NOT NULL, question TEXT NOT NULL,
  choix TEXT NOT NULL, reponse TEXT NOT NULL, source TEXT NOT NULL)"""
# source : bouton | libre (reponse ecrite) | delai (pas de reponse : conseil pris) | automatique (mission sans l'utilisateur)
#          | appris (choix deja tranche, l'utilisateur n'est pas derange). Seules bouton et libre comptent pour apprendre.
DE_L_UTILISATEUR = ("bouton", "libre")
QUESTION_MAX, CHOIX_MAX, POURQUOI_MAX, REPONSE_MAX = 200, 80, 200, 1000
DELAI = 600        # decision de l'utilisateur : 10 minutes sans reponse, le conseil de l'agent est pris
COURTE_MOTS = 8    # decision de l'utilisateur : une demande de moins de 8 mots qui finit par « ? » ne recoit jamais de question
_PREFIXE = re.compile(r"^\s*\[[^\]]*\]\s*")   # « [Tache planifiee : ...] » ou « [Mission automatique ...] »


def _cnx():
    c = memoire.connexion()
    c.execute(SCHEMA)
    return c


def _sans_prefixe(demande):
    return " ".join(_PREFIXE.sub("", str(demande or "")).split())


def demande_courte(demande):
    texte = _sans_prefixe(demande)
    return texte.endswith("?") and len(texte.split()) < COURTE_MOTS


def valider(arguments):
    """(question, choix, pourquoi) ; ValueError avec la raison si la question est mal formee."""
    question = " ".join(str(arguments.get("question") or "").split())
    brutes = arguments.get("choix") or []
    brutes = [brutes] if isinstance(brutes, str) else brutes
    choix = [" ".join(str(c).split()) for c in brutes if str(c).strip()] if isinstance(brutes, list) else []
    pourquoi = " ".join(str(arguments.get("pourquoi") or "").split())[:POURQUOI_MAX]
    if not 5 <= len(question) <= QUESTION_MAX:
        raise ValueError(f"la question doit faire 5 a {QUESTION_MAX} caracteres")
    if not 2 <= len(choix) <= 3:
        raise ValueError("il faut 2 ou 3 choix, ton conseil en premier")
    if any(len(c) > CHOIX_MAX for c in choix):
        raise ValueError(f"chaque choix fait {CHOIX_MAX} caracteres au plus")
    if len({c.casefold() for c in choix}) < len(choix):
        raise ValueError("deux choix sont identiques")
    return question, choix, pourquoi


def noter(conversation, demande, question, choix, reponse, source):
    with _cnx() as c:
        return c.execute("INSERT INTO questions(quand, conversation, demande, question, choix, reponse, source) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (datetime.now().isoformat(timespec="seconds"), conversation, _sans_prefixe(demande)[:300],
                          question, json.dumps(choix, ensure_ascii=False), str(reponse)[:REPONSE_MAX], source)).lastrowid


def _meme_question(a, b):
    """Meme question : la demande et la question ensemble partagent 60 % des mots (comme les exemples)."""
    return apprentissage.semblable(f"{a['demande']} {a['question']}", f"{b['demande']} {b['question']}")


def _meme_reponse(r1, r2):
    a, b = " ".join(str(r1).casefold().split()), " ".join(str(r2).casefold().split())
    return a == b or apprentissage.semblable(a, b)


def _lecons_choix(etat):
    with apprentissage._cnx() as c:
        lignes = [dict(l) for l in c.execute("SELECT * FROM lecons WHERE sorte='choix' AND etat=? ORDER BY id DESC",
                                             (etat,))]
    for l in lignes:
        l["d"] = json.loads(l["detail"] or "{}")
    return lignes


def deja_tranche(demande, question):
    """La reponse deja apprise pour cette question (lecon gardee ET souvenir encore vrai au carnet), sinon None."""
    cherche = {"demande": _sans_prefixe(demande), "question": question}
    for l in _lecons_choix("gardee"):
        s = memoire.lire(l["cible"]) if _meme_question(cherche, l["d"]) else None
        if s and not s["vrai_jusqu"] and not s.get("a_revoir"):   # a revoir : plus un fait sur (29/11/2026)
            return l["d"]["reponse"]
    return None


def apprendre(id_question):
    """Apres une reponse de l'utilisateur : si sa reponse precedente a la meme question etait la meme, le choix devient une
    lecon « choix ». Renvoie le texte appris, ou None."""
    with _cnx() as c:
        q = c.execute("SELECT * FROM questions WHERE id=?", (int(id_question),)).fetchone()
        if not q or q["source"] not in DE_L_UTILISATEUR:
            return None
        q = dict(q)
        avant = next((dict(p) for p in c.execute(
            "SELECT * FROM questions WHERE id<? AND source IN ('bouton','libre') ORDER BY id DESC", (q["id"],))
            if _meme_question(q, p)), None)   # la plus recente reponse de l'utilisateur a cette meme question
    if not avant or not _meme_reponse(q["reponse"], avant["reponse"]):
        return None   # premiere fois, ou reponse differente : le compte repart de zero
    if deja_tranche(q["demande"], q["question"]):
        return None
    if any(_meme_question(q, l["d"]) and _meme_reponse(q["reponse"], l["d"]["reponse"])
           for l in _lecons_choix("retiree")):
        return None   # l'utilisateur l'a retire : cela ne revient jamais tout seul (il peut cliquer sur Remettre)
    texte = (f"Quand une demande comme « {q['demande'][:120]} » laisse un doute (« {q['question'][:120]} »), "
             f"L'utilisateur choisit : {q['reponse'][:150]}.")
    id_s = memoire.retenir(texte, "preferences")   # rappele dans les missions semblables, jamais essentiel
    apprentissage.noter("choix", texte, id_s, "question", categorie="preferences", demande=q["demande"],
                        question=q["question"], reponse=q["reponse"])
    return texte
