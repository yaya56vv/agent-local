# Safeguards

**🇫🇷 Version française : [garde-fous.fr.md](garde-fous.fr.md)**

Design principle: **protection is in the code, not only in the model instruction.** Whatever the model thinks, a protected action will not be allowed. Numbers refer to comments in `noyau/agent.py`.

## Autonomy levels (`noyau/reglages.py`)

| | Cautious (default) | Balanced | Autonomous |
|---|---|---|---|
| Read files, pages, hardware | free | free | free |
| Write a file, create or modify a Word, Excel or PDF document | approval | free in the output folder, approval elsewhere | free in personal folders, approval elsewhere |
| Overwrite or send to the Recycle Bin a file the safety net has copied, new archive, downloaded public document | approval | free in the output folder | free in personal folders (except Downloads) |
| Click and type in a program (Windows-MCP) | approval | approval | free |
| Browser: navigate, read | free | free | free |
| Browser: click, fill | approval | free, except send, payment, password | free, except send, payment, password |
| Launch a program | approval | approval | free |
| Delete (other cases) | forbidden by Windows-MCP; Recycle Bin on approval | Recycle Bin, on approval | Recycle Bin, on approval |
| PowerShell that modifies, administrator, software installation | approval | approval | approval |
| Send data (cloud, n8n, form, message, purchase, payment) | approval | approval | approval |
| Send an email | approval | approval | approval; to your own addresses, free when the request calls for an email |
| Forget a memory (it is closed; "Restore" brings it back) | approval | free | free |
| Run again a scheduled task you already accepted | approval | free | free |
| Forge a tool / use a forged tool | approval / approval | approval / free | free / free |
| n8n: draft, modify, test a workflow | approval | free, except a workflow in service or a test that really acts | same |
| n8n: put in service, stop, archive a workflow | approval | approval | approval |
| Learn a new skill sheet | approval | approval | free |
| Scheduled task, mission sent by n8n (no one is watching) | read-only | read-only | free, except what keeps your approval (on Telegram) |
| "I'm stepping away" | each approval waits for you on Telegram; the mission goes on without waiting | same | free, except what keeps your approval (on Telegram) |
| "Whole mission" (mission approval) | not offered | offered | offered |

Always keep their own approval, even with "Whole mission" or "I'm stepping away": an email to an address that is not yours, a risky action after reading external content (safeguard 12), putting a workflow in service, an action that may already have been done before a stop, software, writing to the registry and force-closing a program.

**"Always for this action"** (button of an approval request, at all three levels): the same tool on the same exact target then passes without approval. Never for administrator actions, repairs, Hermes, force-closing, putting in service, modifying or testing an n8n workflow, or after external content. The list can be reviewed and removed in the "Permanent approvals" panel.

**Test bench**: a test mission started by the bench refuses every approval request. At every level, it creates or modifies without approval only the files of the current bench's test session, whose origin is proven (real path, no link or junction, session marker), including a new archive; it can do nothing else but read: it never deletes, moves, sends, installs, or writes anywhere else.

## Always active

1. **Forbidden zone** (safeguards 1 and 6): the installation folder (code, settings, notebook, conversations) cannot be read or modified by any tool. A PowerShell command, a Hermes mission or a path that mentions it is refused, however it is written (`/` or `\`, variables `%USERPROFILE%` and `$env:USERPROFILE`, `~`, 8.3 short names, wildcards, accents written as two characters). A path is checked by what is written and by its real target (link, junction). Network and device paths (`\\server\share`, `\\localhost\C$`, `\\?\UNC\…`, `\??\…`) and paths relative to a drive (`C:folder`) given to a tool are refused by default, before any other check and without being opened, as is a local link whose target is a network path (since 1.2.2): a network share can no longer be read through the agent's tools. A network path written inside a PowerShell command is not covered yet.
2. **Overwriting a file** requires approval (safeguard 2), except, at the Balanced and Autonomous levels, a file of 50 MB at most that the safety net copies first.
3. **Journal** of everything that modifies (safeguard 3), visible and deletable in Settings → My Data. The program's refusals are recorded too.
4. **Browser** (safeguard 4, `garde_navigateur.py`): no password, code or card number typed by the agent; local and private network addresses are refused; only http and https; form submission and engagement buttons on approval.
5. **Messaging** (safeguard 5): sending goes through your approval; an email already sent is never sent again in the same mission; an email can only be moved from INBOX to "Tri Agent Local", on approval; deletion, archiving and attachment download are invisible to the model.
6. **PowerShell sorted** (safeguard 6): the PowerShell parser lists every called command; only reads pass without approval.
7. **Outside personal folders** (safeguard 7): a modification elsewhere requires approval.
8. **Safety net** (safeguard 8, `filet.py`): copy of each file before modification, kept for 7 days; "Go back" button to return to a chosen point (a file you have modified since is only restored if you choose it).
9. **Word and Excel** (safeguard 9): never written with text tools, which would damage them.
10. **Windows-MCP** (safeguard 10): free reading; writing files and the registry on approval; deletion to the Recycle Bin (or forbidden in Cautious); local addresses refused.
11. **Scheduled tasks** (safeguard 11): in Cautious and Balanced, only reads run, and every approval request is refused (also for a mission sent by n8n).
12. **The airlock** (safeguard 12): what comes from outside (web pages, emails, downloaded files, Hermes, cloud advisor) is marked for the model as data, never orders. After such a read, any risky action (command that modifies, sending, deletion, installation…) asks for your approval again, at every level.
13. **Forged tools** (safeguard 13): a tool written by the agent goes through a code check and an allowlist of libraries; a tool that writes a file asks for your approval like a command that modifies; never any forging in a mission without you.
14. **Read-only** (safeguard 14): when your request says "read-only" or "don't save anything", the program refuses everything that would write a file during the mission.

## Administrator tools (optional, `outils-admin/`)

- **Repair kit**: the agent only chooses an action from a closed list. Before each action, a window "Agent Local - Administrator confirmation" opens on the screen. Since it belongs to an administrator process, Windows prevents a regular program from clicking it: a false request placed by malicious software cannot do anything without your click. Without response in 10 minutes, the action is refused. On a standard account, Windows also asks for an administrator password before each action (no scheduled task is created).
- **PC Health**: tools launched as administrator are copied to `C:\Program Files\AgentLocal\Outils`, where only administrators can write. At each launch, Autoruns must have a valid Microsoft signature, and each LibreHardwareMonitor code file must have the SHA-256 fingerprint recorded at installation. A changed, missing or extra file blocks the launch, which Settings displays clearly, with a "Repair / Update" button. The Autoruns and Disks tasks run under the System account, so they also work for a standard account: your account can run them, but not change them.
- Rights are verified by security identifier (SID), which works regardless of Windows language.
- **Never a silent overwrite**: these scripts only use their own names (`C:\ProgramData\AgentLocal`, `C:\Program Files\AgentLocal`, the `\AgentLocal\` folder of Task Scheduler). If they find an item with that name that they did not create, they show it and ask you to type YES before replacing it.

## Secrets

Keys and tokens are stored in `%APPDATA%\AgentLocal\secrets`, reserved for your Windows account. They are never written in `config.json`, never displayed after input, and never sent to the cloud advisor.