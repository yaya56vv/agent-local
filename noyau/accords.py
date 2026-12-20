"""Les accords permanents : « Toujours pour ce geste » (decision du 29/11/2026, regle 6).

Un accord vaut pour CE geste : le meme outil sur la meme cible exacte (memes fichiers, meme commande, memes
expediteurs vers le meme dossier, meme workflow, meme cle du registre), jamais pour une famille entiere. Il est range
dans le carnet, visible dans le volet « Accords permanents » et retirable. Jamais possible : une
action du sas (garde-fou 12, marque accord_utilisateur), Hermes, l'administrateur, les reparations, un fichier de plus de
50 Mo sans copie de securite, tester, modifier, publier, depublier ou archiver un workflow n8n. La zone interdite
est refusee avant toute demande.
"""
import json
import os
import re
from datetime import datetime

import filet
import memoire
from langue import t as tr

# n8n : un accord permanent sur un test ou une modification resterait valable apres un changement du workflow
JAMAIS = ("hermes__", "terminal__executer_en_administrateur", "reparation__", "n8n__publish_workflow",
          "n8n__unpublish_workflow", "n8n__archive_workflow", "n8n__test_workflow", "n8n__update_workflow",
          "n8n__restore_workflow_version", "windows__Process")   # arret force : le numero du programme change
SCHEMA = ("CREATE TABLE IF NOT EXISTS accords_permanents (id INTEGER PRIMARY KEY, quand TEXT NOT NULL, "
          "outil TEXT NOT NULL, cible TEXT NOT NULL, libelle TEXT NOT NULL, UNIQUE(outil, cible))")
_EXPEDITEUR = re.compile(r"^- \S+ : « .* » — (.+)$")   # ligne de la demande d'accord d'un deplacement de mails


def _cnx():
    c = memoire.connexion()
    c.execute(SCHEMA)
    return c


def cible(cle, arguments, infos):
    """La cible exacte de ce geste, ou None si « Toujours » n'est pas permis pour lui."""
    motif = str(infos.get("motif") or "")
    # le sas (contenu exterieur lu) : jamais ; un mail porte accord_utilisateur mais « Toujours » vaut pour ses destinataires
    # (8g, decision du 30/11/2026 : la meme adresse, quel que soit le texte ou la piece jointe)
    if infos.get("sas") or (infos.get("accord_utilisateur") and not cle.endswith("__send_email")) \
            or any(j in cle for j in JAMAIS) or "50 Mo" in motif:
        return None
    if cle.endswith("__send_email"):
        adresses = sorted({str(a).strip().lower() for k in ("recipients", "cc", "bcc", "to")
                           for a in (arguments.get(k) if isinstance(arguments.get(k), list) else [arguments.get(k)])
                           if a})
        return "mail a : " + ", ".join(adresses) if adresses else None
    if cle in ("terminal__executer_powershell", "windows__PowerShell"):
        commande = arguments.get("command" if cle == "windows__PowerShell" else "commande")
        return "commande : " + " ".join(str(commande or "").split()) if commande else None
    if cle.endswith("__move_emails"):
        expediteurs = sorted({m.group(1).strip().lower() for l in motif.splitlines() if (m := _EXPEDITEUR.match(l))})
        return (tr("accords.mails_de_vers", v1=', '.join(expediteurs), v2=arguments.get('destination_mailbox'))
                if expediteurs else None)
    if cle == "n8n__execute_workflow":
        return f"workflow {arguments.get('workflowId') or arguments.get('workflow_id')}"
    if cle == "windows__Registry":
        return f"registre {arguments.get('mode')} {arguments.get('path')} {arguments.get('name')}"
    chemins = sorted({os.path.normcase(c) for c in filet.chemins(arguments)})
    if chemins:
        return tr("accords.fichiers") + " | ".join(chemins)
    return "arguments : " + json.dumps(arguments, ensure_ascii=False, sort_keys=True)


def couvre(cle, cible_geste):
    """L'accord permanent qui couvre ce geste, ou None."""
    if not cible_geste:
        return None
    with _cnx() as c:
        ligne = c.execute("SELECT * FROM accords_permanents WHERE outil=? AND cible=?", (cle, cible_geste)).fetchone()
    return dict(ligne) if ligne else None


def ajouter(cle, cible_geste, serveur, outil):
    libelle = f"{serveur} › {outil} — {cible_geste[:240]}"
    with _cnx() as c:
        c.execute("INSERT OR IGNORE INTO accords_permanents(quand, outil, cible, libelle) VALUES (?,?,?,?)",
                  (datetime.now().isoformat(timespec="seconds"), cle, cible_geste, libelle))


def lister():
    with _cnx() as c:
        return [dict(l) for l in c.execute("SELECT id, quand, libelle FROM accords_permanents ORDER BY id DESC")]


def retirer(id_accord):
    with _cnx() as c:
        return c.execute("DELETE FROM accords_permanents WHERE id=?", (int(id_accord),)).rowcount > 0
