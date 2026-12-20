"""Missions lancees en arriere-plan, de l'exterieur, par n8n (module n8n).

Agent Local ouvre une petite porte HTTP sur le port 8096, pour que n8n (dans Docker) puisse lui confier une mission :
    POST http://host.docker.internal:8096/mission
    en-tete  Authorization: Bearer <jeton>
    corps    {"texte": "ce qu'il faut faire", "titre": "nom court (facultatif)"}
Option file=true et id_demande stable : dépôt durable même si occupé.
Reponses : 202 mission acceptee ; 409 Agent Local occupe (n8n peut reessayer) ; 401 jeton faux ; 400 demande invalide.
Autres portes : GET /etat (libre ou occupe), POST /montrer (rouvre la fenetre).

Le jeton est un mot de passe aleatoire cree au premier lancement dans le dossier de secrets (porte-n8n.txt, lisible
par le seul compte de l'utilisateur). Sans lui, la porte refuse tout. Depuis la 9I (16/12/2026), elle n'ecoute que le PC lui-meme (127.0.0.1) :
aucun autre appareil du Wi-Fi ne la joint, et n8n la joint quand meme par host.docker.internal (essai de la 9I).
Une mission venue d'ici est une mission AUTONOME (voir app.py) : tout passe sans accord, sauf l'envoi de mails.
"""
import json
import secrets

from aiohttp import web

import reglages
from langue import t as tr

PORT = 8096
FICHIER_JETON = reglages.chemin_secret("porte-n8n.txt")
TEXTE_MAX = 8000


def jeton():
    if not FICHIER_JETON.is_file() or not FICHIER_JETON.read_text(encoding="utf-8").strip():
        reglages.enregistrer_secret(FICHIER_JETON.name, secrets.token_urlsafe(32))
    return FICHIER_JETON.read_text(encoding="utf-8").strip()


def _autorise(requete, attendu):
    recu = requete.headers.get("Authorization", "")
    return secrets.compare_digest(recu.encode(), f"Bearer {attendu}".encode())


async def demarrer(pont):
    attendu = jeton()

    async def mission(requete):
        if not _autorise(requete, attendu):
            return web.json_response({"ok": False, "raison": tr("arriere_plan.jeton_absent_ou_faux")}, status=401)
        try:
            corps = await requete.json()
        except (json.JSONDecodeError, ValueError):
            return web.json_response({"ok": False, "raison": tr("arriere_plan.le_corps_doit_etre_du")}, status=400)
        texte = corps.get("texte") if isinstance(corps, dict) else None
        titre = str(corps.get("titre") or "n8n")[:80] if isinstance(corps, dict) else "n8n"
        if not isinstance(texte, str) or not texte.strip() or len(texte) > TEXTE_MAX:
            return web.json_response({"ok": False, "raison": tr("arriere_plan.texte_obligatoire_caracteres_au_plus", TEXTE_MAX=TEXTE_MAX)},
                                     status=400)
        if corps.get("file") is True:
            cle = corps.get("id_demande")
            if not isinstance(cle, str) or not cle.strip() or len(cle) > 128:
                return web.json_response({"ok": False, "raison": tr("arriere_plan.id_demande_obligatoire")}, status=400)
            r = pont._deposer(texte.strip(), "n8n", cle, {"externe": titre, "fond": True})
        else:
            r = pont.mission_externe(texte.strip(), titre)
        return web.json_response(r, status=202 if r["ok"] else 409)

    async def etat(requete):
        if not _autorise(requete, attendu):
            return web.json_response({"ok": False}, status=401)
        return web.json_response({"ok": True, "occupe": bool(pont._occupe)})

    async def montrer(requete):
        if not _autorise(requete, attendu):
            return web.json_response({"ok": False}, status=401)
        pont.montrer()
        return web.json_response({"ok": True})

    app = web.Application(client_max_size=64 * 1024)
    app.add_routes([web.post("/mission", mission), web.get("/etat", etat), web.post("/montrer", montrer)])
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    # 9I (reponse de l'utilisateur du 16/12/2026, Q1) : 127.0.0.1 seulement ; Docker Desktop renvoie host.docker.internal vers la
    # boucle locale du PC, n8n la joint donc toujours (essai de la 9I), et le Wi-Fi ne la voit plus
    await web.TCPSite(runner, "127.0.0.1", PORT).start()
    return runner
