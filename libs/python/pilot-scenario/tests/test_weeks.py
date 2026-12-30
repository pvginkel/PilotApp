"""The weeks: a scenario of four quota weeks whose moments are times of the
calendar, all of it Pilot's, with no word of the workflow (F122.4), holding
what a view over time draws and neither other scenario has."""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import fields, is_dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pilot_scenario import WEEKS, Builder
from pilot_scenario.history import ZONE
from pilot_scenario.weeks import COOK, DAYS, MENDER, SPAN

THURSDAY = date(2026, 11, 26)
"""The day its first week begins on in the tests' build."""

WORKFLOW = {"slice", "stage", "phase"}


def _words(part: Any) -> Iterator[str]:
    if isinstance(part, str):
        for word in re.findall(r"[A-Z]?[a-z]+|[A-Z]+", part):
            yield word.lower()
    elif isinstance(part, tuple):
        for each in part:
            yield from _words(each)
    elif is_dataclass(part):
        for field in fields(part):
            yield from _words(getattr(part, field.name))


def _builder(first: date = THURSDAY) -> Builder:
    return Builder.starting(WEEKS, datetime.combine(first, datetime.min.time(), ZONE))


def _completed(builder: Builder) -> list[datetime]:
    """When each Call completed, in the history's zone."""
    return [
        datetime.fromisoformat(call["completed_at"]).astimezone(ZONE)
        for publication in builder.publications()
        for call in publication["calls"]
    ]


class TestItsWorld:
    def test_it_is_the_dev_seeds_world_with_no_word_of_the_workflow(self) -> None:
        assert WEEKS.people == ("ada", "ben")
        assert WEEKS.projects == ("recipe-box", "bike-log")
        assert {
            word for word in _words(WEEKS) if word.removesuffix("s") in WORKFLOW
        } == set()

    def test_it_is_all_pilots_so_that_its_projects_hold_it_whole(self) -> None:
        for session in WEEKS.sessions:
            assert session.ran is not None, session.name
            assert session.person is None and session.group is None
            assert session.ran.project in WEEKS.projects
            assert len(session.launches) == len(session.ran.turns)

    def test_errands_jobs_and_chats(self) -> None:
        runs = _builder().runs()

        assert Counter((run.project, run.kind) for run in runs) == {
            ("recipe-box", "work"): 20,
            ("bike-log", "work"): 20,
            ("recipe-box", "job"): 4,
            ("bike-log", "chat"): 4,
        }
        assert sum(len(run.turns) for run in runs) == 204
        assert Counter(unit.role for unit in WEEKS.units) == {COOK: 20, MENDER: 20}


class TestItsCalendar:
    def test_each_week_holds_the_same_five_days_at_the_same_hours(self) -> None:
        completed = _completed(_builder())

        assert len(completed) == 408
        assert WEEKS.weeks == SPAN == 4
        assert {at.date() for at in completed} == {
            THURSDAY + timedelta(days=week * 7 + day)
            for week in range(SPAN)
            for day in DAYS
        }
        assert Counter(at.hour for at in completed) == {9: 120, 11: 160, 14: 120, 16: 8}

    def test_its_days_and_hours_hold_over_a_change_of_the_clock(self) -> None:
        """The clock goes back on 25 October 2026, inside this build."""
        builder = _builder(date(2026, 10, 8))
        completed = _completed(builder)

        assert Counter(at.hour for at in completed) == {9: 120, 11: 160, 14: 120, 16: 8}
        assert {at.weekday() for at in completed} == {0, 1, 2, 4, 5}
        assert {at.utcoffset() for at in completed} == {
            timedelta(hours=2),
            timedelta(hours=1),
        }
        # A file's lines have the same times, in UTC.
        said = datetime.fromisoformat(
            builder.publications()[0]["calls"][0]["completed_at"]
        )
        stamped = said.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        assert f'"{stamped}"'.encode() in builder.files()[0].content

    def test_a_chat_waits_for_minutes_in_a_day_and_over_its_nights(self) -> None:
        chat = next(run for run in _builder().runs() if run.kind == "chat")
        waits = [
            (later.sent_at - earlier.ended_at, earlier.sent_at.date())
            for earlier, later in zip(chat.turns, chat.turns[1:], strict=False)
        ]

        assert len(chat.turns) == 40
        assert sum(wait >= timedelta(hours=1) for wait, _ in waits) == 4
        assert (
            sum(timedelta(minutes=5) <= wait < timedelta(hours=1) for wait, _ in waits)
            == 15
        )
        assert {turn.author for turn in chat.turns} == {"ada", "ben"}
        assert chat.turns[0].words == "Question 1: Which bike needs oil next?"
        assert len({turn.words for turn in chat.turns}) == 40
