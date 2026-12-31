# 0005: Late joiners and duplicate item names

Date: 2026-12-20 · Status: accepted (built in task 4, `feature/add-and-list`)

## Late joiners

**Context:** an item split among "everyone" is added, then a new roommate joins.

**Decision:** the new person is added to every `everyone` item still on the
list (never to items from past trips). The bot announces it in the channel,
naming the items, and explains how to opt out with `/exclude <item> @person`.

**Why:** Jackson chose this. A command instead of a button was picked because
command options keep working after the bot restarts and are easy to test.
`item_splits` stays the single record of who shares each item, so `/list` and
`/paid` always agree.

## Duplicate item names

**Context:** two people may each add "chips" that only they pay for.

**Decision:** duplicates are allowed. Every item has a permanent number (its
database id), shown in `/list` as `#7 chips`. When a command names an item:

1. If exactly one item on the list has that name, use it.
2. Otherwise, if exactly one of those items was added by you, use yours.
3. Otherwise, don't guess: list the matches and ask for the number (`#7`).

**Why:** guessing wrong would charge the wrong person. Rule 2 covers the common
case (my chips vs. your chips) without making anyone type numbers.
