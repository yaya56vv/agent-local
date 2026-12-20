---
name: pc-temperatures
description: "Give the current temperatures of the PC (processor, graphics cards, memory, disks), read by sante__temperatures, to use when the user asks for their PC's temperatures right now."
quand: "What are the temperatures of my PC? | Temperatures? | What is the current temperature of the computer?"
pas_pour: "a health check (→ pc-health-check) ; a maintenance plan (→ pc-maintenance-audit)"
---
## When to use
When the user simply asks for the PC's temperatures now. A simple request is served by the program itself (direct answer); a request with another question goes through you.

## Steps
1. Read the temperatures with sante__temperatures (no argument).
2. Give the processor, each graphics card, the memory and the disks, then what should be reported.

## Pitfalls to avoid
- Never make up a value missing from the reading: say it was not read.
- Maxima are "since startup": a high maximum under load is not overheating on its own.
