"""Telegram : piloter Agent Local depuis le telephone (12/11/2026).

Le robot (cree par l'utilisateur avec @BotFather) n'obeit qu'a son proprietaire. Tant qu'aucun proprietaire n'est enregistre, la fenetre
d'Agent Local affiche un code a 6 chiffres ; le premier compte qui l'envoie au robot devient le proprietaire
(enregistre dans donnees/telegram.json). Tout autre compte est ignore, sans reponse.
La cle du robot reste dans telegram.env, dans le dossier de secrets (saisie dans l'assistant), jamais dans le code.
Module desactive par defaut (config.json : modules.telegram).
Messages texte = missions ; messages vocaux = transcrits par Whisper (module dictee) puis traites comme du texte
(8p : la transcription a sa propre tache, /stop et les boutons restent lus, /stop l'arrete).
Envoi (8p) : une panne reseau ne leve plus rien ; les notifications passent par une file reessayee 24 h (notifier).
Commandes : /nouvelle (conversation neuve), /stop (arreter la mission).
Reponse au bilan (27/11/2026 ; apres 5 missions de l'utilisateur depuis le 28/11/2026) : « retire 2 et 4 » retire ces lecons au lieu de lancer une mission.
Question unique (27/11/2026) : pendant une mission du telephone, la question part avec un bouton par
choix (prefixe q:, distinct des accords oui:/non:) ; un message ecrit pendant la question en est la reponse.
"""
import asyncio
import json
import os
import secrets
import tempfile
import time
from pathlib import Path

import httpx

import apprentissage
import memoire
import processus
import reglages
from langue import t as tr

ICI = Path(__file__).parent
FICHIER_CLE = reglages.chemin_secret("telegram.env")
FICHIER_PROPRIETAIRE = ICI / "donnees" / "telegram.json"
LONGUEUR_MAX = 4000   # Telegram refuse les messages de plus de 4 096 caracteres
FILE_DUREE, FILE_ATTENTE = 24 * 3600, 30   # 8p (decision de l'utilisateur) : une notification est reessayee 24 h, toutes les 30 s
TRANSCRIPTION_MAX = 180


def _lire_cle():
    if not FICHIER_CLE.is_file():
        return None
    for ligne in FICHIER_CLE.read_text(encoding="utf-8").splitlines():
        if ligne.startswith("TELEGRAM_BOT_TOKEN="):
            return ligne.split("=", 1)[1].strip() or None
    return None


class Telegram:
    def __init__(self, pont):
        self.pont = pont
        modules = pont._config.get("modules", {})
        self.cle = _lire_cle() if modules.get("telegram") is True else None
        self.dictee = pont._config.get("dictee", {}) if modules.get("dictee") is True else None
        self.proprietaire = None
        if FICHIER_PROPRIETAIRE.is_file():
            self.proprietaire = json.loads(FICHIER_PROPRIETAIRE.read_text(encoding="utf-8")).get("proprietaire")
        self.code, self.code_expire = None, 0.0
        if not self.proprietaire:
            self._nouveau_code()
        self._client = None
        self._demandes = {}   # id d'appel -> id du message Telegram portant les boutons
        self._questions = {}  # id de question -> (id du message, choix)
        self._file, self._file_prete = [], asyncio.Event()   # la file d'envoi (8p)
        self._vocal = None    # la transcription en cours (8p : dans sa propre tache, /stop l'arrete)

    def _nouveau_code(self):
        """Code d'appairage a 6 chiffres, valable 10 minutes (version publique : un code qui traine ne sert plus)."""
        self.code, self.code_expire = f"{secrets.randbelow(10**6):06d}", time.time() + 600

    def etat(self):
        if not self.proprietaire and time.time() > self.code_expire:
            self._nouveau_code()
        return {"actif": bool(self.cle), "appaire": bool(self.proprietaire), "code": self.code}

    async def repond(self):
        """Controle de preparation (28/11/2026) : le robot repond-il ? (getMe, une simple question d'identite)."""
        if not self.cle:
            return False
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(f"https://api.telegram.org/bot{self.cle}/getMe")
            return bool(r.json().get("ok"))
        except (httpx.HTTPError, ValueError):
            return False

    # --- envoi -------------------------------------------------------------
    async def _api(self, methode, **params):
        """Un appel a Telegram ; une panne reseau ne leve plus rien (8p : elle laissait l'agent « occupe ») :
        {"ok": False, "reseau": True}."""
        try:
            r = await self._client.post(f"https://api.telegram.org/bot{self.cle}/{methode}", **params)
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            return {"ok": False, "reseau": True, "description": type(e).__name__}

    def _en_file(self, methode, **params):
        """8p : les notifications (reponse d'une mission du telephone, demande perimee, compte rendu, fin longue)
        partent par une file unique, sans jamais faire attendre l'agent ; une panne reseau est reessayee toutes les
        30 s pendant 24 h (FILE_DUREE), puis le message est abandonne et note au journal."""
        if self.cle and self.proprietaire:
            self._file.append((methode, params, time.monotonic() + FILE_DUREE))
            self._file_prete.set()

    def notifier(self, texte):
        for morceau in self._morceaux(texte):
            self._en_file("sendMessage", json={"chat_id": self.proprietaire, "text": morceau})

    async def _vider_file(self):
        """La seule tache qui envoie la file, dans l'ordre d'arrivee (lancee par tourner, avec le client)."""
        while True:
            await self._file_prete.wait()
            while self._file:
                methode, params, limite = self._file[0]
                r = await self._api(methode, **params)
                if r.get("reseau") and time.monotonic() < limite:
                    await asyncio.sleep(FILE_ATTENTE)
                    continue
                self._file.pop(0)
                if r.get("reseau"):   # 24 h sans Telegram : abandonne, et note (sans le texte)
                    memoire.journaliser("telegram__abandon", {"methode": methode}, "non envoye apres 24 h")
            self._file_prete.clear()

    @staticmethod
    def _morceaux(texte):
        texte = texte or tr("telegram_pont.reponse_vide")
        return [texte[i:i + LONGUEUR_MAX] for i in range(0, len(texte), LONGUEUR_MAX)]

    async def envoyer_texte(self, texte, boutons=None):
        if not (self.cle and self.proprietaire and self._client):
            return None
        morceaux = self._morceaux(texte or tr("telegram_pont.reponse_vide"))
        reponse = None
        for i, morceau in enumerate(morceaux):
            donnees = {"chat_id": self.proprietaire, "text": morceau}
            if boutons and i == len(morceaux) - 1:
                lignes = boutons if isinstance(boutons[0], list) else [boutons]   # une ligne, ou une par bouton
                donnees["reply_markup"] = {"inline_keyboard": lignes}
            reponse = await self._api("sendMessage", json=donnees)
        return reponse

    def envoyer_fichier(self, nom, contenu):
        self._en_file("sendDocument", data={"chat_id": self.proprietaire},
                      files={"document": (nom, contenu.encode("utf-8"))})

    async def demander_accord(self, infos):
        """Boutons Autoriser / Refuser sur le telephone ; la fenetre du PC garde aussi les siens."""
        texte = (tr("telegram_pont.agent_local_demande_ton_accord", v1=infos['serveur'], v2=infos['outil'], v3=json.dumps(infos.get('arguments', {}), ensure_ascii=False)[:1500])
                 + (f"\n\n{infos['motif']}" if infos.get("motif") else ""))
        boutons = [{"text": "✓ Autoriser", "callback_data": f"oui:{infos['id']}"},
                   {"text": "✕ Refuser", "callback_data": f"non:{infos['id']}"}]
        if infos.get("toujours"):   # filtre par accords.cible (sas exclu, mail : 8g)   # « Toujours pour ce geste » (29/11/2026)
            boutons.insert(1, {"text": "♾ Toujours", "callback_data": f"tjs:{infos['id']}"})
        if infos.get("mission"):   # 8w : « Autoriser toute la mission » (regle 6, decision du 06/12/2026)
            boutons.insert(0, {"text": tr("telegram_pont.toute_la_mission"), "callback_data": f"mis:{infos['id']}"})
            texte += (tr("telegram_pont.toute_la_mission_plus_aucun")
                      + " ; ".join(infos["mission"].get("a_part", [])) + ".")
        r = await self.envoyer_texte(texte, boutons=boutons)
        if r and r.get("ok"):
            self._demandes[infos["id"]] = r["result"]["message_id"]

    async def accord_donne(self, id_appel, accorde):
        """L'accord a ete donne (au telephone ou au PC) : les boutons disparaissent du message."""
        message = self._demandes.pop(id_appel, None)
        if message and self._client:
            await self._api("editMessageReplyMarkup", json={"chat_id": self.proprietaire, "message_id": message})
            await self.envoyer_texte("✓ autorise" if accorde else "✕ refuse")

    def accord_perime(self, id_appel):
        """Mission finie sans reponse a une demande laissee en attente (L'utilisateur absent) : rien n'a ete fait. Par la file
        (8p) : la fin de mission n'attend jamais Telegram."""
        message = self._demandes.pop(id_appel, None)
        if message:
            self._en_file("editMessageReplyMarkup", json={"chat_id": self.proprietaire, "message_id": message})
            self.notifier(tr("telegram_pont.mission_finie_sans_ta_reponse"))

    async def poser_question(self, infos):
        """La question unique : un bouton par choix (le conseil en premier), ou une reponse ecrite."""
        texte = (f"❓ {infos['question']}" + (f"\n{infos['pourquoi']}" if infos.get("pourquoi") else "")
                 + tr("telegram_pont.touche_un_choix_ou_reponds"))
        boutons = [[{"text": c + (tr("telegram_pont.conseille") if i == 0 else ""), "callback_data": f"q:{infos['id']}:{i}"}]
                   for i, c in enumerate(infos["choix"])]
        r = await self.envoyer_texte(texte, boutons=boutons)
        if r and r.get("ok"):
            self._questions[infos["id"]] = (r["result"]["message_id"], infos["choix"])

    async def question_close(self, id_question, reponse, source):
        """Reponse donnee (telephone ou PC) ou delai passe : les boutons disparaissent."""
        message, _ = self._questions.pop(id_question, (None, None))
        if message and self._client:
            await self._api("editMessageReplyMarkup", json={"chat_id": self.proprietaire, "message_id": message})
            await self.envoyer_texte(tr("telegram_pont.sans_reponse_je_prends", reponse=reponse) if source == "delai"
                                     else tr("telegram_pont.reponse_choisie", reponse=reponse))

    # --- reception ---------------------------------------------------------
    async def tourner(self):
        if not self.cle:
            return
        decalage = 0
        async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=15)) as self._client:
            envoi = asyncio.create_task(self._vider_file())
            try:
                await self._proposer_reprise()
                while True:
                    r = await self._api("getUpdates", json={"offset": decalage, "timeout": 30,
                                                            "allowed_updates": ["message", "callback_query"]})
                    if not r.get("ok"):
                        await asyncio.sleep(10)   # pas d'Internet ou Telegram injoignable : on reessaie
                        continue
                    for maj in r.get("result", []):
                        decalage = maj["update_id"] + 1
                        try:
                            await self._traiter(maj)
                        except Exception as e:
                            await self.pont._signaler({"type": "erreur", "texte": f"Telegram : {e}"})
            finally:
                envoi.cancel()

    async def _traiter(self, maj):
        if "callback_query" in maj:
            q = maj["callback_query"]
            await self._api("answerCallbackQuery", json={"callback_query_id": q["id"]})
            if q["from"]["id"] == self.proprietaire and ":" in q.get("data", ""):
                choix, ident = q["data"].split(":", 1)
                if choix == "q":   # question unique : le bouton porte le numero du choix
                    ident, _, numero = ident.rpartition(":")
                    _, liste = self._questions.get(ident, (None, []))
                    if numero.isdigit() and int(numero) < len(liste):
                        self.pont.repondre_question(ident, liste[int(numero)], "bouton")
                elif choix in ("oui", "non", "tjs", "mis"):
                    self.pont.repondre_autorisation(ident, {"tjs": "toujours", "mis": "mission"}.get(choix, choix == "oui"))
                else:   # reprendre / abandonner une mission interrompue
                    await self._api("editMessageReplyMarkup", json={"chat_id": self.proprietaire,
                                                                    "message_id": q["message"]["message_id"]})
                    if choix == "reprendre":
                        await self.envoyer_texte(tr("telegram_pont.je_reprends_la_mission"))
                        asyncio.create_task(self.pont.reprendre_mission_telephone(int(ident)))
                    else:
                        self.pont.abandonner_mission(int(ident))
                        await self.envoyer_texte(tr("telegram_pont.je_l_abandonne"))
            return
        message = maj.get("message") or {}
        expediteur = (message.get("from") or {}).get("id")
        texte = (message.get("text") or "").strip()
        if not self.proprietaire:   # appairage : le premier qui envoie le bon code devient le proprietaire
            if self.code and self.code in texte and time.time() <= self.code_expire:
                self.proprietaire, self.code = expediteur, None
                FICHIER_PROPRIETAIRE.parent.mkdir(exist_ok=True)
                FICHIER_PROPRIETAIRE.write_text(json.dumps({"proprietaire": expediteur}), encoding="utf-8")
                await self.envoyer_texte(tr("telegram_pont.c_est_fait_je_n"))
                await self.pont._signaler({"type": "telegram", "texte": tr("telegram_pont.telegram_appaire_le_robot_n")})
            return
        if expediteur != self.proprietaire:
            return   # un inconnu : ignore, sans reponse
        if message.get("voice") or message.get("audio"):
            # 8p : la transcription (jusqu'a 3 min) part dans sa propre tache ; la boucle continue de lire /stop et
            # les boutons d'accord pendant ce temps. Un vocal a la fois.
            if self._vocal and not self._vocal.done():
                await self.envoyer_texte(tr("telegram_pont.vocal_en_cours"))
                return
            self._vocal = asyncio.create_task(self._vocal_puis_texte(message.get("voice") or message.get("audio")))
            return
        await self._commande(texte, str(maj["update_id"]))

    async def _vocal_puis_texte(self, fichier):
        await self.envoyer_texte(tr("telegram_pont.message_vocal_recu_je_le"))
        try:
            texte = await self._transcrire(fichier)
        except asyncio.CancelledError:   # /stop pendant la transcription
            await self.envoyer_texte(tr("telegram_pont.transcription_arretee"))
            return
        except Exception:   # tache a part : une erreur ici serait perdue sans un mot a l'utilisateur
            texte = ""
        if not texte:
            await self.envoyer_texte(tr("telegram_pont.je_n_ai_pas_reussi"))
            return
        await self.envoyer_texte(tr("telegram_pont.j_ai_compris", texte=texte))
        await self._commande(texte)

    async def _commande(self, texte, numero=None):
        """Un texte du proprietaire (ecrit, ou transcrit d'un vocal) : commande, reponse au bilan ou mission."""
        if not texte:
            await self.envoyer_texte(tr("telegram_pont.je_ne_sais_traiter_que"))
            return
        if texte == "/file":
            etat = self.pont.file_etat()
            lignes = [f"#{m['id']} · {m['libelle']}" for m in etat.get("missions", [])[:20]]
            await self.envoyer_texte((tr("telegram_pont.departs_suspendus") if etat.get("stop") else "") +
                                     ("\n".join(lignes) or tr("telegram_pont.file_vide")))
        elif texte == "/ajouter" or texte.startswith("/ajouter "):
            consigne = texte[len("/ajouter"):].strip()
            r = self.pont._deposer(consigne, "Telegram", numero, {"telephone": True, "fond": True})
            await self.envoyer_texte(tr("telegram_pont.demande_enregistree", n=r["id"]) if r["ok"] else r["raison"])
        elif texte in ("/start", "/aide"):
            await self.envoyer_texte(tr("telegram_pont.envoie_moi_une_mission_nouvelle"))
        elif texte == "/stop":
            if self._vocal and not self._vocal.done():
                self._vocal.cancel()   # la transcription en cours, et Whisper avec ses programmes
            self.pont.arreter()
            await self.envoyer_texte(tr("telegram_pont.arret_demande"))
        elif texte == "/nouvelle":
            r = self.pont.nouvelle_conversation()
            await self.envoyer_texte(tr("telegram_pont.nouvelle_conversation") if r["ok"] else f"⚠ {r['raison']}")
            await self.pont._signaler({"type": "nouvelle_conversation"})
        elif (numeros := apprentissage.numeros_a_retirer(texte)) is not None:   # reponse au bilan : « retire 2 et 4 »
            await self.envoyer_texte("📘 " + apprentissage.retirer_du_bilan(numeros))
            await self.pont._signaler({"type": "lecons_maj"})
        else:
            asyncio.create_task(self.pont.mission_telephone(texte))

    async def _proposer_reprise(self):
        """Au demarrage : si la derniere mission s'est arretee avant la fin, proposer de la reprendre."""
        mi = self.pont.mission_interrompue() if self.proprietaire else None
        if mi:
            await self.envoyer_texte(tr("telegram_pont.ta_derniere_mission_s_est", v1=mi['quand'][:16].replace('T', ' a '), v2=mi['demande'][:500]),
                                     boutons=[{"text": "▶ Reprendre", "callback_data": f"reprendre:{mi['id']}"},
                                              {"text": "Abandonner", "callback_data": f"abandonner:{mi['id']}"}])

    async def _transcrire(self, fichier):
        infos = await self._api("getFile", json={"file_id": fichier["file_id"]})
        if not infos.get("ok"):
            return ""
        try:
            audio = await self._client.get(f"https://api.telegram.org/file/bot{self.cle}/{infos['result']['file_path']}")
        except httpx.HTTPError:
            return ""
        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
            f.write(audio.content)
        try:   # le lanceur unique (8e) : annule par /stop ou au delai, Whisper et ses programmes sont arretes
            if not self.dictee:
                return ""
            env = {**os.environ, "DICTEE_MODELE": self.dictee.get("modele", "large-v3"),
                   "DICTEE_CARTE": str(self.dictee.get("carte", "")), "DICTEE_LANGUE": self.dictee.get("langue", "fr")}
            r = await processus.lancer_async([self.dictee["python"], str(ICI / "transcrire_vocal.py"), f.name],
                                             TRANSCRIPTION_MAX, env=env)
            return r.stdout.strip() if r.returncode == 0 else ""
        except processus.DelaiDepasse:
            return ""
        finally:
            Path(f.name).unlink(missing_ok=True)
