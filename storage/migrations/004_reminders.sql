-- 004: weekly reminders (/reminders). One row per group that turned them on.
CREATE TABLE reminders (
    group_id         INTEGER PRIMARY KEY REFERENCES groups(id),
    channel_id       INTEGER NOT NULL,                       -- Discord channel to post in
    weekday          INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),  -- 0 = Monday
    hour             INTEGER NOT NULL CHECK (hour BETWEEN 0 AND 23),
    timezone         TEXT    NOT NULL DEFAULT 'UTC',         -- an IANA name like America/New_York
    last_sent_at     TEXT                                    -- UTC; empty until the first post
);
