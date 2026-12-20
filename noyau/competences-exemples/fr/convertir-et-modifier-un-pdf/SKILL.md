---
name: convertir-et-modifier-un-pdf
description: "Convertir un document en PDF (Word, Excel, PowerPoint, OpenDocument, texte), remplir un formulaire PDF, assembler des PDF ou en extraire des pages, passer un PDF en Word ou en texte, avec tes outils pdf, Stirling-PDF s'il est installé sur ce PC, et LibreOffice."
quand: "Transforme ma lettre en PDF, puis lis-moi le PDF pour vérifier | Remplis ce formulaire PDF | Passe ce PDF en Word | Fais un PDF de mon document Word | Fusionne ces deux PDF en un seul"
pas_pour: "créer un tableau, même à mettre ensuite en PDF (→ libreoffice-calc-tableau) ; écrire une lettre (→ ecrire-lettre-ou-cv) ; savoir quel programme ouvre les PDF (→ carte-du-pc)"
---
## Quand l'utiliser
Quand l'utilisateur demande de transformer ou convertir un document en PDF, d'enregistrer en PDF, de remplir un formulaire PDF, de fusionner des PDF, de passer un PDF en Word, ou de modifier un PDF. Tout reste sur le PC : Stirling-PDF, s'il est installé, n'écoute que sur ce PC.

## Etapes
1. Lire, créer un PDF à partir d'un texte, assembler des PDF ou en extraire des pages : tes outils pdf (pdf__lire_pdf, pdf__creer_pdf, pdf__assembler_pdf, pdf__extraire_pages).
2. Word, Excel, PowerPoint, OpenDocument, texte ou image vers PDF : pdf__convertir_en_pdf (chemin du document ; chemin_sortie facultatif, par défaut même nom à côté). Il passe par Stirling-PDF, puis par LibreOffice si Stirling ne répond pas, et n'écrase jamais un PDF existant. Puis vérifier le PDF avec pdf__lire_pdf.
3. Remplir un formulaire : pdf__infos_pdf pour connaître le nom exact des champs, puis pdf__remplir_formulaire (nouveau fichier, jamais l'original), puis relire le PDF rempli.
4. PDF vers Word ou vers texte, si Stirling-PDF est installé : vérifier qu'il répond (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 http://127.0.0.1:8095/api/v1/info/status, code 200 = prêt), puis curl.exe -s -S -f -m 120 -F 'fileInput=@C:\chemin\document.pdf' http://127.0.0.1:8095/api/v1/convert/pdf/word -o 'C:\chemin\document.docx' (curl.exe et non curl ; jamais un fichier existant en sortie ; la commande écrit un fichier, l'accord est demandé). Pour du texte, pdf__lire_pdf suffit le plus souvent.
5. Modifier le TEXTE d'un PDF : passer par Word (PDF vers Word, correction avec bureautique__remplacer_dans_word, puis pdf__convertir_en_pdf), ou proposer à l'utilisateur la page de Stirling-PDF (http://127.0.0.1:8095) s'il est installé.

## Pieges a eviter
- Ne jamais dire qu'un PDF est fait sans l'avoir vérifié (le fichier existe, pdf__lire_pdf le lit).
- Ne jamais écraser l'original ni un PDF existant : choisir un nouveau nom (ajouter « v2 » ou la date). Si l'utilisateur veut refaire un PDF du même nom, mettre d'abord l'ancien à la Corbeille (terminal__mettre_a_la_corbeille), pdf__convertir_en_pdf refusant d'écraser.
- Stirling-PDF n'écoute que sur ce PC (127.0.0.1:8095) : aucune adresse Internet, aucun compte à saisir ; s'il n'est pas installé, LibreOffice fait la conversion.
- Un PDF scanné n'a pas de texte : pdf__lire_pdf le lit par reconnaissance de texte quand Stirling-PDF est là ; sinon, regarder la page avec regarder.
