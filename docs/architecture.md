# Architecture

**🇫🇷 Version française : [architecture.fr.md](architecture.fr.md)**

## Principle

One agent (the **chef**) runs in a loop: remember → reflect → act → observe. It acts only through **tools**, almost all provided by standard **MCP servers** (Model Context Protocol). Adding a capability means plugging an MCP server, not writing a separate path. The safety nets are in the loop code (`noyau/agent.py`), between the model and the tools.

```
Window (frontend/, pywebview)
  → noyau/app.py (bridge between window and kernel; setup wizard and Settings via noyau/assistant.py)
    → noyau/agent.py: the mission (notebook, skills, plan, safety nets)
      → noyau/llm.py: local model (llama-server, 127.0.0.1)
      → noyau/pupitre_mcp.py: MCP servers (stdio) and ranking of their tools (auto / ask / forbidden)
    → events → window (stream, Mission panel, artifacts, voice)
```

## Main Files

| File | Role |
|---|---|
| `noyau/reglages.py` | only entry point for configuration: path markers, enabled modules, autonomy levels, secrets folder |
| `noyau/langue.py`, `langues/*.json` | all texts; adding a language = adding a file |
| `noyau/etiquettes.py` | the fixed labels (`ERREUR : `, `REFUS : `, `EN COURS`…) the program reads back in its own messages: never translated, only the text after them is |
| `noyau/agent.py` | mission loop, internal tools (plan, artifacts, vision, notepad, question), safeguards 1 to 14 |
| `noyau/motifs.py` | the patterns that read the request or the model's answer: a French table and, beside it, an English table |
| `noyau/contrat.py`, `controle.py`, `annonces.py`, `etats.py`, `juge.py` | mission checks: what was asked, figures without a source, false successes, proof of each action (✅ ⚠ ❌), independent reviewer |
| `noyau/apprentissage.py`, `reve.py`, `bibliotheque.py`, `exemples.py`, `exploration.py` | memory that learns: review lessons, dream, librarian, examples of successful missions, folder exploration |
| `noyau/competences.py`, `procedures.py`, `enchainement.py`, `reponses_directes.py` | method skills, reading procedures launched by the program, mandatory steps, answers without the model |
| `noyau/accords.py`, `file_missions.py`, `arriere_plan.py` | permanent approvals, mission queue, the single background task (review, exploration, dream, bench) |
| `noyau/moteurs.py`, `llm_ninfer.py`, `chauffe.py` | starting and stopping the engine (llama.cpp or ninfer), ninfer client, card temperature watch |
| `noyau/banc.py`, `propositions.py`, `rapport.py` | test bench after a change, improvement proposals, evening report |
| `noyau/processus.py` | the single program launcher of the MCP servers |
| `noyau/llm.py` | model client: continuous stream, bounded reflection, tool calls |
| `noyau/pupitre_mcp.py` | connects MCP servers and ranks their tools |
| `noyau/mcp_*.py` | Agent Local MCP servers (memory, terminal, PDF, office, health, repair…) |
| `noyau/filet.py` | safety net (backup before modification, forbidden zone detection) |
| `noyau/garde_navigateur.py` | browser safety net |
| `noyau/assistant.py` | setup wizard and Settings: detection, verified downloads, components, admin tools, updates |
| `lancer_agent_local.ps1` | startup: model (doesn't stop the server it started), dictation, Docker and SearXNG, window |
| `installer.ps1` | minimal installation |
| `outils-admin/` | optional admin scripts (health, repair, uninstall) |
| `modules/dictee`, `modules/voix-xtts` | optional modules, each in its own Python environment |

## Configuration

`noyau/config.json` is written by the assistant and the Settings page (model: `noyau/config.example.json`, ignored by git). Markers: `{INSTALLATION}`, `{NOYAU}`, `{DONNEES}`, `{PYTHON}`, `{SECRETS}`, `{SORTIE}` and Windows variables (`%USERPROFILE%`). An MCP server with `"module": "x"` is only connected if `modules.x` is `true`.

## Data

Everything is stored in `noyau/donnees/` (ignored by git, forbidden to the agent): `memoire.db` (notebook, conversations, tasks, artifacts), `journal.jsonl`, `copies/` (safety net), browser profile, SearXNG settings. User skills are in `noyau/competences/`, created at first launch from `noyau/competences-exemples/<langue>/`.

## Technical Choices

- **Local model served by official llama.cpp** (b12193, CUDA 12.4): no option specific to a fork. Qwen conversation template is applied by the server; cache delimiters (`message_delimiters`) are only sent if `llm.reperes_messages` is enabled (TurboQuant fork).
- **Or by ninfer** (official v0.27.0 release, RTX 3090 only; what it has read is kept on disk, sleep after 8 minutes without a request): `noyau/moteurs.py` starts and stops the chosen engine (`lanceur.moteur`), `noyau/llm.py` recognises which engine answers and hands over to `noyau/llm_ninfer.py` (streamed /v1/chat/completions, thinking prefix passed to the `gabarit_ninfer_amorce.jinja` template, thinking cap through `thinking_budget`). The window's "Engine" button switches between them when both are installed.
- **Conversation memory ≥ 65 536 tokens**: tool descriptions alone occupy 15 000 to 27 000 tokens.
- **Sized thinking**: 1,500 tokens at the start of a request (2,500 for a hard request or an image), then 150 after a simple action, 400 after a large result, 1,200 after an error or a refusal, to keep the agent fast.
- **Review before rendering**: a mission with a plan of 3 steps or more is reviewed once, numbers compared to raw tool results; the review keeps the mission's instructions and tool list, so that the engine reuses what it has already read.
- **End-of-mission review**: after the answer, when the PC is quiet, a single background task reviews the mission and draws lessons from it; a new request always interrupts it.