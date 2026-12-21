# 0001: Read `.env` with our own small loader

Date: 2026-12-20 · Status: accepted

## Context

The bot token, database path and test-mode switch live in a `.env` file so they
stay out of Git. Python's standard library can't read `.env` files on its own.

## Options

- **`python-dotenv` library:** handles every edge case, but adds a dependency.
- **Our own loader (~20 lines):** reads `KEY=value` lines, skips blanks and
  `#` comments, and splits each line at the first `=`.

## Decision

Write our own loader in `config.py`. The job is small, every line is easy to
understand, and the project has one less outside package to install and trust.

## Consequences

The loader won't support fancy formats (multi-line values, variable expansion).
If we ever need those, switching to `python-dotenv` only changes `config.py`.
