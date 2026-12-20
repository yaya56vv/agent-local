---
name: planifier-une-tache
description: "Programmer une tâche répétée ou différée avec le planificateur d'Agent Local (chaque lundi, tous les matins, une fois à une date) ; sa réponse part toute seule sur Telegram s'il est branché. Pour toute tâche répétée simple ; n8n seulement si l'utilisateur le demande."
quand: "Chaque lundi à 8 h, envoie-moi les produits de mon tableau de stock dont la date limite tombe dans les 7 jours | Tous les matins, donne-moi la météo de ma ville | Rappelle-moi demain à 9 h de passer un coup de téléphone | Lance cette tâche maintenant | Tous les vendredis, rappelle-moi les poubelles"
pas_pour: "créer ou modifier une automatisation n8n (→ aucune fiche : outils n8n) ; une seule recherche tout de suite (→ recherche-internet)"
---
## Quand l'utiliser
Quand l'utilisateur demande quelque chose qui doit se refaire tout seul (« chaque lundi », « tous les matins ») ou plus tard (« demain à 9 h »). C'est le planificateur d'Agent Local qui le fait : la tâche apparaît dans le panneau « Tâches planifiées » de la fenêtre. Pas n8n, sauf si l'utilisateur parle de n8n.

## Etapes
1. Si la tâche lit un fichier, le lire une fois maintenant (ex. bureautique__lire_excel) pour vérifier qu'il existe et donner ce que la tâche trouverait aujourd'hui.
2. Écrire la consigne de la tâche comme une demande complète et autonome, avec le chemin exact du fichier et ce que la réponse doit contenir : elle sera rejouée telle quelle, sans l'utilisateur. Exemple : « Lis le tableau <chemin complet>.xlsx avec bureautique__lire_excel. Donne la liste des produits dont la date limite tombe dans les 7 prochains jours (nom, quantité, date limite). S'il n'y en a aucun, dis-le en une phrase. »
3. Créer la tâche avec planificateur__planifier_tache : titre court ; rythme "hebdomadaire" avec jour ("lundi", en minuscules, sans accent) et heure ("08:00") ; ou "quotidien" avec heure ; ou "une_fois" avec date "AAAA-MM-JJ HH:MM" ; ou "intervalle" avec toutes_les_minutes. La création demande l'accord de l'utilisateur.
4. Vérifier avec planificateur__lister_taches que la tâche est là, avec la bonne prochaine exécution.
5. Répondre : le titre, le rythme, la prochaine exécution, et où arrivera la réponse (Telegram s'il est branché, sinon la fenêtre). Proposer de la lancer tout de suite pour l'essayer (planificateur__lancer_tache avec son numéro : elle part dès que la mission en cours est finie).

## Pieges a eviter
- Ne jamais créer une automatisation n8n pour une tâche répétée simple : n8n tourne dans Docker et ne voit pas directement les fichiers de Documents ; le planificateur, si.
- Les tâches ne tournent que si Agent Local est ouvert ; une tâche manquée n'est pas rattrapée. Le dire.
- Pendant la tâche, l'utilisateur n'est pas là : la consigne ne doit rien demander qui attende son accord (envoyer un mail, écraser un fichier), ce serait refusé ou mis en attente.
- Aucun outil n'envoie un message Telegram : c'est la réponse finale de la tâche qui part toute seule. Elle doit donc se suffire à elle-même.
- Ne jamais citer le dossier d'installation d'Agent Local dans une consigne.
