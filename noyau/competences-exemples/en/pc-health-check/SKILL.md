---
name: pc-health-check
description: "Do a health check of the PC: sante__ and materiel__ reads (hardware, temperatures, incidents, disks, startup, devices), comparison with the latest versions (graphics driver, Windows), cloud second opinion only on request, Word report in the reports folder only if asked, and every figure checked against the raw result. Use when the user asks for a check-up, an overview, a diagnosis of their machine, or whether their driver or Windows is up to date."
quand: "Do a full health check of my PC: disks, Windows version, graphics driver | Do a quick health check of my PC: temperatures and free disk space | Do a full PC health check and save the result in Documents | How is my PC doing? | Is my computer in good health?"
pas_pour: "reading, listing or deleting an old report file (→ no skill) ; a maintenance plan (→ pc-maintenance-audit) ; only the temperatures (→ pc-temperatures) ; only the space on a disk (→ check-disk-space)"
---
## When to use
When the user asks for a health check, a diagnosis, an overview of their PC, to check their disks, Windows version, graphics drivers or uptime, or simply whether a driver or Windows is up to date.

## Steps
1. Plan the mission with plan_mission: reads of the PC's state, comparison with the latest versions, (if asked) report to write and save. Note the raw facts with noter, IN THE SAME TURN as the next action.
2. FULL CHECK: the 8 reads (hardware sheet, temperatures, serious incidents of the last 30 days, events of the last 7 days, devices in error, heavy programs, disk health, Windows startup) are DONE BY AGENT LOCAL at the start of the mission (procedure of this skill): their results are already in the conversation, do not run them again; a failed read may be retried once. sante__fiche_materiel gives the full Windows build, the version and date of each graphics card's driver and the last startup in ISO format; sante__sante_disques also gives the free space of each lettered volume. For a quick check (reads not run by Agent Local), run the useful reads yourself in ONE SINGLE turn.
3. Get the latest available versions (both searches together, in the same turn). Graphics driver: rechercher_web "latest driver <brand and model of the card> Windows 11 <month year>"; cite the source. Windows 11: the Microsoft Learn page "Windows 11 release information" (latest build column of the top version), then check whether a Patch Tuesday more recent than the page's date came out.
4. Cloud second opinion: ONLY if the user asked for it themselves (they name the cloud or the advisor). Then: cloud__demander_au_cloud with the measured facts and your analysis, compare, correct and say in the report what the second opinion changed. Otherwise do not call it (the program would refuse it); for a full check, offer it in one sentence at the end.
5. Rank the findings: an incident marked "SEEMS TO HAVE STOPPED" is "resolved or dormant"; an error the user already said they know about is not presented as new; each suggested action cites the measured figure that justifies it. Report outline: machine sheet, overall verdict, sections (temperatures, disks, incidents, recurring errors, devices, startup, updates with their sources), action plan in 3 levels (urgent / advised / optional).
6. If a report is asked for: CREATE it with bureautique__creer_word in the Reports subfolder of your output folder, with a clear name and the date (e.g. PC_health_check_yyyy-mm-dd.docx). Never announce a file as "created" without having called the creation tool in this conversation.
7. BEFORE answering: check each figure, version, date, name and conclusion AGAINST THE RAW RESULT of the tool (not the notepad): free / used / total columns read the right way, consistent units, installed version distinct from the latest available; never state a condition ("idle") that the data does not prove.
8. Final answer: overall verdict in one sentence, the 3 most important points (including the pending update if there is one), the files created with their exact paths, and a suggested action.

## Pitfalls to avoid
- Do not confuse the installed version with the latest available build: they may be equal (up to date) or different (to update).
- If the exact build number of the latest Patch Tuesday is not confirmed by the sources, do not state it: write "to be checked at the next Windows Update session".
- Do not attribute to a version (of Windows or a driver) an end-of-support date or a fix found for a neighbouring version.
- nvidia-smi may truncate the card's name; the hardware sheet may say "Failed to initialize NVML": the name and driver date read by Win32_VideoController are then authoritative.
- The small system volume with no letter (recovery, about 1 GB) is not a user disk: ignore it.
- The ProductName registry value may say "Windows 10" on build 22000 or later, which is Windows 11: the build is authoritative; mention it in a note rather than hiding the gap.
- Temperature maxima are "since startup": a high maximum under heavy load is not overheating; write "currently" and the maximum, and qualify according to context.
- The MAIN PITFALL: announcing a file as "created" without having called the creation tool (creer_word) in this conversation.
- To correct a Word report created during the mission, use bureautique__remplacer_dans_word (fichiers__edit_file refuses .docx files).
