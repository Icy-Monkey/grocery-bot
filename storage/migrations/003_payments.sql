-- 003: partial paybacks (/payback). One row is one person paying another back
-- part of what they owe. Balances = debts minus payments. /settle marks both
-- debts and payments between two people as settled.
CREATE TABLE payments (
    id           INTEGER PRIMARY KEY,
    group_id     INTEGER NOT NULL REFERENCES groups(id),
    payer_id     INTEGER NOT NULL REFERENCES people(id),
    payee_id     INTEGER NOT NULL REFERENCES people(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    settled_at   TEXT,
    CHECK (payer_id != payee_id)
);
