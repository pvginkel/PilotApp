"""Lease Registration: a lease that this app holds at Agents, as this app has it."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Sequence,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.agents.calls import LeaseStrength
from app.extensions import db
from app.models.reference import LEASE_STRENGTH

LEASE_LIST_NUMBERS = Sequence("lease_list_numbers", metadata=db.metadata)
"""What numbers the lists of the leases, each above every earlier one's. It is
`lease_registrations`' own, and goes with that table."""


class LeaseRegistration(db.Model):  # type: ignore[name-defined]
    """A lease on an environment, or on a place for work that still waits for one: for a
    Work, for a Standalone Chat, or with neither for the store. It is the truth of the
    lease, and Agents has the copy.

    Everything but the id is worked out from the record (`LeaseRegistrations`), and saved
    all the same: it is what was promised to Agents."""

    __tablename__ = "lease_registrations"
    __table_args__ = (
        CheckConstraint(
            "work_id IS NULL OR standalone_chat_id IS NULL",
            name="ck_lease_registrations_held_for",
        ),
        CheckConstraint(
            "repo IS NOT NULL OR environment_name IS NULL",
            name="ck_lease_registrations_environment_name",
        ),
        CheckConstraint(
            "ahead_since IS NULL OR standalone_chat_id IS NOT NULL",
            name="ck_lease_registrations_ahead_since",
        ),
        # One at a time for each thing that it is for.
        Index("uq_lease_registrations_work_id", "work_id", unique=True),
        Index(
            "uq_lease_registrations_standalone_chat_id",
            "standalone_chat_id",
            unique=True,
        ),
        Index(
            "uq_lease_registrations_store",
            "environment_id",
            unique=True,
            postgresql_where=text("work_id IS NULL AND standalone_chat_id IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    """The lease's id at Agents too, one that can't be guessed."""
    work_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("work.id"))
    standalone_chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("standalone_chats.id")
    )
    environment_id: Mapped[str | None] = mapped_column(ForeignKey("environments.id"))
    """None until its start has saved the environment, and for a store until the record
    names it."""
    reason: Mapped[str] = mapped_column(Text)
    """A line for a person: a work item's title."""
    strength: Mapped[LeaseStrength] = mapped_column(LEASE_STRENGTH)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When what it is for was placed: the same where a registration goes and comes
    again."""
    ahead_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Since when it stands ahead of its turn: a message to its chat is on its way to
    KubeCoder, and no Session is `running` for it yet. Nothing goes by how long ago that
    was."""
    repo: Mapped[str | None] = mapped_column(Text)
    """For one from the pool, the repository that its environment is made from."""
    environment_name: Mapped[str | None] = mapped_column(Text)
    """For one from the pool, what its environment is to be named after."""
