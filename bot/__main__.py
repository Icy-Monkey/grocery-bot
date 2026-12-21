"""Start the bot with: python3 -m bot"""

from bot.client import GroceryBot
from config import load_settings
from services.grocery import GroceryService
from storage.backup import backup_database
from storage.store import Storage


def main() -> None:
    settings = load_settings()
    backup = backup_database(settings.database_path, settings.backup_dir, settings.backup_keep)
    if backup:
        print(f"Backed up the database to {backup}")
    storage = Storage.open(settings.database_path)
    try:
        GroceryBot(settings, GroceryService(storage)).run(settings.discord_token)
    finally:
        storage.close()


if __name__ == "__main__":
    main()
