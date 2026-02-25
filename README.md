# Email-Native AI Task Coordination (Local LLM)

This repo implements the email-native coordination system described in the project overview. It treats email as the event log, uses a local LLM for bounded transformations, and emits snapshot emails to persist current state without a database.

## Quick Start

1. Create `.env` from `config/example.env` and fill values.
2. Run webhook server (for Microsoft Graph subscriptions):

```bash
coord-webhook
```

3. Run worker to process queued messages:

```bash
coord-worker
```

## Structure

- `src/coordination` core implementation
- `config/` templates and vocab
- `data/` local caches (seen IDs, webhook queue)

## Notes

- The worker is conservative by default; it will not advance tasks without explicit evidence.
- If no LLM endpoint is configured, heuristic fallbacks are used.

