"""The upkeep sweep: one timer over the environments Pilot may stop, each of
its rules run when due (design 6 decision 5; F171.3)."""

from datetime import timedelta

import pytest
from flask import Flask
from sqlalchemy.orm import Session

from app.services.environment_upkeep import (
    UPKEEP_RULE_RUNS_TOTAL,
    UPKEEP_TIMER,
    EnvironmentUpkeep,
)
from tests.support.environments import environment_row, reported_environment
from tests.support.supervisor import Supervise, listening, metric_value


class _Clock:
    """Seconds that move only when the test moves them."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def upkeep(app: Flask, supervise: Supervise, clock: _Clock) -> EnvironmentUpkeep:
    return EnvironmentUpkeep(supervise(app.container)[0], clock=clock)


class TestEnvironmentUpkeep:
    def test_it_is_a_timer_that_needs_the_controller(
        self, app: Flask, supervise: Supervise
    ) -> None:
        supervisor, coordinator = supervise(app.container, controller_configured=False)
        EnvironmentUpkeep(supervisor)

        with listening("app.services.supervisor") as log:
            coordinator.fire_startup()

        assert log.matching(r"No controller configured.*") == [
            "No controller configured (CONTROLLER_URL unset): the jobs and timers "
            f"that need one do not start ({UPKEEP_TIMER})"
        ]

    def test_its_rules_run_in_the_order_they_registered(
        self, upkeep: EnvironmentUpkeep, session: Session
    ) -> None:
        ran: list[str] = []
        upkeep.register_rule("first", lambda db: ran.append("first"))
        upkeep.register_rule(
            "second", lambda db: ran.append("second"), every=timedelta(minutes=5)
        )
        upkeep.register_rule("third", lambda db: ran.append("third"))

        upkeep.run(session)

        assert ran == ["first", "second", "third"]

    def test_a_rule_with_no_interval_runs_at_every_round(
        self, upkeep: EnvironmentUpkeep, session: Session
    ) -> None:
        ran: list[str] = []
        upkeep.register_rule("claim", lambda db: ran.append("claim"))

        for _ in range(3):
            upkeep.run(session)

        assert ran == ["claim"] * 3

    def test_a_rule_with_an_interval_runs_at_the_first_round_then_once_it_passed(
        self, upkeep: EnvironmentUpkeep, clock: _Clock, session: Session
    ) -> None:
        ran: list[float] = []
        upkeep.register_rule(
            "idle", lambda db: ran.append(clock.now), every=timedelta(minutes=5)
        )

        for now in (0.0, 10.0, 299.0, 300.0, 310.0, 600.0):
            clock.now = now
            upkeep.run(session)

        assert ran == [0.0, 300.0, 600.0]

    def test_a_rule_that_raises_is_rolled_back_and_counted_and_the_rest_run(
        self, upkeep: EnvironmentUpkeep, session: Session
    ) -> None:
        def raises(db: Session) -> None:
            reported_environment(db, "env-b")
            raise RuntimeError("the rule failed")

        upkeep.register_rule("a", lambda db: reported_environment(db, "env-a"))
        upkeep.register_rule("b", raises)
        upkeep.register_rule("c", lambda db: reported_environment(db, "env-c"))
        errors = metric_value(UPKEEP_RULE_RUNS_TOTAL, rule="b", outcome="error")
        oks = metric_value(UPKEEP_RULE_RUNS_TOTAL, rule="c", outcome="ok")

        with listening("app.services.environment_upkeep") as log:
            upkeep.run(session)

        assert environment_row(session, "env-a") is not None
        assert environment_row(session, "env-b") is None
        assert environment_row(session, "env-c") is not None
        assert log.matching(r"Upkeep rule .* raised") == ["Upkeep rule b raised"]
        assert metric_value(UPKEEP_RULE_RUNS_TOTAL, rule="b", outcome="error") == (
            errors + 1
        )
        assert metric_value(UPKEEP_RULE_RUNS_TOTAL, rule="c", outcome="ok") == oks + 1

    def test_a_rule_that_raised_waits_out_its_interval(
        self, upkeep: EnvironmentUpkeep, clock: _Clock, session: Session
    ) -> None:
        ran: list[float] = []

        def raises(db: Session) -> None:
            ran.append(clock.now)
            raise RuntimeError("the rule failed")

        upkeep.register_rule("idle", raises, every=timedelta(minutes=5))

        for now in (0.0, 10.0, 300.0):
            clock.now = now
            upkeep.run(session)

        assert ran == [0.0, 300.0]
