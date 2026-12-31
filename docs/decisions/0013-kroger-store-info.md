# 0013: Store info from Kroger's API (v1.6)

Date: 2026-12-30 · Status: accepted

## Context

Jackson's group shops at Fred Meyer and QFC, which Kroger owns. Trying v1.5,
the bot felt "one dimensional": it couldn't answer "do they have one percent?"
because it knew nothing about stores. Spec section 8 planned `/find` in a new
`stores/` folder.

## What Kroger's public API can do

- **Locations**: stores near a zip code, with chain (FRED, QFC...) and address.
- **Products**: search a store's products, with regular and sale price, size,
  aisle and stock level.
- **Cart**: add items to a customer's Kroger cart, but only after that person
  logs in with their own Kroger account (OAuth). It **can't check out**.

The free plan only needs an app key ("client credentials"), no customer login,
for Locations and Products.

## Decisions

- **Look things up only, for now.** `/store`, `/find` and chat answers. Filling
  someone's Kroger cart needs a login flow per person and is a later version.
- **Standard library only** (`urllib`), like the Ollama code: one HTTP call
  plus JSON doesn't need a library.
- **Layers.** `stores/kroger.py` talks to the internet and returns plain
  `core/store.py` objects. `services/store.py` never imports `stores/`: it takes
  any object with `find_stores()` and `search()` (a `Protocol`), which the bot
  plugs in at startup. Tests use a fake catalog and a fake HTTP server.
- **Threads.** Kroger calls run on a helper thread so the bot keeps answering
  others. Database reads stay on the main thread, because a SQLite connection
  only works on the thread that opened it (a test caught this).
- **Off by default.** Without `KROGER_CLIENT_ID`/`KROGER_CLIENT_SECRET` the
  bot works as before and says how to turn store info on.
- **Ranking.** Kroger's own order isn't "best for this list item", so
  `best_matches` sorts by: how many of your words match, then no flavour you
  didn't ask for, then in stock, then cheapest.
- **Caching.** The token is reused until a minute before it expires; a search
  is reused for 10 minutes, to stay well under the daily limit.

## Later

- Kroger login per person and "add the list to my Kroger cart".
- Suggesting the store's price when the bot asks "how much was it?".
