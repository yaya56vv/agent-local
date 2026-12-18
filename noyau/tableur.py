"""Le calcul des sommes simples d'un tableau Excel, partage par les outils bureautique et pdf.

openpyxl ecrit une formule sans sa valeur et ne calcule rien : le programme calcule lui-meme les =SUM(B2:B5) simples,
pour les dire dans la reponse (modifier_excel) et verifier qu'un PDF les montre (convertir_en_pdf, reparation 8).
"""
import re

# Charge au demarrage du serveur, jamais pendant un appel : importe pendant un appel du serveur pdf, openpyxl faisait
# perdre la reponse de cet appel (essai du 29/11/2026, conversion bloquee).
import openpyxl
from openpyxl.utils import column_index_from_string

_SOMME = re.compile(r"^=\s*(?:SUM|SOMME)\(\s*([A-Z]{1,3})(\d+)\s*:\s*([A-Z]{1,3})(\d+)\s*\)$", re.IGNORECASE)


def total(feuille, formule):
    """Valeur d'une formule =SUM(B2:B5) simple de `feuille` (openpyxl), sinon None."""
    m = _SOMME.match(str(formule))
    if not m:
        return None
    c1, l1, c2, l2 = column_index_from_string(m[1]), int(m[2]), column_index_from_string(m[3]), int(m[4])
    valeurs = [feuille.cell(l, c).value for l in range(l1, l2 + 1) for c in range(c1, c2 + 1)]
    return sum(v for v in valeurs if isinstance(v, (int, float)) and not isinstance(v, bool))


def formules_sans_valeur(chemin):
    """Les formules d'un classeur .xlsx dont aucune valeur calculee n'est enregistree (ecrit par openpyxl) :
    liste de (feuille, case, formule, total calcule ici ou None)."""
    avec, valeurs = openpyxl.load_workbook(chemin), openpyxl.load_workbook(chemin, data_only=True)
    res = []
    try:
        for f in avec.worksheets:
            for ligne in f.iter_rows():
                for c in ligne:
                    if isinstance(c.value, str) and c.value.startswith("=") and \
                            valeurs[f.title][c.coordinate].value is None:
                        res.append((f.title, c.coordinate, c.value, total(f, c.value)))
    finally:
        avec.close()
        valeurs.close()
    return res
