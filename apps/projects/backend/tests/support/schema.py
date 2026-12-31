"""What the models describe against what the revisions built."""

from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.orm import Session

from app.extensions import db


def schema_differences(session: Session) -> list[Any]:
    """What `alembic revision --autogenerate` would find on the session's
    transaction, in every schema of the database: nothing where the models and the
    revisions fit."""
    context = MigrationContext.configure(
        session.connection(), opts={"include_schemas": True}
    )
    differences: list[Any] = compare_metadata(context, db.metadata)
    return differences
