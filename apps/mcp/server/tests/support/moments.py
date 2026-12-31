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


def is_to_the_fraction_since(said: str, then: datetime) -> bool:
    """The same of a time that a tool says as Projects has it, with the fraction of its
    second."""
    at = datetime.strptime(said, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    return then <= at <= datetime.now(UTC)


def seconds_between(first: str, last: str) -> float:
    """How long it is from one time to another, both as the dashboard says a time: with
    its offset."""
    begins, ends = [datetime.fromisoformat(each) for each in (first, last)]
    assert begins.tzinfo is not None and ends.tzinfo is not None
    return (ends - begins).total_seconds()
