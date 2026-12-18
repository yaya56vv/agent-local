# Changelog

French version: [CHANGELOG.fr.md](CHANGELOG.fr.md)

## 1.0.3 (December 2026)

- The optional Hermès module had not started since 1.0.0: its tool server stopped at launch on an error (`NameError: name 'tr' is not defined`), so Hermès's tools were missing from the agent. Fixed.
- Nothing else changes.

## 1.0.2 (December 2026)

**Privacy fix, recommended for everyone.**

- The optional Windows control module (Windows-MCP, off by default) started PostHog, its usage statistics and automatic error reports, because the `ANONYMIZED_TELEMETRY=false` setting was missing. Agent Local now gives this setting to every tool server it starts, so installations already in place are fixed too, without changing their configuration.
- Nothing else changes.

## 1.0.1 (November 2026)

- New icon.

## 1.0.0 (November 2026)

- First public version.
