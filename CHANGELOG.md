# Changelog

French version: [CHANGELOG.fr.md](CHANGELOG.fr.md)

## 1.2.3 (December 2026)

- A text such as "A: meeting on Tuesday" or "Q: why?" was taken for a path and refused, even in a note, a plan or an artifact; it is no longer refused. Real paths (`c:temp`, `C:folder\…`, `\\server\…`, `C: \..\…`) are still refused. Nothing else changes.

## 1.2.2 (December 2026)

Security fixes only.

- A **link or junction** pointing into the forbidden zone (the installation folder) no longer gets through: a path given to a tool, or to the agent's "eyes", is checked by the path as written and by its real target. A search started from a junction above the zone skips the zone, as a normal search already did.
- The other ways of writing the same path are recognized: `\\?\C:\…`, `\\.\C:\…`, a path from the root of the drive (`\Users\…`, `/Users/…`), mixed slashes.
- A PowerShell command that reaches the zone through **wildcards** (`…\Agent*\*.json`) or with an accent written as two characters is refused, like a command that names the zone.
- **Network and device paths given to the agent's tools are refused by default**: `\\server\share\…`, this PC's own shares under any name (`\\localhost\C$\…`), `\\?\UNC\…`, `\??\…`, `GLOBALROOT`, `Volume{…}`, and a path relative to a drive (`C:folder`). Such a path is refused before any other check and is never opened: opening a network path chosen by a web page or an e-mail could send your Windows sign-in fingerprint to another machine. A local link whose target is a network path is refused too (it is followed once to find its target). **Known limit: the agent can no longer read a network share or a NAS through its tools.** A network path written inside a PowerShell command is not covered by this refusal yet.
- Nothing else changes.

## 1.2.1 (December 2026)

- When one of the agent's searches had been refused by a safeguard, any other successful search was enough to let through an answer such as "nothing across your whole profile", even if it was about another file or only a subfolder. Now only a search for the same name, in the same folder or a wider one, can back that statement; otherwise the sentence is replaced by the note about the refusal.
- A search made through Windows-MCP ("search" mode) now counts as a search: it is no longer wrongly flagged.
- Nothing else changes.

## 1.2.0 (December 2026)

This version also contains the ninfer engine prepared for a 1.1.0 that was never published.

**Engine and model**
- With an RTX 3090, the **ninfer** engine is offered automatically: the same Qwen3.8-27B model answers about 2.5x faster than with llama.cpp. It is the project's official v0.27.0 release, checked by fingerprint; the wizard checks the NVIDIA driver (572.61 or newer) and the Microsoft Visual C++ 2022 runtime. The "Engine" button switches between the two.
- What ninfer has already read is kept on disk to resume faster (folder and size in Settings → Model → Expert options); after 8 minutes without a request, ninfer gives the card's memory back.
- The model card's temperature is watched: shorter thinking at 94 °C, pause at 100 °C, resume at 90 °C.
- Thinking sized to each step: long at the start and after an error, short after a simple action.

**A memory that learns**
- After the answer, when the PC is quiet, the agent reviews the mission and draws lessons from it, shown in the "What I have learned" pane (Remove / Restore).
- Exploration of your folders, a dream that tidies the notebook, a librarian that flags useless or outdated memories (nothing is removed without you), examples of successful missions.
- 21 method skills included, in English and French (health check, PC map, letter or CV, mail sorting…). Three answer without the model, in a second: temperatures, disk space, open programs.
- Forged tools: the agent can write a small calculation or transformation tool and reuse it (code checked, allow-list of libraries).

**Checked answers**
- What you asked for is recorded at the start and checked at the end: expected file, bans such as "without sending".
- After an action, the program looks for the proof itself (document read back, mail found in Sent, window closed…); the answer ends with ✅ Proven, ⚠ To be confirmed or ❌ Failed.
- A success announced without the action, a broken promise or a figure without a source is caught by the program, corrected once, otherwise flagged in the answer.
- An independent reviewer rereads the missions that produce a file or a mail; the cloud advisor checks the answer when you say the mission is important.

**Your approvals**
- "Always" (for the same action), "Whole mission" and "I'm stepping away", depending on the autonomy level; "Permanent approvals" pane.
- Undo back to a chosen point of the day; mission queue; message during a mission to guide it.
- Three more safeguards: the airlock (12), forged tools (13), read-only (14). See [docs/garde-fous.md](docs/garde-fous.md).

**Other**
- PDF: conversion to PDF by LibreOffice (or Stirling-PDF if installed on this PC), scanned pages read by Stirling-PDF's text recognition; a PDF page is looked at with pypdfium2.
- Test bench after a change, and improvement proposals (Settings → Autonomy, unchecked by default).
- Evening report: what failed during the day, sorted by symptom.
- Everything in English: window, messages, the model's instructions, and the program's own readings (refusals, failures, checks) in both languages.
- "My data" also erases everything the agent has learned.
- An existing installation keeps its rules and its engine.
- When you change the language, the example skills of the new language that you do not have yet are added; yours are not touched, and a skill you moved to the bin does not come back.

**What was tried, and what was not**
- Tried for real on 20/12/2026, on a fresh installation (new folder, new Python environment, ninfer v0.27.0 downloaded by the setup assistant), RTX 3090: 17 missions in French and English (direct answers, Word letter, Excel table, search with sources, health check, refusal of a forbidden zone), the test bench (6 out of 6), the mission queue; median writing speed of 139 tokens/s during missions.
- Hermes, Telegram, voice and dictation: they load without error without being configured, and the agent starts with each of them turned on, then with all four together, in French and in English. A missing Hermes says so; a voice message received on Telegram without dictation installed gets "I failed to transcribe this voice message".
- **Not tried for real for this version**: a real mission given to Hermes (Hermes was not installed), a real Telegram bot, reading aloud, Whisper dictation, email (Gmail, Yahoo), n8n, the browser, Windows-MCP, the cloud advisor, offline Wikipedia, repairs, the llama.cpp engine, a blank Windows account (the fresh installation was made on a PC that was already set up), a graphics card other than the RTX 3090.

**Known limitations**
- After a language change, the voice stays the one of the first language chosen: run the first-launch assistant again to pick one in the new language.

## 1.0.3 (December 2026)

- The optional Hermès module had not started since 1.0.0: its tool server stopped at launch on an error (`NameError: name 'tr' is not defined`), so Hermès's tools were missing from the agent. Fixed.
- Nothing else changes.

## 1.0.2 (December 2026)

**Privacy fix, recommended for everyone.**

- The optional Windows control module (Windows-MCP, off by default) started PostHog, its usage statistics and automatic error reports, because the `ANONYMIZED_TELEMETRY=false` setting was missing. Agent Local now gives this setting to every tool server it starts, so installations already in place are fixed too, without changing their configuration.
- Nothing else changes.

## 1.0.1 (November 2026)

- New icon.

## 1.0.0 (November 2026)

- First public version.
