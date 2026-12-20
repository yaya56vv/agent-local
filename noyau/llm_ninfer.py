"""Client du moteur ninfer (version 1.1.0) : meme interface et memes evenements que llm.discuter.

ninfer n'a pas les routes propres a llama.cpp (/apply-template, /tokenize, /completion) : on passe par
/v1/chat/completions en flux continu. Les reglages d'Agent Local sont conserves :
- l'amorce de reflexion dans la langue de l'utilisateur (sinon ce modele pense en anglais) : passee au gabarit
  gabarit_ninfer_amorce.jinja par chat_template_kwargs ;
- le plafond de reflexion (150, 400 ou 1200 entre deux outils selon le resultat, 2500 au debut) : thinking_budget de ninfer ;
- la reprise : le message avant le contexte de la fin porte le point de sauvegarde (_reperer_reprise) ;
- la jauge et l'arret « memoire pleine ».
La penalite des mots anglais (logit_bias) n'existe pas dans ninfer : l'amorce suffit (essai du 26/11/2026).
"""
import asyncio
import json
import re
import time
import uuid

import httpx

import llm
import langue
import moteurs
from langue import t as tr

# Le plafond de reflexion de ninfer (thinking_budget) ferme la reflexion avec une phrase anglaise ecrite en dur dans
# ninfer (src/models/qwen3_5/frontend/frontend.cpp, kThinkingControl). Elle est remplacee a l'AFFICHAGE par la phrase
# d'Agent Local dans la langue de l'utilisateur ; la reflexion n'est jamais renvoyee au modele.
PHRASE_ANGLAISE = "Considering the limited time by the user, I have to give the solution based on the thinking directly now."


# La reflexion repassait en anglais dans les longues hesitations : ninfer refuse la penalite des mots anglais
# (logit_bias, lu dans son code). A l'AFFICHAGE, pour un utilisateur francais seulement, une phrase de reflexion en
# anglais est remplacee par une mention, une fois par passage ; le modele, lui, ne relit jamais sa reflexion.
MESURE_ANGLAIS = {"anglais": 0, "total": 0}   # mots de reflexion vus, pour les essais


class _SansAnglais:
    """Trie la reflexion phrase par phrase avant de l'afficher : une phrase en anglais devient la mention
    llm_ninfer.anglais_masque (une seule mention pour plusieurs phrases anglaises a la suite). Inactif quand la langue
    de l'utilisateur n'est pas le francais (sa reflexion en anglais est alors normale)."""

    def __init__(self):
        self.tampon, self.masque, self.actif = "", False, langue.code() == "fr"

    def ajouter(self, texte):
        self.tampon += texte
        sortie = ""
        while (m := re.search(r"[.!?:]\s|\n", self.tampon)):
            phrase, self.tampon = self.tampon[:m.end()], self.tampon[m.end():]
            sortie += self._trier(phrase)
        return sortie

    def finir(self):
        sortie, self.tampon = self._trier(self.tampon), ""
        return sortie

    def _trier(self, phrase):
        if not self.actif:
            return phrase
        anglais, n = llm.anglais(phrase)
        MESURE_ANGLAIS["total"] += n
        if not anglais:
            self.masque = False
            return phrase
        MESURE_ANGLAIS["anglais"] += n
        if self.masque:
            return ""
        self.masque = True
        return tr("llm_ninfer.anglais_masque")


def _sans_phrase_anglaise(texte):
    return texte.replace(PHRASE_ANGLAISE, llm.CLOTURE_REFLEXION.strip())


def _visible(texte):
    """Le texte de la reponse qu'on peut afficher : jamais un appel d'outil reste en texte (outil non declare), ni le
    debut d'un appel en train d'arriver."""
    avant, appel, _ = texte.partition(llm.DEBUT_OUTIL)
    return avant if appel else llm._sur(avant, llm.DEBUT_OUTIL)


def _debut_de_reponse(tampon, fini=False):
    """La reponse peut commencer par la cloture de ninfer (« Considering the limited time... » puis </think>) quand le
    plafond de reflexion est atteint (vu le 28/11/2026 a 150 jetons : « thinking 150/150, control 25 », la phrase est
    arrivee dans le texte de la reponse et non dans la reflexion). (a_montrer, a_garder) : ce debut n'est jamais
    montre ni garde dans la reponse ; tant qu'on ne sait pas encore, on attend (a_montrer = None)."""
    debut = tampon.lstrip()
    if not debut or (PHRASE_ANGLAISE.startswith(debut) and not fini):
        return (None if not fini else "", tampon)
    if not debut.startswith(PHRASE_ANGLAISE):
        return tampon, ""
    reste = debut[len(PHRASE_ANGLAISE):]
    if "</think>" in reste:
        return reste.split("</think>", 1)[1].lstrip(), ""
    if not fini and "</think>".startswith(reste.strip()):
        return None, tampon
    return reste.lstrip(), ""


def _debut_de_phrase(texte):
    """Combien de caracteres de la fin de texte pourraient etre le debut de la phrase anglaise (a garder en attente)."""
    for n in range(min(len(texte), len(PHRASE_ANGLAISE) - 1), 0, -1):
        if PHRASE_ANGLAISE.startswith(texte[-n:]):
            return n
    return 0


CARACTERES_PAR_JETON = 3.0   # estimation prudente avant l'envoi ; la jauge prend ensuite le vrai chiffre
_derniere_mesure = {"jetons": 0, "caracteres": 0}
ETALON_MIN = 2000   # un message plus court (reveil du banc) : les jetons du gabarit faussent le rapport


def _reperer_reprise(messages, prets):
    """Reprise de ninfer (decision du 28/11/2026). ninfer pose son point de sauvegarde
    automatique a la fin de la requete, donc sur le message de contexte de la fin, qui change a chaque etape : la
    reprise repartait toujours du meme ancien point et toute la mission etait relue (jusqu'a 21 000 jetons, 16 s, par
    etape du Bloc-notes). Le message JUSTE AVANT le contexte recoit la marque prompt_cache_breakpoint : l'etape suivante
    repart de la et ne relit que la nouveaute. Le texte envoye ne change pas. Retour arriere : "reprise_ninfer": false.
    Reparation 8b (29/11/2026) : marquer les 4 derniers messages au lieu d'un seul a ete essaye et n'a rien change
    (point de reprise bloque : 55 % des jetons relus contre 57 %). Cause trouvee par la 8o (30/11/2026) : la memoire
    vive des points de ninfer, pleine de points jamais reutilises, refusait le nouveau point ; corrige dans ninfer
    (branche fix/8o-points-de-reprise, commits 451dcc9d5 et 0f88d0478 du depot d'origine).
    9e (decision du 13/12/2026, Q1) : le message systeme recoit aussi la marque. Le gabarit ecrit les outils puis
    la consigne : ninfer garde un point a la fin de cette partie fixe (« leading instruction boundary », deja prevu par
    ninfer, moteur inchange). Quand l'allegement change un ancien message, ninfer ne relit plus que les messages, et
    plus les ~48 000 jetons de consigne et d'outils (seance 9D : 31 s). Retour arriere : "reprise_consigne": false."""
    reglages = messages[-1].get("contexte") if messages else None
    if not isinstance(reglages, dict) or len(prets) < 2:
        return
    if reglages.get("reprise_consigne") and prets[0].get("role") == "system":
        _marquer(prets[0])
    if reglages.get("reprise"):
        _marquer(prets[-2])


def _marquer(message):
    """La marque prompt_cache_breakpoint sur le dernier texte du message ; le texte envoye ne change pas."""
    contenu = message.get("content")
    if isinstance(contenu, str) and contenu:
        message["content"] = [{"type": "text", "text": contenu, "prompt_cache_breakpoint": {"mode": "explicit"}}]
    elif isinstance(contenu, list):
        texte = next((p for p in reversed(contenu) if p.get("type") == "text"), None)
        if texte:
            texte["prompt_cache_breakpoint"] = {"mode": "explicit"}


def _base(url):
    return url.split("/v1/")[0].rstrip("/")


async def discuter(url, messages, outils, temperature=0.6, reflexion=None):
    base = _base(url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as client:
        modele = (await client.get(f"{base}/v1/models")).json()["data"][0]
        limite = int(modele.get("context_length") or modele.get("max_model_len") or 0)
        prets, images = llm._avec_images(messages)
        # le noyau ne garde pas la reflexion dans l'historique : on ne renvoie au modele que contenu et outils
        prets = [{k: v for k, v in m.items() if k not in ("reasoning", "reasoning_content")} for m in prets]
        _reperer_reprise(messages, prets)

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

        amorce, budget = llm.choisir_amorce(messages, reflexion)
        yield ("reflexion", amorce)

        corps = {"model": modele["id"], "messages": prets, "stream": True,
                 "stream_options": {"include_usage": True}, "temperature": temperature,
                 "max_tokens": max(512, min(budget + 8192, place)), "thinking_budget": min(budget, max(64, place // 2)),
                 "chat_template_kwargs": {"amorce": amorce}}
        if outils:
            corps["tools"] = outils
        # 8o (30/11/2026) : avec la marque de reprise, ninfer ne pose plus son point implicite de fin de requete (sur le
        # message de contexte, qui change a chaque etape : jamais reutilise, il prenait la place des points utiles).
        # Retour arriere : "points_explicites": false.
        if (messages and isinstance(messages[-1].get("contexte"), dict) and messages[-1]["contexte"].get("reprise")
                and messages[-1]["contexte"].get("points_explicites")):
            corps["prompt_cache_options"] = {"mode": "explicit"}

        pensee, texte, appels, usage, attente = "", "", {}, None, ""
        debut_reponse = ""   # le debut de la reponse, retenu tant qu'il peut etre la cloture de ninfer
        affiche = 0   # texte deja affiche ; un appel d'outil reste en texte n'est jamais affiche (_visible)
        filtre = _SansAnglais()   # la reflexion en anglais n'est pas affichee a un utilisateur francais
        dernier_partiel = 0.0
        async with client.stream("POST", f"{base}/v1/chat/completions", json=corps) as rep:
            if rep.status_code != 200:
                # Veille : un reveil rate laisse le modele endormi ; la carte est prise par un autre programme
                if await asyncio.to_thread(moteurs.endormi):
                    raise RuntimeError(moteurs.CARTE_OCCUPEE)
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
                        attente = _sans_phrase_anglaise(attente + morceau)
                        garde = _debut_de_phrase(attente)   # peut-etre le debut de la phrase : attendre la suite
                        if len(attente) > garde:
                            if (montre := filtre.ajouter(attente[:len(attente) - garde])):
                                yield ("reflexion", montre)
                            attente = attente[len(attente) - garde:]
                    if delta.get("content"):
                        morceau = delta["content"]
                        if debut_reponse is not None:   # le debut : peut-etre la cloture anglaise de ninfer
                            morceau, debut_reponse = _debut_de_reponse(debut_reponse + morceau)
                            if morceau is None:
                                continue
                            debut_reponse = None
                        if morceau:
                            texte += morceau
                            if (visible := _visible(texte)) and len(visible) > affiche:
                                yield ("texte", visible[affiche:])
                                affiche = len(visible)
                    for tc in delta.get("tool_calls") or []:
                        a = appels.setdefault(tc.get("index", 0), {"id": tc.get("id") or f"appel_{uuid.uuid4().hex[:12]}",
                                                                   "nom": "", "arguments": ""})
                        f = tc.get("function") or {}
                        a["nom"] += f.get("name") or ""
                        a["arguments"] += f.get("arguments") or ""
                        if time.monotonic() - dernier_partiel > 0.15 and a["nom"]:
                            dernier_partiel = time.monotonic()
                            yield ("appel_partiel", {"nom": a["nom"], "arguments": a["arguments"]})

    if debut_reponse:   # la reponse s'est arretee pendant qu'on attendait
        if (morceau := _debut_de_reponse(debut_reponse, fini=True)[0]):
            texte += morceau
    avant, appel_en_texte, reste = texte.partition(llm.DEBUT_OUTIL)
    if len(avant) > affiche:   # ce qui a ete retenu (peut-etre le debut d'un appel) et n'en etait pas un
        yield ("texte", avant[affiche:])
    if (montre := filtre.ajouter(attente) + filtre.finir()):
        yield ("reflexion", montre)
    pensee = _sans_phrase_anglaise(pensee)
    if usage and usage.get("prompt_tokens") and caracteres >= ETALON_MIN:   # la vraie mesure : la prochaine estimation
        _derniere_mesure.update(jetons=max(1, usage["prompt_tokens"] - llm.vision.JETONS_PAR_IMAGE * len(images)),
                                caracteres=caracteres)
    if usage and usage.get("prompt_tokens"):   # la jauge prend toujours le vrai chiffre
        yield ("memoire", {"jetons": usage["prompt_tokens"] + usage.get("completion_tokens", 0), "limite": limite})
    tool_calls = [{"id": a["id"], "type": "function", "function": {"name": a["nom"], "arguments": a["arguments"] or "{}"}}
                  for _, a in sorted(appels.items()) if a["nom"]]
    if appel_en_texte and not tool_calls:
        # Un outil ajoute par chercher_outil n'est pas declare a ninfer (le debut de la conversation ne change pas) :
        # ninfer laisse alors l'appel en texte, relu comme sur llama.cpp (tri des outils, accord de l'utilisateur du 29/11/2026)
        texte = avant
        tool_calls = [{"id": f"appel_{uuid.uuid4().hex[:12]}", "type": "function",
                       "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)}}
                      for nom, args in llm.lire_appels(llm.DEBUT_OUTIL + reste, llm._types(outils))]
    yield ("fin", {"content": texte.strip(), "reasoning": amorce + pensee, "tool_calls": tool_calls})
