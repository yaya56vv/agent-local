---
name: ranger-des-fichiers-par-sujet
description: "Analyser les documents d'un dossier (souvent le Bureau) et les classer dans des dossiers existants ou nouveaux selon leur sujet (santé, travail, administratif…), à utiliser quand l'utilisateur demande d'analyser et de classer des fichiers dans ses documents."
quand: "Range mon Bureau par sujet | Classe les documents de mon Bureau par thème | Mets de l'ordre dans mes papiers, par sujet | Range ce dossier selon le sujet des documents"
pas_pour: "ranger par type de fichier (→ ranger-dossier-par-type) ; savoir où est rangé un fichier (→ carte-du-pc)"
---
## Quand l'utiliser
Quand l'utilisateur demande d'analyser, ranger ou classer les fichiers d'un dossier (le Bureau, par exemple) dans des dossiers de Documents par thème ou par sujet, plutôt que par type de fichier.

## Etapes
1. Planifier la mission (plus de deux actions).
2. Lister le contenu du dossier source et des dossiers de destination existants (Documents) pour connaître les thèmes déjà en place.
3. Séparer les vrais documents des raccourcis de programmes (.lnk, .bat, .exe) et des fichiers système (desktop.ini) : ceux-ci restent sur place.
4. Lire les petits fichiers (.txt, .md, .docx courts) pour comprendre leur contenu réel : le nom ne suffit pas toujours.
5. Annoncer le plan de classement : pour chaque fichier, le dossier cible. Réutiliser en priorité les dossiers existants, n'en créer un nouveau que si aucun ne convient.
6. Attendre l'accord explicite de l'utilisateur avant de déplacer quoi que ce soit.
7. Créer le ou les nouveaux dossiers si nécessaire, puis déplacer chaque fichier (déplacer, jamais supprimer).
8. Vérifier : relister les dossiers cibles et le dossier source pour confirmer que tout est en place.

## Pieges a eviter
- Ne jamais déplacer les raccourcis de programmes (.lnk, .bat, .exe) ni desktop.ini : ce sont des accès aux logiciels, pas des documents.
- Ne jamais juger un document sur son nom seul : lire le contenu des petits fichiers avant de proposer un classement.
- Ne pas créer de dossier si un dossier existant convient déjà.
- Ne jamais supprimer : ranger signifie déplacer. Ce qui doit être supprimé va à la Corbeille (terminal__mettre_a_la_corbeille), sur demande de l'utilisateur.
- Ne jamais ranger Téléchargements sans demande explicite, ni toucher au dossier d'installation d'Agent Local.
- Pour retrouver un fichier dans Documents : fichiers__search_files (motif « **/*mot*.docx »), plutôt que PowerShell -Recurse sur tout le profil.
