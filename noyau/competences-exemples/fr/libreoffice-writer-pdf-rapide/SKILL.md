---
name: libreoffice-writer-pdf-rapide
description: "Créer un document dans LibreOffice Writer, l'exporter en PDF et fermer Writer. À utiliser seulement quand l'utilisateur demande de passer par Writer ; pour un simple PDF, l'outil pdf__convertir_en_pdf est plus sûr."
quand: "Ouvre LibreOffice Writer et fais-moi un document | Passe par Writer pour écrire ce texte | Rédige ce texte dans Writer et sors-le en PDF | Ouvre Writer pour mettre en page ce document"
pas_pour: "un PDF sans demander Writer (→ convertir-et-modifier-un-pdf) ; une lettre (→ ecrire-lettre-ou-cv)"
---
## Quand l'utiliser
Seulement quand l'utilisateur demande expressément de passer par LibreOffice Writer. Pour un simple document PDF, préférer la voie sans écran : écrire le document (bureautique__creer_word), puis pdf__convertir_en_pdf ; c'est plus rapide et sans risque de clic dans une autre fenêtre.

## Etapes
1. Ouvrir Writer : windows__App mode=launch name='LibreOffice Writer'.
2. Si la boîte « Astuce du jour » s'affiche, la fermer d'abord (bouton OK, repéré dans le Snapshot).
3. Écrire le contenu : windows__Type avec un loc lu dans le Snapshot (la zone de texte du document), press_enter=true pour chaque paragraphe.
4. Exporter en PDF : menu Fichier > « Exporter au format PDF… », puis « Exporter » ; ou le bouton « Exporter directement au format PDF » de la barre d'outils, repéré dans le Snapshot.
5. Dans la boîte d'enregistrement : windows__Type avec le loc du champ « Nom du fichier », le chemin complet dans ton dossier de sortie, puis « Enregistrer ».
6. Vérifier que le PDF existe et se lit : pdf__lire_pdf sur le fichier créé.
7. Fermer Writer : windows__App mode=switch name='LibreOffice Writer' ; Snapshot (le titre de la fenêtre active doit contenir « LibreOffice Writer ») ; seulement alors windows__Shortcut 'alt+f4' ; si une boîte demande d'enregistrer, « Ne pas enregistrer » (le PDF est déjà fait) ; nouveau Snapshot pour confirmer.

## Pieges a eviter
- « Enregistrer sous » en changeant l'extension en .pdf ne crée PAS un vrai PDF : toujours passer par « Exporter au format PDF ».
- Ne jamais envoyer alt+f4 sans avoir vérifié que Writer est la fenêtre active : une autre fenêtre pourrait être fermée.
- Ne pas écrire de raccourcis clavier de mémoire : ouvrir le menu et lire ce qui s'affiche.
- windows__Type exige toujours un loc : lire la position du champ dans le Snapshot avant de taper.
- Ne jamais utiliser fichiers__edit_file sur un .docx ou .xlsx (il refuse l'écriture) : pour modifier un Word existant, bureautique__remplacer_dans_word ; pour un Excel, bureautique__modifier_excel.
