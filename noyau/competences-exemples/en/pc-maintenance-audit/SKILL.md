---
name: pc-maintenance-audit
description: "Full maintenance audit of the PC, READ ONLY: temperatures, incidents of the last 7 days, heavy programs, startup, devices in error, disks, pending updates, graphics driver compared with the latest version; produces a Word report with a ranked action plan (urgent / advised / optional, each action justified by a measured figure) and the list of updates, in the reports folder. Use when the user asks for a maintenance audit, a full service or a wider check-up with an action plan."
quand: "Do a full maintenance audit of my PC | I want an action plan to maintain my computer | My computer is slow, what should I maintain? | Suggest a maintenance plan for my PC, without changing anything"
pas_pour: "a simple health check (→ pc-health-check) ; a single temperature or a single disk (→ pc-temperatures, check-disk-space)"
---
## When to use
When the user asks for a maintenance audit, a full service of their PC, or a wider check-up (temperatures, incidents, startup, devices, disks, updates) with an action plan ranked by priority.

## Steps
1. Plan with plan_mission (reads, comparisons, analysis, two files, summary).
2. In ONE SINGLE turn, run all the reads together: sante__temperatures, sante__incidents_graves (jours=7), sante__evenements_recents (heures=168), sante__processus_gourmands, sante__demarrage_windows, materiel__peripheriques_en_erreur, sante__fiche_materiel, sante__sante_disques, and the read-only PowerShell command "winget upgrade --accept-source-agreements --disable-interactivity" (without --list, that option does not exist).
3. In the same turn as the first analysis: rechercher_web the latest version of the driver of the graphics card read in the hardware sheet (the snippet often gives the version and its date; cite the source) and the Microsoft Learn page "Windows 11 release information" for the latest build.
4. Cloud second opinion: ONLY if the user asked for it themselves (they name the cloud or the advisor). Then: cloud__demander_au_cloud with the measured facts and your analysis, compare, correct and say what the second opinion changed. Otherwise do not call it (the program would refuse it); for an important audit, offer it in one sentence at the end.
5. Rank the findings: an incident marked "SEEMS TO HAVE STOPPED" is "resolved or dormant", never presented as ongoing; an error the user already said they know about is not presented as new; each action of the plan cites the measured figure that justifies it.
6. CREATE both files BEFORE announcing them: the report with bureautique__creer_word (findings, then urgent / advised / optional plan) and the list of updates with bureautique__creer_excel, in the Reports subfolder of your output folder.
7. Final answer: the 3 most important points, any doubt about a result (say it honestly) and the files created with their exact paths.

## Pitfalls to avoid
- Never announce a file as "created" without having called the creation tool (creer_word, creer_excel) in this conversation: creating the folder does not create the file.
- "winget upgrade --list" does not exist (error "argument name not recognized"): use "winget upgrade --accept-source-agreements --disable-interactivity".
- Do not state the exact build of a Patch Tuesday if the page only gives its update date: write "to be checked at the next Windows Update session".
- Temperature maxima are "since startup", with no known time or load: present them as points to watch, not as a failure diagnosis.
- A processor throttling is not necessarily heat (power limit, manufacturer power mode): say it as a doubt.
- Read-only audit: no installation, no move, no change; the only exception is creating the report files asked for.
