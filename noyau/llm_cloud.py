"""MODE SECOURS d'Agent Local : quand le modele local n'est pas disponible mais qu'Internet marche,
le CHEF n'est plus Qwen local mais un modele puissant dans le cloud (OpenRouter), avec TOUS les outils d'Agent Local.
Lance quand la variable d'environnement AGENT_LOCAL_SECOURS vaut 1. Meme interface que llm.discuter (memes evenements), pour que rien
d'autre ne change dans le noyau.
Reglages : openrouter.env, dans le dossier de secrets (reglages.SECRETS), comme le conseiller cloud
  OPENROUTER_API_KEY=...           (deja la)
  OPENROUTER_MODELE_SECOURS=...    (facultatif ; sinon OPENROUTER_MODELE, sinon MODELE_PAR_DEFAUT)
"""
import json

import httpx

import llm
import mcp_cloud
import reglages
import vision

URL = "https://openrouter.ai/api/v1/chat/completions"
LIMITE_JETONS = 400000   # au-dela, on demande une nouvelle conversation (le cout monte a chaque etape)
MARGE_REPONSE = 8192


def cle_et_modele():
    """(cle, modele) du mode secours : OPENROUTER_MODELE_SECOURS, sinon OPENROUTER_MODELE, sinon le modele par defaut
    du conseiller cloud."""
    env = reglages.lire_env("openrouter.env")
    return (env.get("OPENROUTER_API_KEY", ""),
            env.get("OPENROUTER_MODELE_SECOURS") or env.get("OPENROUTER_MODELE") or mcp_cloud.MODELE_PAR_DEFAUT)


def _preparer(messages):
    """Messages du noyau -> format OpenAI. Les images (outil regarder) deviennent un message utilisateur avec image."""
    prets = []
    for m in messages:
        chemin = m.get("image")
        propre = {k: v for k, v in m.items() if k in ("role", "content", "tool_calls", "tool_call_id")}
        if propre.get("content") is None:
            propre["content"] = ""
        prets.append(propre)
        if chemin:
            prets.append({"role": "user", "content": [
                {"type": "text", "text": "(Image demandee par l'outil precedent.)"},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + vision.encoder(chemin)}}]})
    return prets


# La reflexion du chef cloud etait en anglais (29/11/2026, « I need respond in French… ») : l'utilisateur ne pouvait pas la
# suivre. OpenRouter ne permet pas d'amorcer la reflexion : une phrase fixe en tete du message systeme (elle ne change
# jamais, le cache du fournisseur est garde), et le filtre d'affichage du mode local en filet.
REFLEXION_FRANCAISE = ("Ta reflexion (raisonnement cache) doit etre ecrite en francais, du debut a la fin : l'utilisateur la lit. "
                       "Your hidden reasoning must be written in French from start to finish.")


async def discuter(url, messages, outils, temperature=0.6, reflexion=None):
    import llm_ninfer
    cle, modele = cle_et_modele()
    if not cle:
        raise RuntimeError(f"MODE SECOURS : la cle OpenRouter est absente de {reglages.chemin_secret('openrouter.env')}.")
    prets = _preparer(messages)
    if prets and prets[0]["role"] == "system" and isinstance(prets[0]["content"], str):
        prets[0] = {**prets[0], "content": REFLEXION_FRANCAISE + "\n\n" + prets[0]["content"]}
    filtre = llm_ninfer._SansAnglais()
    jetons = len(json.dumps(prets, ensure_ascii=False)) // 3 + len(json.dumps(outils or [], ensure_ascii=False)) // 3
    yield ("memoire", {"jetons": jetons, "limite": LIMITE_JETONS})
    if jetons > LIMITE_JETONS - MARGE_REPONSE:
        raise RuntimeError("MEMOIRE PLEINE (mode secours) : clique sur + (nouvelle conversation) puis redonne la demande.")
    corps = {"model": modele, "messages": prets, "stream": True, "temperature": temperature,
             # effort bas en voie rapide (27/11/2026) et pour un tour de routine (reflexion dosee, 28/11/2026)
             "reasoning": {"effort": "low" if reflexion or llm.choisir_amorce(messages)[1] == llm.BUDGET_ROUTINE
                           else "medium"}}
    if outils:
        corps["tools"] = outils
    entetes = {"Authorization": f"Bearer {cle}", "X-Title": "Agent Local - secours"}
    texte, pensee, appels = "", "", {}
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=15)) as client:
        async with client.stream("POST", URL, json=corps, headers=entetes) as rep:
            if rep.status_code != 200:
                raise RuntimeError(f"Le modele cloud ({modele}) a refuse la requete ({rep.status_code}) : "
                                   f"{(await rep.aread()).decode('utf-8', 'replace')[:400]}")
            async for ligne in rep.aiter_lines():
                if not ligne.startswith("data:"):
                    continue
                brut = ligne[5:].strip()
                if brut == "[DONE]":
                    break
                try:
                    donnee = json.loads(brut)
                except json.JSONDecodeError:
                    continue
                if donnee.get("error"):
                    raise RuntimeError(f"Erreur du modele cloud : {donnee['error']}")
                for choix in donnee.get("choices", []):
                    delta = choix.get("delta") or {}
                    r = delta.get("reasoning") or delta.get("reasoning_content")
                    if r:
                        pensee += r
                        if (montre := filtre.ajouter(r)):
                            yield ("reflexion", montre)
                    if delta.get("content"):
                        texte += delta["content"]
                        yield ("texte", delta["content"])
                    for tc in delta.get("tool_calls") or []:
                        i = tc.get("index", 0)
                        a = appels.setdefault(i, {"id": tc.get("id") or f"appel_secours_{i}", "type": "function",
                                                  "function": {"name": "", "arguments": ""}})
                        if tc.get("id"):
                            a["id"] = tc["id"]
                        f = tc.get("function") or {}
                        a["function"]["name"] += f.get("name") or ""
                        a["function"]["arguments"] += f.get("arguments") or ""
                        yield ("appel_partiel", {"nom": a["function"]["name"], "arguments": a["function"]["arguments"]})
    if (montre := filtre.finir()):
        yield ("reflexion", montre)
    tool_calls = []
    for i in sorted(appels):
        a = appels[i]
        if not a["function"]["arguments"].strip():
            a["function"]["arguments"] = "{}"
        tool_calls.append(a)
    yield ("fin", {"content": texte.strip(), "reasoning": pensee, "tool_calls": tool_calls})
