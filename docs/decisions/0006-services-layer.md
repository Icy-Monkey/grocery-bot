# 0006: Add a `services/` layer for use cases

Date: 2026-12-20 · Status: accepted

## Context

The spec's layers are `bot/ → core/` and `bot/ → storage/`. A command like
`/paid` needs both: load the list (storage), check prices and compute the
split (core), then save the trip (storage). If that sequence lived in `bot/`,
a future iMessage adapter would have to copy it, and the copies would drift.

## Decision

Add `services/`, between the chat adapters and the other layers:

```
Discord → bot/ ──→ services/ ──→ core/     (rules and money math)
                            └──→ storage/  (saving and loading)
```

| Layer | Job | Never |
|---|---|---|
| `bot/` | Turn Discord input into service calls; turn results into messages | SQL, money math, business rules |
| `services/` | One method per use case (join, add items, record payment, settle…) | Discord, SQL, money math |
| `core/` | Rules and money math on plain data | Discord, SQL, storage |
| `storage/` | Saving and loading | Discord, rules |

Problems the user can fix are raised as `core.errors.GroceryError` with a
friendly message. `bot/` shows that message privately to the person who ran
the command. Any other error is logged and gets a generic apology.

## Consequences

- A new chat app means a new folder beside `bot/` that calls the same service.
- Services return plain result objects (items, trips, balances plus people's
  names), so formatting replies needs no extra lookups or math.
