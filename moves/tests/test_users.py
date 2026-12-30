"""The move of the Users, on tables that both apps' own migrations made: today's app's as
production has them and as they are now, and Core's as they are now. A change of Core's
Users that the script doesn't fit turns it red."""

import re
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from tests.databases import Database, Databases, Row
from tests.stage import MOVES, Ended, Stage

Move = Callable[[Stage], Ended]

PILOT: Row = {
    "id": UUID("a1a1a1a1-0000-4000-8000-000000000001"),
    "kind_code": "agent",
    "handle": "agent",
    "name": "Pilot",
    "created_at": datetime(2026, 10, 2, 8, 0, tzinfo=UTC),
}
ADA: Row = {
    "id": UUID("b2b2b2b2-0000-4000-8000-000000000002"),
    "kind_code": "person",
    "subject": "subject-ada",
    "handle": "ada",
    "name": 'Ada "the" Example, d\'Été\t\\N',
    "email": "ada@example.com",
    "avatar_slot": 1,
    "created_at": datetime(2026, 10, 2, 9, 30, 0, 123456, tzinfo=UTC),
    "join_calls": False,
    "alarm_seen_at": datetime(2026, 12, 20, 7, 0, tzinfo=UTC),
}
BEN: Row = {
    "id": UUID("c3c3c3c3-0000-4000-8000-000000000003"),
    "kind_code": "person",
    "subject": "subject-ben",
    "handle": "ben",
    "name": "ben",
    "avatar_slot": 3,
    "alarms": False,
    "created_at": datetime(2026, 10, 5, 23, 59, 59, 999999, tzinfo=UTC),
}
TOOLS: Row = {
    "id": UUID("d4d4d4d4-0000-4000-8000-000000000004"),
    "kind_code": "service",
    "subject": "subject-tools",
    "handle": "tools",
    "name": "The tools",
    "created_at": datetime(2026, 11, 11, 11, 11, tzinfo=UTC),
}
BOARD: Row = {
    "id": UUID("e5e5e5e5-0000-4000-8000-000000000005"),
    "kind_code": "service",
    "subject": "subject-board",
    "handle": "board",
    "name": "The board",
    "created_at": datetime(2026, 12, 18, tzinfo=UTC),
}
EVERYBODY = [PILOT, ADA, BEN, TOOLS, BOARD]
"""Today's app's Users, as its table is without `last_seen_at`."""

SEEN = {
    "ada": datetime(2026, 12, 29, 6, 5, 4, 321, tzinfo=UTC),
    "ben": datetime(2026, 12, 27, tzinfo=UTC),
}
"""When each person was last seen."""

CLEO: Row = {
    "id": UUID("f6f6f6f6-0000-4000-8000-000000000006"),
    "kind_code": "person",
    "subject": "subject-cleo",
    "handle": "cleo",
    "name": "Cleo",
    "avatar_slot": 1,
}
METER: Row = {
    "id": UUID("f7f7f7f7-0000-4000-8000-000000000007"),
    "kind_code": "service",
    "subject": "subject-meter",
    "handle": "meter",
    "name": "The meter",
}
ADA_AGAIN = ADA | {"id": UUID("f8f8f8f8-0000-4000-8000-000000000008")}
for _todays_own in ("join_calls", "alarm_seen_at"):
    del ADA_AGAIN[_todays_own]
"""Three who are at Core alone, the last one as somebody who had to choose the handle a
second time."""


def _with_when_seen(users: list[Row]) -> list[Row]:
    return [user | {"last_seen_at": SEEN.get(user["handle"])} for user in users]


def _event(database: Database) -> None:
    """Saves an event at Core."""
    database.run("INSERT INTO app_events (kind, data) VALUES ('person_changed', '{}')")


def _as_core_has(stage: Stage, **besides: Any) -> list[Row]:
    """Today's app's Users in every column that Core's table has, by its name. What
    today's app has no column for is in `besides`."""
    columns = stage.core.rows("users")[0]
    return [
        {column: (user | besides)[column] for column in columns}
        for user in stage.projects.rows("users")
    ]


class TestTheFirstMove:
    def test_everybody_is_at_core_in_every_value_and_todays_table_is_as_it_was(
        self, before: Stage, move_users: Move
    ) -> None:
        before.projects.put("users", *_with_when_seen(EVERYBODY))
        todays = before.projects.rows("users")

        ended = move_users(before)

        assert ended.exit == 0, ended.said
        assert before.core.rows("users") == _as_core_has(before)
        assert before.projects.rows("users") == todays

    def test_it_begins_in_a_database_that_core_has_no_tables_in(
        self, run: Databases, before: Stage, move_users: Move
    ) -> None:
        stage = before._replace(core=run.make("core"))
        stage.projects.put("users", *_with_when_seen(EVERYBODY))

        assert stage.make_cores_tables().exit == 0
        ended = move_users(stage)

        assert ended.exit == 0, ended.said
        assert stage.core.rows("users") == _as_core_has(stage)

    def test_a_moment_is_the_same_in_databases_of_two_time_zones(
        self, before: Stage, move_users: Move
    ) -> None:
        zone = f"ALTER DATABASE {before.projects.name} SET TimeZone TO 'Asia/Tokyo'"
        before.projects.run(zone)
        before.projects.put("users", *_with_when_seen(EVERYBODY))

        ended = move_users(before)

        assert ended.exit == 0, ended.said
        assert before.core.rows("users") == _as_core_has(before)

    def test_it_says_who_is_there_and_nothing_that_is_theirs_alone(
        self, before: Stage, move_users: Move
    ) -> None:
        before.projects.put("users", *_with_when_seen(EVERYBODY))

        said = move_users(before).said

        assert said == (
            f"From {before.projects.name} to {before.core.name}.\n"
            """
kind     Users in today's app  Users at Core
-------  --------------------  -------------
agent    1                     1
person   2                     2
service  2                     2
all      5                     5

handle  kind     place in the colours  alarms  the same in every value
------  -------  --------------------  ------  -----------------------
agent   agent                          on      yes
ada     person   1                     on      yes
ben     person   3                     off     yes
board   service                        on      yes
tools   service                        on      yes

Moved.
"""
        )


class TestItCanBeRunAgain:
    def test_and_everybody_stays_as_they_are(
        self, before: Stage, move_users: Move
    ) -> None:
        before.projects.put("users", *_with_when_seen(EVERYBODY))
        first = move_users(before)
        users = before.core.rows("users")

        second = move_users(before)

        assert first.exit == 0, first.said
        assert second == first
        assert before.core.rows("users") == users

    def test_and_no_event_is_left_whose_number_is_given_out_a_second_time(
        self, before: Stage, move_users: Move
    ) -> None:
        before.projects.put("users", *_with_when_seen(EVERYBODY))
        _event(before.core)
        [last] = before.core.rows("app_events")

        assert move_users(before).exit == 0

        assert before.core.rows("app_events") == []
        _event(before.core)
        [following] = before.core.rows("app_events")
        assert following["id"] > last["id"]


class TestItLosesNobody:
    """Where Core has somebody whom today's app has not, nothing is changed."""

    @pytest.mark.parametrize(
        ("alone", "named"),
        [
            ([CLEO], "cleo (person)"),
            ([METER], "meter (service)"),
            ([METER, CLEO], "cleo (person), meter (service)"),
            ([ADA_AGAIN], "ada (person)"),
        ],
        ids=["a person", "a service user", "both", "somebody with a second id"],
    )
    def test_it_names_them(
        self, before: Stage, move_users: Move, alone: list[Row], named: str
    ) -> None:
        before.projects.put("users", *_with_when_seen(EVERYBODY))
        before.core.put("users", *alone)
        _event(before.core)
        cores = before.core.rows("users"), before.core.rows("app_events")

        ended = move_users(before)

        assert ended.exit == 1
        assert ended.said.splitlines()[1:] == [
            "",
            "Not moved: Core has somebody whom today's app has not by their id, and who"
            f" would be lost: {named}",
        ]
        assert (before.core.rows("users"), before.core.rows("app_events")) == cores

    def test_somebody_goes_by_the_line_that_the_page_puts_before_the_script(
        self, after: Stage, tmp_path: Path
    ) -> None:
        page = (MOVES.parent / "docs" / "data-moves.md").read_text()
        [command] = re.findall(
            r"^ *(sed -i .+ moves/users/new_owner\.sql)$", page, re.M
        )
        [line] = re.findall(r'"1i (.+)"', command)
        script = tmp_path / "users"
        shutil.copytree(MOVES / "users", script)
        whole = (script / "new_owner.sql").read_text()
        (script / "new_owner.sql").write_text(f"{line}\n{whole}")
        after.projects.put("users", *EVERYBODY)
        named = CLEO | {"handle": "their-handle"}
        after.core.put("users", named)

        ended = after.move(script, tmp_path)

        assert ended.exit == 0, ended.said
        assert after.core.rows("users") == _as_core_has(after, last_seen_at=None)

    def test_a_table_without_pilots_own_user_is_not_the_one_to_move(
        self, before: Stage, move_users: Move
    ) -> None:
        before.projects.put("users", ADA)
        users = before.core.rows("users")

        ended = move_users(before)

        assert ended.exit == 1
        assert "Not moved: today's app has no User for Pilot" in ended.said
        assert before.core.rows("users") == users


def test_a_failure_halfway_leaves_core_as_it_was_and_tells_nobodys_values(
    before: Stage, move_users: Move
) -> None:
    # Core refuses a service user with a last sign-in, and today's app did not.
    seen = BOARD | {"last_seen_at": SEEN["ada"], "name": "A name that nobody is told"}
    before.projects.put("users", *_with_when_seen([PILOT, ADA, BEN, TOOLS]), seen)
    before.core.put("users", ADA_AGAIN | {"id": ADA["id"], "name": "Ada, before"})
    _event(before.core)
    cores = before.core.rows("users"), before.core.rows("app_events")

    ended = move_users(before)

    assert ended.exit == 1
    assert ended.said.splitlines()[1:] == [
        "",
        'Not moved: new row for relation "users" violates check constraint'
        ' "ck_users_service"',
    ]
    assert (before.core.rows("users"), before.core.rows("app_events")) == cores


class TestCoresUsersPutBack:
    """Behind the first move, where Core's database was lost and today's app's was not.
    Today's app no longer has when somebody was last seen."""

    def test_in_a_database_made_anew(self, after: Stage, move_users: Move) -> None:
        after.projects.put("users", *EVERYBODY)

        ended = move_users(after)

        assert ended.exit == 0, ended.said
        assert after.core.rows("users") == _as_core_has(after, last_seen_at=None)

    def test_in_one_that_was_set_back(self, after: Stage, move_users: Move) -> None:
        after.projects.put("users", *EVERYBODY)
        # Pilot, and Ben, under the name, the place and the switch of an earlier day.
        after.core.run("DELETE FROM users")
        after.core.put("users", PILOT, BEN | {"name": "Benjamin", "alarms": True})
        _event(after.core)

        ended = move_users(after)

        assert ended.exit == 0, ended.said
        assert after.core.rows("users") == _as_core_has(after, last_seen_at=None)
        assert after.core.rows("app_events") == []

    def test_in_one_where_badges_stand(self, after: Stage, move_users: Move) -> None:
        """They go with the Users whom the script puts others in the place of. Each app sends
        its lists again at its start."""
        after.projects.put("users", *EVERYBODY)
        after.core.put("users", {**BEN, "name": "Benjamin"})
        after.core.put("sources", {"name": "projects/crew"})
        [source] = after.core.rows("sources")
        after.core.put(
            "badges",
            {"source_id": source["id"], "user_id": BEN["id"], "entry": "ships"},
        )

        ended = move_users(after)

        assert ended.exit == 0, ended.said
        assert after.core.rows("users") == _as_core_has(after, last_seen_at=None)
        assert after.core.rows("badges") == []
        assert after.core.rows("sources") == [source]
