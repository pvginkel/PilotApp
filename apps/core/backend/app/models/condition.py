"""The Condition, a state of affairs that the gold bar shows to everyone."""

from datetime import datetime
from typing import Any

from pilot_core_client.lists import ConditionIcon
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db

CONDITION_ICON = Enum(
    ConditionIcon,
    name="condition_icon",
    # The database holds the values, not the member names.
    values_callable=lambda members: [member.value for member in members],
    metadata=db.metadata,
)


class Condition(db.Model):  # type: ignore[name-defined]
    """What a Source reports to everyone, in the words of its app. It stands for as long as
    the Source lists it. One that comes to hold again later is another one."""

    __tablename__ = "conditions"
    __table_args__ = (
        UniqueConstraint("source_id", "key", name="uq_conditions_source_key"),
        CheckConstraint(
            "num_nulls(button_words, button_does, button_address) IN (0, 3)",
            name="ck_conditions_button",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    key: Mapped[str] = mapped_column(Text)
    weight: Mapped[int] = mapped_column(Integer)
    icon_code: Mapped[ConditionIcon] = mapped_column(CONDITION_ICON)
    words: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    # The parts of one text, with a moment in its place among them, as the app sent them.
    detail: Mapped[list[Any]] = mapped_column(JSONB)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    button_words: Mapped[str | None] = mapped_column(Text)
    button_does: Mapped[str | None] = mapped_column(Text)
    button_address: Mapped[str | None] = mapped_column(Text)
