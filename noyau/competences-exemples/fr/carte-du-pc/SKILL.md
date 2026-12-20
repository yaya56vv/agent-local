---
name: carte-du-pc
description: "La carte de cet ordinateur : où sont rangés les dossiers de l'utilisateur, où est installé chaque programme et comment le lancer, quel programme ouvre quel type de fichier. Dressée par toi-même la première fois, puis lue avant de chercher un fichier, d'ouvrir un document ou de lancer un programme."
quand: "Où est rangé mon CV ? | Ouvre ce fichier avec le bon programme | Lance le tableur | Quel programme ouvre les PDF ? | Où sont mes factures ? | Où est installé Chrome ? | Avec quoi j'ouvre un fichier .odt ?"
pas_pour: "un bilan ou une panne du PC (→ bilan-sante-pc) ; mesurer la place sur un disque (→ verifier-espace-disque) ; ranger un dossier (→ ranger-des-fichiers-par-sujet)"
---
## Quand l'utiliser
Avant de chercher un fichier, d'ouvrir un document, de lancer un programme ou de ranger ce que tu produis : la carte t'évite de fouiller tout le disque. Si cette fiche ne contient pas encore d'étape « RELEVÉ DU … », la carte n'est pas dressée : dresse-la d'abord (étapes 1 à 6), puis fais ce qui était demandé.

## Etapes
1. Annonce le relevé avec plan_mission (disques, dossiers, programmes, types de fichiers, écriture de la carte). Toutes les commandes de ce relevé sont des lectures.
2. DISQUES : Get-CimInstance Win32_LogicalDisk | Select-Object DeviceID, VolumeName, Size, FreeSpace (tailles converties en Go). Note le rôle de chaque disque (système, données).
3. DOSSIERS DE L'UTILISATEUR : liste le premier niveau de Documents, Bureau, Images, Vidéos, Musique et Téléchargements (fichiers__list_directory, jamais récursif sur tout le profil). Pour chaque dossier de Documents, note son sujet en quelques mots d'après son nom et ses premiers fichiers ; ne décris jamais le contenu d'un papier personnel (santé, identité, banque).
4. PROGRAMMES : lis les raccourcis du menu Démarrer (Get-ChildItem "$env:ProgramData\Microsoft\Windows\Start Menu\Programs", "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter *.lnk | Select-Object -ExpandProperty BaseName) et, pour les programmes courants (traitement de texte, tableur, navigateurs, lecteur PDF, 7-Zip), leur chemin d'installation (Get-Command, ou Test-Path sur C:\Program Files et C:\Program Files (x86)).
5. QUEL PROGRAMME OUVRE QUOI : pour .docx, .xlsx, .pdf, .txt, .jpg, .mp4, .zip, .csv et .html, lis l'association avec cmd /c assoc .ext puis cmd /c ftype <type> ; note les extensions qui n'ont aucun programme.
6. ÉCRIS LA CARTE avec competences__ameliorer_competence (nom carte-du-pc) : garde la description, la carte d'identité, ces étapes 1 à 6 et les pièges tels quels, et ajoute à la fin les étapes « RELEVÉ DU <date> : disques … », « RELEVÉ DU <date> : dossiers … », « RELEVÉ DU <date> : programmes … », « RELEVÉ DU <date> : quel programme ouvre quoi … », en lignes courtes. Jamais de mot de passe, de numéro de compte ni de nom de papier personnel dans la carte.
7. Ensuite, pour chaque demande : lis les étapes « RELEVÉ » et commence par le dossier qui correspond au sujet ; si un chemin noté n'existe plus, refais seulement la partie du relevé qui a changé et mets la carte à jour de la même façon.

## Pieges a eviter
- Ouvrir un .py, .js, .bat, .cmd ou .ps1 par double-clic ou Start-Process l'EXÉCUTE au lieu de l'afficher : pour le lire, utilise ton outil de lecture ou notepad.exe.
- Un .csv ou un .json sans programme associé ouvre la fenêtre « Comment voulez-vous ouvrir ce fichier ? » : précise toujours le programme (Start-Process "chemin\du\programme.exe" -ArgumentList '"chemin\du\fichier"').
- Ne cherche pas un fichier personnel sur tout le disque : commence par le dossier de la carte qui correspond au sujet, puis Documents entier.
- Ne range jamais Téléchargements sans demande explicite, et ne touche ni au dossier d'installation d'Agent Local, ni aux dossiers cachés qui commencent par un point, ni aux fichiers de clés (.env, .ssh, jetons).
- Ce que tu produis va dans ton dossier de sortie, jamais en vrac dans Documents ou sur le Bureau.
- Si un chemin de la carte n'existe plus, ne conclus pas à une panne : le programme a pu être mis à jour ou déplacé ; cherche-le dans le menu Démarrer, puis mets la carte à jour.
