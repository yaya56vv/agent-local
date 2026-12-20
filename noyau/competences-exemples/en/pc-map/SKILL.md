---
name: pc-map
description: "The map of this computer: where the user's folders are, where each program is installed and how to start it, which program opens which file type. Drawn up by you the first time, then read before looking for a file, opening a document or starting a program."
quand: "Where is my CV? | Open this file with the right program | Start the spreadsheet | Which program opens PDFs? | Where are my invoices? | Where is Chrome installed? | What do I open an .odt file with?"
pas_pour: "a PC check-up or failure (→ pc-health-check) ; measuring free space on a disk (→ check-disk-space) ; sorting a folder (→ sort-files-by-topic)"
---
## When to use
Before looking for a file, opening a document, starting a program or saving what you produce: the map saves you from searching the whole disk. If this skill has no "SURVEY OF …" step yet, the map has not been drawn up: draw it up first (steps 1 to 6), then do what was asked.

## Steps
1. Announce the survey with plan_mission (disks, folders, programs, file types, writing the map). Every command of this survey is a read.
2. DISKS: Get-CimInstance Win32_LogicalDisk | Select-Object DeviceID, VolumeName, Size, FreeSpace (sizes converted to GB). Note the role of each disk (system, data).
3. THE USER'S FOLDERS: list the first level of Documents, Desktop, Pictures, Videos, Music and Downloads (fichiers__list_directory, never recursive over the whole profile). For each folder in Documents, note its topic in a few words from its name and first files; never describe the content of a personal paper (health, identity, bank).
4. PROGRAMS: read the Start menu shortcuts (Get-ChildItem "$env:ProgramData\Microsoft\Windows\Start Menu\Programs", "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter *.lnk | Select-Object -ExpandProperty BaseName) and, for the common programs (word processor, spreadsheet, browsers, PDF reader, 7-Zip), their install path (Get-Command, or Test-Path on C:\Program Files and C:\Program Files (x86)).
5. WHICH PROGRAM OPENS WHAT: for .docx, .xlsx, .pdf, .txt, .jpg, .mp4, .zip, .csv and .html, read the association with cmd /c assoc .ext then cmd /c ftype <type>; note the extensions that have no program.
6. WRITE THE MAP with competences__ameliorer_competence (name pc-map): keep the description, the identity card, these steps 1 to 6 and the pitfalls as they are, and add at the end the steps "SURVEY OF <date>: disks …", "SURVEY OF <date>: folders …", "SURVEY OF <date>: programs …", "SURVEY OF <date>: which program opens what …", in short lines. Never a password, an account number or the name of a personal paper in the map.
7. Then, for each request: read the "SURVEY" steps and start with the folder that matches the topic; if a path noted there no longer exists, redo only the part of the survey that changed and update the map the same way.

## Pitfalls to avoid
- Opening a .py, .js, .bat, .cmd or .ps1 by double-click or Start-Process RUNS it instead of showing it: to read it, use your reading tool or notepad.exe.
- A .csv or .json with no associated program opens the "How do you want to open this file?" window: always name the program (Start-Process "path\to\program.exe" -ArgumentList '"path\to\file"').
- Do not search the whole disk for a personal file: start with the folder of the map that matches the topic, then the whole of Documents.
- Never sort Downloads without an explicit request, and never touch the Agent Local install folder, hidden folders starting with a dot, or key files (.env, .ssh, tokens).
- What you produce goes to your output folder, never loose in Documents or on the Desktop.
- If a path of the map no longer exists, do not conclude there is a failure: the program may have been updated or moved; look for it in the Start menu, then update the map.
