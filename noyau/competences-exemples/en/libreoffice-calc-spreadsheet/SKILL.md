---
name: libreoffice-calc-spreadsheet
description: "Make a table (list, budget, schedule) and deliver it as Excel or PDF. Direct route through the bureautique__ and pdf__ tools; LibreOffice Calc on screen only if the user asks for it."
quand: "Make an Excel table of my groceries for the week with their prices and a total, then as a PDF | Create an Excel table to track expenses with a total | Add a row Green lentils, 12 kg, and update the total | Make me a monthly budget in a spreadsheet | Create a weekly schedule in Excel"
pas_pour: "converting an existing document to PDF (→ convert-and-edit-a-pdf) ; a letter (→ write-letter-or-cv)"
---
## When to use
When the user asks for a table, a list in columns, a small budget or a schedule, as Excel or PDF, or to add a row to an existing Excel table.

## Steps
1. Direct route (default, no window): bureautique__creer_excel with the full path (.xlsx) and the rows; the first row = the headers. A formula starts with "=" and is written in English (=SUM(B2:B10)).
2. Check: bureautique__lire_excel on the created file.
3. If a PDF is asked for: pdf__convertir_en_pdf on the .xlsx (the formula is recalculated), then pdf__lire_pdf to check.
4. To change an existing table (add a row, update the total): bureautique__lire_excel, then bureautique__modifier_excel with the COMPLETE table (all rows, the new row and the widened total formula, e.g. =SUM(E2:E5)), then bureautique__lire_excel to check. Never rewrite the file through PowerShell.
5. To show the file: terminal__executer_powershell with Invoke-Item '<full path>'. The program that opens it depends on the PC (Excel or LibreOffice Calc): do not say "Excel is open" without having seen it.
6. Before changing a file open on screen: if a program has it open, ask the user to close it without saving, then change it (the program refuses to write into an open document).
7. Screen route, only if the user asks to open Calc: windows__App mode=launch name='LibreOffice Calc'; close the "Tip of the Day" box if it shows; windows__Click on cell A1 (position read in the Snapshot), then windows__Type (Tab moves to the cell on the right, Enter to the next row); PDF through File > "Export as PDF…"; Excel through File > "Save As…", type "Excel 2007-365 (.xlsx)", then "Use Excel 2007-365!"; close after checking in the Snapshot that Calc is in front before windows__Shortcut 'alt+f4'.

## Pitfalls to avoid
- "Save As" with only the extension changed to .pdf does not make a real PDF: use "Export as PDF".
- Never type a shortcut from memory: open the menu and read the labels in the Snapshot.
- bureautique__creer_excel refuses to overwrite an existing file: choose a new name.
- Numbers must stay numbers (12, not "12 €") so totals work; put the unit in the header.
- Keep the =SUM formula; never replace a formula with a number without saying so.
- Never announce a change as done, or tick its step, without having called bureautique__modifier_excel then read the result back with lire_excel.
- bureautique__modifier_excel rewrites a single sheet: for a second sheet, tell the user rather than lose the first one.
