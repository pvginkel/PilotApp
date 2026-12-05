"""The alarms (F142, F147; DB 238; DB decisions 70, 74 and 88): a
notification of its own for each condition that alarms, under the
condition's `tag`, pushed to every browser of a person's, online or not,
when it has begun since they were last alerted of the conditions and their
switch is on, on the fake push service.

The halts are proven one step in from the conditions service, the reconcile
driven with them holding by their codes; the wiring from the conditions
service with the outage and the store's update. Every test is on a database
of its own: a person's turn is an advisory lock on a connection of its own,
which reads committed rows alone."""

import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import ANY, patch

import pytest
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import AppPage, PushSubscription, StoreUpdate, User
from app.models.reference import UserKind
from app.schemas.conditions import ConditionCode
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.alarm_service import ALARM_JOB, ALARM_LOCK, AlarmService
from app.services.condition_service import ConditionService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_push_service import FakePush, FakeSubscription
from app.services.push_subscription_service import PushSubscriptionService
from app.services.supervisor import LoopHandle, Supervisor
from app.services.web_push import WEB_PUSH_SENDS_TOTAL, PushOutcome, WebPushService
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.fake_push_service import ServedFakePushService
from tests.support.locks import (
    holding_connections,
    in_thread,
    lock_waits,
    pool_capacity,
    turn_holders,
)
from tests.support.store_updates import hold, lift
from tests.support.supervisor import (
    LogWaiter,
    Supervise,
    listening,
    metric_value,
    wait_until,
)

LOGGER = "app.services.alarm_service"
SUPERVISOR_LOGGER = "app.services.supervisor"
LONG_AGO = timedelta(hours=1)
OUTAGE = "The controller has been unreachable"
WEEK = "The week's usage halt"
TEXTS = {ConditionCode.OUTAGE: OUTAGE, ConditionCode.WEEK_HALT: WEEK}
QUESTION = "```question id=Q1\n```\n"
TAGS = {ConditionCode.OUTAGE: "outage", ConditionCode.WEEK_HALT: "week_halt"}
"""Each alarm's `tag`, the condition's code: what a device closes it by."""


@dataclass(frozen=True)
class _Built:
    service: AlarmService
    outage: ControllerOutage
    supervisor: Supervisor
    coordinator: LifecycleCoordinator


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def container(committed_app: Flask) -> ServiceContainer:
    """The committed app's container, with Ada, Ben and Cal."""
    container: ServiceContainer = committed_app.container
    with scoped_session(container):
        data = container.test_data_service()
        data.person("ada", "Ada Example")
        data.person("ben", "Ben Example")
        data.person("cal", "Cal Example")
    return container


@pytest.fixture
def browsers(
    container: ServiceContainer,
    fake_push_service: ServedFakePushService,
    web_push_service: WebPushService,
) -> dict[str, FakeSubscription]:
    """A browser of Ada's and one of Ben's, each subscribed; Cal has none."""
    return {
        handle: _subscribe(container, fake_push_service, web_push_service, handle)
        for handle in ("ada", "ben")
    }


@pytest.fixture
def log() -> Iterator[LogWaiter]:
    with listening(SUPERVISOR_LOGGER) as waiter:
        yield waiter


def _service(
    container: ServiceContainer,
    supervise: Supervise,
    web_push_service: WebPushService,
    *,
    outage_after_seconds: float = 300.0,
) -> _Built:
    """The alarms on a supervisor of their own, hearing a conditions service
    on an outage of its own."""
    supervisor, coordinator = supervise(container, controller_configured=False)
    outage = ControllerOutage()
    service = AlarmService(
        container=container,
        supervisor=supervisor,
        condition_service=ConditionService(
            container,
            supervisor,
            outage,
            container.usage_halts(),
            container.sse_connection_manager(),
        ),
        web_push_service=web_push_service,
        base_url=container.config().baseurl,
        outage_after_seconds=outage_after_seconds,
    )
    return _Built(service, outage, supervisor, coordinator)


def _started(built: _Built, log: LogWaiter) -> None:
    """STARTUP fired, and its reconcile ended, so that the loops asked for
    start."""
    built.coordinator.fire_startup()
    log.wait_for(rf"Loop {ALARM_JOB} ended")


def _reconcile(
    service: AlarmService, holding: Mapping[ConditionCode, datetime]
) -> None:
    service.reconcile_holding(holding, LoopHandle("test"))


def _now() -> datetime:
    return datetime.now(UTC)


def _person(db: Session, handle: str) -> User:
    return db.scalars(select(User).where(User.handle == handle)).one()


def _subscribe(
    container: ServiceContainer,
    fake: ServedFakePushService,
    web_push_service: WebPushService,
    handle: str,
) -> FakeSubscription:
    """A browser of the person's, subscribed as their switch subscribes it."""
    browser = fake.browser(web_push_service.public_key or "")
    with scoped_session(container) as db:
        PushSubscriptionService(db).subscribe(
            _person(db, handle),
            browser.endpoint,
            browser.keys.p256dh,
            browser.keys.auth,
        )
    return browser


def _switch(container: ServiceContainer, handle: str, *, on: bool) -> None:
    """The person's alarms switch turned, as their profile turns it."""
    with scoped_session(container) as db:
        container.notification_settings_service().switch_alarms(_person(db, handle), on)


def _online(container: ServiceContainer, handle: str, *, beat_at: datetime) -> None:
    """A page of the person's, its beat `beat_at`, committed."""
    with scoped_session(container) as db:
        db.add(AppPage(user_id=_person(db, handle).id, beat_at=beat_at))


def _seen_at(container: ServiceContainer, handle: str) -> datetime | None:
    with scoped_session(container) as db:
        return _person(db, handle).alarm_seen_at


def _seen(container: ServiceContainer) -> dict[str, datetime]:
    """Each User's `alarm_seen_at`, by handle, of those that have one."""
    with scoped_session(container) as db:
        return {
            handle: seen
            for handle, seen in db.execute(
                select(User.handle, User.alarm_seen_at).where(
                    User.alarm_seen_at.is_not(None)
                )
            )
            if seen is not None
        }


def _alarm(container: ServiceContainer, condition: ConditionCode) -> FakePush:
    """The alarm push of `condition`, as the browser decrypts it, with
    whatever list of what may stand (`TestAlarmServiceStanding` reads it)."""
    return FakePush(
        title="Pilot",
        body=TEXTS[condition],
        tag=TAGS[condition],
        url=f"{container.config().baseurl}/",
        renotify=True,
        urgency="high",
        ttl=86400,
        read_at=ANY,
        standing=ANY,
    )


def _pushes(fake: ServedFakePushService, browser: FakeSubscription) -> list[FakePush]:
    return fake.pushes(browser.endpoint)


class TestAlarmServiceHolding:
    def test_none_holds_while_the_controller_answers(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
    ) -> None:
        built = _service(container, supervise, web_push_service)

        assert built.service.holding() == {}

    def test_the_outage_holds_by_its_code_from_its_turn_on(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
    ) -> None:
        built = _service(container, supervise, web_push_service)

        built.outage.call_unanswered()

        assert built.service.holding() == {ConditionCode.OUTAGE: built.outage.since}

    def test_the_stores_update_holds_by_its_code_from_its_made_at(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
    ) -> None:
        built = _service(container, supervise, web_push_service)
        with scoped_session(container) as db:
            made_at = hold(db).made_at

        assert built.service.holding() == {ConditionCode.STORE_UPDATE: made_at}


class TestAlarmServiceStanding:
    def test_each_alarm_carries_what_may_stand_read_after_its_conditions(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        with scoped_session(container) as db:
            data = container.test_data_service()
            project = data.project(
                InventedProjectCreateSchema.model_validate(
                    {"members": ["ada"], "name": "Camp"}
                )
            )
            tent = data.item(
                project.id, "question", "Which tent?", QUESTION, by_pilot=True
            ).id
            read = db.scalar(select(func.clock_timestamp()))
        assert read is not None
        built = _service(container, supervise, web_push_service)
        since = _now()

        _reconcile(
            built.service,
            {
                ConditionCode.OUTAGE: since - LONG_AGO,
                ConditionCode.WEEK_HALT: since,
            },
        )

        outage, week = _pushes(fake_push_service, browsers["ada"])
        assert outage.standing == (str(tent), "week_halt", "outage")
        assert (week.standing, week.read_at) == (outage.standing, outage.read_at)
        assert datetime.fromisoformat(outage.read_at) > read
        assert {
            push.standing for push in _pushes(fake_push_service, browsers["ben"])
        } == {("week_halt", "outage")}


class TestAlarmServiceLog:
    def test_each_alarm_writes_a_line_with_each_browsers_host_and_answer(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        _switch(container, "ben", on=False)
        gone = _subscribe(container, fake_push_service, web_push_service, "ada")
        fake_push_service.fail(gone.endpoint, "gone")
        with scoped_session(container) as db:
            ada = _person(db, "ada").id
        host = fake_push_service.url.removeprefix("http://")
        built = _service(container, supervise, web_push_service)

        with caplog.at_level(logging.INFO, logger=LOGGER):
            _reconcile(built.service, {ConditionCode.WEEK_HALT: _now()})

        assert [
            record.getMessage() for record in caplog.records if record.name == LOGGER
        ] == [f"Pushed the alarm week_halt to user {ada}: {host} sent, {host} gone"]


class TestAlarmServiceReconcile:
    def test_the_weeks_halt_alerts_every_browser_of_each_person_with_the_switch_on(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        desktop = _subscribe(container, fake_push_service, web_push_service, "ada")
        _switch(container, "ben", on=False)
        built = _service(container, supervise, web_push_service)
        since = _now()

        _reconcile(built.service, {ConditionCode.WEEK_HALT: since})

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _pushes(fake_push_service, desktop) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _pushes(fake_push_service, browsers["ben"]) == []
        # Ben with the switch off, Cal with no browser, and Pilot: none.
        assert _seen(container) == {"ada": since}

    @pytest.mark.parametrize(
        "condition", [ConditionCode.FIVE_HOUR_HALT, ConditionCode.STORE_UPDATE]
    )
    def test_the_five_hour_halt_and_the_stores_update_alarm_nobody(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        condition: ConditionCode,
    ) -> None:
        built = _service(container, supervise, web_push_service)

        _reconcile(built.service, {condition: _now() - LONG_AGO})

        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen(container) == {}

    def test_a_condition_they_were_alerted_of_is_not_pushed_again(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        built = _service(container, supervise, web_push_service)
        holding = {ConditionCode.WEEK_HALT: _now()}
        _reconcile(built.service, holding)

        _reconcile(built.service, holding)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]

    @pytest.mark.parametrize(
        ("outage_age", "week_age", "first", "latest"),
        [
            pytest.param(
                2,
                1,
                ConditionCode.OUTAGE,
                ConditionCode.WEEK_HALT,
                id="the-weeks-halt-latest",
            ),
            pytest.param(
                1,
                2,
                ConditionCode.WEEK_HALT,
                ConditionCode.OUTAGE,
                id="the-outage-latest",
            ),
        ],
    )
    def test_each_condition_due_is_a_notification_of_its_own_in_the_order_begun(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        outage_age: int,
        week_age: int,
        first: ConditionCode,
        latest: ConditionCode,
    ) -> None:
        """Each under its own `tag`, its text its title; the five-hour halt
        and the store's update, begun last, count for nothing."""
        built = _service(container, supervise, web_push_service)
        now = _now()
        began = {
            ConditionCode.OUTAGE: now - outage_age * LONG_AGO,
            ConditionCode.WEEK_HALT: now - week_age * LONG_AGO,
        }

        _reconcile(
            built.service,
            {
                **began,
                ConditionCode.FIVE_HOUR_HALT: now,
                ConditionCode.STORE_UPDATE: now,
            },
        )

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, first),
            _alarm(container, latest),
        ]
        assert _seen_at(container, "ada") == began[latest]

    def test_a_condition_begun_after_alerts_alone(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """The week's halt, alerted already, is not pushed again beside it."""
        built = _service(container, supervise, web_push_service)
        week = _now() - 2 * LONG_AGO
        outage = _now() - LONG_AGO
        _reconcile(built.service, {ConditionCode.WEEK_HALT: week})

        _reconcile(
            built.service,
            {ConditionCode.WEEK_HALT: week, ConditionCode.OUTAGE: outage},
        )

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT),
            _alarm(container, ConditionCode.OUTAGE),
        ]
        assert _seen_at(container, "ada") == outage

    def test_an_outage_begun_before_the_last_alert_does_not_alarm_when_due_after(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """One `alarm_seen_at` serves both conditions (238): the outage began
        before the week's halt that alerted, and comes due on a service whose
        wait it has held."""
        built = _service(container, supervise, web_push_service)
        holding = {
            ConditionCode.OUTAGE: _now() - timedelta(seconds=60),
            ConditionCode.WEEK_HALT: _now(),
        }
        _reconcile(built.service, holding)
        came_due = _service(
            container, supervise, web_push_service, outage_after_seconds=0
        )

        _reconcile(came_due.service, holding)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _seen_at(container, "ada") == holding[ConditionCode.WEEK_HALT]

    def test_a_conditions_end_pushes_nothing(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        built = _service(container, supervise, web_push_service)
        week = _now() - 2 * LONG_AGO
        outage = _now() - LONG_AGO
        _reconcile(
            built.service,
            {ConditionCode.WEEK_HALT: week, ConditionCode.OUTAGE: outage},
        )

        _reconcile(built.service, {ConditionCode.WEEK_HALT: week})
        _reconcile(built.service, {})

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT),
            _alarm(container, ConditionCode.OUTAGE),
        ]

    @pytest.mark.parametrize(("seconds", "due"), [(299, False), (301, True)])
    def test_the_outage_is_due_once_it_has_held_its_time(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        seconds: int,
        due: bool,
    ) -> None:
        built = _service(
            container, supervise, web_push_service, outage_after_seconds=300
        )

        _reconcile(
            built.service,
            {ConditionCode.OUTAGE: _now() - timedelta(seconds=seconds)},
        )

        assert _pushes(fake_push_service, browsers["ada"]) == (
            [_alarm(container, ConditionCode.OUTAGE)] if due else []
        )
        assert (_seen_at(container, "ada") is not None) is due

    def test_a_condition_begun_while_a_push_was_in_flight_alerts_after_it(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        built = _service(container, supervise, web_push_service, outage_after_seconds=0)
        week = _now() - LONG_AGO
        begun: list[datetime] = []
        fake_push_service.on_push = lambda: begun.append(_now())
        _reconcile(built.service, {ConditionCode.WEEK_HALT: week})

        _reconcile(
            built.service,
            {ConditionCode.WEEK_HALT: week, ConditionCode.OUTAGE: begun[0]},
        )

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT),
            _alarm(container, ConditionCode.OUTAGE),
        ]

    def test_pilot_has_no_alarm(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        browser = fake_push_service.browser(web_push_service.public_key or "")
        with scoped_session(container) as db:
            pilot = db.scalars(
                select(User).where(User.kind_code == UserKind.AGENT)
            ).one()
            db.add(
                PushSubscription(
                    user_id=pilot.id,
                    endpoint=browser.endpoint,
                    p256dh=browser.keys.p256dh,
                    auth=browser.keys.auth,
                )
            )
        built = _service(container, supervise, web_push_service)

        _reconcile(built.service, {ConditionCode.WEEK_HALT: _now()})

        assert _pushes(fake_push_service, browser) == []
        assert _seen(container) == {}


class TestAlarmServiceOnline:
    @pytest.mark.parametrize(
        "beat_age",
        [
            pytest.param(0, id="a-page-that-counts"),
            pytest.param(95, id="a-page-expired-and-not-yet-swept"),
        ],
    )
    def test_a_person_online_is_pushed_as_one_offline(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        beat_age: int,
    ) -> None:
        """Their page on a browser they never subscribed holds nothing back,
        and its last beat counts as no alert."""
        _online(container, "ada", beat_at=_now() - timedelta(seconds=beat_age))
        built = _service(container, supervise, web_push_service)
        since = _now() - LONG_AGO

        _reconcile(built.service, {ConditionCode.WEEK_HALT: since})

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _seen(container) == {"ada": since, "ben": since}


class TestAlarmServiceSwitch:
    def test_off_pushes_no_alarm(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        _switch(container, "ada", on=False)
        built = _service(container, supervise, web_push_service)

        _reconcile(built.service, {ConditionCode.WEEK_HALT: _now()})

        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen_at(container, "ada") is None

    def test_on_again_alarms_what_began_after_the_last_alert_at_the_next_reconcile(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """Turning the switch writes nothing: the week's halt, alerted before
        it went off, is not pushed again, and the outage begun while it was
        off is."""
        built = _service(container, supervise, web_push_service)
        week = _now() - 2 * LONG_AGO
        outage = _now() - LONG_AGO
        holding = {ConditionCode.WEEK_HALT: week, ConditionCode.OUTAGE: outage}
        _reconcile(built.service, {ConditionCode.WEEK_HALT: week})
        _switch(container, "ada", on=False)
        _reconcile(built.service, holding)
        _switch(container, "ada", on=True)
        assert _seen_at(container, "ada") == week

        _reconcile(built.service, holding)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT),
            _alarm(container, ConditionCode.OUTAGE),
        ]
        assert _seen_at(container, "ada") == outage


class TestAlarmServiceSubscription:
    def test_a_browser_subscribed_while_a_condition_holds_alarms_at_the_next_reconcile(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """The subscription writes nothing; Ada, alerted already, is not
        pushed again."""
        built = _service(container, supervise, web_push_service)
        holding = {ConditionCode.WEEK_HALT: _now()}
        _reconcile(built.service, holding)
        cal = _subscribe(container, fake_push_service, web_push_service, "cal")
        assert _seen_at(container, "cal") is None

        _reconcile(built.service, holding)

        assert _pushes(fake_push_service, cal) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]


class TestAlarmServiceFailures:
    def test_a_push_no_browser_took_is_not_pushed_again(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """The web push service logs and counts the refusal."""
        fake_push_service.fail(browsers["ada"].endpoint, "refused")
        built = _service(container, supervise, web_push_service)
        holding = {ConditionCode.WEEK_HALT: _now()}
        refused = metric_value(WEB_PUSH_SENDS_TOTAL, outcome=PushOutcome.REFUSED)
        _reconcile(built.service, holding)
        fake_push_service.fail(browsers["ada"].endpoint, None)

        _reconcile(built.service, holding)

        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen_at(container, "ada") == holding[ConditionCode.WEEK_HALT]
        assert (
            metric_value(WEB_PUSH_SENDS_TOTAL, outcome=PushOutcome.REFUSED)
            == refused + 1
        )


class TestAlarmServiceConditions:
    def test_each_turn_of_the_outage_asks_for_the_reconcile(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
        log: LogWaiter,
    ) -> None:
        built = _service(container, supervise, web_push_service)
        _started(built, log)
        asked = (ALARM_JOB, built.service.reconcile, {"again": True})

        def reconciles() -> int:
            return [
                (call.args[0], call.args[1], call.kwargs)
                for call in start.call_args_list
            ].count(asked)

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            # Each turn is told on the conditions' loop.
            built.outage.call_unanswered()
            wait_until(lambda: reconciles() == 1, "the turn on's reconcile asked")
            built.outage.probe_answered()
            wait_until(lambda: reconciles() == 2, "the turn off's reconcile asked")

        assert reconciles() == 2

    def test_startup_asks_for_the_reconcile(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
        log: LogWaiter,
    ) -> None:
        built = _service(container, supervise, web_push_service)

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            # The reconcile runs on the supervisor's startup thread.
            _started(built, log)

        assert [(call.args[0], call.args[1]) for call in start.call_args_list] == [
            (ALARM_JOB, built.service.reconcile)
        ]

    def test_a_blip_buzzes_nobody(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        built = _service(container, supervise, web_push_service)

        built.outage.call_unanswered()
        built.service.reconcile(LoopHandle("test"))
        built.outage.probe_answered()
        built.service.reconcile(LoopHandle("test"))

        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen(container) == {}

    def test_the_outage_alarms_once_it_held_its_time_and_its_end_pushes_nothing(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        built = _service(
            container, supervise, web_push_service, outage_after_seconds=0.3
        )
        _started(built, log)

        built.outage.call_unanswered()
        since = built.outage.since
        assert since is not None

        wait_until(
            lambda: _seen_at(container, "ada") == since,
            "the outage's alarm pushed and its showing written",
        )
        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.OUTAGE)
        ]
        assert _now() - since >= timedelta(seconds=0.3)

        built.outage.probe_answered()
        built.service.reconcile(LoopHandle("test"))

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.OUTAGE)
        ]

    def test_the_stores_update_reaches_no_browser(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """Read through the conditions service, which holds it until its
        lift."""
        built = _service(container, supervise, web_push_service)
        with scoped_session(container) as db:
            update_id = hold(db).id

        built.service.reconcile(LoopHandle("test"))
        with scoped_session(container) as db:
            lift(db, db.get_one(StoreUpdate, update_id))
        built.service.reconcile(LoopHandle("test"))

        assert _pushes(fake_push_service, browsers["ada"]) == []


class TestAlarmServiceDueTimer:
    def test_it_asks_for_the_reconcile_when_the_conditions_due_turn(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
    ) -> None:
        built = _service(container, supervise, web_push_service, outage_after_seconds=0)
        _reconcile(built.service, {})
        built.outage.call_unanswered()

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            with scoped_session(container) as db:
                built.service.tick(db)

        assert [(call.args[0], call.kwargs) for call in start.call_args_list] == [
            (ALARM_JOB, {"again": False})
        ]

    def test_it_asks_for_nothing_while_the_conditions_due_stand_as_read(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        web_push_service: WebPushService,
    ) -> None:
        built = _service(container, supervise, web_push_service, outage_after_seconds=0)
        built.outage.call_unanswered()
        _reconcile(built.service, built.service.holding())

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            with scoped_session(container) as db:
                built.service.tick(db)

        start.assert_not_called()


class TestAlarmServiceTwoProcesses:
    def test_two_processes_alert_each_person_once(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        old = _service(container, supervise, web_push_service)
        new = _service(container, supervise, web_push_service)
        holding = {ConditionCode.WEEK_HALT: _now()}
        turns = []

        def reconcile_in_the_other() -> None:
            turns.append(in_thread(lambda: _reconcile(new.service, holding)))
            wait_until(lambda: lock_waits(container) == 1, "the other's turn waiting")

        fake_push_service.on_push = reconcile_in_the_other

        _reconcile(old.service, holding)
        turns[0].result()

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _pushes(fake_push_service, browsers["ben"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]


class TestAlarmServiceConnections:
    def test_across_the_push_its_lock_is_a_transactions_that_holds_no_table(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """Across the push, a transaction holds the person's lock, as a
        pooler in transaction mode keeps it, and no lock on a row or a
        table."""
        built = _service(container, supervise, web_push_service)
        holding = {ConditionCode.WEEK_HALT: _now()}
        holders: list[tuple[str, list[str]]] = []
        fake_push_service.on_push = lambda: holders.extend(
            turn_holders(container, ALARM_LOCK)
        )

        _reconcile(built.service, holding)

        assert holders == [("idle in transaction", [])]
        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _pushes(fake_push_service, browsers["ben"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]

    def test_a_turn_alarms_on_the_one_connection_the_pool_has_left(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
    ) -> None:
        """A person's turn holds one connection at a time: with every other
        one of the pool held, each person is alarmed."""
        built = _service(container, supervise, web_push_service)
        holding = {ConditionCode.WEEK_HALT: _now()}

        with holding_connections(container, pool_capacity(container) - 1):
            _reconcile(built.service, holding)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]
        assert _pushes(fake_push_service, browsers["ben"]) == [
            _alarm(container, ConditionCode.WEEK_HALT)
        ]


class TestAlarmServiceNoKey:
    def test_with_no_key_it_registers_and_hears_nothing(
        self, container: ServiceContainer, supervise: Supervise
    ) -> None:
        supervisor, _ = supervise(container, controller_configured=False)
        conditions = ConditionService(
            container,
            supervisor,
            ControllerOutage(),
            container.usage_halts(),
            container.sse_connection_manager(),
        )

        with (
            patch.object(supervisor, "register_job") as register_job,
            patch.object(supervisor, "register_timer") as register_timer,
            patch.object(conditions, "subscribe") as hear_conditions,
        ):
            AlarmService(
                container=container,
                supervisor=supervisor,
                condition_service=conditions,
                web_push_service=WebPushService(None, container.config().baseurl),
                base_url=container.config().baseurl,
                outage_after_seconds=300,
            )

        register_job.assert_not_called()
        register_timer.assert_not_called()
        hear_conditions.assert_not_called()
