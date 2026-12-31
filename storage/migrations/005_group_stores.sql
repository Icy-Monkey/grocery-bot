-- 005: the grocery store each group shops at (for /find and store prices in chat).
CREATE TABLE group_stores (
    group_id     INTEGER PRIMARY KEY REFERENCES groups(id),
    location_id  TEXT NOT NULL,   -- Kroger's id for the store, like "70100023"
    chain        TEXT NOT NULL,   -- "FRED MEYER", "QFC", ...
    name         TEXT NOT NULL,   -- "Fred Meyer - Ballard"
    address      TEXT NOT NULL
);
