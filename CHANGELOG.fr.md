# Journal des changements

English version: [CHANGELOG.md](CHANGELOG.md)

## 1.0.3 (décembre 2026)

- Le module facultatif Hermès ne démarrait plus depuis la 1.0.0 : son serveur d'outils s'arrêtait au lancement sur une erreur (`NameError: name 'tr' is not defined`), et les outils d'Hermès manquaient donc à l'agent. Corrigé.
- Rien d'autre ne change.

## 1.0.2 (décembre 2026)

**Correctif de confidentialité, conseillé à tous.**

- Le module facultatif de pilotage de Windows (Windows-MCP, coupé par défaut) démarrait PostHog, ses statistiques d'usage et ses rapports d'erreur automatiques, parce que le réglage `ANONYMIZED_TELEMETRY=false` manquait. Agent Local donne désormais ce réglage à chaque serveur d'outils qu'il lance : les installations déjà faites sont corrigées aussi, sans toucher à leur configuration.
- Rien d'autre ne change.

## 1.0.1 (novembre 2026)

- Nouvelle icône.

## 1.0.0 (novembre 2026)

- Première version publique.
