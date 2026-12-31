# Pull request drafts

Ready-to-paste descriptions for the four pull requests, in merge order. Each
branch starts where the previous one ends, so open and merge them one at a
time: after merging one, the next pull request's diff shrinks to just its
own changes.

How to open one on GitHub: go to the repository, click **Pull requests →
New pull request**, choose the **base** and **compare** branches below, then
paste the title and description.

---

## 1. Version 1 · base `main` ← compare `fix/v1-review`

**Title:** Version 1: shared grocery list, splitting, and balances

**Description:**

```markdown
Everything in spec section 11 (tasks 1–8), plus fixes from reviewing it.

## What the bot does
- `/join`, `/add` (several items, prices, `split:me`/names), `/price`, `/remove`, `/list`
- `/exclude` and `/split` to change who shares an item
- `/paid [by]`: splits to the exact cent, records who owes whom, starts a fresh list
- `/trip`, `/undo-paid`, `/balance` (netted per pair), `/settle`
- `/help`, generated from the registered commands
- Late joiners are added to "everyone" items and the bot says so; duplicate item names are allowed (#numbers tell them apart)

## How it's built
- Layers: `bot/` → `services/` → `core/` + `storage/`, enforced by `tests/test_architecture.py`
- SQLite with numbered migrations; money is always integer cents
- Design notes: `docs/decisions/0001`–`0007`

## Fixes from the review
- Price parsing no longer turns `4 29` into $429 or `1,23` into $123
- Pretend names can't clash with command syntax (`@everyone`, commas, `#`, `<`)
- `.env` allows inline comments, and errors name the setting

## Checks
- [ ] `pytest` passes (also runs on GitHub for every push)
- [ ] Manual test plan sections 0–8 (`docs/testing/manual-test-plan.md`) in a real server
- [ ] After merging: tag `v1.0`

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## 2. Version 1.1 · base `main` ← compare `next/v1.1` (after #1 is merged)

**Title:** v1.1: leaving the group, trip history, backups, personal totals

**Description:**

```markdown
## Added
- `/leave` (once settled up); `/join` brings you back. Migration 002 (`people.left_at`); past trips keep your name
- `/history`: recent trips and what's still owed for each
- `/balance` shows your own totals
- A database backup at every start (`BACKUP_DIR`, `BACKUP_KEEP`)

Design notes: `docs/decisions/0008`.

## Checks
- [ ] `pytest` passes
- [ ] Manual test plan section 9

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## 3. Version 1.2 · base `main` ← compare `next/v1.2` (after #2 is merged)

**Title:** v1.2: paybacks, price memory, /repeat, /stats, /export

**Description:**

```markdown
## Added
- `/payback <person> <amount>`: partial paybacks (migration 003). Overpaying is refused; the exact amount settles
- Price memory: unpriced items show last time's price; `/price milk last` reuses it
- `/repeat`: the last trip's items back on the list
- `/stats` (this month or all time) and `/export` (CSV, private)
- Test mode `/leave-as`
- A randomized simulation test: random months of actions, checked against an independent ledger after every step

Design notes: `docs/decisions/0009`.

## Checks
- [ ] `pytest` passes
- [ ] Manual test plan section 10

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## 4. Version 1.3 · base `main` ← compare `next/v1.3` (after #3 is merged)

**Title:** v1.3: weekly check-in reminders, terminal playground, polish

**Description:**

```markdown
## Added
- `/reminders on|off|status`: a weekly post with the list and who owes whom, at a chosen day, hour and timezone (migration 004)
  - Correct across daylight saving; catches up within 24 hours if the bot was off; never posts twice
  - Checks the bot may post in the channel before turning on
- `python3 -m tools.try_bot`: try the real commands in a terminal, no Discord needed

## Changed
- Trip dates are Discord timestamps (each reader's own timezone)
- `/add` and `/repeat` mention items already on the list
- People who left are told how to come back
- `/help` lists subcommands (`/reminders on`)

## Fixed
- `/export` said "all 1 trips"

Design notes: `docs/decisions/0010`.

## Checks
- [ ] `pytest` passes
- [ ] Manual test plan section 11 (11.4 needs waiting until the chosen hour)

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```
