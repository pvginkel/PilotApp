"""Store Update (DB Environments and the store; decisions 68, 89): an act of
Pilot's on its store environment while it runs, the hold on the store's work
while unlifted."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.reference import STORE_UPDATE_ACT, StoreUpdateAct


class StoreUpdate(db.Model):  # type: ignore[name-defined]
    """One update, made by `update-store`, or by the server for a restart; the
    server writes each phase once, in order, from the row, as its act has
    them, and lifts it (DB 276, 279)."""

    __tablename__ = "store_updates"
    __table_args__ = (
        # At most one is unlifted, the hold, at a time (DB 276).
        Index(
            "uq_store_updates_unlifted",
            text("(lifted_at IS NULL)"),
            unique=True,
            postgresql_where=text("lifted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    act_code: Mapped[StoreUpdateAct] = mapped_column(STORE_UPDATE_ACT)
    environment_id: Mapped[str | None] = mapped_column(ForeignKey("environments.id"))
    """The store the update made, reset or restarted: a `create`'s from the
    transaction behind Agents' create of it, any other act's from just before
    the act. The latest `create`'s is the store the record names
    (`recorded_store`). None for one that has not come to its act."""
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the store's running and starting jobs and chats were stopped by
    Pilot and their turns had ended or the bounded wait had passed; never for
    a `restart`, which stops nothing."""
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the act returned the store running: the reset, the create's
    bring-up with the stop of the store it replaces, or the restart's new
    pod."""
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the store's sidecar first posted a manifest with an empty shadow
    after `stopped_at`; for a `restart`, its first manifest after
    `acted_at`."""
    lift_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """The command's `--lift`: the server writes no phase not yet written but
    `lifted_at`."""
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    """The sequence's last failure, the controller's reason whole; cleared at
    the next attempt."""
