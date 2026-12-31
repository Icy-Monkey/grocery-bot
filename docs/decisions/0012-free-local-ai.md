# 0012: A free local AI model to help read messages (v1.4)

Date: 2026-12-30 · Status: accepted

## Context

The word patterns from decision 0011 only understand phrasings someone wrote a
rule for, and sometimes they think they understood when they didn't ("a couple
avocados" became an item called "couple avocados"). Jackson wants the bot to
be free for everyone, and to work well.

## Options

| Option | Cost | Privacy | Notes |
|---|---|---|---|
| Better word-matching libraries (rapidfuzz, spaCy, Rasa) | Free | Private | Still only understand what they're written or trained for |
| Online AI with a free plan (Gemini, Groq...) | Free, with limits | Messages sent to a company; some free plans train on them | Terms and limits change |
| Claude Haiku 5.5 | About 5–10 cents per 1,000 messages | Sent to Anthropic | Needs an API key |
| **A model run by Ollama on the bot's own computer** | **Free** | **Never leaves the computer** | Needs ~2 GB of disk and some memory; ~0.6 s per message on an M4 |

## Decision

- **Ollama with `qwen2.5:3b`**, a small model that's good at filling in JSON.
  The bot already needs a computer that's on, so the model can live there too.
- **No new Python dependency.** `ai/ollama.py` talks to Ollama on
  `localhost:11434` with `urllib` from the standard library. Ollama is a
  separate app, installed once per computer (README, "Turning on the free AI").
- **Optional and safe to be missing.** If Ollama isn't running, the reader
  returns `None` and the bot uses the word patterns, as before. `CHAT_AI_MODEL=`
  (empty) turns it off.
- **The model fills in a fixed shape** (`core.chat.AI_SHAPE`: action, items,
  price, split). Ollama forces the answer into that JSON shape.
- **Its answer is checked against the message** (`core.chat.intent_from_ai`):
  every item must be words in the message, a price needs a number in it, a
  split needs "me", a name or "split" in it. In testing, the model added
  `split: everyone` on its own, which would have skipped the bot's questions;
  the check throws that away.
- **Patterns first, AI second.** The model is only asked when it could help
  (`ChatService.needs_reading`): not for "yes", answers to the bot's questions,
  greetings, the list or balances. If the patterns understood the message,
  the AI may fix details but not change the request (in testing it once read
  "we're out of eggs" as "show the list").
- **Money stays safe.** The AI only produces an intent; the same service code
  checks names and does the math, and "I paid" still asks for a yes.
- **Responsive.** The bot asks the model in a separate thread and shows
  "typing..." meanwhile, so other people's messages still get answers. (The
  database stays on the main thread: SQLite connections can't be shared.)

## Later

A bigger model, or an online one, could replace `OllamaReader` without changing
anything else: anything with `read(message) -> dict | None` works.
