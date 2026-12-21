# Changelog

All notable changes to this project, newest first.

## [Unreleased]

### Added
- SQLite database with all six tables, created by numbered migrations.
- `/join` adds you to the group. Members are saved and survive restarts.
- `/join-as <name>` adds a pretend roommate for testing alone. Only available
  when `ENABLE_TEST_COMMANDS=true` in `.env`.
- The bot connects to Discord and answers `/ping` with "pong". Start it with
  `python3 -m bot`.
- Project skeleton: `bot/`, `core/`, `storage/` and `tests/` folders, the v1
  spec, design decision notes, and a config loader that reads `.env`.
