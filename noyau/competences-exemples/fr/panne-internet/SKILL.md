---
name: panne-internet
description: "Diagnostiquer et réparer une coupure d'Internet (Wi-Fi ou câble, box, adresse IP, DNS, panne du fournisseur), étape par étape, avec le terminal PowerShell, sans aide extérieure. À utiliser quand l'utilisateur dit qu'Internet ne marche plus, que la connexion est coupée, que les sites ne s'ouvrent pas, que le Wi-Fi ne fonctionne pas, ou quand tes outils en ligne (recherche, Hermès, messagerie) échouent tous."
quand: "Internet ne marche plus, aide-moi | Le wifi est coupé | Les pages ne chargent plus | Je n'ai plus de connexion | La box clignote et rien ne marche"
pas_pour: "une recherche sur Internet (→ recherche-internet) ; un tableau ou un fichier (→ autre fiche ou aucune)"
---
## Quand l'utiliser
Quand l'utilisateur signale qu'Internet ne marche plus, que le Wi-Fi est coupé, que les pages ne chargent pas, ou quand la recherche web, Hermès et la messagerie échouent en même temps. Sans Internet, l'utilisateur ne peut souvent demander d'aide à personne : guide-le seul, calmement, avec des phrases simples.

## Etapes
1. Annonce ton plan avec plan_mission : vérifier la carte réseau, la box, Internet, puis les noms de sites. Les commandes du diagnostic sont des lectures.
2. La carte réseau : Get-NetAdapter | Select-Object Name, Status, LinkSpeed, InterfaceDescription, puis Get-NetConnectionProfile. Ignore les cartes virtuelles (vEthernet, Hyper-V, VirtualBox, VPN). Si la carte Wi-Fi ou Ethernet est « Disconnected » ou absente : demande à l'utilisateur de vérifier que le mode Avion est désactivé et de se reconnecter à son réseau depuis l'icône Wi-Fi en bas à droite (ou de vérifier le câble), puis recommence l'étape 2.
3. L'adresse de l'ordinateur : Get-NetIPConfiguration | Select-Object InterfaceAlias, IPv4Address, IPv4DefaultGateway, DNSServer. Adresse en 169.254.x.x ou pas de passerelle : la box n'a pas donné d'adresse ; remède : renouveler l'adresse ou redémarrer la box.
4. La box répond-elle ? Test-Connection <passerelle lue à l'étape 3> -Count 3 -Quiet (True = elle répond). Pas de réponse : le problème est entre l'ordinateur et la box, ou dans la box ; remède : redémarrer la box.
5. Internet répond-il, au-delà de la box ? Test-Connection 1.1.1.1 -Count 3 -Quiet puis Test-Connection 8.8.8.8 -Count 3 -Quiet. La box répond mais pas Internet : la panne est chez le fournisseur ou sur la ligne ; remède : redémarrer la box, puis, si rien ne change, panne du fournisseur.
6. Les noms de sites (DNS) : nslookup www.wikipedia.org, puis nslookup www.wikipedia.org 1.1.1.1. Ça marche si une ligne « Addresses » donne des adresses ; « Réponse ne faisant pas autorité » est NORMAL. Si 1.1.1.1 répond à l'étape 5 mais que nslookup échoue : vider le cache DNS ; si seul le second nslookup marche, c'est le DNS de la box : la redémarrer.
7. Tout répond : la connexion fonctionne. Le problème vient peut-être d'un seul site, du navigateur ou d'un programme : dis-le simplement.
8. Réparations (elles modifient quelque chose : explique chacune avant, l'utilisateur donne son accord) : vider le cache des noms (ipconfig /flushdns) ; renouveler l'adresse (ipconfig /release puis ipconfig /renew : la connexion se coupe quelques secondes) ; redémarrer la carte (Restart-NetAdapter -Name "<nom lu à l'étape 2>", Windows peut demander une confirmation administrateur) ; redémarrer la box, c'est l'utilisateur qui le fait : débrancher l'alimentation, attendre 30 secondes, rebrancher, patienter 3 à 5 minutes que les voyants se stabilisent. Après CHAQUE réparation, refaire le test qui échouait.
9. Si la box répond mais pas Internet, même après un redémarrage de la box : dis clairement que rien n'est à réparer sur l'ordinateur ; conseille de vérifier depuis un téléphone en données mobiles si le fournisseur signale une panne, ou d'appeler son assistance ; rappelle ce que tu sais encore faire sans Internet (fichiers, PDF, terminal, Wikipédia hors ligne, mémoire).

## Pieges a eviter
- Ne modifie jamais les réglages DNS, le registre, le pare-feu ni les réglages avancés de la carte sans demande explicite de l'utilisateur.
- Utilise toujours -Quiet avec Test-Connection : dans Windows PowerShell 5.1, sans -Quiet, les colonnes Latency et Status peuvent rester vides même quand tout marche, ce qui ferait croire à une panne.
- Ne demande jamais de réinitialiser la box (bouton reset) : cela effacerait ses réglages.
- Pas de boucle : si un test échoue deux fois de suite après une réparation, passe à l'étape suivante ou explique ce qu'il faut faire physiquement (box, câble, mode Avion).
- Sans Internet, la recherche web, Hermès et la messagerie ne marchent pas : n'insiste pas avec eux, utilise Wikipédia hors ligne si tu as besoin d'une connaissance.
- Parle simplement : dis où se situe la panne (ordinateur, box ou fournisseur) et ce qu'il faut faire, en une ou deux phrases.
