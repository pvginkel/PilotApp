"""The times in a tool's answer, which no test can write out."""

from datetime import UTC, datetime


def a_moment_ago() -> datetime:
    """Now, as the tools say a time: to the second."""
    return datetime.now(UTC).replace(microsecond=0)


def is_since(said: str, then: datetime) -> bool:
    """Whether a tool says a time in its one form, in UTC, that is no earlier than
    `then`, nor to come."""
    at = datetime.strptime(said, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return then <= at <= datetime.now(UTC)
