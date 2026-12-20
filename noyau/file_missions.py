"""File 9K. Les transactions sont courtes, tous les départs passent par le pont."""
from contextlib import contextmanager, closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time
from uuid import uuid4

import memoire
from langue import t as tr

FIN = ("terminee", "annulee", "erreur")
ATTENTE = ("suspendue", "interrompue", "ecran", "ressource", "moteur")
ETATS = {"prete": tr("file_missions.en_file"), "active": tr("file_missions.en_cours"), "suspension": tr("file_missions.suspension_demandee"),
         "cloture": "Finalisation", "suspendue": "Suspendue", "interrompue": "À reprendre",
         "ecran": "Attend l’écran", "ressource": "Fichier à vérifier", "moteur": tr("file_missions.attend_le_moteur"),
         "terminee": "Terminée", "annulee": "Annulée", "erreur": "À contrôler"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS file_missions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, origine TEXT NOT NULL, requete TEXT UNIQUE NOT NULL,
 signature TEXT NOT NULL, texte TEXT NOT NULL, options TEXT NOT NULL, etat TEXT NOT NULL,
 cree REAL NOT NULL, maj REAL NOT NULL, priorite REAL DEFAULT 0, version INTEGER DEFAULT 1,
 conversation INTEGER, debut INTEGER, bilan TEXT DEFAULT '', motif TEXT DEFAULT '',
 suivi TEXT DEFAULT '{}', duree REAL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS file_un_seul_depart ON file_missions((1))
 WHERE etat IN ('active','suspension','cloture');
CREATE TABLE IF NOT EXISTS file_etat (id INTEGER PRIMARY KEY CHECK(id=1), stop INTEGER DEFAULT 0);
INSERT OR IGNORE INTO file_etat(id) VALUES(1);
"""
# Priorité demandée, puis ordre d'entrée. Après 20 min une tâche prête passe devant les ajouts récents.
ORDRE = " ORDER BY (cree<=?) DESC, CASE WHEN cree>? THEN priorite ELSE 0 END DESC, id"
CHAMPS = "id,origine,etat,cree,maj,priorite,version,conversation,bilan,motif,duree"


class Suspension(Exception):
    """Sortie uniquement à une frontière où plus aucun outil du tour ne travaille."""


def empreinte(objet):
    return sha256(json.dumps(objet, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def piece(chemin):
    p = Path(chemin)
    with p.open("rb") as f:
        h = sha256()
        for b in iter(lambda: f.read(262144), b""):
            h.update(b)
    return h.hexdigest()


def cle_envoi(envoi):
    return empreinte(envoi) if envoi else None


def motif_annulation(suivi):
    if any(a.get("etat") in ("reussi", "a_confirmer") for a in suivi.get("appels", {}).values()):
        return tr("file_missions.effets_deja_partis_a_controler")
    return ""


class File:
    def __init__(self, connexion=None, horloge=time.time):
        self.connexion = connexion or memoire.connexion
        self.temps = horloge
        with closing(self.connexion()) as c:
            c.executescript(SCHEMA)
        if connexion is None:
            self.connexion = lambda: memoire.connexion(initialiser=False)

    @contextmanager
    def transaction(self, ecriture=True):
        with closing(self.connexion()) as c, c:
            if ecriture:
                c.execute("BEGIN IMMEDIATE")
            yield c

    def restaurer(self):
        """Une seule fois, après acquisition du verrou du processus principal."""
        with self.transaction() as c:
            maintenant = self.temps()
            # Le résultat est enregistré AVANT les effets de fin. Ne jamais rejouer un bilan interrompu.
            c.execute("""UPDATE file_missions SET etat='terminee',motif='Vérifier la notification',
                texte='',options='{}',suivi='{}',version=version+1,maj=? WHERE etat='cloture'""", (maintenant,))
            c.execute("""UPDATE file_missions SET etat='interrompue',motif='Reprise à confirmer',
                version=version+1,maj=? WHERE debut IS NOT NULL AND etat IN ('active','suspension','prete')""",
                (maintenant,))
            c.execute("""UPDATE file_missions SET etat='suspendue', version=version+1, maj=?
                         WHERE debut IS NULL AND etat='suspension'""", (maintenant,))
            # Le reçu reste identique. Un départ différé ne conserve aucun droit sur l'écran.
            c.execute("""UPDATE file_missions SET etat='prete', motif='Départ après redémarrage',
                         options=json_set(options,'$.redemarrage',1,'$.fond',1,'$.direct',0),
                         version=version+1, maj=? WHERE debut IS NULL AND etat IN ('prete','active')""",
                      (maintenant,))
            c.execute("""DELETE FROM file_missions WHERE etat IN ('terminee','annulee','erreur')
                         AND maj < ?""", (maintenant - 30 * 86400,))

    def stop(self, valeur=None):
        with self.transaction(valeur is not None) as c:
            if valeur is not None:
                c.execute("UPDATE file_etat SET stop=? WHERE id=1", (int(valeur),))
            return bool(c.execute("SELECT stop FROM file_etat WHERE id=1").fetchone()[0])

    def ajouter(self, texte, origine, requete=None, options=None, conversation=None):
        if not isinstance(texte, str) or not texte.strip() or len(texte) > 100000:
            raise ValueError(tr("file_missions.consigne_vide_ou_trop_longue"))
        options = options or {}
        signature = empreinte([texte, options])
        cle = empreinte([origine, requete or uuid4().hex])
        maintenant = self.temps()
        with self.transaction() as c:
            vu = c.execute("SELECT id,signature,etat FROM file_missions WHERE requete=?", (cle,)).fetchone()
            if vu:
                if vu["signature"] != signature:
                    raise ValueError(tr("file_missions.ce_numero_correspond_deja_a"))
                return dict(ok=True, id=vu["id"], etat=vu["etat"], deja=True)
            ident = c.execute("""INSERT INTO file_missions
                (origine,requete,signature,texte,options,etat,cree,maj,conversation)
                VALUES(?,?,?,?,?,'prete',?,?,?)""",
                (origine, cle, signature, texte, json.dumps(options), maintenant, maintenant, conversation)).lastrowid
        return dict(ok=True, id=ident, etat="prete")

    def liste(self):
        limite = self.temps() - 1200
        with self.transaction(False) as c:
            travaux = c.execute(f"""SELECT {CHAMPS} FROM file_missions
                WHERE etat NOT IN ('terminee','annulee','erreur')""" + ORDRE, (limite, limite)).fetchall()
            fin = c.execute(f"""SELECT {CHAMPS} FROM file_missions WHERE etat IN
                ('terminee','annulee','erreur') ORDER BY maj DESC, id DESC LIMIT 12""").fetchall()
        def rang(t):
            return 0 if t["etat"] in ("active", "suspension", "cloture") else 1 if t["etat"] == "prete" else 2
        return [dict(t, libelle=ETATS[t["etat"]]) for t in sorted(travaux, key=rang) + fin]

    @staticmethod
    def _changer(c, ident, maintenant, **champs):
        c.execute("UPDATE file_missions SET version=version+1,maj=?," +
                  ",".join(k+"=?" for k in champs) + " WHERE id=?", (maintenant, *champs.values(), ident))

    @staticmethod
    def _clore_tache(c, options, texte):
        t = options.get("tache")
        if t:
            import planificateur
            planificateur.marquer_executee(t, texte, c)

    def commande(self, ident, version, action):
        with self.transaction() as c:
            m = c.execute("SELECT * FROM file_missions WHERE id=? AND version=?", (ident, version)).fetchone()
            if not m:
                raise ValueError(tr("file_missions.la_demande_a_change_actualise"))
            etat = m["etat"]
            now = self.temps()
            if action == "premier" and etat == "prete":
                self._changer(c, ident, now, priorite=now)
            elif action == "suspendre" and etat in ("active","prete"):
                self._changer(c, ident, now, etat="suspension" if etat == "active" else "suspendue")
            elif action == "reprendre" and etat in ATTENTE:
                self._changer(c, ident, now, etat="prete", motif="", priorite=now)
            elif action == "annuler" and (etat in ATTENTE or etat == "prete"):
                self._clore_tache(c, json.loads(m["options"]), tr("file_missions.occurrence_annulee_avant_la_fin"))
                self._changer(c, ident, now, etat="annulee", motif=motif_annulation(json.loads(m["suivi"])),
                              texte="", options="{}", suivi="{}")
            else:
                raise ValueError(tr("file_missions.action_incompatible_avec_letat_actuel"))

    def prendre(self):
        now = self.temps()
        with self.transaction() as c:
            if c.execute("SELECT stop FROM file_etat").fetchone()[0] or c.execute(
                    "SELECT 1 FROM file_missions WHERE etat IN ('active','suspension','cloture')").fetchone():
                return None
            # Une demande jamais partie ne détient rien. La remise en file ne lâche pas ses verrous.
            proprietaires = {}
            for item in c.execute("""SELECT id,options,suivi FROM file_missions WHERE debut IS NOT NULL
                    AND etat NOT IN ('terminee','annulee','erreur') ORDER BY id"""):
                for col in ("options", "suivi"):
                    for cle in json.loads(item[col]).get("ressources", []):
                        proprietaires.setdefault(cle, item["id"])
            for ligne in c.execute("SELECT * FROM file_missions WHERE etat='prete'" + ORDRE, (now-1200, now-1200)):
                m = dict(ligne)
                opts = m["options"] = json.loads(m["options"])
                m["suivi"] = json.loads(m["suivi"])
                besoins = set(opts.get("ressources", [])) | set(m["suivi"].get("ressources", []))
                if any(proprietaires.get(k, m["id"]) != m["id"] for k in besoins):
                    if m["motif"] != "Fichier réservé":
                        self._changer(c, m["id"], now, motif=tr("file_missions.fichier_reserve"))
                    continue
                t = opts.get("tache")
                if t and m["debut"] is None and not c.execute("""SELECT 1 FROM taches WHERE id=? AND active=1
                    AND prochaine=? AND consigne=? AND titre=?""",
                    (t["id"],t["prochaine"],m["texte"],t["titre"])).fetchone():
                    self._changer(c, m["id"], now, etat="annulee", motif=tr("file_missions.echeance_modifiee_ou_retiree"),
                                  texte="", options="{}", suivi="{}")
                    continue
                self._changer(c, m["id"], now, etat="active", priorite=0, motif="")
                m.update(etat="active",version=m["version"]+1)
                return m

    def rattacher(self, m, conversation, debut):
        with self.transaction() as c:
            c.execute("UPDATE file_missions SET conversation=?,debut=? WHERE id=?", (conversation,debut,m["id"]))
        m.update(conversation=conversation, debut=debut)

    def sauver(self, m):
        with self.transaction() as c:
            c.execute("UPDATE file_missions SET suivi=? WHERE id=?", (json.dumps(m["suivi"]), m["id"]))

    def finir(self, m, etat, motif="", bilan="", duree=0):
        with self.transaction() as c:
            final = etat in FIN or etat == "cloture"
            if final and etat != "terminee":
                self._clore_tache(c, m["options"], bilan or motif or ETATS[etat])
            self._changer(c, m["id"], self.temps(), etat=etat, motif=motif, bilan=bilan,
                          duree=round(m["duree"]+duree,2), priorite=-1 if etat == "prete" else 0,
                          **({"texte":"","options":"{}","suivi":"{}"} if final else {"suivi":json.dumps(m["suivi"])}))

    def suivie(self, conversation):
        with self.transaction(False) as c:
            return bool(c.execute("""SELECT 1 FROM file_missions WHERE conversation=? AND
                etat NOT IN ('terminee','erreur','annulee')""", (conversation,)).fetchone())

    def reserves(self, ident):
        with self.transaction(False) as c:
            result = set()
            for row in c.execute("""SELECT options,suivi FROM file_missions WHERE id<>? AND
                    etat IN ('suspendue','interrompue','moteur','ecran','ressource','prete') AND debut IS NOT NULL""",
                    (ident,)):
                for col in row:
                    result.update(json.loads(col).get("ressources", []))
            return result

def ressources(valeur):
    """Empreintes des chemins absolus, sans journaliser les chemins."""
    if isinstance(valeur, dict):
        return set().union(*(ressources(v) for v in valeur.values()))
    if isinstance(valeur, (tuple,list)):
        return set().union(*(ressources(v) for v in valeur))
    if not isinstance(valeur, str):
        return set()
    chemins = re.findall(r'(?i)[a-z]:[\\/][^<>|:"\r\n?*\]]+', valeur)
    # Inclure le chemin en milieu de phrase, même si la consigne continue après le nom.
    chemins += [s[:m.end()] for s in chemins for m in re.finditer(r"\.\w{1,10}(?=[ ,;!])", s)]
    return {empreinte(os.path.normcase(os.path.normpath(s.strip(" .,'")))) for s in chemins}


def bureau():
    """Témoin non persistant. Aucune touche ni aucun titre n'est lu."""
    if os.name == "nt":
        import ctypes
        api = ctypes.windll.user32
        info = (ctypes.c_uint32 * 2)(8, 0)
        if api.GetLastInputInfo(ctypes.byref(info)) and (fenetre := api.GetForegroundWindow()):
            return fenetre, info[1]
    return None


# Ce qui ouvre ou pilote une fenêtre depuis PowerShell, ou exécute un texte qu'on ne peut pas trier.
_OUVRE_UNE_FENETRE = {"start-process", "saps", "start", "invoke-item", "ii", "explorer", "explorer.exe", "out-gridview",
                      "ogv", "show-command", "invoke-expression", "iex", "invoke-command", "icm", "start-job", "sajb",
                      "add-type", "new-object"}
_ECRITURES_SANS_FENETRE = {"set-content", "add-content", "out-file", "new-item", "copy-item", "move-item", "rename-item",
                           "set-location", "compress-archive", "expand-archive", "export-csv"}


def interactif(cle, args=None):
    """Besoin du bureau uniquement. Les autorisations d'outil restent indépendantes."""
    args = args or {}
    mode = str(args.get("mode", "")).lower()
    if cle == "regarder":
        return str(args.get("ecran", "")).strip().lower() in ("true", "1", "oui", "yes", "vrai")
    if cle == "windows__ControlStatus":
        return False
    if cle == "windows__FileSystem":
        return mode not in ("read", "list", "search", "info")
    if cle == "windows__Registry":
        return mode not in ("get", "list")
    if cle in ("terminal__executer_powershell", "windows__PowerShell"):
        # Même analyseur que le tri des accords, y compris les commandes imbriquées.
        from agent import _analyse_ps, _FUSION_ERREURS, _powershell_lecture, _PS_LECTURE, _PS_STATIQUES_SURS
        texte = _FUSION_ERREURS.sub("", str(args.get("commande" if cle.startswith("terminal") else "command") or "")).strip()
        analyse = _analyse_ps(texte) if texte else None
        if not analyse or analyse.get("erreur") or re.search(
                r"(?i)::|[&\x60]|\.invoke\(|\b(?:clipboard|credential|ms-settings|sendkeys)\b",
                _PS_STATIQUES_SURS.sub("", texte)):
            return True
        noms = [(commande.get("nom") or "").lower() for commande in analyse.get("commandes", [])]
        if any(nom in _OUVRE_UNE_FENETRE for nom in noms):
            return True
        if _powershell_lecture(texte):   # lecture permise sans accord (docker ps, --version...) : aucune fenêtre
            return False
        # Au moindre doute, l'écran : une cmdlet inconnue peut lancer un programme ou fermer une fenêtre.
        return any(nom not in _PS_LECTURE and not nom.startswith("get-") and nom not in _ECRITURES_SANS_FENETRE
                   for nom in noms)
    return cle.startswith(("windows__", "programmes__lancer", "programmes__fermer", "logiciels__",
                           "terminal__executer", "retouche__ouvrir"))


class Suivi:
    """Références vers le carnet. Jamais de texte d’outil ou d’accord dans le suivi."""
    def __init__(self, file, mission):
        self.file, self.m = file, mission
        self.d = mission["suivi"]
        self.reprise = mission["debut"] is not None
        self.suspendre = None
        self.ecran = not self.reprise and not mission["options"].get("fond", True)
        self.temoin = None
        self.autres = file.reserves(mission["id"])
        self.anciens = dict(self.d.get("appels", {}))
        self.temps = time.monotonic()

    def obstacle(self, cle, args, envoi):
        if self.suspendre:
            return self.suspendre
        if not self.ecran and interactif(cle, args) and (not self.temoin or bureau() != self.temoin):
            self.suspendre = "ecran"
        elif self.autres and ressources(args) & self.autres:
            self.suspendre = "ressource"
        if self.suspendre:
            return self.suspendre
        if envoi and any(a.get("mail") == cle_envoi(envoi) for a in self.anciens.values()):
            return "mail"
        if self.anciens and any(a["cle"] == empreinte([cle,args]) and a.get("etat") != "echoue"
                                for a in self.anciens.values()) and not (
                cle == "windows__App" and args.get("mode") == "switch"):
            return "deja"
        return None

    def apres_geste(self, apres, cible=False, injecte=True):
        """Échantillon pris au retour de l'outil, jamais après le temps de réflexion. injecte=False : le geste
        (lancement d'un programme) ne frappe ni ne clique, donc aucune entrée ne doit apparaître pendant lui."""
        if not self.temoin or self.suspendre:
            return
        # Une fenêtre lancée peut apparaître après l'échantillon : seule une entrée postérieure au geste compte.
        actuel = bureau()
        if (not apres or not actuel or actuel[1] != apres[1] or (not injecte and apres[1] != self.temoin[1])
                or (not cible and (apres[0] != self.temoin[0] or actuel[0] != apres[0]))):
            self.suspendre = "ecran"
        else:
            self.temoin = actuel

    def depart(self, ident, cle, args, envoi, controle):
        appels = self.d.setdefault("appels", {})
        appels[ident] = dict(cle=empreinte([cle,args]), mail=cle_envoi(envoi), controle=controle,
                             depuis=time.time(), etat="a_confirmer")
        self.d["ressources"] = sorted(set(self.d.get("ressources", [])) | ressources(args))
        self.file.sauver(self.m)   # si le disque refuse, l'outil ne part pas

    def retour(self, ident, etat, reference=""):
        appel = self.d.get("appels", {}).get(ident)
        if appel is not None:
            appel.update(etat=etat, reference=reference or appel.get("reference", ""))
            self.file.sauver(self.m)

    def point(self):
        # Céder une fois après le tour complet. Seules les références nouvelles déclenchent ce passage.
        if not self.suspendre and any(a.get("reference") and a["etat"] == "a_confirmer"
                for i, a in self.d.get("appels", {}).items() if i not in self.anciens):
            if any(m["etat"] == "prete" for m in self.file.liste()):
                self.suspendre = "prete"
        if self.suspendre:
            raise Suspension(self.suspendre)
