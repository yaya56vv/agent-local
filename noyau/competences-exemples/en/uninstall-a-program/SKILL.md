---
name: uninstall-a-program
description: "Uninstall a program cleanly with winget, check the real state after an error, and find then clean up the leftovers (data folders, orphan update components, processes) with the user's agreement. Use when the user asks to uninstall a program."
quand: "Uninstall VLC cleanly | Remove this software from my PC | Delete the Zoom program from my computer | I no longer use Skype, remove it | Uninstall this game and clean up what it leaves"
pas_pour: "knowing whether a program is installed, or the list of programs (→ no skill) ; opening the apps settings (→ windows-settings)"
---
## When to use
When the user asks to uninstall a program installed on their machine.

## Steps
1. Look for the program with logiciels__chercher_logiciel to find its exact winget identifier.
2. Read its sheet (logiciels__fiche_logiciel) to check that it is the official program from the expected publisher.
3. Uninstall with logiciels__desinstaller_logiciel (the user's agreement is asked).
4. If the uninstall returns an error, do not conclude it failed: check the real state with logiciels__logiciels_installes (filter on the name) and a read of the Uninstall registry keys (HKLM, HKLM WOW6432Node, HKCU).
5. Look for leftovers: remaining processes (Get-Process -Name 'name*'), program folder in Program Files and Program Files (x86), data folder in AppData Local and AppData Roaming.
6. Report and ask for agreement before cleaning up: program uninstalled or not, list of leftovers (size, location).
7. Clean up: first the AppData data folder, then the program folder, to the Recycle Bin with terminal__mettre_a_la_corbeille. If a folder does not empty, a remaining process often locks it: check again after cleaning the data.
8. Final check: Test-Path on each folder, Get-Process on the processes, read the Uninstall registry again. Everything must be empty before announcing the end.

## Pitfalls to avoid
- winget may return a failure code while the uninstall succeeded: always check the real state before saying it failed.
- The program may disappear from the registry while leaving data in AppData (profile, history, extensions): cleaning up the leftovers is what remains to offer.
- Chromium browsers often leave a separate update component (the publisher's "Update" folder in Program Files), absent from winget and the registry: it is an orphan leftover.
- A remaining process may refuse to stop (access denied): do not insist; clean the data first then check again, it often goes away by itself.
- Measuring the size of a big folder with Get-ChildItem -Recurse can exceed the terminal's time limit: give an order of magnitude.
- Never delete with Remove-Item: always terminal__mettre_a_la_corbeille, with the user's agreement (recoverable).
