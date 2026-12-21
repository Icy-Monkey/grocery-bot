-- 002: let people leave a group (/leave) without deleting them.
-- Their past trips and debts still point at them, so the row stays;
-- left_at is set when they leave and cleared if they /join again.
ALTER TABLE people ADD COLUMN left_at TEXT;
