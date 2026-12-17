"""Client du moteur ninfer (version 1.1.0) : meme interface et memes evenements que llm.discuter.

ninfer n'a pas les routes propres a llama.cpp (/apply-template, /tokenize, /completion) : on passe par
/v1/chat/completions en flux continu. Les reglages d'Agent Local sont conserves :
- l'amorce de reflexion dans la langue de l'utilisateur (sinon ce modele pense en anglais) : passee au gabarit
  gabarit_ninfer_amorce.jinja par chat_template_kwargs ;
- le plafond de reflexion (400 jetons entre deux outils, 2500 au debut) : thinking_budget de ninfer ;
- la jauge et l'arret « memoire pleine ».
"""
import json
import time
import uuid

import httpx

import llm
from langue import t as tr

CARACTERES_PAR_JETON = 3.0   # estimation prudente avant l'envoi ; la jauge prend ensuite le vrai chiffre
_derniere_mesure = {"jetons": 0, "caracteres": 0}


def _base(url):
    return url.split("/v1/")[0].rstrip("/")


async def discuter(url, messages, outils, temperature=0.6):
    base = _base(url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as client:
        modele = (await client.get(f"{base}/v1/models")).json()["data"][0]
        limite = int(modele.get("context_length") or modele.get("max_model_len") or 0)
        prets, images = llm._avec_images(messages)
        # le noyau ne garde pas la reflexion dans l'historique : on ne renvoie au modele que contenu et outils
        prets = [{k: v for k, v in m.items() if k not in ("reasoning", "reasoning_content")} for m in prets]

        # Estimation de la taille AVANT l'envoi (ninfer n'a pas /tokenize) : sur la base de la derniere mesure reelle
        caracteres = len(json.dumps(prets, ensure_ascii=False)) + len(json.dumps(outils or [], ensure_ascii=False))
        caracteres -= sum(len(i) for i in images)   # le texte base64 des images ne compte pas en caracteres
        if _derniere_mesure["caracteres"]:
            ratio = _derniere_mesure["caracteres"] / max(1, _derniere_mesure["jetons"])
        else:
            ratio = CARACTERES_PAR_JETON
        jetons = int(caracteres / ratio) + llm.vision.JETONS_PAR_IMAGE * len(images)
        yield ("memoire", {"jetons": jetons, "limite": limite})
        if limite and jetons > limite - llm.MARGE_REPONSE:
            raise RuntimeError(tr("llm.memoire_pleine_la_conversation_occupe", jetons=jetons, limite=limite))
        place = (limite - jetons - 256) if limite else 8192

        dernier_message = next((m for m in reversed(messages)
                                if not m.get("contexte") and m.get("interne") != "rappel"), {})
        amorce = (llm.AMORCE_IMAGE if dernier_message.get("image") else
                  llm.AMORCE_APRES_OUTIL if dernier_message.get("role") == "tool" else llm.AMORCE_DEMANDE)
        budget = llm.BUDGET_APRES_OUTIL if amorce == llm.AMORCE_APRES_OUTIL else llm.BUDGET_REFLEXION
        yield ("reflexion", amorce)

        corps = {"model": modele["id"], "messages": prets, "stream": True,
                 "stream_options": {"include_usage": True}, "temperature": temperature,
                 "max_tokens": max(512, min(budget + 8192, place)), "thinking_budget": min(budget, max(64, place // 2)),
                 "chat_template_kwargs": {"amorce": amorce}}
        if outils:
            corps["tools"] = outils

        texte, appels, usage = "", {}, None
        pensee = ""
        dernier_partiel = 0.0
        async with client.stream("POST", f"{base}/v1/chat/completions", json=corps) as rep:
            if rep.status_code != 200:
                raise RuntimeError(tr("llm.le_modele_a_refuse_la_2", v1=rep.status_code,
                                      v2=(await rep.aread()).decode("utf-8", "replace")[:400]))
            async for ligne in rep.aiter_lines():
                if not ligne.startswith("data:"):
                    continue
                donnee = ligne[5:].strip()
                if donnee == "[DONE]":
                    break
                paquet = json.loads(donnee)
                if paquet.get("error"):
                    raise RuntimeError(tr("llm.le_modele_a_refuse_la_2", v1="-", v2=str(paquet["error"])[:400]))
                if paquet.get("usage"):
                    usage = paquet["usage"]
                for choix in paquet.get("choices") or []:
                    delta = choix.get("delta") or {}
                    morceau = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if morceau:
                        pensee += morceau
                        yield ("reflexion", morceau)
                    if delta.get("content"):
                        texte += delta["content"]
                        yield ("texte", delta["content"])
                    for tc in delta.get("tool_calls") or []:
                        a = appels.setdefault(tc.get("index", 0), {"id": tc.get("id") or f"appel_{uuid.uuid4().hex[:12]}",
                                                                   "nom": "", "arguments": ""})
                        f = tc.get("function") or {}
                        a["nom"] += f.get("name") or ""
                        a["arguments"] += f.get("arguments") or ""
                        if time.monotonic() - dernier_partiel > 0.15 and a["nom"]:
                            dernier_partiel = time.monotonic()
                            yield ("appel_partiel", {"nom": a["nom"], "arguments": a["arguments"]})

    if usage and usage.get("prompt_tokens"):   # la vraie mesure : elle sert a la jauge et a la prochaine estimation
        _derniere_mesure.update(jetons=max(1, usage["prompt_tokens"] - llm.vision.JETONS_PAR_IMAGE * len(images)),
                                caracteres=caracteres)
        yield ("memoire", {"jetons": usage["prompt_tokens"] + usage.get("completion_tokens", 0), "limite": limite})
    tool_calls = [{"id": a["id"], "type": "function", "function": {"name": a["nom"], "arguments": a["arguments"] or "{}"}}
                  for _, a in sorted(appels.items()) if a["nom"]]
    yield ("fin", {"content": texte.strip(), "reasoning": amorce + pensee, "tool_calls": tool_calls})
