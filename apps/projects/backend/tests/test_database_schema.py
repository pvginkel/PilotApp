"""Schema tests: the Alembic revisions build what the models describe.

Template-owned. Every test database is built by the revisions (see
conftest_infrastructure.py), so a revision that fails already stops the run at
setup. These tests check what the revisions built.
"""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.orm import Session

from tests.support.schema import schema_differences

_BACKEND_DIR = Path(__file__).resolve().parent.parent


def _script_directory() -> ScriptDirectory:
    config = Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return ScriptDirectory.from_config(config)


def test_database_is_at_head(session: Session) -> None:
    """The run's database carries the newest revision, or none without revisions."""
    context = MigrationContext.configure(session.connection())

    assert set(context.get_current_heads()) == set(_script_directory().get_heads())


def test_models_match_revisions(session: Session) -> None:
    """Nothing is left for ``alembic revision --autogenerate`` to find.

    A model change without its revision fails here, and so does a revision
    that builds something the models don't describe.
    """
    assert schema_differences(session) == []


@pytest.mark.parametrize(
    ("built", "found"),
    [
        pytest.param(
            "ALTER TABLE followed_apps DROP COLUMN last_event",
            {"add_column"},
            id="a column that is missing",
        ),
        pytest.param(
            "CREATE TABLE strays (id bigint PRIMARY KEY)",
            {"remove_table"},
            id="a stray table",
        ),
    ],
)
def test_what_a_revision_builds_otherwise_is_seen(
    session: Session, built: str, found: set[str]
) -> None:
    """In each schema, which autogenerate doesn't look at unless it is told to."""
    session.connection().exec_driver_sql(built)

    assert {difference[0] for difference in schema_differences(session)} == found
