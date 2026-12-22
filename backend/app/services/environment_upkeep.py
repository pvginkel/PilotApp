"""The upkeep sweep: one timer over the environments Pilot may stop, a rule
per kind of environment (design 6 decision 5; F171.3):

| Kind | Rule |
|---|---|
| the store | never stopped; restarted when its images drift (`StoreRefresh`) |
| under Pilot's claim: the pool's, and one started by name (F86.9), exempt or not | the claim's stop (`ClaimStop`) |
| any other managed by another client, or exempt | never touched |
| any other running one Pilot does not hold | the idle stop (`IdleStop`) |

Each rule registers itself on the sweep when built, before STARTUP, with how
often it runs: the claim's stop at every tick, the idle stop every few
minutes, the store's refresh every hour. A round runs the rules due, in registration order, each on the
timer's database session; a rule that raises is rolled back, logged and
counted, and the rules after it still run.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from prometheus_client import Counter
from sqlalchemy.orm import Session

from app.services.supervisor import Supervisor, TimerRun

logger = logging.getLogger(__name__)

UPKEEP_TIMER = "environment-upkeep"

UPKEEP_RULE_RUNS_TOTAL = Counter(
    "pilot_environment_upkeep_rule_runs_total",
    "Runs of each rule of the upkeep sweep, by outcome: ok, or error when the run raised",
    ["rule", "outcome"],
)


@dataclass
class _Rule:
    name: str
    run: TimerRun
    every: float | None
    due_at: float | None = None
    """The clock's reading at which it next runs; None before its first run
    and for a rule run at every tick."""


class EnvironmentUpkeep:
    """Runs the rules of the upkeep sweep on the supervisor's tick."""

    def __init__(
        self, supervisor: Supervisor, clock: Callable[[], float] = time.perf_counter
    ) -> None:
        """Register the sweep's timer.

        Args:
            supervisor: Runs the sweep on its tick
            clock: Seconds on a clock that only moves forward, which the
                rules' cadence is read on
        """
        self._clock = clock
        self._rules: list[_Rule] = []
        supervisor.register_timer(UPKEEP_TIMER, self.run, needs_controller=True)

    def register_rule(
        self, rule: str, run: TimerRun, *, every: timedelta | None = None
    ) -> None:
        """Register a rule before STARTUP: run at the sweep's first round,
        then once `every` has passed, or at every round without it."""
        seconds = None if every is None else every.total_seconds()
        self._rules.append(_Rule(rule, run, seconds))

    def run(self, db: Session) -> None:
        """One round: every rule that is due."""
        for rule in self._rules:
            now = self._clock()
            if rule.due_at is not None and now < rule.due_at:
                continue
            if rule.every is not None:
                rule.due_at = now + rule.every
            try:
                rule.run(db)
                db.commit()
            except Exception:
                db.rollback()
                UPKEEP_RULE_RUNS_TOTAL.labels(rule=rule.name, outcome="error").inc()
                logger.exception("Upkeep rule %s raised", rule.name)
            else:
                UPKEEP_RULE_RUNS_TOTAL.labels(rule=rule.name, outcome="ok").inc()
