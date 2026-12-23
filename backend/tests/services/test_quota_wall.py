"""Tests of the quota wall: its sign in a turn's own stream, the readings'
verdict on it, and the quota back (F135.3; the ruling on the wall; DB 232,
266; V24)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Turn, UsageReading, WindowShare
from app.models.reference import RecordKind, TurnCause, UsageWindow
from app.services import quota_wall
from app.services.container import ServiceContainer
from app.services.quota_wall import (
    Verdict,
    quota_back,
    shows_wall,
    turn_shows_wall,
    verdict,
)
from tests.support.fake_controller import raw_turn

AT = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)
"""A turn's end."""

LIMIT = "Weekly limit reached ∙ resets Jan 4, 12am"


def _event(
    status: str = "allowed",
    *,
    five_hour: str | None = "allowed",
    seven_day: str | None = "allowed",
    unified: bool = True,
) -> dict[str, Any]:
    """A `rate_limit_event` line in today's shape (design 4 §2): its windows'
    `status` as given, None leaving a window's out, as September's shape
    did; without `unified`, no `unifiedWindows` at all."""
    windows: dict[str, Any] = {
        "five_hour": {"utilization": 0.62, "resetsAt": 1893456000},
        "seven_day": {"utilization": 0.98, "resetsAt": 1893715200},
    }
    for window, window_status in (("five_hour", five_hour), ("seven_day", seven_day)):
        if window_status is not None:
            windows[window]["status"] = window_status
    info: dict[str, Any] = {
        "status": status,
        "resetsAt": 1893456000,
        "rateLimitType": "five_hour",
        "overageStatus": "rejected",
        "overageDisabledReason": "org_level_disabled",
        "isUsingOverage": False,
    }
    if unified:
        info["unifiedWindows"] = windows
    return {"type": "rate_limit_event", "rate_limit_info": info}


def _result(words: str, *, is_error: bool = True, status: int | None = None) -> Any:
    line: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": is_error,
        "result": words,
    }
    if status is not None:
        line["api_error_status"] = status
    return line


class TestShowsWall:
    @pytest.mark.parametrize(
        "line",
        [
            _event(seven_day="rejected"),
            _event(five_hour="rejected"),
            _event("rejected", unified=False),
            _result("API Error: 429", status=429),
            _result(LIMIT),
            _result("You've hit your limit · resets 3am (Europe/Amsterdam)"),
            _result("You've hit your weekly limit · resets 11am (Europe/Amsterdam)"),
            _result("Claude AI usage limit reached|1893715200"),
        ],
        ids=[
            "the week rejected",
            "the five hours rejected",
            "the event's own window rejected",
            "a 429",
            "a limit reached",
            "a limit hit",
            "the week's limit hit",
            "a usage limit reached",
        ],
    )
    def test_a_window_rejected_or_the_results_limit_error_shows_it(
        self, line: Any
    ) -> None:
        assert shows_wall(line)

    @pytest.mark.parametrize(
        "line",
        [
            _event(),
            _event(seven_day="allowed_warning"),
            _event(five_hour=None, seven_day=None),
            _event(unified=False),
            {"type": "rate_limit_event"},
            _result("The tests failed."),
            _result("Not found", status=404),
            _result(LIMIT, is_error=False, status=429),
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": LIMIT}]},
            },
            "not json",
            None,
        ],
        ids=[
            "the overage alone rejected",
            "a warning",
            "no window's status",
            "no window",
            "no info",
            "another error",
            "another status",
            "no error",
            "an assistant's words",
            "a blank line",
            "nothing",
        ],
    )
    def test_any_other_line_shows_none(self, line: Any) -> None:
        assert not shows_wall(line)

    def test_the_invented_turn_at_the_wall_shows_it_by_its_event_and_its_result(
        self,
    ) -> None:
        lines = [json.loads(line) for line in raw_turn("turn_wall")]

        assert [line["type"] for line in lines if shows_wall(line)] == [
            "rate_limit_event",
            "result",
        ]

    @pytest.mark.parametrize("name", ["turn_text", "turn_tool", "turn_subagent"])
    def test_the_invented_turns_that_end_well_show_none(self, name: Any) -> None:
        assert not any(shows_wall(json.loads(line)) for line in raw_turn(name))


def _turn(db: DbSession, run: models.Session, seq: int) -> Turn:
    turn = Turn(
        session_id=run.id,
        seq=seq,
        message="Rename the badge",
        started_at=AT,
        cause_code=TurnCause.BRIEF,
    )
    db.add(turn)
    db.flush()
    return turn


class TestTurnShowsWall:
    def test_it_reads_the_turns_own_claude_lines_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project_session: models.Session,
    ) -> None:
        records = container.session_record_service()
        first, second = (
            _turn(session, project_session, 1),
            _turn(session, project_session, 2),
        )
        offset = 0
        for turn, name in ((first, "turn_text"), (second, "turn_wall")):
            for line in raw_turn(name):
                offset += len(line) + 1
                if json.loads(line)["type"] == "stream_event":
                    # Never a record (DB 218).
                    continue
                records.append(
                    project_session.id,
                    RecordKind.CLAUDE,
                    payload=json.loads(line),
                    turn_id=turn.id,
                    raw_offset=offset,
                    controller_session="claude-1",
                )
        third = _turn(session, project_session, 3)
        records.append(
            project_session.id,
            RecordKind.SERVER,
            payload=_result(LIMIT),
            turn_id=third.id,
        )

        assert [
            turn_shows_wall(session, project_session.id, turn.id)
            for turn in (first, second, third)
        ] == [False, True, False]

    def test_it_reads_every_page_of_a_turns_events(
        self,
        session: DbSession,
        container: ServiceContainer,
        project_session: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A long turn gives an event at each point a window moves (design 4
        §2): the one that turns a window to rejected comes after them."""
        monkeypatch.setattr(quota_wall, "_PAGE", 2)
        turn = _turn(session, project_session, 1)
        records = container.session_record_service()
        lines = [_event(), _event(), _event(), _event(seven_day="rejected")]
        for offset, line in enumerate(lines, start=1):
            records.append(
                project_session.id,
                RecordKind.CLAUDE,
                payload=line,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session="claude-1",
            )

        assert turn_shows_wall(session, project_session.id, turn.id)


def _reading(
    db: DbSession,
    received_at: datetime,
    *,
    week: float | None,
    five_hour: float | None = 0.1,
    stale: bool = False,
    resets_at: datetime | None = None,
) -> None:
    """A Usage Reading received at `received_at` with these shares, None
    leaving a window out, each window's reset at `resets_at`, a day after it by
    default; with neither, one recorded for the usage endpoint's answer alone."""
    reading = UsageReading(
        taken_at=received_at,
        received_at=received_at,
        stale=stale,
        answer={"note": "Heron"},
    )
    db.add(reading)
    db.flush()
    db.add_all(
        WindowShare(
            reading_id=reading.id,
            window_code=window,
            share=share,
            resets_at=resets_at or received_at + timedelta(days=1),
        )
        for window, share in (
            (UsageWindow.SEVEN_DAY, week),
            (UsageWindow.FIVE_HOUR, five_hour),
        )
        if share is not None
    )
    db.flush()


MINUTE = timedelta(minutes=1)

UNDECIDED, CONFIRMED, MISSED = Verdict.UNDECIDED, Verdict.CONFIRMED, Verdict.MISSED


class TestVerdict:
    """The reading at the turn's end, the latest received by then, or one after
    it through the first fresh one confirms the wall at a window's share at or
    over 1, or that fresh one at a window's drop since the end; the fresh one
    decides it."""

    @pytest.mark.parametrize(
        ("readings", "says"),
        [
            ([], UNDECIDED),
            ([(-MINUTE, 1.0, 0.1)], CONFIRMED),
            ([(timedelta(0), 1.02, 0.1)], CONFIRMED),
            ([(-MINUTE, 0.5, 1.0)], CONFIRMED),
            ([(-MINUTE, 0.95, 0.1)], UNDECIDED),
            ([(-MINUTE, 0.95, 0.1), (MINUTE, 1.0, 0.1)], CONFIRMED),
            ([(MINUTE, 1.0, 0.1)], CONFIRMED),
            ([(-MINUTE, 0.95, 0.1), (MINUTE, 0.96, 0.1)], MISSED),
            (
                [(-MINUTE, 0.95, 0.1), (MINUTE, 0.96, 0.1), (2 * MINUTE, 1.0, 0.1)],
                MISSED,
            ),
            ([(-2 * MINUTE, 1.0, 0.1), (-MINUTE, 0.5, 0.1)], UNDECIDED),
        ],
        ids=[
            "no reading",
            "at its end",
            "received at its end",
            "the five hours at its end",
            "undecided",
            "the next one",
            "the first one after none",
            "missed",
            "a later one counts not",
            "an earlier one counts not",
        ],
    )
    def test_the_reading_at_the_end_or_the_next_one_decides(
        self,
        session: DbSession,
        readings: list[tuple[timedelta, float, float]],
        says: Verdict,
    ) -> None:
        for offset, week, five_hour in readings:
            _reading(session, AT + offset, week=week, five_hour=five_hour)

        assert verdict(session, AT) == says

    @pytest.mark.parametrize(
        ("after", "says"),
        [
            ([(0.95, 0.4, True)], UNDECIDED),
            ([(0.95, 0.4, True), (0.95, 0.4, True)], UNDECIDED),
            ([(0.3, 0.1, True)], UNDECIDED),
            ([(0.95, None, True)], UNDECIDED),
            ([(1.0, 0.4, True)], CONFIRMED),
            ([(0.95, 0.4, True), (0.95, 0.4, False)], MISSED),
            ([(0.95, 0.4, True), (1.0, 0.4, False)], CONFIRMED),
            ([(1.0, 0.4, True), (0.96, 0.4, False)], CONFIRMED),
            ([(0.95, 0.4, True), (0.96, 0.4, False), (1.0, 0.4, True)], MISSED),
        ],
        ids=[
            "a stale one",
            "two stale ones",
            "a stale one lower",
            "a stale one with no five-hour window",
            "a stale one at the wall",
            "a fresh one after a stale one",
            "a fresh one at the wall after a stale one",
            "a stale one at the wall and a fresh one under it",
            "a stale one at the wall after the fresh one",
        ],
    )
    def test_a_stale_reading_confirms_a_wall_and_never_decides_it_missed(
        self,
        session: DbSession,
        after: list[tuple[float, float | None, bool]],
        says: Verdict,
    ) -> None:
        _reading(session, AT - MINUTE, week=0.95, five_hour=0.4)
        for nth, (week, five_hour, stale) in enumerate(after, start=1):
            _reading(
                session, AT + nth * MINUTE, week=week, five_hour=five_hour, stale=stale
            )

        assert verdict(session, AT) == says

    @pytest.mark.parametrize(
        ("at_end", "fresh", "says"),
        [
            ((0.95, 0.4), (0.02, 0.4), CONFIRMED),
            ((0.95, 0.4), (0.96, 0.1), CONFIRMED),
            ((0.95, 0.4), (0.96, None), CONFIRMED),
            ((0.95, 0.4), (0.95, 0.4), MISSED),
            ((0.95, None), (0.96, 0.1), MISSED),
            ((0.95, 0.4), (None, 0.4), MISSED),
        ],
        ids=[
            "the week",
            "the five hours",
            "the five hours, none open",
            "neither",
            "the five hours, newly open",
            "the week, left out",
        ],
    )
    def test_a_window_that_dropped_by_the_fresh_reading_confirms_the_wall(
        self,
        session: DbSession,
        at_end: tuple[float, float | None],
        fresh: tuple[float | None, float | None],
        says: Verdict,
    ) -> None:
        """The quota is back, as after a turn that died shortly before the
        week's reset, no reading having shown the wall."""
        _reading(session, AT - MINUTE, week=at_end[0], five_hour=at_end[1])
        _reading(session, AT + MINUTE, week=0.95, five_hour=0.4, stale=True)
        _reading(session, AT + 2 * MINUTE, week=fresh[0], five_hour=fresh[1])

        assert verdict(session, AT) == says

    @pytest.mark.parametrize(
        ("readings", "says"),
        [
            ([(-2, 1.0, 0.4), (-1, None, None)], CONFIRMED),
            ([(-1, 0.95, 0.4), (1, None, None)], UNDECIDED),
            ([(-1, 0.95, None), (1, None, None)], UNDECIDED),
            ([(1, None, None)], UNDECIDED),
            ([(-1, 0.95, 0.4), (1, None, None), (2, 0.96, 0.4)], MISSED),
            ([(-1, 0.95, 0.4), (1, None, None), (2, 1.0, 0.4)], CONFIRMED),
            ([(-2, 0.95, 0.4), (-1, None, None), (1, 0.02, 0.4)], CONFIRMED),
            ([(-2, 0.95, 0.4), (-1, None, None), (1, 0.96, 0.4)], MISSED),
        ],
        ids=[
            "at the end, the one before it at the wall",
            "after the end",
            "after the end, no five-hour window before it",
            "after the end, none before it",
            "after the end, then one that misses it",
            "after the end, then one at the wall",
            "at the end, then a drop since the one before it",
            "at the end, then no drop",
        ],
    )
    def test_a_reading_without_figures_counts_not(
        self,
        session: DbSession,
        readings: list[tuple[int, float | None, float | None]],
        says: Verdict,
    ) -> None:
        """A fresh one: the usage endpoint answered with neither window."""
        for minutes, week, five_hour in readings:
            _reading(session, AT + minutes * MINUTE, week=week, five_hour=five_hour)

        assert verdict(session, AT) == says

    def test_a_drop_after_the_deciding_reading_counts_not(
        self, session: DbSession
    ) -> None:
        _reading(session, AT - MINUTE, week=0.95)
        _reading(session, AT + MINUTE, week=0.96)
        _reading(session, AT + 2 * MINUTE, week=0.02)

        assert verdict(session, AT) == MISSED


class TestQuotaBack:
    def test_with_no_reading_yet_nothing_is_out(self, session: DbSession) -> None:
        assert quota_back(session)

    @pytest.mark.parametrize(
        ("week", "five_hour", "back"),
        [(0.99, 0.98, True), (1.0, 0.1, False), (0.5, 1.02, False)],
    )
    def test_a_window_at_or_over_its_whole_quota_holds_it_out(
        self, session: DbSession, week: float, five_hour: float, back: bool
    ) -> None:
        now = datetime.now(UTC)
        _reading(session, now - MINUTE, week=1.0, five_hour=1.0)
        _reading(session, now, week=week, five_hour=five_hour)

        assert quota_back(session) is back

    def test_a_reading_without_figures_brings_none_back(
        self, session: DbSession
    ) -> None:
        now = datetime.now(UTC)
        _reading(session, now - MINUTE, week=1.0)
        _reading(session, now, week=None, five_hour=None)

        assert not quota_back(session)

    @pytest.mark.parametrize(
        ("reset_ago", "back"),
        [(timedelta(seconds=30), False), (timedelta(minutes=2), True)],
    )
    def test_a_stale_window_counts_reset_a_minute_past_its_reset(
        self, session: DbSession, reset_ago: timedelta, back: bool
    ) -> None:
        """F135.8; DB 266."""
        now = datetime.now(UTC)
        _reading(
            session,
            now - timedelta(hours=1),
            week=1.0,
            five_hour=1.0,
            stale=True,
            resets_at=now - reset_ago,
        )

        assert quota_back(session) is back
