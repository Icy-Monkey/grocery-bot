# grocery-bot

A Discord bot that keeps a shared grocery list for roommates, splits costs
fairly to the cent, and tracks who owes whom.

```
/add milk price:3.99          → Added milk ($3.99) #1, split among everyone.
/add chips split:me           → Added chips #2, split among Jackson only.
/paid                         → 🧾 Jackson paid $7.49 for 2 items.
                                 • Sam owes Jackson $1.33 ...
/balance                      → 💰 Sam owes Jackson $1.33 ...
/settle Sam                   → ✅ Settled up: Sam paid Jackson back $1.33.
```

## Talk to it

You don't need slash commands: @mention the bot (or reply to one of its
messages) and say what you want in your own words.

```
@Grocery Bot can u add milk into the cart
  → Added milk #1 · no price yet · split among everyone
    • Which brand or kind of milk would you like?
    • How much is it?
    • How should we split it? (everyone, just me, me and Sam...)
Lactaid 2%, 4.99, everyone
  → Got it! Updated: Lactaid 2% milk #1 · $4.99 · split among everyone:
    Jackson $1.67, Sam $1.66, Alex $1.66
```

- Every reply repeats the item, its price, who shares it and each share.
- Say it all at once to skip the questions: `add eggs for 3.50, just for me`.
- Other things it understands: `milk is 4.99`, `the chips are for me and Sam`,
  `take the bread off`, `what's on the list?`, `who owes what?`, `I paid`
  (it asks you to confirm first, and for any missing prices), `count me in`, `help`.
- More: `add a dozen eggs`, `add eggs for 3.99 and milk for 4.50`,
  `we need stuff for tacos`, `rename milk to oat milk`, `oops I meant almond milk`,
  `make it 5`, `i venmoed sam 8 bucks`, `who's paying this time?`,
  `how much is milk usually?`. Answers can be loose: `folgers i guess, around 9 bucks`.
- It can't check stores yet (stock, prices, aisles). It says so honestly; a store
  connection is planned for later.
- If it isn't sure, it asks: "Are you asking me to add paper towels to the
  list?" Say yes or no. If it can't tell at all, it says so and shows examples.
- It understands with word patterns, plus (optionally) a **free AI model that
  runs on your own computer**, for messages like "we're out of eggs" or "sam and
  i will pay". Nothing is sent to any company and it costs nothing. Without the
  AI it still works, just a little more literally. See decisions
  [0011](docs/decisions/0011-chatting-with-the-bot.md) and
  [0012](docs/decisions/0012-free-local-ai.md).

### Turning on the free AI (optional)

The bot uses [Ollama](https://ollama.com), a free app that runs AI models on
your computer. Do this once on each computer that runs the bot:

1. Install Ollama: download it from <https://ollama.com/download> (Mac or
   Windows) and open it. It runs in the background.
2. Download the model (about 2 GB): `ollama pull qwen2.5:3b`
3. Start the bot as usual. Its log says `Chat AI is on: qwen2.5:3b via Ollama`.

Any computer from the last few years with 8 GB of memory or more is enough.
To turn the AI off, put `CHAT_AI_MODEL=` (empty) in `.env`.

### Turning on store prices (optional)

The bot can look things up at your **Fred Meyer or QFC** (or any Kroger-owned
store): price, sale price, size, aisle and whether it's in stock. It uses
Kroger's free public API. Do this once:

1. Make a free account at <https://developer.kroger.com> and register an app.
   Pick **Production**, and the **Products** and **Locations** APIs.
2. Copy the app's Client ID and Client Secret into `.env` (never into
   `.env.example`, which is shared on GitHub):
   ```
   KROGER_CLIENT_ID=...
   KROGER_CLIENT_SECRET=...
   ```
3. Restart the bot. Its log says `Store info is on: connected to Kroger`.
4. In Discord, pick your store: `/store zip:98105 chain:QFC`.

Then try `/find eggs`, or ask things like:

- `@Grocery Bot do they have oat milk?` · `where are the eggs?` · `is the coffee on sale?`
- `@Grocery Bot whats the cheapest peanut butter` (ranked by price per ounce)
- `@Grocery Bot what's cheaper, almond milk or oat milk?`

Adding an item without a price shows what your store charges (say **store
price** to use it), and `/list` estimates what the unpriced items will cost. The free
plan allows thousands of searches a day, and the bot reuses a search for 10
minutes. See [decision 0013](docs/decisions/0013-kroger-store-info.md).

With a store connected, **only things your store sells go on the list**:
`/add ps5` is refused unless Kroger has one (pick your store first).

### Filling your Kroger cart (optional)

`/cart` puts the whole list into **your own Kroger cart**. You check out and
pay in the Kroger app as usual (the bot never sees bank or card details, and
Kroger's API can't place orders). Then `/paid` tells everyone what they owe
you, and they pay you back (Zelle, Venmo, cash...).

Once, for whoever runs the bot: in your app at developer.kroger.com, turn on
the **Cart** API and add the Redirect URI `http://localhost:8000/callback`
(exactly that, or set `KROGER_REDIRECT_URI` in `.env` to match).

Once, for each shopper:

1. `/kroger link` sends you a private login link. Log in and allow Grocery Bot
   (it may only add to your cart).
2. Your browser ends on a page that won't load (`localhost:8000/callback?code=...`).
   That's expected: copy the whole address and run `/kroger finish url:<paste>`.

Then every trip: `/cart` → check out in the Kroger app → `/paid`. Items with no
price get the store price, so `/paid` can split right away; fix anything that
rang up differently with `/price` first. `/kroger unlink` makes the bot forget
your login. See [decision 0014](docs/decisions/0014-kroger-cart.md).

## Commands

| Command | What it does |
|---|---|
| `/join` | Join the group so you can be part of splits |
| `/add <items> [price] [split]` | Add items. Separate several with commas: `/add milk, eggs, bread`. `split` is `everyone` (default), `me`, or names and @mentions: `split:Sam, Alex` |
| `/price <item> <amount>` | Set or change a price: `/price milk 3.99`, or `/price milk last` for last time's price |
| `/remove <item>` | Take an item off the list |
| `/list` | Show the list, prices, and who shares each item |
| `/exclude <item> <person>` | Leave someone out of an item's split |
| `/split <item> <who>` | Change who shares an item |
| `/paid [by]` | Record that you (or `by:Sam`) bought everything on the list. Shows who owes what and starts a fresh list. Refuses if an item has no price |
| `/trip` | Show the breakdown of the last purchase |
| `/history` | Recent trips, newest first, and what's still owed for each |
| `/repeat` | Put everything from the last trip back on the list (same splits, no prices) |
| `/undo-paid` | Undo the last `/paid` (only if none of its debts were settled) |
| `/balance` | Who owes whom across all trips, netted per pair, plus your own totals |
| `/settle <person>` | Mark everything between you and someone as paid back |
| `/payback <person> <amount>` | Record that you paid someone back part of what you owe |
| `/stats [period]` | Spending this month (or all time): who paid, each person's share, top items |
| `/export` | Download every trip as a CSV spreadsheet (only you see it) |
| `/reminders on <day> <hour> [timezone]` | Post a weekly check-in in this channel: the list and who owes whom. `/reminders off` stops it, `/reminders status` shows it |
| `/store [zip] [chain] [number]` | Pick your Fred Meyer or QFC: `/store zip:98105 chain:QFC` saves the nearest and lists others; `number:2` picks the second. `/store` alone shows your store |
| `/find <item>` | Price, sale, size, aisle and stock at your store: `/find Lactaid 2% milk` (needs a Kroger app key, see above) |
| `/cart` | Put the list in your Kroger cart (you pay in the Kroger app, then `/paid`). Unpriced items get the store price |
| `/kroger link` / `finish` / `unlink` | Log in to your own Kroger account for `/cart`, or make the bot forget it (only you see these) |
| `/leave` | Leave the group (once you're settled up). `/join` brings you back |
| `/help` | Show all commands (only you see it) |
| `/join-as <name>` | Test mode only: add a pretend roommate |
| `/leave-as <name>` | Test mode only: make a pretend roommate leave |

**Good to know**

- Items with the same name are fine (your chips, my chips). Each item has a
  number like `#7`, and autocomplete suggests items as `#7 chips (Sam only)`.
  If you type a name that several items share, the bot picks yours, or asks.
- When someone joins late, they're added to every "everyone" item still on the
  list, and the bot says which, so the group can `/exclude` them if needed.
- Money is split to the exact cent. Leftover cents go first to whoever added
  the item, then in the order people joined.
- Error messages are only visible to you. Everything else is posted for the
  group to see. The bot never pings anyone.

## Try it without Discord

The playground runs the bot's real commands in your terminal, so you can try
everything before the bot is online (no token needed):

```bash
source venv/bin/activate
python3 -m tools.try_bot --fresh
```

```
Jackson> /join
Jackson> /add milk price:3.99
Jackson> :as Sam
Sam> /join
Sam> /paid
```

Type commands as in Discord. Text right after the command fills its first
option (`/add milk` = `/add item:milk`), and other options use `name:value`.
`:as <name>` switches person, `:tick <time>` posts weekly check-ins due at that
time, `:help` lists the rest. Without `--fresh` it keeps `playground.db`
between runs. Point it at a copy of the real database with `--db` to
reproduce a bug.

## Setup

You need Python 3.10 or newer and a Discord server where you can add bots.

### 1. Get the code and install

```bash
git clone https://github.com/Icy-Monkey/grocery-bot.git
cd grocery-bot
python3 -m venv venv              # a private Python environment for this project
source venv/bin/activate          # turn it on (do this in every new terminal)
pip install -r requirements.txt   # install discord.py and pytest
cp .env.example .env              # your settings file (never committed)
```

### 2. Create the Discord bot

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications)
   and click **New Application**. Name it (e.g. "Grocery Bot").
2. Open the **Bot** tab and click **Reset Token**. Copy the token into `.env`
   as `DISCORD_TOKEN=...`. Treat it like a password: anyone with it controls the bot.
3. Open **OAuth2 → URL Generator**. Tick the scopes `bot` and
   `applications.commands`. Under bot permissions, tick **Send Messages**.
4. Open the generated URL in your browser and add the bot to your server.

### 3. Run it

```bash
source venv/bin/activate
python3 -m bot
```

When it prints `Logged in as ...`, type `/` in your server to see the
commands. New or changed commands can take a minute to appear. Restarting
the Discord app makes them show up sooner. Press `Ctrl+C` to stop the bot.

Data is saved in the file named by `DATABASE_PATH` (default `grocery.db`) and
survives restarts. Delete that file to start over.

Each start also saves a copy in `backups/` (the newest 10 are kept). To restore
one, stop the bot, copy it over `grocery.db`, and start the bot again.

### Testing alone

Set `ENABLE_TEST_COMMANDS=true` in `.env` and restart the bot. That turns on
`/join-as <name>` for pretend roommates. Use `/paid by:Sam` to have a pretend
roommate pay. Set it back to `false` for real use and the command disappears.

### Troubleshooting

| Problem | Fix |
|---|---|
| `CERTIFICATE_VERIFY_FAILED` when starting the bot (Mac) | Python from python.org doesn't use the Mac's certificates. Double-click **Install Certificates.command** in `/Applications/Python 3.x/` once, then start the bot again |
| `No settings file at .env` | Run `cp .env.example .env` and fill in your token |
| `DISCORD_TOKEN is missing` / login failed | Paste the token from the Developer Portal's **Bot** tab into `.env` (reset it if unsure) |
| Commands don't show up when typing `/` | Wait a minute, or restart the Discord app. Check the bot was invited with the `applications.commands` scope |
| "You're not in the group yet" | Run `/join` first |
| The weekly check-in never arrives | The bot needs **Send Messages** in that channel (check the channel's permission settings), and must be running at that hour (or within a day after) |

## Settings (`.env`)

| Setting | Meaning | Default |
|---|---|---|
| `DISCORD_TOKEN` | Your bot's token (required, secret) | none |
| `DATABASE_PATH` | Where the SQLite database file is saved | `grocery.db` |
| `ENABLE_TEST_COMMANDS` | `true` turns on `/join-as` | `false` |
| `BACKUP_DIR` | Where a copy of the database is saved at every start | `backups` |
| `BACKUP_KEEP` | How many backups to keep (`0` turns them off) | `10` |
| `KROGER_CLIENT_ID` | Kroger app's client ID, turns on `/store` and `/find` | empty (off) |
| `KROGER_CLIENT_SECRET` | Kroger app's client secret (secret!) | empty |
| `KROGER_REDIRECT_URI` | Where Kroger's login sends shoppers for `/cart`; must match your Kroger app | `http://localhost:8000/callback` |

## How it's built

```
Discord → bot/ ──→ services/ ──→ core/     (rules and money math, plain Python)
          │                 └──→ storage/  (SQLite and migrations)
          ├──→ ai/                         (optional local AI model, via Ollama)
          └──→ stores/                     (optional store info from Kroger's API)
```

| Folder | Its one job |
|---|---|
| `bot/` | Turn Discord commands into service calls, and results into messages |
| `services/` | One method per use case: join, add items, pay, settle… |
| `core/` | Splitting, rounding, balances and list rules, with no Discord or SQL |
| `storage/` | Saving and loading. `storage/migrations/` holds numbered SQL files |
| `ai/` | Asking a local AI model what a chat message means. No Discord, no database |
| `stores/` | Asking a grocery store's API (Kroger) for stores and products. No Discord, no database |
| `config.py` | Reads `.env`, the only place settings come from |
| `tests/` | Automated tests, run with `pytest` |
| `docs/` | The [spec](docs/specs/v1.md) and [decision notes](docs/decisions/) explaining each design choice |

`tests/test_architecture.py` fails if a layer imports something it shouldn't
(for example, Discord code in `core/`), so the structure stays clean.

### Adding a feature

1. Branch: `git switch -c feature/<name>`.
2. Rules or math → `core/`, with tests. Saving data → `storage/` (a new table
   or column means a new numbered file in `storage/migrations/`; never edit an
   old one).
3. Wire it up as a method in `services/grocery.py`.
4. Add the Discord command in a file under `bot/commands/` and register it in
   `bot/commands/__init__.py`. `/help` picks it up automatically.
5. Run `pytest`, then open a pull request.

A different chat app (e.g. iMessage) would be a new folder beside `bot/` that
calls the same `services/`. A cloud database would only change `storage/`.

## Tests

```bash
source venv/bin/activate
pytest
```

Tests never touch your real database or Discord. They use temporary database
files and a fake Discord chat (`tests/conftest.py`).
