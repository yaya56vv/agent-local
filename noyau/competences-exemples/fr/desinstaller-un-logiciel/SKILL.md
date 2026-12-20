---
name: desinstaller-un-logiciel
description: "Désinstaller proprement un logiciel avec winget, vérifier l'état réel après une erreur, et repérer puis nettoyer les restes (dossiers de données, composants de mise à jour orphelins, processus) avec l'accord de l'utilisateur. À utiliser quand l'utilisateur demande de désinstaller un programme."
quand: "Désinstalle VLC proprement | Enlève ce logiciel de mon PC | Supprime le programme Zoom de mon ordinateur | Je n'utilise plus Skype, enlève-le | Désinstalle ce jeu et nettoie ce qu'il laisse"
pas_pour: "savoir si un logiciel est installé, ou la liste des programmes (→ aucune fiche) ; ouvrir les paramètres des applications (→ parametres-windows)"
---
## Quand l'utiliser
Quand l'utilisateur demande de désinstaller un logiciel installé sur sa machine.

## Etapes
1. Chercher le logiciel avec logiciels__chercher_logiciel pour trouver son identifiant winget exact.
2. Lire sa fiche (logiciels__fiche_logiciel) pour vérifier que c'est bien le logiciel officiel de l'éditeur attendu.
3. Désinstaller avec logiciels__desinstaller_logiciel (l'accord de l'utilisateur est demandé).
4. Si la désinstallation renvoie une erreur, ne pas conclure à l'échec : vérifier l'état réel avec logiciels__logiciels_installes (filtre sur le nom) et une lecture des clés Uninstall du registre (HKLM, HKLM WOW6432Node, HKCU).
5. Chercher les restes : processus restants (Get-Process -Name 'nom*'), dossier du programme dans Program Files et Program Files (x86), dossier de données dans AppData Local et AppData Roaming.
6. Rendre compte et demander l'accord avant de nettoyer : programme désinstallé ou non, liste des restes (taille, emplacement).
7. Nettoyer : d'abord le dossier de données AppData, puis le dossier du programme, à la Corbeille avec terminal__mettre_a_la_corbeille. Si un dossier ne se vide pas, un processus restant le verrouille souvent : revérifier après le nettoyage des données.
8. Vérification finale : Test-Path sur chaque dossier, Get-Process sur les processus, relecture du registre Uninstall. Tout doit être vide avant d'annoncer la fin.

## Pieges a eviter
- winget peut renvoyer un code d'échec alors que la désinstallation a réussi : toujours vérifier l'état réel avant de dire que ça a échoué.
- Le programme peut disparaître du registre en laissant des données dans AppData (profil, historique, extensions) : c'est le nettoyage des restes qui reste à proposer.
- Les navigateurs Chromium laissent souvent un composant de mise à jour séparé (dossier « Update » de l'éditeur dans Program Files), absent de winget et du registre : c'est un reste orphelin.
- Un processus restant peut refuser l'arrêt (accès refusé) : ne pas insister ; nettoyer les données d'abord puis revérifier, il disparaît souvent tout seul.
- Mesurer la taille d'un gros dossier avec Get-ChildItem -Recurse peut dépasser le délai du terminal : donner un ordre de grandeur.
- Ne jamais supprimer avec Remove-Item : toujours terminal__mettre_a_la_corbeille, avec l'accord de l'utilisateur (récupérable).
