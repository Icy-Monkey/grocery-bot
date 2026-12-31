# 0007: Command design for real roommates

Date: 2026-12-20 · Status: accepted

## Naming people: text, not Discord user options

Pretend roommates from `/join-as` aren't Discord accounts, so they can't be
@mentioned, and a Discord user option holds only one person. So options that
name people (`split`, `by`, `person`) are text and accept:

- `@mentions` (matched by Discord account) and plain names (matched by name,
  any capitalization), mixed: `split:@Sam Alex`
- names separated by commas when a name contains a space: `split:Sam Lee, Alex`
- `me` for yourself; `everyone` (the default) for the whole group

`split:@Sam @Alex` means exactly Sam and Alex, as the spec writes it.
Add `me` to include yourself.

## Features added beyond the spec

Each is small and protects against a common real-life mistake:

| Feature | Why |
|---|---|
| `/undo-paid` | An accidental `/paid` would otherwise clear the list and create debts with no way back. Allowed only for the latest trip, and only while none of its debts are settled. |
| `/paid by:<person>` | Record a payment for a roommate who isn't at their computer. Also how solo testing works with pretend roommates. |
| `/split <item> <who>` | Change who shares an item: fixes mistakes and undoes `/exclude`. |
| `/add milk, eggs, bread` | Adding several items at once is the most common case. A price only works with one item. |
| Autocomplete | Item options suggest `#7 chips (Sam only)`, so duplicate names are easy to tell apart. Person options suggest group members. |
| Private errors | Error messages are shown only to the person who ran the command. Successful actions are public so the group sees changes. |
| No pings | The bot never pings anyone (`AllowedMentions.none()`), even if a name contains `@everyone`. |

## Not in version 1

`/leave` (moving out needs rules for unsettled debts), simplifying debts
across three or more people, and reminders. Each fits the layers above later.
