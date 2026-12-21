# grocery-bot

A Discord bot that keeps a shared grocery list for roommates, splits costs
fairly to the cent, and tracks who owes whom.

**Status:** early development (version 1 in progress). See the
[spec](docs/specs/v1.md) for what's planned.

## Project layout

| Folder / file | What it's for |
|---|---|
| `bot/` | Discord commands and replies |
| `core/` | Money math and list rules (plain Python) |
| `storage/` | Saving and loading data with SQLite |
| `tests/` | Automated tests, run with `pytest` |
| `config.py` | Reads settings from `.env` |
| `docs/` | The spec and notes on design decisions |

## Setup

You need Python 3.10 or newer.

```bash
# 1. Make a private Python environment for this project and turn it on
python3 -m venv venv
source venv/bin/activate

# 2. Install the libraries
pip install -r requirements.txt

# 3. Create your settings file, then fill in real values
cp .env.example .env

# 4. Run the tests
pytest
```

## Create the Discord bot (one time)

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications)
   and click **New Application**. Name it (e.g. "Grocery Bot").
2. Open the **Bot** tab and click **Reset Token**. Copy the token into `.env`
   as `DISCORD_TOKEN=...`. Treat it like a password: anyone with it controls the bot.
3. Open **OAuth2 → URL Generator**. Tick the scopes `bot` and
   `applications.commands`, then under bot permissions tick **Send Messages**.
4. Open the generated URL in your browser and add the bot to your server.

## Run the bot

```bash
source venv/bin/activate
python3 -m bot
```

When it prints `Logged in as ...`, type `/ping` in your server. The bot replies
`pong`. Press `Ctrl+C` to stop it. New or changed commands can take a minute
to appear in Discord, and restarting the Discord app makes them show up sooner.

Data is saved in the file named by `DATABASE_PATH` (default `grocery.db`).
Delete that file to start over with an empty group.

### Testing alone

Set `ENABLE_TEST_COMMANDS=true` in `.env` and restart the bot. That turns on
`/join-as <name>`, which adds pretend roommates so you can try splits with one
Discord account. Set it back to `false` for real use.
