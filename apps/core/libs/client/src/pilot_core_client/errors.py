"""What goes wrong with a call."""


class UnavailableError(Exception):
    """Who was asked gave no answer that is of any use: no connection, none in time,
    an error of its own, or one that can't be read. Asked again later, it may."""
