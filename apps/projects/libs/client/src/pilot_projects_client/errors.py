"""What goes wrong with a call. Each says it in words, as its `str()`."""


class UnavailableError(Exception):
    """Projects gave no answer that is of any use: no connection, none in time, an error
    of its own, or one that can't be read. Asked again later, it may. What it was asked to
    do can be done all the same."""


class _SaidNoError(Exception):
    def __init__(self, status: int, code: str, words: str) -> None:
        self.status = status
        """The HTTP status of the answer."""
        self.code = code
        """The kind of it, such as `RECORD_NOT_FOUND`."""
        self.words = words
        """Why, whole and as Projects says it."""
        super().__init__(words)


class NotLetInError(_SaidNoError):
    """Projects doesn't let the app in: its token is no good, or is of nobody whom these
    calls are for."""


class RefusedError(_SaidNoError):
    """Projects refuses what it was asked, as things stand: a value that it doesn't take,
    a thing that isn't there, or one that this can't be done with."""
