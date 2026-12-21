# 0002: Put `config.py` at the top level

Date: 2026-12-20 · Status: accepted

## Context

Both `bot/` (needs the Discord token) and `storage/` (needs the database path)
need settings. The spec says `storage/` must never depend on `bot/`.

## Decision

Keep the config module in `config.py` at the project root, beside the three
layer folders. Every layer can import it without importing another layer.

## Consequences

`config.py` must stay small and know nothing about Discord or SQLite. It only
reads settings and hands them out.
