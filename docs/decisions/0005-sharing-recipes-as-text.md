# 0005: Sharing a recipe as plain text

## Decision

Each recipe page has **Share as text**. It opens the recipe as plain text in a
Markdown shape that the **Paste a recipe** box reads back exactly:

```
# Margherita Pizza
Serves 2
Source: https://example.com/pizza

## Ingredients
- For the dough:
- 2 cups flour

## Steps
1. Mix the dough and let it rise.
```

If the page is scaled ("make it for 6"), the text is scaled too.

## Why plain text, not a file format like JSON

The person you share with might not have this app. Plain text reads fine in a
message, an email or a notes app, and Markdown renders nicely where it's
supported. If they do have the app, pasting it in gives back the same recipe.
JSON would be easier for a program but unpleasant for people.

## Why every line has a prefix

The paste reader has to be forgiving, because website text is messy. It
treats any "Source: ..." line or bare web address as the source, and a line
that just says "Method" or "Ingredients" starts a new section. So the export
puts a prefix on every line that the reader removes again: `# ` before the
name, `- ` before each ingredient, `1. ` before each step. An ingredient called
"Method" or a step that's only a link can't be misread.

## How we know it works

`tests/test_share_text.py` builds 300 random recipes out of tricky pieces
(headings, "Serves 4", "Source: ...", web addresses, bullets, step numbers),
shares each one, pastes it back, and checks:

1. The copy equals the original, except that steps are **tidied** the same way
   pasting always tidies them (no indentation, at most one blank line in a
   row). See `tidy_steps`.
2. Sharing the copy gives exactly the same text again (a "fixed point").

Removing any one of the prefixes makes 48 to 250 of the 300 cases fail.

## Trade-off

Indentation inside steps isn't kept, and pasting has a 20,000-character
limit, so a very long recipe would need trimming. Both are rare for a home
recipe, and simpler than a second, stricter text format.
