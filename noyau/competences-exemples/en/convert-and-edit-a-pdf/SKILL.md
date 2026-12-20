---
name: convert-and-edit-a-pdf
description: "Convert a document to PDF (Word, Excel, PowerPoint, OpenDocument, text), fill in a PDF form, merge PDFs or extract pages, turn a PDF into Word or text, with your pdf tools, Stirling-PDF if it is installed on this PC, and LibreOffice."
quand: "Turn my letter into a PDF, then read me the PDF to check | Fill in this PDF form | Turn this PDF into Word | Make a PDF of my Word document | Merge these two PDFs into one"
pas_pour: "creating a spreadsheet, even to turn into a PDF afterwards (→ libreoffice-calc-spreadsheet) ; writing a letter (→ write-letter-or-cv) ; knowing which program opens PDFs (→ pc-map)"
---
## When to use
When the user asks to turn or convert a document into a PDF, save as PDF, fill in a PDF form, merge PDFs, turn a PDF into Word, or edit a PDF. Everything stays on the PC: Stirling-PDF, if installed, only listens on this PC.

## Steps
1. Read, create a PDF from a text, merge PDFs or extract pages: your pdf tools (pdf__lire_pdf, pdf__creer_pdf, pdf__assembler_pdf, pdf__extraire_pages).
2. Word, Excel, PowerPoint, OpenDocument, text or image to PDF: pdf__convertir_en_pdf (path of the document; chemin_sortie optional, by default the same name next to it). It goes through Stirling-PDF, then LibreOffice if Stirling does not answer, and never overwrites an existing PDF. Then check the PDF with pdf__lire_pdf.
3. Fill in a form: pdf__infos_pdf to learn the exact field names, then pdf__remplir_formulaire (new file, never the original), then read the filled PDF back.
4. PDF to Word or to text, if Stirling-PDF is installed: check that it answers (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 http://127.0.0.1:8095/api/v1/info/status, code 200 = ready), then curl.exe -s -S -f -m 120 -F 'fileInput=@C:\path\document.pdf' http://127.0.0.1:8095/api/v1/convert/pdf/word -o 'C:\path\document.docx' (curl.exe and not curl; never an existing file as output; the command writes a file, agreement is asked). For text, pdf__lire_pdf is usually enough.
5. Edit the TEXT of a PDF: go through Word (PDF to Word, correction with bureautique__remplacer_dans_word, then pdf__convertir_en_pdf), or suggest the Stirling-PDF page (http://127.0.0.1:8095) to the user if it is installed.

## Pitfalls to avoid
- Never say a PDF is done without having checked it (the file exists, pdf__lire_pdf reads it).
- Never overwrite the original or an existing PDF: choose a new name (add "v2" or the date). If the user wants to redo a PDF with the same name, first put the old one in the Recycle Bin (terminal__mettre_a_la_corbeille), since pdf__convertir_en_pdf refuses to overwrite.
- Stirling-PDF only listens on this PC (127.0.0.1:8095): no Internet address, no account to enter; if it is not installed, LibreOffice does the conversion.
- A scanned PDF has no text: pdf__lire_pdf reads it by text recognition when Stirling-PDF is there; otherwise, look at the page with regarder.
