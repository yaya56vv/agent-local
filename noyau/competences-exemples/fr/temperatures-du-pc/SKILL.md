---
name: temperatures-du-pc
description: "Donner les températures actuelles du PC (processeur, cartes graphiques, mémoire, disques), lues par sante__temperatures, à utiliser quand l'utilisateur demande les températures de son PC en ce moment."
quand: "Quelles sont les températures de mon PC ? | Températures ? | Quelle est la température actuelle de l'ordinateur ?"
pas_pour: "un bilan de santé (→ bilan-sante-pc) ; un plan d'entretien (→ audit-entretien-pc)"
---
## Quand l'utiliser
Quand l'utilisateur demande simplement les températures du PC maintenant. Une demande simple est servie par le programme lui-même (réponse directe) ; une demande avec une question en plus passe par toi.

## Etapes
1. Lire les températures avec sante__temperatures (aucun argument).
2. Donner le processeur, chaque carte graphique, la mémoire vive et les disques, puis ce qui est à signaler.

## Pieges a eviter
- Ne jamais inventer une valeur absente de la lecture : dire qu'elle n'est pas lue.
- Les maxima sont « depuis le démarrage » : un maximum élevé sous charge n'est pas une surchauffe à lui seul.
