# Garde-fous

**English: [garde-fous.md](garde-fous.md)**

Règle de conception : **une protection est dans le code, jamais seulement dans la consigne du modèle.** Quoi que pense le modèle, une action protégée ne passe pas. Les numéros renvoient aux commentaires de `noyau/agent.py`.

## Niveaux d'autonomie (`noyau/reglages.py`)

| | Prudent (défaut) | Équilibré | Autonome |
|---|---|---|---|
| Lire fichiers, pages, matériel | libre | libre | libre |
| Écrire un fichier, créer ou modifier un Word, un Excel, un PDF | accord | libre dans le dossier de sortie, accord ailleurs | libre dans les dossiers personnels, accord ailleurs |
| Écraser ou mettre à la Corbeille un fichier que le filet a copié, archive neuve, document public téléchargé | accord | libre dans le dossier de sortie | libre dans les dossiers personnels (hors Téléchargements) |
| Cliquer et taper dans un logiciel (Windows-MCP) | accord | accord | libre |
| Navigateur : se déplacer, lire | libre | libre | libre |
| Navigateur : cliquer, remplir | accord | libre, sauf envoi, paiement, mot de passe | libre, sauf envoi, paiement, mot de passe |
| Lancer un programme | accord | accord | libre |
| Supprimer (autre cas) | interdit par Windows-MCP ; Corbeille sur accord | Corbeille, sur accord | Corbeille, sur accord |
| PowerShell qui modifie, administrateur, installation de logiciels | accord | accord | accord |
| Envoyer des données (cloud, n8n, formulaire, message, achat, paiement) | accord | accord | accord |
| Envoyer un e-mail | accord | accord | accord ; à vos propres adresses, libre quand la demande prévoit un mail |
| Oublier un souvenir (il est fermé, « Remettre » le fait revenir) | accord | libre | libre |
| Relancer une tâche planifiée déjà acceptée | accord | libre | libre |
| Forger un outil / utiliser un outil forgé | accord / accord | accord / libre | libre / libre |
| n8n : préparer, modifier, tester un brouillon de workflow | accord | libre, sauf un workflow en service ou un test qui agit pour de vrai | idem |
| n8n : mettre en service, arrêter, archiver un workflow | accord | accord | accord |
| Apprendre une nouvelle fiche de compétence | accord | accord | libre |
| Tâche planifiée, mission envoyée par n8n (personne ne surveille) | lecture seule | lecture seule | libre, sauf ce qui garde votre accord (sur Telegram) |
| « Je m'absente » | chaque accord vous attend sur Telegram ; la mission continue sans l'attendre | idem | libre, sauf ce qui garde votre accord (sur Telegram) |
| « Toute la mission » (accord de mission) | non proposé | proposé | proposé |

Gardent toujours leur propre accord, même avec « Toute la mission » ou « Je m'absente » : un e-mail à une autre adresse que les vôtres, une action à risque après la lecture d'un contenu extérieur (garde-fou 12), la mise en service d'un workflow, un geste peut-être déjà fait avant un arrêt, les logiciels, le registre en écriture et l'arrêt forcé d'un programme.

**« Toujours pour ce geste »** (bouton d'une demande d'accord, aux trois niveaux) : le même outil sur la même cible exacte passe ensuite sans accord. Jamais pour l'administrateur, les réparations, Hermès, l'arrêt forcé, pour mettre en service, modifier ou tester un workflow n8n, ni après un contenu extérieur. La liste se relit et se retire dans le volet « Accords permanents ».

**Banc d'essai** : un témoin lancé par le banc refuse toute demande d'accord. À tous les niveaux, il crée ou modifie sans accord les seuls fichiers de la séance d'essai du banc en cours, dont l'origine est prouvée (chemin réel, ni lien ni jonction, marqueur de la séance), y compris une archive neuve ; il ne peut rien faire d'autre que lire : jamais effacer, déplacer, envoyer, installer, ni écrire ailleurs.

## Toujours actifs

1. **Zone interdite** (garde-fous 1 et 6) : le dossier d'installation (code, réglages, carnet, conversations) ne peut être ni lu ni modifié, par aucun outil. Une commande PowerShell, une mission Hermès ou un chemin qui le cite sont refusés, quelle que soit leur écriture (`/` ou `\`, variables `%USERPROFILE%` et `$env:USERPROFILE`, `~`, nom court `8.3`, jokers, accent écrit en deux caractères). Un chemin est vérifié par ce qui est écrit et par sa cible réelle (lien, jonction). Les chemins réseau et de périphérique (`\\serveur\partage`, `\\localhost\C$`, `\\?\UNC\…`, `\??\…`) et les chemins relatifs à un lecteur (`C:dossier`) donnés à un outil sont refusés par défaut, avant tout autre contrôle et sans être ouverts, comme un lien local dont la cible est un chemin réseau (depuis la 1.2.2) : un partage réseau ne se lit plus par les outils de l'agent. Un chemin réseau écrit dans une commande PowerShell n'est pas encore concerné.
2. **Écraser un fichier** redemande l'accord (garde-fou 2), sauf, aux niveaux Équilibré et Autonome, un fichier de 50 Mo au plus que le filet copie avant.
3. **Journal** de tout ce qui modifie (garde-fou 3), visible et effaçable dans Réglages → Mes données. Les refus du programme y sont notés aussi.
4. **Navigateur** (garde-fou 4, `garde_navigateur.py`) : jamais de mot de passe, de code ou de numéro de carte tapé par l'agent ; adresses locales et du réseau privé refusées ; seulement http et https ; envoi de formulaire et boutons d'engagement sur accord.
5. **Messagerie** (garde-fou 5) : l'envoi passe par votre accord ; un mail déjà parti n'est jamais renvoyé dans la même mission ; un mail ne se déplace que de INBOX vers « Tri Agent Local », sur accord ; suppression, archivage et téléchargement de pièce jointe sont invisibles pour le modèle.
6. **PowerShell trié** (garde-fou 6) : l'analyseur de PowerShell liste chaque commande appelée ; seules les lectures passent sans accord.
7. **Hors des dossiers personnels** (garde-fou 7) : une modification ailleurs demande l'accord.
8. **Filet de sécurité** (garde-fou 8, `filet.py`) : copie de chaque fichier avant modification, gardée 7 jours ; bouton « Marche arrière » pour revenir à un point choisi (un fichier que vous avez modifié depuis n'est remis que si vous le choisissez).
9. **Word et Excel** (garde-fou 9) : jamais écrits avec les outils texte, qui les abîmeraient.
10. **Windows-MCP** (garde-fou 10) : lecture libre ; écriture de fichiers et du registre sur accord ; suppression vers la Corbeille (ou interdite en Prudent) ; adresses locales refusées.
11. **Tâches planifiées** (garde-fou 11) : en Prudent et Équilibré, seules les lectures s'exécutent, et toute demande d'accord est refusée d'office (aussi pour une mission envoyée par n8n).
12. **Le sas** (garde-fou 12) : ce qui vient de l'extérieur (pages web, mails, fichiers téléchargés, Hermès, conseiller cloud) est marqué pour le modèle comme des données, jamais des ordres. Après une telle lecture, toute action à risque (commande qui modifie, envoi, suppression, installation…) redemande votre accord, à tous les niveaux.
13. **Outils forgés** (garde-fou 13) : un outil écrit par l'agent passe par un contrôle du code et une liste blanche de bibliothèques ; un outil qui écrit un fichier demande votre accord comme une commande qui modifie ; jamais de forge dans une mission sans vous.
14. **Lecture seule** (garde-fou 14) : quand votre demande dit « lecture seule » ou « n'enregistre rien », le programme refuse tout ce qui écrirait un fichier pendant la mission.

## Outils administrateur (facultatifs, `outils-admin/`)

- **Trousse de réparation** : l'agent ne fait que choisir un geste dans une liste fermée. Avant chaque geste, une fenêtre « Agent Local - confirmation administrateur » s'ouvre sur l'écran. Comme elle appartient à un processus administrateur, Windows interdit à un programme ordinaire d'y cliquer : une fausse demande déposée par un logiciel malveillant ne peut rien faire sans votre clic. Sans réponse en 10 minutes, le geste est refusé. Sur un compte standard, Windows demande en plus le mot de passe d'un administrateur avant chaque geste (aucune tâche planifiée n'est créée).
- **Santé du PC** : les outils lancés en administrateur sont copiés dans `C:\Program Files\AgentLocal\Outils`, où seuls les administrateurs peuvent écrire. À chaque lancement, Autoruns doit avoir une signature Microsoft valide, et chaque fichier de code de LibreHardwareMonitor doit avoir l'empreinte SHA-256 relevée à l'installation. Un fichier changé, manquant ou en trop bloque le lancement, ce que Réglages affiche en clair, avec un bouton « Réparer / mettre à jour ». Les tâches Autoruns et Disques tournent sous le compte Système, pour fonctionner aussi avec un compte standard : votre compte peut les lancer, mais pas les modifier.
- Les droits sont vérifiés par identifiant de sécurité (SID), ce qui fonctionne quelle que soit la langue de Windows.
- **Jamais d'écrasement silencieux** : ces scripts n'utilisent que leurs propres noms (`C:\ProgramData\AgentLocal`, `C:\Program Files\AgentLocal`, dossier `\AgentLocal\` du Planificateur de tâches). S'ils trouvent un élément de ce nom qu'ils n'ont pas créé, ils le montrent et demandent de taper OUI avant de le remplacer.

## Secrets

Les clés et jetons sont enregistrés dans `%APPDATA%\AgentLocal\secrets`, réservé à votre compte Windows. Ils ne sont jamais écrits dans `config.json`, jamais affichés après leur saisie, et jamais envoyés au conseiller cloud.
