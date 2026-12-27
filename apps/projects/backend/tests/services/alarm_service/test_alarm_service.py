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
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.database import scoped_session
from app.models import PushSubscription, User
from app.models.reference import UserKind
from app.schemas.conditions import ConditionCode
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer
from app.services.fake_push_service import FakeSubscription
from app.services.web_push import WebPushService
from tests.services.alarm_service.support import (
    LOGGER,
    LONG_AGO,
    QUESTION,
    _alarm,
    _now,
    _online,
    _person,
    _pushes,
    _reconcile,
    _seen,
    _seen_at,
    _service,
    _subscribe,
    _switch,
)
from tests.support.fake_push_service import ServedFakePushService
from tests.support.store_updates import hold
from tests.support.supervisor import Supervise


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
