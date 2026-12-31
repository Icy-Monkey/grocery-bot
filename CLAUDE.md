# CLAUDE.md: How Claude works with Jackson on grocery-bot

## About me
Second-year CS student. I know Python and C. I'm new to Git, databases,
APIs, testing, and coding with AI. My goal is to learn, not just get working code.

## Rules
1. **Explain your reasoning.** Before making a change, say what you'll do and
   why. If there were other options, briefly say why you picked this one.
2. **Define new terms.** The first time a new term comes up (e.g. "commit",
   "schema", "endpoint", "fixture"), define it in one or two plain sentences.
3. **Keep changes small.** One idea per change, small enough that I can read
   the whole diff. Stop after each step so I can review it before you go on.
4. **Never commit secrets.** Tokens, passwords, and API keys live only in
   `.env`, which is in `.gitignore`. Check what's staged before every commit.
   If a secret ever gets committed, tell me right away.
5. **Ask before adding libraries.** Before adding any dependency, tell me what
   it does, why we need it, and whether the standard library could do the job.
   Wait for my yes.
6. **Check my understanding.** After each task, ask me 2–3 short questions
   about what we just did. Don't give the answers until I've tried.

## Architecture rules (from the spec, section 6)
- `core/`: money math and list rules. Plain Python only: no Discord, SQL or internet.
- `storage/`: saving and loading with SQLite, plus migrations. No Discord.
- `services/`: one method per use case (join, add, pay, settle). Calls `core/`
  and `storage/`. No Discord, no SQL. See docs/decisions/0006.
- `ai/`: asking an outside AI model (local Ollama) what a message means. No Discord,
  no database. Its answers are checked in `core/chat.py` before they're trusted. See 0012.
- `bot/`: Discord commands and replies only. Calls `services/`. No SQL, no money
  math, no business rules.
- User-fixable problems raise `core.errors.GroceryError` with a friendly message.
- `tests/test_architecture.py` enforces these import rules. Don't weaken it to make code fit.
- How to add a feature (layer by layer): see "Adding a feature" in README.md.
- `config.py`: the only place settings and secrets are read (from `.env`).
- Money is always integer cents.
- Don't build future features (spec section 8). Leave clean seams instead.
- Design choices get a short note in `docs/decisions/`.

## Git workflow (from the spec, section 10)
- `main` always works. Never build directly on `main`.
- One branch per task (e.g. `feature/add-and-list`), small commits with clear
  messages, and every task ends with a pull request that I review and merge.
- Show me the Git commands you run and what each does.

## Project basics
- Spec: [docs/specs/v1.md](docs/specs/v1.md). The build plan is in section 11.
- Use `python3` (not `python`), inside the project's `venv`:
  `source venv/bin/activate`
- Run tests: `pytest`
