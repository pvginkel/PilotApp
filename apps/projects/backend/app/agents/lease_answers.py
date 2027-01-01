"""What an app tells Agents of its leases, what Agents answers to it, and what an answer on
an environment has of the leases there."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import NamedTuple


class LeaseStrength(StrEnum):
    """What Agents still does by itself with an environment that a lease is on, the
    strongest first: of several leases on one environment the strongest counts. None of
    them has it given to another lease, renamed or deleted. What a person does with an
    environment is done whatever leases there are."""

    KEPT_RUNNING = "kept_running"
    """Nothing: it is never stopped."""
    KEPT_IDLE = "kept_idle"
    """It is stopped at its deadline and to make room for a lease's environment, and
    neither because nobody uses it nor to make room for a person's start."""
    RESERVED = "reserved"
    """It is stopped as one that has no lease is."""


class ListedLease(NamedTuple):
    """A lease, as its holder's list has it."""

    id: uuid.UUID
    """The holder's, one that can't be guessed."""
    held_for: str
    """The holder's own name for what it is for. Agents never reads it."""
    reason: str
    """Why, in a line for a person."""
    strength: LeaseStrength
    since: datetime
    """When what it is for was placed. The same where a lease goes and comes again."""
    environment_id: str | None
    """The environment that it is on; None where it waits for one, or where one is to be
    created under it. Of one from the pool Agents knows that by itself, and goes by this
    alone where it has none for it or that one is being deleted or gone. One that was
    created under it stays its own while this is None."""
    repo: str | None = None
    """For one from the pool: the repository, `owner/Name`, that its environment is made
    from. None for one on an environment by name."""
    environment_name: str | None = None
    """For one from the pool: what its environment is to be named after, None for no
    name."""


class EnvironmentLease(NamedTuple):
    """A lease that an environment has, by its holder's last list."""

    holder: str
    """The app that holds it."""
    held_for: str
    """The holder's own name for what it is for, which nobody else can read."""
    reason: str
    strength: LeaseStrength
    since: datetime


class LeasesAnswer(NamedTuple):
    """What became of a list."""

    taken: bool
    """Whether Agents goes by the list. It does not where it has taken a newer one of
    the same holder's."""
    leases: dict[uuid.UUID, str | None]
    """Each lease that the holder has now, by its id, with the environment that it is
    on; None for one that waits for its environment."""
    left_out: frozenset[uuid.UUID] = frozenset()
    """The leases of the list that were not taken, since Agents has none of the
    environment that they are on."""
