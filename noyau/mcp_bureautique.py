"""MCP bureautique d'Agent Local : documents Word (.docx) et tableaux Excel (.xlsx), sans Internet ni Office
(decision du 14/11/2026 : CV, lettres, tableaux). Les outils de creation fabriquent toujours un NOUVEAU fichier
et refusent d'ecraser un fichier existant (il faut un autre nom).
Outils : lire_word, lire_excel (libres) ; creer_word, creer_excel ; modifier_excel, remplacer_dans_word (modifient un
fichier existant : accord de l'utilisateur, copie dans le filet avant).
"""
import copy
import os
import re
from collections import Counter

import docx
import docx.text.paragraph
import openpyxl
import tableur
from etats import sans_marques as _sans_marques   # 9G : la meme ligne que relit le controle
from docx.shared import Pt
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from langue import t as tr
import etiquettes

serveur = FastMCP("bureautique")
LECTURE = ToolAnnotations(readOnlyHint=True)
LIMITE = 15000


def _chemin_neuf(chemin, extension, remplacer=False):
    """remplacer (8g, 8t) : un fichier cree par la mission ou un Word / Excel de l'utilisateur, ce que verifie agent.py."""
    chemin = os.path.abspath(chemin.strip().strip('"'))
    if not chemin.lower().endswith(extension):
        chemin += extension
    if os.path.exists(chemin) and not (remplacer and os.path.isfile(chemin)):
        return None, etiquettes.tete(etiquettes.REFUS) + tr("mcp_bureautique.refus_existe_deja_choisis_un", chemin=chemin)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    return chemin, ""


@serveur.tool(annotations=LECTURE, description=tr("outil.bureautique.lire_word"))
def lire_word(chemin: str) -> str:
    try:
        d = docx.Document(chemin.strip().strip('"'))
    except Exception as e:
        return etiquettes.tete(etiquettes.ERREUR) + tr("mcp_bureautique.erreur_impossible_d_ouvrir_ce", e=e)
    lignes = []
    for p in d.paragraphs:
        if p.text.strip():
            style = (p.style.name or "").lower()
            prefixe = "# " if "heading 1" in style or "titre 1" in style or style == "title" else \
                      "## " if "heading" in style or "titre" in style else ""
            lignes.append(prefixe + p.text)
    for i, t in enumerate(d.tables, 1):
        lignes.append(f"\n[Tableau {i}]")
        for r in t.rows:
            lignes.append(" | ".join(c.text.strip() for c in r.cells))
    texte = "\n".join(lignes) or tr("mcp_bureautique.document_vide")
    return texte[:LIMITE] + ("\n[... coupe]" if len(texte) > LIMITE else "")


@serveur.tool(annotations=LECTURE, description=tr("outil.bureautique.lire_excel"))
def lire_excel(chemin: str, feuille: str = "", lignes_max: int = 200) -> str:
    try:
        cl = openpyxl.load_workbook(chemin.strip().strip('"'), data_only=True, read_only=True)
    except Exception as e:
        return etiquettes.tete(etiquettes.ERREUR) + tr("mcp_bureautique.erreur_impossible_d_ouvrir_ce_2", e=e)
    f = cl[feuille] if feuille and feuille in cl.sheetnames else cl[cl.sheetnames[0]]
    # formules jamais calculees par Excel : la valeur est vide, on montre alors la formule elle-meme
    classeur_brut = openpyxl.load_workbook(chemin.strip().strip('"'), data_only=False, read_only=True)
    try:
        return _lire_feuille(cl, f, classeur_brut[f.title], lignes_max)
    finally:   # en lecture seule, openpyxl garde le fichier ouvert : il resterait verrouille pour l'utilisateur
        cl.close()
        classeur_brut.close()


def _lire_feuille(cl, f, brut, lignes_max):
    sortie = [f"Feuilles : {', '.join(cl.sheetnames)} | lue : {f.title}"]
    for n, (ligne, formules) in enumerate(zip(f.iter_rows(values_only=True), brut.iter_rows(values_only=True)), 1):
        if n > max(1, min(int(lignes_max), 2000)):
            sortie.append(tr("mcp_bureautique.lignes_suivantes_non_affichees"))
            break
        valeurs = [v if v is not None else (fo if isinstance(fo, str) and fo.startswith("=") else None)
                   for v, fo in zip(ligne, formules)]
        if any(v is not None for v in valeurs):
            sortie.append(f"{n}: " + " | ".join("" if v is None else str(v) for v in valeurs))
    texte = "\n".join(sortie)
    return texte[:LIMITE] + ("\n[... coupe]" if len(texte) > LIMITE else "")


def _ajouter_texte(paragraphe, texte):
    """Gere **gras** dans une ligne."""
    for i, morceau in enumerate(re.split(r"\*\*", texte)):
        if morceau:
            paragraphe.add_run(morceau).bold = (i % 2 == 1)


@serveur.tool(description=tr("outil.bureautique.creer_word"))
def creer_word(chemin: str, contenu: str, remplacer: bool = False) -> str:
    chemin, erreur = _chemin_neuf(chemin, ".docx", remplacer)
    if erreur:
        return erreur
    d = docx.Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(11)
    tableau = []

    def vider_tableau():
        if tableau:
            t = d.add_table(rows=len(tableau), cols=max(len(r) for r in tableau))
            t.style = tr("mcp_bureautique.table_grid")
            for i, r in enumerate(tableau):
                for j, v in enumerate(r):
                    t.cell(i, j).text = v
                    if i == 0:
                        for run in t.cell(i, j).paragraphs[0].runs:
                            run.bold = True
            tableau.clear()

    for ligne in contenu.splitlines():
        brut = ligne.rstrip()
        if brut.startswith("|"):
            cellules = [c.strip() for c in brut.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cellules if c):
                tableau.append(cellules)
            continue
        vider_tableau()
        if brut.startswith("## "):
            d.add_heading(brut[3:], level=2)
        elif brut.startswith("# "):
            d.add_heading(brut[2:], level=1)
        elif brut.lstrip().startswith(("- ", "* ")):
            _ajouter_texte(d.add_paragraph(style=tr("mcp_bureautique.list_bullet")), brut.lstrip()[2:])
        elif brut.strip():
            _ajouter_texte(d.add_paragraph(), brut)
    vider_tableau()
    d.save(chemin)
    return etiquettes.tete(etiquettes.WORD_CREE) + str(chemin)


@serveur.tool(description=tr("outil.bureautique.creer_excel"))
def creer_excel(chemin: str, lignes: list[list], feuille: str = "Feuille1", remplacer: bool = False) -> str:
    chemin, erreur = _chemin_neuf(chemin, ".xlsx", remplacer)
    if erreur:
        return erreur
    if not lignes:
        return etiquettes.tete(etiquettes.ERREUR) + tr("mcp_bureautique.erreur_aucune_ligne_a_ecrire")
    cl = openpyxl.Workbook()
    f = cl.active
    f.title = feuille[:31] or "Feuille1"
    for r in lignes:
        f.append([v for v in (r if isinstance(r, list) else [r])])
    for c in f[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
    for j, col in enumerate(f.columns, 1):
        largeur = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        f.column_dimensions[get_column_letter(j)].width = min(60, max(10, largeur + 2))
    f.freeze_panes = "A2"
    cl.save(chemin)
    return etiquettes.tete(etiquettes.EXCEL_CREE) + str(chemin) + tr("mcp_bureautique.tableau_excel_cree_lignes", v1=len(lignes))


def _forme(formule):
    """« =SUM(E2:E4) » -> « =SUM(E:E) » : une formule reconnue meme quand ses lignes ont bouge."""
    return re.sub(r"(\$?[A-Z]{1,3})\$?\d+", r"\1", formule.upper().replace(" ", ""))


def _existant(chemin, extension):
    chemin = os.path.abspath(chemin.strip().strip('"'))
    if not chemin.lower().endswith(extension):
        return None, etiquettes.tete(etiquettes.ERREUR) + f"{chemin} n'est pas un fichier {extension}."
    if not os.path.isfile(chemin):
        return None, etiquettes.tete(etiquettes.ERREUR) + f"{chemin} n'existe pas (pour un nouveau fichier : creer_{'excel' if extension == '.xlsx' else 'word'})."
    return chemin, ""


@serveur.tool()
def modifier_excel(chemin: str, lignes: list[list], feuille: str = "") -> str:
    """Modifie un tableau Excel (.xlsx) QUI EXISTE DEJA : la feuille (la premiere par defaut) est reecrite avec 'lignes',
    toutes les lignes, en-tetes compris, dans l'ordre voulu (pour ajouter une ligne : redonne le tableau entier avec la
    nouvelle ligne a sa place, et la formule du total elargie, ex. '=SUM(B2:B5)'). Les autres feuilles ne changent pas.
    Le fichier d'origine est remplace : Agent Local en garde une copie (annulable). Lis-le d'abord avec lire_excel."""
    chemin, erreur = _existant(chemin, ".xlsx")
    if erreur:
        return erreur
    if not lignes:
        return etiquettes.tete(etiquettes.ERREUR) + "aucune ligne a ecrire."
    try:
        cl = openpyxl.load_workbook(chemin)
    except Exception as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"impossible d'ouvrir ce fichier Excel ({e})."
    if feuille and feuille not in cl.sheetnames:
        return etiquettes.tete(etiquettes.ERREUR) + f"pas de feuille « {feuille} » (feuilles : {', '.join(cl.sheetnames)})."
    f = cl[feuille] if feuille else cl[cl.sheetnames[0]]
    if f.max_row > 2000:
        return etiquettes.tete(etiquettes.ERREUR) + "feuille de plus de 2000 lignes, trop grande pour etre reecrite par cet outil."
    largeur = max(f.max_column, max(len(r) if isinstance(r, list) else 1 for r in lignes))
    # reparation 8 (29/11/2026) : la formule du total remplacee par 9 sans le dire. Une formule remplacee par un
    # nombre est maintenant dite dans le resultat.
    formules = {(c.row, c.column): c.value for ligne in f.iter_rows() for c in ligne
                if isinstance(c.value, str) and c.value.startswith("=")}
    for l in range(1, max(f.max_row, len(lignes)) + 1):   # ancienne feuille effacee, valeurs seulement
        for c in range(1, largeur + 1):
            f.cell(l, c).value = None
    for l, r in enumerate(lignes, 1):
        for c, v in enumerate(r if isinstance(r, list) else [r], 1):
            f.cell(l, c).value = v
    for c in f[1]:
        if c.value is not None:
            c.font = Font(bold=True)
    try:
        cl.save(chemin)
    except PermissionError:
        return etiquettes.tete(etiquettes.ERREUR) + f"{chemin} est ouvert dans un autre programme (Excel ?) : ferme-le puis recommence."
    totaux = [f"ligne {l} : {v} = {t}" for l, r in enumerate(lignes, 1)
              for v in (r if isinstance(r, list) else [r]) if (t := tableur.total(f, v)) is not None]
    # 8e (30/11/2026) : comparees par colonne et par contenu, sans numero de ligne. Un total qui descend d'une ligne
    # (=SUM(E2:E4) en E5 devenu =SUM(E2:E5) en E6) n'est pas une formule remplacee ; un total devenu un nombre, si.
    disparues = Counter((c, _forme(v)) for (_, c), v in formules.items()) - Counter(
        (c, _forme(v)) for r in lignes for c, v in enumerate(r if isinstance(r, list) else [r], 1)
        if isinstance(v, str) and v.startswith("="))
    remplacees = [f"{get_column_letter(c)}{l} ({ancienne} remplacee par le nombre {f.cell(l, c).value})"
                  for (l, c), ancienne in formules.items() if disparues[(c, _forme(ancienne))]
                  and isinstance(f.cell(l, c).value, (int, float)) and not isinstance(f.cell(l, c).value, bool)]
    return (etiquettes.tete(etiquettes.EXCEL_MODIFIE) + f"{chemin} (feuille {f.title}, {len(lignes)} lignes)."
            + (f" Totaux calcules : {' ; '.join(totaux)}." if totaux else "")
            + (f" ATTENTION, formule(s) remplacee(s) par un nombre fixe : {' ; '.join(remplacees)}. Dis-le a l'utilisateur ; "
               "pour un PDF, garde la formule : convertir_en_pdf recalcule les formules." if remplacees else ""))


def _remplacer_passage(paragraphes, lignes, nouvelles):
    """8g (seance 14.3 : un passage de plusieurs paragraphes « introuvable » alors que lire_word le montrait) : les
    paragraphes non vides qui se suivent et portent `lignes` (la premiere peut finir un paragraphe, la derniere en
    commencer un) recoivent `nouvelles` : un paragraphe par ligne, les paragraphes en trop sont retires, les lignes en
    plus prennent le style du dernier. Rend 1 si le passage a ete remplace, sinon 0."""
    pleins = [p for p in paragraphes if p.text.strip()]
    textes = [" ".join(p.text.split()) for p in pleins]
    n = len(lignes)
    for i in range(len(pleins) - n + 1):
        bloc = textes[i:i + n]
        if not (bloc[0].endswith(lignes[0]) and bloc[-1].startswith(lignes[-1])
                and all(t == l for t, l in zip(bloc[1:-1], lignes[1:-1]))):
            continue
        avant, apres = bloc[0][:len(bloc[0]) - len(lignes[0])], bloc[-1][len(lignes[-1]):]
        nouvelles = list(nouvelles) or [""]
        nouvelles[0], nouvelles[-1] = avant + nouvelles[0], nouvelles[-1] + apres
        cibles = pleins[i:i + n]
        for k, texte in enumerate(nouvelles):
            if k < len(cibles):
                p = cibles[k]
            else:   # une ligne de plus : un paragraphe copie du dernier, place juste apres lui
                copie = copy.deepcopy(p._p)
                p._p.addnext(copie)
                p = docx.text.paragraph.Paragraph(copie, p._parent)
                cibles.append(p)
            for j, r in enumerate(p.runs):
                r.text = texte if j == 0 else ""
            if not p.runs:
                p.add_run(texte)
        for p in cibles[len(nouvelles):]:   # des paragraphes en trop : retires
            p._p.getparent().remove(p._p)
        return 1
    return 0


@serveur.tool()
def remplacer_dans_word(chemin: str, ancien: str, nouveau: str) -> str:
    """Remplace un texte dans un document Word (.docx) QUI EXISTE DEJA (paragraphes, tableaux, en-tetes et pieds de
    page), partout ou il apparait. La mise en forme du paragraphe touche peut etre simplifiee si le texte cherche est
    a cheval sur deux styles. Le fichier d'origine est remplace : Agent Local en garde une copie (annulable)."""
    chemin, erreur = _existant(chemin, ".docx")
    if erreur:
        return erreur
    if not ancien:
        return etiquettes.tete(etiquettes.ERREUR) + "le texte a remplacer est vide."
    try:
        d = docx.Document(chemin)
    except Exception as e:
        return etiquettes.tete(etiquettes.ERREUR) + f"impossible d'ouvrir ce document Word ({e})."

    def paragraphes():
        def dans(conteneur):
            yield from conteneur.paragraphs
            for t in conteneur.tables:
                for rangee in t.rows:
                    for cellule in rangee.cells:
                        yield from dans(cellule)
        yield from dans(d)
        for s in d.sections:
            for partie in (s.header, s.footer):
                yield from dans(partie)

    total = 0
    lignes = [_sans_marques(l) for l in ancien.splitlines() if _sans_marques(l)]
    if len(lignes) > 1:   # 8g : un passage sur plusieurs paragraphes qui se suivent
        total = _remplacer_passage(list(d.paragraphs), lignes, [_sans_marques(l) for l in nouveau.splitlines()
                                                                 if _sans_marques(l)])
    else:
        cherche = ancien if any(ancien in p.text for p in paragraphes()) else (lignes[0] if lignes else ancien)
        if cherche != ancien:   # 8g : la mise en forme ecrite par lire_word ou creer_word (#, -, **) n'est pas dans le fichier
            nouveau = _sans_marques(nouveau)
        for p in paragraphes():
            n = p.text.count(cherche)
            if not n:
                continue
            total += n
            runs = [r for r in p.runs if cherche in r.text]
            if sum(r.text.count(cherche) for r in runs) == n:   # le texte tient dans ses morceaux : mise en forme gardee
                for r in runs:
                    r.text = r.text.replace(cherche, nouveau)
            else:
                texte = p.text.replace(cherche, nouveau)
                for i, r in enumerate(p.runs):
                    r.text = texte if i == 0 else ""
    if not total:
        return (etiquettes.tete(etiquettes.ERREUR) + f"le texte « {ancien[:80]} » est introuvable dans {chemin} (rien n'a ete change). Copie-le "
                "tel que lire_word le montre, sans #, - ni ** ; un passage sur plusieurs paragraphes doit les prendre "
                "dans l'ordre, chacun sur sa ligne ; sinon remplace un paragraphe a la fois.")
    try:
        d.save(chemin)
    except PermissionError:
        return etiquettes.tete(etiquettes.ERREUR) + f"{chemin} est ouvert dans un autre programme (Word ?) : ferme-le puis recommence."
    return etiquettes.tete(etiquettes.WORD_MODIFIE) + f"{chemin} ({total} remplacement(s))."


if __name__ == "__main__":
    serveur.run()
