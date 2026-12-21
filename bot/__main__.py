"""Start the bot with: python3 -m bot"""

from bot.client import GroceryBot
from config import load_settings


def main() -> None:
    settings = load_settings()
    GroceryBot().run(settings.discord_token)


if __name__ == "__main__":
    main()
