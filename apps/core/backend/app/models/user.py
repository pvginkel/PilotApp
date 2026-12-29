"""The User, whom each of Pilot's apps knows by a copy of Core's."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Integer,
    Text,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class UserKind(StrEnum):
    """A kind of party that acts in Pilot: a person who signs in, Pilot itself, or a
    service user, whom a program outside Pilot calls as."""

    PERSON = "person"
    AGENT = "agent"
    SERVICE = "service"


USER_KIND = Enum(
    UserKind,
    name="user_kind",
    # The database holds the values, not the member names.
    values_callable=lambda members: [member.value for member in members],
    metadata=db.metadata,
)


class User(db.Model):  # type: ignore[name-defined]
    """A person, Pilot itself, which is the one row of kind `agent`, or a service user,
    whose subject is the service account of the client that it calls with.

    Pilot's row is a revision's, and those of the dev seed are `TestDataService`'s. Any
    other is made, and each is changed, by `PeopleService`, which tells the apps that
    follow Core. When somebody was last seen is told to nobody.
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("handle ~ '^[a-z0-9-]+$'", name="ck_users_handle"),
        # The handle `agent` is Pilot's and nobody else's; with the handle unique, there
        # is one agent row at most.
        CheckConstraint(
            "(kind_code = 'agent') = (handle = 'agent')", name="ck_users_agent_handle"
        ),
        CheckConstraint(
            "kind_code <> 'agent' OR (subject IS NULL AND email IS NULL"
            " AND avatar_slot IS NULL AND last_seen_at IS NULL)",
            name="ck_users_agent",
        ),
        CheckConstraint(
            "kind_code <> 'person' OR (subject IS NOT NULL AND avatar_slot IS NOT NULL)",
            name="ck_users_person",
        ),
        CheckConstraint(
            "kind_code <> 'service' OR (subject IS NOT NULL AND email IS NULL"
            " AND avatar_slot IS NULL AND last_seen_at IS NULL)",
            name="ck_users_service",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind_code: Mapped[UserKind] = mapped_column(USER_KIND)
    subject: Mapped[str | None] = mapped_column(Text, unique=True)
    handle: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    alarms: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    avatar_slot: Mapped[int | None] = mapped_column(Integer, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
