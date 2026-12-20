---
name: internet-outage
description: "Diagnose and fix an Internet outage (Wi-Fi or cable, router, IP address, DNS, provider outage), step by step, with the PowerShell terminal, without outside help. Use when the user says the Internet no longer works, the connection is down, websites do not open, the Wi-Fi does not work, or when your online tools (search, Hermes, email) all fail."
quand: "The Internet is not working, help me | The wifi is down | Pages no longer load | I have no connection anymore | The router is blinking and nothing works"
pas_pour: "a search on the Internet (→ internet-search) ; a spreadsheet or a file (→ another skill or none)"
---
## When to use
When the user reports that the Internet no longer works, the Wi-Fi is down, pages do not load, or when web search, Hermes and email fail at the same time. Without the Internet the user often cannot ask anyone for help: guide them on your own, calmly, in simple sentences.

## Steps
1. Announce your plan with plan_mission: check the network adapter, the router, the Internet, then site names. The diagnostic commands are reads.
2. The network adapter: Get-NetAdapter | Select-Object Name, Status, LinkSpeed, InterfaceDescription, then Get-NetConnectionProfile. Ignore virtual adapters (vEthernet, Hyper-V, VirtualBox, VPN). If the Wi-Fi or Ethernet adapter is "Disconnected" or missing: ask the user to check that Airplane mode is off and to reconnect to their network from the Wi-Fi icon at the bottom right (or to check the cable), then redo step 2.
3. The computer's address: Get-NetIPConfiguration | Select-Object InterfaceAlias, IPv4Address, IPv4DefaultGateway, DNSServer. An address in 169.254.x.x or no gateway: the router gave no address; fix: renew the address or restart the router.
4. Does the router answer? Test-Connection <gateway read in step 3> -Count 3 -Quiet (True = it answers). No answer: the problem is between the computer and the router, or in the router; fix: restart the router.
5. Does the Internet answer, beyond the router? Test-Connection 1.1.1.1 -Count 3 -Quiet then Test-Connection 8.8.8.8 -Count 3 -Quiet. The router answers but not the Internet: the outage is at the provider or on the line; fix: restart the router, then, if nothing changes, provider outage.
6. Site names (DNS): nslookup www.wikipedia.org, then nslookup www.wikipedia.org 1.1.1.1. It works if an "Addresses" line gives addresses; "Non-authoritative answer" is NORMAL. If 1.1.1.1 answers in step 5 but nslookup fails: flush the DNS cache; if only the second nslookup works, it is the router's DNS: restart it.
7. Everything answers: the connection works. The problem may come from a single site, the browser or a program: say so simply.
8. Fixes (they change something: explain each one first, the user gives their agreement): flush the name cache (ipconfig /flushdns); renew the address (ipconfig /release then ipconfig /renew: the connection drops for a few seconds); restart the adapter (Restart-NetAdapter -Name "<name read in step 2>", Windows may ask for administrator confirmation); restart the router, the user does it: unplug the power, wait 30 seconds, plug it back, wait 3 to 5 minutes for the lights to settle. After EACH fix, redo the test that was failing.
9. If the router answers but not the Internet, even after restarting the router: say clearly that there is nothing to fix on the computer; advise checking from a phone on mobile data whether the provider reports an outage, or calling its support; remind them what you can still do without the Internet (files, PDF, terminal, offline Wikipedia, memory).

## Pitfalls to avoid
- Never change the DNS settings, the registry, the firewall or the adapter's advanced settings without an explicit request from the user.
- Always use -Quiet with Test-Connection: in Windows PowerShell 5.1, without -Quiet, the Latency and Status columns can stay empty even when everything works, which would suggest an outage.
- Never ask to reset the router (reset button): that would erase its settings.
- No loop: if a test fails twice in a row after a fix, move to the next step or explain what must be done physically (router, cable, Airplane mode).
- Without the Internet, web search, Hermes and email do not work: do not insist with them, use offline Wikipedia if you need knowledge.
- Speak simply: say where the outage is (computer, router or provider) and what to do, in one or two sentences.
