# 0002: Save ingredient lines exactly as typed

Date: 2026-12-20 · Status: accepted

**Context:** an ingredient line ("2 (14 oz) cans tomatoes, drained") could be
saved as parsed columns (amount, unit, name, note) or as the original text.

**Decision:** save the text (`recipe_ingredients.line`) and parse it again
whenever it's needed (`core/ingredients.py`).

- The recipe always shows what the person wrote, word for word.
- When the parser gets smarter (roadmap task 7), every saved recipe benefits
  without a data migration.
- Parsing a few hundred lines takes milliseconds.

**Trade-off:** SQL can't easily ask "which recipes use more than 1 cup of
flour?". Nothing needs that yet; if it does, a migration can add parsed
columns later.

The recipe form checks each line on save (an amount but no ingredient, or a
division by zero, is refused with a message).
