"""Environment, the truth of it: what KubeCoder last reported of it, and what Pilot does
with it by itself."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class Environment(db.Model):  # type: ignore[name-defined]
    """An environment of KubeCoder's fleet, keyed by its environment id: each that a
    report of the controller's has reached, whether Pilot ever touched it or not. One
    that has left the fleet stays, `gone`."""

    __tablename__ = "environments"
    __table_args__ = (
        Index(
            "ix_environments_stop_due_at",
            "stop_due_at",
            postgresql_where=text("stop_due_at IS NOT NULL"),
        ),
        Index(
            "ix_environments_delete_due_at",
            "delete_due_at",
            postgresql_where=text("delete_due_at IS NOT NULL"),
        ),
        # The take looks among the pool's for the Work's repository.
        Index("ix_environments_repo", "repo", postgresql_where=text("pooled")),
        # Each of Pilot's own, which alone have the server's create, has the
        # repository it was created from, and only one of them is the pool's; any
        # other has the repository the controller last reported (DB 644).
        CheckConstraint(
            "(server_created_at IS NULL OR repo IS NOT NULL)"
            " AND (NOT pooled OR server_created_at IS NOT NULL)",
            name="ck_environments_repo",
        ),
        # Only the pool's is ever deleted (DB 242).
        CheckConstraint(
            "delete_due_at IS NULL OR pooled", name="ck_environments_delete_due_at"
        ),
        CheckConstraint(
            "(closed_for_starts_at IS NULL) = (closed_for_starts_words IS NULL)",
            name="ck_environments_closed_for_starts",
        ),
        {"schema": "agents"},
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    repo: Mapped[str | None] = mapped_column(Text)
    last_state: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exempt: Mapped[bool] = mapped_column(Boolean)
    pooled: Mapped[bool] = mapped_column(Boolean)
    """Whether it was created for the pool, whose environments Pilot takes, resets and
    deletes. Set at the create, never changed."""
    server_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    server_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_pod_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stop_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delete_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_for_person_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    closed_for_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    """Since when no start under a lease goes there, while the app that runs it works on
    it; None while they may."""
    closed_for_starts_words: Mapped[str | None] = mapped_column(Text)
    """What that app has to say for it."""
