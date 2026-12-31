"""Start the bot with: python3 -m bot"""

import logging

import discord

from bot.client import GroceryBot
from config import load_settings
from services.cart import CartService
from services.grocery import GroceryService
from services.store import StoreService
from storage.backup import backup_database
from storage.store import Storage
from stores.kroger import KrogerClient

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
        catalog = None
        if settings.kroger_client_id and settings.kroger_client_secret:
            catalog = KrogerClient(settings.kroger_client_id, settings.kroger_client_secret)
        stores = StoreService(storage, catalog)
        # With a store connected, only things the group's store sells can go on the list.
        grocery = GroceryService(storage, item_check=stores.require_sold)
        # The same Kroger client fills a shopper's own cart (/kroger link, then /cart).
        carts = CartService(storage, stores, catalog, settings.kroger_redirect_uri)
        GroceryBot(settings, grocery, stores, carts).run(settings.discord_token, log_handler=None)
    finally:
        storage.close()


if __name__ == "__main__":
    main()
