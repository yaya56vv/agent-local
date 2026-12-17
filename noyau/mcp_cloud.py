"""MCP cloud d'Agent Local : donne au chef un acces ponctuel a un modele plus puissant via OpenRouter.

Decision de l'utilisateur du 16/11/2026 : Qwen local reste le chef ; le cloud n'est qu'un CONSEILLER
appele pour une question difficile, sur autorisation, en n'envoyant que la question.
Outils : demander_au_cloud (sur autorisation), etat_cloud (lecture libre).
La cle et le modele sont dans openrouter.env, dans le dossier de secrets (reglages.SECRETS, hors du depot).
"""
import os
import re

import httpx
import reglages
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from langue import t as tr

FICHIER_CLE = str(reglages.chemin_secret("openrouter.env"))
URL = "https://openrouter.ai/api/v1"
MODELE_PAR_DEFAUT = "moonshotai/kimi-k3.1-pro"
TAILLE_MAX = 20000  # caracteres envoyes au maximum (question + contexte)

serveur = FastMCP("cloud")
LECTURE = ToolAnnotations(readOnlyHint=True)

# Motifs qui ne doivent jamais partir dans le cloud
MOTIFS_SENSIBLES = [
    r"mot de passe\s*[:=]", r"password\s*[:=]", r"\bpasswd\b", r"api[_ -]?key\s*[:=]",
    r"\btoken\s*[:=]", r"\bjeton\s*[:=]", r"\b(?:\d[ -]?){13,19}\b",  # numero de carte
    r"\bFR\d{2}[ ]?(?:\d{4}[ ]?){5}\d{3}\b",  # IBAN francais
    tr("mcp_cloud.begin_a_z_private_key"),
]


def _lire_reglages():
    """Lit la cle et le modele dans le fichier hors depot. Renvoie (cle, modele)."""
    cle, modele = "", MODELE_PAR_DEFAUT
    if os.path.exists(FICHIER_CLE):
        with open(FICHIER_CLE, encoding="utf-8-sig") as f:
            for ligne in f:
                ligne = ligne.strip()
                if ligne.startswith("#") or "=" not in ligne:
                    continue
                nom, valeur = ligne.split("=", 1)
                nom, valeur = nom.strip(), valeur.strip().strip('"').strip("'")
                if nom == "OPENROUTER_API_KEY":
                    cle = valeur
                elif nom == "OPENROUTER_MODELE" and valeur:
                    modele = valeur
    return cle, modele


# Renforcement du 27/11/2026 (decision de l'utilisateur, MISSION_OUTILS.md) : les adresses e-mail et les chemins des dossiers
# personnels (C:\Users\<nom>\...) ne partent jamais : ils sont remplaces par un repere neutre ([ADRESSE_1],
# [CHEMIN_1]...) avant l'envoi, et remis a leur place dans la reponse. Meme chose pour les numeros de telephone
# francais ([TELEPHONE_1]...).
_RE_CHEMIN = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+(?:[^\\/:*?\"<>|\r\n]+[\\/]+)*"
                        r"(?:[^\\/:*?\"<>|\r\n]*?\.[A-Za-z0-9]{1,5}\b|[^\\/:*?\"<>|\r\n\s]*)", re.IGNORECASE)
_RE_ADRESSE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Numeros de telephone francais (27/11/2026, decision de l'utilisateur) : 06 12 34 56 78, 06.12.34.56.78, 0612345678,
# +33 6 12 34 56 78, +33 (0)6 12 34 56 78, 0033612345678... (espaces, points ou tirets entre les chiffres)
_RE_TELEPHONE = re.compile(r"(?<![\w+])(?:\+33[\s.-]?(?:\(0\)[\s.-]?)?|0033[\s.-]?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\d)")


def _masquer(texte: str):
    """(texte masque, {repere: valeur d'origine})."""
    reperes = {}

    def remplacant(genre):
        def remplacer(m):
            valeur = m.group(0)
            for repere, origine in reperes.items():
                if origine == valeur:
                    return repere
            repere = f"[{genre}_{sum(r.startswith('[' + genre) for r in reperes) + 1}]"
            reperes[repere] = valeur
            return repere
        return remplacer

    texte = _RE_CHEMIN.sub(remplacant("CHEMIN"), texte)
    texte = _RE_ADRESSE.sub(remplacant("ADRESSE"), texte)
    texte = _RE_TELEPHONE.sub(remplacant("TELEPHONE"), texte)
    return texte, reperes


def _demasquer(texte: str, reperes):
    for repere, origine in reperes.items():
        texte = texte.replace(repere, origine)
    return texte


def _contient_sensible(texte: str):
    for motif in MOTIFS_SENSIBLES:
        if re.search(motif, texte, flags=re.IGNORECASE):
            return motif
    return None


def _entetes(cle):   # « Agent Local » seulement : le prenom de l'utilisateur ne part pas a chaque appel
    return {"Authorization": f"Bearer {cle}", "X-Title": tr("mcp_cloud.agent_local")}


@serveur.tool(description=tr("outil.cloud.demander_au_cloud"))
def demander_au_cloud(question: str, contexte: str = "") -> str:
    texte = (question or "").strip()
    if not texte:
        return tr("mcp_cloud.refus_la_question_est_vide")
    complet = texte + ("\n\nContexte :\n" + contexte.strip() if contexte and contexte.strip() else "")
    if len(complet) > TAILLE_MAX:
        return (tr("mcp_cloud.refus_la_demande_fait_caracteres", v1=len(complet), TAILLE_MAX=TAILLE_MAX))
    motif = _contient_sensible(complet)
    if motif:
        return (tr("mcp_cloud.refus_la_demande_semble_contenir"))
    cle, modele = _lire_reglages()
    if not cle:
        return tr("mcp_cloud.le_cloud_n_est_pas") + FICHIER_CLE + tr("mcp_cloud.rien_n_a_ete_envoye")
    complet, reperes = _masquer(complet)
    corps = {
        "model": modele,
        "messages": [
            {"role": "system", "content": tr("mcp_cloud.tu_es_un_expert_consulte")
                                          + (tr("mcp_cloud.reperes_a_reprendre") if reperes else "")},
            {"role": "user", "content": complet},
        ],
        "max_tokens": 16000,
        "reasoning": {"effort": "medium"},
        "provider": {"data_collection": "deny"},
    }
    try:
        r = httpx.post(f"{URL}/chat/completions", json=corps, headers=_entetes(cle), timeout=180)
    except httpx.HTTPError as e:
        return tr("mcp_cloud.le_cloud_est_injoignable_internet", v1=type(e).__name__)
    if r.status_code != 200:
        try:
            detail = r.json().get("error", {}).get("message", r.text[:300])
        except ValueError:
            detail = r.text[:300]
        return tr("mcp_cloud.le_cloud_a_refuse_la", v1=r.status_code, detail=detail)
    donnees = r.json()
    try:
        reponse = donnees["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError):
        return tr("mcp_cloud.le_cloud_a_renvoye_une")
    if not reponse.strip():
        fin = donnees["choices"][0].get("finish_reason")
        return (tr("mcp_cloud.le_cloud_n_a_rendu") + str(fin) + tr("mcp_cloud.repose_une_question_plus_courte"))
    usage = donnees.get("usage", {}) or {}
    cout = usage.get("cost")
    pied = tr("mcp_cloud.avis_du_modele", modele=modele)
    if cout is not None:
        pied += tr("mcp_cloud.cout_environ", v1=float(cout))
    pied += tr("mcp_cloud.a_verifier_avant_usage")
    if reperes:
        pied += tr("mcp_cloud.reperes_remis", n=len(reperes))
    return _demasquer(reponse.strip(), reperes) + pied


# La verification finale par le cloud (decision du 06/12/2026, 8w, regle 6) : pour une mission que l'utilisateur dit
# importante, le programme (agent._verification_cloud, jamais le modele local) envoie la reponse provisoire, les
# documents crees et les extraits des sources ; le cloud dit ce que les extraits ne soutiennent pas. Une fois par
# mission. Memes refus et meme masquage que le conseiller ; filtre personnel du plan par le cloud.
VERIF_CONSIGNE = (
    "Tu relis la reponse d'un assistant local avant qu'elle soit rendue. Tu ne cherches rien sur Internet et tu ne "
    "connais pas forcement les nouveautes recentes : juge SEULEMENT d'apres les EXTRAITS fournis, qui sont ce que "
    "l'assistant a vraiment lu. Repere : (1) les conclusions et les chiffres que les extraits ne soutiennent pas, ou "
    "qu'ils contredisent ; (2) les erreurs de raisonnement (calcul faux, regle mal appliquee, conclusion qui ne suit "
    "pas des faits). Ne releve pas une simple absence de source pour un fait banal, ni le style. Reponds UNIQUEMENT par "
    "un objet JSON : {\"points\": [{\"phrase\": phrase exacte de la reponse ou du document, \"probleme\": en une "
    "phrase, \"extrait\": numero de l'extrait qui le montre ou null}]} ; {\"points\": []} si tout est soutenu. Les "
    "reperes entre crochets ([CHEMIN_1], [MASQUE]...) remplacent des donnees masquees : reprends-les tels quels.")


def message_de_verification(demande, reponse, documents, extraits, zones):
    """(message, raison) : LE SEUL endroit qui decide ce qui part pour la verification finale. demande et reponse :
    rien ne part si l'une est personnelle (memoire.prive) ; documents : [texte] crees pendant la mission ; extraits :
    [(numero, texte)] deja choisis (juge.preuves). Un extrait personnel ou qui cite une zone interdite est retire ;
    l'identite de l'utilisateur est masquee ; conclusions d'abord, extraits ensuite, TAILLE_MAX caracteres au plus."""
    import filet
    import memoire
    valeurs = memoire.valeurs_identite()
    for texte in (demande, reponse, *documents):
        if (raison := memoire.prive(texte, valeurs)) or _contient_sensible(texte) or filet.zone_citee(texte, zones):
            return None, raison or "donnee personnelle ou sensible"
    tete = "\n\n".join([f"DEMANDE : {demande}", f"REPONSE DE L'ASSISTANT :\n{reponse}"]
                       + [f"DOCUMENT CREE {i} :\n{d}" for i, d in enumerate(documents, 1)])
    tete = memoire.masquer_identite(tete, valeurs)[:TAILLE_MAX // 2]
    blocs, reste = [], TAILLE_MAX - len(tete) - 200
    for numero, texte in extraits:
        if memoire.prive(texte, valeurs) or _contient_sensible(texte) or filet.zone_citee(texte, zones):
            continue
        bloc = f"[EXTRAIT {numero}] {memoire.masquer_identite(texte, valeurs)}"
        if len(bloc) > reste:
            continue
        blocs.append(bloc)
        reste -= len(bloc) + 2
    if not blocs:
        return None, "aucun extrait de source a montrer"
    return tete + "\n\nEXTRAITS DES SOURCES LUES :\n\n" + "\n\n".join(blocs), None


def verifier_reponse(demande, reponse, documents, extraits, zones, delai):
    """(points, infos) : points = [{phrase, probleme, extrait}] (reperes remis) ou None ; infos = {issue, duree, cout,
    raison}. issue : fait, refuse, injoignable, lent, illisible. Jamais d'exception."""
    import json
    import time
    debut = time.monotonic()
    infos = {"issue": "refuse", "duree": 0.0, "cout": None, "raison": None}
    cle, modele = _lire_reglages()
    message, infos["raison"] = message_de_verification(demande, reponse, documents, extraits, zones)
    if not cle or not message:
        infos["raison"] = infos["raison"] or "sans cle"
        return None, infos
    message, reperes = _masquer(message)
    corps = {"model": modele, "messages": [{"role": "system", "content": VERIF_CONSIGNE},
                                           {"role": "user", "content": message}],
             "max_tokens": 8000, "reasoning": {"effort": "low"}, "provider": {"data_collection": "deny"},
             "response_format": {"type": "json_object"}}
    try:
        r = httpx.post(f"{URL}/chat/completions", json=corps, headers=_entetes(cle), timeout=delai)
        donnees = r.json() if r.status_code == 200 else {}
    except httpx.TimeoutException:
        donnees, infos["issue"] = None, "lent"
    except (httpx.HTTPError, ValueError):
        donnees, infos["issue"] = None, "injoignable"
    infos["duree"] = round(time.monotonic() - debut, 1)
    if not donnees:
        infos["issue"] = infos["issue"] if donnees is None else "injoignable"
        return None, infos
    infos["cout"] = (donnees.get("usage") or {}).get("cost")
    try:
        texte = donnees["choices"][0]["message"]["content"] or ""
        points = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", texte.strip()))["points"]
        points = [p for p in points if isinstance(p, dict) and str(p.get("phrase") or "").strip()
                  and str(p.get("probleme") or "").strip()]
    except (KeyError, IndexError, TypeError, ValueError):
        infos["issue"] = "illisible"
        return None, infos
    infos["issue"] = "fait"
    return _demasquer_valeurs(points[:8], reperes), infos


def _demasquer_valeurs(valeur, reperes):
    """Les reperes remis dans chaque texte du plan (pas dans le JSON ecrit : un chemin Windows y casserait l'echappement,
    essai reel du 01/12/2026)."""
    if isinstance(valeur, str):
        return _demasquer(valeur, reperes)
    if isinstance(valeur, list):
        return [_demasquer_valeurs(v, reperes) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _demasquer_valeurs(v, reperes) for k, v in valeur.items()}
    return valeur


def lire_cle(delai=20):
    """La cle OpenRouter, lue sur /key (aucun appel au modele cloud, rien ne coute) : {modele, configure, erreur,
    code, limite, utilise, reste}. Servi a l'outil etat_cloud et au controle de preparation du demarrage."""
    cle, modele = _lire_reglages()
    etat = {"modele": modele, "configure": bool(cle), "erreur": None, "code": None, "limite": None, "utilise": None,
            "reste": None}
    if not cle:
        return etat
    try:
        r = httpx.get(f"{URL}/key", headers=_entetes(cle), timeout=delai)
    except httpx.HTTPError as e:
        etat["erreur"] = type(e).__name__
        return etat
    etat["code"] = r.status_code
    if r.status_code == 200:
        d = r.json().get("data", {})
        etat.update(limite=d.get("limit"), utilise=d.get("usage"), reste=d.get("limit_remaining"))
    return etat


@serveur.tool(annotations=LECTURE, description=tr("outil.cloud.etat_cloud"))
def etat_cloud() -> str:
    e = lire_cle()
    modele = e["modele"]
    if not e["configure"]:
        return tr("mcp_cloud.cloud_non_configure_cle_absente", FICHIER_CLE=FICHIER_CLE, modele=modele)
    if e["erreur"]:
        return tr("mcp_cloud.cloud_configure_modele_mais_injoignable", modele=modele, v1=e["erreur"])
    if e["code"] != 200:
        return tr("mcp_cloud.cloud_configure_modele_mais_la", modele=modele, v1=e["code"])
    limite, utilise, reste = e["limite"], e["utilise"], e["reste"]
    morceaux = [tr("mcp_cloud.cloud_pret_modele", modele=modele)]
    if utilise is not None:
        morceaux.append(tr("mcp_cloud.depense_sur_cette_cle", v1=float(utilise)))
    if limite is not None:
        morceaux.append(f"limite : {float(limite):.2f} $, reste : {float(reste or 0):.2f} $")
    else:
        morceaux.append(tr("mcp_cloud.aucune_limite_de_depense_sur"))
    return ", ".join(morceaux) + "."


if __name__ == "__main__":
    serveur.run()
