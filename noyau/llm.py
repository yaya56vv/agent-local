"""Client du modele local (llama-server) en flux continu, avec reflexion amorcee en francais.

Le noyau prepare lui-meme le texte de la conversation (gabarit du modele via /apply-template),
ouvre la reflexion avec quelques mots en francais (sinon ce modele pense en anglais),
puis relit en direct la sortie brute de /completion :
  <reflexion> </think> <reponse> <tool_call><function=nom><parameter=cle>valeur</parameter>...</function></tool_call>

Evenements emis (interface inchangee pour le reste du noyau) :
  ("memoire", {jetons, limite})       -> remplissage de la memoire du modele (jauge de la fenetre)
  ("reflexion", texte)                -> morceau de la pensee du modele
  ("texte", texte)                    -> morceau de la reponse
  ("appel_partiel", {nom, arguments}) -> appel d'outil en cours de redaction (pour l'affichage en direct)
  ("fin", message)                    -> message complet {content, reasoning, tool_calls}
"""
import asyncio
import json
import re
import time
import uuid

import httpx

import chauffe
import vision
import reglages
from langue import t as tr

# L'amorce s'arrete au milieu d'une phrase francaise : le modele doit la continuer en francais.
# (mesure du 08/11/2026 : amorce terminee par un point ~ melange anglais/chinois ; phrase ouverte = 98 % de francais)
AMORCE_DEMANDE = tr("llm.amorce_demande")
# Entre deux outils, une reflexion COURTE suffit (decision du 12/11/2026, pour la vitesse) : la reflexion
# complete reste au debut de la demande (comprendre, planifier) et sur une image.
# 8f (30/11/2026) : « d'apres les resultats des outils » faisait resumer le dernier resultat lu (la fiche recopiee
# etape par etape, une conclusion sur un autre workflow) au lieu d'avancer : l'amorce vise ce qui reste a faire.
AMORCE_APRES_OUTIL = tr("llm.amorce_apres_outil")
# Apres un resultat surtout en anglais, l'amorce le dit (le mail ou la page lus en anglais faisaient repasser la
# reflexion en anglais ; ninfer refuse la penalite des mots anglais). Elle s'arrete aussi au milieu d'une phrase.
AMORCE_APRES_OUTIL_ANGLAIS = tr("llm.amorce_apres_outil_anglais")
AMORCE_IMAGE = tr("llm.amorce_image")
# Pendant la reflexion seulement, les mots anglais les plus courants sont penalises : le modele derivait vers
# l'anglais au fil des longues reflexions. La reponse et les appels d'outils (code compris) ne sont pas penalises.
_MOTS_ANGLAIS = ["the", "The", "we", "We", "need", "user", "User", "let", "Let", "so", "So", "is", "to", "and", "should",
                 "I", "will", "this", "This", "that", "with", "First", "Now", "Okay", "Wait", "then", "Then", "But", "but",
                 "it", "It", "of", "for", "can", "have", "file", "files", "Next", "Actually", "maybe", "Maybe", "also"]
PENALITE_ANGLAIS = [[" " + m, -6] for m in _MOTS_ANGLAIS] + [[m, -6] for m in _MOTS_ANGLAIS if m[0].isupper()]
FIN_PENSEE, DEBUT_OUTIL = "</think>", "<tool_call>"
COUPURES_MAX = 2   # 8g : demandes coupees par la chauffe au plus, par demande (ensuite elle va au bout)
CONTROLE_CHAUFFE = 2   # 8g : secondes entre deux coups d'oeil au dernier releve pendant une demande
BUDGET_APRES_OUTIL = 400   # jetons de reflexion entre deux outils (~12 s)
BUDGET_REFLEXION = 2500    # jetons de reflexion au debut d'une demande ou devant une image
BUDGET_DEPART_NORMAL = 1500   # au debut d'une demande en voie normale (reparation 8b)
CLOTURE_REFLEXION = tr("llm.cloture_reflexion")
# Relecture avant de rendre (28/11/2026) : la consigne de relecture prenait l'amorce d'une NOUVELLE demande, et le
# modele repartait du debut de la mission. Une amorce et un budget a part, moyens.
AMORCE_RELECTURE = tr("llm.amorce_relecture")
BUDGET_RELECTURE = 1200
# Reflexion dosee (decision du 28/11/2026, PLAN_REFLEXION_DOSEE.md). Mesure sur ninfer : apres un petit resultat
# reussi, 227 jetons de reflexion en mediane pour un geste evident ; apres un REFUS, le modele plafonnait a 400 en
# reecrivant tout a la main. Le programme decide d'apres les resultats du tour, sans rien demander au modele.
BUDGET_ROUTINE = 150        # clic, frappe, etape cochee, petit fichier relu...
BUDGET_RATTRAPAGE = 1200    # le tour qui suit une ERREUR ou un REFUS
BUDGET_CONCEPTION = 1200    # 8x : apres un outil de conception n8n, et en voie difficile apres un resultat long
# 8x (veille n8n du 06/12 : 400 jetons apres la reference du SDK, coupe, Qwen recopiait son message precedent)
CONCEPTION = {"n8n__get_sdk_reference", "n8n__search_nodes", "n8n__get_node_types", "n8n__get_workflow_best_practices",
              "n8n__validate_node_config", "n8n__validate_workflow"}
RESULTAT_COURT = 1500       # caracteres : au-dela, un resultat est a analyser (capture d'ecran, page, bilan)
# reparation 8c (29/11/2026) : « Code de sortie : 1 » etait pris pour un geste de routine (150 jetons) ; le modele
# recopiait son tableau, etait coupe, et relancait la meme commande 17 fois. Un code de sortie non nul est un echec.
_ECHEC = re.compile(r"(⟦CONTENU EXTERIEUR[^⟧]*⟧\s*)?(ERREUR|REFUS|Code de sortie : -?[1-9])")
# Les mots qui reperent l'anglais : le filtre d'affichage de la reflexion (llm_ninfer.py) et l'amorce apres un outil.
_MOTS_EN = set("the and to of is i we need should let so this that with it for user but will can have then now wait "
               "okay maybe also which what are be my there they them would could first next actually check make sure "
               "just do does not don't i'll i'm let's he she his her you your from into about".split())
_MOTS_FR = set("le la les de des du et je il elle est que qui pour pas un une dans sur en ne se ce son sa au aux avec "
               "mais ou donc mon ma mes il faut c'est j'ai je vais l'outil fichier fichiers dossier reponse".split())


def anglais(phrase):
    mots = re.findall(r"[a-zà-ÿœ']+", re.sub(r"\bTo\b", "", phrase).lower())   # « To » = teraoctet, pas « to »
    en, fr = sum(m in _MOTS_EN for m in mots), sum(m in _MOTS_FR for m in mots)
    return len(mots) >= 3 and en >= 2 and en > fr, len(mots)   # 28/11 : des bouts courts passaient


def anglais_dominant(texte):
    """Un resultat d'outil qui contient un vrai passage en anglais (mail, page) : apres lui, la reflexion derivait vers
    l'anglais (seance 8 du 28/11/2026 : un mail de facture en anglais, a la fin d'une liste de
    mails surtout francais ; un texte francais n'a presque aucun de ces petits mots anglais)."""
    sans_cles = re.sub(r'"[\w ]+"\s*:', " ", (texte or "")[:20000])   # les cles JSON (« "from": ») ne comptent pas
    mots = re.findall(r"[a-zà-ÿœ']+", sans_cles.lower())
    en, fr = sum(m in _MOTS_EN for m in mots), sum(m in _MOTS_FR for m in mots)
    return en >= 12 and en > 0.5 * fr


def _dernier_tour(messages):
    """Les resultats du dernier tour d'outils (le rappel du plan et le contexte ne comptent pas)."""
    tour = []
    for m in reversed(messages):
        if m.get("contexte") or m.get("interne") == "rappel":
            continue
        if m.get("role") != "tool":
            break
        tour.append(m)
    return tour


_REFUGES = {"noter", "etape_faite", "chercher_outil", "plan_mission"}   # gestes qui n'avancent pas la mission (8f)


def _appel_du_tour(messages):
    """Indice du message du modele qui a lance le dernier tour d'outils (le contexte et le rappel ne comptent pas)."""
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("contexte") or m.get("interne") == "rappel" or m.get("role") == "tool":
            continue
        return i if m.get("tool_calls") else None
    return None


def _apres_outil(messages, dosage):
    """Plafond apres un resultat d'outil. dosage = la cle "contexte" du message de la fin (agent.py) : sans elle, ou
    avec "dosee" faux (config.json, "reflexion_dosee"), le plafond unique d'avant."""
    if not isinstance(dosage, dict) or not dosage.get("dosee"):
        return BUDGET_APRES_OUTIL
    tour = _dernier_tour(messages)
    if any(_ECHEC.match(str(m.get("content") or "")) for m in tour):
        return BUDGET_RATTRAPAGE
    # 8f (30/11/2026, seance 14.2) : apres une fiche lue, 400 jetons ne suffisaient pas a choisir le premier geste ; coupe,
    # le modele prenait un geste « refuge » (noter, chercher_outil), retombait a 150 et etait coupe 6 fois de suite.
    i = _appel_du_tour(messages)
    noms = {a.get("function", {}).get("name") for a in messages[i].get("tool_calls") or []} if i is not None else set()
    if "competences__lire_competence" in noms:
        return BUDGET_RATTRAPAGE
    if noms and noms <= _REFUGES:   # le tour d'avant garde son plafond (au moins celui d'un resultat a analyser)
        return max(BUDGET_APRES_OUTIL, _apres_outil(messages[:i], dosage))
    if noms & CONCEPTION:
        return BUDGET_CONCEPTION
    gros = any(m.get("exterieur") or len(str(m.get("content") or "")) > RESULTAT_COURT for m in tour)
    if dosage.get("voie") == "difficile" and gros:
        return BUDGET_CONCEPTION
    if dosage.get("voie") == "difficile" or gros:
        return BUDGET_APRES_OUTIL
    return BUDGET_ROUTINE


def choisir_amorce(messages, reflexion=None):
    """(amorce, plafond de reflexion) d'apres le dernier message qui compte : le message de contexte (heure, bloc-notes)
    et le rappel automatique du plan ne comptent pas (apres un rappel, la reflexion reste celle d'apres un outil).
    Partage par llama.cpp (ici), ninfer (llm_ninfer.py) et le mode secours (llm_cloud.py, en effort)."""
    dernier = next((m for m in reversed(messages) if not m.get("contexte") and m.get("interne") != "rappel"), {})
    if dernier.get("image"):
        return AMORCE_IMAGE, reflexion or BUDGET_REFLEXION
    if dernier.get("role") == "tool":
        dosage = next((m["contexte"] for m in reversed(messages) if m.get("contexte")), None)
        amorce = (AMORCE_APRES_OUTIL_ANGLAIS if anglais_dominant(" ".join(str(m.get("content") or "")
                                                                         for m in _dernier_tour(messages)))
                  else AMORCE_APRES_OUTIL)
        return amorce, _apres_outil(messages, dosage)
    if dernier.get("interne") == "relecture":   # relecture avant de rendre (agent.py), pas une demande de l'utilisateur
        return AMORCE_RELECTURE, BUDGET_RELECTURE
    # reparation 8b (29/11/2026, mission 10.5 : ~130 lignes d'hesitation avant le premier outil) : en voie normale, le
    # depart est plafonne plus tot ; la voie difficile et les images gardent BUDGET_REFLEXION
    contexte = next((m["contexte"] for m in reversed(messages) if isinstance(m.get("contexte"), dict)), {})
    return AMORCE_DEMANDE, reflexion or (BUDGET_DEPART_NORMAL if contexte.get("voie") == "normale" else BUDGET_REFLEXION)
MARGE_REPONSE = 3072   # jetons a garder libres pour reflechir et repondre ; en dessous : "memoire pleine"
# Reperes des messages dans le gabarit de Qwen (16/11/2026, decision de l'utilisateur) : avec eux, llama-server pose un point de
# sauvegarde juste avant chaque message (dont le message de contexte de la fin) et, a l'etape suivante, ne relit que
# la nouveaute. Sans eux, il ne gardait que le debut fixe : toute la mission etait relue a chaque etape.
REPERES_MESSAGES = [{"role": "assistant", "delimiter": "<|im_start|>assistant"},
                    {"role": "tool", "delimiter": "<|im_start|>user\n<tool_response>"},
                    {"role": "user", "delimiter": "<|im_start|>user"},
                    {"role": "system", "delimiter": "<|im_start|>system"}]
# Champ propre a llama.cpp TurboQuant : le llama.cpp officiel calcule lui-meme ces reperes d'apres le gabarit du modele.
# Envoye seulement si config.json le demande (llm.reperes_messages = true, pour un serveur TurboQuant).
EXTRA_TURBOQUANT = ({"message_delimiters": REPERES_MESSAGES}
                    if reglages.brut().get("llm", {}).get("reperes_messages") is True else {})
RE_APPEL = re.compile(r"<tool_call>(.*?)(?:</tool_call>|$)", re.S)
RE_FONCTION = re.compile(r"<function=([^>\s]+)>")
RE_PARAMETRE = re.compile(r"<parameter=([^>\s]+)>\n?(.*?)(?:\n?</parameter>|$)", re.S)


def _base(url):
    return url.split("/v1/")[0].rstrip("/")


def _types(outils):
    """nom d'outil -> {parametre: type JSON attendu}"""
    return {o["function"]["name"]: {k: (v or {}).get("type", "string")
                                    for k, v in (o["function"].get("parameters") or {}).get("properties", {}).items()}
            for o in outils or []}


def _valeur(brut, type_attendu):
    if type_attendu in (None, "string"):
        return brut
    try:
        return json.loads(brut)
    except (json.JSONDecodeError, TypeError):
        return brut


def lire_appels(texte, types):
    """Relit les appels d'outils (complets ou encore en cours d'ecriture) : [(nom, {arguments})]"""
    appels = []
    for bloc in RE_APPEL.findall(texte):
        f = RE_FONCTION.search(bloc)
        if not f:
            continue
        nom = f.group(1)
        args = {k: _valeur(v, types.get(nom, {}).get(k)) for k, v in RE_PARAMETRE.findall(bloc[f.end():])}
        appels.append((nom, args))
    return appels


def _sur(texte, marqueur):
    """Partie du texte qu'on peut afficher sans risquer de couper un marqueur en train d'arriver."""
    for n in range(min(len(marqueur) - 1, len(texte)), 0, -1):
        if marqueur.startswith(texte[-n:]):
            return texte[:-n]
    return texte


def _avec_images(messages):
    """Les messages portant une cle "image" (outil regarder) deviennent texte + image pour le gabarit du modele ;
    les images, dans l'ordre, accompagnent ensuite le texte du prompt (multimodal_data)."""
    prets, images = [], []
    for m in messages:
        chemin = m.get("image")
        m = {k: v for k, v in m.items() if k not in ("image", "interne", "contexte", "accord", "exterieur", "etat")}   # marques internes d'agent.py
        if chemin:
            images.append(vision.encoder(chemin))
            m["content"] = [{"type": "text", "text": m.get("content") or ""},
                            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + images[-1]}}]
        prets.append(m)
    return prets, images


_moteur_vu = {"base": "", "nom": "", "quand": 0.0}


async def _moteur(base):
    """'ninfer' ou 'llama' : le moteur qui repond (regarde au plus toutes les 5 s, le bouton « Moteur » peut changer)."""
    if _moteur_vu["base"] == base and time.monotonic() - _moteur_vu["quand"] < 5:
        return _moteur_vu["nom"]
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            modele = ((await c.get(f"{base}/v1/models")).json().get("data") or [{}])[0]
        ident, proprio = str(modele.get("id") or "").lower(), str(modele.get("owned_by") or "").lower()
        nom = "llama" if (ident.endswith(".gguf") or proprio.startswith("llama") or not ident) else "ninfer"
    except Exception:
        nom = "llama"
    _moteur_vu.update(base=base, nom=nom, quand=time.monotonic())
    return nom


# 8l, point 7 (interrupteur « relecture_arret_propre », pose par app.py) : une demande annulee (relecture coupee par une
# nouvelle demande de l'utilisateur, tour coupe par la chauffe) arrete d'abord le morceau qui attend encore le modele, puis ferme
# le flux ; avant, aclose() sur un flux encore en marche levait « asynchronous generator is already running », qui
# remplacait l'annulation et s'affichait dans la fenetre
ARRET_PROPRE = True


async def discuter(url, messages, outils, temperature=0.6, reflexion=None):
    """reflexion : plafond de reflexion au debut de la demande (voie rapide de l'aiguillage, 27/11/2026), sinon
    BUDGET_REFLEXION. Le prompt, les outils et l'amorce ne changent pas : le cache du moteur est garde."""
    if url.startswith("cloud:"):   # MODE SECOURS (25/11/2026) : le chef est un modele cloud, voir llm_cloud.py
        import llm_cloud
        async for evenement in llm_cloud.discuter(url, messages, outils, temperature, reflexion):
            yield evenement
        return
    # LA CHAUFFE DE LA CARTE (decision du 29/11/2026, chauffe.py) : releve tant que le modele local travaille,
    # et pause avant la demande si la memoire de la carte a atteint 100 °C (chauffe.PAUSE) (filet de securite tenu par le programme)
    # 8g (seance 14.3 : 102 °C pendant ~20 s, la pause n'est venue qu'apres la mission) : la pause n'agissait qu'AVANT
    # une demande. Pendant la demande, a chaque releve de 100 °C ou plus (chauffe.PAUSE), la demande est coupee
    # (connexion fermee : le moteur arrete de calculer), la pause est faite, puis le MEME tour est refait (le debut du
    # fil est dans la reserve du moteur ; on ne perd que le texte de ce tour). COUPURES_MAX par demande, ensuite la
    # demande va au bout (la carte se bride d'elle-meme vers 110 °C).
    async with chauffe.au_travail():
        for coupures in range(COUPURES_MAX + 1):
            await chauffe.pause_si_chaud()
            flux = _discuter_local(url, messages, outils, temperature, reflexion)
            coupe, suivant = False, None
            try:
                while True:
                    suivant = asyncio.ensure_future(flux.__anext__())
                    while True:   # le dernier releve est regarde a CHAQUE morceau recu (un moteur qui ecrit vite en
                        # envoie sans arret), et toutes les CONTROLE_CHAUFFE secondes pendant qu'il calcule en silence
                        fait, _ = await asyncio.wait({suivant}, timeout=CONTROLE_CHAUFFE)
                        dernier = bool(fait) and not suivant.cancelled() and suivant.exception() is None \
                            and suivant.result()[0] == "fin"   # la reponse est deja la : rien a refaire
                        if not dernier and coupures < COUPURES_MAX and chauffe._chaud(chauffe.PAUSE):
                            suivant.cancel()
                            coupe = True
                        if coupe or fait:
                            break
                    if coupe:
                        break
                    try:
                        evenement = suivant.result()
                    except StopAsyncIteration:
                        return
                    yield evenement
            finally:
                if ARRET_PROPRE and suivant is not None and not suivant.done():
                    suivant.cancel()
                    await asyncio.wait({suivant})   # le morceau en attente s'arrete avant que le flux soit ferme
                await flux.aclose()
            yield ("reflexion", tr("llm.carte_trop_chaude"))


async def _discuter_local(url, messages, outils, temperature, reflexion):
    base = _base(url)
    # Moteur ninfer : memes evenements, voir llm_ninfer.py ; sinon llama.cpp, la suite de cette fonction.
    if await _moteur(base) == "ninfer":
        import llm_ninfer
        async for evenement in llm_ninfer.discuter(url, messages, outils, temperature, reflexion):
            yield evenement
        return
    types = _types(outils)
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as client:
        prets, images = _avec_images(messages)
        corps = {"messages": prets}
        if outils:
            corps["tools"] = outils
        r = await client.post(f"{base}/apply-template", json=corps)
        if r.status_code != 200:
            raise RuntimeError(tr("llm.le_modele_a_refuse_la", v1=r.status_code, v2=r.text[:400]))
        prompt = r.json()["prompt"]
        # Memoire pleine : au-dela de sa limite, le serveur ne repond plus du tout (la fenetre attendait 10 minutes
        # en silence). On mesure donc la taille AVANT d'envoyer, et on s'arrete avec un message clair.
        jetons = len((await client.post(f"{base}/tokenize", json={"content": prompt})).json().get("tokens", []))
        jetons += vision.JETONS_PAR_IMAGE * len(images)
        limite = (await client.get(f"{base}/props")).json().get("default_generation_settings", {}).get("n_ctx", 0)
        yield ("memoire", {"jetons": jetons, "limite": limite})   # la jauge de la fenetre
        if limite and jetons > limite - MARGE_REPONSE:
            raise RuntimeError(tr("llm.memoire_pleine_la_conversation_occupe", jetons=jetons, limite=limite))
        place = (limite - jetons - 256) if limite else 8192   # ce que la reflexion et la reponse peuvent occuper
        amorce, budget = choisir_amorce(messages, reflexion)
        prompt += ("" if prompt.rstrip().endswith("<think>") else "<think>\n") + amorce
        yield ("reflexion", amorce)

        def avec_images(texte):   # le texte du prompt, accompagne des images qu'il designe
            return {"prompt_string": texte, "multimodal_data": images} if images else texte

        sortie, montre_pensee, montre_texte, dernier_partiel = "", 0, 0, 0.0
        # Temps 1 : la reflexion, avec les mots anglais courants penalises (elle s'arrete a </think>).
        # Temps 2 : la reponse et les appels d'outils, SANS penalite (le code des programmes reste intact).
        demande = {"prompt": avec_images(prompt), "stream": True, "temperature": temperature, "n_predict": min(budget, place),
                   "cache_prompt": True, **EXTRA_TURBOQUANT, "stop": [FIN_PENSEE, "<|im_end|>"],
                   "logit_bias": PENALITE_ANGLAIS}
        for temps in (1, 2):
            dernier = {}
            async with client.stream("POST", f"{base}/completion", json=demande) as rep:
                if rep.status_code != 200:
                    raise RuntimeError(tr("llm.le_modele_a_refuse_la_2", v1=rep.status_code, v2=(await rep.aread()).decode('utf-8', 'replace')[:400]))
                async for ligne in rep.aiter_lines():
                    if not ligne.startswith("data:"):
                        continue
                    donnee = json.loads(ligne[5:].strip())
                    sortie += donnee.get("content", "")
                    pensee, a_fini_de_penser, apres = sortie.partition(FIN_PENSEE)
                    if not a_fini_de_penser:
                        visible = _sur(pensee, FIN_PENSEE)
                        if len(visible) > montre_pensee:
                            yield ("reflexion", visible[montre_pensee:])
                            montre_pensee = len(visible)
                    else:
                        if len(pensee) > montre_pensee:
                            yield ("reflexion", pensee[montre_pensee:])
                            montre_pensee = len(pensee)
                        texte, a_un_outil, outils_txt = apres.partition(DEBUT_OUTIL)
                        visible = texte if a_un_outil else _sur(texte, DEBUT_OUTIL)
                        if len(visible) > montre_texte:
                            yield ("texte", visible[montre_texte:])
                            montre_texte = len(visible)
                        if a_un_outil and time.monotonic() - dernier_partiel > 0.15:
                            dernier_partiel = time.monotonic()
                            en_cours = lire_appels(DEBUT_OUTIL + outils_txt, types)
                            if en_cours:
                                nom, args = en_cours[-1]
                                yield ("appel_partiel", {"nom": nom, "arguments": json.dumps(args, ensure_ascii=False)})
                    if donnee.get("stop"):
                        dernier = donnee
                        break
            if temps == 1:
                coupe = dernier.get("stopping_word") != FIN_PENSEE and dernier.get("tokens_predicted", 0) >= budget - 1
                if coupe:   # plafond atteint : on referme la reflexion et le modele passe a l'action
                    yield ("reflexion", CLOTURE_REFLEXION)
                    sortie += CLOTURE_REFLEXION
                elif dernier.get("stopping_word") != FIN_PENSEE:   # pas de fin de reflexion : rien a relancer
                    break
                sortie += FIN_PENSEE
                demande = {"prompt": avec_images(prompt + sortie), "stream": True, "temperature": temperature,
                           "n_predict": max(256, min(8192, place - dernier.get("tokens_predicted", 0))),
                           "cache_prompt": True, **EXTRA_TURBOQUANT, "stop": ["<|im_end|>"]}

    pensee, a_fini_de_penser, apres = sortie.partition(FIN_PENSEE)
    if not a_fini_de_penser:   # le modele n'a jamais referme sa reflexion : on la considere comme la reponse
        pensee, apres = "", pensee
    texte, _, outils_txt = apres.partition(DEBUT_OUTIL)
    tool_calls = [{"id": f"appel_{uuid.uuid4().hex[:12]}", "type": "function",
                   "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)}}
                  for nom, args in lire_appels(DEBUT_OUTIL + outils_txt, types)] if outils_txt else []
    yield ("fin", {"content": texte.strip(), "reasoning": amorce + pensee, "tool_calls": tool_calls})
