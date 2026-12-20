"""MCP pdf d'Agent Local : lire ET ecrire des PDF, sans Internet (11/11/2026).
Bibliotheques : pypdf (lecture, assemblage, extraction, formulaires) et reportlab (creation), toutes deux sous licence BSD.
Securite : le fichier d'origine n'est jamais modifie et un fichier existant n'est jamais ecrase (on cree toujours un
nouveau fichier) ; seuls les dossiers passes en arguments au lancement sont accessibles (memes que l'outil fichiers).
Outils : lire_pdf, infos_pdf (lecture) ; creer_pdf, assembler_pdf, extraire_pages, remplir_formulaire,
convertir_en_pdf (ecriture ; Stirling-PDF s'il est installe sur ce PC, LibreOffice ensuite).
Une page scannee est lue par la reconnaissance de texte de Stirling-PDF (sur ce PC), quand il est installe.
"""
import io
import os
import pathlib
import re
import shutil
import sys
import tempfile
from xml.sax.saxutils import escape

import httpx   # au demarrage : un import pendant un appel du serveur pdf faisait perdre la reponse (29/11/2026)
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject
from langue import t as tr
import etiquettes
import langue
import processus
import tableur
from motifs import Motif

serveur = FastMCP("pdf")
LECTURE = ToolAnnotations(readOnlyHint=True)
DOSSIERS = [os.path.normcase(os.path.abspath(os.path.expandvars(d))) for d in sys.argv[1:]]
LIMITE = 40000   # caracteres de texte renvoyes au modele
TYPES = {"/Tx": "texte", "/Btn": tr("mcp_pdf.case_ou_bouton"), "/Ch": tr("mcp_pdf.liste_de_choix"), "/Sig": "signature"}


def _verifier(chemin, sortie=False):
    """Chemin complet, dans les dossiers autorises ; en sortie : extension .pdf et fichier encore inexistant."""
    chemin = os.path.abspath(str(chemin or "").strip().strip('"'))
    normal = os.path.normcase(chemin)
    if not any(normal == d or normal.startswith(d.rstrip("\\") + "\\") for d in DOSSIERS):
        raise ValueError(tr("mcp_pdf.est_hors_des_dossiers_autorises", chemin=chemin, v1=', '.join(DOSSIERS)))
    if sortie:
        if not chemin.lower().endswith(".pdf"):
            raise ValueError(tr("mcp_pdf.le_fichier_a_creer_doit"))
        if os.path.exists(chemin):
            raise ValueError(tr("mcp_pdf.existe_deja_choisis_un_autre", chemin=chemin))
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
    elif not os.path.isfile(chemin):
        raise ValueError(tr("mcp_pdf.le_fichier_n_existe_pas", chemin=chemin))
    return chemin


def _pages(texte, total):
    """'1-3,5' -> [0,1,2,4] (numerotation humaine a partir de 1)."""
    if not str(texte or "").strip():
        return list(range(total))
    resultat = []
    for morceau in str(texte).replace(" ", "").split(","):
        debut, _, fin = morceau.partition("-")
        a, b = int(debut), int(fin or debut)
        resultat += [p - 1 for p in range(a, b + 1) if 1 <= p <= total]
    return resultat


def _erreur(e):
    return etiquettes.tete(etiquettes.ERREUR) + f"{e}"


def _champs_par_page(lecteur):
    """[(numero de page, nom complet du champ, annotation)] pour chaque widget de formulaire."""
    trouves = []
    for n, page in enumerate(lecteur.pages, start=1):
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if annot.get("/Subtype") != "/Widget":
                continue
            noeud, morceaux = annot, []
            while noeud is not None:
                if "/T" in noeud:
                    morceaux.insert(0, str(noeud["/T"]))
                noeud = noeud.get("/Parent").get_object() if "/Parent" in noeud else None
            if morceaux:
                trouves.append((n, ".".join(morceaux), annot))
    return trouves


OCR = "http://127.0.0.1:8095/api/v1/misc/ocr-pdf"   # reconnaissance de texte de Stirling-PDF (Tesseract, sur ce PC)
PAGES_OCR = 10   # pages scannees lues par reconnaissance en un appel (environ 6 s par page, processeur seul)
# 8g : l'OCR ne lit que l'imprime. Une page qui ressemble a un formulaire le dit en tete (etiquettes.FORMULAIRE_SCANNE) :
# annonces.py exige alors un regard sur la page avant tout « vierge », « a remplir », « signe ».
_FORMULAIRE = Motif(r"\[\s*[lI|]?\s*\]\s*[lI|]?\s*(?:oui|non)\b|\[\s*\]|☐|□|\bcochez\b|\bcocher\b|\bremplissez\b|"
                    r"\bcases?\b|\bsignature\b|\bfait a\b|\bfait à\b|\bdate et signature\b|\bcolonne [a-z]\b",
                    r"\[\s*[lI|]?\s*\]\s*[lI|]?\s*(?:yes|no)\b|\[\s*\]|☐|□|\btick\b|\bcheck (?:the |one |all )?box|"
                    r"\bfill (?:in|out)\b|\bboxes\b|\bsignature\b|\bsigned at\b|\bdate and sign|\bcolumn [a-z]\b",
                    re.IGNORECASE)


def _reconnaitre(source, numeros):
    """8e : le texte des pages scannees `numeros` (0 = premiere), lu par Stirling-PDF sur ce PC, en memoire (aucun
    fichier ecrit, rien ne sort du PC). Rend {numero: texte}."""
    lecteur, extrait, tampon = PdfReader(source), PdfWriter(), io.BytesIO()
    for n in numeros:
        extrait.add_page(lecteur.pages[n])
    extrait.write(tampon)
    r = httpx.post(OCR, files={"fileInput": ("page.pdf", tampon.getvalue(), "application/pdf")}, timeout=120,
                   data={"languages": "fra" if langue.code() == "fr" else "eng", "ocrType": "skip-text",
                         "ocrRenderType": "sandwich", "deskew": "true", "rotatePages": "true"})
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise RuntimeError(tr("mcp_pdf.stirling_a_repondu", code=r.status_code))
    lu = PdfReader(io.BytesIO(r.content))
    return {n: (lu.pages[i].extract_text() or "").strip() for i, n in enumerate(numeros)}


def _lue_par_ocr(page, texte):
    """La page lue par OCR : sa marque fixe (etiquettes), puis le conseil, traduit."""
    if _FORMULAIRE.search(texte):
        return etiquettes.marque_ocr(etiquettes.FORMULAIRE_SCANNE, page) + tr("mcp_pdf.formulaire_scanne", page=page)
    return etiquettes.marque_ocr(etiquettes.PAGE_SCANNEE, page) + tr("mcp_pdf.page_scannee", page=page)


@serveur.tool(annotations=LECTURE, description=tr("outil.pdf.lire_pdf"))
def lire_pdf(chemin: str, pages: str = "") -> str:
    try:
        source = _verifier(chemin)
        lecteur = PdfReader(source)
        total = len(lecteur.pages)
        numeros = _pages(pages, total)
        textes = {i: (lecteur.pages[i].extract_text() or "").strip() for i in numeros}
        scannees = [i for i in numeros if not textes[i]]
        note = ""
        if scannees:
            try:
                for i, t in _reconnaitre(source, scannees[:PAGES_OCR]).items():
                    textes[i] = _lue_par_ocr(i + 1, t) + "\n" + (t or tr("mcp_pdf.ocr_aucun_texte"))
                if len(scannees) > PAGES_OCR:
                    note = tr("mcp_pdf.autres_pages_scannees", n=len(scannees) - PAGES_OCR)
            except Exception as e:
                note = tr("mcp_pdf.ocr_injoignable", e=e)
        texte = "\n\n".join(f"--- Page {i + 1}/{total} ---\n{textes[i]}" for i in numeros) + note
        return texte if len(texte) <= LIMITE else texte[:LIMITE] + tr("mcp_pdf.texte_coupe_demande_moins_de")
    except Exception as e:
        return _erreur(e)


@serveur.tool(annotations=LECTURE, description=tr("outil.pdf.infos_pdf"))
def infos_pdf(chemin: str) -> str:
    try:
        lecteur = PdfReader(_verifier(chemin))
        meta = lecteur.metadata or {}
        lignes = [f"{len(lecteur.pages)} page(s) ; titre : {meta.get('/Title') or '-'} ; auteur : {meta.get('/Author') or '-'}"]
        champs = lecteur.get_fields() or {}
        pages = {nom: n for n, nom, _ in _champs_par_page(lecteur)}
        remplissables = {nom: c for nom, c in champs.items() if c.get("/FT") in TYPES}
        if remplissables:
            lignes.append(f"Formulaire : {len(remplissables)} champ(s) remplissable(s) :")
            for nom, c in remplissables.items():
                etats = [e for e in (c.get("/_States_") or []) if e != "/Off"]
                genre = TYPES[c.get("/FT")] + (f", coche = {etats[0]}" if etats else "")
                lignes.append(f"- page {pages.get(nom, '?')} : '{nom}' ({genre}) = '{c.get('/V') or ''}'")
        else:
            lignes.append(tr("mcp_pdf.aucun_champ_de_formulaire_remplissable"))
        return "\n".join(lignes)
    except Exception as e:
        return _erreur(e)


def _polices():
    """Arial de Windows si presente (accents, euro, alphabets non latins), sinon Helvetica integree a reportlab."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    dossier = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    normale, grasse = os.path.join(dossier, "arial.ttf"), os.path.join(dossier, "arialbd.ttf")
    if os.path.isfile(normale) and os.path.isfile(grasse):
        if "AgentArial" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("AgentArial", normale))
            pdfmetrics.registerFont(TTFont("AgentArial-Gras", grasse))
        return "AgentArial", "AgentArial-Gras"
    return "Helvetica", "Helvetica-Bold"


@serveur.tool(description=tr("outil.pdf.creer_pdf"))
def creer_pdf(chemin_sortie: str, texte: str, titre: str = "") -> str:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate
        sortie = _verifier(chemin_sortie, sortie=True)
        police, grasse = _polices()
        normal = ParagraphStyle("normal", fontName=police, fontSize=11, leading=15.4, spaceAfter=6)
        h1 = ParagraphStyle("h1", fontName=grasse, fontSize=18, leading=22, spaceBefore=6, spaceAfter=10)
        h2 = ParagraphStyle("h2", fontName=grasse, fontSize=14, leading=18, spaceBefore=6, spaceAfter=6)
        corps, liste = [], []

        def fermer_liste():
            if liste:
                corps.append(ListFlowable([ListItem(Paragraph(escape(e), normal)) for e in liste],
                                          bulletType="bullet", bulletFontName=police, leftIndent=14))
                liste.clear()
        if titre:
            corps.append(Paragraph(escape(titre), h1))
        for ligne in str(texte).splitlines():
            l = ligne.rstrip()
            if l.startswith("- "):
                liste.append(l[2:])
                continue
            fermer_liste()
            if l.startswith("## "):
                corps.append(Paragraph(escape(l[3:]), h2))
            elif l.startswith("# "):
                corps.append(Paragraph(escape(l[2:]), h1))
            elif l.strip():
                corps.append(Paragraph(escape(l), normal))
        fermer_liste()
        document = SimpleDocTemplate(sortie, pagesize=A4, leftMargin=50, rightMargin=50, topMargin=50, bottomMargin=50,
                                     title=titre or "", author=tr("mcp_pdf.agent_local"))
        document.build(corps)
        return tr("mcp_pdf.pdf_cree_page_s", sortie=sortie, v1=len(PdfReader(sortie).pages))
    except Exception as e:
        return _erreur(e)


@serveur.tool(description=tr("outil.pdf.assembler_pdf"))
def assembler_pdf(fichiers: list[str], chemin_sortie: str) -> str:
    try:
        sortie = _verifier(chemin_sortie, sortie=True)
        sources = [_verifier(f) for f in fichiers]
        ecrivain = PdfWriter()
        for f in sources:
            ecrivain.append(f)
        total = len(ecrivain.pages)
        with open(sortie, "xb") as flux:
            ecrivain.write(flux)
        return tr("mcp_pdf.pdf_assemble_pages_fichiers", sortie=sortie, total=total, v1=len(fichiers))
    except Exception as e:
        return _erreur(e)


@serveur.tool(description=tr("outil.pdf.extraire_pages"))
def extraire_pages(chemin: str, pages: str, chemin_sortie: str) -> str:
    try:
        sortie = _verifier(chemin_sortie, sortie=True)
        lecteur = PdfReader(_verifier(chemin))
        choix = _pages(pages, len(lecteur.pages))
        if not choix:
            return etiquettes.tete(etiquettes.ERREUR) + tr("mcp_pdf.erreur_aucune_page_valide_dans")
        ecrivain = PdfWriter()
        for i in choix:
            ecrivain.add_page(lecteur.pages[i])
        with open(sortie, "xb") as flux:
            ecrivain.write(flux)
        return tr("mcp_pdf.pages_extraites_page_s", sortie=sortie, v1=len(choix))
    except Exception as e:
        return _erreur(e)


@serveur.tool(description=tr("outil.pdf.remplir_formulaire"))
def remplir_formulaire(chemin: str, valeurs: dict, chemin_sortie: str) -> str:
    try:
        sortie = _verifier(chemin_sortie, sortie=True)
        lecteur = PdfReader(_verifier(chemin))
        champs = lecteur.get_fields() or {}
        a_ecrire, inconnus = {}, set()
        for nom, v in valeurs.items():
            champ = champs.get(nom)
            if champ is None:
                inconnus.add(nom)
            elif champ.get("/FT") == "/Btn":
                etats = [e for e in (champ.get("/_States_") or []) if e != "/Off"]
                coche = str(v).lower() in ("oui", "yes", "true", "1", "x")   # francais ou anglais
                a_ecrire[nom] = NameObject(etats[0] if coche and etats else "/Off")
            else:
                a_ecrire[nom] = str(v)
        ecrivain = PdfWriter(clone_from=lecteur)
        for page in ecrivain.pages:
            ecrivain.update_page_form_field_values(page, a_ecrire, auto_regenerate=False)
        ecrivain.set_need_appearances_writer(True)   # les lecteurs PDF redessinent les champs remplis
        with open(sortie, "xb") as flux:
            ecrivain.write(flux)
        texte = tr("mcp_pdf.formulaire_rempli_champ_s", sortie=sortie, v1=len(a_ecrire))
        if inconnus:
            texte += tr("mcp_pdf.champs_introuvables", v1=', '.join(sorted(inconnus)))
        return texte
    except Exception as e:
        return _erreur(e)


STIRLING = "http://127.0.0.1:8095/api/v1/convert/file/pdf"   # Stirling-PDF, s'il est installe sur ce PC (Docker)
LIBREOFFICE = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "LibreOffice", "program", "soffice.com")
# reparation 8 (29/11/2026) : openpyxl ecrit une formule sans sa valeur, et LibreOffice (dans Stirling comme sur ce PC)
# ne recalcule jamais par defaut : le total etait vide dans le PDF. Un classeur a formules passe par LibreOffice avec ce
# profil a part (jamais celui de l'utilisateur), regle sur « toujours recalculer ».
PROFIL_RECALCUL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "donnees", "lo-recalcul")
_RECALCUL = ('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
             'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
             + "".join(f'<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="{n}" oor:op="fuse">'
                       '<value>0</value></prop></item>\n' for n in ("OOXMLRecalcMode", "ODFRecalcMode"))
             + "</oor:items>\n")


def _profil_recalcul():
    """L'adresse du profil LibreOffice qui recalcule les formules a l'ouverture (cree au premier usage)."""
    reglages = os.path.join(PROFIL_RECALCUL, "user", "registrymodifications.xcu")
    if not os.path.isfile(reglages):
        os.makedirs(os.path.dirname(reglages), exist_ok=True)
        with open(reglages, "w", encoding="utf-8") as f:
            f.write(_RECALCUL)
    return "-env:UserInstallation=" + pathlib.Path(PROFIL_RECALCUL).as_uri()   # espaces codes


def _nombres(texte):
    """Les nombres d'un texte, lus a la francaise (1 234,5) et a l'anglaise (1,234.5)."""
    res = set()
    for n in re.findall(r"\d+(?:[ ,.\u202f\xa0]\d{3})*(?:[,.]\d+)?", texte):
        for s in (re.sub(r"[ \u202f\xa0]", "", n).replace(",", "."), re.sub(r"[ ,\u202f\xa0]", "", n)):
            try:
                res.add(float(s))
            except ValueError:
                pass
    return res


@serveur.tool(description=tr("outil.pdf.convertir_en_pdf"))
def convertir_en_pdf(chemin: str, chemin_sortie: str = "") -> str:
    try:
        source = _verifier(chemin)
        sortie = _verifier(chemin_sortie or os.path.splitext(source)[0] + ".pdf", sortie=True)
        formules = tableur.formules_sans_valeur(source) if source.lower().endswith((".xlsx", ".xlsm")) else []
        if formules:
            motif = tr("mcp_pdf.classeur_a_formules")
        else:
            try:   # Stirling d'abord
                with open(source, "rb") as f:
                    r = httpx.post(STIRLING, files={"fileInput": (os.path.basename(source), f)}, timeout=120)
                if r.status_code == 200 and r.content.startswith(b"%PDF"):
                    with open(sortie, "xb") as f:   # « x » : jamais d'ecrasement, meme a la derniere seconde
                        f.write(r.content)
                    return tr("mcp_pdf.pdf_cree_par_stirling", sortie=sortie)
                motif = tr("mcp_pdf.stirling_a_repondu", code=r.status_code)
            except Exception as e:
                motif = tr("mcp_pdf.stirling_ne_repond_pas", e=e.__class__.__name__)
        if not os.path.isfile(LIBREOFFICE):
            return _erreur(tr("mcp_pdf.libreoffice_introuvable", motif=motif))
        with tempfile.TemporaryDirectory() as dossier:   # LibreOffice ecraserait : il ecrit a part, puis on range
            try:
                processus.lancer([LIBREOFFICE, _profil_recalcul(), "--headless", "--convert-to", "pdf", "--outdir",
                                  dossier, source], 180)
            except processus.DelaiDepasse:
                return _erreur(tr("mcp_pdf.libreoffice_delai", motif=motif))
            produit = os.path.join(dossier, os.path.splitext(os.path.basename(source))[0] + ".pdf")
            if not os.path.isfile(produit):
                return _erreur(tr("mcp_pdf.libreoffice_echec", motif=motif))
            with open(produit, "rb") as f, open(sortie, "xb") as g:
                shutil.copyfileobj(f, g)
        texte = tr("mcp_pdf.pdf_cree_par_libreoffice", motif=motif, sortie=sortie)
        if formules:   # le total attendu, calcule par le programme, doit se lire dans le PDF
            nombres = _nombres(" ".join(p.extract_text() or "" for p in PdfReader(sortie).pages))
            vus = [f"{c} {fo} = {t:g}" for _, c, fo, t in formules if t is not None and any(abs(n - t) < 0.005 for n in nombres)]
            absents = [f"{c} {fo}" + (tr("mcp_pdf.attendu", t=f"{t:g}") if t is not None else "") for _, c, fo, t in formules
                       if t is None or not any(abs(n - t) < 0.005 for n in nombres)]
            if vus:
                texte += tr("mcp_pdf.formules_recalculees", liste=" ; ".join(vus))
            if absents:
                texte += " " + etiquettes.tete(etiquettes.ATTENTION) + tr("mcp_pdf.valeur_non_retrouvee",
                                                                         liste=" ; ".join(absents))
        return texte
    except Exception as e:
        return _erreur(e)


if __name__ == "__main__":
    serveur.run()
