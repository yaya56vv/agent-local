---
name: audit-entretien-pc
description: "Audit d'entretien complet du PC en LECTURE SEULE : températures, incidents des 7 derniers jours, programmes gourmands, démarrage, périphériques en erreur, disques, mises à jour en attente, pilote graphique comparé à la dernière version ; produit un rapport Word avec un plan d'action classé (urgent / conseillé / facultatif, chaque action justifiée par un chiffre mesuré) et la liste des mises à jour, dans le dossier des bilans. À utiliser quand l'utilisateur demande un audit d'entretien, un entretien complet ou un bilan élargi avec un plan d'action."
quand: "Fais un audit d'entretien complet de mon PC | Je veux un plan d'action pour entretenir mon ordinateur | Mon ordinateur rame, qu'est-ce que je devrais entretenir ? | Propose-moi un programme d'entretien pour mon PC, sans rien changer"
pas_pour: "un simple bilan de santé (→ bilan-sante-pc) ; une seule température ou un seul disque (→ temperatures-du-pc, verifier-espace-disque)"
---
## Quand l'utiliser
Quand l'utilisateur demande un audit d'entretien, un entretien complet de son PC, ou un bilan élargi (températures, incidents, démarrage, périphériques, disques, mises à jour) avec un plan d'action classé par priorité.

## Etapes
1. Planifier avec plan_mission (lectures, comparaisons, analyse, deux fichiers, résumé).
2. Dans UN SEUL tour, lancer toutes les lectures ensemble : sante__temperatures, sante__incidents_graves (jours=7), sante__evenements_recents (heures=168), sante__processus_gourmands, sante__demarrage_windows, materiel__peripheriques_en_erreur, sante__fiche_materiel, sante__sante_disques, et la commande PowerShell en lecture « winget upgrade --accept-source-agreements --disable-interactivity » (sans --list, l'option n'existe pas).
3. Dans le même tour que la première analyse : rechercher_web la dernière version du pilote de la carte graphique lue dans la fiche du matériel (le résumé donne souvent la version et sa date ; citer la source) et la page Microsoft Learn « Windows 11 release information » pour la dernière build.
4. Second avis du cloud : SEULEMENT si l'utilisateur l'a demandé lui-même (il nomme le cloud ou le conseiller). Alors : cloud__demander_au_cloud avec les faits mesurés et ton analyse, comparer, corriger et dire ce que le second avis a changé. Sinon, ne pas l'appeler (le programme le refuserait) ; pour un audit important, le proposer en une phrase à la fin.
5. Classer les constats : un incident marqué « SEMBLE AVOIR CESSE » est « résolu ou en sommeil », jamais présenté comme en cours ; une erreur que l'utilisateur a déjà dite connue n'est pas présentée comme nouvelle ; chaque action du plan cite le chiffre mesuré qui la justifie.
6. CRÉER les deux fichiers AVANT de les annoncer : le rapport avec bureautique__creer_word (constats, puis plan urgent / conseillé / facultatif) et la liste des mises à jour avec bureautique__creer_excel, dans le sous-dossier Bilans de ton dossier de sortie.
7. Réponse finale : les 3 points les plus importants, le doute éventuel sur un résultat (le dire honnêtement) et les fichiers créés avec leurs chemins exacts.

## Pieges a eviter
- Ne jamais annoncer un fichier « créé » sans avoir appelé l'outil de création (creer_word, creer_excel) dans cette conversation : créer le dossier ne crée pas le fichier.
- « winget upgrade --list » n'existe pas (erreur « nom de l'argument non reconnu ») : utiliser « winget upgrade --accept-source-agreements --disable-interactivity ».
- Ne pas affirmer la build exacte d'un Patch Tuesday si la page ne donne que sa date de mise à jour : écrire « à vérifier lors de la prochaine session Windows Update ».
- Les maxima de température sont « depuis le démarrage », sans heure ni charge connues : les présenter comme points de surveillance, pas comme diagnostic de panne.
- Un bridage du processeur n'est pas forcément de la chaleur (limite de puissance, mode d'alimentation du constructeur) : le dire comme un doute.
- Audit en lecture seule : aucune installation, aucun déplacement, aucune modification ; seule exception, la création des fichiers de rapport demandés.
