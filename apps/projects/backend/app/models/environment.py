"""Environment (DB Environments and the store), the copy that this app keeps of one that
is Agents'."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class Environment(db.Model):  # type: ignore[name-defined]
    """A KubeCoder environment Pilot has touched, keyed by its environment id. Its
    name, its repository and its state are as Agents last told of them
    (`EnvironmentCopies`)."""

    __tablename__ = "environments"
    __table_args__ = (
        Index(
            "ix_environments_halt_requested_at",
            "halt_requested_at",
            postgresql_where=text("halt_requested_at IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    repo: Mapped[str | None] = mapped_column(Text)
    last_state: Mapped[str | None] = mapped_column(Text)
    as_of: Mapped[int | None] = mapped_column(BigInteger)
    """The number of the newest of Agents' events that the copy reflects. None where
    Agents never told of the environment, as of one that a transcript alone names."""
    halt_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """This app's own, and no part of the copy."""
