# Journal des changements

English version: [CHANGELOG.md](CHANGELOG.md)

## 1.2.3 (décembre 2026)

- Un texte comme « A: rendez-vous mardi » ou « Q: pourquoi ? » était pris pour un chemin et refusé, même dans une note, un plan ou un artefact ; il ne l'est plus. Les vrais chemins (`c:temp`, `C:dossier\…`, `\\serveur\…`, `C: \..\…`) restent refusés. Rien d'autre ne change.

## 1.2.2 (décembre 2026)

Corrections de sécurité seulement.

- Un **lien ou une jonction** qui mène dans la zone interdite (le dossier d'installation) ne passe plus : un chemin donné à un outil, ou aux « yeux » de l'agent, est vérifié par son chemin écrit et par sa cible réelle. Une recherche lancée depuis une jonction placée au-dessus de la zone saute la zone, comme une recherche ordinaire le faisait déjà.
- Les autres écritures d'un même chemin sont reconnues : `\\?\C:\…`, `\\.\C:\…`, un chemin depuis la racine du lecteur (`\Users\…`, `/Users/…`), des barres mélangées.
- Une commande PowerShell qui atteint la zone par des **jokers** (`…\Agent*\*.json`) ou avec un accent écrit en deux caractères est refusée, comme une commande qui nomme la zone.
- **Les chemins réseau et de périphérique donnés aux outils de l'agent sont refusés par défaut** : `\\serveur\partage\…`, les partages de ce PC sous n'importe quel nom (`\\localhost\C$\…`), `\\?\UNC\…`, `\??\…`, `GLOBALROOT`, `Volume{…}`, et un chemin relatif à un lecteur (`C:dossier`). Un tel chemin est refusé avant tout autre contrôle et n'est jamais ouvert : ouvrir un chemin réseau choisi par une page web ou un mail pourrait envoyer l'empreinte de votre connexion Windows à une autre machine. Un lien local dont la cible est un chemin réseau est refusé aussi (il est suivi une fois pour connaître sa cible). **Limite connue : l'agent ne peut plus lire un partage réseau ni un NAS par ses outils.** Un chemin réseau écrit dans une commande PowerShell n'est pas encore concerné par ce refus.
- Rien d'autre ne change.

## 1.2.1 (décembre 2026)

- Quand une recherche de l'agent avait été refusée par un garde-fou, une autre recherche réussie suffisait à laisser passer une réponse comme « rien dans tout ton profil », même si elle portait sur un autre fichier ou seulement sur un sous-dossier. Désormais, seule une recherche du même nom, dans le même dossier ou un dossier plus large, peut appuyer ce constat ; sinon la phrase est remplacée par la note du refus.
- Une recherche faite par Windows-MCP (mode « search ») compte maintenant comme une recherche : elle n'est plus signalée à tort.
- Rien d'autre ne change.

## 1.2.0 (décembre 2026)

Cette version contient aussi le moteur ninfer préparé pour une 1.1.0 qui n'a jamais été publiée.

**Moteur et modèle**
- Avec une RTX 3090, le moteur **ninfer** est proposé d'office : le même modèle Qwen3.8-27B répond environ 2,5 fois plus vite qu'avec llama.cpp. C'est la version officielle v0.27.0 du projet, vérifiée par empreinte ; l'assistant contrôle le pilote NVIDIA (572.61 ou plus récent) et le runtime Microsoft Visual C++ 2022. Le bouton « Moteur » passe de l'un à l'autre.
- Ce que ninfer a déjà lu est gardé sur le disque pour reprendre plus vite (dossier et taille dans Réglages → Modèle → Options expertes) ; après 8 minutes sans demande, ninfer rend la mémoire de la carte.
- Surveillance de la chaleur de la carte du modèle : réflexion plus courte à 94 °C, pause à 100 °C, reprise à 90 °C.
- Réflexion dosée selon l'étape : longue au départ et après une erreur, courte après un geste simple.

**Une mémoire qui apprend**
- Après la réponse, quand le PC est calme, l'agent relit la mission et en tire des leçons, visibles dans le volet « Ce que j'ai appris » (Retirer / Remettre).
- Exploration de vos dossiers, rêve qui range le carnet, bibliothécaire qui signale les souvenirs inutiles ou périmés (rien n'est retiré sans vous), exemples de missions réussies.
- 21 fiches de méthode fournies, en français et en anglais (bilan de santé, carte du PC, lettre ou CV, tri des mails…). Trois répondent sans le modèle, en une seconde : températures, espace disque, programmes ouverts.
- Outils forgés : l'agent peut écrire un petit outil de calcul ou de transformation qu'il réutilise (code contrôlé, liste blanche de bibliothèques).

**Des réponses contrôlées**
- Ce que vous avez demandé est noté au départ et vérifié à la fin : fichier attendu, interdits comme « sans envoyer ».
- Après une action, le programme cherche lui-même la preuve (document relu, mail retrouvé dans les Envoyés, fenêtre fermée…) ; la réponse se termine par ✅ Prouvé, ⚠ À confirmer ou ❌ Raté.
- Un succès annoncé sans geste, une promesse non tenue ou un chiffre sans source sont repérés par le programme, corrigés une fois, sinon signalés dans la réponse.
- Un relecteur indépendant relit les missions qui produisent un fichier ou un mail ; le conseiller cloud vérifie la réponse quand vous dites que la mission est importante.

**Vos accords**
- « Toujours pour ce geste », « Toute la mission » et « Je m'absente », selon le niveau d'autonomie ; volet « Accords permanents ».
- Marche arrière jusqu'à un point choisi de la journée ; file des missions ; message pendant une mission pour la guider.
- Trois garde-fous de plus : le sas (12), les outils forgés (13), la lecture seule (14). Voir [docs/garde-fous.fr.md](docs/garde-fous.fr.md).

**Autres**
- PDF : conversion en PDF par LibreOffice (ou Stirling-PDF s'il est installé sur ce PC), lecture des pages scannées par la reconnaissance de texte de Stirling-PDF ; une page de PDF se regarde avec pypdfium2.
- Banc d'essai après un changement, et propositions d'amélioration (Réglages → Autonomie, case décochée par défaut).
- Rapport du soir : ce qui a raté dans la journée, rangé par symptôme.
- Tout en anglais : fenêtre, messages, consigne du modèle, et les lectures du programme (refus, pannes, contrôles) dans les deux langues.
- « Mes données » efface aussi tout ce que l'agent a appris.
- Une installation existante garde ses règles et son moteur.
- Quand vous changez de langue, les fiches d'exemple de la nouvelle langue qui vous manquent sont ajoutées ; les vôtres ne sont pas touchées, et une fiche mise à la corbeille ne revient pas.

**Ce qui a été essayé, et ce qui ne l'a pas été**
- Essayé en vrai, le 20/12/2026, sur une installation neuve (dossier neuf, environnement Python neuf, ninfer v0.27.0 téléchargé par l'assistant), RTX 3090 : 17 missions en français et en anglais (réponses directes, lettre Word, tableau Excel, recherche avec sources, bilan de santé, refus d'une zone interdite), le banc d'essai (6 sur 6), la file des missions ; vitesse d'écriture médiane de 139 jetons/s pendant les missions.
- Hermès, Telegram, voix et dictée : chargés sans erreur sans être configurés, et l'agent démarre avec chacun d'eux activé, puis avec les quatre ensemble, en français et en anglais. Hermès absent le dit ; un message vocal reçu sur Telegram sans la dictée installée reçoit « Je n'ai pas réussi à transcrire ce message vocal ».
- **Pas essayés en vrai pour cette version** : une vraie mission confiée à Hermès (Hermès n'était pas installé), un vrai robot Telegram, la lecture à voix haute, la dictée par Whisper, la messagerie (Gmail, Yahoo), n8n, le navigateur, Windows-MCP, le conseiller cloud, Wikipédia hors ligne, les réparations, le moteur llama.cpp, un compte Windows vierge (l'installation neuve a été faite sur un PC déjà équipé), une autre carte que la RTX 3090.

**Limites connues**
- Après un changement de langue, la voix garde celle de la première langue choisie : relancez l'assistant de premier lancement pour en prendre une dans la nouvelle langue.

## 1.0.3 (décembre 2026)

- Le module facultatif Hermès ne démarrait plus depuis la 1.0.0 : son serveur d'outils s'arrêtait au lancement sur une erreur (`NameError: name 'tr' is not defined`), et les outils d'Hermès manquaient donc à l'agent. Corrigé.
- Rien d'autre ne change.

## 1.0.2 (décembre 2026)

**Correctif de confidentialité, conseillé à tous.**

- Le module facultatif de pilotage de Windows (Windows-MCP, coupé par défaut) démarrait PostHog, ses statistiques d'usage et ses rapports d'erreur automatiques, parce que le réglage `ANONYMIZED_TELEMETRY=false` manquait. Agent Local donne désormais ce réglage à chaque serveur d'outils qu'il lance : les installations déjà faites sont corrigées aussi, sans toucher à leur configuration.
- Rien d'autre ne change.

## 1.0.1 (novembre 2026)

- Nouvelle icône.

## 1.0.0 (novembre 2026)

- Première version publique.
