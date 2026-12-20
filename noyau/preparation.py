"""Le controle de preparation.

Agent Local peut rester longtemps sans servir : le jour ou on en a besoin, il doit etre pret.
- Controle de preparation : au demarrage, a part (la fenetre n'attend pas), le PROGRAMME seul verifie les
  branchements qui se cassent en silence : cle OpenRouter (lecture de /key, aucun appel au modele cloud), Telegram,
  Docker et la connexion a Gmail et Yahoo (connexion puis deconnexion, aucun dossier ouvert, aucun mail lu), serveurs
  d'outils en erreur, bibliotheque hors ligne, place sur C et sur le disque d'Agent Local, Internet (deduit). Il signale, il ne repare rien.
"""
import imaplib
import os
import shutil
import ssl
import subprocess
from pathlib import Path

import mcp_cloud
import reglages
from langue import t as tr

DISQUE_POURCENT, DISQUE_GO = 10, 20   # avertir sous 10 % OU sous 20 Go libres (decision de l'utilisateur)
CREDIT_MIN = 0.20                     # dollars restants sur la cle OpenRouter
SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------- les controles (programme seul, lectures et connexions sans rien lire) ----------
def _cloud():
    e = mcp_cloud.lire_cle(delai=10)
    if not e["configure"]:
        return tr("preparation.cle_openrouter_absente"), False
    if e["erreur"]:
        return "OpenRouter injoignable", False
    if e["code"] != 200:
        return tr("preparation.cle_openrouter_refusee"), True
    if e["reste"] is not None and float(e["reste"]) < CREDIT_MIN:
        return tr("preparation.cle_openrouter_sans_credit"), True
    return None, True


def _docker():
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=15,
                              creationflags=SANS_FENETRE).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _reglages_mail(conf):
    """Les reglages d'une messagerie, lus dans son fichier (celui du serveur) ; None sans fichier, {} s'il est
    illisible. Le mot de passe n'en sort que pour la connexion de controle ci-dessous."""
    args = conf.get("args") or []
    if "--env-file" not in args:
        return None
    reglages = {}
    try:
        for ligne in Path(args[args.index("--env-file") + 1]).read_text(encoding="utf-8").splitlines():
            if "=" in ligne and not ligne.lstrip().startswith("#"):
                cle, valeur = ligne.split("=", 1)
                reglages[cle.strip()] = valeur.strip()
    except (OSError, IndexError):
        return {}
    return reglages


def adresses_utilisateur(serveurs):
    """8g (30/11/2026) : {adresse en minuscules: nom du compte} pour ses propres boites (gmail,
    yahoo), prises dans la seule ligne « adresse » de leurs reglages, jamais dans un contenu exterieur ni le mot de
    passe. Un mail a ces adresses part sans accord."""
    adresses = {}
    for nom in ("gmail", "yahoo"):
        r = _reglages_mail(serveurs.get(nom) or {}) or {}
        if "@" in (a := r.get("MCP_EMAIL_SERVER_EMAIL_ADDRESS", "").strip().lower()):
            adresses[a] = nom
    return adresses


def _connexion_mail(nom, conf):
    """Connexion IMAP puis deconnexion : aucun dossier ouvert, aucun mail lu. Le mot de passe est lu dans le fichier
    de la messagerie (le meme que celui du serveur) et n'est jamais affiche."""
    reglages = _reglages_mail(conf)
    if reglages is None:
        return None
    if not reglages:
        return tr("preparation.reglages_illisibles", nom=nom)
    try:
        # certificat du serveur VERIFIE (nom et autorite) : sans cela, imaplib accepte n'importe quel serveur et le mot
        # de passe pourrait partir chez un imposteur sur le reseau
        boite = imaplib.IMAP4_SSL(reglages["MCP_EMAIL_SERVER_IMAP_HOST"],
                                  int(reglages.get("MCP_EMAIL_SERVER_IMAP_PORT") or 993),
                                  ssl_context=ssl.create_default_context(), timeout=10)
    except ssl.SSLError:
        return tr("preparation.certificat_du_serveur_refuse", nom=nom)
    except (OSError, KeyError, ValueError):
        return f"{nom} injoignable"
    try:
        boite.login(reglages.get("MCP_EMAIL_SERVER_USER_NAME") or reglages.get("MCP_EMAIL_SERVER_EMAIL_ADDRESS", ""),
                    reglages.get("MCP_EMAIL_SERVER_PASSWORD", ""))
        return None
    except imaplib.IMAP4.error:
        return tr("preparation.refuse_le_mot_de_passe", nom=nom)
    finally:
        try:
            boite.logout()
        except Exception:
            pass


def _disques():
    problemes = []
    for lettre in dict.fromkeys(("C", reglages.DONNEES.drive.rstrip(":").upper() or "C")):
        try:
            u = shutil.disk_usage(f"{lettre}:\\")
        except OSError:
            continue
        libre = u.free / 2**30
        if libre < DISQUE_GO or u.free < u.total * DISQUE_POURCENT / 100:
            problemes.append(tr("preparation.disque_presque_plein_go_libres", lettre=lettre, libre=libre))
    return problemes


def controler(config, etats):
    """La liste des problemes (vide = pret), et si Internet repond (vu par OpenRouter). Bloquant : a lancer a part."""
    probleme_cloud, cloud_joignable = _cloud()
    problemes = [probleme_cloud] if probleme_cloud else []
    if any(s.get("command") == "docker" for s in config["mcp_servers"].values()) and not _docker():
        problemes.append(tr("preparation.docker_arrete"))
    for nom in ("gmail", "yahoo"):
        conf = config["mcp_servers"].get(nom)
        if conf and (raison := _connexion_mail(nom.capitalize(), conf)):
            problemes.append(raison)
    en_erreur = [n for n, e in etats.items() if e != "branche"]
    if en_erreur:
        problemes.append(tr("preparation.serveurs_d_outils_en_erreur") + ", ".join(en_erreur))
    zim = (config.get("wikipedia") or {}).get("fichier_zim") if "wikipedia" in config["mcp_servers"] else None
    if zim and not os.path.isfile(zim):
        problemes.append(tr("preparation.bibliotheque_hors_ligne_introuvable"))
    problemes += _disques()
    return problemes, cloud_joignable


def ligne(problemes):
    return tr("preparation.pret") if not problemes else tr("preparation.pret_sauf") + ", ".join(problemes)


def internet_coupe(problemes, cloud_joignable, telegram_repond):
    """Internet est deduit, sans requete de plus : ni OpenRouter ni Telegram ne repondent."""
    if not cloud_joignable and not telegram_repond:
        return [p for p in problemes if p not in ("OpenRouter injoignable", "Telegram ne répond pas")] + \
            ["Internet coupé"]
    return problemes

