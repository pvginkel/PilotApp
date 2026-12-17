"""Environment (DB Environments and the store), with the columns the record
gives it."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.reference import ENVIRONMENT_USE, EnvironmentUse


class Environment(db.Model):  # type: ignore[name-defined]
    """A KubeCoder environment Pilot has touched, keyed by its environment id."""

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
        Index(
            "ix_environments_repo",
            "repo",
            postgresql_where=text("use_code = 'pool'"),
        ),
        # At most one store is not gone (DB 645).
        Index(
            "ix_environments_store",
            "use_code",
            unique=True,
            postgresql_where=text(
                "use_code = 'store' AND last_state IS DISTINCT FROM 'gone'"
            ),
        ),
        Index(
            "ix_environments_halt_requested_at",
            "halt_requested_at",
            postgresql_where=text("halt_requested_at IS NOT NULL"),
        ),
        # Pilot's own, and only they, have a use and the server's create, and
        # each has the repository it was created from; any other has the one
        # the controller last reported, none until a report (DB 644).
        CheckConstraint(
            "(use_code IS NULL) = (server_created_at IS NULL)"
            " AND (use_code IS NULL OR repo IS NOT NULL)",
            name="ck_environments_repo",
        ),
        # Only the pool's is ever deleted (DB 242).
        CheckConstraint(
            "delete_due_at IS NULL OR use_code IS NOT DISTINCT FROM 'pool'",
            name="ck_environments_delete_due_at",
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    use_code: Mapped[EnvironmentUse | None] = mapped_column(ENVIRONMENT_USE)
    server_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    repo: Mapped[str | None] = mapped_column(Text)
    delete_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    server_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_pod_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stop_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exempt: Mapped[bool] = mapped_column(Boolean)
    last_state: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    halt_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_for_person_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
