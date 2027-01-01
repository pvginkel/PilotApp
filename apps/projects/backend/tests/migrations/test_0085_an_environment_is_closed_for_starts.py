"""Revision 0085: an environment can be closed for starts, and none is as the revision
runs. Its way down gives back what was there."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from tests.support.environments import ENV, environment_row, reported_environment
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences


def _rows(session: DbSession) -> list[dict[str, object]]:
    rows = session.execute(text("SELECT * FROM agents.environments ORDER BY id"))
    return [dict(row) for row in rows.mappings()]


class TestRevision0085:
    def test_none_is_closed_and_its_way_down_gives_back_what_was_there(
        self, session: DbSession
    ) -> None:
        reported_environment(session)
        run_revision(session, "0085", "downgrade")
        had = _rows(session)

        run_revision(session, "0085", "upgrade")

        assert schema_differences(session) == []
        row = environment_row(session, ENV)
        assert row is not None
        assert (row.closed_for_starts_at, row.closed_for_starts_words) == (None, None)
        run_revision(session, "0085", "downgrade")
        assert _rows(session) == had

    @pytest.mark.parametrize(
        "columns",
        ["closed_for_starts_at = now()", "closed_for_starts_words = 'Updating'"],
    )
    def test_one_is_closed_since_a_moment_and_with_words(
        self, session: DbSession, columns: str
    ) -> None:
        reported_environment(session)

        with pytest.raises(IntegrityError, match="ck_environments_closed_for_starts"):
            session.execute(text(f"UPDATE agents.environments SET {columns}"))
