# Manual test plan (version 1)

Work through this in Discord before tagging v1.0. Tick each box. If a reply
doesn't match, note the step number and what you saw.

Expected replies are copied from the automated tests, so differences mean a
real bug (or a Discord-only problem the tests can't see).

## 0. Before you start

- [ ] Mac only: double-click **Install Certificates.command** in
      `/Applications/Python 3.14/` (fixes `CERTIFICATE_VERIFY_FAILED`).
- [ ] `.env` has your real `DISCORD_TOKEN` and `ENABLE_TEST_COMMANDS=true`.
- [ ] Delete any old `grocery.db` so you start empty.
- [ ] `source venv/bin/activate && pytest` → all tests pass.
- [ ] `python3 -m bot` → prints `Logged in as ...`.
- [ ] Typing `/` in your server shows the bot's commands (wait a minute or
      restart Discord if not).

## 1. Basics

| # | Type | Expect |
|---|---|---|
| 1.1 | `/ping` | `pong` |
| 1.2 | `/help` | Quick start plus every command. **Only you** can see it |
| 1.3 | `/list` (before joining) | `The list is empty. Add something with /add milk.` |
| 1.4 | `/add item:milk` (before joining) | Private: `You're not in the group yet. Use /join first.` |

## 2. Joining

| # | Type | Expect |
|---|---|---|
| 2.1 | `/join` | `Welcome, <your name>! The group now has 1 person.` |
| 2.2 | `/join` again | Private: `You're already in the group.` |
| 2.3 | `/join-as name:Sam` | `Added pretend roommate Sam (test mode). The group now has 2 people.` |
| 2.4 | `/join-as name:sam` | Private: `Someone named sam is already in the group...` |
| 2.5 | `/join-as name:Alex` | `...The group now has 3 people.` |

## 3. The list

| # | Type | Expect |
|---|---|---|
| 3.1 | `/add item:milk price:10` | `Added milk ($10.00) #1, split among everyone.` |
| 3.2 | `/add item:chips split:me` | `Added chips #2, split among <you> only.` |
| 3.3 | `/add item:pizza split:Sam, Alex` | `... split among Sam and Alex.` |
| 3.4 | `/add item:eggs, bread` | `Added 2 items: eggs, bread. Each is split among everyone.` |
| 3.5 | `/add item:x price:cheap` | Private: `'cheap' isn't a price I understand...` |
| 3.6 | `/add item:x, y price:3` | Private: `A price only works when adding one item...` |
| 3.7 | `/add item:x split:Alx` | Private: `I don't know anyone called 'Alx'. People in the group: ...` |
| 3.8 | `/list` | 6 items with `#` numbers, prices or "no price yet", who shares each, a total and how many still need a price |
| 3.9 | `/price` and start typing in `item` | **Autocomplete** suggests items like `#2 chips (<you> only)` |
| 3.10 | `/price item:chips amount:$3.50` | `chips is now $3.50.` |
| 3.11 | `/exclude item:milk person:Alex` | `Left Alex out of milk. It's now split among <you> and Sam.` |
| 3.12 | `/split item:milk who:everyone` | `milk is now split among everyone.` |
| 3.13 | `/remove item:bread` | `Removed bread from the list.` |

## 4. Duplicate names and late joiners

| # | Type | Expect |
|---|---|---|
| 4.1 | `/add item:chips split:me` (a second chips) | Added, with a new number |
| 4.2 | `/price item:chips amount:2` | Private: `There are 2 items called chips: #2 (added by ...), #7 (added by ...). Use the number instead...` (both are yours) |
| 4.3 | `/price item:#7 amount:2` | Works |
| 4.4 | `/join-as name:Jordan` | Also says `Jordan is now part of the split for: milk, eggs...` and suggests `/exclude` |

## 5. Paying

| # | Type | Expect |
|---|---|---|
| 5.1 | `/paid` while something has no price | Private: names the unpriced items |
| 5.2 | Price everything, then `/paid by:Sam` | `Sam paid $X for N items.` plus one line per person who owes Sam, Sam's own share, hints |
| 5.3 | `/list` | Empty |
| 5.4 | `/trip` | Every item with each person's share, totals, and who owes Sam |
| 5.5 | `/undo-paid` | `Undid Sam's $X payment. N items are back on the list...` |
| 5.6 | `/list` | The items are back |
| 5.7 | `/paid by:Sam` again | Same result as 5.2 |

**Worked example check:** on an empty list, add `milk price:10` split among
exactly you, Sam and Alex (`split:me, Sam, Alex`), then `/paid by:Sam`. You
owe Sam **$3.34**, Alex owes Sam **$3.33**.

## 6. Balances

| # | Type | Expect |
|---|---|---|
| 6.1 | `/balance` | `Who owes whom` with one line per pair |
| 6.2 | `/settle person:Sam` | `Settled up: <you> paid Sam back $X.` |
| 6.3 | `/balance` | You no longer appear |
| 6.4 | `/settle person:Sam` again | Private: `You and Sam are already square. Nothing to settle.` |
| 6.5 | `/settle person:me` | Private: `You can't settle up with yourself...` |
| 6.6 | `/undo-paid` | Private: `...already settled, so it can't be undone.` |

## 7. Restart and switches

| # | Do | Expect |
|---|---|---|
| 7.1 | Stop the bot (`Ctrl+C`), start it again, `/list` and `/balance` | Everything is still there |
| 7.2 | Set `ENABLE_TEST_COMMANDS=false`, restart | `/join-as` disappears (may take a minute) |
| 7.3 | Send a command in a DM to the bot | Private: `Use this command in a server channel...` (or Discord hides the commands in DMs) |

## 8. Odd cases worth a try

- A name or item with Markdown, like `**bold**` or `_x_`, shows literally, not formatted.
- `/join-as name:@everyone` → refused (special word). Nobody gets pinged by anything.
- A very long list (25+ items) → `/list` still sends (trimmed at 2000 characters).

## 9. Version 1.1 (branch `next/v1.1` only)

| # | Do | Expect |
|---|---|---|
| 9.1 | Start the bot twice | `Backed up the database to backups/grocery-....db` each time (not on the very first start, when there's no database yet) |
| 9.2 | `/balance` while you owe someone | Ends with `You: you owe $X.` |
| 9.3 | `/history` after two `/paid`s | Two lines, newest first, each with "still owed" or "all paid back" |
| 9.4 | `/leave` while owing | Private: `You still owe or are owed money. Settle up first...` |
| 9.5 | Settle up, then `/leave` | `Sam left the group...`, and you're removed from open items |
| 9.6 | `/join` again | Welcome back, added to open "everyone" items |
| 9.7 | Restore a backup: stop the bot, copy a file from `backups/` over `grocery.db`, start | The data from that backup is back |

## 10. Version 1.2 (branch `next/v1.2` only)

| # | Do | Expect |
|---|---|---|
| 10.1 | Owe Sam $3.34, then `/payback person:Sam amount:2` | `Jackson paid Sam back $2.00. Still owed: $1.34.` |
| 10.2 | `/payback person:Sam amount:50` | Private: `You only owe Sam $1.34...` |
| 10.3 | `/payback person:Sam amount:1.34` | `...You're all square now ✅`; `/balance` no longer lists you |
| 10.4 | Buy milk at $3.99, then `/add item:milk` | Reply mentions `Last time it was $3.99` |
| 10.5 | `/price item:milk amount:last` | `milk is now $3.99.` |
| 10.6 | After a `/paid`, run `/repeat` | Last trip's items are back on the list, unpriced |
| 10.7 | `/stats` and `/stats period:all` | Totals, who paid, each share, top items |
| 10.8 | `/export` | A private message with `grocery-trips.csv`; opens in a spreadsheet |
| 10.9 | `/leave-as name:Sam` (settled up) | `Sam left the group...` |

## 11. Version 1.3 (branch `next/v1.3` only)

| # | Do | Expect |
|---|---|---|
| 11.1 | `/reminders status` | Private: `Weekly check-ins are off...` |
| 11.2 | `/reminders on`, pick today's day, the **next** hour, your timezone | `Weekly check-in is on: every ... in #channel` (a clickable channel link) |
| 11.3 | Type `new` in the `timezone` box | Suggestions like `America/New_York` |
| 11.4 | Wait until a few minutes after that hour | One `Weekly grocery check-in` post with the list (and balances if anyone owes) |
| 11.5 | Wait 10 more minutes | No second post |
| 11.6 | Stop the bot before the hour, start it again after | The post still arrives once (catch-up) |
| 11.7 | `/reminders on` with `timezone:Moon/Base` | Private: `'Moon/Base' isn't a timezone I know...` |
| 11.8 | `/reminders off`, then `/reminders off` again | `...off...`, then private `Weekly reminders are already off.` |
| 11.9 | After a `/paid`, run `/trip` and `/history` | Dates show as normal dates in your timezone (not `<t:...>` text) |
| 11.10 | `/add milk` twice | Second reply ends with `Already on the list: milk #1 ...` |
| 11.11 | In a channel where the bot's **Send Messages** is turned off, `/reminders on` | Private: `...not allowed to post in this channel on my own...`; nothing saved |
