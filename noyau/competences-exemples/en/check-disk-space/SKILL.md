---
name: check-disk-space
description: "Measure the free space of the disks and find the heaviest files of a folder, when the user asks how much space is left, what takes the most space, or whether there is enough room for something."
quand: "How much free space is on drive C? | What takes the most space in Downloads? | Is my disk almost full? | What are the biggest files on my PC?"
pas_pour: "counting the files of a folder (→ no skill) ; a health check (→ pc-health-check)"
---
## When to use
When the user asks for the free space of a disk, the heaviest files of a folder, or whether there is enough room for an installation or a download. A simple question about free space is served by the program itself (direct answer).

## Steps
1. Measure the free space with sante__espace_disques (no argument); otherwise, Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3", then FreeSpace and Size converted to GB.
2. List the heaviest files of the requested folder: Get-ChildItem -Path <folder> -File -Recurse -ErrorAction SilentlyContinue | Sort-Object Length -Descending | Select-Object -First 5, with the size in MB or GB.
3. Present the results in clear sentences (rounded sizes, readable names).
4. If the user wants to free up space, suggest what could be removed and wait for their agreement: never delete without agreement, and prefer moving.

## Pitfalls to avoid
- Get-Volume may fail ("the Storage module could not be loaded"): then use Get-CimInstance Win32_LogicalDisk.
- Never give raw sizes in bytes: convert to rounded MB or GB.
- Never delete or move a file without the user's agreement; reading only is harmless.
- The Agent Local install folder is forbidden, even for a simple listing.
