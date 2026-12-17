"""Les yeux d'Agent Local (11/11/2026) : Qwen3.8-27B voit grace a son mmproj.

L'outil interne `regarder` (agent.py) designe une image ; elle entre dans la conversation comme un message
portant la cle "image" (un chemin), et llm.py la transmet au modele au moment de l'envoi, via encoder().
"""
import base64
import io
import re
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageGrab

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
COTE_MAX = 1600            # au-dela, l'image est reduite : une capture 4K couterait des milliers de jetons
JETONS_PAR_IMAGE = 2000    # estimation prudente de ce qu'une image occupe dans la memoire du modele
DOSSIER_CAPTURES = Path(__file__).parent / "donnees" / "captures-ecran"
ORIENTATION_DELAI = 20        # secondes au plus pour l'orientation d'une page (mesure : 0,6 s)
ORIENTATION_CONFIANCE = 2.0   # en dessous, Tesseract n'est pas assez sur : la page n'est pas tournee
OCR_DELAI = 30                # secondes au plus pour lire le texte d'une image (8l, point 5)


def capturer_ecran():
    """Photographie tous les ecrans de l'utilisateur et renvoie le chemin du fichier."""
    DOSSIER_CAPTURES.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_CAPTURES / f"ecran_{datetime.now():%Y-%m-%d_%H%M%S}.png"
    ImageGrab.grab(all_screens=True).save(chemin)
    return str(chemin)


def _dessiner(chemin, page, cote_voulu, redresser):
    """La page `page` (1 = premiere) en image PIL, cote_voulu pixels au plus grand cote. redresser (8j) : une page
    SCANNEE (sans texte) est tournee comme Tesseract le dit (orientation). Rend (image, angle applique)."""
    import pymupdf
    with pymupdf.open(chemin) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(f"ce PDF a {doc.page_count} page(s) : donne une page entre 1 et {doc.page_count}")
        p = doc[page - 1]
        cote = max(p.rect.width, p.rect.height) or 1
        pixmap = p.get_pixmap(matrix=pymupdf.Matrix(cote_voulu / cote, cote_voulu / cote))
        scannee = not p.get_text().strip()
    image = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")
    angle = orientation(image) if redresser and scannee else 0
    return (image.rotate(-angle, expand=True) if angle else image), angle


def orientation(image):
    """8j (30/11/2026 : un courrier scanne a l'envers) : de combien de degres tourner la page dans le
    sens des aiguilles d'une montre pour la lire, d'apres Tesseract (--psm 0, module osd) dans le conteneur Stirling.
    0 si Stirling ne repond pas ou si Tesseract n'est pas assez sur. Rien n'est ecrit sur le disque."""
    import processus   # le seul lanceur de programmes (8e) : arret de tout l'arbre au delai
    reduite = image.copy()
    reduite.thumbnail((COTE_MAX, COTE_MAX))
    tampon = io.BytesIO()
    reduite.save(tampon, format="PNG")
    try:
        r = processus.lancer(["docker", "exec", "-i", "stirling-pdf", "tesseract", "stdin", "stdout", "--psm", "0"],
                             ORIENTATION_DELAI, entree=tampon.getvalue())
    except Exception:
        return 0
    sortie = (r.stdout or "") + (r.stderr or "")
    angle = re.search(r"Rotate: (\d+)", sortie)
    confiance = re.search(r"Orientation confidence: ([\d.]+)", sortie)
    if not angle or not confiance or float(confiance.group(1)) < ORIENTATION_CONFIANCE:
        return 0
    return int(angle.group(1)) % 360


def _enregistrer(image, nom):
    DOSSIER_CAPTURES.mkdir(parents=True, exist_ok=True)
    sortie = DOSSIER_CAPTURES / f"{nom}_{datetime.now():%Y-%m-%d_%H%M%S}.png"
    image.save(str(sortie))
    return str(sortie)


def page_pdf(chemin, page, redresser=False):
    """8e (30/11/2026) : la page `page` (1 = premiere) d'un PDF dessinee en image a cote des captures d'ecran, pour que
    regarder la montre (PDF scanne dont la lecture par reconnaissance est douteuse). Rend le chemin de l'image.
    redresser (8j) : une page scannee a l'envers est tournee ; l'original n'est jamais modifie, seule l'image l'est."""
    image, _ = _dessiner(chemin, page, COTE_MAX, redresser)
    return _enregistrer(image, f"pdf_page{page}")


def texte_image(chemin):
    """8l, point 5 (interrupteur « ocr_images ») : le texte d'une photo ou d'une capture lu par Tesseract (conteneur
    Stirling, processeur seul, comme pour les PDF scannes), en francais et en anglais. Il sert de source au controle
    des donnees sans source, jamais au modele. "" si Stirling ne repond pas. Rien n'est ecrit sur le disque."""
    with Image.open(chemin) as im:
        return texte_de(im) or ""


def texte_de(image):
    """Le texte d'une image PIL lu par Tesseract (Stirling, processeur seul, francais et anglais), ou None si Stirling
    ne repond pas (texte_image ; index des papiers, 9c : le document reste alors en attente de lecture)."""
    import processus   # le seul lanceur de programmes (8e) : arret de tout l'arbre au delai
    tampon = io.BytesIO()
    image.convert("RGB").save(tampon, format="PNG")
    try:
        r = processus.lancer(["docker", "exec", "-i", "stirling-pdf", "tesseract", "stdin", "stdout", "-l", "fra+eng"],
                             OCR_DELAI, entree=tampon.getvalue())
    except Exception:
        return None
    return (r.stdout or "") if r.returncode == 0 else None


def encoder(chemin):
    """L'image, reduite si besoin, en base64 (format attendu par llama-server)."""
    with Image.open(chemin) as im:
        im = im.convert("RGB")
        im.thumbnail((COTE_MAX, COTE_MAX))
        tampon = io.BytesIO()
        im.save(tampon, format="JPEG", quality=92)
    return base64.b64encode(tampon.getvalue()).decode()
