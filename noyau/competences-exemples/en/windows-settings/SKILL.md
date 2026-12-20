---
name: windows-settings
description: "Open the right page of the Windows 11 Settings directly (sound, display, Wi-Fi, Bluetooth, updates, apps, storage, power) with a single command, without searching the menus. Also: sound settings, display settings."
quand: "Open the Windows sound settings for me | Open the display settings | Show me the Windows updates | I want to change the screen resolution | Where do I set up Bluetooth?"
pas_pour: "reading a web page (→ internet-search or no skill) ; reading the state of the PC (→ pc-health-check)"
---
## When to use
When the user asks to open a Windows setting, or when a diagnosis needs to show them a settings page.

## Steps
1. Open the page with terminal__executer_powershell: Start-Process 'ms-settings:<page>'. Pages: sound = sound; display (brightness, resolution, several screens) = display; Wi-Fi = network-wifi; network status = network-status; Bluetooth and devices = bluetooth; printers = printers; Windows Update = windowsupdate; installed apps = appsfeatures; default apps = defaultapps; startup apps = startupapps; storage = storagesense; power and battery = powersleep; notifications = notifications; date and time = dateandtime; mouse = mousetouchpad.
2. A single windows__Snapshot to see the page if an action is needed.
3. Say in one line which page is open.

## Pitfalls to avoid
- Opening a page needs no agreement; CHANGING a setting (turning off Wi-Fi, uninstalling, changing a default app, changing startup) always needs the user's agreement before the click.
- To simply READ a state, prefer a direct tool: sante__demarrage_windows for startup, sante__espace_disques for space, sante__temperatures for heat.
- Never touch security settings (firewall, Windows Defender, accounts) without an express request from the user.
- The page's labels depend on the language of Windows: read them in the Snapshot, never from memory.
