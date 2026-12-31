# 0011: Chatting with the bot (v1.4)

Date: 2026-12-30 · Status: accepted

## Context

Slash commands work, but they feel like filling in a form. Jackson wanted to
@mention the bot and talk to it like a roommate who does the shopping list for
you: "@bot can u add milk into the cart". It should ask what it needs to know,
say "I don't understand, are you asking me to ...?" when unsure, and always
repeat the item, its price and how it's split.

## Decision

- **Word patterns, not AI.** `core/chat.py` reads messages with regular
  expressions and a typo matcher (`difflib`, standard library). Jackson chose
  this over calling Claude: no new library, no cost, no API key, nothing sent
  to another company, and it's easy to test (136 tests of phrasings). The cost
  is that it only understands phrasings it was written for. `understand()` is
  one function that returns an intent, so an AI reader could replace it later
  without touching anything else.
- **Layers stay as they were.** `core/chat.py` turns words into an intent
  (plain Python). `services/chat.py` acts on it through `GroceryService`, the
  same code the slash commands use, so the money math and rules are shared.
  `bot/chat.py` only takes the text out of the Discord message and writes the
  reply.
- **Add first, then ask.** "add milk" puts milk on the list right away and then
  asks for the kind, the price and the split. If nobody answers, nothing is
  lost. An answer renames it ("Lactaid 2% milk"), prices it and re-splits it.
- **The bot remembers its last question per person, for 15 minutes**, in
  memory (not the database). A restart just forgets the question. A message
  that names its own item ("bananas are 1.29", "add eggs") is a new request, not
  an answer; "it's 4.99" is an answer.
- **Ask before anything hard to undo.** "I paid" creates debts, so the bot asks
  for a yes first. Unclear messages get a guess to confirm, never a silent action.
- **Mentions only.** Discord gives every bot the text of messages that mention
  it, so the privileged Message Content permission isn't needed. The bot
  ignores other bots (no reply loops) and direct messages (there's no group).

## Not now

Ordering groceries, store prices and aisles (a Kroger or similar store API)
are future work (spec section 8). The item name and price the chat collects
are what such an API would need later.

## Update (v1.5, 2026-12-30)

After trying it in Discord ("it will be for me, and do they have one
percent?" was read as a split with a person called "do they have one
percent") and three rounds of test conversations:

- **Answers are read part by part** (commas, question marks, "and do ...").
  Each part is a price, a split, "same as last time", a skip, a question, or
  the brand. Split names must look like names.
- **Questions get honest answers.** Last time's price if known; "I can't check
  stores yet" for stock, brands, sizes and other stores. The store connection
  stays future work (spec section 8).
- **The bot remembers each person's last item** (15 minutes, in memory) so
  "it" and "I meant ..." work.
- **Money still needs a yes.** "I paid" (after asking for missing prices),
  paybacks and settle-ups all confirm first.
- **Looser item lookup** in `core.items.find_item`: exact name first, then the
  name without its amount, then the name as a whole word in a longer name
  ("milk" in "Lactaid 2% milk"). Two matches still ask for the number. This
  affects the slash commands too, on purpose: the chat adds amounts and brands
  to names, and `/price milk` should still work.
