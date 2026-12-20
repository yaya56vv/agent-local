---
name: libreoffice-calc-tableau
description: "Faire un tableau (liste, budget, planning) et le rendre en Excel ou en PDF. Voie directe par les outils bureautique__ et pdf__ ; LibreOffice Calc à l'écran seulement si l'utilisateur le demande."
quand: "Fais un tableau Excel de mes courses de la semaine avec leur prix et un total, puis en PDF | Crée un tableau Excel de suivi des dépenses avec un total | Ajoute une ligne Lentilles vertes, 12 kg, et mets le total à jour | Fais-moi un budget du mois dans un tableur | Crée un planning de la semaine en Excel"
pas_pour: "convertir un document existant en PDF (→ convertir-et-modifier-un-pdf) ; une lettre (→ ecrire-lettre-ou-cv)"
---
## Quand l'utiliser
Quand l'utilisateur demande un tableau, une liste en colonnes, un petit budget ou un planning, en Excel ou en PDF, ou d'ajouter une ligne à un tableau Excel existant.

## Etapes
1. Voie directe (par défaut, sans écran) : bureautique__creer_excel avec le chemin complet (.xlsx) et les lignes ; la première ligne = les en-têtes. Une formule commence par « = » et s'écrit en anglais (=SUM(B2:B10), pas =SOMME).
2. Vérifier : bureautique__lire_excel sur le fichier créé.
3. Si un PDF est demandé : pdf__convertir_en_pdf sur le .xlsx (la formule est recalculée), puis pdf__lire_pdf pour vérifier.
4. Pour changer un tableau existant (ajouter une ligne, mettre le total à jour) : bureautique__lire_excel, puis bureautique__modifier_excel avec le tableau COMPLET (toutes les lignes, la nouvelle ligne et la formule de total élargie, ex. =SUM(E2:E5)), puis bureautique__lire_excel pour vérifier. Jamais réécrire le fichier par PowerShell.
5. Pour montrer le fichier : terminal__executer_powershell avec Invoke-Item '<chemin complet>'. Le programme qui l'ouvre dépend du PC (Excel ou LibreOffice Calc) : ne dis pas « Excel est ouvert » sans l'avoir vu.
6. Avant de modifier un fichier ouvert à l'écran : si le programme le garde ouvert, demander à l'utilisateur de le fermer sans enregistrer, puis modifier (le programme refuse d'écrire dans un document ouvert).
7. Voie écran, seulement si l'utilisateur demande d'ouvrir Calc : windows__App mode=launch name='LibreOffice Calc' ; fermer la boîte « Astuce du jour » si elle s'affiche ; windows__Click sur la cellule A1 (position lue au Snapshot), puis windows__Type (Tab passe à la cellule de droite, Entrée à la ligne suivante) ; PDF par Fichier > « Exporter au format PDF… » ; Excel par Fichier > « Enregistrer sous… », type « Excel 2007-365 (.xlsx) », puis « Utiliser le format Excel 2007-365 ! » ; fermer en vérifiant au Snapshot que Calc est devant avant windows__Shortcut 'alt+f4'.

## Pieges a eviter
- « Enregistrer sous » en changeant seulement l'extension en .pdf ne crée pas un vrai PDF : passer par « Exporter au format PDF ».
- Ne jamais écrire un raccourci de mémoire : ouvrir le menu et lire les libellés au Snapshot.
- bureautique__creer_excel refuse d'écraser un fichier existant : choisir un nouveau nom.
- Les nombres doivent rester des nombres (12, pas « 12 € ») pour que les totaux marchent ; mettre l'unité dans l'en-tête.
- Garder la formule =SUM ; ne jamais remplacer une formule par un nombre sans le dire.
- Ne jamais annoncer une modification comme faite, ni cocher son étape, sans avoir appelé bureautique__modifier_excel puis relu le résultat avec lire_excel.
- bureautique__modifier_excel réécrit une seule feuille : pour une deuxième feuille, le dire à l'utilisateur plutôt que de perdre la première.
