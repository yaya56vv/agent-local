"""Pupitre MCP : branche les serveurs MCP standard (stdio) et classe leurs outils.

Classement de chaque outil :
  "auto"      -> lecture seule, l'agent l'utilise librement
  "demander"  -> modifie quelque chose, l'utilisateur doit autoriser
  "interdit"  -> jamais execute
Une regle explicite dans config.json ("serveur__outil": "auto"|"demander"|"interdit")
l'emporte toujours sur le classement automatique.
"""
import asyncio
import re
import time
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from langue import t as tr
import etiquettes

DELAI_BRANCHEMENT = 120   # s par serveur ; au-dela, « erreur : delai depasse » et le demarrage continue sans lui
PLAFOND, MARGE = 360, 30   # s : plafond d'un appel d'outil (LibreOffice : 120 s de Stirling + 180 s), marge du delai
SANS_PLAFOND = {"hermes", "logiciels", "reparation"}   # missions de 20 min, winget 20 min, reparations : bornes chez eux


def _env(env):
    """Une valeur "fichier:<chemin>" est lue dans ce fichier, hors du depot (16/11/2026, decision de l'utilisateur : le jeton
    du navigateur Chrome ne doit pas aller dans git). Fichier absent = ce seul MCP en erreur.
    1.0.2 : ANONYMIZED_TELEMETRY=false est donne a chaque serveur (Windows-MCP envoie sinon des statistiques d'usage a
    PostHog) ; ici plutot que dans config.json, pour que les installations deja faites soient protegees aussi."""
    env = {k: (open(v[len("fichier:"):], encoding="utf-8").read().strip()
               if isinstance(v, str) and v.startswith("fichier:") else v) for k, v in (env or {}).items()}
    env.setdefault("ANONYMIZED_TELEMETRY", "false")
    return env


def _nom_sur(serveur, outil):
    return re.sub(r"[^A-Za-z0-9_-]", "_", f"{serveur}__{outil}")[:64]


class PupitreMCP:
    def __init__(self, serveurs, autorisations):
        self.serveurs = serveurs
        self.motifs = [m.lower() for m in autorisations.get("motifs_lecture", [])]
        self.regles = autorisations.get("regles", {})
        self.libres = set(autorisations.get("serveurs_libres", []))  # serveurs libres par defaut (leur garde-fou affine)
        # montres seulement dans leur tiroir, jamais dans la liste complete (construction n8n, 29/11/2026) :
        # chercher_outil les retrouve
        self.tiroir_seul = set(autorisations.get("seulement_dans_leur_tiroir", []))
        self.en_cours = {}   # appels d'outils en cours : (cle, debut), pour « tu en es ou ? » (8e)
        self.outils = {}      # nom_sur -> {serveur, outil, session, niveau, description}
        self.etats = {}       # serveur -> "branche" | "erreur : ..."
        # 9M (Q1.1, Q3.3) : secondes par outil de la mission en cours (remis a {} par l'agent), et branchement par serveur
        # 9M : chronometre de la mission en cours (None hors mission) : durees par outil, et temps ou au moins un outil
        # travaille (des lectures lancees ensemble ne comptent qu'une fois)
        self.durees, self.occupe, self._occupe_depuis, self.debut_mission, self.branchements = None, 0.0, 0.0, 0.0, {}

    async def brancher(self):
        """Tous les serveurs en meme temps (27/11/2026) : le demarrage dure le temps du plus lent, et non plus la
        somme. Les outils et les etats sont ranges ensuite dans l'ORDRE DE config.json, quel que soit le serveur arrive
        le premier : la liste envoyee au modele reste identique d'un lancement a l'autre (le moteur garde ce debut en
        reserve)."""
        self._fin = asyncio.Event()
        boucle = asyncio.get_running_loop()
        prets = {nom: boucle.create_future() for nom in self.serveurs}
        self._taches = [asyncio.create_task(self._vie_serveur(nom, conf, prets[nom]))
                        for nom, conf in self.serveurs.items()]
        await asyncio.wait(prets.values())
        for nom in self.serveurs:
            session, outils, erreur = prets[nom].result()
            if erreur is not None:
                self.etats[nom] = tr("commun.etat_erreur", v1=erreur)
                continue
            for o in outils:
                cle = _nom_sur(nom, o.name)
                lit = self._est_lecture(o)
                defaut = "auto" if lit or nom in self.libres else "demander"
                self.outils[cle] = {"serveur": nom, "outil": o.name, "session": session,
                                    "lecture": lit,
                                    "niveau": self.regles.get(cle, defaut),
                                    "description": o.description or "",
                                    "schema": o.inputSchema or {"type": "object", "properties": {}}}
            self.etats[nom] = "branche"

    async def _vie_serveur(self, nom, conf, pret):
        """Une tache par serveur, de l'ouverture a la fermeture : la bibliotheque MCP exige qu'un serveur soit ouvert
        et referme dans la meme tache. Un serveur en panne ou trop lent (DELAI_BRANCHEMENT) ne bloque que lui."""
        delai, debut = asyncio.timeout(DELAI_BRANCHEMENT), time.monotonic()
        pret.add_done_callback(lambda _: self.branchements.setdefault(nom, round(time.monotonic() - debut, 1)))
        try:
            async with AsyncExitStack() as pile:
                async with delai:
                    params = StdioServerParameters(command=conf["command"], args=conf.get("args", []),
                                                   env=_env(conf.get("env")))
                    lecture, ecriture = await pile.enter_async_context(stdio_client(params))
                    session = await pile.enter_async_context(ClientSession(lecture, ecriture))
                    await session.initialize()
                    outils = (await session.list_tools()).tools
                pret.set_result((session, outils, None))
                await self._fin.wait()
        except Exception as e:   # la bibliotheque MCP emballe le depassement du delai dans un groupe d'erreurs
            if not pret.done():
                pret.set_result((None, [], f"delai depasse ({DELAI_BRANCHEMENT} s)" if delai.expired() else e))
        finally:   # quoi qu'il arrive (annulation comprise), brancher() n'attend jamais un serveur pour toujours
            if not pret.done():
                pret.set_result((None, [], "arret inattendu"))

    def _est_lecture(self, outil):
        ann = getattr(outil, "annotations", None)
        if ann is not None and getattr(ann, "readOnlyHint", None) is True:
            return True
        nom = outil.name.lower()
        return any(nom.startswith(m) or f"_{m}" in nom for m in self.motifs)

    def pour_le_modele(self, familles=None, base=(), tout=False):
        """Sans familles : la liste complete, dans l'ordre de config.json (celle d'avant le tri), sans les outils
        reserves a leur tiroir (sauf tout=True). Avec : seulement ces serveurs, ceux de la base d'abord, pour que tous
        les tiroirs commencent par le meme debut (tri du 29/11/2026)."""
        choisis = [(cle, o) for cle, o in self.outils.items() if o["niveau"] != "interdit"
                   and (o["serveur"] in familles if familles is not None else tout or cle not in self.tiroir_seul)]
        if familles is not None:
            choisis.sort(key=lambda c: c[1]["serveur"] not in base)   # tri stable : l'ordre de config.json reste
        return [{"type": "function", "function": {"name": cle, "description": o["description"],
                 "parameters": o["schema"]}} for cle, o in choisis]

    def plafond(self, cle, arguments):
        """Duree maximale d'un appel (8e, 30/11/2026 : une commande est restee figee 7 min) : le delai demande a l'outil
        plus une marge, sinon PLAFOND. Aucun pour les serveurs qui bornent eux-memes leurs longues durees."""
        if self.outils[cle]["serveur"] in SANS_PLAFOND:
            return None
        try:
            demande = int((arguments or {}).get("delai_secondes") or 0)
        except (TypeError, ValueError):
            demande = 0
        return max(PLAFOND, demande + MARGE)

    async def appeler(self, cle, arguments):
        """Un appel d'outil, borne par plafond(). Annule (Stop, plafond), le serveur en recoit l'avis standard du
        protocole MCP, que la bibliotheque sait recevoir mais n'envoie pas d'elle-meme : le terminal arrete alors la
        commande et ses programmes. `en_cours` dit a « tu en es ou ? » quel outil tourne et depuis quand."""
        o = self.outils[cle]
        session, plafond = o["session"], self.plafond(cle, arguments)
        numero = session._request_id   # lu avant call_tool, qui l'utilise sans attente intermediaire
        jeton, debut = object(), time.monotonic()
        if not self.en_cours:
            self._occupe_depuis = debut
        self.en_cours[jeton] = (cle, debut)
        try:
            async with asyncio.timeout(plafond):
                res = await session.call_tool(o["outil"], arguments)
        except (asyncio.CancelledError, TimeoutError) as e:
            avis = types.ClientNotification(types.CancelledNotification(
                params=types.CancelledNotificationParams(requestId=numero, reason="arret demande par Agent Local")))
            asyncio.ensure_future(session.send_notification(avis))   # meme si cette tache est annulee
            if isinstance(e, asyncio.CancelledError):
                raise
            return etiquettes.tete(etiquettes.ERREUR) + (f"delai depasse ({plafond} s) : l'outil ne repondait plus, il a "
                                                      "ete arrete. Change d'approche ou decoupe le travail.")
        finally:
            self.en_cours.pop(jeton, None)
            if self.durees is not None:   # 9M : le chronometre de la mission en cours
                fin = time.monotonic()
                self.durees[cle] = self.durees.get(cle, 0.0) + fin - debut
                if not self.en_cours:
                    self.occupe += fin - max(self._occupe_depuis, self.debut_mission)
        # un texte vide reste vide (29/11/2026 : un dossier vide revenait « [text] », pris pour le contenu d'un autre)
        morceaux = [c.text if c.type == "text" else f"[{c.type}]" for c in res.content]
        return (etiquettes.tete(etiquettes.ERREUR) if res.isError else "") + ("\n".join(morceaux).strip()
                                                                           or "(resultat vide)")

    async def debrancher(self):
        """Chaque tache referme son serveur elle-meme, toutes en meme temps (navigateur de l'agent compris)."""
        self._fin.set()
        await asyncio.gather(*self._taches, return_exceptions=True)
