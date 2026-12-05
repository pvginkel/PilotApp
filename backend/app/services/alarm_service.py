"""The alarms (F142; DB 238; DB decisions 70, 74 and 88): a notification of
its own for each condition that alarms, pushed to every browser of a
person's, alerting, online or not, while their switch is on, once the
condition has begun after they were last alerted of the conditions
(`User.alarm_seen_at`).

Two conditions alarm: the controller unreachable, once it has held
`outage_after_seconds` from its `since`, so that a shorter blip buzzes nobody
(F142.2), and the week's usage halt, at once. Which hold is the conditions
service's, by their codes; the five-hour halt and the store's update alarm
nobody. Each condition's push has its code as its `tag` and its title as its
text. The outage is each process's own and off at a start.

A person's `alarm_seen_at` only moves forward, and only an alarm push moves
it: to when the latest begun of the conditions it named began, whether a
browser took the push or not, so none of them is pushed again (DB 314). A
condition begun after that, while the push was in flight too, alerts in a
push of its own; one begun before it does not, among them an outage that
comes due after a week's halt begun later alerted. A condition's end pushes
nothing, and no push is sent only to close a notification. Nothing here reads
a person's pages: going offline, the switch and a browser's subscription write
nothing.

The reconcile is the one loop of the job `alarm`: each person with the switch
on and a browser subscribed, in their turn, pushed each condition due that
began after their `alarm_seen_at`. The conditions service asks for it at each
turn of a condition, STARTUP once, and the timer `alarm-due` when the
conditions due differ from those the last reconcile read, as they do once the
outage has held its time.

Every push carries what may stand on the person's devices, read after the
conditions it names were (DB 314, 642), and writes a line to the log once the
push services have answered it (F94.4).

A person's pushes take turns under an advisory lock, so that two processes
during a roll alert them once: the read, the push and the write in the turn's
one transaction (`advisory_turn`), so that it never waits on the pool for
another connection, the read let go before the push (`let_go`), so that
across it no row or table is locked.
"""

import logging
import threading
import uuid
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import exists, or_, select, update
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import PushSubscription, User
from app.models.reference import UserKind
from app.schemas.conditions import ConditionCode
from app.services.advisory_turn import advisory_turn, let_go, turn_key
from app.services.condition_service import ConditionService
from app.services.supervisor import LoopHandle, Supervisor
from app.services.web_push import Push, WebPushService

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

ALARM_JOB = "alarm"
ALARM_DUE_TIMER = "alarm-due"

ALARM_LOCK = 238
"""The first key of a person's alarm turn (`advisory_turn`); the second is
drawn from the person's id."""

ALARM_TITLE = "Pilot"

ALARM_TITLES: dict[ConditionCode, str] = {
    ConditionCode.OUTAGE: "The controller has been unreachable",
    ConditionCode.WEEK_HALT: "The week's usage halt",
}
"""The conditions that alarm, each by its title, its push's text."""

type _Due = tuple[tuple[ConditionCode, datetime], ...]
"""The conditions that alarm now, each with when it began, in the order they
began."""


class AlarmService:
    """Pushes each person each condition that alarms, begun since they were
    last alerted of the conditions."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        condition_service: ConditionService,
        web_push_service: WebPushService,
        base_url: str,
        outage_after_seconds: float,
    ) -> None:
        """Register the `alarm` job, whose reconcile runs at STARTUP, and the
        timer, and hear the conditions; where the deployment pushes nothing,
        none of them.

        Args:
            container: Gives each transaction its database session
            supervisor: Runs the reconciles and the timer
            condition_service: Says which conditions hold, and tells of each
                turn
            web_push_service: Pushes to a person's browsers; with no key,
                nothing alarms
            base_url: The app's public address, the push's `url`
            outage_after_seconds: How long the outage holds before it is due
        """
        self._container = container
        self._supervisor = supervisor
        self._conditions = condition_service
        self._web_push = web_push_service
        self._url = f"{base_url}/"
        self._outage_after = timedelta(seconds=outage_after_seconds)
        self._lock = threading.Lock()
        self._reconciled: _Due = ()
        if web_push_service.public_key is None:
            return
        supervisor.register_job(
            ALARM_JOB, needs_controller=False, reconcile=self._reconcile_at_startup
        )
        supervisor.register_timer(ALARM_DUE_TIMER, self.tick, needs_controller=False)
        condition_service.subscribe(self._start)

    def holding(self) -> dict[ConditionCode, datetime]:
        """The conditions that hold now, each with when it began to hold."""
        return {
            condition.code: condition.since
            for condition in self._conditions.conditions().conditions
        }

    def reconcile(self, handle: LoopHandle) -> None:
        """The loop `alarm`'s run: the alarms reconciled with the conditions
        that hold now (`reconcile_holding`)."""
        self.reconcile_holding(self.holding(), handle)

    def reconcile_holding(
        self, holding: Mapping[ConditionCode, datetime], handle: LoopHandle
    ) -> None:
        """With `holding` the conditions that hold, each since when: each
        person with the switch on and a browser subscribed, in their turn,
        pushed each condition due that began after their `alarm_seen_at`.
        Returns once each is, or when the loop is told to stop."""
        due = self._due(holding)
        with self._lock:
            self._reconciled = due
        if not due:
            return
        with scoped_session(self._container) as db:
            people = _alarmed(db)
        for person_id in people:
            if handle.stopping:
                return
            self._alarm(person_id, due)

    def tick(self, db: Session) -> None:
        """The timer `alarm-due`'s run: the reconcile asked for when the
        conditions due now differ from those the last reconcile read; one
        running already is left to finish."""
        due = self._due(self.holding())
        with self._lock:
            turned = due != self._reconciled
        if turned:
            self._start(again=False)

    def _reconcile_at_startup(self, db: Session) -> None:
        self._start()

    def _start(self, *, again: bool = True) -> None:
        # Again: a turn after the run's read is reconciled by a run after it.
        self._supervisor.start_loop(ALARM_JOB, self.reconcile, again=again)

    def _due(self, holding: Mapping[ConditionCode, datetime]) -> _Due:
        """The conditions of `holding` that alarm now, in the order they
        began."""
        now = datetime.now(UTC)
        alarming = [
            (condition, holding[condition])
            for condition in ALARM_TITLES
            if condition in holding
            and (
                condition is not ConditionCode.OUTAGE
                or now - holding[condition] >= self._outage_after
            )
        ]
        alarming.sort(key=lambda pair: pair[1])
        return tuple(alarming)

    def _alarm(self, person_id: uuid.UUID, due: _Due) -> None:
        with self._turn(person_id) as db:
            with let_go(db):
                person = db.get_one(User, person_id)
                seen = person.alarm_seen_at
                fresh = [
                    (condition, since)
                    for condition, since in due
                    if seen is None or since > seen
                ]
                if not person.alarms or not fresh:
                    return
                standing = self._container.standing_notification_service(
                    db=db
                ).may_stand(person_id)
            deliveries = self._web_push.push(
                person_id,
                [
                    Push(
                        title=ALARM_TITLE,
                        body=ALARM_TITLES[condition],
                        tag=condition.value,
                        url=self._url,
                        standing=standing,
                    )
                    for condition, _ in fresh
                ],
                db,
            )
            for (condition, _), delivery in zip(fresh, deliveries, strict=True):
                logger.info(
                    "Pushed the alarm %s to user %s: %s",
                    condition.value,
                    person_id,
                    delivery.line(),
                )
            _seen(db, person_id, fresh[-1][1])

    def _turn(self, person_id: uuid.UUID) -> AbstractContextManager[Session]:
        """The person's turn to be alarmed, until the block ends."""
        return advisory_turn(
            self._container.session_maker(), ALARM_LOCK, turn_key(person_id.bytes)
        )


def _alarmed(db: Session) -> Sequence[uuid.UUID]:
    """Each person with the switch on and a browser subscribed, in order;
    Pilot has no alarm (DB 238)."""
    return db.scalars(
        select(User.id)
        .where(
            User.kind_code == UserKind.PERSON,
            User.alarms.is_(True),
            exists().where(PushSubscription.user_id == User.id),
        )
        .order_by(User.id)
    ).all()


def _seen(db: Session, person_id: uuid.UUID, at: datetime) -> None:
    """The person alerted of every condition begun by `at`: their
    `alarm_seen_at` moved to it, unless it stands there or later."""
    db.execute(
        update(User)
        .where(
            User.id == person_id,
            or_(User.alarm_seen_at.is_(None), User.alarm_seen_at < at),
        )
        .values(alarm_seen_at=at)
    )
