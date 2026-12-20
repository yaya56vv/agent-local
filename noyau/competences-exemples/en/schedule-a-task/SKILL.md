---
name: schedule-a-task
description: "Schedule a repeated or delayed task with the Agent Local scheduler (every Monday, every morning, once on a date); its answer is sent by itself to Telegram if it is connected. For any simple repeated task; n8n only if the user asks for it."
quand: "Every Monday at 8 am, send me the products of my stock sheet whose use-by date falls within 7 days | Every morning, give me the weather in my town | Remind me tomorrow at 9 am to make a phone call | Run this task now | Every Friday, remind me about the bins"
pas_pour: "creating or changing an n8n automation (→ no skill: n8n tools) ; a single search right now (→ internet-search)"
---
## When to use
When the user asks for something that must run again by itself ("every Monday", "every morning") or later ("tomorrow at 9 am"). The Agent Local scheduler does it: the task appears in the "Scheduled tasks" panel of the window. Not n8n, unless the user mentions n8n.

## Steps
1. If the task reads a file, read it once now (e.g. bureautique__lire_excel) to check that it exists and give what the task would find today.
2. Write the task's instruction as a complete, self-contained request, with the exact path of the file and what the answer must contain: it will be replayed as is, without the user. Example: "Read the spreadsheet <full path>.xlsx with bureautique__lire_excel. List the products whose use-by date falls within the next 7 days (name, quantity, use-by date). If there are none, say so in one sentence."
3. Create the task with planificateur__planifier_tache: short title; rythme "hebdomadaire" with jour (the French day name in lowercase without accent: "lundi" for Monday, "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche") and heure ("08:00"); or "quotidien" with heure; or "une_fois" with date "YYYY-MM-DD HH:MM"; or "intervalle" with toutes_les_minutes. Creating it asks for the user's agreement.
4. Check with planificateur__lister_taches that the task is there, with the right next run.
5. Answer: the title, the rhythm, the next run, and where the answer will arrive (Telegram if connected, otherwise the window). Offer to run it right away to try it (planificateur__lancer_tache with its number: it starts as soon as the current mission is over).

## Pitfalls to avoid
- Never create an n8n automation for a simple repeated task: n8n runs in Docker and does not see the files of Documents directly; the scheduler does.
- Tasks only run while Agent Local is open; a missed task is not caught up. Say so.
- During the task the user is not there: the instruction must not ask for anything that waits for their agreement (sending an email, overwriting a file), it would be refused or put on hold.
- No tool sends a Telegram message: it is the task's final answer that is sent by itself. So it must be self-sufficient.
- Never mention the Agent Local install folder in an instruction.
