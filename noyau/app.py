"""Agent Local v2 - application de bureau.

Ouvre l'interface (frontend/index.html) dans sa propre fenetre (pywebview)
et la relie au noyau. Le noyau tourne dans une boucle asyncio a part ;
la fenetre l'appelle par window.pywebview.api.*, le noyau lui repond
par window.agentEvenement(...).
"""
import asyncio
from collections import deque
import base64
import json
import logging
import sqlite3
import file_missions as fm
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import webview

import accords
import aiguillage
import apprentissage
import artefacts
import arriere_plan
import banc
import chauffe
import etats
import competences
import exploration
import filet
import llm
import memoire
import moteurs
import planificateur
import preparation
import procedures
import propositions
import questions
import rapport
import reve
import reglages
import telegram_pont
from agent import Agent, PauseMission
from pupitre_mcp import PupitreMCP

# Les adresses appelees ne sont jamais ecrites dans le journal (29/11/2026 : la cle du robot Telegram, dans l'adresse
# de chaque requete, apparaissait en clair dans app_erreurs.log)
logging.getLogger("httpx").setLevel(logging.WARNING)
import voix
from voix import Voix
from langue import t as tr

# « Je m'absente » (29/11/2026) : dans la demande, ou seul (fenetre ou Telegram). Texte sans accents.
_ABSENT = re.compile(r"\b(je m'?absente|fais[- ]?le sans moi)\b")
_ABSENT_SEUL = re.compile(r"^\W*(je m'?absente|fais[- ]?le sans moi)\W*$")
_ABSENT_BRUT = re.compile(r"\b(?:je m['’]?absente|fais[- ]?le sans moi)\b[\s.,;:!-]*", re.I)   # texte tape, accents
# « Fais ton exploration complete » (29/11/2026) : reconnue par le programme seul, sans le modele
_EXPLORATION_COMPLETE = re.compile(r"^\W*(fais|lance|demarre|commence)\W+(ton |ta |une |l')?exploration complete\W*$")
# « Tu en es ou ? » pendant une mission (8e, 30/11/2026) : le programme repond lui-meme, sans attendre le modele
_OU_EN_ES = re.compile(r"^\W*(alors\W+)?(tu en es ou|ou (en )?es[- ]tu|ou tu en es|t'?en es ou|ca avance|ou ca en est)\W*$")

ICI = Path(__file__).parent
INTERFACE = ICI.parent / "frontend" / "index.html"
DOSSIER_PIECES_JOINTES = Path.home() / "Documents" / tr("app.pieces_jointes")
PIECE_JOINTE_MAX = 50 * 2**20   # octets
# « Je m'absente » clique (ou tape seul) sans mission en cours ne vaut que pour la demande qui suit dans ce delai
# (decision du 30/11/2026, 8h) : ensuite, il retombe tout seul
ABSENT_DELAI = 300   # secondes
FIN_LONGUE = 180   # secondes : au-dela, une mission de la fenetre previent sur Telegram a la fin (L'utilisateur, 28/11/2026)
def rapport_en_tete(texte, rapport):
    """9G (reponse de l'utilisateur du 16/12/2026, Q5 oui) : sur Telegram, le rapport « Prouvé / À confirmer / Raté » passe en tete
    du message, pour se voir sans faire defiler ; ailleurs il reste a la fin de la reponse."""
    return rapport + "\n\n" + texte if texte and rapport else texte


def pour_telegram(reponse, agent):
    """9H (reponses de l'utilisateur du 16/12/2026, Q5 et Q6) : la reponse d'une mission telle qu'elle part sur Telegram. Le
    rapport de la fenetre (a la fin de la reponse) est retire (il y restait, en plus de la
    tete) ; sa version pour Telegram (agent.rapport_telegram : jamais de texte tape ni d'objet de mail, noms seuls apres
    les mails) passe en tete.
    9M (Q2.4) : une reponse directe a sa propre version pour Telegram (programmes ouverts : les noms seulement)."""
    if isinstance(directe := getattr(agent, "directe", None), tuple) and reponse == directe[0]:
        return directe[1]
    rapport = ""
    if reponse and agent.rapport_actions and reponse.endswith("\n\n" + agent.rapport_actions):
        reponse, rapport = reponse[:-len(agent.rapport_actions) - 2], agent.rapport_telegram
    return rapport_en_tete(reponse, rapport)


REPRISE = (tr("app.reprise_apres_interruption_ta_mission"))


class Pont:
    def __init__(self):
        self._fenetre = None
        self._config = reglages.charger()
        llm.ARRET_PROPRE = self._config["llm"].get("relecture_arret_propre", True)   # 8l, point 7
        # 8m, point 5 (decision du 30/11/2026 : 102 °C avec un releve toutes les 10 s et une reprise a 94 °C)
        chauffe.PAS = self._config["llm"].get("chauffe_releve_secondes", chauffe.PAS)
        chauffe.REPRISE = self._config["llm"].get("chauffe_reprise", chauffe.REPRISE)
        if os.environ.get("AGENT_LOCAL_SECOURS") == "1":   # MODE SECOURS (25/11/2026)
            import llm_cloud
            self._config["llm"] = {**self._config["llm"], "url": "cloud:openrouter:" + llm_cloud.cle_et_modele()[1]}
            # Ses mails ne partent jamais dans le cloud (regle du conseiller cloud du 16/11/2026) : pas de messagerie ici.
            for serveur in ("gmail", "yahoo", "cloud"):
                self._config["mcp_servers"].pop(serveur, None)
            self._config["consigne_systeme"] = (self._config.get("consigne_systeme") or tr(
                "consigne.systeme", prenom="{prenom}", sortie="{sortie}")) + (
                " MODE SECOURS : le modele local n'est pas disponible ; tu tournes sur un modele puissant "
                "dans le cloud et tu le remplaces au mieux, avec tous tes outils. Chaque etape coute un peu d'argent : "
                "va droit au but, regroupe tes actions. Ne recopie jamais de mot de passe, de numero de carte ou de "
                "compte dans tes messages. La messagerie (Gmail, Yahoo) n'est pas disponible dans ce mode.")
        self._boucle = asyncio.new_event_loop()
        self._pupitre = PupitreMCP(self._config["mcp_servers"], self._config["autorisations"])
        self._agent = None
        self._attentes = {}          # id d'appel -> Future de l'autorisation
        self._question = None        # question unique en attente : {id, futur, choix} (27/11/2026)
        self._tampon = []            # morceaux de flux en attente d'envoi
        self._avancement = {}        # pour « tu en es ou ? » : debut, titres du plan, etapes cochees, ce que fait le modele
        self._dernier_envoi = 0.0
        self._voix = None
        self._occupe, self._planifiee, self._en_cours = False, None, None
        self._pause_mission = None
        self._suivantes = []         # guidage arrive apres la reponse finale : (id, texte), demande suivante
        self._suite_locale = None
        self._suite_telephone = None   # guidage jamais lu d'une mission du telephone : sa mission suivante
        self._file = self._suivi_file = self._travail = None
        self._depart_file = None
        self._relectures = deque()
        self._fond = None            # relecture, exploration ou reve, en arriere-plan (27 et 28/11/2026)
        self._a_explorer = None      # indices de la derniere mission : une exploration est a faire (28/11/2026)
        self._explore_neuf = None    # l'exploration de ce temps calme a-t-elle note du neuf ? (reve, 29/11/2026)
        self._reve_dit = None        # « pas de reve » deja dit pour ce temps calme
        self._derniere_activite = time.monotonic()   # mission, travail de fond, moteur (cycle et banc : 10 min apres)
        # fin de la derniere mission (29/11/2026) : l'exploration (3 min) et le reve (6 min) se
        # comptent depuis elle, jamais depuis le clavier ni la souris, ni depuis la fin d'un travail de fond
        self._fin_mission = time.monotonic()
        self._jauge_quand = 0.0   # derniere mise a jour de la jauge de chauffe au repos (au plus 1 fois par minute)
        chauffe.brancher(self._signaler)
        self._proposition = None
        self._autonome, self._accords_auto, self._refus_auto, self._quitter = False, [], [], False   # mode autonome (26/11)
        # « Je m'absente » (29/11/2026) : meme regime que les missions sans l'utilisateur, jusqu'a la fin de la mission ou
        # « Je suis la » ; les demandes restees ouvertes (Telegram) et leur appel (pour « Toujours »)
        self._absent, self._evt_absent, self._appels_ouverts, self._en_attente_ids = False, None, {}, set()
        self._absent_depuis = None   # heure (monotonic) du clic « Je m'absente » ; delai : ABSENT_DELAI
        # 8w (decision du 06/12/2026, regle 6) : « Autoriser toute la mission », donne au premier geste qui
        # demande un accord ; vaut jusqu'a la fin de la mission (et sa suite 8f), tombe au Stop
        self._accord_mission = False
        self._rapports_vus = set()   # jours dont le rapport du soir a ete regarde depuis le lancement (8h)
        self._telegram, self._telephone, self._artefacts_tel = None, False, []   # pilotage par Telegram (12/11/2026)
        # lus par etat(), qui peut repondre avant la fin du branchement (Internet coupe : 30 s d'attente depassees)
        self._preparation = None
        threading.Thread(target=self._tourner, daemon=True).start()

    # --- boucle du noyau ---------------------------------------------------
    def _tourner(self):
        asyncio.set_event_loop(self._boucle)
        self._voix = Voix({**self._config.get("voix", {}), "active": self._config["modules"].get("voix") is True},
                          self._pousser)
        voix.ADRESSES_UTILISATEUR.update(preparation.adresses_utilisateur(self._config.get("mcp_servers", {})))
        self._boucle.create_task(self._voix.ouvrier())
        self._boucle.create_task(self._voix.preparer())   # Henri injoignable : Ludvig pret avant la 1re demande
        self._fin, pret = asyncio.Event(), asyncio.Event()
        self._vie = self._boucle.create_task(self._vie_du_pupitre(pret))
        self._boucle.run_until_complete(pret.wait())
        agent = Agent(self._config, self._pupitre, self._signaler, self._demander, self._questionner)
        # l'agent n'est visible (etat() : « pret ») qu'une fois tout ce qu'etat() lit en place (12/12/2026)
        if os.environ.get("AGENT_LOCAL_SECOURS") != "1":
            self._file = fm.File()
            self._file.restaurer()
        self._agent = agent
        import langue
        competences.installer_exemples(langue.code())   # premier lancement : fiches d'exemple
        # la fenetre a pu s'ouvrir avant la fin du branchement (Internet coupe : Gmail et Yahoo tardent a echouer) :
        # elle recoit alors le vrai nombre d'outils ici (12/12/2026)
        self._pousser([{"type": "outils_branches", "serveurs": self._serveurs()}])
        planificateur.recaler_manquees()
        # un banc coupe net (plantage) a pu laisser sa seance : effacee seulement si son origine est prouvee (9N),
        # jamais rien d'autre ; un reste garde est dit dans la fenetre
        if (reste := banc.effacer_dossier()):
            self._pousser([{"type": "banc", "etat": "reste", "texte": reste}])
        filet.nettoyer()   # copies de securite : 7 jours au plus, 5 Go au plus
        self._boucle.create_task(self._surveiller_taches())
        self._telegram = telegram_pont.Telegram(self)
        self._boucle.create_task(self._telegram.tourner())
        self._boucle.create_task(self._controle_preparation())
        self._boucle.create_task(asyncio.to_thread(competences.indexer_cartes))   # indication par le sens (01/12/2026)
        if os.environ.get("AGENT_LOCAL_SECOURS") != "1":   # la porte pour n8n (26/11/2026), pas en mode secours
            if self._config.get("modules", {}).get("n8n"):   # et seulement avec le module n8n
                self._boucle.create_task(self._ouvrir_porte_n8n())
            self._actualiser_file()
            self._boucle.call_soon(self._prochain)
        self._boucle.run_forever()

    async def _ouvrir_porte_n8n(self):
        try:
            self._porte = await arriere_plan.demarrer(self)
        except Exception as e:
            await self._signaler({"type": "erreur", "texte": f"Porte n8n (port {arriere_plan.PORT}) indisponible : {e}"})

    async def _vie_du_pupitre(self, pret):
        """Branche les MCP, attend la fermeture de la fenetre, puis les referme. Chaque serveur a sa propre tache, qui
        l'ouvre et le referme elle-meme (la bibliotheque MCP l'exige) : voir PupitreMCP._vie_serveur."""
        debut = time.monotonic()
        await self._pupitre.brancher()
        try:   # 9M (Q3.3) : la duree du demarrage des serveurs, lue par le rapport du soir ; jamais un obstacle
            memoire.journaliser("demarrage__branchement", {"total": round(time.monotonic() - debut, 1),
                                                           "serveurs": self._pupitre.branchements}, "mesure")
        except Exception:
            pass
        pret.set()
        await self._fin.wait()
        await self._pupitre.debrancher()

    def _fermer(self):
        """Appele a la fermeture de la fenetre : referme proprement les MCP (et donc le navigateur de l'agent)."""
        async def attendre():
            self._quitter = True
            if self._travail and not self._travail.done():
                self._travail.cancel()
                await asyncio.gather(self._travail, return_exceptions=True)
            self._fin.set()
            await self._vie
        try:
            asyncio.run_coroutine_threadsafe(attendre(), self._boucle).result(timeout=15)
        except Exception:
            pass
        self._boucle.call_soon_threadsafe(self._boucle.stop)
        # Decision de l'utilisateur du 25/11/2026 : fermer la fenetre libere aussi les cartes graphiques. On n'arrete QUE le
        # modele d'Agent Local, jamais un autre modele de l'ordinateur (moteurs.arreter ne connait que le sien).
        # Depuis le 26/11/2026 : ninfer OU llama.cpp, selon le moteur en service (voir moteurs.py).
        if os.environ.get("AGENT_LOCAL_SECOURS") != "1":
            try:
                moteurs.arreter()
            except Exception:
                pass

    def _pousser(self, evenements):
        """Seule porte vers la fenetre (evenements de l'agent, voix, accords, moteur). Une erreur d'affichage n'en sort
        jamais (12/12/2026) : pywebview relevait en Python l'erreur du JavaScript, prise pour une panne du modele, et la
        mission s'arretait. Elle est notee dans la sortie d'Agent Local ; la mission continue."""
        if not (self._fenetre and evenements):
            return
        try:
            self._fenetre.evaluate_js(f"window.agentEvenement && window.agentEvenement({json.dumps(evenements)})")
        except Exception as e:
            logging.getLogger("agent_local.fenetre").warning(
                "affichage impossible (%s) : %s", ", ".join(str(ev.get("type")) for ev in evenements), str(e)[:300])

    def _suivre_avancement(self, ev):
        a, genre = self._avancement, ev["type"]
        if genre == "debut_mission":
            self._avancement = {"debut": time.monotonic(), "titres": [], "cochees": set(), "fait": "réfléchit"}
        elif genre == "plan":
            a["titres"], a["cochees"] = list(ev.get("etapes") or []), set()
        elif genre == "etape" and not ev.get("echec"):
            a.setdefault("cochees", set()).add(ev.get("numero"))
        elif genre in ("reflexion", "texte"):
            a["fait"] = "réfléchit" if genre == "reflexion" else "écrit sa réponse"
        elif genre == "resultat_outil" and ev.get("etat"):   # 8q : l'etat de chaque geste, fixe par le programme
            a.setdefault("gestes", {}).setdefault(ev["etat"], 0)
            a["gestes"][ev["etat"]] += 1

    def _ou_en_es(self):
        """La reponse du programme a « tu en es ou ? » : etape du plan, outil en cours et depuis quand. Hors mission
        (8m) : le bilan de la derniere mission si elle s'est arretee sans finir (panne, geste promis, etapes), sinon
        None (la demande va au modele)."""
        if not self._occupe:
            return self._agent.bilan_mission_morte() if self._agent else None
        def duree(s):
            s = int(s)
            return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"
        a, maintenant = self._avancement, time.monotonic()
        morceaux = [f"⏳ Où j'en suis (réponse du programme, la mission continue) : mission en cours depuis "
                    f"{duree(maintenant - a.get('debut', maintenant))}."]
        moteur = self._agent._moteur if self._agent else None   # releve au debut de la mission (9B : nom du modele)
        if moteur in moteurs.LOCAUX:
            morceaux.append(f"Modèle : {moteurs.nom_modele(moteur)} ({moteurs.NOMS[moteur]}).")
        titres, cochees = a.get("titres") or [], a.get("cochees") or set()
        if titres:
            suivante = next((i for i in range(1, len(titres) + 1) if i not in cochees), None)
            morceaux.append(f"Plan : {len(cochees & set(range(1, len(titres) + 1)))} étape(s) sur {len(titres)} faite(s)"
                            + (f" ; en cours : « {titres[suivante - 1]} »." if suivante else "."))
        en_cours = sorted(((debut, cle) for cle, debut in self._agent.pupitre.en_cours.values()), reverse=True) \
            if self._agent else []
        if self._attentes:
            morceaux.append("J'attends ta réponse à une demande d'accord.")
        elif self._question:
            morceaux.append("J'attends ta réponse à ma question.")
        elif en_cours:
            morceaux.append("Outil en cours : " + ", ".join(f"{cle} depuis {duree(maintenant - debut)}"
                                                           for debut, cle in en_cours) + ".")
        else:
            morceaux.append(f"Aucun outil en cours : le modèle {a.get('fait', 'réfléchit')}.")
        if a.get("gestes"):
            morceaux.append(f"Gestes : {etats.en_mots(a['gestes'])}.")
        return " ".join(morceaux)

    async def _signaler(self, ev):
        self._suivre_avancement(ev)
        # La voix suit la reponse ecrite du chef, phrase par phrase.
        if ev["type"] == "texte" and not ev.get("agent"):
            self._voix.ajouter(ev["texte"])
        elif ev["type"] in ("appel_outil", "reponse", "erreur") and not ev.get("agent"):
            self._voix.terminer()
        elif ev["type"] == "debut_mission":
            self._voix.vider()
        elif ev["type"] == "guidage_pris" and self._telephone and self._telegram:
            await self._telegram.envoyer_texte("✓ Pris en compte : j'ajuste la suite.")
        elif ev["type"] == "duree_annoncee" and self._telephone and self._telegram:   # la duree annoncee (28/11/2026)
            await self._telegram.envoyer_texte(ev["texte"])
        elif ev["type"] == "question" and ev.get("etat") == "posee":   # la question est aussi dite a voix haute
            self._voix.ajouter(ev["question"])
            self._voix.terminer()
        # Les morceaux de pensee/texte sont regroupes (~10 envois/s) pour garder la fenetre fluide.
        if ev["type"] in ("reflexion", "texte"):
            self._tampon.append(ev)
            if time.monotonic() - self._dernier_envoi < 0.1:
                return
        else:
            self._tampon.append(ev)
        if self._telephone and ev["type"] == "artefact":   # renvoye au telephone en fin de mission
            self._artefacts_tel.append(ev["id"])
        lot, self._tampon = self._tampon, []
        self._dernier_envoi = time.monotonic()
        self._pousser(lot)

    def _sans_utilisateur(self):
        return self._autonome or self._absent

    async def _d_office(self, appel, mission=False):
        self._accords_auto.append(f"{appel.get('serveur')} › {appel.get('outil')}")
        qui = "Accord de mission" if mission else "Mission autonome" if self._autonome else "Tu es absent"
        await self._signaler({"type": "refus_auto", "outil": appel["outil"],
                              "texte": f"{qui} : {appel.get('serveur')} › {appel['outil']} autorise d'office."})
        return True

    async def _demander(self, appel):
        # Garde-fou 11 (version publique) : pendant une tache planifiee ou une mission de n8n, personne ne surveille ;
        # aux niveaux Prudent et Equilibre, toute demande d'accord est refusee d'office
        if self._agent and self._agent.tache_planifiee and self._agent.auth.get("taches_planifiees_lecture_seule"):
            self._refus_auto.append(f"{appel.get('serveur')} › {appel.get('outil')}")
            await self._signaler({"type": "refus_auto", "outil": appel["outil"],
                                  "texte": tr("app.tache_planifiee_action_necessitant_ton")})
            return False
        # SANS L'UTILISATEUR (decision du 26/11/2026 ; « Je m'absente », 29/11/2026) : une mission lancee sans lui (tache
        # planifiee, n8n), ou pendant qu'il s'est absente, ne s'arrete plus sur les accords : tout passe d'office (le
        # filet et la marche arriere restent), SAUF ce que l'agent marque « accord_utilisateur » (le sas, l'envoi d'un mail) :
        # l'accord est demande sur Telegram ET dans la fenetre, et la mission continue sans attendre (« attente ») ;
        # la reponse de l'utilisateur, si elle arrive pendant la mission, est lue au point sur suivant (agent.decision_tardive).
        if self._sans_utilisateur() and not appel.get("accord_utilisateur"):
            return await self._d_office(appel)
        # 8w : l'accord de mission reprend ce meme regime, l'utilisateur present : ce qui porte accord_utilisateur (sas, mail, publier un
        # workflow...) ou a_part (logiciels, registre, arret force, suppression aux cibles calculees) garde sa fenetre
        if self._accord_mission and not appel.get("accord_utilisateur") and not appel.get("a_part"):
            return await self._d_office(appel, mission=True)
        if self._config["llm"].get("accord_de_mission", True) and not self._sans_utilisateur() \
                and not appel.get("accord_utilisateur") and not appel.get("a_part") and self._agent:
            appel = {**appel, "mission": self._agent.resume_de_mission()}
        ident = appel["id"]
        futur = self._boucle.create_future()
        self._attentes[ident], self._appels_ouverts[ident] = futur, appel
        # 8g : l'utilisateur absent, la fenetre n'ouvre aucune demande qui attend un clic (une ligne dans le fil)
        await self._signaler({"type": "demande_autorisation", **appel, "absent": self._sans_utilisateur()})
        telephone = (self._telephone or self._sans_utilisateur()) and self._telegram
        if telephone:
            await self._telegram.demander_accord(appel)
        try:
            if not self._sans_utilisateur():   # l'utilisateur devant l'ecran : sa reponse, ou son depart (« Je m'absente »)
                parti = asyncio.ensure_future(self._evt_absent.wait()) if self._evt_absent else None
                await asyncio.wait({futur} | ({parti} if parti else set()), return_when=asyncio.FIRST_COMPLETED)
                if parti:
                    parti.cancel()
                if futur.done():
                    self._fermer_demande(ident)
                    if telephone:
                        await self._telegram.accord_donne(ident, futur.result())
                    return futur.result()
                if not appel.get("accord_utilisateur"):   # il vient de partir : le regime sans lui s'applique
                    self._fermer_demande(ident)
                    await self._signaler({"type": "autorisation", "id": ident, "accordee": True})
                    return await self._d_office(appel)
                if not telephone and self._telegram:
                    await self._telegram.demander_accord(appel)
        except asyncio.CancelledError:   # mission arretee pendant l'attente
            self._fermer_demande(ident)
            raise
        futur.add_done_callback(lambda f, i=ident: self._decision_tardive(i, f))
        self._en_attente_ids.add(ident)
        return "attente"

    def _fermer_demande(self, ident):
        self._attentes.pop(ident, None)
        self._appels_ouverts.pop(ident, None)
        self._en_attente_ids.discard(ident)

    def _decision_tardive(self, ident, futur):
        """L'utilisateur a repondu (Telegram ou fenetre) a une action laissee en attente : l'agent la lira au point sur."""
        if self._attentes.get(ident) is not futur:
            return
        appel = self._appels_ouverts.get(ident) or {}
        self._fermer_demande(ident)
        if futur.cancelled():
            return
        accorde = futur.result()
        nom = f"{appel.get('serveur')} › {appel.get('outil')}"
        if not accorde:   # dit dans le compte rendu de fin de mission
            self._refus_auto.append(nom)
        if self._agent:
            self._agent.decision_tardive(ident, accorde)
        self._pousser([{"type": "autorisation", "id": ident, "accordee": accorde}])   # la fenetre d'accord se ferme
        if self._telegram:
            self._boucle.create_task(self._telegram.accord_donne(ident, accorde))

    async def _demandes_perimees(self):
        """Fin de mission : les demandes restees sans reponse sont closes (rien n'a ete fait), dans la fenetre et sur
        Telegram ; la reponse finale les a deja listees."""
        for ident in list(self._en_attente_ids):
            futur = self._attentes.get(ident)
            self._fermer_demande(ident)
            if futur and not futur.done():
                futur.cancel()
            await self._signaler({"type": "autorisation", "id": ident, "accordee": False, "perimee": True})
            if self._telegram:
                self._telegram.accord_perime(ident)   # par la file d'envoi (8p) : jamais d'attente ici

    def je_m_absente(self):
        """« Je m'absente » (decision du 29/11/2026, regle 6) : la mission en cours, ou la suivante si elle
        arrive dans les 5 minutes (ABSENT_DELAI, 8h), passe dans le regime des missions sans lui, jusqu'a la fin de
        cette mission ou « Je suis la »."""
        self._boucle.call_soon_threadsafe(self._passer_absent, True)
        return {"ok": True}

    def je_suis_la(self):
        self._boucle.call_soon_threadsafe(self._passer_absent, False)
        return {"ok": True}

    def _passer_absent(self, actif):
        self._absent, self._absent_depuis = actif, (time.monotonic() if actif else None)
        if self._evt_absent:
            (self._evt_absent.set if actif else self._evt_absent.clear)()
        self._pousser([{"type": "absent", "actif": actif}])

    def _absent_perime(self):
        """« Je m'absente » clique sans mission en cours depuis plus d'ABSENT_DELAI (jamais pendant une mission : il vaut
        alors jusqu'a sa fin)."""
        return self._absent_depuis is not None and time.monotonic() - self._absent_depuis > ABSENT_DELAI

    # --- accords permanents : « Toujours pour ce geste » (29/11/2026) ---
    def accords_lister(self):
        return accords.lister()

    def accords_retirer(self, id_accord):
        return {"ok": accords.retirer(id_accord)}

    async def _questionner(self, infos):
        """La question unique (decision du 27/11/2026, MISSION_QUESTION.md) : attend la premiere reponse, bouton
        ou texte libre, de la fenetre ou du telephone (si la mission vient de Telegram). Sans reponse en 10 minutes :
        (None, "delai"), et l'agent prend son conseil. Ce n'est PAS un accord : _demander reste a part, inchange."""
        futur = self._boucle.create_future()
        self._question = {"id": infos["id"], "futur": futur, "choix": infos["choix"]}
        telephone = self._telephone and self._telegram
        reponse, source = None, "delai"
        try:
            if telephone:
                await self._telegram.poser_question(infos)
            try:
                reponse, source = await asyncio.wait_for(asyncio.shield(futur), timeout=questions.DELAI)
            except asyncio.TimeoutError:
                pass
            return reponse, source
        finally:
            self._question = None
            if telephone:
                await self._telegram.question_close(infos["id"], reponse or infos["choix"][0], source)

    def repondre_question(self, id_question, texte, source="bouton"):
        """Reponse a la question unique (bouton de la fenetre ou de Telegram, ou texte libre) : la premiere l'emporte."""
        q, texte = self._question, " ".join(str(texte or "").split())
        if not q or q["id"] != id_question or q.get("repondue") or not texte:
            return {"ok": False, "raison": "Aucune question en attente."}
        q["repondue"] = True   # tout de suite : une seconde reponse (PC ou telephone) est refusee
        self._boucle.call_soon_threadsafe(
            lambda: q["futur"].done() or q["futur"].set_result((texte, "bouton" if source == "bouton" else "libre")))
        return {"ok": True, "reponse_question": True}

    async def _mission(self, texte, tache=None, telephone=False, procedure=None, conversion=None, externe=None):
        self._occupe, self._planifiee = True, tache
        if not self._travail:
            await self._abandonner_fond()
        self._autonome, self._accords_auto, self._refus_auto = bool(tache or externe), [], []
        self._agent.tache_planifiee = bool(tache or externe)   # garde-fou 11 public : personne ne surveille
        # 8w : l'accord de mission ne passe qu'a la suite d'une question de la meme mission (8f)
        self._accord_mission = self._accord_mission and not (tache or externe) and self._agent is not None \
            and self._agent._question_ouverte(texte, False, procedure) is not None
        self._evt_absent = asyncio.Event()
        if self._absent and not (tache or externe) and self._absent_perime():
            self._passer_absent(False)   # clique il y a plus de 5 minutes : ne vaut pas pour cette demande (8h)
        if not (tache or externe) and _ABSENT.search(competences._simple(texte)):
            self._passer_absent(True)
        elif self._absent:
            self._evt_absent.set()
        self._en_cours = asyncio.current_task()   # ce que le bouton Stop interrompt
        pause = None if conversion else PauseMission()
        self._pause_mission = pause
        reponse, annulee, debut = None, False, time.monotonic()
        suivi = self._suivi_file
        suspendue = incident = False
        compteur = chauffe.commencer("mission")   # la chauffe de la 3090 pendant la mission (29/11/2026)
        self._agent.compteur_chauffe = compteur   # 9M : ses pauses sont retirees du temps du modele (chronometre)
        try:
            await self._signaler({"type": "debut_mission", "texte": texte, "pause_possible": pause is not None,
                                  "planifiee": tache["titre"] if tache else (f"n8n : {externe}" if externe else None),
                                  "telephone": telephone})
            if conversion:
                self._proposition = None
                definition = await self._agent.proposer_procedure(conversion)
                self._proposition = {"id": uuid4().hex, "nom": conversion["nom"], "definition": definition}
                await self._signaler({"type": "procedure_proposee", **self._proposition})
                return None
            # 8g (seance 14.4) : « Fais-le sans moi. Liste... » avait ete lu « fais ce que tu proposais » ; la phrase
            # sert seulement a passer en mode absent, le modele ne recoit que la demande elle-meme
            demande = (f"[Tache planifiee : {tache['titre']}] {texte}" if tache else
                       f"[Mission automatique lancee par n8n : {externe}] {texte}" if externe else
                       _ABSENT_BRUT.sub("", texte).strip() or texte)
            reponse = await self._agent.mission(demande, pause=pause, procedure=procedure,
                                                autonome=self._autonome or self._absent,
                                                exterieur=bool(externe))   # le sas : demande de n8n = drapeau leve
            if suivi and reponse is None:
                indisponible = not await asyncio.to_thread(moteurs.actif) or await asyncio.to_thread(moteurs.endormi)
                raise fm.Suspension("moteur" if indisponible else "interrompue")
        except fm.Suspension:
            suspendue = True
            raise
        except asyncio.CancelledError:
            if self._quitter and suivi:
                suspendue = True
                raise fm.Suspension("interrompue")
            annulee, self._accord_mission = True, False   # 8w : Stop, l'accord de mission tombe
            self._agent._panne()   # reparation 8b : une demande redonnee apres un arret n'est pas une correction
            if not conversion:
                for ligne in self._agent.apres_arret():   # 8p : un geste coupe par Stop est « a confirmer »
                    await self._signaler({"type": "a_verifier", "texte": ligne})
                    if telephone and self._telegram:
                        self._telegram.notifier(ligne)
                self._agent._ajouter({"role": "assistant", "content": "(Mission arretee a la demande de l'utilisateur.)"})
            await self._signaler({"type": "erreur", "texte": "Mission arretee a ta demande."})
        except Exception as e:
            incident = True
            self._agent._panne()   # une erreur hors du modele (outil, programme) non plus
            if not conversion:
                raise
            await self._signaler({"type": "erreur", "texte": f"Proposition de procédure : {e}"})
        finally:
            try:   # 8p : rien ici ne doit empecher l'agent de redevenir libre
                await self._demandes_perimees()
            except Exception as e:
                await self._signaler({"type": "erreur", "texte": f"Demandes en attente non closes : {e}"})
            autonome_fini, absent_fini = self._autonome, self._absent and not self._autonome
            accords_faits, refus = self._accords_auto, self._refus_auto
            titre = tache["titre"] if tache else externe
            # guidage jamais lu (la mission a fini avant) : demande suivante ; mission annulee : jete (L'utilisateur, 27/11/2026)
            restants = (pause.restants() if pause else []) + self._suivantes
            self._suivantes = []
            self._pause_mission, self._en_cours = None, None
            suite_prete = bool(restants) and not (annulee or suspendue or incident)
            # la suite (guidage jamais lu) part juste apres : l'agent reste pris, rien d'autre ne passe entre les deux
            self._planifiee, self._autonome = None, False
            self._agent.tache_planifiee = False
            if suivi:
                m = suivi.m
                if suspendue or incident:
                    if suspendue:
                        attente = getattr(self._agent, "_attente", 0)
                        if isinstance(attente, (float, int)):
                            suivi.d["attente"] = suivi.d.get("attente", 0) + attente + (pause.attendu if pause else 0)
                    self._accord_mission = False
                    if restants:
                        self._agent._ajouter_consigne("\n".join(t for _, t in restants))
                    if self._absent:
                        self._passer_absent(False)
                elif annulee:
                    self._file.finir(m, "annulee", fm.motif_annulation(suivi.d), duree=time.monotonic()-debut)
                else:
                    bilan = "Vérifiée" if self._agent.mission_reussie(reponse) else "À contrôler"
                    m.update(bilan=bilan, ecoule=time.monotonic()-debut)
                    self._file.finir(m, "cloture", bilan=bilan, duree=m["ecoule"])
                    m["clos"] = True
            self._derniere_activite = self._fin_mission = time.monotonic()
            await self._signaler({"type": "fin_mission", "differee": suspendue or incident, "file":bool(suivi)})
            self._boucle.create_task(asyncio.to_thread(competences.indexer_cartes))   # une fiche a pu changer
            await self._fin_chauffe(compteur)
            if not conversion and isinstance(ligne := self._agent.ligne_temps, str) and ligne:   # 9M (Q1.2) : fenetre
                await self._signaler({"type": "temps_ligne", "texte": ligne})
            if not (conversion or suspendue or incident or annulee):
                # la trace d'une mission reussie devient un exemple (programme seul, tous modes ; 27/11/2026)
                if not procedure:
                    try:
                        self._agent.garder_exemple(reponse)
                    except Exception as e:   # ne doit jamais gacher la fin d'une mission
                        await self._signaler({"type": "erreur", "texte": f"Exemple non garde : {e}"})
                if not annulee:   # le bibliothecaire compte ce qui a servi (une mission arretee par l'utilisateur ne compte pas)
                    try:
                        self._agent.noter_usages(reponse)
                    except Exception as e:
                        await self._signaler({"type": "erreur", "texte": f"Comptage du bibliothecaire non fait : {e}"})
                # le cycle part apres 5 missions de l'utilisateur (fenetre ou Telegram) ; ne comptent pas : voie rapide, reponse
                # directe (9M), n8n, taches planifiees (autonome), mission arretee ; les temoins ne passent pas ici
                if not annulee and not autonome_fini and self._agent._voie not in aiguillage.COURTES:
                    apprentissage.compter_mission()
                # l'exploration se fera 5 min apres, meme si la mission n'a rien appris (regle de l'utilisateur du 27/11/2026)
                self._a_explorer = exploration.indices(self._agent.historique[self._agent._debut_du_fil() or 0:])
                self._explore_neuf = None
                self._lancer_relecture(reponse, autonome_fini)
            if absent_fini:
                self._passer_absent(False)
            if not (suspendue or incident) and (autonome_fini or absent_fini) and self._telegram:   # compte rendu sur le telephone (26/11/2026)
                entete = f"🤖 Mission automatique terminée ({titre})" if autonome_fini else "🚶 Mission terminée sans toi"
                self._telegram.notifier(   # par la file d'envoi, reessayee 24 h (8p)
                    f"{entete} :\n\n{pour_telegram(reponse, self._agent) or '⚠ arrêtée sans réponse (voir la fenêtre)'}"
                    + (f"\n\nAutorisé d'office : {', '.join(dict.fromkeys(accords_faits))}" if accords_faits else "")
                    + (f"\n\nRefusé (sans ton accord) : {', '.join(dict.fromkeys(refus))}" if refus else ""))
            duree = time.monotonic() - debut
            if (not (suspendue or incident) and not conversion and not autonome_fini and not absent_fini and not telephone and not annulee and self._telegram
                    and duree >= FIN_LONGUE):
                self._prevenir_fin(reponse, duree)
            if restants and not (suspendue or incident):
                ids, suite = [i for i, _ in restants], "\n".join(t for _, t in restants)
                await self._signaler({"type": "guidage_jete" if annulee else "guidage_suivant", "ids": ids})
                if annulee and telephone and self._telegram:
                    await self._telegram.envoyer_texte("✗ Ton message n'a pas été pris en compte (mission annulée).")
                elif suite_prete and telephone:   # repart vers le telephone apres l'envoi de la reponse
                    self._suite_telephone = suite
                elif suite_prete:
                    self._suite_locale = suite
        return reponse

    def _prevenir_fin(self, reponse, duree):
        """La duree annoncee, partie 2 (28/11/2026) : une mission lancee depuis la fenetre a dure
        plus de FIN_LONGUE ; l'utilisateur est peut-etre loin, un court message part sur Telegram. Si la mission a lu ses mails,
        le contenu de la reponse ne part pas."""
        minutes, secondes = divmod(int(duree), 60)
        temps = f"{minutes} min {secondes:02d}"
        if not reponse:
            texte = f"⚠ Mission arrêtée sans réponse après {temps} : voir la fenêtre."
        elif self._agent.serveurs_utilises() & {"gmail", "yahoo"}:
            texte = f"✓ Mission terminée ({temps}) : la réponse est dans la fenêtre."
        else:
            resume = " ".join(pour_telegram(reponse, self._agent).split())   # 9H : jamais le rapport de la fenetre
            texte = f"✓ Mission terminée ({temps}) : {resume[:300]}{'…' if len(resume) > 300 else ''}"
        self._telegram.notifier(texte)   # par la file d'envoi (8p) : la fin de mission n'attend jamais Telegram

    # --- travail de fond : relecture de fin de mission, exploration OU reve (decisions de l'utilisateur des 27 et 28/11/2026) ---
    # Une seule tache de fond a la fois, un seul moyen de l'arreter (_abandonner_fond) : la demande de l'utilisateur passe avant.
    async def _fin_chauffe(self, compteur, montrer=True):
        """Le compteur de chauffe ferme et range (chauffe.py) ; sa ligne dans le fil a la fin d'une mission. Un rate ici
        ne gache jamais la fin d'une mission ni d'un travail de fond."""
        try:
            ligne = chauffe.finir(compteur, secours=os.environ.get("AGENT_LOCAL_SECOURS") == "1")
        except Exception as e:
            ligne = f"🌡 Chauffe : relevé non rangé ({e})."
        if ligne and montrer:
            await self._signaler({"type": "chauffe_ligne", "texte": ligne})

    async def _jauge_chauffe(self):
        """La jauge de la fenetre au repos (L'utilisateur, 29/11/2026) : au plus une fois par minute, rien pendant le travail du
        modele (le releve du travail la tient a jour), en veille de ninfer, moteur absent ou mode secours."""
        if (chauffe.au_travail_maintenant() or time.monotonic() - self._jauge_quand < chauffe.PAS_REPOS
                or os.environ.get("AGENT_LOCAL_SECOURS") == "1"):
            return
        self._jauge_quand = time.monotonic()
        if (await asyncio.to_thread(moteurs.actif) not in moteurs.LOCAUX
                or await asyncio.to_thread(moteurs.endormi)):
            await self._signaler({"type": "chauffe", "repos": True})
            return
        await chauffe.relever_une_fois()

    def _lancer_fond(self, travail, evenement):
        async def tourner():
            compteur = chauffe.commencer(evenement)   # releve range, montre seulement dans le bilan du cycle
            try:
                await travail()
                await self._signaler({"type": "lecons_maj"})
            except asyncio.CancelledError:
                await self._signaler({"type": evenement, "etat": "abandon"})
                raise
            except Exception as e:   # un rate ici ne doit rien gacher (ex. : 3090 reprise par un autre programme)
                await self._signaler({"type": evenement, "etat": "erreur", "texte": str(e)})
            finally:
                self._derniere_activite = time.monotonic()
                await self._fin_chauffe(compteur, montrer=False)
        self._fond = self._boucle.create_task(tourner())

    def _lancer_relecture(self, reponse, autonome):
        """Apres la reponse et une fois l'agent libre : la relecture tourne a part. Mission autonome (tache planifiee,
        n8n) ou mode secours (chaque appel au cloud coute) : relecture seulement si la mission a rate."""
        # voie rapide de l'aiguillage (27/11/2026) : relecture seulement si la mission a rate, comme sans l'utilisateur
        if (self._agent._precedente or {}).get("panne"):   # moteur en panne : rien a relire (29/11/2026)
            return
        prep = self._agent.preparer_relecture(
            reponse, seulement_si_ratee=autonome or os.environ.get("AGENT_LOCAL_SECOURS") == "1"
            or self._agent._voie in aiguillage.COURTES)
        if prep:
            # Réserver cette tranche avant la demande suivante, même dans la même conversation.
            self._agent._relu[prep["conversation"]] = prep["fin"]
            self._relectures.append(prep)

    def _relire_si_libre(self):
        if (self._quitter or self._occupe or not self._relectures
                or (self._fond and not self._fond.done())):
            return

        async def relire():
            while self._relectures and not self._occupe and not self._quitter:
                prep = self._relectures[0]
                try:
                    await self._agent.relire(prep)
                    prep["appliquee"] = True
                except Exception:
                    # Une relecture ratée n'est jamais rejouée : elle bloquerait la file et l'exploration.
                    prep["appliquee"] = True
                    raise
                finally:
                    # Une annulation avant l'écriture laisse la tranche en tête.
                    if prep.get("appliquee"):
                        self._relectures.popleft()
        self._lancer_fond(relire, "apprentissage")

    async def _explorer_si_calme(self):
        """L'exploration du terrain (MISSION_EXPLORATION.md) : une mission a fini, 3 min sans demande depuis sa fin,
        aucune tache planifiee dans les 5 min, modele LOCAL du chef en service ET eveille (la reveiller ou reprendre une
        3090 prise ailleurs : jamais pour cela), jamais en mode secours. Sans terrain nouveau, aucun appel au modele. Le
        reve suit l'exploration si elle a note du neuf (_explore_neuf) ; la veille de ninfer (8 min) vient apres."""
        if (self._a_explorer is None or self._occupe or (self._fond and not self._fond.done())
                or time.monotonic() - self._fin_mission < exploration.APRES):
            return
        if os.environ.get("AGENT_LOCAL_SECOURS") == "1":
            self._a_explorer = None
            return
        if planificateur.mission_prevue_avant(exploration.ECART_TACHE):
            return   # reste a faire
        moteur = await asyncio.to_thread(moteurs.actif)
        if moteur not in moteurs.LOCAUX or await asyncio.to_thread(moteurs.endormi) or self._occupe:
            return   # reste a faire, sans rien reveiller
        perimetre = self._perimetre()
        indices, self._a_explorer = self._a_explorer, None
        await asyncio.to_thread(exploration.relever_plan, perimetre)   # plan des dossiers : 1 fois par jour, sans modele
        terrains = await asyncio.to_thread(exploration.a_explorer, indices, perimetre)
        if not terrains:
            self._explore_neuf = False   # rien de nouveau a explorer : pas de reve apres (L'utilisateur, 29/11/2026)
        elif not self._occupe:
            async def explorer_puis_noter():
                notes = await exploration.explorer(self._config["llm"]["url"], terrains, perimetre, self._signaler)
                self._explore_neuf = bool(notes)   # coupee par une demande : reste None, pas de reve
            self._lancer_fond(explorer_puis_noter, "exploration")

    def _perimetre(self):
        return {"zones": self._agent.auth.get("zones_interdites", []),
                "personnels": self._agent.auth.get("dossiers_personnels", []),
                "exclus": [str(DOSSIER_PIECES_JOINTES), str(banc.DOSSIER_ESSAI)]}

    async def _exploration_complete(self):
        """« Fais ton exploration complete » (29/11/2026) : tous les terrains restants en une fois,
        tout de suite, avec les regles de l'exploration normale (exploration.explorer, complete=True). Locale seulement ;
        jamais pendant une mission ; une demande de l'utilisateur la coupe (tache de fond unique). Renvoie la raison d'un refus,
        ou None (lancee : l'avancement arrive par les evenements)."""
        if os.environ.get("AGENT_LOCAL_SECOURS") == "1" or self._config["llm"]["url"].startswith("cloud:"):
            return "L'exploration complète reste sur ton PC : pas en mode secours."
        if self._agent is None or self._occupe or getattr(self, "_bascule", False):
            return "Une mission ou un changement de moteur est en cours : redemande l'exploration complète ensuite."
        await self._abandonner_fond()   # ta demande passe avant la relecture, l'exploration courte ou le reve
        if await asyncio.to_thread(moteurs.actif) not in moteurs.LOCAUX:
            return "Le modèle local ne répond pas : l'exploration complète ne peut pas partir."
        perimetre = self._perimetre()
        await asyncio.to_thread(exploration.relever_plan, perimetre)   # plan des dossiers : 1 fois par jour au plus
        terrains = await asyncio.to_thread(exploration.a_explorer, {"chemins": [], "texte": ""}, perimetre)
        if not terrains:
            return "Rien de nouveau à explorer : je connais déjà tout ton ordinateur."
        self._a_explorer = None
        self._lancer_fond(lambda: exploration.explorer(self._config["llm"]["url"], terrains, perimetre, self._signaler,
                                                       complete=True), "exploration")
        return None

    async def _controle_preparation(self):
        """Le controle de preparation (MISSION_PREPARATION_PASSATION.md) : le programme seul, a part, verifie les
        branchements qui se cassent en silence ; une ligne dans le fil, un message Telegram seulement s'il y a un
        probleme. Rien n'est repare."""
        problemes, cloud_joignable = await asyncio.to_thread(preparation.controler, self._config,
                                                             dict(self._pupitre.etats))
        telegram_repond = await self._telegram.repond()
        if not self._telegram.cle:
            problemes.append("Telegram non configuré")
        elif not telegram_repond:
            problemes.append("Telegram ne répond pas")
        problemes = preparation.internet_coupe(problemes, cloud_joignable, telegram_repond)
        self._preparation = preparation.ligne(problemes)
        await self._signaler({"type": "preparation", "texte": self._preparation})
        if problemes and telegram_repond:
            await self._telegram.envoyer_texte(f"Agent Local : {self._preparation}")

    def _calme(self, secondes):
        """Rien ne tourne (mission, tache de fond, exploration a faire) depuis au moins `secondes`."""
        return (not self._occupe and not (self._fond and not self._fond.done()) and self._a_explorer is None
                and time.monotonic() - self._derniere_activite >= secondes)

    def _agent_temoin(self):
        """Banc d'essai (accord explicite de l'utilisateur du 28/11/2026) : une instance a part du meme chef, le temps d'un
        temoin, qui n'ecrit rien dans le carnet, ne montre rien dans la fenetre et refuse toute demande d'accord."""
        async def muet(_evenement):
            pass

        async def refuser(_appel):
            return False
        return Agent(self._config, self._pupitre, muet, refuser, None,
                     temoin={"serveurs": banc.SERVEURS, "dossier": str(banc.SEANCE)})   # 9N : sa seance seule

    async def _banc_si_calme(self):
        """Le banc d'essai (MISSION_BANC_ESSAI.md) : seulement apres un changement, 10 min de calme, aucune tache
        planifiee dans les 10 min, jamais en mode secours, modele LOCAL du chef en service et aucun autre programme
        sur la 3090 (L'utilisateur, 28/11/2026). Le clavier ne compte plus (L'utilisateur, 29/11/2026 : le banc ne pilote pas l'ecran).
        Sinon il attend le prochain moment libre."""
        if not self._calme(banc.CALME) or os.environ.get("AGENT_LOCAL_SECOURS") == "1":
            return
        origine = await asyncio.to_thread(banc.changement)
        if not origine or planificateur.mission_prevue_avant(banc.ECART_TACHE):
            return
        moteur = await asyncio.to_thread(moteurs.actif)
        if moteur not in ("ninfer", "llama"):   # 9B (L'utilisateur, 12/12/2026) : jamais sous Qwen4, remis a plus tard ; le banc
            return                              # juge les propositions pour les deux modeles, sur Qwen3.8
        if not await asyncio.to_thread(banc.carte_libre, await asyncio.to_thread(moteurs.endormi)) or self._occupe:
            return
        proposition = origine == "proposition"   # en essai : garde si tout reussit, annule tout seul sinon
        self._lancer_fond(lambda: banc.passer(self._agent_temoin, moteur, self._signaler, self._config["llm"]["url"],
                                              origine, annuler=propositions.annuler if proposition else None,
                                              garder=propositions.valider if proposition else None), "banc")

    async def _rever_si_inactif(self):
        """Le reve (MISSION_REVE.md) : peu apres l'exploration du temps calme, si elle a note du neuf (decision de l'utilisateur du
        29/11/2026), aucun travail en cours, aucune tache planifiee dans les 20 min, modele LOCAL d'Agent Local en service
        et eveille (sinon la 3090 est prise ailleurs ou rendue : rien, sans erreur), jamais en mode secours. La pause de
        la chauffe s'applique (llm.discuter). Sinon, une ligne dit pourquoi, une fois par temps calme."""
        if (self._occupe or (self._fond and not self._fond.done()) or self._a_explorer is not None
                or os.environ.get("AGENT_LOCAL_SECOURS") == "1" or planificateur.mission_prevue_avant(reve.ECART_TACHE)):
            return
        if not reve.du(self._explore_neuf):
            if self._explore_neuf is False and self._reve_dit != self._fin_mission:
                self._reve_dit = self._fin_mission
                await self._signaler({"type": "reve", "etat": "rien",
                                      "texte": "💤 Pas de rêve : l'exploration n'a rien noté de nouveau."})
            return
        if await asyncio.to_thread(moteurs.actif) not in moteurs.LOCAUX or await asyncio.to_thread(moteurs.endormi) \
                or self._occupe:
            return
        self._explore_neuf = None   # un reve par exploration
        self._lancer_fond(lambda: reve.rever(self._config["llm"]["url"], self._signaler), "reve")

    async def _abandonner_fond(self):
        """Attendre l'arrêt du travail de fond. La relecture interrompue garde sa place."""
        tache, self._fond = self._fond, None
        if tache and not tache.done():
            tache.cancel()
            _, attente = await asyncio.wait({tache}, timeout=10)
            if attente:
                self._fond = tache
                raise TimeoutError("Le travail de repos ne s’est pas encore arrêté.")

    async def _envoyer_bilan(self):
        """Bilan du cycle (apres 5 missions de l'utilisateur) sur Telegram, ecrit par le programme. Les lecons ne sont marquees
        comme presentees que si l'envoi a reussi (sinon elles figureront dans le bilan suivant)."""
        texte, ids = apprentissage.preparer_bilan()
        envoi = await self._telegram.envoyer_texte(texte) if self._telegram else None
        if not (envoi and envoi.get("ok")):
            return "Telegram indisponible : bilan non envoye, les lecons attendent le prochain."
        apprentissage.marquer_bilan(ids)
        await self._signaler({"type": "lecons_maj"})
        return texte

    def lecons_lister(self):
        return apprentissage.lister()

    def lecon_retirer(self, id_lecon):
        return self._changer_lecon(apprentissage.retirer, id_lecon)

    def lecon_remettre(self, id_lecon):
        return self._changer_lecon(apprentissage.remettre, id_lecon)

    def lecon_garder(self, id_lecon):   # souvenir a revoir : l'utilisateur le garde (memoire a dependances, 29/11/2026)
        return self._changer_lecon(apprentissage.garder, id_lecon)

    @staticmethod
    def _changer_lecon(action, id_lecon):
        try:
            return {"ok": True, "texte": action(int(id_lecon))}
        except (ValueError, OSError) as e:
            return {"ok": False, "texte": str(e)}

    def mission_externe(self, texte, titre):
        """Une mission confiee par n8n (porte arriere_plan.py) : mission AUTONOME, compte rendu sur Telegram."""
        return self._lancer_mission(texte, externe=titre)

    def montrer(self):
        if self._fenetre:
            self._fenetre.show()
            self._fenetre.restore()

    async def mission_telephone(self, texte):
        """Une mission envoyee depuis Telegram : meme chemin qu'une mission tapee au PC, puis la reponse et les
        artefacts repartent vers le telephone. Pendant la question unique d'une mission du telephone, le message ecrit
        est la reponse a cette question, pas une nouvelle mission."""
        if self._question and self._telephone:
            self.repondre_question(self._question["id"], texte, "libre")
            return
        simple = competences._simple(" ".join(str(texte or "").split()))
        if _ABSENT_SEUL.match(simple) or (self._occupe and not self._autonome and _ABSENT.search(simple)):
            self._passer_absent(True)
            await self._telegram.envoyer_texte(
                "🚶 D'accord : je ne te demande plus rien, sauf l'envoi d'un mail et les actions risquées après un "
                "contenu extérieur (ici, avec des boutons). Ça dure jusqu'à la fin de la mission"
                + (" en cours." if self._occupe else " suivante."))
            return
        if _EXPLORATION_COMPLETE.match(simple):
            raison = await self._exploration_complete()
            await self._telegram.envoyer_texte(f"⚠ {raison}" if raison else
                                               "🗺 Exploration complète lancée : le résumé s'affichera dans la fenêtre du PC.")
            return
        if _OU_EN_ES.match(simple) and (bilan := self._ou_en_es()):   # 8e/8m : reponse du programme, sans le modele
            await self._telegram.envoyer_texte(bilan)
            return
        if self._occupe and self._telephone and self._pause_mission is not None:   # guidage depuis le telephone
            r = await self._guider(texte)
            await self._telegram.envoyer_texte(
                "📝 Reçu : la mission se termine, ce sera ta demande suivante." if r.get("etat") == "suivante" else
                "📝 Reçu : je le lirai après ta réponse à la demande d'accord." if r.get("apres_accord") else
                "📝 Reçu : je le prends en compte au prochain moment sûr." if r["ok"] else f"⚠ {r['raison']}")
            return
        if self._occupe:
            await self._telegram.envoyer_texte("Mission en cours. Utilise /ajouter suivi du texte, ou /stop.")
            return
        r = self._lancer_mission(texte, telephone=True)
        if not r["ok"]:
            await self._telegram.envoyer_texte(r["raison"])

    async def _mission_du_telephone(self, texte):
        self._telephone, self._artefacts_tel, self._suite_telephone = True, [], None
        try:
            reponse = await self._mission(texte, telephone=True)
            if not reponse and await asyncio.to_thread(moteurs.endormi):   # reveil rate : 3090 prise ailleurs
                reponse = "⚠ " + moteurs.CARTE_OCCUPEE
            # par la file d'envoi (8p) : une coupure de Telegram ne perd plus la reponse, elle part a son retour (24 h)
            self._telegram.notifier(pour_telegram(reponse, self._agent)
                                    or "⚠ La mission s'est arretee sans reponse (voir la fenetre du PC).")
            extensions = {"code": ".txt", "html": ".html"}
            for id_a in dict.fromkeys(self._artefacts_tel):
                a = artefacts.lire(id_a)
                nom = re.sub(r'[<>:"/\\|?*]', "_", a["titre"] or "artefact") + extensions.get(a["type"], ".md")
                self._telegram.envoyer_fichier(nom, a["contenu"])
        finally:
            self._telephone = False

    async def _surveiller_taches(self):
        """Toutes les 30 secondes : lance la premiere tache planifiee arrivee a echeance, si l'agent est libre ; sinon,
        regarde si le moment est venu d'explorer (5 min), de rever (8 min), de faire le cycle (apres 5 missions de
        l'utilisateur) ou de passer le banc d'essai (apres un changement) ; une seule tache de fond a la fois. Cycle et banc
        attendent 10 min de calme : ils ne tombent jamais dans la suite d'une mission (relecture, exploration, reve,
        veille)."""
        while True:
            await asyncio.sleep(30)
            try:
                await self._jauge_chauffe()
            except Exception:
                pass   # la jauge ne doit jamais arreter la surveillance des taches
            if self._file:
                try:
                    for t in planificateur.echues():
                        self._deposer(t["consigne"], "Agenda", f"{t['id']}/{t['prochaine']}",
                                      {"tache": {k:v for k,v in t.items() if k != "dernier_resultat"}, "fond": True})
                    self._prochain()
                except Exception as e:
                    await self._signaler({"type":"erreur", "texte":"Échéance indisponible : "+type(e).__name__})
            if self._occupe or not self._agent:
                continue
            if self._absent and self._absent_perime():   # aucune demande dans les 5 minutes : il retombe (8h)
                self._passer_absent(False)   # le bandeau de la fenetre disparait
            # le rapport de defauts du soir (8h) : a 21 h 30, et les soirs manques des 7 derniers jours au premier
            # passage apres le lancement ; programme seul, la carte n'est jamais reveillee
            try:
                for chemin in await asyncio.to_thread(rapport.ecrire_les_manquants, self._config.get("rapports"),
                                                      None, self._rapports_vus):
                    jour = datetime.strptime(Path(chemin).stem, "%Y-%m-%d")   # un soir manque est rattrape (8h)
                    rattrape = "" if jour.date() == datetime.now().date() else ", soir manqué rattrapé"
                    await self._signaler({"type": "rapport_du_soir", "texte":
                                          f"📝 Rapport de défauts du {jour:%d/%m/%Y}{rattrape} écrit : {chemin}"})
            except Exception as e:
                await self._signaler({"type": "erreur", "texte": f"Rapport du soir non écrit : {e}"})
            try:
                echues = [] if self._file else planificateur.echues()
                if echues:
                    t = echues[0]
                    self._occupe = True
                    try:
                        reponse = await self._mission(t["consigne"], tache=t)
                        planificateur.marquer_executee(t, reponse)
                    finally:
                        self._occupe = False
                    await self._signaler({"type": "taches_maj"})
                else:
                    self._relire_si_libre()
                    await self._explorer_si_calme()
                    await self._rever_si_inactif()   # ne part pas tant que l'exploration tourne
                    if apprentissage.cycle_du() and self._calme(banc.CALME):
                        # le cycle : la decision du conseiller sur les propositions (2 appels au plus, jamais en mode
                        # secours ; acceptee = en essai, verifiee ensuite par le banc), puis le bilan
                        if os.environ.get("AGENT_LOCAL_SECOURS") != "1":
                            await asyncio.to_thread(propositions.decider)
                        await self._envoyer_bilan()
                        apprentissage.cycle_fait()    # le compteur repart a zero (les lecons non envoyees attendent)
                    await self._banc_si_calme()
            except Exception as e:
                await self._signaler({"type": "erreur", "texte": f"Planificateur : {e}"})

    # --- fonctions appelees par la fenetre ---------------------------------
    def _serveurs(self):
        return [{"nom": n, "etat": e, "outils": [{"nom": o["outil"], "niveau": o["niveau"]}
                                                 for o in self._pupitre.outils.values() if o["serveur"] == n]}
                for n, e in self._pupitre.etats.items()]

    def etat(self):
        for _ in range(300):                      # attend le branchement des MCP (30 s max)
            if self._agent:
                break
            time.sleep(0.1)
        return {"pret": self._agent is not None, "modele": self._config["llm"]["url"], "serveurs": self._serveurs(),
                "moteur": None if os.environ.get("AGENT_LOCAL_SECOURS") == "1" else moteurs.actif(),
                "moteurs_installes": moteurs.installes(),
                # controle de preparation (None tant qu'il tourne : la ligne arrive alors par un evenement)
                "preparation": self._preparation, "absent": self._absent}

    # --- moteur du chef : ninfer ou llama.cpp ---
    # Le lanceur charge le moteur choisi dans les Reglages ; ce bouton change de moteur pour la session en cours,
    # quand les deux sont installes. Il n'arrete jamais un moteur qu'Agent Local n'a pas lance.
    def moteur_etat(self):
        return {"actif": moteurs.actif(), "bascule": getattr(self, "_bascule", False), "veille": moteurs.endormi()}

    def changer_moteur(self, nom):
        if os.environ.get("AGENT_LOCAL_SECOURS") == "1":
            return {"ok": False, "raison": "Pas de moteur local en mode secours."}
        if self._occupe:
            return {"ok": False, "raison": "Une mission est en cours : attends sa fin pour changer de moteur."}
        if getattr(self, "_bascule", False):
            return {"ok": False, "raison": "Un changement de moteur est deja en cours."}
        if moteurs.actif() == "qwen4" or nom not in ("ninfer", "llama"):   # 9B : Qwen4 se choisit au lancement seulement
            return {"ok": False, "raison": "llama.cpp n'a que Qwen3.8 : pour changer de modèle, quitte Agent Local et "
                                          "choisis Qwen3.8 dans la fenêtre du lancement."}
        self._bascule, self._occupe = True, True   # aucune mission ni tache planifiee pendant le chargement

        def travail():
            ok, cle = False, "moteur.echec"
            try:
                asyncio.run_coroutine_threadsafe(self._abandonner_fond(), self._boucle).result(timeout=15)
                ok, cle = moteurs.basculer(nom)
            except Exception:
                pass
            finally:
                self._bascule, self._occupe = False, False
                self._boucle.call_soon_threadsafe(self._prochain)
                self._derniere_activite = time.monotonic()
            self._pousser([{"type": "moteur", "etat": "pret" if ok else "erreur", "actif": moteurs.actif(),
                            "texte": tr("app." + cle.replace(".", "_"), nom=moteurs.NOMS.get(nom, nom))}])
        self._pousser([{"type": "moteur", "etat": "chargement", "actif": None,
                        "texte": tr("app.moteur_chargement", nom=moteurs.NOMS.get(nom, nom))}])
        threading.Thread(target=travail, daemon=True).start()
        return {"ok": True}

    def envoyer(self, texte):
        q = self._question   # pendant la question unique, le texte envoye est la reponse (pas une nouvelle mission)
        if q:
            return self.repondre_question(q["id"], texte, "libre")
        simple = competences._simple(" ".join(str(texte or "").split()))
        if _ABSENT_SEUL.match(simple) or (self._occupe and not self._autonome and _ABSENT.search(simple)):
            return {**self.je_m_absente(), "absent": True}
        if _EXPLORATION_COMPLETE.match(simple):
            raison = asyncio.run_coroutine_threadsafe(self._exploration_complete(), self._boucle).result(timeout=120)
            return {"ok": True, "commande": True} if raison is None else {"ok": False, "raison": raison}
        if _OU_EN_ES.match(simple) and (bilan := self._ou_en_es()):   # 8e/8m : reponse du programme, hors conversation
            asyncio.run_coroutine_threadsafe(self._signaler({"type": "ou_en_es", "texte": bilan}), self._boucle)
            return {"ok": True, "commande": True}
        if self._absent and self._occupe and not self._autonome:   # l'utilisateur ecrit : il est revenu
            self.je_suis_la()
        if self._occupe and self._pause_mission is not None and not self._autonome:   # guidage (27/11/2026)
            return asyncio.run_coroutine_threadsafe(self._guider(texte), self._boucle).result(timeout=10)
        return self._lancer_mission(texte)

    async def _guider(self, texte):
        """Guidage (MISSION_GUIDAGE.md) : un message de l'utilisateur pendant SA mission (fenetre ou telephone ; jamais une
        mission sans lui) est lu au prochain point sur, a la fin du fil. Il ne repond jamais a une demande d'accord.
        Si la reponse finale est deja partie, il devient la demande suivante."""
        pause = self._pause_mission
        if pause is None or self._autonome:
            return {"ok": False, "raison": "Une mission est deja en cours."}
        ident = uuid4().hex[:12]
        if pause.guider(ident, texte):
            return {"ok": True, "guidage": ident, "etat": "attente", "apres_accord": bool(self._attentes)}
        self._suivantes.append((ident, texte))
        return {"ok": True, "guidage": ident, "etat": "suivante"}

    # 9K. Les appels JS viennent de threads pywebview, n8n et Telegram sont déjà sur la boucle.
    def _sur_boucle(self, fonction, *args):
        try:
            boucle = asyncio.get_running_loop()
        except RuntimeError:
            boucle = None
        if boucle is self._boucle:
            return fonction(*args)

        async def faire():
            return fonction(*args)
        return asyncio.run_coroutine_threadsafe(faire(), self._boucle).result(timeout=15)

    def file_etat(self):
        if not self._file:
            return {"disponible": False}
        return {"disponible": True, "stop": self._file.stop(), "missions": self._file.liste()}

    def _actualiser_file(self):
        self._pousser([{"type": "file_maj"}])

    def file_ajouter(self, texte, cle, piece=None):
        """Le bouton dédié ne répond jamais à une question ni à un accord."""
        if not isinstance(cle, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,90}", cle):
            return {"ok": False, "raison": "Identifiant de dépôt invalide."}
        options = {}
        if piece:
            try:
                j = self.joindre_fichier(piece["nom"], piece["contenu"], cle)
                if not j["ok"]:
                    return j
                options["piece"] = j["chemin"]
                options["empreinte"] = fm.piece(j["chemin"])
                texte = (texte.strip() or "Voici une pièce jointe.") + f"\n\n[Pièce jointe : {j['chemin']}]"
            except (ValueError, KeyError, TypeError, OSError):
                return {"ok": False, "raison": "Impossible de conserver cette pièce jointe."}
        return self._sur_boucle(self._deposer, texte, "PC", cle, options)

    def _deposer(self, texte, origine, cle=None, options=None, conversation=None):
        if not self._file or not self._agent:
            return {"ok": False, "raison": "File locale indisponible."}
        options = dict(options or {})
        options["ressources"] = sorted(fm.ressources(texte))
        try:
            recu = self._file.ajouter(texte, origine, cle, options, conversation)
        except ValueError as e:
            return {"ok": False, "raison": str(e)}
        except (OSError, sqlite3.Error):
            return {"ok": False, "raison": "Enregistrement impossible. Garde ta demande et réessaie."}
        if not recu.get("deja"):
            self._actualiser_file()
            self._prochain()
        return recu

    def file_commande(self, ident, version, action):
        return self._sur_boucle(self._commande_file, ident, version, action)

    def _commande_file(self, ident, version, action):
        if not self._file:
            return {"ok": False, "raison": "File locale indisponible."}
        try:
            if action in ("bloquer", "continuer"):
                self._file.stop(action == "bloquer")
            else:
                courant = self._suivi_file
                preparation = self._depart_file
                if preparation and preparation["id"] == ident and action in ("annuler", "suspendre"):
                    if preparation["version"] != version:
                        raise ValueError("La demande a changé.")
                    self._file.commande(ident, version, "suspendre")
                    preparation["arret"] = "annulee" if action == "annuler" else "suspendue"
                elif courant and courant.m["id"] == ident and action == "annuler":
                    if courant.m["version"] != version or not self._en_cours:
                        raise ValueError("Mission déjà en fin de traitement.")
                    self._en_cours.cancel()
                else:
                    if action == "ecran":
                        if not any(t["id"] == ident and t["etat"] == "ecran" for t in self._file.liste()):
                            raise ValueError("Aucune demande d’écran en attente.")
                        if self._occupe or self._file.stop() or not (temoin := fm.bureau()):
                            raise ValueError("Attends que le bureau et la file soient disponibles.")
                        self._file.commande(ident, version, "reprendre")
                        self._prochain((ident, temoin))
                    else:
                        self._file.commande(ident, version, action)
                    if courant and courant.m["id"] == ident and action == "suspendre":
                        courant.suspendre = "suspendue"
                        for cle, futur in list(self._attentes.items()):
                            if not futur.done() and cle not in self._en_attente_ids:
                                futur.set_result(False)
                        courant.m["version"] += 1
                        if self._pause_mission and self._pause_mission.en_pause:
                            self._pause_mission.reprendre("")
            self._actualiser_file()
            self._prochain()
            return {"ok": True}
        except (ValueError, sqlite3.Error) as e:
            return {"ok": False, "raison": str(e) if isinstance(e, ValueError) else "File indisponible."}

    def _prochain(self, main=None):
        if self._quitter or self._occupe or not self._file or not self._agent:
            return
        try:
            m = self._file.prendre()
        except sqlite3.Error:
            self._pousser([{"type": "erreur", "texte": "File indisponible. Demandes conservées."}])
            return
        if m:
            self._occupe = True
            self._depart_file = m
            if m["conversation"] is not None and m["conversation"] != self._agent.conversation:
                m["reouvrir"] = True
            if main and m["id"] == main[0]:
                m["temoin"] = main[1]
            self._travail = self._boucle.create_task(self._traiter(m))
            self._actualiser_file()

    async def _traiter(self, m=None, texte="", options=None):
        """Seul chemin de travail. Ne céder la place qu'après la dernière utilisation du contexte."""
        self._suite_telephone = None
        self._suite_locale = None
        try:
            await self._abandonner_fond()
            if m:
                opts = m["options"]
                if m.get("arret"):
                    self._file.finir(m, m["arret"], "Avant le départ")
                    return
                if opts.get("piece"):
                    try:
                        intacte = await asyncio.to_thread(fm.piece, opts["piece"]) == opts["empreinte"]
                    except OSError:
                        intacte = False
                    if m.get("arret"):
                        self._file.finir(m, m["arret"], "Avant le départ")
                        return
                    if not intacte:
                        self._file.finir(m, "ressource", "Pièce absente ou modifiée")
                        return
                suivi = fm.Suivi(self._file, m)
                suivi.temoin = m.get("temoin")
                if not opts.get("direct") or suivi.reprise or m.get("reouvrir"):
                    self._accord_mission = False
                    self._passer_absent(False)
                    self._agent._precedente = None
                    if m["conversation"] is None:
                        self._agent.nouvelle_conversation()
                    else:
                        self._agent.reprendre_conversation(m["conversation"])
                    if suivi.reprise:
                        self._agent._relu[m["conversation"]] = m["debut"]
                    await self._signaler({"type": "conversation_reprise", "messages": self._affichage(), "file":m["id"]})
                if m.get("arret"):
                    self._file.finir(m, m["arret"], "Avant le départ")
                    return
                self._depart_file = None
                if not suivi.reprise:
                    self._file.rattacher(m, self._agent.conversation, len(self._agent.historique))
                    if opts.get("redemarrage") and self._telegram:
                        self._telegram.notifier(f"N° {m['id']} · Premier départ après redémarrage.")
                self._suivi_file = self._agent._suivi_file = suivi
                texte = m["texte"]
                options = {k: opts[k] for k in ("telephone", "externe", "tache") if k in opts}
            if options.get("telephone"):
                await self._mission_du_telephone(texte)
            else:
                await self._mission(texte, **options)
            if m and m.get("clos"):
                self._file.finir(m, "terminee", bilan=m["bilan"], duree=m["ecoule"])
                if m["options"].get("tache"):
                    self._pousser([{"type":"taches_maj"}])
        except fm.Suspension as attente:
            etat = str(attente)
            if etat == "ecran" and m["options"].get("tache"):
                motif = "Non fait · écran en attente de ton accord"
                self._file.finir(m, "erreur", motif, bilan=motif, duree=time.monotonic()-self._suivi_file.temps)
                self._pousser([{"type":"taches_maj"}])
                if self._telegram:
                    self._telegram.notifier(f"Tâche n° {m['id']} · {motif}. Relance-la depuis le PC.")
                return
            motif = {"prete": "Contrôle n8n différé", "ecran": "Donne la main depuis le PC", "ressource": "Fichier réservé",
                     "moteur": "Vérifie le moteur puis reprends"}.get(etat, "Au point de reprise")
            self._file.finir(m, etat, motif, duree=time.monotonic()-self._suivi_file.temps)
            message = f"N° {m['id']} · {motif}"
            self._pousser([{"type":"mission_differee", "texte":message}])
            if self._telegram and m["origine"] == "Telegram" and etat != "prete":
                self._telegram.notifier(message)
        except Exception as e:
            if m and not m.get("clos"):
                self._file.finir(m, "interrompue", "Incident à contrôler avant reprise")
            await self._signaler({"type":"erreur", "texte":"Mission interrompue : " + type(e).__name__})
        finally:
            if self._suivi_file:
                lectures = getattr(self._agent, "_d_avance", {})
                if isinstance(lectures, dict):
                    for lecture in lectures.values():
                        lecture.cancel()
                    await asyncio.gather(*lectures.values(), return_exceptions=True)
                    lectures.clear()
            self._depart_file = None
            self._suivi_file = self._agent._suivi_file = None
            self._occupe = False
            self._travail = None
            self._actualiser_file()
            if not self._quitter:
                suite = self._suite_telephone or self._suite_locale
                if suite:
                    r = self._lancer_mission(suite, telephone=bool(self._suite_telephone))
                    if not r["ok"]:
                        self._pousser([{"type":"erreur", "texte":r["raison"]}])
                self._prochain()
                self._relire_si_libre()

    def _lancer_mission(self, texte, **options):
        return self._sur_boucle(self._immediate, texte, options)

    def _immediate(self, texte, options):
        if not self._agent:
            return {"ok": False, "raison": "Agent Local démarre encore."}
        if self._occupe:
            return {"ok": False, "raison": "Mission en cours. Utilise Ajouter à la file."}
        if self._file and self._file.stop():
            return {"ok": False, "raison": "Départs suspendus. Reprends la file ou ajoute une demande."}
        if self._file and not (options.get("conversion") or options.get("procedure")):
            externe = bool(options.get("externe"))
            origine = "n8n" if externe else "Telegram" if options.get("telephone") else "PC"
            direct = not externe and not self._file.suivie(self._agent.conversation)
            return self._deposer(texte, origine, None, dict(options, direct=direct, fond=externe),
                                 self._agent.conversation if direct else None)
        self._occupe = True
        self._travail = self._boucle.create_task(self._traiter(None, texte, options))
        return {"ok": True}

    def joindre_fichier(self, nom, contenu_base64, cle=None):
        """Le trombone : enregistre la piece jointe dans Documents\\Pieces jointes (dossier que l'outil
        fichiers du chef sait lire) et renvoie son chemin, que la fenetre ajoute au message."""
        donnees = base64.b64decode(contenu_base64.split(",", 1)[-1])
        if len(donnees) > PIECE_JOINTE_MAX:
            return {"ok": False, "raison": tr("app.fichier_trop_gros_plus_de", v1=PIECE_JOINTE_MAX // 2**20)}
        propre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(nom).name).strip(" .") or "piece-jointe"
        DOSSIER_PIECES_JOINTES.mkdir(parents=True, exist_ok=True)
        if cle is not None and not re.fullmatch(r"[a-zA-Z0-9_-]{8,90}", cle):
            return {"ok":False, "raison":"Dépôt invalide."}
        chemin = DOSSIER_PIECES_JOINTES / f"{cle or uuid4().hex}_{propre}"
        try:
            with chemin.open("xb") as f:
                f.write(donnees)
        except FileExistsError:
            if chemin.is_symlink() or chemin.read_bytes() != donnees:
                return {"ok":False, "raison":"Pièce différente pour ce dépôt."}
        return {"ok": True, "chemin": str(chemin)}

    def repondre_autorisation(self, id_appel, accorde):
        return self._sur_boucle(self._repondre_autorisation, id_appel, accorde)

    def _repondre_autorisation(self, id_appel, accorde):
        futur = self._attentes.get(id_appel)
        if not futur or futur.done():
            return False
        if accorde == "mission":   # 8w : « Autoriser toute la mission », seulement si la demande le proposait
            appel = self._appels_ouverts.get(id_appel) or {}
            if appel.get("mission"):
                self._accord_mission = True
                memoire.journaliser("accord__mission", {"outil": f"{appel.get('serveur')}__{appel.get('outil')}"}, "",
                                    mission=getattr(self._agent, "_id_mission", None))
            accorde = True
        if accorde == "toujours":   # « Toujours pour ce geste » : retenu, puis autorise comme un clic
            appel = self._appels_ouverts.get(id_appel) or {}
            if appel.get("toujours"):   # deja filtre par accords.cible (sas exclu)
                accords.ajouter(appel["cle"], appel["toujours"], appel["serveur"], appel["outil"])
                self._pousser([{"type": "accords_maj"}])
            accorde = True
        futur.set_result(bool(accorde))
        return True

    def arreter(self):
        return self._sur_boucle(self._stop)

    def _stop(self):
        if self._depart_file:
            self._depart_file["arret"] = "annulee"
        if self._file:
            try:
                self._file.stop(True)
                self._actualiser_file()
            except sqlite3.Error:
                self._quitter = True
                self._pousser([{"type":"erreur", "texte":"Stop non enregistré. Vérifie le disque avant de relancer."}])
        if self._occupe and self._en_cours and not self._en_cours.done():
            self._en_cours.cancel()
        self._boucle.call_soon_threadsafe(self._voix.vider)
        return True

    async def _piloter_pause(self, consigne):
        pause = self._pause_mission
        if pause is None:
            return {"ok": False, "raison": "Aucune mission à mettre en pause ou à reprendre."}
        if consigne is None and pause.demander():
            await self._signaler({"type": "pause_demandee"})
            return {"ok": True}
        if consigne is not None and pause.reprendre(consigne):
            return {"ok": True}
        return {"ok": False, "raison": "La mission a changé d’état."}

    def mission_pause(self):
        return asyncio.run_coroutine_threadsafe(self._piloter_pause(None), self._boucle).result(timeout=10)

    def mission_reprendre(self, consigne):
        if not isinstance(consigne, str) or len(consigne) > 4000:
            return {"ok": False, "raison": "La consigne doit compter au maximum 4 000 caractères."}
        return asyncio.run_coroutine_threadsafe(
            self._piloter_pause(consigne.strip()), self._boucle).result(timeout=10)

    # --- artefacts -----------------------------------------------------------
    def artefacts_lister(self):
        return artefacts.lister()

    def artefact_lire(self, id_artefact):
        return artefacts.lire(int(id_artefact))

    def artefact_enregistrer(self, id_artefact):
        return artefacts.enregistrer_fichier(int(id_artefact))

    # --- taches planifiees ---------------------------------------------------
    def taches_lister(self):
        return planificateur.lister()

    def tache_supprimer(self, id_tache):
        return planificateur.supprimer(int(id_tache)) is not None

    # --- voix ----------------------------------------------------------------
    def voix_reglages(self):
        return {"nom": self._voix.nom, "choix": self._voix.choix}

    def regler_voix(self, nom):
        self._boucle.call_soon_threadsafe(self._voix.regler, nom)
        return True

    # --- memoire -------------------------------------------------------------
    def competences_lister(self):
        return [{k: f[k] for k in ("nom", "description", "maj")} for f in competences.lister()]

    def competence_lire(self, nom):
        fiche = competences.lire(nom)
        if fiche:
            try:
                fiche["procedure"] = procedures.lire(fiche["nom"])
            except (OSError, ValueError):
                fiche["erreur_procedure"] = "La procédure enregistrée est illisible. Tu peux en proposer une nouvelle."
        return fiche

    def procedure_proposer(self, nom):
        fiche = competences.lire(nom)
        if not fiche:
            return {"ok": False, "raison": "Compétence introuvable."}
        return self._lancer_mission(f"Préparer une procédure pour « {fiche['nom']} »", conversion=fiche)

    def procedure_enregistrer(self, id_proposition):
        proposition = self._proposition
        if self._occupe:
            return {"ok": False, "raison": "Attends la fin de la mission en cours."}
        if not proposition or proposition["id"] != id_proposition:
            return {"ok": False, "raison": "Cette proposition n’est plus disponible."}
        try:
            procedures.preparer(self._pupitre, proposition["definition"])
            procedures.enregistrer(proposition["nom"], proposition["definition"])
        except (OSError, ValueError) as e:
            return {"ok": False, "raison": str(e)}
        self._proposition = None
        return {"ok": True}

    def procedure_executer(self, nom, valeurs):
        if not isinstance(valeurs, dict):
            return {"ok": False, "raison": "Les paramètres de la procédure sont invalides."}
        try:
            fiche = competences.lire(nom)
            definition = procedures.lire(fiche["nom"]) if fiche else None
            if definition is None:
                return {"ok": False, "raison": "Aucune procédure enregistrée pour cette compétence."}
            etapes = procedures.preparer(self._pupitre, definition, valeurs)
        except (OSError, ValueError) as e:
            return {"ok": False, "raison": str(e)}
        return self._lancer_mission(f"Exécuter la procédure « {fiche['nom']} » et rendre le bilan.",
                                    procedure={"fiche": fiche, "etapes": etapes})

    def memoire_lister(self):
        return memoire.lister()

    def memoire_rechercher(self, texte):
        return memoire.rechercher(texte, 20)

    def presse_papiers(self):
        """Texte du presse-papiers de Windows, pour le « Coller » du clic droit (la page web n'a pas toujours le droit
        de le lire elle-meme). Demande de l'utilisateur du 11/11/2026."""
        import subprocess
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout or "").rstrip("\r\n")

    def nouvelle_conversation(self):
        if self._occupe:
            return {"ok": False, "raison": "Une mission est en cours."}
        def nouvelle():
            if self._occupe:
                return {"ok":False, "raison":"Une mission est en cours."}
            self._agent.nouvelle_conversation()
            return {"ok":True}
        return self._sur_boucle(nouvelle)

    # --- la marche arriere (filet de securite du 12/11/2026 ; accord de l'utilisateur du 29/11/2026) ---
    def points_de_retour(self):
        return filet.points(memoire.BASE.parent / "journal.jsonl")

    def apercu_retour(self, point):
        return filet.apercu(point, memoire.BASE.parent / "journal.jsonl", self._agent.auth.get("zones_interdites", []))

    def revenir(self, point, remettre=None):
        """`remettre` : les fichiers modifies depuis que l'utilisateur a choisi de « Remettre quand meme »."""
        if self._occupe:
            return {"ok": False, "texte": "Une mission est en cours : attends sa fin pour revenir en arrière."}
        return filet.revenir_avant(point, memoire.BASE.parent / "journal.jsonl",
                                   self._agent.auth.get("zones_interdites", []), remettre or [])

    def telegram_etat(self):
        return self._telegram.etat() if self._telegram else {"actif": False}

    # --- historique des conversations (12/11/2026) --------
    def conversations_lister(self):
        actuelle = self._agent.conversation if self._agent else None
        return [{**c, "actuelle": c["id"] == actuelle} for c in memoire.lister_conversations()]

    def conversation_reprendre(self, id_conversation):
        """Rend la conversation choisie active et renvoie ce que la fenetre doit reafficher : les demandes de l'utilisateur,
        les reponses du chef et le nom des outils utilises (pas les resultats bruts, ni les messages internes)."""
        if self._occupe:
            return {"ok": False, "raison": tr("app.une_mission_est_en_cours")}
        id_conversation = int(id_conversation)

        def reprendre():
            if self._occupe or (self._file and self._file.suivie(id_conversation)):
                return {"ok":False, "raison":"Mission réservée. Utilise le panneau de file."}
            self._agent.reprendre_conversation(id_conversation)
            return {"ok": True, "messages": self._affichage()}
        return self._sur_boucle(reprendre)

    def _affichage(self):
        """La conversation active, pour la fenetre : demandes de l'utilisateur, reponses du chef, noms des outils utilises."""
        affichage = []
        for m in self._agent.historique:
            if (m.get("interne") and m["interne"] != "consigne") or m.get("image"):
                continue
            if m["role"] == "user" and m.get("content"):
                affichage.append({"genre": "demande", "texte": m["content"]})
            elif m["role"] == "assistant":
                if m.get("tool_calls"):
                    affichage.append({"genre": "outils", "texte": ", ".join(
                        a["function"]["name"].replace("__", " › ") for a in m["tool_calls"])})
                if (m.get("content") or "").strip():
                    affichage.append({"genre": "reponse", "texte": m["content"].strip()})
        # 8p : les gestes peut-etre faits avant un arret, jamais refaits sans l'accord de l'utilisateur
        return affichage + [{"genre": "reponse", "texte": l} for l in self._agent.a_verifier()]

    # --- assistant de premier lancement et page Reglages (noyau/assistant.py) ---
    def assistant(self, fonction, parametres=None):   # pas « arguments » : nom reserve en JavaScript
        """Seule porte entre la fenetre et assistant.py : liste fermee de fonctions."""
        import assistant as module
        if fonction not in module.FONCTIONS_FENETRE:
            return {"ok": False, "message": "fonction inconnue"}
        resultat = getattr(module, fonction)(*(parametres or []))
        if isinstance(resultat, dict) and resultat.get("fermer") and self._fenetre:
            threading.Timer(1.0, self._fenetre.destroy).start()
        return resultat

    def textes(self, code_langue):
        """Textes d'une autre langue, pour changer de langue dans l'assistant sans redemarrer."""
        import langue
        return langue.tout(code_langue)

    def choisir_dossier(self):
        choix = self._fenetre.create_file_dialog(webview.FOLDER_DIALOG)
        return choix[0] if choix else ""

    def choisir_fichier_gguf(self):
        choix = self._fenetre.create_file_dialog(webview.OPEN_DIALOG, file_types=("GGUF (*.gguf)",))
        return choix[0] if choix else ""

    # --- reprise apres plantage (12/11/2026) -------------
    def mission_interrompue(self):
        return memoire.mission_interrompue(self._agent.conversation if self._agent else None,
                                            avec_file=bool(self._file))

    def _demande_active(self):
        return next((m["content"] for m in reversed(self._agent.historique) if m["role"] == "user"
                     and not m.get("interne") and not m.get("image")), "")

    def reprendre_mission(self, id_conversation):
        """Depuis la fenetre : la conversation interrompue redevient active et la mission repart la ou elle s'est arretee."""
        r = self.conversation_reprendre(id_conversation)
        if not r["ok"]:
            return r
        depart = self._lancer_mission(REPRISE.format(self._demande_active()))
        return r if depart["ok"] else depart

    async def reprendre_mission_telephone(self, id_conversation):
        if self._occupe:
            await self._telegram.envoyer_texte(tr("app.une_mission_est_deja_en_3"))
            return
        if self._file and self._file.suivie(int(id_conversation)):
            await self._telegram.envoyer_texte("Cette demande est déjà dans la file.")
            return
        self._agent.reprendre_conversation(int(id_conversation))
        await self._signaler({"type": "conversation_reprise", "messages": self._affichage()})
        for ligne in self._agent.a_verifier():   # 8p : sur le telephone aussi
            self._telegram.notifier(ligne)
        await self.mission_telephone(REPRISE.format(self._demande_active()))

    def abandonner_mission(self, id_conversation):
        if self._file and self._file.suivie(int(id_conversation)):
            return False
        memoire.enregistrer_message(int(id_conversation),
                                    {"role": "assistant", "content": tr("app.mission_interrompue_abandonnee_par_l")})
        return True


def ecrire_textes_interface():
    """Langue de la fenetre : js/textes.js (genere, hors git) contient les textes de la langue choisie, lus au chargement."""
    import langue
    contenu = (f"window.LANGUE = {json.dumps(langue.code())};\n"
               f"window.TEXTES = {json.dumps(langue.tout(), ensure_ascii=False)};\n")
    (INTERFACE.parent / "js" / "textes.js").write_text(contenu, encoding="utf-8")


def zone_de_notification(pont):
    """ARRIERE-PLAN (26/11/2026) : la croix de la fenetre la CACHE seulement ; Agent Local reste
    actif dans la zone de notification (pres de l'horloge) pour Telegram, les taches planifiees et n8n, et la 3090
    reste occupee. Pour l'arreter vraiment et liberer la carte : clic droit sur l'icone > Quitter Agent Local."""
    import pystray
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    dessin = ImageDraw.Draw(image)
    dessin.ellipse((4, 4, 60, 60), fill=(0, 40, 32, 255), outline=(0, 255, 170, 255), width=5)
    dessin.text((22, 17), "A", fill=(0, 255, 170, 255), font_size=30)

    def ouvrir(icone=None, element=None):
        pont.montrer()

    def quitter(icone, element):
        pont._quitter = True
        icone.stop()
        pont._fenetre.destroy()

    def fermeture():
        if pont._quitter:
            return True

        def cacher():   # hors du gestionnaire de fermeture (sinon la fenetre attendrait sa propre reponse)
            pont._fenetre.hide()
            try:
                icone.notify("Agent Local continue en arrière-plan. Clic droit sur l'icône > Quitter pour l'arrêter.",
                             "Agent Local")
            except Exception:
                pass
        threading.Timer(0.1, cacher).start()
        return False   # la fenetre est cachee, pas fermee

    icone = pystray.Icon("agent_local", image, "Agent Local (actif)", pystray.Menu(
        pystray.MenuItem("Ouvrir Agent Local", ouvrir, default=True),
        pystray.MenuItem("Quitter Agent Local (libère la carte graphique)", quitter)))
    pont._fenetre.events.closing += fermeture
    icone.run_detached()


def principal():
    if os.name == "nt":
        # Même verrou de session en mode secours. Windows le libère après un arrêt brutal.
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        verrou = kernel.CreateMutexW(None, False, "Local\\AgentLocalChef9K")
        if not verrou or ctypes.get_last_error() == 183:
            return
    ecrire_textes_interface()
    pont = Pont()
    pont._fenetre = webview.create_window("Agent Local - MODE SECOURS (cloud)" if os.environ.get("AGENT_LOCAL_SECOURS") == "1"
                                           else tr("app.agent_local_cockpit"), str(INTERFACE), js_api=pont,
                                         width=1600, height=950, min_size=(1100, 700),
                                         text_select=True)   # l'utilisateur veut surligner et copier les reponses (11/11/2026)
    if os.environ.get("AGENT_LOCAL_SECOURS") != "1":
        zone_de_notification(pont)
    webview.start(http_server=True)
    # Fenetre fermee : les MCP sont refermes proprement, ce qui referme aussi le navigateur de l'agent
    # (sinon Edge resterait ouvert en arriere-plan et bloquerait son profil au prochain demarrage).
    pont._fermer()


if __name__ == "__main__":
    principal()
