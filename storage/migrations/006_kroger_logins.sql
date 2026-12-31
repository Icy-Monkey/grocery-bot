-- 006: a person's Kroger login, so /cart can fill *their* Kroger cart.
-- The refresh token lets the bot get short-lived access tokens for that person's
-- cart (nothing else: the login only allows adding to a cart). It's a secret:
-- the database file is git-ignored, and /kroger unlink deletes the row.
CREATE TABLE kroger_logins (
    person_id      INTEGER PRIMARY KEY REFERENCES people(id),
    refresh_token  TEXT NOT NULL,
    linked_at      TEXT NOT NULL  -- when they logged in (UTC, ISO 8601)
);
