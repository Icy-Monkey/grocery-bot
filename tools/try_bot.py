"""Try the bot in your terminal, without Discord.

Runs the bot's real slash commands (the same code Discord would run) against a
local database, and prints the replies. Good for trying features and
reproducing bugs before the bot is online.

    python3 -m tools.try_bot            # uses playground.db (kept between runs)
    python3 -m tools.try_bot --fresh    # a throwaway database

Type commands the way you would in Discord:

    /join
    /add milk, eggs price:3.99 split:me
    /price item:milk amount:4.29
    :as Sam            (become someone else; they still need to /join)
    :tick 2026-12-20T18:05:00+00:00   (post any weekly check-ins due at that time)
    :quit

The text right after the command fills its first option, so `/add milk` means
`/add item:milk`. Other options use `name:value`, as in Discord.
"""

import argparse
import asyncio
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from discord import AppCommandOptionType, app_commands

from bot.client import GroceryBot
from bot.reminder_loop import post_due_reminders
from config import Settings
from services.grocery import GroceryService
from storage.store import Storage

SERVER_ID = 1
CHANNEL_ID = 2
FIRST_USER_ID = 1001

TOOL_HELP = """Playground commands (not part of the bot):
  :as <name>     act as someone else (new names get a new pretend Discord account)
  :who           show who you are
  :tick [time]   post weekly check-ins due now, or at an ISO time like 2026-12-20T18:05:00+00:00
  :help          this message
  :quit          leave (Ctrl-D works too)
Bot commands start with /, e.g. /help, /join, /add milk."""


class InputError(Exception):
    """A line the playground can't turn into a command."""


@dataclass
class Command:
    """A parsed line: which command to run and with which options."""

    name: str
    options: dict[str, object]


@dataclass(frozen=True)
class Reply:
    text: str
    private: bool
    file_path: Path | None = None


@dataclass
class Playground:
    bot: GroceryBot
    service: GroceryService
    downloads: Path
    user: str = "Jackson"
    accounts: dict[str, int] = field(default_factory=lambda: {"Jackson": FIRST_USER_ID})

    # --- Parsing ---

    def find_command(self, words: list[str]) -> tuple[app_commands.Command, int]:
        """The command named by the first one or two words, and how many words it used."""
        command = self.bot.tree.get_command(words[0])
        if isinstance(command, app_commands.Group):
            if len(words) < 2 or command.get_command(words[1]) is None:
                subs = ", ".join(f"/{command.name} {sub.name}" for sub in command.commands)
                raise InputError(f"/{command.name} needs one of: {subs}")
            return command.get_command(words[1]), 2
        if command is None:
            raise InputError(f"There's no /{words[0]} command. Try /help.")
        return command, 1

    def parse(self, line: str) -> Command:
        """Turn '/add milk price:3.99' into the command and its options."""
        words = line[1:].split()
        if not words:
            raise InputError("Type a command after the /, e.g. /help.")
        command, used = self.find_command(words)
        parts = line[1:].split(None, used)  # e.g. ["reminders", "on", "day:sunday hour:18"]
        rest = parts[used] if len(parts) > used else ""
        params = {param.name: param for param in command.parameters}

        values: dict[str, str] = {}
        if params:
            names = "|".join(re.escape(name) for name in params)
            pieces = re.split(rf"(?:^|\s)({names}):", rest)
            leading = pieces[0].strip()
            if leading:
                values[command.parameters[0].name] = leading
            for name, value in zip(pieces[1::2], pieces[2::2]):
                values[name] = value.strip()
        elif rest.strip():
            raise InputError(f"/{command.qualified_name} doesn't take any options.")

        options: dict[str, object] = {}
        for name, param in params.items():
            if name not in values:
                if param.required:
                    raise InputError(f"/{command.qualified_name} needs {name}:... ({param.description})")
                continue
            options[name] = convert(param, values[name])
        return Command(command.qualified_name, options)

    # --- Running ---

    def account_id(self) -> int:
        return self.accounts[self.user]

    def interaction(self) -> MagicMock:
        interaction = MagicMock()
        interaction.guild_id = SERVER_ID
        interaction.channel_id = CHANNEL_ID
        interaction.user.id = self.account_id()
        interaction.user.display_name = self.user
        interaction.response.is_done = MagicMock(return_value=False)
        interaction.response.send_message = AsyncMock()
        interaction.followup.send = AsyncMock()
        return interaction

    def run(self, line: str) -> Reply:
        """Run one slash command line as the current user and return the bot's reply."""
        parsed = self.parse(line)
        group_name, _, sub_name = parsed.name.partition(" ")
        command = self.bot.tree.get_command(group_name)
        if sub_name:
            command = command.get_command(sub_name)
        interaction = self.interaction()

        async def invoke() -> None:
            try:
                await command.callback(interaction, **parsed.options)
            except Exception as error:  # the bot's own error handler decides what users see
                await self.bot.tree.on_error(interaction, app_commands.CommandInvokeError(command, error))

        asyncio.run(invoke())
        call = interaction.response.send_message.call_args
        file = call.kwargs.get("file")
        file_path = None
        if file is not None:
            file_path = self.downloads / file.filename
            file_path.write_bytes(file.fp.read())
        return Reply(call.args[0], call.kwargs.get("ephemeral", False), file_path)

    def switch_user(self, name: str) -> str:
        name = name.strip()
        if not name:
            raise InputError("Usage: :as Sam")
        if name not in self.accounts:
            self.accounts[name] = FIRST_USER_ID + len(self.accounts)
        self.user = name
        return f"You are now {name} (pretend Discord account {self.accounts[name]})."

    def tick(self, when: str) -> list[str]:
        """Post any weekly check-ins due at `when` (default: now). Returns the posts."""
        when = when.strip()
        try:
            now = datetime.fromisoformat(when) if when else datetime.now(timezone.utc)
        except ValueError:
            raise InputError("Use an ISO time like 2026-12-20T18:05:00+00:00") from None
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        posts: list[str] = []
        channel = MagicMock()
        channel.send = AsyncMock(side_effect=lambda text: posts.append(text))
        client = MagicMock()
        client.get_channel = MagicMock(return_value=channel)
        asyncio.run(post_due_reminders(client, self.service, now))
        return posts


def convert(param: app_commands.Parameter, value: str) -> object:
    """Turn typed text into the option's type, as Discord's own input box would."""
    if param.choices:
        allowed = [str(choice.value) for choice in param.choices]
        if value.lower() not in allowed:
            raise InputError(f"{param.name} must be one of: {', '.join(allowed)}")
        return value.lower()
    if param.type is AppCommandOptionType.integer:
        try:
            number = int(value)
        except ValueError:
            raise InputError(f"{param.name} must be a whole number") from None
        low, high = param.min_value, param.max_value
        if (low is not None and number < low) or (high is not None and number > high):
            raise InputError(f"{param.name} must be between {low} and {high}")
        return number
    return value


def show(text: str, color: bool) -> str:
    """Make Discord's **bold** and channel links readable in a terminal."""
    text = re.sub(r"<#\d+>", "#general", text)
    text = re.sub(  # Discord shows <t:...> timestamps in the reader's timezone; show UTC here
        r"<t:(\d+):[a-zA-Z]>",
        lambda m: datetime.fromtimestamp(int(m.group(1)), timezone.utc).strftime("%Y-%m-%d"),
        text,
    )
    if color:
        return re.sub(r"\*\*(.+?)\*\*", "\033[1m\\1\033[0m", text)
    return text.replace("**", "")


def handle(playground: Playground, line: str, color: bool = False) -> str | None:
    """Respond to one line of input. Returns the text to print, or None to quit."""
    line = line.strip()
    if not line:
        return ""
    try:
        if line in (":quit", ":q", ":exit"):
            return None
        if line == ":help":
            return TOOL_HELP
        if line == ":who":
            return f"You are {playground.user}."
        if line.startswith(":as"):
            return playground.switch_user(line[3:])
        if line.startswith(":tick"):
            posts = playground.tick(line[5:])
            if not posts:
                return "(No weekly check-ins are due at that time.)"
            return "\n\n".join(f"#general:\n{show(post, color)}" for post in posts)
        if not line.startswith("/"):
            raise InputError("Commands start with / (try /help), or : for playground commands (:help).")
        reply = playground.run(line)
    except InputError as error:
        return f"⚠️  {error}"
    text = show(reply.text, color)
    if reply.private:
        text += "\n(only you can see this)"
    if reply.file_path:
        text += f"\n📎 saved the attached file to {reply.file_path}"
    return text


def build(db_path: Path, downloads: Path) -> Playground:
    service = GroceryService(Storage.open(db_path))
    settings = Settings(discord_token="not-needed", database_path=str(db_path), enable_test_commands=True)
    return Playground(GroceryBot(settings, service), service, downloads)


def main() -> None:
    parser = argparse.ArgumentParser(description="Try the grocery bot in your terminal, without Discord.")
    parser.add_argument("--db", default="playground.db", help="database file (default: playground.db)")
    parser.add_argument("--fresh", action="store_true", help="use a throwaway database")
    args = parser.parse_args()

    scratch = Path(tempfile.mkdtemp(prefix="grocery-playground-"))
    db_path = scratch / "playground.db" if args.fresh else Path(args.db)
    playground = build(db_path, downloads=scratch)
    try:
        import readline  # noqa: F401  (arrow keys and history, where available)
    except ImportError:
        pass

    color = sys.stdout.isatty()
    print(f"Grocery bot playground · database: {db_path} · type :help or /help")
    while True:
        try:
            line = input(f"{playground.user}> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        output = handle(playground, line, color)
        if output is None:
            break
        if output:
            print(output)
            print()


if __name__ == "__main__":
    main()
