"""Quota Overrule (DB Usage; decisions 66 and 101): a person's lift of the
week's usage halt to a new target, made while it holds or ahead of it."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Identity,
    Index,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.reference import OVERRULE_KIND, OverruleKind


class QuotaOverrule(db.Model):  # type: ignore[name-defined]
    """One overrule, made by a person while the week's halt held or ahead of
    it, a pre-approval (DB 179, 710). It holds from its `took_hold_at` until its
    `ended_at`, each written once (DB 267, 268). One made ahead waits until its
    halt would come and takes hold in its place, or ends unused, with no
    `took_hold_at`: lapsed, taken back or given way to another (DB 711, 712)."""

    __tablename__ = "quota_overrules"
    __table_args__ = (
        # At most one holds at a time (DB 267).
        Index(
            "uq_quota_overrules_holding",
            text("(ended_at IS NULL)"),
            unique=True,
            postgresql_where=text("ended_at IS NULL AND took_hold_at IS NOT NULL"),
        ),
        # At most one waits, beside the one that holds (DB 711).
        Index(
            "uq_quota_overrules_waiting",
            text("(ended_at IS NULL)"),
            unique=True,
            postgresql_where=text("ended_at IS NULL AND took_hold_at IS NULL"),
        ),
        # An allowance has its target; a run-out's is the wall, its kind's.
        CheckConstraint(
            "(kind_code = 'allowance') = (target IS NOT NULL)",
            name="ck_quota_overrules_target",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind_code: Mapped[OverruleKind] = mapped_column(OVERRULE_KIND)
    made_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    took_hold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When it began to lift the halt: its `made_at`, or, made ahead, the
    receipt of the reading that would have brought the halt."""
    target: Mapped[float | None] = mapped_column(Double)
    """An allowance's: the week's share at which it ends, a fraction."""
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
