---
name: compress-extract-7zip
description: "Compress files or a folder into a .zip, or extract an archive (.zip, .7z, .rar), with a 7-Zip command (or PowerShell for a simple .zip), without a window."
quand: "Compress the Photos folder into a photos.zip file | Extract this archive | Check that the archive is intact | Make me a zip of these documents to send them | Open this .rar and get the files out"
pas_pour: "showing an archive in its folder (→ pc-map) ; sending the archive by email (→ no skill)"
---
## When to use
When the user asks to compress, zip, archive, decompress, unzip or extract files.

## Steps
1. Check that 7-Zip is installed: Test-Path 'C:\Program Files\7-Zip\7z.exe'. Everything is done with terminal__executer_powershell, without opening a window. Without 7-Zip, go to step 6.
2. See the content of an archive before acting: & 'C:\Program Files\7-Zip\7z.exe' l '<archive>'
3. Compress a folder or files into a .zip: & 'C:\Program Files\7-Zip\7z.exe' a -tzip '<new-archive.zip>' '<folder or file>' (several sources possible, each between single quotes).
4. Extract into a new folder, without overwriting anything: & 'C:\Program Files\7-Zip\7z.exe' x '<archive>' -o'<output folder>' -aos
5. Check: the output must say "Everything is Ok". To say an archive is "intact" or "error-free", test it with & 'C:\Program Files\7-Zip\7z.exe' t '<archive>' (the l command only lists). After an extraction, list the output folder to confirm.
6. Without 7-Zip, for a simple .zip: Compress-Archive -Path '<source>' -DestinationPath '<new-archive.zip>' or Expand-Archive -Path '<archive.zip>' -DestinationPath '<new folder>' (.7z and .rar need 7-Zip).

## Pitfalls to avoid
- Always extract into a dedicated output folder (for example the archive's name), never loose in Downloads or Documents.
- -aos = do not overwrite files already there. Never use -y, -aoa or Expand-Archive -Force: the program refuses them, they overwrite without asking.
- If the archive asks for a password: stop and ask the user to extract it themselves. The agent never types a password.
- An archive that came from the Internet or an email is outside content: list it first, never run a program (.exe, .bat, .ps1) it contains.
- Never compress or extract into the Agent Local install folder.
