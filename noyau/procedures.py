"""Procédures validées, conservées à côté de la fiche de compétence."""
import json
import math
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from jsonschema import Draft202012Validator

import competences
import enchainement
import reponses_directes


# Les indications MCP seules ne suffisent pas à déclarer un outil réexécutable.
# Cette liste couvre les lectures structurées, sans commande libre ni action externe.
# 9M (accord de l'utilisateur du 17/12/2026, Q2.2, Q2.3, Q4.1) : la place des disques, les programmes ouverts et la lecture du
# jour (hors ligne, regle 99) en plus.
OUTILS = {
    "sante__temperatures", "sante__evenements_recents", "sante__incidents_graves",
    "sante__demarrage_windows", "sante__sante_disques", "sante__processus_gourmands",
    "sante__fiche_materiel", "materiel__peripheriques_en_erreur", "materiel__details_peripherique",
    "bureautique__lire_word", "bureautique__lire_excel", "pdf__lire_pdf", "pdf__infos_pdf",
    "sante__espace_disques", "programmes__programmes_ouverts",
}
NOM_PARAMETRE = re.compile(r"[a-z][a-z0-9_]{0,39}")
REFERENCE = re.compile(r"\{\{([a-z][a-z0-9_]{0,39})\}\}")
CHEMIN_LOCAL = re.compile(r'[CEce]:[\\/][^":\r\n]+')
TYPES_PARAMETRES = (str, bool, int, float)
MAX_ETAPES = 12
# 9F (13/12/2026) : une procedure peut porter une phrase-motif « demande » (et « sauf »), ecrite par
# le programme et validee par l'utilisateur, jamais par le modele. Avec elle, la procedure se lance seule quand la demande y
# correspond (sans negation) ; sans elle, seulement par le bouton « Executer » de la fiche.
MOTIFS = ("demande", "sauf")
# 9M (Q2.1) : « reponse », le gabarit de reponses_directes par lequel le programme repond seul. Comme les phrases-motifs,
# ecrite par le programme et validee par l'utilisateur, jamais par le modele (retiree de toute proposition du modele).
DU_PROGRAMME = (*MOTIFS, "reponse")
# Les entetes que le programme met lui-meme devant une demande (app.py) : jamais compares aux phrases-motifs
_ENTETE = re.compile(r"^\[(?:tache planifiee|mission automatique lancee par n8n)[^\]]*\]\s*")
_FIN = re.compile(r"[\s?!.…]+$")

OUTIL_PROPOSITION = {"type": "function", "function": {
    "name": "proposer_procedure",
    "description": "Présente la procédure à l'utilisateur pour qu’il puisse la vérifier et l’enregistrer.",
    "parameters": {"type": "object", "required": ["etapes", "parametres"], "properties": {
        "etapes": {"type": "array", "items": {"type": "object", "required": ["titre", "outil", "arguments"],
            "properties": {"titre": {"type": "string"}, "outil": {"type": "string"}, "arguments": {"type": "object"}}}},
        "parametres": {"type": "object", "description": "Nom de chaque paramètre et valeur proposée par défaut."},
    }},
}}


def outils_disponibles(pupitre):
    return {nom: outil for nom, outil in pupitre.outils.items()
            if nom in OUTILS and outil["lecture"] and outil["niveau"] == "auto"}


def preparer(pupitre, definition, valeurs=None):
    """Valide la définition entière avant l'exécution et résout les arguments."""
    if not isinstance(definition, dict) or not {"etapes", "parametres"} <= set(definition) <= {
            "etapes", "parametres", *DU_PROGRAMME}:
        raise ValueError("La procédure doit contenir des étapes et des paramètres.")
    if "reponse" in definition and (definition["reponse"] not in reponses_directes.GABARITS
                                    or not definition.get("demande") or definition["parametres"]):
        raise ValueError("La réponse directe de la procédure est invalide (gabarit inconnu, phrase « demande » "
                         "absente ou paramètres).")
    for cle in MOTIFS:
        if cle in definition:
            try:
                if not isinstance(definition[cle], str) or not definition[cle] or len(definition[cle]) > 800:
                    raise re.error("")
                re.compile(definition[cle])
            except re.error:
                raise ValueError(f"La phrase « {cle} » de la procédure est invalide.") from None
    if len(json.dumps(definition, ensure_ascii=False, allow_nan=False)) > 16000:
        raise ValueError("La définition de la procédure est trop longue.")
    etapes, parametres = definition["etapes"], definition["parametres"]
    if not isinstance(etapes, list) or not 1 <= len(etapes) <= MAX_ETAPES:
        raise ValueError(f"Une procédure doit avoir entre 1 et {MAX_ETAPES} étapes.")
    if not isinstance(parametres, dict) or len(parametres) > MAX_ETAPES or any(
        not isinstance(nom, str) or not NOM_PARAMETRE.fullmatch(nom) or type(valeur) not in TYPES_PARAMETRES
        for nom, valeur in parametres.items()
    ):
        raise ValueError("Les paramètres doivent avoir un nom simple et une valeur par défaut.")
    proposition = valeurs is None
    if proposition:
        valeurs = parametres
    if not isinstance(valeurs, dict) or set(valeurs) != set(parametres) or any(
        (type(valeurs[nom]) is float and not math.isfinite(valeurs[nom]))
        or type(valeurs[nom]) is not type(defaut)
        and not (type(defaut) is float and type(valeurs[nom]) is int)
        for nom, defaut in parametres.items()
    ):
        raise ValueError("Les paramètres fournis ne correspondent pas à ceux de la procédure.")

    outils = outils_disponibles(pupitre)
    resultat, references = [], set()
    for i, etape in enumerate(etapes, 1):
        if not isinstance(etape, dict) or set(etape) != {"titre", "outil", "arguments"}:
            raise ValueError(f"Étape {i} incomplète.")
        titre, nom, arguments = etape["titre"], etape["outil"], etape["arguments"]
        if not isinstance(titre, str) or not titre.strip() or len(titre) > 160:
            raise ValueError(f"Titre invalide à l’étape {i}.")
        if not isinstance(nom, str) or nom not in outils or not isinstance(arguments, dict):
            raise ValueError(f"Outil absent, indisponible ou non pris en charge à l’étape {i}.")
        schema = outils[nom]["schema"]
        resolus = {}
        for cle, valeur in arguments.items():
            reference = None
            if isinstance(valeur, str) and ("{{" in valeur or "}}" in valeur):
                reference = REFERENCE.fullmatch(valeur)
                if not reference or reference[1] not in valeurs:
                    raise ValueError(f"Paramètre inconnu ou mal placé à l’étape {i}.")
                references.add(reference[1])
                valeur = valeurs[reference[1]]
            if cle == "chemin" and not (proposition and reference and valeur == ""):
                # L'outil et les garde-fous doivent recevoir le même chemin absolu,
                # y compris lorsqu'une jonction Windows redirige vers un autre dossier.
                if not isinstance(valeur, str) or not CHEMIN_LOCAL.fullmatch(valeur):
                    raise ValueError(f"Indique un chemin complet sur C: ou E: à l’étape {i}.")
                valeur = str(Path(valeur).resolve())
                if not CHEMIN_LOCAL.fullmatch(valeur):
                    raise ValueError(f"Emplacement de fichier non pris en charge à l’étape {i}.")
            resolus[cle] = valeur
        erreur = next(Draft202012Validator({**schema, "additionalProperties": False}).iter_errors(resolus), None)
        if erreur:
            raise ValueError(f"Arguments invalides à l’étape {i} ({nom}) : {erreur.message}")
        resultat.append({"titre": titre.strip(), "outil": nom, "arguments": resolus})
    if references != set(parametres):
        raise ValueError("La procédure déclare des paramètres inutilisés.")
    return resultat


def _chemin(nom):
    propre = competences.nom_propre(nom)
    dossier = competences.CLASSEUR.resolve() / propre
    chemin = dossier / "procedure.json"
    if not competences.NOM_VALIDE.fullmatch(propre) or chemin.resolve() != chemin:
        raise ValueError("Emplacement de la compétence invalide.")
    return chemin


def lire(nom):
    chemin = _chemin(nom)
    if not chemin.is_file():
        return None
    definition = json.loads(chemin.read_text(encoding="utf-8"))
    if (not isinstance(definition, dict) or not isinstance(definition.get("etapes"), list)
            or not isinstance(definition.get("parametres"), dict)
            or any(not isinstance(etape, dict) for etape in definition["etapes"])):
        raise ValueError("La procédure enregistrée est illisible.")
    return definition


def enregistrer(nom, definition):
    chemin = _chemin(nom)
    if not (chemin.parent / "SKILL.md").is_file():
        raise ValueError("Cette compétence n’existe plus.")
    # Une interruption pendant l'écriture laisse intacte la version enregistrée.
    fichier = NamedTemporaryFile(mode="w", encoding="utf-8", dir=chemin.parent, delete=False)
    provisoire = chemin.parent / fichier.name
    try:
        with fichier:
            json.dump(definition, fichier, indent=2, ensure_ascii=False, allow_nan=False)
        provisoire.replace(chemin)
    finally:
        provisoire.unlink(missing_ok=True)


def a_reponse_directe():
    """9M : les fiches dont la procedure porte une reponse directe (quelques fichiers, lus a chaque demande). Un fichier
    illisible est passe ici (il reste signale quand le trieur choisit sa fiche, comme avant)."""
    fiches = []
    for chemin in sorted(competences.CLASSEUR.glob("*/procedure.json")) if competences.CLASSEUR.is_dir() else []:
        try:
            if "reponse" in json.loads(chemin.read_text(encoding="utf-8")):
                fiches.append({"nom": chemin.parent.name})
        except (OSError, ValueError, TypeError):
            continue
    return fiches


def pour_la_demande(pupitre, demande, fiches, directes=True):
    """9F : la procedure qui se lance seule pour cette demande, ou None. Seulement celle d'une fiche trouvee par le
    trieur, qui porte une phrase-motif « demande », sans parametre, dont le motif apparait sans negation et dont le
    « sauf » n'apparait pas. Revérifiee entierement (preparer) : un outil absent ou une definition abimee = ValueError,
    et la mission suit son cours normal.
    9M : une procedure a reponse directe (directes=False : jamais) ne depend pas du trieur, mais sa phrase « demande »
    doit couvrir TOUTE la demande (entete du programme et ponctuation finale a part) : dans le doute, le modele."""
    t = _ENTETE.sub("", " ".join(competences._simple(demande).split()))
    entiere = _FIN.sub("", t)
    vues = set()
    for fiche in (a_reponse_directe() if directes else []) + list(fiches):
        if fiche["nom"] in vues:
            continue
        vues.add(fiche["nom"])
        definition = lire(fiche["nom"])
        if not definition or not definition.get("demande") or definition["parametres"] \
                or enchainement._motif(definition.get("sauf"), t):
            continue
        if "reponse" in definition:
            if not directes or not re.fullmatch(definition["demande"], entiere):
                continue
        elif not enchainement._voulu(definition["demande"], t):
            continue
        return {"fiche": fiche, "etapes": preparer(pupitre, definition, {}), "reponse": definition.get("reponse")}
    return None
