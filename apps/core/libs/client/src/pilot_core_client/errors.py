"""What goes wrong with a call."""


class UnavailableError(Exception):
    """Who was asked gave no answer that is of any use: no connection, none in time,
    an error of its own, or one that can't be read. Asked again later, it may."""


class RefusedError(Exception):
    """Who was asked refuses what it was asked with, and does so again until that is
    put right: a name, a secret or a token that is no good, an app that isn't let in,
    or a list that can't be taken."""

    def __init__(self, status: int, error: str, description: str) -> None:
        self.status = status
        """The HTTP status of the refusal."""
        self.error = error
        """Its kind, such as `invalid_client` for a wrong name or secret."""
        self.description = description
        super().__init__(f"{error}: {description}")
