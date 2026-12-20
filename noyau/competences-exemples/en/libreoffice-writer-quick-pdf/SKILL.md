---
name: libreoffice-writer-quick-pdf
description: "Create a document in LibreOffice Writer, export it as PDF and close Writer. Use only when the user asks to go through Writer; for a simple PDF, the pdf__convertir_en_pdf tool is safer."
quand: "Open LibreOffice Writer and make me a document | Go through Writer to write this text | Write this text in Writer and export it as PDF | Open Writer to lay out this document"
pas_pour: "a PDF without asking for Writer (→ convert-and-edit-a-pdf) ; a letter (→ write-letter-or-cv)"
---
## When to use
Only when the user explicitly asks to go through LibreOffice Writer. For a simple PDF document, prefer the route without a window: write the document (bureautique__creer_word), then pdf__convertir_en_pdf; it is faster and with no risk of clicking in another window.

## Steps
1. Open Writer: windows__App mode=launch name='LibreOffice Writer'.
2. If the "Tip of the Day" box shows, close it first (OK button, found in the Snapshot).
3. Write the content: windows__Type with a loc read in the Snapshot (the document's text area), press_enter=true for each paragraph.
4. Export as PDF: File menu > "Export as PDF…", then "Export"; or the toolbar button "Export Directly as PDF", found in the Snapshot.
5. In the save box: windows__Type with the loc of the "File name" field, the full path in your output folder, then "Save".
6. Check that the PDF exists and can be read: pdf__lire_pdf on the created file.
7. Close Writer: windows__App mode=switch name='LibreOffice Writer'; Snapshot (the active window's title must contain "LibreOffice Writer"); only then windows__Shortcut 'alt+f4'; if a box asks to save, "Don't Save" (the PDF is already made); new Snapshot to confirm.

## Pitfalls to avoid
- "Save As" with the extension changed to .pdf does NOT make a real PDF: always use "Export as PDF".
- Never send alt+f4 without having checked that Writer is the active window: another window could be closed.
- Do not type keyboard shortcuts from memory: open the menu and read what shows.
- windows__Type always needs a loc: read the field's position in the Snapshot before typing.
- Never use fichiers__edit_file on a .docx or .xlsx (it refuses to write): to change an existing Word file, bureautique__remplacer_dans_word; for Excel, bureautique__modifier_excel.
