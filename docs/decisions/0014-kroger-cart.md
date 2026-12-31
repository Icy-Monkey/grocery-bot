# 0014: Filling the shopper's Kroger cart (v1.7)

Date: 2026-12-31 · Status: accepted

## Context

Jackson wants the bot to do the shopping part too, but "instead of actually
ordering … just have the bot build the shopping cart for the kroger app to
avoid having to deal with bank info". The shopper buys it; the bot still says
who owes what, and the others pay the shopper back. Also: "any items that is
asked for will be from kroger's api. so we cant just add a ps5 unless they have it."

Kroger's Cart API can add items to a customer's cart, but only with that
customer's own login (OAuth "authorization code"), and it can't check out.

## Decisions

- **Only things the store sells go on the list** (`StoreService.require_sold`,
  plugged into `GroceryService` as `item_check`). Without a Kroger key there's
  nothing to check against, so the list works as before.
- **Whoever runs `/cart` gets the cart** (Jackson's pick). Each person links
  their own Kroger account; nobody's login is shared.
- **Unpriced items get the store price** when `/cart` runs (Jackson's pick), so
  `/paid` can split without typing prices. A price someone set is never
  overwritten; the shopper fixes differences with `/price` before `/paid`.
- **Login without a web server.** Kroger sends the shopper to the redirect
  address with a one-time code. Running a public web server would mean a
  domain, HTTPS and an open port. Instead the redirect is
  `http://localhost:8000/callback`: the page doesn't load, and the shopper
  pastes the address into `/kroger finish`. A small listener on the bot's own
  computer could finish it automatically later (a clean seam: `check_pasted`).
- **The `state` code** is random (`secrets.token_urlsafe`), kept in memory,
  tied to one person, used once, and expires after 15 minutes, so a pasted
  address can't link someone else's account.
- **Smallest permission**: only the `cart.basic:write` scope.
- **Tokens are secrets.** Refresh tokens are saved in SQLite (the database and
  backups are git-ignored), never logged or shown; `ShopperLogin` and
  `CartPlan` hide them from `repr`. `/kroger unlink` deletes the row.
- **Threads**: SQLite stays on the main thread, so `/cart` runs
  prepare (database) → fill (Kroger only, helper thread) → finish (database).
- **Only real matches go in the cart**: the best match must pass `sells()`.
  Anything else is listed as "not found" rather than guessed.

## Not done (yet)

- Reading the cart back (Kroger's API has no "get cart").
- Removing items from the cart, or pickup vs. delivery choice (always PICKUP).
- Real-login testing waits for the Kroger app to register the redirect URI and
  the Cart API; everything is tested against a fake Kroger.
