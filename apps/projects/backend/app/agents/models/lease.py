"""Lease, what keeps an environment for the app that needs it, and Lease Holder, an app
that has sent the list of its leases."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Enum, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.agents.lease_answers import LeaseStrength
from app.extensions import db

_LEASE_STRENGTH = Enum(
    LeaseStrength,
    name="lease_strength",
    schema="agents",
    # The database holds the values, not the member names.
    values_callable=lambda members: [member.value for member in members],
    metadata=db.metadata,
)


class LeaseHolder(db.Model):  # type: ignore[name-defined]
    """An app that has sent Agents the list of its leases, one whose last list was empty
    too. An app that only calls Agents is none."""

    __tablename__ = "lease_holders"
    __table_args__ = {"schema": "agents"}

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    last_list: Mapped[int] = mapped_column(BigInteger)
    """The number of the newest list that Agents took."""


class Lease(db.Model):  # type: ignore[name-defined]
    """What an app says that it needs an environment for: one by name, or one of the pool,
    which it may still wait for. It is the copy of what the holder has, but for the
    environment of one of the pool's, which is Agents' to give, and for whom its tree was
    last made. Only a list of the holder's takes it away. It never expires."""

    __tablename__ = "leases"
    __table_args__ = (
        CheckConstraint(
            "repo IS NOT NULL OR environment_name IS NULL",
            name="ck_leases_environment_name",
        ),
        {"schema": "agents"},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    """The holder's."""
    holder: Mapped[str] = mapped_column(ForeignKey("agents.lease_holders.name"))
    held_for: Mapped[str] = mapped_column(Text)
    """The holder's own name for the thing that it is for, which Agents never reads."""
    reason: Mapped[str] = mapped_column(Text)
    """A line for a person."""
    strength: Mapped[LeaseStrength] = mapped_column(_LEASE_STRENGTH)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When what it is for was placed, as the holder says."""
    repo: Mapped[str | None] = mapped_column(Text)
    """For one from the pool, the repository that its environment is made from."""
    environment_name: Mapped[str | None] = mapped_column(Text)
    """For one from the pool, what its environment is to be named after."""
    environment_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.environments.id"), index=True
    )
    """None while it waits for one. While a row names an environment of the pool, nothing
    else gets that, and it isn't deleted."""
    fresh_for: Mapped[str | None] = mapped_column(Text)
    """The holder's id of the last try for which that environment's tree was made afresh,
    by its create or by a reset. None for one whose reset is still to come, and for one by
    name, which is never made afresh."""
