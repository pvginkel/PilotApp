"""The Badge, a dot at an entry of the navigation for one person."""

import uuid

from sqlalchemy import ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class Badge(db.Model):  # type: ignore[name-defined]
    """That one Source has something new for one person at one entry. It stands for as long
    as the Source lists it, and goes with its User.

    The entry is the app's word. Core has no table of them and doesn't check it.
    """

    __tablename__ = "badges"
    __table_args__ = (
        UniqueConstraint(
            "source_id", "user_id", "entry", name="uq_badges_source_user_entry"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    entry: Mapped[str] = mapped_column(Text)
