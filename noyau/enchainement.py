"""Le garde-fou d'enchainement (decision du 28/11/2026).

Une fiche dont l'ordre compte declare ses etapes obligatoires dans etapes.json, a cote de SKILL.md (comme
procedure.json) : le modele ne l'ecrit jamais, une fiche amelioree garde donc ses etapes. Pour ces fiches seulement :
  - le programme affiche le plan a partir des etapes et coche chacune quand son outil a reussi (plus d'etape cochee
    trop tot, plus d'etape_faite a attendre) ;
  - un geste qui saute une etape (ou un outil « bloque » tant que la reponse n'est pas rendue, ex. deplacer des mails
    avant d'avoir presente le tri) recoit « ETAPE ATTENDUE » au lieu d'etre lance, 3 fois au plus par mission ; ensuite
    le modele reprend la main librement. Les lectures et les autres outils restent libres ;
  - une reponse rendue alors qu'il reste une etape recoit un rappel, une fois.
Aucun appel au modele. Rien ne change pour les autres demandes, ni pour les temoins du banc.

etapes.json : {"demande": motif, "sauf": motif, "etapes": [{"titre", "outils": [...], "contient": texte des arguments,
"si": motif de la demande, "ordre": false (jamais refuse, seulement coche), "reponse": "fin" ou "question",
"questions": [les questions que la fiche veut entendre, l'une au moins dans la reponse ; 12/12/2026],
"bloque": [outils], "preuve": "fichier"}]} ; motifs sur la demande sans accents. Une etape « preuve: fichier » ne se
coche pas par son outil (Ctrl+Maj+S n'ouvre que la fenetre « Enregistrer sous », 29/11/2026) : seulement quand un
fichier cite pendant la mission existe vraiment sur le disque, ecrit depuis le debut de la mission."""
import json
import re

import competences
import etiquettes
from motifs import Motif

FICHIER = "etapes.json"
REFUS_MAX = 3   # puis le modele reprend la main (L'utilisateur)
PREFIXE = etiquettes.ETAPE_ATTENDUE   # jamais « REFUS » : ce n'est pas une panne (ni reparation ciblee, ni reflexion longue)


def _motif(m, texte):
    return bool(m) and bool(re.search(m, texte))


# « ecris bonjour sans enregistrer » ne demande pas d'enregistrer (reparation 8b, 29/11/2026) : une condition « si »
# ne compte que pour un mot qui n'est pas nie
_NIE_AVANT = Motif(r"(?:\bsans|\bne pas|\bn'|\bne)\s+(?:\w+\s+){0,1}$",
                   r"(?:\bwithout|\bdo not|\bdon't|\bdont|\bnot|\bno|\bnever)\s+(?:\w+\s+){0,1}$")
_NIE_APRES = re.compile(r"^\w*\s+(?:\w+\s+)?pas\b")


def _voulu(m, texte):
    """Le motif de la demande apparait au moins une fois sans negation."""
    for x in re.finditer(m, texte) if m else ():
        if not _NIE_AVANT.search(texte[max(0, x.start() - 25):x.start()]) and not _NIE_APRES.match(texte[x.start():x.start() + 30]):
            return True
    return False


def suivre(fiches, demande):
    """Le suivi des etapes obligatoires de la premiere fiche trouvee qui en declare, ou None."""
    t = " ".join(competences._simple(demande).split())
    for f in fiches:
        try:
            chemin = competences.CLASSEUR / competences.nom_propre(f["nom"]) / FICHIER
            d = json.loads(chemin.read_text(encoding="utf-8")) if chemin.is_file() else None
        except (OSError, ValueError):
            d = None
        if not isinstance(d, dict):
            continue
        # une fiche dont la demande ne correspond pas laisse sa place a la suivante (revue de securite du 29/11/2026 :
        # avant, la premiere fiche qui ne correspondait pas coupait le garde-fou pour toutes les autres)
        if (d.get("demande") and not _motif(d["demande"], t)) or _motif(d.get("sauf"), t):
            continue
        etapes = [e for e in d.get("etapes") or [] if isinstance(e, dict) and e.get("titre")
                  and (not e.get("si") or _voulu(e["si"], t))]
        if etapes:
            return Suivi(f["nom"], etapes)
    return None


def _questions_posees(etape, reponse):
    """La fin de la reponse pose une question ; si l'etape nomme ses questions, l'une d'elles au moins (aux accents, a
    la casse et aux espaces pres). 12/12/2026 : « Tu veux que je t'explique… ? » passait pour une question ouverte."""
    fin = reponse.strip()[-600:]
    if "?" not in fin[-400:]:
        return False
    simple = lambda x: " ".join(re.sub(r"[^\w?]+", " ", competences._simple(x)).split())
    return not etape.get("questions") or any(simple(x) in simple(fin) for x in etape["questions"])


class Suivi:
    def __init__(self, fiche, etapes):
        self.fiche, self.etapes, self.faites, self.refus, self.rappel = fiche, etapes, set(), 0, False

    def titres(self):
        return [e["titre"] for e in self.etapes]

    def reponses(self):
        """Numeros (1, 2...) des etapes qui sont la reponse : cochees avec la reponse finale."""
        return {i for i, e in enumerate(self.etapes, 1) if e.get("reponse")}

    def _etape(self, cle, arguments):
        for i, e in enumerate(self.etapes):
            if cle in (e.get("outils") or ()) and (not e.get("contient") or e["contient"] in arguments):
                return i
        return None

    def _manquante(self, avant):
        """La premiere etape a faire avant l'etape d'indice avant (hors reponses), ou None."""
        return next((j for j in range(avant) if j not in self.faites and not self.etapes[j].get("reponse")), None)

    def avant_geste(self, cle, arguments):
        """Le message qui remplace le geste, ou None (le geste est lance)."""
        if self.refus >= REFUS_MAX:
            return None
        bloquant = next((e for e in self.etapes if cle in (e.get("bloque") or ())), None)
        i = self._etape(cle, arguments)
        manque = None
        if bloquant:
            message = (f"{PREFIXE} (fiche {self.fiche}) : « {bloquant['titre']} ». Cet outil ne sert qu'apres la "
                       "reponse de l'utilisateur : termine maintenant par ta reponse, sans le lancer.")
        elif i is not None and self.etapes[i].get("ordre", True) and i not in self.faites \
                and (manque := self._manquante(i)) is not None:
            e = self.etapes[manque]
            message = (f"{PREFIXE} (fiche {self.fiche}) : d'abord l'etape {manque + 1}, « {e['titre']} »"
                       + (f" (outil {' ou '.join(e['outils'])})" if e.get("outils") else "")
                       + ". Fais-la, puis reprends ce geste. Rien n'a ete lance.")
        else:
            return None
        self.refus += 1
        return message

    def apres_geste(self, cle, arguments, fichier_present=lambda: False):
        """Le geste a reussi : les numeros des etapes a cocher. Une etape ne se coche que si celles d'avant sont faites
        (un outil qui sert a plusieurs etapes, comme Type ou lire_page, coche la bonne) ; une etape « preuve: fichier »
        se coche des que le fichier est la (fichier_present), quel que soit le geste."""
        cochees = []
        for i, e in enumerate(self.etapes):
            if i in self.faites or e.get("reponse") or self._manquante(i) is not None:
                continue
            if e.get("preuve") == "fichier":
                if not fichier_present():
                    break
            elif not (cle in (e.get("outils") or ()) and (not e.get("contient") or e["contient"] in arguments)):
                continue
            self.faites.add(i)
            cochees.append(i + 1)
            if e.get("preuve") != "fichier":
                break   # un geste coche une seule etape d'outil
        return cochees

    def avant_reponse(self, reponse):
        """Le rappel avant de rendre (une fois par mission), ou None."""
        if self.rappel:
            return None
        manque = self._manquante(len(self.etapes))
        if manque is not None:
            e = self.etapes[manque]
            message = (f"(Verification interne, l'utilisateur ne la lit pas.) {PREFIXE} (fiche {self.fiche}) : il reste l'etape "
                       f"{manque + 1}, « {e['titre']} »" + (f" (outil {' ou '.join(e['outils'])})" if e.get("outils")
                                                            else "")
                       + ". Fais-la maintenant, puis redonne ta reponse ; si tu ne peux pas, dis a l'utilisateur pourquoi.")
        elif (q := next((e for e in self.etapes if e.get("reponse") == "question"), None)) \
                and not _questions_posees(q, reponse):
            voulues = q.get("questions") or []
            message = (f"(Verification interne, l'utilisateur ne la lit pas.) {PREFIXE} (fiche {self.fiche}) : ta reponse doit "
                       + ("se terminer par les questions de la fiche, mot pour mot : "
                          + " ".join(f"« {x} »" for x in voulues) + " ; ne propose ni explication ni choix. "
                          if voulues else "se terminer par une ou deux questions a l'utilisateur, sans rien expliquer ; ")
                       + "L'explication viendra apres sa reponse. Redonne ta reponse ainsi, complete.")
        else:
            return None
        self.rappel = True
        return message

    def alerte_finale(self):
        """Apres le rappel, une etape obligatoire toujours pas faite : la ligne que le programme ajoute lui-meme a la
        reponse (reparation 8c, 29/11/2026 : « j'ai ecrit bonjour », redit mot pour mot apres le rappel, sans aucune
        frappe), ou None."""
        manque = self._manquante(len(self.etapes)) if self.rappel else None
        if manque is None:
            return None
        return f"\n\n(Attention, Agent Local : l'étape « {self.etapes[manque]['titre']} » n'a pas été faite.)"

    def contexte(self):
        """La ligne de la fin du fil : ou en sont les etapes obligatoires (change a chaque etape, sans toucher au
        debut de la conversation)."""
        prochaine = self._manquante(len(self.etapes))
        lignes = [f"{i}. {e['titre']}" + (" (faite)" if i - 1 in self.faites else
                                          " <- MAINTENANT" if i - 1 == prochaine else "")
                  for i, e in enumerate(self.etapes, 1)]
        return (f"\nETAPES OBLIGATOIRES DE LA FICHE {self.fiche} (dans cet ordre ; le programme les coche lui-meme "
                "quand leur outil a reussi, n'appelle pas etape_faite pour elles) :\n" + "\n".join(lignes))
