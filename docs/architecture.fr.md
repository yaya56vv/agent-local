# Architecture

**English: [architecture.md](architecture.md)**

## Principe

Un seul agent (le **chef**) tourne en boucle : se souvenir → réfléchir → agir → observer. Il agit uniquement par des **outils**, presque tous fournis par des **serveurs MCP** standard (Model Context Protocol). Ajouter une capacité, c'est brancher un serveur MCP, pas écrire une voie à part. Les garde-fous sont dans le code de la boucle (`noyau/agent.py`), entre le modèle et les outils.

```
Fenêtre (frontend/, pywebview)
  → noyau/app.py (pont entre la fenêtre et le noyau ; assistant et Réglages via noyau/assistant.py)
    → noyau/agent.py : la mission (carnet, compétences, plan, garde-fous)
      → noyau/llm.py : modèle local (llama-server, 127.0.0.1)
      → noyau/pupitre_mcp.py : serveurs MCP (stdio) et classement de leurs outils (auto / demander / interdit)
    → événements → fenêtre (flux, panneau Mission, artefacts, voix)
```

## Fichiers principaux

| Fichier | Rôle |
|---|---|
| `noyau/reglages.py` | seule porte d'entrée de la configuration : marqueurs de chemins, modules activés, niveaux d'autonomie, dossier de secrets |
| `noyau/langue.py`, `langues/*.json` | tous les textes ; ajouter une langue = ajouter un fichier |
| `noyau/etiquettes.py` | les étiquettes fixes (`ERREUR : `, `REFUS : `, `EN COURS`…) que le programme relit dans ses propres messages : jamais traduites, seul le texte qui les suit l'est |
| `noyau/agent.py` | boucle de mission, outils internes (plan, artefacts, vision, bloc-notes, question), garde-fous 1 à 14 |
| `noyau/motifs.py` | les motifs qui lisent la demande ou la réponse du modèle : une table française et, à côté, une table anglaise |
| `noyau/contrat.py`, `controle.py`, `annonces.py`, `etats.py`, `juge.py` | contrôles de la mission : ce qui a été demandé, chiffres sans source, faux succès, preuve de chaque geste (✅ ⚠ ❌), relecteur indépendant |
| `noyau/apprentissage.py`, `reve.py`, `bibliotheque.py`, `exemples.py`, `exploration.py` | mémoire qui apprend : leçons de la relecture, rêve, bibliothécaire, exemples de missions réussies, exploration des dossiers |
| `noyau/competences.py`, `procedures.py`, `enchainement.py`, `reponses_directes.py` | fiches de méthode, procédures de lecture lancées par le programme, étapes obligatoires, réponses sans le modèle |
| `noyau/accords.py`, `file_missions.py`, `arriere_plan.py` | accords permanents, file des missions, la seule tâche de fond (relecture, exploration, rêve, banc) |
| `noyau/moteurs.py`, `llm_ninfer.py`, `chauffe.py` | démarrage et arrêt du moteur (llama.cpp ou ninfer), client de ninfer, surveillance de la chaleur de la carte |
| `noyau/banc.py`, `propositions.py`, `rapport.py` | banc d'essai après un changement, propositions d'amélioration, rapport du soir |
| `noyau/processus.py` | le seul lanceur de programmes des serveurs MCP |
| `noyau/llm.py` | client du modèle : flux continu, réflexion bornée, appels d'outils |
| `noyau/pupitre_mcp.py` | branche les serveurs MCP et classe leurs outils |
| `noyau/mcp_*.py` | serveurs MCP d'Agent Local (mémoire, terminal, PDF, bureautique, santé, réparation…) |
| `noyau/filet.py` | filet de sécurité (copie avant modification, annulation) et repérage de la zone interdite |
| `noyau/garde_navigateur.py` | garde-fou du navigateur |
| `noyau/assistant.py` | assistant de premier lancement et Réglages : détection, téléchargements vérifiés, composants, outils admin, mises à jour |
| `lancer_agent_local.ps1` | démarrage : modèle (n'arrête que le serveur qu'il a lancé), dictée, Docker et SearXNG, fenêtre |
| `installer.ps1` | installation minimale |
| `outils-admin/` | scripts administrateur facultatifs (santé, réparation, désinstallation) |
| `modules/dictee`, `modules/voix-xtts` | modules facultatifs, chacun dans son propre environnement Python |

## Configuration

`noyau/config.json` est écrit par l'assistant et la page Réglages (modèle : `noyau/config.example.json`, ignoré par git). Marqueurs : `{INSTALLATION}`, `{NOYAU}`, `{DONNEES}`, `{PYTHON}`, `{SECRETS}`, `{SORTIE}` et les variables Windows (`%USERPROFILE%`). Un serveur MCP qui porte `"module": "x"` n'est branché que si `modules.x` vaut `true`.

## Données

Tout est enregistré dans `noyau/donnees/` (ignoré par git, interdit à l'agent) : `memoire.db` (carnet, conversations, tâches, artefacts), `journal.jsonl`, `copies/` (filet de sécurité), profil du navigateur, réglages de SearXNG. Les compétences de l'utilisateur sont dans `noyau/competences/`, créées au premier lancement à partir de `noyau/competences-exemples/<langue>/`.

## Choix techniques

- **Modèle local servi par llama.cpp officiel** (b12193, CUDA 12.4) : aucune option propre à un fork. Le gabarit de conversation de Qwen est appliqué par le serveur ; les repères de cache (`message_delimiters`) ne sont envoyés que si `llm.reperes_messages` est activé (fork TurboQuant).
- **Ou par ninfer** (version officielle v0.27.0, RTX 3090 seulement ; réserve de ce qu'il a lu sur le disque, veille après 8 minutes sans demande) : `noyau/moteurs.py` démarre et arrête le moteur choisi (`lanceur.moteur`), `noyau/llm.py` reconnaît le moteur qui répond et passe à `noyau/llm_ninfer.py` (/v1/chat/completions en flux continu, amorce de réflexion transmise au gabarit `gabarit_ninfer_amorce.jinja`, plafond de réflexion par `thinking_budget`). Le bouton « Moteur » de la fenêtre bascule de l'un à l'autre quand les deux sont installés.
- **Mémoire de conversation ≥ 65 536 jetons** : la description des outils occupe à elle seule 15 000 à 27 000 jetons.
- **Réflexion dosée** : 1 500 jetons au début d'une demande (2 500 pour une demande difficile ou une image), puis 150 après un geste simple, 400 après un gros résultat, 1 200 après une erreur ou un refus, pour garder l'agent rapide.
- **Relecture avant de rendre** : une mission avec un plan de 3 étapes ou plus est relue une fois, chiffres comparés aux résultats bruts des outils ; la relecture garde la même consigne et la même liste d'outils que la mission, pour que le moteur reprenne ce qu'il a déjà lu.
- **Relecture de fin de mission** : après la réponse, quand le PC est calme, une seule tâche de fond relit la mission et en tire des leçons ; une nouvelle demande l'interrompt toujours.
