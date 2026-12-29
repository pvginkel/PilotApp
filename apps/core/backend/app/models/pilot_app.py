"""The App, by what it last told Core of itself."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class PilotApp(db.Model):  # type: ignore[name-defined]
    """An app of Pilot's that has a backend and once told Core for how long it had been
    without trouble. Which apps there are is configuration (`AppSettings.app_clients`):
    one that never told anything has no row.
    """

    __tablename__ = "apps"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    without_trouble_seconds: Mapped[int] = mapped_column(Integer)
    told_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
