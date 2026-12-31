"""Errors that mean "the user can fix this"."""


class GroceryError(Exception):
    """A problem the user can fix. The message is shown to them as written,
    so it should be friendly and say what to do next."""


class StoreError(GroceryError):
    """The store (Kroger) couldn't be asked: no connection, a bad app key, or it's down.
    Shown as written, and the bot keeps working without store info."""


class ShopperLoginExpired(StoreError):
    """A shopper's own Kroger login can't be used any more: they need to log in again."""
