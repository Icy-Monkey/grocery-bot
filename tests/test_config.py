"""Tests for config.py. Each test writes its own small .env into a temporary folder."""

import pytest

from config import load_settings, parse_env_file


def test_parse_skips_comments_and_splits_at_first_equals(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment\n"
        "\n"
        "DISCORD_TOKEN=abc=def==\n"
        'DATABASE_PATH="my file.db"\n'
    )

    assert parse_env_file(env_file) == {
        "DISCORD_TOKEN": "abc=def==",
        "DATABASE_PATH": "my file.db",
    }


def test_load_settings_uses_defaults_for_optional_values(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=abc\n")

    settings = load_settings(env_file)

    assert settings.discord_token == "abc"
    assert settings.database_path == "grocery.db"
    assert settings.enable_test_commands is False
    assert settings.backup_dir == "backups"
    assert settings.backup_keep == 10


def test_load_settings_rejects_missing_token(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DATABASE_PATH=grocery.db\n")

    with pytest.raises(ValueError, match="DISCORD_TOKEN"):
        load_settings(env_file)


def test_inline_comments_are_ignored_but_hashes_in_values_are_kept(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DISCORD_TOKEN=abc#def  # my token\n"
        "ENABLE_TEST_COMMANDS=true  # for testing alone\n"
        'DATABASE_PATH="data # 1.db"\n'
    )

    settings = load_settings(env_file)

    assert settings.discord_token == "abc#def"  # no space before #: part of the value
    assert settings.enable_test_commands is True
    assert settings.database_path == "data # 1.db"  # quoted: kept as written


def test_bad_switch_value_names_the_setting(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=abc\nENABLE_TEST_COMMANDS=yes\n")

    with pytest.raises(ValueError, match="ENABLE_TEST_COMMANDS in .env must be true or false"):
        load_settings(env_file)


def test_backup_settings(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=abc\nBACKUP_DIR=old-copies\nBACKUP_KEEP=0\n")

    settings = load_settings(env_file)

    assert (settings.backup_dir, settings.backup_keep) == ("old-copies", 0)


def test_bad_backup_count_names_the_setting(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=abc\nBACKUP_KEEP=-1\n")

    with pytest.raises(ValueError, match="BACKUP_KEEP in .env must be a whole number"):
        load_settings(env_file)


def test_chat_ai_settings(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=abc\n")
    assert load_settings(env_file).chat_ai_model == "qwen2.5:3b"  # on by default
    env_file.write_text("DISCORD_TOKEN=abc\nCHAT_AI_MODEL=\nCHAT_AI_URL=http://otherbox:11434\n")
    settings = load_settings(env_file)
    assert (settings.chat_ai_model, settings.chat_ai_url) == ("", "http://otherbox:11434")


def test_kroger_settings(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DISCORD_TOKEN=abc\n")
    settings = load_settings(env_file)
    assert (settings.kroger_client_id, settings.kroger_client_secret) == ("", "")  # off by default
    env_file.write_text("DISCORD_TOKEN=abc\nKROGER_CLIENT_ID=app-123\nKROGER_CLIENT_SECRET=shh\n")
    settings = load_settings(env_file)
    assert (settings.kroger_client_id, settings.kroger_client_secret) == ("app-123", "shh")
