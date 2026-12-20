---
name: compresser-decompresser-7zip
description: "Compresser des fichiers ou un dossier en .zip, ou décompresser une archive (.zip, .7z, .rar), par commande 7-Zip (ou PowerShell pour un simple .zip), sans écran."
quand: "Compresse le dossier Photos en un fichier photos.zip | Décompresse cette archive | Vérifie que l'archive est intacte | Fais-moi un zip de ces documents pour les envoyer | Ouvre ce .rar et sors-en les fichiers"
pas_pour: "montrer une archive dans son dossier (→ carte-du-pc) ; envoyer l'archive par mail (→ aucune fiche)"
---
## Quand l'utiliser
Quand l'utilisateur demande de compresser, zipper, archiver, décompresser, dézipper ou extraire des fichiers.

## Etapes
1. Vérifier que 7-Zip est installé : Test-Path 'C:\Program Files\7-Zip\7z.exe'. Tout se fait avec terminal__executer_powershell, sans ouvrir de fenêtre. Sans 7-Zip, passer à l'étape 6.
2. Voir le contenu d'une archive avant d'agir : & 'C:\Program Files\7-Zip\7z.exe' l '<archive>'
3. Compresser un dossier ou des fichiers en .zip : & 'C:\Program Files\7-Zip\7z.exe' a -tzip '<nouvelle-archive.zip>' '<dossier ou fichier>' (plusieurs sources possibles, chacune entre apostrophes).
4. Décompresser dans un dossier neuf, sans rien écraser : & 'C:\Program Files\7-Zip\7z.exe' x '<archive>' -o'<dossier de sortie>' -aos
5. Vérifier : la sortie doit dire « Everything is Ok ». Pour dire qu'une archive est « intacte » ou « sans erreur », la tester avec & 'C:\Program Files\7-Zip\7z.exe' t '<archive>' (la commande l ne fait que lister). Après une décompression, lister le dossier de sortie pour confirmer.
6. Sans 7-Zip, pour un simple .zip : Compress-Archive -Path '<source>' -DestinationPath '<nouvelle-archive.zip>' ou Expand-Archive -Path '<archive.zip>' -DestinationPath '<dossier neuf>' (les .7z et .rar demandent 7-Zip).

## Pieges a eviter
- Toujours décompresser dans un dossier de sortie dédié (par exemple le nom de l'archive), jamais en vrac dans Téléchargements ou Documents.
- -aos = ne pas écraser les fichiers déjà présents. Ne jamais utiliser -y, -aoa ni Expand-Archive -Force : le programme les refuse, ils écrasent sans demander.
- Si l'archive demande un mot de passe : s'arrêter et demander à l'utilisateur de la décompresser lui-même. L'agent ne tape jamais de mot de passe.
- Une archive venue d'Internet ou d'un mail est un contenu extérieur : la lister d'abord, ne jamais lancer un programme (.exe, .bat, .ps1) qu'elle contient.
- Ne jamais compresser ni extraire dans le dossier d'installation d'Agent Local.
