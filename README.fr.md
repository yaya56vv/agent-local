# Agent Local

**🇬🇧 English version: [README.md](README.md)**

Un agent d'intelligence artificielle **qui tourne entièrement sur votre PC Windows**. Il lit et range vos fichiers, crée des PDF, des documents Word et Excel, pilote un navigateur, cherche sur le web, surveille la santé du PC, et vous parle à voix haute. Vous pouvez aussi lui dicter vos demandes. Le modèle d'IA tourne sur votre carte graphique : vos fichiers et vos conversations ne partent pas sur Internet.

Il **demande votre accord** avant toute action qui modifie quelque chose ou envoie des données, selon le niveau d'autonomie que vous choisissez. L'interface, l'agent, la voix et la dictée fonctionnent **en français et en anglais**.

![Agent Local au travail : un bilan de santé rapide du PC, de la demande à la réponse (en accéléré)](docs/images/demo.gif)

*Une vraie mission, en accéléré : « fais un rapide bilan de santé de mon PC : températures des cartes graphiques et espace disque libre, puis résume-le en trois lignes ». Terminée en 53 secondes sur une RTX 3090. Le volet Mémoire est flouté pour préserver la vie privée.*

| Écran d'accueil | Mission en cours | Résultat |
|---|---|---|
| ![Écran d'accueil](docs/images/cockpit-accueil.png) | ![Mission en cours : le plan et les actions à droite](docs/images/cockpit-en-action.png) | ![Résultat de la mission](docs/images/cockpit-resultat.png) |

---

## Ce qu'Agent Local sait faire

**Parler et écouter**
- **Lit ses réponses à voix haute** avec une voix naturelle (voix Microsoft en français ou en anglais), avec une **voix de secours hors ligne** (XTTS-v2) quand Internet est coupé.
- **Dictée** : maintenez **Ctrl+Alt** et parlez, dans Agent Local ou dans **n'importe quelle autre fenêtre** (Word, votre navigateur, vos e-mails…). La transcription se fait sur votre PC (Whisper large-v3). En **mode conversation**, vous maintenez Ctrl+Alt, vous parlez, vous relâchez, et votre demande part toute seule : rien à taper, rien à cliquer.
- **Les messages vocaux envoyés depuis votre téléphone** (module Telegram) sont transcrits et traités comme une demande écrite.

**Voir**
- **Vision** : il lit une image que vous lui donnez, ou **regarde votre écran** pour comprendre ce qui s'y passe.

**Fichiers et documents**
- Lit, cherche, renomme, déplace et **range vos fichiers et dossiers**.
- **PDF** : lit, crée et remplit des documents PDF, sans Internet.
- **Word et Excel** : lit et crée des documents et des tableaux.
- Affiche **en direct** ce qu'il rédige (lettres, petits programmes…).
- Ne supprime qu'en envoyant à la **Corbeille**, avec votre accord ; une **copie de sécurité** est faite avant chaque modification, avec un bouton **« Annuler la dernière modification »**.

**Votre PC**
- Exécute des commandes **PowerShell** (celles qui ne font que lire passent seules, les autres avec votre accord).
- **Pilote Windows** : ouvre des logiciels, clique, tape au clavier, comme vous le feriez.
- **Installe et désinstalle des logiciels** avec winget, avec votre accord.
- **Santé du PC** : températures, disques, programmes au démarrage, journaux de Windows, matériel.
- **Trousse de réparation** : 10 gestes de dépannage en administrateur, chacun confirmé par Windows.

**Web et connaissances**
- **Recherche web** sans compte ni clé (SearXNG), et lecture des pages.
- **Navigateur** dans un profil séparé : navigation, lecture, remplissage de formulaires (il demande avant d'envoyer).
- **Wikipédia hors ligne** (Kiwix), pour répondre même quand Internet est coupé.

**Organisation et mémoire**
- **Plan de mission** : pour une demande en plusieurs étapes, il affiche son plan, chaque action réalisée, la progression et la durée.
- **Planificateur** : tâches qui reviennent (« tous les matins à 8 h, donne-moi la météo »).
- **Carnet de mémoire** : il retient ce que vous lui confiez, s'en souvient tout seul, et vous pouvez y chercher.
- **Historique des conversations** : reprenez n'importe quelle conversation là où elle s'était arrêtée.
- **Compétences** : il apprend des façons de faire et les réutilise ; 21 fiches de méthode sont fournies (bilan de santé, carte du PC, lettre ou CV, tri des mails…), en français et en anglais.

**Il apprend et se contrôle**
- **Relecture de fin de mission** : quand le PC est calme, il relit la mission et en tire des leçons, que vous voyez et retirez dans le volet « Ce que j'ai appris ».
- **Preuves** : après une action, le programme vérifie lui-même qu'elle a eu lieu (document relu, mail retrouvé dans les Envoyés, fenêtre fermée…) et termine la réponse par ✅ Prouvé, ⚠ À confirmer ou ❌ Raté.
- **Contrôles** : ce que vous avez demandé est vérifié à la fin ; un succès annoncé sans preuve ou un chiffre sans source est repéré et signalé.
- **Outils forgés** : il écrit de petits outils de calcul qu'il réutilise, après un contrôle de leur code.
- **Marche arrière** jusqu'à un point choisi, **file des missions**, **« Je m'absente »** : les accords partent sur Telegram et la mission continue.

**Vous voyez tout ce qu'il fait**
- Le **flux réel** affiche ses pensées, ses actions et ses réponses (avec des filtres), un bouton **STOP** l'arrête à tout moment, et une jauge montre le remplissage de sa mémoire.

**Modules avancés** (désactivés par défaut) : missions depuis votre téléphone avec **Telegram**, tri de vos **mails** (Gmail, Yahoo), lancement de vos automatisations **n8n**, second avis d'un **modèle en ligne** (OpenRouter), longues missions confiées à **Hermes Agent**. Voir [docs/modules.fr.md](docs/modules.fr.md).

---

## Votre PC peut-il faire tourner Agent Local ?

Agent Local a besoin d'une **carte graphique NVIDIA**. Plus elle a de mémoire, plus le modèle peut être capable. L'assistant d'installation détecte votre carte, vous indique votre palier et vous propose le bon modèle **avant tout téléchargement**.

| Votre carte (mémoire vidéo) | Modèle conseillé (+ vision) | Fichiers | Mémoire de conversation | Ce qu'il fait bien | Ce qu'il fait mal | Verdict |
|---|---|---|---|---|---|---|
| **24 Go et plus** | Qwen3.8-27B · UD-Q4_K_M | 16,6 + 0,9 Go *(mesuré)* | 65 536 jetons *(mesuré : 19,3 Go occupés ; 131 072 tient en 21,8 Go)* | missions longues en plusieurs étapes, outils nombreux, vision, français et anglais soignés | réponses plus lentes qu'un petit modèle | **complet** |
| **16 Go** | Qwen3.5-9B · Q6_K | 7,5 + 0,9 Go *(mesuré)* | 65 536 jetons *(estimé)* | tâches courantes, fichiers, recherche, vision, rapide | se trompe plus souvent sur les longues missions et les formulaires compliqués | **utilisable** |
| **12 Go** | Qwen3.5-9B · Q4_K_M | 5,7 + 0,9 Go *(mesuré)* | 65 536 jetons *(estimé)* | questions, fichiers, recherches simples | missions en plusieurs étapes peu fiables | **limité** |
| **8 Go** | Qwen3.5-4B · Q4_K_M | 2,7 + 0,7 Go *(mesuré)* | 65 536 jetons *(estimé)* | petites questions, lecture de fichiers | choisit souvent mal ses outils | **déconseillé** |
| **Sans carte NVIDIA** | — | — | — | — | — | **non pris en charge pour l'instant** (prévu plus tard) |

*« Mesuré » : taille des fichiers sur Hugging Face, et palier 24 Go sur une vraie RTX 3090 (ci-dessous). « Estimé » : pas encore mesuré ; l'assistant ajuste la mémoire de conversation.*

**Mesuré le 21/11/2026** — RTX 3090 (24 Go) seule, llama.cpp officiel b12193 (CUDA 12.4), Qwen3.8-27B UD-Q4_K_M + vision, 65 536 jetons, cache q8_0 : chargé en 15 s ; 19,3 Go de mémoire vidéo occupés ; **41,5 jetons/s** pour une réponse courte, 38,9 jetons/s avec 9 000 jetons de contexte ; lecture du contexte à 1 400 jetons/s. Dictée Whisper large-v3 sur la **même** carte : +2,2 Go (21,5 Go au total), une phrase transcrite en 1,8 s. Avec 131 072 jetons : 21,8 Go, même vitesse.

**Mesuré le 20/12/2026, moteur ninfer** (proposé d'office avec une RTX 3090) — même carte, ninfer v0.27.0 officiel avec son profil DFlash2, même modèle Qwen3.8-27B au format .ninfer, vision comprise, sur une installation neuve d'Agent Local 1.2.0. Mesure prise pendant 17 vraies missions en français et en anglais (lettre Word, tableau Excel, recherche avec sources, bilan de santé…) et le banc d'essai : vitesse relevée par ninfer pour chacune des 55 demandes au modèle, sans rien d'autre sur la carte. **Écriture : 139 jetons/s en médiane** (de 100 à 313 selon la demande) ; **lecture du contexte : 1 240 jetons/s en médiane**. Sur un texte libre et long, sans outils, l'écriture descend à environ 81 jetons/s. llama.cpp n'a pas été remesuré pour cette version.
Pourquoi au moins 65 536 jetons de mémoire ? À chaque étape, l'agent relit la description de tous ses outils (environ 15 000 à 27 000 jetons selon les modules activés).

### Configuration

| | Minimum | Recommandé |
|---|---|---|
| Système | Windows 10 22H2 ou Windows 11, 64 bits | Windows 11 |
| Carte graphique | NVIDIA 8 Go (12 Go pour un usage réel) | NVIDIA 24 Go |
| Pilote NVIDIA | 551.61 ou plus récent (CUDA 12.4) | dernier pilote |
| Mémoire vive | 16 Go *(estimé)* | 32 Go |
| Disque | ≈ 6 Go libres pour le palier 8 Go *(estimé)* | ≈ 19 Go pour le palier 24 Go *(mesuré : modèle 17,5 + moteur 1,2 + Python 0,1)*, plus avec les modules, sur un SSD |
| Internet | pour l'installation seulement | — |

### Modules facultatifs

| Module | Espace disque en plus | Carte graphique | Internet |
|---|---|---|---|
| Dictée (Whisper large-v3) | ≈ 4,5 Go *(estimé)* | NVIDIA : +2,2 Go de mémoire vidéo, tient à côté du 27B sur une seule carte de 24 Go *(mesuré)* ; sinon processeur, plus lent | installation seulement |
| Voix (Microsoft edge-tts) | — | non | **oui, à chaque phrase lue** |
| Voix de secours hors ligne (XTTS-v2, non commercial) | ≈ 6 Go *(estimé)* | NVIDIA conseillée | installation seulement |
| Wikipédia hors ligne (Kiwix, dans votre langue) | ≈ 12 Go en français, ≈ 49 Go en anglais *(mesuré)* | non | installation seulement |
| Recherche web (SearXNG dans Docker Desktop) | ≈ 4 Go *(estimé)* | non | oui |
| Navigateur (profil isolé) | ≈ 0,5 Go *(estimé)* | non | oui |
| Santé du PC (Autoruns, LibreHardwareMonitor, CrystalDiskInfo) | ≈ 0,1 Go | non | installation seulement |

---

## Installation

1. Téléchargez ce dépôt (bouton **Code → Download ZIP**) et décompressez-le (clic droit → **Extraire tout**), par exemple dans `C:\AgentLocal`. Ne lancez rien depuis l'intérieur du zip.
2. Dans le dossier décompressé, **double-cliquez sur `Installer Agent Local`**.
   Il installe le strict minimum : Python 3.13 et Node.js (s'ils manquent, avec winget), puis les dépendances d'Agent Local. Il crée un raccourci sur le Bureau et ouvre Agent Local.
3. **L'assistant de premier lancement** vous guide en 5 écrans :
   1. **langue**, prénom et dossier où ranger ce que l'agent crée ;
   2. **modèle** : détection de votre carte, modèle conseillé téléchargé depuis Hugging Face (vérifié par empreinte), ou votre propre fichier GGUF ; moteur llama.cpp officiel, ou **ninfer** si une RTX 3090 est détectée (plus rapide, voir les mesures ci-dessus ; bouton « Moteur » pour passer de l'un à l'autre) ;
   3. **niveau d'autonomie** : Prudent (par défaut), Équilibré ou Autonome ;
   4. **modules** à cocher, avec un bouton « Tester » pour la voix et la dictée, la licence de chaque composant et une case « J'accepte » ;
   5. **outils administrateur** facultatifs (santé du PC, trousse de réparation), installés avec la confirmation de Windows.

Si vous cochez la recherche web, la messagerie ou n8n, l'assistant vérifie Docker Desktop. S'il manque, il l'installe (licence affichée, case « J'accepte », source officielle winget, WSL 2 si besoin, droits de votre compte), prévient avant le redémarrage nécessaire, puis reprend tout seul à la même étape.

Vous ne modifiez aucun fichier à la main : tout se règle ensuite dans **⚙ Réglages**.
Détails : [docs/installation.fr.md](docs/installation.fr.md).

### Votre premier workflow n8n

Agent Local ne fournit aucun workflow : vous créez les vôtres dans n8n (installé depuis l'assistant ou **Réglages → Modules**, case n8n).

1. Ouvrez n8n sur `http://localhost:5678`, puis cliquez sur « Create workflow ».
2. Ajoutez le déclencheur « Webhook » (les workflows visibles par l'agent doivent commencer par un Webhook, un Schedule, un Form ou un Chat).
3. Ajoutez une action simple, comme « Edit Fields (Set) » pour renvoyer un texte, ou « Send Email ».
4. Enregistrez (« Save ») avec un nom et une description clairs : l'agent choisit d'après eux.
5. Dans les Settings du workflow, cochez « Available in MCP », puis activez le workflow (« Active » / « Publish »).
6. Dans Agent Local, demandez par exemple « lance mon workflow X » : l'agent demande toujours votre accord avant chaque lancement.

Le compte et les workflows n8n sont gardés dans le volume Docker `agent-local-n8n`, conservé quand le conteneur est recréé.

---

## Ce que l'agent peut faire, et ce qu'il demande avant

| Niveau | En une phrase |
|---|---|
| **Prudent** (par défaut) | Il lit librement ; il vous demande avant de modifier un fichier, de cliquer pour vous ou d'envoyer quoi que ce soit. |
| **Équilibré** | Il écrit seul dans son dossier de sortie et pilote le navigateur ; il demande pour tout le reste. |
| **Autonome** | Il agit seul dans vos dossiers personnels et vos logiciels ; il demande toujours votre accord pour supprimer, agir en administrateur, envoyer un formulaire, un message ou un e-mail, et pour tout achat ou paiement. |

Toujours actifs, quel que soit le niveau : le dossier d'installation est interdit à l'agent ; une suppression va uniquement à la Corbeille, avec votre accord ; les actions administrateur sont confirmées par Windows ; toutes les actions sont journalisées ; une copie de sécurité est faite avant chaque modification.
Détails : [docs/garde-fous.fr.md](docs/garde-fous.fr.md).

## Avertissements

- **Voix Henri (edge-tts)** : chaque réponse lue est envoyée au service en ligne de Microsoft. edge-tts n'est pas un service officiel ; il peut changer ou s'arrêter. Désactivez la voix si vos conversations sont confidentielles.
- **Voix de secours XTTS-v2** : modèle sous Coqui Public Model License, **usage personnel et non commercial uniquement**.
- **Autonomie** : un modèle d'IA peut se tromper. Gardez le mode Prudent tant que vous ne connaissez pas bien l'agent, et relisez ce qu'il vous demande d'autoriser.
- **Hermès, n8n, conseiller cloud, Telegram, messagerie** : modules avancés, désactivés par défaut. Ils envoient des données à des services tiers ou agissent hors des garde-fous d'Agent Local : lisez [docs/modules.fr.md](docs/modules.fr.md) avant de les activer.

## Licences

Le code d'Agent Local est sous **licence MIT** ([LICENSE](LICENSE)). Les composants externes (modèles, llama.cpp, ninfer, Docker Desktop, Sysinternals, XTTS, Wikipédia…) ne sont **pas** inclus dans ce dépôt. L'assistant les télécharge depuis leur source officielle, après avoir affiché leur licence : voir [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Documentation

- [Installation](docs/installation.fr.md) · [Modules](docs/modules.fr.md) · [Garde-fous](docs/garde-fous.fr.md) · [Architecture](docs/architecture.fr.md)
- [Signaler une faille de sécurité](SECURITY.md)
