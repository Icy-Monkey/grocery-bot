# Changelog

All notable changes to this project, newest first.

## [v1.7] Fill your Kroger cart (unreleased)

- **Only real store items:** with a store connected, `/add`, renames and chat
  adds are refused for things the group's store doesn't sell (`ps5`), with a
  hint to check the spelling or `/find` it.
- `/kroger link` → log in to your own Kroger account → `/kroger finish url:`
  with the address Kroger ends on. `/kroger unlink` forgets it.
- `/cart` fills the cart of whoever runs it: each item's best real match at
  the group's store, with amounts like `avocados (3)`. It lists what the store
  didn't have and gives unpriced items the store price. The shopper pays in
  the Kroger app, then `/paid` splits it as before.
- Safety: the login only allows adding to a cart (`cart.basic:write`); links
  are one-time, tied to one person and expire after 15 minutes; refresh tokens
  live only in the (git-ignored) database and are hidden from logs; a login
  Kroger has ended is forgotten. If Kroger is down, nothing is half done.
- Migration 006 (`kroger_logins`); `KROGER_REDIRECT_URI` setting.

## [v1.6] Real store info from Fred Meyer and QFC (Kroger)

- `/store zip:98105 chain:QFC` picks the group's store (nearest first, others
  listed by number). `/store` alone shows it.
- `/find <item>`: the top 3 matches at your store with price, sale price,
  size, aisle and stock. Plain products rank above flavours you didn't ask
  for ("1% milk" isn't chocolate milk).
- Chat questions like "do they have one percent?", "does qfc have oat milk?"
  and "how much is cream cheese" are answered with your store's real data.
- New `stores/` layer (standard library only) with its own architecture rule;
  migration 005 saves each group's store; `KROGER_CLIENT_ID` /
  `KROGER_CLIENT_SECRET` settings (off when empty).
- Checked against the live API: Kroger repeats the regular price as the
  "promo" price when nothing is on sale, so only a lower promo counts.
- **Price hints:** adding an item without a price ends with what your store
  charges for it (several items are looked up at once).
- **"store price":** after a hint or a store answer, saying "store price" or
  "use that price" sets it (also with a split: "store price, just me").
- **List estimate:** `/list` and "what's on the list?" add "About $36.49 more
  at QFC for 7 unpriced items". Nothing on the list changes.
- **Cheapest:** "the cheapest milk", "whats the cheapest peanut butter" or
  answering "the cheapest ones" rank by price per amount (package sizes like
  `1/2 gal`, `12 cans / 12 fl oz`, `4 sticks / 16 oz` are read; unclear ones
  get no unit price instead of a wrong one) and show it like a shelf tag:
  `7.8¢/fl oz`, `$2.12/lb`, `$0.22 each`.
- **Compare:** "what's cheaper, almond milk or oat milk?", "is 2% or whole
  milk cheaper", "coke vs pepsi".
- **More store questions:** "where are the eggs", "which aisle is the pasta
  in", "is the coffee on sale?", "any deals on chicken?", "are bananas in
  stock". Asking about another chain says which store was checked.
- **Better matches:** the store's own order instead of "cheapest first" (which
  picked 16 oz milk bottles); no flavours, deli slices, diet or decaf unless
  asked; "refried beans with salsa" isn't salsa; "BIG DEAL!" is dropped from
  names; "a dozen eggs", "2 lbs ground beef" and emoji are trimmed from searches.
- `/store` accepts zip+4 (`98105-1234`) and `fredmeyer`.
- **Robustness:** fuzzing found 9 ways odd Kroger JSON could crash the
  readers (now 0); lookups that start together share one login; an expired
  token is renewed and retried once; 23,000 random chat messages caused no
  errors. Item names now need a letter or emoji, and mentions are dropped.

## [v1.5] Chat that copes with real messages

From trying v1.4 in Discord and three rounds of test conversations.

### Changed
- Answers are read part by part: "it will be for me, and do they have one
  percent?" gives 1% milk, just for you, plus an honest "I can't check stores
  yet". Number words ("five dollars", "two fifty", "one percent"), hedges
  ("around 9 bucks"), units ("4.99 per gallon") and "idk" all work.
- Questions: "how much is it usually?" gives last time's price; store and
  size questions get "I can't check stores yet" instead of a misread.
- Adding: amounts stay in the name ("eggs (dozen)"), a price per item, "stuff
  for tacos" asks which items, "for sam and alex" splits.
- Corrections: "rename milk to oat milk", "oops I meant almond milk", and
  "it" means the item you last worked on.
- Paying: "I paid" asks for missing prices one by one; "i paid sam back" and
  "i venmoed sam $5" record paybacks (after a yes).
- Small talk, "who's paying this time?" (whoever owes the most), shorter
  "I don't understand" replies.
- Item names are found more loosely everywhere, slash commands included:
  "spinach" finds "spinach (1 bag)", "milk" finds "Lactaid 2% milk".

### Fixed
- A too-big price crashed the chat instead of getting a friendly reply.
- The AI could turn "is it cheaper at walmart" into showing balances.

## [v1.4] Talk to the bot

### Added
- @mention the bot (or reply to it) and say what you want in everyday words:
  `@Grocery Bot can u add milk into the cart`. It adds the item, asks for the
  kind, the price and the split, and reads an answer like
  `Lactaid 2%, 4.99, everyone`. Every reply repeats the item, price, who
  shares it and each person's share (decision 0011).
- Unclear messages get "Are you asking me to ...?"; `I paid` asks for a yes
  before recording debts; a price for something not on the list offers to add it.
- Optional free AI: with [Ollama](https://ollama.com) and `qwen2.5:3b` running on
  the same computer, the bot also understands looser messages ("we're out of
  eggs", "sam and i will pay"). Its answers are checked against the message
  before use. Settings `CHAT_AI_MODEL` and `CHAT_AI_URL` (decision 0012).

## [Unreleased: v1.3] (branch `next/v1.3`)

### Added
- `/reminders on|off|status`: a weekly check-in post with the shopping list
  and balances, at a chosen day, hour and timezone (migration 004).

- `python3 -m tools.try_bot`: a terminal playground that runs the real
  commands without Discord (see README, "Try it without Discord").

### Changed
- `/help` lists subcommands by full name (`/reminders on`).
- Trip dates in `/trip` and `/history` are Discord timestamps, so everyone
  sees them in their own timezone (they were UTC, often "tomorrow" in the US).
- `/add` and `/repeat` mention when an item with the same name is already on
  the list (still allowed; it just catches accidental double-adds).
- People who left are told "You left the group. Use /join to come back."

### Fixed
- `/export` said "Here are all 1 trips".

## [Unreleased: v1.2] (branch `next/v1.2`)

### Added
- `/payback <person> <amount>`: partial paybacks (migration 003). `/settle`
  clears paybacks too.
- Price memory: unpriced items show last time's price; `/price <item> last`.
- `/repeat`: put the last trip's items back on the list.
- `/stats`: spending this month or all time.
- `/export`: every trip as a CSV file.
- Test mode: `/leave-as <name>`.

## [Unreleased: v1.1] (branch `next/v1.1`)

### Added
- `/leave`: leave the group once settled up; `/join` brings you back. Uses
  migration 002 (`people.left_at`). Past trips still show your name.
- `/history`: recent trips and what's still owed for each.
- `/balance` ends with your own totals ("you owe $X and you're owed $Y").
- Automatic database backups every time the bot starts (`BACKUP_DIR`,
  `BACKUP_KEEP`).

## [Unreleased: v1.0]

Version 1 is feature-complete. It becomes v1.0 after every command has been
checked by hand in Discord (spec section 12).

### Added
- `/help`, built automatically from the registered commands, with a quick start.
- README: full setup from scratch, every command, troubleshooting, and how to
  add features.
- An architecture test that fails if a layer imports something it shouldn't.
- Balances: `/balance` nets debts per pair of people across all trips;
  `/settle` marks everything between you and someone as paid back.
- Paying: `/paid` (or `/paid by:Sam`) records a trip and who owes the payer,
  `/trip` shows its breakdown, `/undo-paid` reverses an accidental `/paid`.
  Splits are exact to the cent.
- Shopping list: `/add` (several items at once, optional price and split),
  `/remove`, `/price`, `/list`, `/exclude`, `/split`, with item and person
  autocomplete. Late joiners are added to "everyone" items and told which.
- Friendly error messages, shown only to the person who ran the command.
- SQLite database with all six tables, created by numbered migrations.
- `/join` adds you to the group. Members are saved and survive restarts.
- `/join-as <name>` adds a pretend roommate for testing alone. Only available
  when `ENABLE_TEST_COMMANDS=true` in `.env`.
- The bot connects to Discord and answers `/ping` with "pong". Start it with
  `python3 -m bot`.
- Project skeleton: `bot/`, `core/`, `storage/` and `tests/` folders, the v1
  spec, design decision notes, and a config loader that reads `.env`.
