"""The usage readings the fleet consumer records from the fleet stream (design 4
§6; DB 274). Each test runs it as the supervisor does, on a database of its
own, against the fake controller."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select

from app.database import scoped_session
from app.models import UsageReading, WindowShare
from app.models.reference import UsageWindow
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.usage_service import READING_AGE
from tests.services.fleet_consumer.support import Consume
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import LogWaiter, metric_value, wait_until

TAKEN_AT = datetime(2026, 10, 8, 23, 40, tzinfo=UTC)
WEEK_RESETS_AT = datetime(2026, 10, 9, 7, tzinfo=UTC)

type Recorded = tuple[datetime | None, bool, dict[UsageWindow, float]]


def _readings(container: ServiceContainer) -> list[Recorded]:
    """The Usage Readings recorded, oldest first: when taken, whether stale,
    and each window's share."""
    with scoped_session(container) as db:
        readings = db.scalars(select(UsageReading).order_by(UsageReading.id)).all()
        shares = db.scalars(select(WindowShare)).all()
        return [
            (
                reading.taken_at,
                reading.stale,
                {s.window_code: s.share for s in shares if s.reading_id == reading.id},
            )
            for reading in readings
        ]


def _answers(container: ServiceContainer) -> list[dict[str, Any] | None]:
    """The answer of each Usage Reading recorded, oldest first."""
    with scoped_session(container) as db:
        return list(db.scalars(select(UsageReading.answer).order_by(UsageReading.id)))


def _recorded(container: ServiceContainer, count: int) -> list[Recorded]:
    """Wait until `count` readings are recorded; the readings."""
    wait_until(lambda: len(_readings(container)) >= count, f"{count} recorded")
    return _readings(container)


class TestUsageReadings:
    def test_the_connects_seed_is_recorded_and_the_route_is_not_read(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        fake_controller.usage(five_hour=0.08, seven_day=0.77, taken_at=TAKEN_AT)

        consume()

        assert _recorded(committed_app.container, 1) == [
            (
                TAKEN_AT,
                False,
                {UsageWindow.FIVE_HOUR: 0.08, UsageWindow.SEVEN_DAY: 0.77},
            )
        ]
        assert "GET /usage" not in fake_controller.calls
        # The service holds a reading once its record has committed.
        wait_until(lambda: metric_value(READING_AGE) == 0, "held")

    def test_every_poll_is_recorded_and_its_age_read(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
    ) -> None:
        container = committed_app.container
        consume()
        week = UsageWindow.SEVEN_DAY

        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT)
        _recorded(container, 1)
        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT + timedelta(minutes=10))
        _recorded(container, 2)
        fake_controller.usage_stale("token-expired")
        _recorded(container, 3)
        # The service holds a reading once its record has committed.
        wait_until(lambda: metric_value(READING_AGE) != 0, "stale held")
        stale_age = metric_value(READING_AGE)
        fake_controller.usage(seven_day=0.85, taken_at=TAKEN_AT + timedelta(minutes=20))

        assert _recorded(container, 4) == [
            (TAKEN_AT, False, {week: 0.9}),
            (TAKEN_AT + timedelta(minutes=10), False, {week: 0.9}),
            (TAKEN_AT + timedelta(minutes=10), True, {week: 0.9}),
            (TAKEN_AT + timedelta(minutes=20), False, {week: 0.85}),
        ]
        assert (
            stale_age
            >= (datetime.now(UTC) - (TAKEN_AT + timedelta(minutes=10))).total_seconds()
            - 60
        )
        wait_until(lambda: metric_value(READING_AGE) == 0, "fresh again")

    def test_a_restarted_controllers_seed_leaves_the_latest_as_it_is(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        week = UsageWindow.SEVEN_DAY
        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT)
        consume(backoff=(0.1, 0.2))
        _recorded(container, 1)

        fake_controller.controller_restarted()

        fleet_log.wait_for(r"Fleet stream connected.*", count=2)
        fleet_log.wait_for(
            r"Usage reading without figures or an answer \(no-reading-yet\): "
            r"the latest recorded stands"
        )
        # An answer it cannot read is kept, and leaves the figures' age alone.
        fake_controller.usage_unreadable({"error": "Heron is resting"})
        _recorded(container, 2)
        assert metric_value(READING_AGE) == 0
        fake_controller.usage(seven_day=0.9, taken_at=TAKEN_AT + timedelta(hours=1))

        assert _recorded(container, 3) == [
            (TAKEN_AT, False, {week: 0.9}),
            (None, True, {}),
            (TAKEN_AT + timedelta(hours=1), False, {week: 0.9}),
        ]
        assert _answers(container) == [None, {"error": "Heron is resting"}, None]

    def test_an_answer_jsonb_refuses_is_kept_once_and_the_stream_stays_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        consume()

        for polls in range(3):
            fake_controller.usage_unreadable({"li\x00mits": "He\x00ron"})
            _recorded(container, 1)
            fleet_log.wait_for(
                r"Usage reading before any figures, with an answer: "
                r"unchanged since the latest recorded",
                count=polls,
            )

        assert _answers(container) == [{"li\ufffdmits": "He\ufffdron"}]
        assert fleet_log.matching(r"Loop fleet raised.*") == []
        assert len(fleet_log.matching(r"Fleet stream connected.*")) == 1

    def test_a_reconnects_seed_is_compared_with_the_last_recorded(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        week = UsageWindow.SEVEN_DAY
        fake_controller.usage(seven_day=0.5, taken_at=TAKEN_AT)
        consume(backoff=(0.5, 1.0))
        _recorded(container, 1)

        # Changed while the stream is down: the reconnect's seed brings it.
        fake_controller.drop_streams()
        fake_controller.usage(seven_day=0.6, taken_at=TAKEN_AT + timedelta(minutes=10))
        missed = _recorded(container, 2)
        # Unchanged since: the next reconnect's seed records nothing.
        fake_controller.drop_streams()
        fleet_log.wait_for(r"Usage reading taken at .*: unchanged since .*")
        fake_controller.usage(seven_day=0.7, taken_at=TAKEN_AT + timedelta(minutes=20))

        assert missed[1] == (TAKEN_AT + timedelta(minutes=10), False, {week: 0.6})
        assert [shares[week] for _, _, shares in _recorded(container, 3)] == [
            0.5,
            0.6,
            0.7,
        ]

    @pytest.mark.parametrize(
        ("seeded_at", "recorded_shares"),
        [
            (TAKEN_AT, [0.5, 0.6]),
            (TAKEN_AT + timedelta(minutes=10), [0.5, 0.5, 0.6]),
        ],
        ids=["the-last-recorded", "a-poll-missed"],
    )
    def test_after_a_restart_the_seed_is_compared_with_the_last_recorded(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
        seeded_at: datetime,
        recorded_shares: list[float],
    ) -> None:
        # The process before this one recorded the poll taken at TAKEN_AT.
        container = committed_app.container
        with scoped_session(container) as db:
            reading = UsageReading(taken_at=TAKEN_AT, received_at=TAKEN_AT, stale=False)
            db.add(reading)
            db.flush()
            db.add(
                WindowShare(
                    reading_id=reading.id,
                    window_code=UsageWindow.SEVEN_DAY,
                    share=0.5,
                    resets_at=WEEK_RESETS_AT,
                )
            )
        fake_controller.usage(
            seven_day=0.5,
            seven_day_resets_at=WEEK_RESETS_AT,
            taken_at=seeded_at,
        )

        consume()
        fleet_log.wait_for(r"Usage reading (\d+ recorded|taken at .*: unchanged).*")
        fake_controller.usage(seven_day=0.6, taken_at=TAKEN_AT + timedelta(hours=2))

        recorded = _recorded(container, len(recorded_shares))
        assert [shares[UsageWindow.SEVEN_DAY] for _, _, shares in recorded] == (
            recorded_shares
        )

    def test_a_reading_pilot_reads_in_part_leaves_the_stream_up(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        consume: Consume,
        fleet_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        week = UsageWindow.SEVEN_DAY
        fake_controller.usage(
            seven_day=0.5, other_windows={"seven_day_opus": 0.3}, taken_at=TAKEN_AT
        )
        consume()
        _recorded(container, 1)

        fake_controller.usage_stale("quota-endpoint-moved")
        recorded = _recorded(container, 2)
        fake_controller.usage(
            other_windows={"seven_day_opus": 0.4},
            taken_at=TAKEN_AT + timedelta(minutes=20),
        )
        fleet_log.wait_for(r"Usage reading without figures or an answer \(None\): .*")

        assert recorded == [
            (TAKEN_AT, False, {week: 0.5}),
            (TAKEN_AT, True, {week: 0.5}),
        ]
        assert _readings(container) == recorded
        assert len(fleet_log.matching(r".*; stale \(quota-endpoint-moved\)")) == 1
        assert fleet_log.matching(r"Loop fleet raised.*") == []
        assert len(fleet_log.matching(r"Fleet stream connected.*")) == 1
        assert not container.controller_outage().holds
