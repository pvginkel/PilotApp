"""A member's notifications of a project (F94, F147; DB 157, 224 to 226, 307
to 315, 633; DB decisions 74 and 88): one push for each item that waits on
them, under the item's id, to every browser of theirs, online or not,
alerting once, on the fake push service.

Every test is on a database of its own: a member's turn is an advisory lock on
a connection of its own, which reads committed rows alone. A loop's run is
called as its loop calls it; the loops themselves run where a test fires
STARTUP."""

import logging
import uuid
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app import models
from app.database import scoped_session
from app.engine.bus import EngineBus
from app.models import AppPage, Project, ProjectMember
from app.models.reference import SessionState, TaskStatus, TransitionKind
from app.services.container import ServiceContainer
from app.services.fake_push_service import FakeSubscription
from app.services.notification_reconcile_service import NotificationReconcileService
from app.services.pilot_work_service import Worker
from app.services.standing_notification_service import (
    StandingNotification,
    StandingNotificationService,
)
from app.services.web_push import WEB_PUSH_SENDS_TOTAL, WebPushService
from tests.services.notification_reconcile_service.support import (
    DECISION,
    LOGGER,
    QUESTION,
    _answer,
    _ask,
    _bear,
    _bodies,
    _Built,
    _clock,
    _join,
    _leave,
    _memberships,
    _person,
    _person_id,
    _project,
    _push,
    _pushes,
    _reconcile,
    _seen,
    _sent_at,
    _service,
    _subscribe,
    _text,
    _transition,
    _work,
)
from tests.support.fake_push_service import ServedFakePushService
from tests.support.locks import in_thread
from tests.support.supervisor import Supervise, metric_value


def _publish(
    container: ServiceContainer,
    item_id: uuid.UUID,
    title: str,
    text: str,
    **front_matter: str,
) -> None:
    """The item's text published anew, as a save of its writer's is,
    committed."""
    with scoped_session(container) as db:
        documents = container.document_service()
        document = db.get_one(models.Document, item_id)
        documents.lock(document)
        documents.publish(document, _text(title, text, front_matter))


def _set_state(
    container: ServiceContainer, worker: Worker, state: SessionState
) -> None:
    with scoped_session(container) as db:
        db.get_one(models.Session, worker.session_id).state_code = state


def _page(
    container: ServiceContainer, handle: str, project_id: uuid.UUID | None
) -> None:
    """A page of the person's on `project_id`, or on none, beating now,
    committed with nothing told."""
    with scoped_session(container) as db:
        db.add(
            AppPage(
                user_id=_person(container, handle).id,
                project_id=project_id,
                beat_at=datetime.now(UTC),
            )
        )


def _begin(
    container: ServiceContainer,
    built: _Built,
    handle: str,
    project_id: uuid.UUID | None,
) -> uuid.UUID:
    """A page's first beat, as its person's browser sends it, committed."""
    with scoped_session(container):
        return built.pages.begin(
            container.db_session(), _person(container, handle), project_id
        )


def _away(
    container: ServiceContainer, built: _Built, handle: str, page_id: uuid.UUID
) -> None:
    """The page's away, as its person's browser sends it, committed."""
    with scoped_session(container):
        built.pages.away(container.db_session(), _person(container, handle), page_id)


class TestNotificationReconcileServiceStanding:
    def test_a_push_carries_what_may_stand_across_their_projects_read_after_it(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        camp = _project(container)
        lake = _project(container, name="Lake")
        boat = _ask(container, lake, "Which boat?")
        tent = _ask(container, camp)
        placed = _clock(container)
        built = _service(container, supervise, web_push_service)

        _reconcile(built, camp)

        [pushed] = _pushes(fake_push_service, browsers["ada"])
        by_project = sorted([(camp, tent), (lake, boat)])
        assert pushed.standing == (
            *(str(item) for _, item in by_project),
            "week_halt",
            "outage",
        )
        assert datetime.fromisoformat(pushed.read_at) > placed

    def test_a_turns_pushes_carry_one_list(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        tent = _ask(container, project_id)
        site = _ask(container, project_id, "Which site?")
        built = _service(container, supervise, web_push_service)

        _reconcile(built, project_id)

        first, second = _pushes(fake_push_service, browsers["ada"])
        assert first.standing == (str(tent), str(site), "week_halt", "outage")
        assert (second.standing, second.read_at) == (first.standing, first.read_at)

    def test_a_later_turns_list_is_read_later_and_drops_what_no_longer_waits(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        built = _service(container, supervise, web_push_service)
        _reconcile(built, project_id)
        _answer(container, "ada", tent, "Dome")
        site = _ask(container, project_id, "Which site?")

        _reconcile(built, project_id)

        first, second = _pushes(fake_push_service, browsers["ada"])
        assert second.tag == str(site)
        assert second.standing == (str(site), "week_halt", "outage")
        assert datetime.fromisoformat(second.read_at) > datetime.fromisoformat(
            first.read_at
        )

    def test_an_item_come_to_wait_as_the_compare_reads_is_in_its_pushs_list(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """The site comes to wait, committed on a thread of its own, just as
        the compare reads what waits, and is pushed: the list its push
        carries is read after the compare, so it holds the site (F94.3; DB
        642)."""
        project_id = _project(container)
        tent = _ask(container, project_id)
        built = _service(container, supervise, web_push_service)
        should_see = StandingNotificationService.should_see
        came: list[uuid.UUID] = []

        def seeing(
            service: StandingNotificationService,
            project: Project,
            memberships: list[ProjectMember],
        ) -> dict[int, tuple[StandingNotification, ...]]:
            if not came:
                site = in_thread(lambda: _ask(container, project_id, "Which site?"))
                came.append(site.result())
            return should_see(service, project, memberships)

        with patch.object(StandingNotificationService, "should_see", seeing):
            _reconcile(built, project_id)

        [site] = came
        pushes = _pushes(fake_push_service, browsers["ada"])
        assert [push.tag for push in pushes] == [str(tent), str(site)]
        assert [push.standing for push in pushes] == [
            (str(tent), str(site), "week_halt", "outage")
        ] * 2


class TestNotificationReconcileServiceLog:
    def test_each_push_writes_a_line_with_each_browsers_host_and_answer(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        refusing = _subscribe(container, fake_push_service, web_push_service, "ada")
        fake_push_service.fail(refusing.endpoint, "refused")
        project_id = _project(container)
        tent = _ask(container, project_id)
        site = _ask(container, project_id, "Which site?")
        ada = _person_id(container, "ada")
        host = fake_push_service.url.removeprefix("http://")
        built = _service(container, supervise, web_push_service)

        with caplog.at_level(logging.INFO, logger=LOGGER):
            _reconcile(built, project_id)

        lines = [
            record.getMessage()
            for record in caplog.records
            if record.name == LOGGER and record.getMessage().startswith("Pushed")
        ]
        assert lines == [
            f"Pushed item {item} of project {project_id} to user {ada}: "
            f"{host} sent, {host} refused"
            for item in (tent, site)
        ]
        assert not [
            record
            for record in caplog.records
            if record.name.startswith("app.") and "/push/" in record.getMessage()
        ]


class TestNotificationReconcileServiceReconcile:
    def test_an_item_waiting_unsighted_alerts_every_member_with_a_browser(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container, ("ada", "ben", "cal"))
        built = _service(container, supervise, web_push_service)

        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == []

        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)

        alert = _push(container, project_id, tent, "Which tent?")
        assert _pushes(fake_push_service, browsers["ada"]) == [alert]
        assert _pushes(fake_push_service, browsers["ben"]) == [alert]
        assert _seen(container, project_id) == {tent}
        assert _sent_at(container, project_id) is not None
        # Cal, a member with no browser: nothing pushed, nothing sighted.
        assert _seen(container, project_id, "cal") == set()
        assert _sent_at(container, project_id, "cal") is None

    def test_an_item_alerted_is_not_pushed_again(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        _ask(container, project_id)
        built = _service(container, supervise, web_push_service)
        _reconcile(built, project_id)
        sent_at = _sent_at(container, project_id)

        _reconcile(built, project_id)

        assert len(_pushes(fake_push_service, browsers["ada"])) == 1
        assert _sent_at(container, project_id) == sent_at

    def test_each_item_come_to_wait_is_a_push_of_its_own_urgent_or_not(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)
        site = _bear(container, project_id, "decision", "Which site?", DECISION)
        _reconcile(built, project_id)
        storm = _bear(
            container, project_id, "decision", "Storm shelter?", DECISION, urgent="true"
        )

        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, tent, "Which tent?"),
            _push(container, project_id, site, "Which site?"),
            _push(container, project_id, storm, "Storm shelter?"),
        ]
        assert _seen(container, project_id) == {tent, site, storm}

    def test_items_come_to_wait_together_go_out_a_push_each_in_the_order_placed(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        tent = _ask(container, project_id)
        site = _ask(container, project_id, "Which site?")

        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, tent, "Which tent?"),
            _push(container, project_id, site, "Which site?"),
        ]
        assert _seen(container, project_id) == {tent, site}

    def test_an_item_that_stops_waiting_pushes_nothing_and_is_forgotten(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """D157: its sighting goes, another item still waiting."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        site = _bear(container, project_id, "decision", "Which site?", DECISION)
        _reconcile(built, project_id)

        _answer(container, "ada", tent, "Dome")
        _reconcile(built, project_id)

        assert len(_pushes(fake_push_service, browsers["ada"])) == 2
        assert _seen(container, project_id) == {site}

    def test_the_last_answered_pushes_nothing_and_the_next_alerts_anew(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)

        _answer(container, "ada", tent, "Dome")
        _reconcile(built, project_id)

        assert len(_pushes(fake_push_service, browsers["ada"])) == 1
        assert _seen(container, project_id) == set()

        site = _bear(container, project_id, "decision", "Which site?", DECISION)
        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"])[1:] == [
            _push(container, project_id, site, "Which site?")
        ]

    def test_an_item_that_stops_waiting_and_comes_to_wait_again_alerts_again(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """D157: a work item stopped waits; retried and running, it waits on
        no one; stopped again, it waits again. Another ask waits throughout
        and alerts once."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        site = _ask(container, project_id, "Which site?")
        worker = _work(container, project_id, SessionState.STOPPED)
        _reconcile(built, project_id)

        _set_state(container, worker, SessionState.RUNNING)
        _reconcile(built, project_id)
        _set_state(container, worker, SessionState.STOPPED)
        _reconcile(built, project_id)

        alert = _push(container, project_id, worker.session_id, "Building the camp")
        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, site, "Which site?"),
            alert,
            alert,
        ]

    def test_an_item_turned_urgent_while_it_waits_alerts_again(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """DB 633: the tent turned urgent alerts both members again; the
        boots, for Ben, turned urgent alert him alone; a publish that keeps
        an item urgent pushes nothing."""
        project_id = _project(container, ("ada", "ben"))
        built = _service(container, supervise, web_push_service)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        boots = _bear(
            container, project_id, "question", "Your boots?", QUESTION, **{"for": "ben"}
        )
        _reconcile(built, project_id)

        _publish(container, tent, "Which tent?", DECISION, urgent="true")
        _reconcile(built, project_id)
        _publish(
            container,
            boots,
            "Your boots?",
            QUESTION,
            **{"for": "ben", "urgent": "true"},
        )
        _reconcile(built, project_id)
        _publish(
            container,
            tent,
            "Which tent?",
            DECISION.replace("Tunnel", "Tipi"),
            urgent="true",
        )
        _reconcile(built, project_id)

        assert _bodies(fake_push_service, browsers["ada"]) == ["Which tent?"] * 2
        assert _bodies(fake_push_service, browsers["ben"]) == [
            "Which tent?",
            "Your boots?",
            "Which tent?",
            "Your boots?",
        ]
        assert _seen(container, project_id) == {tent}
        assert _seen(container, project_id, "ben") == {tent, boots}

    def test_a_reconcile_in_flight_leaves_what_turning_urgent_dropped(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """DB 633: the tent turns urgent while the push of the site is out,
        after its compare read the tent sighted; its write does not put the
        tent's sighting back, so the next reconcile alerts for it."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)
        site = _bear(container, project_id, "decision", "Which site?", DECISION)
        fake_push_service.on_push = partial(
            _publish, container, tent, "Which tent?", DECISION, urgent="true"
        )

        _reconcile(built, project_id)

        assert _seen(container, project_id) == {site}

        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, tent, "Which tent?"),
            _push(container, project_id, site, "Which site?"),
            _push(container, project_id, tent, "Which tent?"),
        ]
        assert _seen(container, project_id) == {tent, site}

    def test_a_change_of_the_plan_or_of_an_items_title_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """A work item starting to run, a plan step, a retitle of an item
        and an item for another member change nothing of what waits on the
        member (DB 313)."""
        project_id = _project(
            container,
            ("ada", "ben"),
            tasks=[{"id": "t1", "title": "Pitch the tent", "status": "pending"}],
        )
        built = _service(container, supervise, web_push_service)
        _bear(container, project_id, "decision", "Which site?", DECISION)
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)
        pushed = _pushes(fake_push_service, browsers["ada"])

        _work(container, project_id)
        _reconcile(built, project_id)
        with scoped_session(container) as db:
            db.scalars(
                select(models.PlanTask).where(models.PlanTask.project_id == project_id)
            ).one().status_code = TaskStatus.IN_PROGRESS
        _reconcile(built, project_id)
        with scoped_session(container) as db:
            db.get_one(models.Item, tent).title = "Which tent, now?"
        _bear(
            container,
            project_id,
            "question",
            "Your boots?",
            QUESTION,
            **{"for": "ben"},
        )
        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == pushed
        assert [push.body for push in pushed] == ["Which site?", "Which tent?"]

    def test_an_item_for_one_member_is_theirs_alone(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container, ("ada", "ben"))
        built = _service(container, supervise, web_push_service)

        boots = _bear(
            container,
            project_id,
            "question",
            "Your boots?",
            QUESTION,
            urgent="true",
            **{"for": "ben"},
        )
        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ben"]) == [
            _push(container, project_id, boots, "Your boots?")
        ]
        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen(container, project_id) == set()

    def test_leave_pushes_nothing_and_forgets_and_a_rejoin_alerts_anew(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container, ("ada", "ben"))
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        built = _service(container, supervise, web_push_service)
        _reconcile(built, project_id)
        pushed_at = _sent_at(container, project_id)

        _leave(container, "ada", project_id)
        _reconcile(built, project_id)

        assert len(_pushes(fake_push_service, browsers["ada"])) == 1
        assert _seen(container, project_id) == set()
        assert _sent_at(container, project_id) == pushed_at

        _join(container, "ada", project_id)
        _reconcile(built, project_id)

        alert = _push(container, project_id, tent, "Which tent?")
        assert _pushes(fake_push_service, browsers["ada"]) == [alert, alert]
        closed, rejoined = _memberships(container, project_id)
        assert _seen(container, project_id) == {tent}
        assert (closed.notification_sent_at, rejoined.notification_sent_at) == (
            pushed_at,
            _sent_at(container, project_id),
        )

    def test_archive_pushes_nothing_and_forgets_and_bring_back_alerts_anew(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container, environment_id=None)
        tent = _ask(container, project_id)
        built = _service(container, supervise, web_push_service)
        _reconcile(built, project_id)

        _transition(container, project_id, TransitionKind.ARCHIVED)
        _reconcile(built, project_id)

        assert len(_pushes(fake_push_service, browsers["ada"])) == 1
        assert _seen(container, project_id) == set()

        _transition(container, project_id, TransitionKind.BROUGHT_BACK)
        _reconcile(built, project_id)

        alert = _push(container, project_id, tent, "Which tent?")
        assert _pushes(fake_push_service, browsers["ada"]) == [alert, alert]

    def test_a_draft_and_a_finished_project_push_while_something_waits(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        draft = _project(container, environment_id=None, state="draft")
        finished = _project(container, environment_id=None, state="finished")
        built = _service(container, supervise, web_push_service)
        _reconcile(built, draft)
        _reconcile(built, finished)
        assert _pushes(fake_push_service, browsers["ada"]) == []

        where = _ask(container, draft, "Where?")
        tent = _ask(container, finished)
        _reconcile(built, draft)
        _reconcile(built, finished)

        assert [
            (push.tag, push.body)
            for push in _pushes(fake_push_service, browsers["ada"])
        ] == [(str(where), "Where?"), (str(tent), "Which tent?")]


class TestNotificationReconcileServiceOnline:
    def test_a_page_showing_the_project_or_another_holds_nothing_and_sights_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F147, DB 313: Ada is on the project's page, Ben on another
        project's; each is pushed as if offline. Cal, with no browser, is on
        the project's page: it writes him no sighting."""
        camp = _project(container, ("ada", "ben", "cal"))
        lake = _project(container, ("ben",), environment_id=None)
        built = _service(container, supervise, web_push_service)
        _page(container, "ada", camp)
        _page(container, "ben", lake)
        _page(container, "cal", camp)
        tent = _ask(container, camp)

        _reconcile(built, camp)

        alert = _push(container, camp, tent, "Which tent?")
        assert _pushes(fake_push_service, browsers["ada"]) == [alert]
        assert _pushes(fake_push_service, browsers["ben"]) == [alert]
        assert _seen(container, camp) == {tent}
        assert _seen(container, camp, "cal") == set()

    def test_a_turn_of_the_persons_pages_asks_for_no_reconcile(
        self,
        container: ServiceContainer,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """A page coming to show the project, and its away, which ends its
        showing and takes her offline: the pages tell of both, and nothing
        is reconciled for either."""
        project_id = _project(container)
        _ask(container, project_id)
        built = _service(container, supervise, web_push_service)

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            listing = _begin(container, built, "ada", None)
            page = _begin(container, built, "ada", project_id)
            _away(container, built, "ada", page)
            _away(container, built, "ada", listing)

        start.assert_not_called()


class TestNotificationReconcileServiceFailures:
    def test_a_push_no_browser_took_sights_nothing_and_the_next_reconcile_pushes_it(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """DB 313: nothing changed between the two reconciles."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        fake_push_service.fail(browsers["ada"].endpoint, "error")
        unanswered = metric_value(WEB_PUSH_SENDS_TOTAL, outcome="unanswered")
        tent = _ask(container, project_id)

        _reconcile(built, project_id)

        assert _seen(container, project_id) == set()
        assert _sent_at(container, project_id) is not None
        assert (
            metric_value(WEB_PUSH_SENDS_TOTAL, outcome="unanswered") == unanswered + 1
        )

        fake_push_service.fail(browsers["ada"].endpoint, None)
        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, tent, "Which tent?")
        ]
        assert _seen(container, project_id) == {tent}

    def test_each_item_is_sighted_by_its_own_push(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """The browser takes the tent's push and fails the site's: the tent
        alone is sighted, and the next reconcile pushes the site alone."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        tent = _ask(container, project_id)
        site = _ask(container, project_id, "Which site?")
        fake_push_service.on_push = partial(
            fake_push_service.fail, browsers["ada"].endpoint, "error"
        )

        _reconcile(built, project_id)

        assert _seen(container, project_id) == {tent}

        fake_push_service.fail(browsers["ada"].endpoint, None)
        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, tent, "Which tent?"),
            _push(container, project_id, site, "Which site?"),
        ]
        assert _seen(container, project_id) == {tent, site}

    def test_a_push_one_browser_of_theirs_took_sights_the_item(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        phone = _subscribe(container, fake_push_service, web_push_service, "ada")
        fake_push_service.fail(phone.endpoint, "refused")
        tent = _ask(container, project_id)

        _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, tent, "Which tent?")
        ]
        assert _seen(container, project_id) == {tent}

    def test_it_registers_no_timer(
        self,
        container: ServiceContainer,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """Nothing is retried (DB 314)."""
        supervisor, _ = supervise(container)

        with patch.object(supervisor, "register_timer") as register_timer:
            NotificationReconcileService(
                container=container,
                supervisor=supervisor,
                engine_bus=EngineBus(),
                web_push_service=web_push_service,
            )

        register_timer.assert_not_called()
