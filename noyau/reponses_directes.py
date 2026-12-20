"""9M (decision du 17/12/2026, Q2.1) : les reponses directes. Une procedure validee peut porter une « reponse » :
le nom d'un gabarit de ce fichier, par lequel le PROGRAMME ecrit la reponse a partir du resultat de ses lectures, sans
le modele. Chaque gabarit rend (texte de la fenetre, texte pour Telegram), ou None quand un resultat est absent, en
erreur ou d'une forme inattendue : la mission continue alors avec le modele, comme avant (jamais pire)."""
import re

from motifs import Motif
import etiquettes
from langue import t as tr

_FAUTE = re.compile("^(" + "|".join(map(re.escape, (etiquettes.ERREUR, etiquettes.REFUS, "Impossible",
                                                      etiquettes.DEJA_FAIT))) + ")", re.M)


def _nombre(valeur):
    """12.5 -> « 12,5 » ; 1999.1 -> « 1 999,1 » (espace insecable fine des milliers)."""
    entier, _, decimales = f"{float(valeur):,.1f}".rstrip("0").rstrip(".").partition(".")
    return entier.replace(",", tr("reponses_directes.milliers")) + (tr("reponses_directes.virgule") + decimales
                                                                    if decimales else "")


def _lisible(resultats, nombre):
    return len(resultats) == nombre and all(isinstance(r, str) and r.strip() and not _FAUTE.search(r)
                                            for r in resultats)


# ---------- les temperatures (sante__temperatures) ----------
_CAPTEUR = re.compile(r"^- (?P<appareil>.+?) \| (?P<nom>.+?) : (?P<valeur>[\d.]+) (?P<unite>°C|tr/min) "
                      r"\(min [\d.]+, max (?P<max>[\d.]+)\)(?: -> (?P<verdict>.+))?$")
_VERDICTS = {"A SURVEILLER": tr("reponses_directes.a_surveiller"), "ALERTE": tr("reponses_directes.alerte")}
# les capteurs d'une carte graphique, dans cet ordre, et leur nom dans la reponse
_CAPTEURS = {"puce": tr("reponses_directes.puce"), "point chaud": tr("reponses_directes.point_chaud"),
             "mémoire": tr("reponses_directes.memoire")}


def _carte(appareil):
    return re.sub(r"^NVIDIA GeForce |\s*Laptop GPU$", "", appareil).strip()


def _verdict(texte):
    for brut, dit in _VERDICTS.items():
        if texte.startswith(brut):
            reste = texte[len(brut):].strip()
            reste = reste.replace("pointe a ", "pointe à ").replace("demarrage", "démarrage")
            return f"{dit} {reste}".strip()
    return texte.lower()


def temperatures(resultats):
    if not _lisible(resultats, 1):
        return None
    capteurs = [m.groupdict() for l in resultats[0].splitlines() if (m := _CAPTEUR.match(l.strip()))]
    temp = [c for c in capteurs if c["unite"] == "°C"]
    processeur = next((c for c in temp if "package" in c["nom"].lower()), None)
    cartes = {}
    for c in temp:
        n = c["nom"].lower()
        if "gpu" in c["appareil"].lower() or "geforce" in c["appareil"].lower():
            sorte = "puce" if n == "gpu core" else "mémoire" if "memory junction" in n else \
                "point chaud" if "hot spot" in n else None
            if sorte:
                cartes.setdefault(_carte(c["appareil"]), {})[sorte] = c
    if not processeur or not cartes:
        return None
    lignes = [tr("reponses_directes.processeur_c_au_plus_c", v1=_nombre(processeur['valeur']), v2=_nombre(processeur['max']))]
    for nom, parts in sorted(cartes.items()):
        morceaux = [tr("reponses_directes.capteur", nom=dit, v1=_nombre(parts[s]['valeur']))
                    for s, dit in _CAPTEURS.items() if s in parts]
        if "mémoire" in parts:
            morceaux[-1] += tr("reponses_directes.au_plus_c", v1=_nombre(parts['mémoire']['max']))
        lignes.append(tr("reponses_directes.ligne_carte", nom=nom) + ", ".join(morceaux))
    if (vive := [float(c["valeur"]) for c in temp if c["nom"].lower().startswith("dimm")]):
        lignes.append(tr("reponses_directes.memoire_vive_c", v1=_nombre(max(vive))))
    for c in temp:
        if c["nom"].lower() == "composite temperature":
            lignes.append(tr("reponses_directes.disque", v1=c['appareil'].strip(), v2=_nombre(c['valeur'])))
    signales = [tr("reponses_directes.signale", v1=_carte(c['appareil']), v2=c['nom'], v3=_verdict(c['verdict']))
                for c in temp if c["verdict"]]
    entre = tr("reponses_directes.entre_signales")
    fin = (tr("reponses_directes.tout_est_dans_les_normes") if not signales
           else tr("reponses_directes.a_signaler", v1=entre.join(signales)))
    texte = tr("reponses_directes.temperatures_de_ton_pc_relevees") + "\n".join(lignes) + "\n\n" + fin
    return texte, texte


# ---------- la place des disques (sante__espace_disques) ----------
# la ligne de mcp_sante.volume, dans les deux langues
_VOLUME = Motif(r"^Volume (?P<lettre>[A-Z]:) \((?P<nom>[^)]*)\) : (?P<libre>[\d.]+) Go libres sur "
                r"(?P<taille>[\d.]+) Go \((?P<pour>\d+) % libres\)$",
                r"^Volume (?P<lettre>[A-Z]:) \((?P<nom>[^)]*)\): (?P<libre>[\d.]+) GB free of "
                r"(?P<taille>[\d.]+) GB \((?P<pour>\d+) % free\)$")


def espace_disques(resultats):
    if not _lisible(resultats, 1):
        return None
    volumes = [m.groupdict() for l in resultats[0].splitlines() if (m := _VOLUME.match(l.strip()))]
    if not volumes:
        return None
    lignes = [f"- {v['lettre']}" + (tr("reponses_directes.nom_du_volume", nom=v["nom"])
                                     if v["nom"] not in (tr("mcp_sante.volume_sans_nom"), "") else "")
              + tr("reponses_directes.go_libres_sur_go_libres", v1=_nombre(v['libre']), v2=_nombre(v['taille']), v3=v['pour'])
              for v in volumes]
    texte = tr("reponses_directes.place_sur_tes_disques_relevee") + "\n".join(lignes)
    return texte, texte


# ---------- les programmes ouverts (programmes__programmes_ouverts) ----------
_PROGRAMME = re.compile(r"^(?P<nom>.+?) \(PID \d+\)(?: (?P<titre>.*))?$")


def programmes_ouverts(resultats):
    if not _lisible(resultats, 1):
        return None
    brut = resultats[0].strip()
    if brut.startswith("Rien de correspondant"):
        texte = tr("reponses_directes.aucun_programme_n_a_de")
        return texte, texte
    ouverts = [m.groupdict() for l in brut.splitlines() if (m := _PROGRAMME.match(l.strip()))]
    if not ouverts:
        return None
    noms = list(dict.fromkeys(p["nom"] for p in ouverts))
    fenetre = [f"- {p['nom']}" + (f" : {p['titre']}" if p["titre"] and p["titre"] != "[arriere-plan]" else "")
               for p in ouverts]
    # Q2.4 de l'utilisateur : un titre de fenetre peut nommer un document personnel ; sur Telegram, le nom du programme seul
    return (tr("reponses_directes.programmes_ouverts_en_ce_moment", v1=len(noms)) + "\n".join(fenetre),
            tr("reponses_directes.programmes_ouverts_en_ce_moment_2", v1=len(noms)) + ", ".join(noms) + ".")


GABARITS = {"temperatures": temperatures, "espace_disques": espace_disques, "programmes_ouverts": programmes_ouverts}


def rediger(nom, resultats):
    """(fenetre, telegram), ou None : le modele prend alors la suite. Un gabarit qui plante ne gache jamais la mission."""
    try:
        return GABARITS[nom](list(resultats))
    except Exception:
        return None
