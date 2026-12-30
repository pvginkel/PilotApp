"""The Source, by which an app tells of what stands now."""

from sqlalchemy import CheckConstraint, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class Source(db.Model):  # type: ignore[name-defined]
    """An origin of an app's, for which it sends whole lists: of badges, of conditions or of
    both. It comes into being with its first list, stays when a list is empty, and never
    gets another name.

    The app is the one that the name begins with, and is no column. It can't point at the
    apps either, which have a row only once they told how they are.
    """

    __tablename__ = "sources"
    __table_args__ = (CheckConstraint("name ~ '^[^/]+/.'", name="ck_sources_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
