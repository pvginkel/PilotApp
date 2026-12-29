"""Core's events: the table that its revisions make."""

from pilot_platform.events.saved import Events
from sqlalchemy import MetaData, text
from sqlalchemy.orm import Session

from app.models import EVENTS


def _columns(session: Session, schema: str) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in session.execute(
            text(
                "SELECT column_name, data_type, is_nullable, column_default,"
                " identity_generation"
                " FROM information_schema.columns"
                " WHERE table_schema = :schema AND table_name = :table"
                " ORDER BY ordinal_position"
            ),
            {"schema": schema, "table": EVENTS.table.name},
        )
    ]


def test_the_table_is_the_librarys(session: Session) -> None:
    """Alembic compares neither a default nor how the numbers are given out."""
    session.execute(text("CREATE SCHEMA of_the_library"))
    Events(MetaData(schema="of_the_library")).table.create(session.connection())

    made = _columns(session, "public")

    assert made == _columns(session, "of_the_library")
    assert [name for name, *_ in made] == ["id", "kind", "data", "saved_at"]
