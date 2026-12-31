-- 001: the first version of the database. See docs/decisions/0004-data-model.md.
-- Money is always whole cents (INTEGER). Times are UTC text, set automatically.

-- One group per Discord server.
CREATE TABLE groups (
    id               INTEGER PRIMARY KEY,
    discord_guild_id INTEGER NOT NULL UNIQUE,
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- One member of one group. discord_user_id is empty for pretend people (/join-as).
CREATE TABLE people (
    id              INTEGER PRIMARY KEY,
    group_id        INTEGER NOT NULL REFERENCES groups(id),
    discord_user_id INTEGER,
    display_name    TEXT    NOT NULL,
    joined_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (group_id, discord_user_id)
);

-- One /paid: somebody bought everything on the list.
CREATE TABLE trips (
    id          INTEGER PRIMARY KEY,
    group_id    INTEGER NOT NULL REFERENCES groups(id),
    paid_by     INTEGER NOT NULL REFERENCES people(id),
    total_cents INTEGER NOT NULL CHECK (total_cents > 0),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Something on the list (trip_id empty) or already bought (trip_id set).
CREATE TABLE items (
    id          INTEGER PRIMARY KEY,
    group_id    INTEGER NOT NULL REFERENCES groups(id),
    name        TEXT    NOT NULL,
    price_cents INTEGER CHECK (price_cents IS NULL OR price_cents > 0),
    split_type  TEXT    NOT NULL CHECK (split_type IN ('everyone', 'me', 'people')),
    added_by    INTEGER NOT NULL REFERENCES people(id),
    trip_id     INTEGER REFERENCES trips(id),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- One person sharing one item. Removing an item removes its splits too.
CREATE TABLE item_splits (
    item_id   INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id),
    PRIMARY KEY (item_id, person_id)
);

-- One person owing another for one trip. settled_at is empty until paid back.
CREATE TABLE debts (
    id           INTEGER PRIMARY KEY,
    trip_id      INTEGER NOT NULL REFERENCES trips(id),
    debtor_id    INTEGER NOT NULL REFERENCES people(id),
    creditor_id  INTEGER NOT NULL REFERENCES people(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    settled_at   TEXT,
    CHECK (debtor_id != creditor_id)
);
