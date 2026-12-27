"""The `halted:` line a work item's turn ends on where its run stopped halfway
(F135.3, F141.3; D379 to D381): which lines of a last message open on it,
which of them name a usage limit, and the reset they give."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.models.reference import RecordKind
from app.services.container import ServiceContainer
from app.services.halted_line import (
    ended_on,
    halted_lines,
    named_reset,
    names_limit,
)
from app.services.session_record_service import SessionRecordService
from tests.support.uses import turn_end

LIMIT = (
    "halted: P3 — the account's usage limit, resets 2026-12-24T11:00:00+01:00:"
    " You've hit your weekly limit"
)


class TestHaltedLines:
    @pytest.mark.parametrize(
        "line",
        [
            "halted: before P3",
            "Halted: before P3",
            "HALTED: before P3",
            "  halted: before P3",
            "**halted: before P3**",
            "**Halted:** before P3",
            "**halted**: before P3",
            "_halted_: before P3",
            "`halted: before P3`",
            "> halted: before P3",
            "> **halted:** before P3",
            "- halted: before P3",
            "* `halted: before P3`",
            "1. halted: before P3",
            "### halted: before P3",
            "halted:",
        ],
    )
    def test_a_line_that_opens_on_the_word_is_one(self, line: str) -> None:
        assert halted_lines(line) == (line,)

    @pytest.mark.parametrize(
        "line",
        [
            "Slice 007 is halted: a usage halt began",
            "The loop printed `halted: before P3` and ended",
            "Slice 007 halted before P2's review, because a usage halt began",
            "Nothing halted: it is done",
            "unhalted: before P3",
            "halted before P3: the usage halt began",
            "Done.",
            "",
        ],
    )
    def test_the_word_inside_a_sentence_or_none_at_all_is_none(self, line: str) -> None:
        assert halted_lines(line) == ()

    def test_any_line_of_the_message_counts_in_order(self) -> None:
        message = (
            f"Two phases of five are merged.\n\n{LIMIT}\n\n"
            "```\nhalted: before P3\n```\nThe topic branch is `topic/badges`."
        )

        assert halted_lines(message) == (LIMIT, "halted: before P3")

    def test_a_turn_that_ended_with_no_text_ended_on_none(self) -> None:
        assert halted_lines(None) == ()


class TestNamesLimit:
    @pytest.mark.parametrize(
        ("lines", "named"),
        [
            ((LIMIT,), True),
            ((LIMIT.replace("'", "’"),), True),
            (("halted: P3 — the account's usage limit, no reset time read: …",), True),
            (("halted: at the third badge", LIMIT), True),
            (("halted: before P3",), False),
            (("halted: before P3, for the usage halt",), False),
            ((), False),
        ],
    )
    def test_it_is_the_workflows_words_for_one(
        self, lines: tuple[str, ...], named: bool
    ) -> None:
        assert names_limit(lines) is named


class TestNamedReset:
    @pytest.mark.parametrize(
        "time",
        [
            "2026-12-24T11:00+01:00",
            "2026-12-24T11:00:00+01:00",
            "2026-12-24T11:00:00.000+01:00",
            "2026-12-24T10:00Z",
            "2026-12-24T04:30-05:30",
        ],
    )
    @pytest.mark.parametrize(
        "after",
        [
            ": You've hit your weekly limit",
            "; the topic branch is `topic/badges`.",
            ". Nothing is deployed.",
            "**",
            "",
        ],
    )
    def test_it_is_the_time_the_line_gives_whatever_follows_on_it(
        self, time: str, after: str
    ) -> None:
        line = f"halted: P3 — the account's usage limit, resets {time}{after}"

        assert named_reset([line]) == datetime(2026, 12, 24, 10, tzinfo=UTC)

    @pytest.mark.parametrize(
        "line",
        [
            "halted: P3 — the account's usage limit, no reset time read: the limit",
            "halted: P3 — the account's usage limit, resets 11am: the limit",
            "halted: P3 — the account's usage limit, resets 2026-12-24T11:00: no offset",
            "halted: P3 — the account's usage limit, resets 2026-12-32T11:00Z: no day",
            "halted: P3 — the account's usage limit, resets 0001-01-01T00:00+01:00: no",
            "halted: P3, which resets 2026-12-24T11:00+01:00",
        ],
    )
    def test_a_line_that_gives_none_or_none_that_can_be_read_names_none(
        self, line: str
    ) -> None:
        assert named_reset([line]) is None

    def test_of_more_than_one_it_is_the_last_to_come(self) -> None:
        lines = [
            LIMIT,
            LIMIT.replace("12-24T11", "12-25T09"),
            LIMIT.replace("12-24T11", "12-24T12"),
        ]

        assert named_reset(lines) == datetime(2026, 12, 25, 8, tzinfo=UTC)
        assert named_reset([]) is None


class TestEndedOn:
    def _ended(
        self,
        db: DbSession,
        container: ServiceContainer,
        run: models.Session,
        result: str | None,
        offset: int,
    ) -> None:
        """The Session's next turn ended on `result`, its `result` record as
        the relay writes it."""
        turn = turn_end(db, run).turn
        SessionRecordService(
            db, container.session_stream_service(), container.session_uses()
        ).append(
            run.id,
            RecordKind.RESULT,
            payload={"outcome": "success", "isError": False, "result": result},
            turn_id=turn.id,
            raw_offset=offset,
            controller_session="claude-1",
        )

    def test_it_reads_the_latest_turns_last_message_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        self._ended(session, container, project_session, "halted: before P3", 1)
        halted = ended_on(session, project_session.id)
        self._ended(session, container, project_session, "All phases are merged.", 2)

        assert halted == ("halted: before P3",)
        assert ended_on(session, project_session.id) == ()

    def test_a_turn_with_no_text_and_a_session_with_no_turn_ended_on_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project_session: models.Session,
    ) -> None:
        self._ended(session, container, project_session, None, 1)

        assert ended_on(session, project_session.id) == ()
        assert ended_on(session, uuid.uuid4()) == ()
