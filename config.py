"""Reads the app's settings from the .env file.

This is the only place in the project that knows where settings come from.
Everything else asks for a Settings object. See docs/decisions/0001 and 0002.
"""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """All settings the app needs, already checked and converted."""

    discord_token: str
    database_path: str
    enable_test_commands: bool
    backup_dir: str = "backups"
    backup_keep: int = 10  # 0 turns backups off
    chat_ai_model: str = ""  # an Ollama model for reading chat messages; "" = word patterns only
    chat_ai_url: str = "http://localhost:11434"
    kroger_client_id: str = ""  # free app key from developer.kroger.com; "" = no store features
    kroger_client_secret: str = ""
    # Where Kroger sends a shopper after they log in (for /cart). Must match the app at developer.kroger.com.
    kroger_redirect_uri: str = "http://localhost:8000/callback"


def parse_env_file(path: Path) -> dict[str, str]:
    """Read KEY=value lines from a file into a dictionary.

    Skips blank lines and lines starting with #. Splits at the first = only,
    so a value may itself contain =. Removes matching quotes around a value.
    An unquoted value may end with a comment: KEY=value  # note
    """
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text().splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}, line {line_number}: expected KEY=value, got {line!r}")
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] not in ("'", '"'):
            value = value.split(" #", 1)[0].rstrip()  # drop an inline comment
        values[key.strip()] = _strip_quotes(value)
    return values


def load_settings(env_path: Path = Path(".env")) -> Settings:
    """Load and check the settings from the .env file."""
    if not env_path.exists():
        raise FileNotFoundError(
            f"No settings file at {env_path}. Copy .env.example to .env and fill it in."
        )
    values = parse_env_file(env_path)

    token = values.get("DISCORD_TOKEN", "")
    if not token:
        raise ValueError("DISCORD_TOKEN is missing from .env. Add your bot's token.")

    return Settings(
        discord_token=token,
        database_path=values.get("DATABASE_PATH", "grocery.db"),
        enable_test_commands=_parse_bool(
            "ENABLE_TEST_COMMANDS", values.get("ENABLE_TEST_COMMANDS", "false")
        ),
        backup_dir=values.get("BACKUP_DIR", "backups"),
        backup_keep=_parse_count("BACKUP_KEEP", values.get("BACKUP_KEEP", "10")),
        chat_ai_model=values.get("CHAT_AI_MODEL", "qwen2.5:3b").strip(),
        chat_ai_url=values.get("CHAT_AI_URL", "http://localhost:11434").strip(),
        kroger_client_id=values.get("KROGER_CLIENT_ID", "").strip(),
        kroger_client_secret=values.get("KROGER_CLIENT_SECRET", "").strip(),
        kroger_redirect_uri=values.get("KROGER_REDIRECT_URI", "").strip() or "http://localhost:8000/callback",
    )


def _strip_quotes(value: str) -> str:
    """Turn "abc" or 'abc' into abc. Leave anything else unchanged."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _parse_bool(setting: str, value: str) -> bool:
    """Turn 'true'/'false' (any capitalization) into a bool. Reject anything else."""
    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    raise ValueError(f"{setting} in .env must be true or false, not {value!r}.")


def _parse_count(setting: str, value: str) -> int:
    """Turn a whole number like '10' into an int. Reject negatives and anything else."""
    if not value.isdigit():
        raise ValueError(f"{setting} in .env must be a whole number like 10, not {value!r}.")
    return int(value)
