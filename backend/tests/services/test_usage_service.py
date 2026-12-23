"""The usage service: the readings the fleet stream hands it, every poll's kept
with the usage endpoint's answer as DB decision 67 has them (assertions 274 and
709), one without figures passed over by everything but that, and the age of
the figures it holds (design 4 §6; F135.10)."""

import math
import threading
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import UsageReading, WindowShare
from app.models.reference import UsageWindow
from app.services.container import ServiceContainer
from app.services.controller_shapes import ControllerUsageReading
from app.services.usage_service import (
    READING_AGE,
    Usage,
    UsageService,
    WindowFigure,
    latest,
)
from tests.support.supervisor import LogWaiter, listening, metric_value, wait_until
from tests.support.usage_answers import usage_answer

USAGE_LOGGER = "app.services.usage_service"

TAKEN_AT = datetime(2026, 10, 8, 23, 40, tzinfo=UTC)
FIVE_HOUR_RESETS_AT = datetime(2026, 10, 9, 2, tzinfo=UTC)
WEEK_RESETS_AT = datetime(2026, 10, 9, 7, tzinfo=UTC)

NO_READING_YET = {
    "takenAt": None,
    "stale": True,
    "staleReason": "no-reading-yet",
    "windows": [],
}

MINUTE = timedelta(minutes=1)


def _reading(
    seven_day: float | None = 0.77,
    five_hour: float | None = 0.08,
    *,
    taken_at: datetime = TAKEN_AT,
    stale_reason: str | None = None,
    week_resets_at: datetime = WEEK_RESETS_AT,
    other_windows: dict[str, float] | None = None,
    answer: dict[str, Any] | None = None,
) -> ControllerUsageReading:
    """A reading as the controller serves it; stale with a reason; with
    `other_windows`, windows of codes Pilot does not know, after its own; with
    the endpoint's `answer`, or without the field, as a controller that sends
    none leaves it."""
    windows: list[dict[str, Any]] = []
    if five_hour is not None:
        windows.append(
            {
                "window": "five_hour",
                "share": five_hour,
                "resetsAt": FIVE_HOUR_RESETS_AT.isoformat(),
            }
        )
    if seven_day is not None:
        windows.append(
            {
                "window": "seven_day",
                "share": seven_day,
                "resetsAt": week_resets_at.isoformat(),
            }
        )
    for code, share in (other_windows or {}).items():
        windows.append(
            {"window": code, "share": share, "resetsAt": WEEK_RESETS_AT.isoformat()}
        )
    return ControllerUsageReading.model_validate(
        {
            "takenAt": taken_at.isoformat(),
            "stale": stale_reason is not None,
            "staleReason": stale_reason,
            "windows": windows,
            **({} if answer is None else {"answer": answer}),
        }
    )


def _no_figures_yet(answer: dict[str, Any]) -> ControllerUsageReading:
    """A reading of a controller that has read no figures since it started, the
    endpoint's `answer` one it cannot read."""
    return ControllerUsageReading.model_validate(
        {**NO_READING_YET, "staleReason": "endpoint-error", "answer": answer}
    )


def _usage(
    seven_day: float | None = 0.77,
    five_hour: float | None = 0.08,
    *,
    taken_at: datetime = TAKEN_AT,
    stale: bool = False,
) -> Usage:
    windows = {}
    if five_hour is not None:
        windows[UsageWindow.FIVE_HOUR] = WindowFigure(five_hour, FIVE_HOUR_RESETS_AT)
    if seven_day is not None:
        windows[UsageWindow.SEVEN_DAY] = WindowFigure(seven_day, WEEK_RESETS_AT)
    return Usage(taken_at, stale, windows)


def _count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(UsageReading)) or 0


type Row = tuple[datetime | None, bool, dict[str, Any] | None, float | None]


def _rows(db: Session) -> list[Row]:
    """The Usage Readings recorded, oldest first: when taken, whether stale, the
    answer, and the week's share, None with no such window."""
    return [
        (taken_at, stale, answer, share)
        for taken_at, stale, answer, share in db.execute(
            select(
                UsageReading.taken_at,
                UsageReading.stale,
                UsageReading.answer,
                WindowShare.share,
            )
            .outerjoin(
                WindowShare,
                (WindowShare.reading_id == UsageReading.id)
                & (WindowShare.window_code == UsageWindow.SEVEN_DAY),
            )
            .order_by(UsageReading.id)
        )
    ]


@pytest.fixture
def usage(container: ServiceContainer) -> UsageService:
    """A service of its own on the test's session: no reading held."""
    return UsageService(container=container)


@pytest.fixture
def usage_log() -> Generator[LogWaiter]:
    with listening(USAGE_LOGGER) as waiter:
        yield waiter


class TestUsageService:
    def test_latest_is_none_before_the_first_reading(
        self, usage: UsageService, session: Session
    ) -> None:
        assert latest(session) is None

    def test_a_first_reading_is_recorded_with_a_share_per_window(
        self, usage: UsageService, session: Session
    ) -> None:
        before = datetime.now(UTC)

        usage.receive(_reading())

        [reading] = session.scalars(select(UsageReading)).all()
        shares = session.scalars(
            select(WindowShare).where(WindowShare.reading_id == reading.id)
        ).all()
        assert (reading.taken_at, reading.stale) == (TAKEN_AT, False)
        assert reading.received_at >= before
        assert {(s.window_code, s.share, s.resets_at) for s in shares} == {
            (UsageWindow.FIVE_HOUR, 0.08, FIVE_HOUR_RESETS_AT),
            (UsageWindow.SEVEN_DAY, 0.77, WEEK_RESETS_AT),
        }
        assert latest(session) == _usage()

    @pytest.mark.parametrize(
        "without_figures",
        [
            NO_READING_YET,
            {**NO_READING_YET, "staleReason": "no-credential"},
            {
                "takenAt": TAKEN_AT.isoformat(),
                "stale": False,
                "staleReason": None,
                "windows": [],
            },
        ],
        ids=["no-reading-yet", "failing-before-an-answer", "answered-with-no-window"],
    )
    def test_a_reading_with_neither_figures_nor_an_answer_is_not_recorded(
        self,
        usage: UsageService,
        session: Session,
        usage_log: LogWaiter,
        without_figures: dict[str, Any],
    ) -> None:
        usage.receive(_reading(0.5))

        usage.receive(ControllerUsageReading.model_validate(without_figures))

        assert _count(session) == 1
        assert latest(session) == _usage(0.5)
        assert usage_log.matching(r"Usage reading without figures.*") == [
            "Usage reading without figures or an answer "
            f"({without_figures['staleReason']}): the latest recorded stands"
        ]

    def test_a_window_pilot_does_not_know_is_left_out(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        usage.receive(_reading(other_windows={"seven_day_opus": 0.3}))

        assert _count(session) == 1
        assert latest(session) == _usage()
        assert usage_log.matching(r"Usage window .*") == [
            "Usage window seven_day_opus is one Pilot does not know: left out"
        ]

    def test_a_reading_with_no_window_pilot_knows_is_one_without_figures(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        usage.receive(_reading(0.5))

        usage.receive(
            _reading(
                None,
                None,
                taken_at=TAKEN_AT + timedelta(minutes=10),
                other_windows={"seven_day_opus": 0.3},
            )
        )

        assert _count(session) == 1
        assert latest(session) == _usage(0.5)
        assert usage_log.matching(r"Usage reading without figures.*") == [
            "Usage reading without figures or an answer (None): "
            "the latest recorded stands"
        ]

    def test_a_stale_reason_pilot_does_not_know_is_the_logs(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        usage.receive(_reading())

        usage.receive(_reading(stale_reason="quota-endpoint-moved"))

        assert _count(session) == 2
        assert latest(session) == _usage(stale=True)
        assert len(usage_log.matching(r".*; stale \(quota-endpoint-moved\)")) == 1

    def test_a_reading_with_neither_before_the_first_records_none(
        self, usage: UsageService, session: Session
    ) -> None:
        usage.receive(ControllerUsageReading.model_validate(NO_READING_YET))

        assert latest(session) is None

    @pytest.mark.parametrize("answer", [None, usage_answer()], ids=["none", "one"])
    def test_a_poll_that_moves_its_taken_at_alone_is_recorded(
        self,
        usage: UsageService,
        session: Session,
        answer: dict[str, Any] | None,
    ) -> None:
        usage.receive(_reading(answer=answer))

        usage.receive(_reading(taken_at=TAKEN_AT + 10 * MINUTE, answer=answer))

        assert _rows(session) == [
            (TAKEN_AT, False, answer, 0.77),
            (TAKEN_AT + 10 * MINUTE, False, answer, 0.77),
        ]
        assert latest(session) == _usage(taken_at=TAKEN_AT + 10 * MINUTE)

    @pytest.mark.parametrize(
        "again",
        [
            _reading(),
            _reading(stale_reason="token-expired"),
            _reading(answer=usage_answer()),
            _reading(stale_reason="token-expired", answer=usage_answer()),
            _no_figures_yet({"error": "Heron is resting"}),
        ],
        ids=[
            "fresh",
            "stale",
            "with an answer",
            "stale, with an answer",
            "before any figures",
        ],
    )
    def test_a_reading_that_comes_again_is_not_recorded(
        self,
        usage: UsageService,
        session: Session,
        usage_log: LogWaiter,
        again: ControllerUsageReading,
    ) -> None:
        """As a connect's first frame, the second process of a roll and a poll
        that goes on failing bring one."""
        usage.receive(again)

        usage.receive(again)
        usage.receive(again)

        assert _count(session) == 1
        assert len(usage_log.matching(r".*: unchanged since the latest recorded")) == 2

    def test_why_a_reading_is_stale_is_nothing_new(
        self, usage: UsageService, session: Session
    ) -> None:
        usage.receive(_reading(stale_reason="token-expired"))

        usage.receive(_reading(stale_reason="rate-limited"))

        assert _count(session) == 1

    @pytest.mark.parametrize(
        ("changed", "recorded"),
        [
            (
                _reading(0.76, taken_at=TAKEN_AT + 10 * MINUTE),
                _usage(0.76, taken_at=TAKEN_AT + 10 * MINUTE),
            ),
            (
                _reading(five_hour=0.09, taken_at=TAKEN_AT + 10 * MINUTE),
                _usage(five_hour=0.09, taken_at=TAKEN_AT + 10 * MINUTE),
            ),
            (
                _reading(
                    taken_at=TAKEN_AT + 10 * MINUTE,
                    week_resets_at=WEEK_RESETS_AT + timedelta(days=7),
                ),
                Usage(
                    TAKEN_AT + 10 * MINUTE,
                    False,
                    {
                        UsageWindow.FIVE_HOUR: WindowFigure(0.08, FIVE_HOUR_RESETS_AT),
                        UsageWindow.SEVEN_DAY: WindowFigure(
                            0.77, WEEK_RESETS_AT + timedelta(days=7)
                        ),
                    },
                ),
            ),
            (
                _reading(five_hour=None, taken_at=TAKEN_AT + 10 * MINUTE),
                _usage(five_hour=None, taken_at=TAKEN_AT + 10 * MINUTE),
            ),
        ],
        ids=["a-lower-share", "a-higher-share", "a-reset-moved", "a-window-missing"],
    )
    def test_a_change_of_its_figures_is_recorded(
        self,
        usage: UsageService,
        session: Session,
        changed: ControllerUsageReading,
        recorded: Usage,
    ) -> None:
        usage.receive(_reading())

        usage.receive(changed)

        assert _count(session) == 2
        assert latest(session) == recorded

    def test_a_window_appearing_is_recorded(
        self, usage: UsageService, session: Session
    ) -> None:
        usage.receive(_reading(five_hour=None))

        usage.receive(_reading(taken_at=TAKEN_AT + timedelta(minutes=10)))

        assert _count(session) == 2
        assert latest(session) == _usage(taken_at=TAKEN_AT + timedelta(minutes=10))

    def test_going_stale_and_fresh_again_are_each_recorded(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        fresh_again_at = TAKEN_AT + timedelta(hours=8)
        usage.receive(_reading())

        usage.receive(_reading(stale_reason="token-expired"))
        stale = latest(session)
        usage.receive(_reading(taken_at=fresh_again_at))

        assert _count(session) == 3
        assert stale == _usage(stale=True)
        assert latest(session) == _usage(taken_at=fresh_again_at)
        # Why a reading is stale is the log's alone.
        stale_lines = usage_log.matching(
            r"Usage reading \d+ recorded, taken at 2026-10-08T23:40:00\+00:00, "
            r"without an answer: "
            r"five_hour 0\.08 to 2026-10-09T02:00:00\+00:00, seven_day 0\.77 "
            r"to 2026-10-09T07:00:00\+00:00; stale \(token-expired\)"
        )
        assert len(stale_lines) == 1

    def test_a_reading_older_than_the_latest_recorded_is_ignored(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        usage.receive(_reading())

        usage.receive(_reading(0.5, taken_at=TAKEN_AT - timedelta(minutes=10)))

        assert _count(session) == 1
        assert latest(session) == _usage()
        usage_log.wait_for(r"Usage reading taken at .*: older than .*, and ignored")

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            (usage_answer(40), usage_answer(41)),
            (None, usage_answer(40)),
            (usage_answer(40), None),
            # What `jsonb` holds tells them apart, where Python's `==` does not.
            ({"is_active": True}, {"is_active": 1}),
        ],
        ids=["another", "a first", "none", "a number for a boolean"],
    )
    def test_a_new_answer_beside_old_figures_is_recorded(
        self,
        usage: UsageService,
        session: Session,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
    ) -> None:
        usage.receive(_reading(answer=before))

        usage.receive(_reading(answer=after))

        assert _rows(session) == [
            (TAKEN_AT, False, before, 0.77),
            (TAKEN_AT, False, after, 0.77),
        ]

    def test_after_a_restart_the_first_reading_is_compared_with_the_last_recorded(
        self, container: ServiceContainer, session: Session
    ) -> None:
        UsageService(container=container).receive(_reading(answer=usage_answer()))
        restarted = UsageService(container=container)

        restarted.receive(_reading(answer=usage_answer()))
        unchanged = _count(session)
        restarted.receive(_reading(0.8, taken_at=TAKEN_AT + timedelta(hours=2)))

        assert unchanged == 1
        assert _count(session) == 2
        assert latest(session) == _usage(0.8, taken_at=TAKEN_AT + timedelta(hours=2))

    def test_two_processes_receiving_one_reading_record_it_once(
        self, committed_app: Flask
    ) -> None:
        # Two backends at once, each with its own fleet stream.
        container = committed_app.container
        receivers = [UsageService(container=container) for _ in range(2)]
        holder: Session = container.session_maker()()
        holder.execute(text("LOCK TABLE usage_readings IN EXCLUSIVE MODE"))
        threads = [
            threading.Thread(
                target=receiver.receive, args=(_reading(answer=usage_answer()),)
            )
            for receiver in receivers
        ]
        try:
            for thread in threads:
                thread.start()
            wait_until(lambda: _waiting_on_the_table(container) == 2, "both waiting")
        finally:
            holder.rollback()
            holder.close()
        for thread in threads:
            thread.join()

        with scoped_session(container) as db:
            assert _count(db) == 1

    def test_a_reading_is_stamped_received_once_it_holds_the_table(
        self, committed_app: Flask
    ) -> None:
        # A Quota Overrule's make holds the table so: an overrule's making and
        # a reading's receipt order as their commits.
        container = committed_app.container
        holder: Session = container.session_maker()()
        holder.execute(text("LOCK TABLE usage_readings IN SHARE MODE"))
        receiving = threading.Thread(
            target=UsageService(container=container).receive, args=(_reading(),)
        )
        try:
            receiving.start()
            wait_until(lambda: _waiting_on_the_table(container) == 1, "waiting")
            released = datetime.now(UTC)
        finally:
            holder.rollback()
            holder.close()
        receiving.join()

        with scoped_session(container) as db:
            received_at = db.scalars(select(UsageReading.received_at)).one()
        assert received_at > released


class TestAnswer:
    """The usage endpoint's answer, kept whole in its reading's row and shown
    nowhere else (F135.10; DB 274, 709)."""

    def test_the_records_usage_readings_5_to_9(
        self, usage: UsageService, session: Session
    ) -> None:
        """The sample instances of DB Usage: a stale repeat of an answer, fresh
        again, a poll that changed nothing, and two answers the controller could
        not read the windows from; none of them again where it is repeated."""
        ten_past_three = datetime(2026, 10, 14, 15, 10, tzinfo=UTC)
        morning = datetime(2026, 10, 15, 7, 40, tzinfo=UTC)
        usage.receive(
            _reading(0.41, 0.12, taken_at=ten_past_three, answer=usage_answer(41))
        )

        for _ in range(3):
            usage.receive(
                _reading(
                    0.41,
                    0.12,
                    taken_at=ten_past_three,
                    stale_reason="token-expired",
                    answer=usage_answer(41),
                )
            )
        for taken_at in (morning, morning + 10 * MINUTE):
            usage.receive(
                _reading(0.44, 0.09, taken_at=taken_at, answer=usage_answer(44))
            )
        for unread in ({"error": "Heron is resting"}, {"windows": "to come"}):
            for _ in range(2):
                usage.receive(
                    _reading(
                        0.44,
                        0.09,
                        taken_at=morning + 10 * MINUTE,
                        stale_reason="endpoint-error",
                        answer=unread,
                    )
                )

        assert _rows(session)[1:] == [
            (ten_past_three, True, usage_answer(41), 0.41),
            (morning, False, usage_answer(44), 0.44),
            (morning + 10 * MINUTE, False, usage_answer(44), 0.44),
            (morning + 10 * MINUTE, True, {"error": "Heron is resting"}, 0.44),
            (morning + 10 * MINUTE, True, {"windows": "to come"}, 0.44),
        ]

    @pytest.mark.parametrize("nul", ["\x00", "\ud83d"], ids=["a NUL", "a surrogate"])
    def test_a_character_jsonb_refuses_is_replaced_and_the_answer_is_kept_once(
        self, usage: UsageService, session: Session, nul: str
    ) -> None:
        answer = {f"li{nul}mits": [{"display_name": f"He{nul}ron", "percent": 12.5}]}
        for _ in range(3):
            usage.receive(_reading(answer=answer))

        assert _rows(session) == [
            (
                TAKEN_AT,
                False,
                {"li\ufffdmits": [{"display_name": "He\ufffdron", "percent": 12.5}]},
                0.77,
            )
        ]

    def test_an_answer_before_any_figures_is_recorded_with_no_taken_at(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        usage.receive(_no_figures_yet({"error": "Heron is resting"}))
        usage.receive(_no_figures_yet({"error": "Heron is away"}))

        assert _rows(session) == [
            (None, True, {"error": "Heron is resting"}, None),
            (None, True, {"error": "Heron is away"}, None),
        ]
        assert latest(session) is None
        assert (
            len(
                usage_log.matching(
                    r"Usage reading \d+ recorded, before any figures, with an answer: "
                    r"no figures; stale \(endpoint-error\)"
                )
            )
            == 2
        )

    @pytest.mark.parametrize("other", [None, {"seven_day_opus": 0.3}])
    def test_a_fresh_answer_with_no_window_is_recorded(
        self, usage: UsageService, session: Session, other: dict[str, float] | None
    ) -> None:
        usage.receive(_reading(0.5, answer=usage_answer(50)))

        usage.receive(
            _reading(
                None,
                None,
                taken_at=TAKEN_AT + 10 * MINUTE,
                other_windows=other,
                answer={"five_hour": None, "seven_day": None},
            )
        )

        assert _rows(session)[1:] == [
            (
                TAKEN_AT + 10 * MINUTE,
                False,
                {"five_hour": None, "seven_day": None},
                None,
            )
        ]
        assert latest(session) == _usage(0.5)

    def test_a_reading_older_than_the_last_figures_is_ignored_behind_one_without(
        self, usage: UsageService, session: Session
    ) -> None:
        """One without a `taken_at` has no age, and hides none before it."""
        usage.receive(_reading(0.9, taken_at=TAKEN_AT + 10 * MINUTE))
        usage.receive(_no_figures_yet({"error": "Heron is resting"}))

        usage.receive(_reading(0.5))

        assert _count(session) == 2
        assert latest(session) == _usage(0.9, taken_at=TAKEN_AT + 10 * MINUTE)

    def test_a_reading_without_figures_is_told_to_no_listener(
        self, usage: UsageService, session: Session
    ) -> None:
        told: list[int] = []
        usage.subscribe(lambda: told.append(_count(session)))

        usage.receive(_reading(answer=usage_answer()))
        usage.receive(_no_figures_yet({"error": "Heron is resting"}))
        usage.receive(_reading(None, None, taken_at=TAKEN_AT + MINUTE, answer={}))
        usage.receive(_reading(taken_at=TAKEN_AT + 10 * MINUTE))

        assert told == [1, 4]

    def test_the_log_says_that_an_answer_came_and_nothing_of_it(
        self, usage: UsageService, session: Session, usage_log: LogWaiter
    ) -> None:
        answer = {"spent": "Heron 12.75"}
        usage.receive(_reading(answer=answer))
        usage.receive(_reading(answer=answer))
        usage.receive(_reading(taken_at=TAKEN_AT - MINUTE, answer=answer))
        usage.receive(_reading(stale_reason="rate-limited", answer=answer))
        usage.receive(_reading(taken_at=TAKEN_AT + MINUTE))

        lines = usage_log.matching(r"(?s).*")
        assert len(lines) == 5
        assert [", with an answer" in line for line in lines] == [True] * 4 + [False]
        assert ", without an answer: " in lines[4]
        assert not any("Heron" in line or "spent" in line for line in lines)

    def test_a_statement_that_fails_shows_nothing_of_it(
        self, usage: UsageService, session: Session
    ) -> None:
        """SQLAlchemy writes a failed statement's parameters into its error,
        which the fleet consumer's loop logs."""
        session.execute(text("ALTER TABLE usage_readings RENAME answer TO gone"))

        with pytest.raises(ProgrammingError) as caught:
            usage.receive(_reading(answer={"spent": "Heron 12.75"}))

        assert "the usage endpoint's answer" in str(caught.value)
        assert "spent" not in str(caught.value)
        assert "Heron" not in str(caught.value)

    def test_the_reading_shows_nothing_of_it(self) -> None:
        reading = _reading(answer={"spent": "Heron 12.75"})

        assert "spent" not in repr(reading)


class TestReadingAge:
    def test_it_is_nan_before_a_reading_with_figures(self, usage: UsageService) -> None:
        usage.receive(ControllerUsageReading.model_validate(NO_READING_YET))

        assert math.isnan(metric_value(READING_AGE))

    def test_it_is_zero_while_the_reading_is_fresh(self, usage: UsageService) -> None:
        usage.receive(_reading(taken_at=datetime.now(UTC) - timedelta(hours=1)))

        assert metric_value(READING_AGE) == 0

    def test_while_stale_it_is_the_time_since_the_last_answer(
        self, usage: UsageService
    ) -> None:
        usage.receive(
            _reading(
                taken_at=datetime.now(UTC) - timedelta(hours=1),
                stale_reason="token-expired",
            )
        )

        assert 3600 <= metric_value(READING_AGE) < 3660

    def test_a_reading_without_figures_leaves_it_as_it_is(
        self, usage: UsageService
    ) -> None:
        usage.receive(
            _reading(
                taken_at=datetime.now(UTC) - timedelta(hours=1),
                stale_reason="token-expired",
            )
        )

        usage.receive(ControllerUsageReading.model_validate(NO_READING_YET))
        usage.receive(_no_figures_yet({"error": "Heron is resting"}))
        usage.receive(_reading(None, None, taken_at=datetime.now(UTC), answer={}))

        assert metric_value(READING_AGE) >= 3600

    def test_an_older_reading_leaves_it_as_it_is(self, usage: UsageService) -> None:
        taken_at = datetime.now(UTC) - timedelta(hours=1)
        usage.receive(_reading(taken_at=taken_at, stale_reason="token-expired"))

        usage.receive(_reading(taken_at=taken_at - timedelta(minutes=10)))

        assert metric_value(READING_AGE) >= 3600


def _waiting_on_the_table(container: ServiceContainer) -> int:
    with scoped_session(container) as db:
        return (
            db.scalar(
                text(
                    "SELECT count(*) FROM pg_locks l JOIN pg_class c"
                    " ON c.oid = l.relation"
                    " WHERE c.relname = 'usage_readings' AND NOT l.granted"
                )
            )
            or 0
        )
