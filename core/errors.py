"""Errors that mean "the user can fix this"."""


class GroceryError(Exception):
    """A problem the user can fix. The message is shown to them as written,
    so it should be friendly and say what to do next."""
