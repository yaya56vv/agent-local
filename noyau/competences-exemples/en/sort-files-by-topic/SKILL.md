---
name: sort-files-by-topic
description: "Analyse the documents of a folder (often the Desktop) and file them into existing or new folders by topic (health, work, paperwork…), to use when the user asks to analyse and file documents."
quand: "Sort my Desktop by topic | File the documents on my Desktop by theme | Put my papers in order, by topic | Sort this folder by the topic of the documents"
pas_pour: "sorting by file type (→ sort-folder-by-type) ; knowing where a file is saved (→ pc-map)"
---
## When to use
When the user asks to analyse, sort or file the files of a folder (the Desktop, for example) into Documents folders by theme or topic, rather than by file type.

## Steps
1. Plan the mission (more than two actions).
2. List the content of the source folder and of the existing destination folders (Documents) to learn the themes already in place.
3. Separate real documents from program shortcuts (.lnk, .bat, .exe) and system files (desktop.ini): those stay where they are.
4. Read the small files (.txt, .md, short .docx) to understand their real content: the name is not always enough.
5. Announce the filing plan: for each file, the target folder. Reuse existing folders first, create a new one only if none fits.
6. Wait for the user's explicit agreement before moving anything.
7. Create the new folder(s) if needed, then move each file (move, never delete).
8. Check: list the target folders and the source folder again to confirm everything is in place.

## Pitfalls to avoid
- Never move program shortcuts (.lnk, .bat, .exe) or desktop.ini: they are access to programs, not documents.
- Never judge a document by its name alone: read the content of small files before suggesting a filing.
- Do not create a folder if an existing one already fits.
- Never delete: sorting means moving. What must be deleted goes to the Recycle Bin (terminal__mettre_a_la_corbeille), at the user's request.
- Never sort Downloads without an explicit request, nor touch the Agent Local install folder.
- To find a file in Documents: fichiers__search_files (pattern "**/*word*.docx"), rather than PowerShell -Recurse over the whole profile.
