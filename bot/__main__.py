"""Start the bot with: python3 -m bot"""

import logging

import discord

from bot.client import GroceryBot
from config import load_settings
from services.grocery import GroceryService
from storage.backup import backup_database
from storage.store import Storage

log = logging.getLogger("bot")


def main() -> None:
    # Timestamped log lines in the terminal, for our messages and discord.py's.
    discord.utils.setup_logging()
    settings = load_settings()
    backup = backup_database(settings.database_path, settings.backup_dir, settings.backup_keep)
    if backup:
        log.info("Backed up the database to %s", backup)
    storage = Storage.open(settings.database_path)
    try:
        # log_handler=None: logging is already set up above, so don't add a second handler.
        GroceryBot(settings, GroceryService(storage)).run(settings.discord_token, log_handler=None)
    finally:
        storage.close()


if __name__ == "__main__":
    main()
