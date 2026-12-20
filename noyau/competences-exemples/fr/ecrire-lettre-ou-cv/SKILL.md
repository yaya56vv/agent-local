---
name: ecrire-lettre-ou-cv
description: "Rédiger une lettre (motivation, administration, réclamation), un CV ou aider à une démarche administrative, en français soigné et sobre, à partir des documents de l'utilisateur, et ranger le résultat dans le dossier de sortie. À utiliser quand l'utilisateur demande d'écrire une lettre, un courrier, un CV, une candidature, ou de l'aider dans une démarche."
quand: "Écris une lettre à ma mutuelle pour demander une attestation, et enregistre-la en Word | Écris une lettre à ma banque pour changer mon adresse, en Word puis en PDF | Fais-moi un courrier | Refais mon CV pour un poste de vendeur | Aide-moi à écrire une réclamation à mon opérateur"
pas_pour: "copier ou ranger une lettre déjà écrite (→ aucune fiche) ; trouver où est rangé un CV ou une lettre (→ carte-du-pc) ; remplir un formulaire sur un site (→ remplir-un-formulaire-web)"
---
## Quand l'utiliser
Quand l'utilisateur demande une lettre, un courrier, un CV, une lettre de motivation, ou de l'aide pour une démarche administrative.

## Etapes
1. Repère le but : à qui, pour quoi, pour quand. S'il manque une information indispensable (le destinataire, l'objet), pose une seule question.
2. Cherche les informations utiles dans les documents de l'utilisateur (la carte du PC dit où sont ses CV et ses courriers) avec fichiers__list_directory puis bureautique__lire_word ou pdf__lire_pdf. Ne recopie que ce qui sert au document.
3. Rédige d'abord le texte dans un artefact (creer_artefact) pour que l'utilisateur le relise.
4. Si la demande dit déjà « en Word » ou « en PDF », enregistre-le aussitôt avec bureautique__creer_word dans le sous-dossier Lettres de ton dossier de sortie (ou CV pour un CV), puis pdf__convertir_en_pdf si un PDF est demandé. Sinon, propose de l'enregistrer en une phrase.
5. Dis en une phrase où se trouvent les fichiers.

## Pieges a eviter
- Français soigné et sobre, phrases courtes, sans formule pompeuse.
- Les documents personnels restent où ils sont : ne déplace et ne modifie rien dans les dossiers de papiers de l'utilisateur.
- N'écris jamais dans une fiche, un souvenir ou une réponse un numéro d'identité, de sécurité sociale, de compte, un mot de passe ou une information de santé.
- Ne jamais inventer une date, une adresse, un numéro de dossier ou un diplôme : laisser un repère visible (« [numéro de contrat] ») à compléter.
- Formulaire en ligne : suis la fiche remplir-un-formulaire-web ; ne tape jamais de mot de passe ni de numéro de carte, et demande toujours l'accord de l'utilisateur avant d'envoyer.
- Pour refaire un Word déjà enregistré : bureautique__creer_word avec remplacer=true (Agent Local en garde une copie), ou bureautique__remplacer_dans_word pour un passage. Jamais par la Corbeille.
