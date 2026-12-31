# 0003: List libraries in `requirements.txt`

Date: 2026-12-20 · Status: accepted

## Context

The project needs a file listing its outside libraries so anyone can rebuild
the environment with one command.

## Options

- **`requirements.txt`:** plain text, one pinned library per line.
- **`pyproject.toml`:** the newer, more powerful format, mostly useful when
  publishing a package for others to install.

## Decision

Use `requirements.txt`. It's the simplest format to learn, and this project is
an app we run, not a package we publish.

## Consequences

Install with `pip install -r requirements.txt`. Moving to `pyproject.toml`
later is easy if the project ever needs it.
