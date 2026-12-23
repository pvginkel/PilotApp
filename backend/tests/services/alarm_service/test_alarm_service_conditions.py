"""The alarm service's conditions, due timer, processes and connections."""

from datetime import timedelta
from unittest.mock import patch

import pytest

from app.database import scoped_session
from app.models import StoreUpdate
from app.schemas.conditions import ConditionCode
from app.services.alarm_service import ALARM_JOB, ALARM_LOCK, AlarmService
from app.services.condition_service import ConditionService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_push_service import FakeSubscription
from app.services.supervisor import LoopHandle
from app.services.web_push import WEB_PUSH_SENDS_TOTAL, PushOutcome, WebPushService
from tests.services.alarm_service.support import (
    _alarm,
    _now,
    _person,
    _pushes,
    _reconcile,
    _seen,
    _seen_at,
    _service,
    _started,
)
from tests.services.usage_halts.support import _overrule, _record
from tests.support.fake_push_service import ServedFakePushService
from tests.support.locks import (
    holding_connections,
    in_thread,
    lock_waits,
    pool_capacity,
    turn_holders,
)
from tests.support.store_updates import hold, lift
from tests.support.supervisor import LogWaiter, Supervise, metric_value, wait_until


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


class TestAnOverruleMadeAhead:
    """The week's halt an overrule made ahead stands in for alarms nobody; one
    at a reading past its target does, as today (F135.11; DB 712)."""

    @pytest.mark.parametrize(
        ("week", "alarms"),
        [(0.92, False), (0.95, True)],
        ids=["it-takes-hold", "at-its-target"],
    )
    def test_the_weeks_halt_alarms_only_where_it_holds(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        browsers: dict[str, FakeSubscription],
        supervise: Supervise,
        week: float,
        alarms: bool,
    ) -> None:
        built = _service(container, supervise, web_push_service)
        made_at = _now()
        with scoped_session(container) as db:
            _record(db, week=0.37, received_at=made_at - timedelta(minutes=10))
            _overrule(db, _person(db, "ada"), target=0.95, made_at=made_at, ahead=True)
            _record(db, week=week, received_at=_now())

        # Asked before the decision on the reading, and after it.
        built.service.reconcile(LoopHandle("test"))
        with scoped_session(container) as db:
            assert container.usage_halts().decide(db) is True
        built.service.reconcile(LoopHandle("test"))

        assert _pushes(fake_push_service, browsers["ada"]) == (
            [_alarm(container, ConditionCode.WEEK_HALT)] if alarms else []
        )
