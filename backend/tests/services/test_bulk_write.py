"""Rows written by statements, many at a time, compared with what a table
holds in the statement that writes them (F152.3).

The rule that protects the most: of the rows a caller gives, only those
that differ from what the table holds are written, and none is loaded to be
compared (`TestWriteDiffering`)."""

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import ComponentVersion, Repository
from app.services import bulk_write
from tests.support import transcripts
from tests.support.database import Written, writes
from tests.support.statements import sent
from tests.support.transcripts import STARTED


@pytest.fixture
def checkouts(session: DbSession) -> list[Repository]:
    """Three invented checkouts' Repositories, held in the session."""
    rows = [Repository(name=name) for name in ("RecipeBox", "Pantry", "Larder")]
    session.add_all(rows)
    session.flush()
    return rows


@pytest.fixture
def versions(session: DbSession) -> list[ComponentVersion]:
    """Two versions of the collector's, the first with a release time."""
    first = transcripts.component_version(session, version="1.0.0")
    first.released_at = STARTED
    second = transcripts.component_version(session, version="1.1.0")
    session.flush()
    return [first, second]


class TestWriteDiffering:
    """A held row named by its key takes the values given where one of them
    differs, and its key is returned."""

    def test_only_the_rows_that_differ_are_written(
        self, session: DbSession, checkouts: list[Repository]
    ) -> None:
        box, pantry, larder = checkouts

        with writes(session) as wrote:
            written = bulk_write.write_differing(
                session,
                Repository,
                [
                    {"id": box.id, "name": "RecipeBox"},
                    {"id": pantry.id, "name": "Pantry2"},
                    {"id": larder.id, "name": "Larder"},
                ],
            )

        assert written == [pantry.id]
        assert wrote == {"repositories": Written(updated=1)}
        assert list(
            session.scalars(select(Repository.name).order_by(Repository.id))
        ) == ["RecipeBox", "Pantry2", "Larder"]

    def test_a_none_is_a_value_like_any_other(
        self, session: DbSession, versions: list[ComponentVersion]
    ) -> None:
        first, second = versions

        with writes(session) as wrote:
            written = bulk_write.write_differing(
                session,
                ComponentVersion,
                [
                    {"id": first.id, "released_at": None},
                    {"id": second.id, "released_at": None},
                ],
            )

        assert written == [first.id]
        assert wrote == {"component_versions": Written(updated=1)}

    def test_a_key_of_several_columns_is_returned_as_a_tuple(
        self, session: DbSession, versions: list[ComponentVersion]
    ) -> None:
        later = STARTED + timedelta(days=1)

        written = bulk_write.write_differing(
            session,
            ComponentVersion,
            [
                {
                    "component_code": "collector",
                    "version": "1.0.0",
                    "released_at": STARTED,
                },
                {
                    "component_code": "collector",
                    "version": "1.1.0",
                    "released_at": later,
                },
            ],
            ("component_code", "version"),
        )

        assert written == [("collector", "1.1.0")]
        assert (
            session.scalars(
                select(ComponentVersion.released_at).where(
                    ComponentVersion.version == "1.1.0"
                )
            ).one()
            == later
        )

    def test_a_row_the_session_holds_takes_what_is_written(
        self, session: DbSession, checkouts: list[Repository]
    ) -> None:
        box = checkouts[0]

        bulk_write.write_differing(
            session, Repository, [{"id": box.id, "name": "RecipeBox2"}]
        )

        assert box.name == "RecipeBox2"

    def test_the_rows_are_compared_in_one_statement_and_none_is_loaded(
        self, session: DbSession, checkouts: list[Repository]
    ) -> None:
        rows = [{"id": row.id, "name": f"{row.name}2"} for row in checkouts]

        with sent(session) as each:
            bulk_write.write_differing(session, Repository, rows)

        [statement] = each.texts
        assert statement.startswith("UPDATE repositories SET")

    def test_no_rows_send_nothing(self, session: DbSession) -> None:
        with sent(session) as each:
            written = bulk_write.write_differing(session, Repository, [])

        assert (written, each.texts) == ([], [])


class TestWriteNew:
    """The rows given are written new, in one statement."""

    def test_the_rows_are_written_in_one_statement(self, session: DbSession) -> None:
        ids = bulk_write.next_ids(session, Repository, 2)

        with writes(session) as wrote, sent(session) as each:
            bulk_write.write_new(
                session,
                Repository,
                [{"id": ids[0], "name": "RecipeBox"}, {"id": ids[1], "name": "Pantry"}],
            )

        assert len(each.texts) == 1
        assert wrote == {"repositories": Written(inserted=2)}
        assert session.execute(
            select(Repository.id, Repository.name).order_by(Repository.id)
        ).all() == [(ids[0], "RecipeBox"), (ids[1], "Pantry")]

    def test_no_rows_send_nothing(self, session: DbSession) -> None:
        with sent(session) as each:
            bulk_write.write_new(session, Repository, [])

        assert each.texts == []


class TestRemove:
    """The rows of the keys given are deleted, in one statement."""

    def test_the_rows_of_the_ids_given_are_deleted(
        self, session: DbSession, checkouts: list[Repository]
    ) -> None:
        box, pantry, larder = checkouts

        with writes(session) as wrote, sent(session) as each:
            bulk_write.remove(session, Repository, [box.id, larder.id])

        assert len(each.texts) == 1
        assert wrote == {"repositories": Written(deleted=2)}
        assert list(session.scalars(select(Repository.id))) == [pantry.id]

    def test_a_key_of_several_columns_is_given_as_a_tuple(
        self, session: DbSession, versions: list[ComponentVersion]
    ) -> None:
        bulk_write.remove(
            session,
            ComponentVersion,
            [("collector", "1.0.0")],
            ("component_code", "version"),
        )

        assert list(session.scalars(select(ComponentVersion.version))) == ["1.1.0"]

    def test_no_keys_send_nothing(self, session: DbSession) -> None:
        with sent(session) as each:
            bulk_write.remove(session, Repository, [])

        assert each.texts == []


class TestNextIds:
    """Ids drawn from an entity's sequence, lowest first."""

    def test_they_are_distinct_lowest_first_and_before_any_drawn_later(
        self, session: DbSession
    ) -> None:
        ids = bulk_write.next_ids(session, Repository, 3)
        later = Repository(name="RecipeBox")
        session.add(later)
        session.flush()

        assert ids == sorted(set(ids))
        assert len(ids) == 3
        assert later.id > ids[-1]

    def test_none_asked_sends_nothing(self, session: DbSession) -> None:
        with sent(session) as each:
            ids = bulk_write.next_ids(session, Repository, 0)

        assert (ids, each.texts) == ([], [])


class TestGiven:
    """Rows given as a table of their columns' types."""

    def test_the_rows_read_back_as_given(self, session: DbSession) -> None:
        rows = [
            {"id": 1, "released_at": STARTED},
            {"id": 2, "released_at": None},
        ]
        values = bulk_write.given(
            rows, bulk_write.types(ComponentVersion, ["id", "released_at"])
        )

        assert session.execute(
            select(values.c.id, values.c.released_at).order_by(values.c.id)
        ).all() == [(1, STARTED), (2, None)]
