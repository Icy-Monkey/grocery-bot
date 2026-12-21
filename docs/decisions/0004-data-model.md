# 0004: Data model and migrations

Date: 2026-12-20 · Status: accepted

## Context

Spec section 5 proposed six tables: groups, people, items, item_splits, trips
and debts. We discussed it before building, as the spec asks.

## Decision

Keep the six tables, with these additions:

- **`people.discord_user_id` may be empty.** Pretend roommates from `/join-as`
  have no Discord account. An empty ID is how we know someone is pretend.
- **One row per real person per group:** `UNIQUE (group_id, discord_user_id)`.
  SQLite treats empty values as all different, so many pretend people are fine.
- **"The order people joined" means the order of `people.id`.** Timestamps can
  tie when two people join in the same second. Ids never do.
- **`items.split_type`** is `everyone`, `me` or `people`, so we know which open
  items a late joiner should be added to (see decision 0005).
- **Money columns are integers in cents** with `CHECK` rules: prices, totals and
  debts must be above zero, and nobody can owe themselves.
- **Times are UTC text** like `2026-12-20T19:45:00Z`, set by the database.
- **Foreign keys are switched on for every connection.** SQLite ignores them
  unless asked, and without them an item could point at a person who doesn't exist.

## Migrations

Numbered SQL files in `storage/migrations/` (`001_initial.sql`, `002_...`).
SQLite's built-in `PRAGMA user_version` counter records the last file applied.
On startup, every file with a higher number runs in order, each inside a
transaction, so a failed migration changes nothing. No migration library: this
is about 15 lines of code, and it's easy to read.

## Consequences

To change the database later, add a new numbered file. Never edit a migration
that has already run on someone's database.
