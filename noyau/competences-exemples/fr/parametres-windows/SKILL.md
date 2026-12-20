---
name: parametres-windows
description: "Ouvrir directement la bonne page des Paramètres de Windows 11 (son, écran, Wi-Fi, Bluetooth, mises à jour, applications, stockage, alimentation) d'une seule commande, sans chercher dans les menus. Aussi : réglages du son, de l'écran."
quand: "Ouvre-moi les réglages du son de Windows | Ouvre les paramètres de l'écran | Montre-moi les mises à jour de Windows | Je veux changer la résolution de l'écran | Où je règle le Bluetooth ?"
pas_pour: "lire une page web (→ recherche-internet ou aucune fiche) ; lire l'état du PC (→ bilan-sante-pc)"
---
## Quand l'utiliser
Quand l'utilisateur demande d'ouvrir un réglage de Windows, ou quand un diagnostic a besoin de lui montrer une page de réglages.

## Etapes
1. Ouvrir la page voulue avec terminal__executer_powershell : Start-Process 'ms-settings:<page>'. Pages : son = sound ; écran (luminosité, résolution, plusieurs écrans) = display ; Wi-Fi = network-wifi ; état du réseau = network-status ; Bluetooth et appareils = bluetooth ; imprimantes = printers ; Windows Update = windowsupdate ; applications installées = appsfeatures ; applications par défaut = defaultapps ; applications au démarrage = startupapps ; stockage = storagesense ; alimentation et batterie = powersleep ; notifications = notifications ; date et heure = dateandtime ; souris = mousetouchpad.
2. Un seul windows__Snapshot pour voir la page si un geste est nécessaire.
3. Dire en une ligne quelle page est ouverte.

## Pieges a eviter
- Ouvrir une page ne demande pas d'accord ; CHANGER un réglage (couper le Wi-Fi, désinstaller, changer une appli par défaut, modifier le démarrage) demande toujours l'accord de l'utilisateur avant le clic.
- Pour simplement LIRE un état, préférer un outil direct : sante__demarrage_windows pour le démarrage, sante__espace_disques pour la place, sante__temperatures pour la chaleur.
- Ne jamais toucher aux réglages de sécurité (pare-feu, Windows Defender, comptes) sans demande expresse de l'utilisateur.
- Les libellés de la page dépendent de la langue de Windows : les lire au Snapshot, jamais de mémoire.
