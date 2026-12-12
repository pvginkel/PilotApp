"""A member's notifications of a project (F94, F147; DB 157, 224 to 226, 307
to 315, 633; DB decisions 74 and 88): one push for each item that waits on
them, under the item's id, to every browser of theirs, online or not,
alerting once, on the fake push service.

Every test is on a database of its own: a member's turn is an advisory lock on
a connection of its own, which reads committed rows alone. A loop's run is
called as its loop calls it; the loops themselves run where a test fires
STARTUP."""

import logging
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any
from unittest.mock import ANY, patch

import pytest
from flask import Flask
from sqlalchemy import Integer, cast, func, literal, select
from sqlalchemy.pool import QueuePool

from app import models
from app.database import scoped_session
from app.engine.bus import EngineBus, ProjectChanged, WorkMoved
from app.engine.paths import folder
from app.engine.permalinks import item_path
from app.models import (
    AppPage,
    Document,
    Item,
    ItemSighting,
    Project,
    ProjectMember,
    PushSubscription,
    User,
)
from app.models.reference import (
    ProgressState,
    SessionState,
    TaskStatus,
    TransitionKind,
)
from app.schemas.pilot_work import ProgressStepRequestSchema
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.advisory_turn import turn_key
from app.services.app_page_service import AppPageService
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.fake_push_service import FakePush, FakeSubscription
from app.services.notification_reconcile_service import (
    NOTIFICATION_JOB,
    NOTIFICATION_LOCK,
    NotificationReconcileService,
)
from app.services.pilot_work_service import Worker
from app.services.push_subscription_service import PushSubscriptionService
from app.services.standing_notification_service import (
    StandingNotification,
    StandingNotificationService,
)
from app.services.supervisor import LoopHandle, Supervisor
from app.services.web_push import WEB_PUSH_SENDS_TOTAL, WebPushService
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.fake_push_service import ServedFakePushService
from tests.support.locks import in_thread, lock_waits, pool_capacity, turn_holders
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    RoundsHandle,
    Supervise,
    listening,
    metric_value,
    wait_until,
)

ENV = "env-a"
LOGGER = "app.services.notification_reconcile_service"
SUPERVISOR_LOGGER = "app.services.supervisor"

DECISION = "```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n"
QUESTION = "```question id=Q1\n```\n"

SPACING = 1.0
"""A member's window between two pushes in one project, in the tests of it."""


@dataclass(frozen=True)
class _Built:
    service: NotificationReconcileService
    supervisor: Supervisor
    coordinator: LifecycleCoordinator
    pages: AppPageService
    """The pages on the same supervisor, which the reconcile does not read."""


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def container(committed_app: Flask) -> ServiceContainer:
    """The committed app's container, with Ada, Ben, Cal and an environment."""
    container: ServiceContainer = committed_app.container
    with scoped_session(container):
        data = container.test_data_service()
        data.person("ada", "Ada Example")
        data.person("ben", "Ben Example")
        data.person("cal", "Cal Example")
        data.environment(ENV, "Env-A")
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
    with listening(LOGGER, SUPERVISOR_LOGGER) as waiter:
        yield waiter


def _service(
    container: ServiceContainer,
    supervise: Supervise,
    web_push_service: WebPushService,
    *,
    engine_bus: EngineBus | None = None,
    spacing_seconds: float | None = 0.0,
    clock: Callable[[], datetime] | None = None,
) -> _Built:
    """The reconcile on a supervisor of its own, hearing `engine_bus`, a bus
    of its own unless one is given, and the pages on the same supervisor. No
    window between a member's pushes unless `spacing_seconds` gives one; none
    for the service's own."""
    supervisor, coordinator = supervise(container)
    pages = AppPageService(supervisor)
    given: dict[str, Any] = {}
    if spacing_seconds is not None:
        given["spacing_seconds"] = spacing_seconds
    if clock is not None:
        given["clock"] = clock
    service = NotificationReconcileService(
        container=container,
        supervisor=supervisor,
        engine_bus=EngineBus() if engine_bus is None else engine_bus,
        web_push_service=web_push_service,
        **given,
    )
    return _Built(service, supervisor, coordinator, pages)


def _reconcile(built: _Built, project_id: uuid.UUID) -> None:
    built.service.reconcile(project_id, LoopHandle("test"))


def _person(container: ServiceContainer, handle: str) -> User:
    return (
        container.db_session().scalars(select(User).where(User.handle == handle)).one()
    )


def _person_id(container: ServiceContainer, handle: str) -> uuid.UUID:
    with scoped_session(container):
        return _person(container, handle).id


def _auth(person: User) -> AuthContext:
    assert person.subject is not None
    return AuthContext(subject=person.subject, email=None, name=None, roles=set())


def _subscribe(
    container: ServiceContainer,
    fake: ServedFakePushService,
    web_push_service: WebPushService,
    handle: str,
) -> FakeSubscription:
    """A browser of the person's, subscribed as their switch subscribes it."""
    browser = fake.browser(web_push_service.public_key or "")
    with scoped_session(container):
        PushSubscriptionService(container.db_session()).subscribe(
            _person(container, handle),
            browser.endpoint,
            browser.keys.p256dh,
            browser.keys.auth,
        )
    return browser


def _project(
    container: ServiceContainer, members: tuple[str, ...] = ("ada",), **spec: Any
) -> uuid.UUID:
    """A project, not started, its session in the environment unless
    `environment_id` is given as none."""
    spec.setdefault("environment_id", ENV)
    with scoped_session(container):
        return (
            container.test_data_service()
            .project(
                InventedProjectCreateSchema.model_validate(
                    {"members": list(members), "name": "Camp", **spec}
                )
            )
            .id
        )


def _bear(
    container: ServiceContainer,
    project_id: uuid.UUID,
    kind: str,
    title: str,
    text: str,
    *,
    by_pilot: bool = False,
    **front_matter: str,
) -> uuid.UUID:
    """A prose item the project's session adds, or with `by_pilot` a job of
    Pilot's own, committed."""
    with scoped_session(container):
        return (
            container.test_data_service()
            .item(
                project_id,
                kind,
                title,
                _text(title, text, front_matter),
                by_pilot=by_pilot,
            )
            .id
        )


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


def _text(title: str, text: str, front_matter: dict[str, str]) -> str:
    header = "".join(f"{key}: {value}\n" for key, value in front_matter.items())
    return f"---\ntitle: {title}\n{header}---\n\n{text}"


def _ask(
    container: ServiceContainer, project_id: uuid.UUID, title: str = "Which tent?"
) -> uuid.UUID:
    """A decision that waits on the project's members, placed by a job of
    Pilot's own, so that a project with no session holds one too."""
    return _bear(container, project_id, "decision", title, DECISION, by_pilot=True)


def _answer(
    container: ServiceContainer, handle: str, item_id: uuid.UUID, answer: str
) -> None:
    with scoped_session(container):
        container.item_service().answer(
            _auth(_person(container, handle)), item_id, "D1", answer, None
        )


def _work(
    container: ServiceContainer,
    project_id: uuid.UUID,
    state: SessionState = SessionState.RUNNING,
) -> Worker:
    """A work item of the project, its session in `state` in the environment,
    committed: its worker."""
    with scoped_session(container) as db:
        run = models.Session(
            project_id=project_id,
            environment_id=ENV,
            kind_code="work",
            cwd="/work/Camp",
            token_hash=uuid.uuid4().hex * 2,
            state_code=state,
        )
        db.add(run)
        db.flush()
        container.record_service().place_work(
            db.get_one(Project, project_id), run, "Building the camp"
        )
        return Worker(run.id, project_id, ENV, run.id)


def _set_state(
    container: ServiceContainer, worker: Worker, state: SessionState
) -> None:
    with scoped_session(container) as db:
        db.get_one(models.Session, worker.session_id).state_code = state


def _leave(container: ServiceContainer, handle: str, project_id: uuid.UUID) -> None:
    with scoped_session(container):
        container.project_service().leave(_auth(_person(container, handle)), project_id)


def _join(container: ServiceContainer, handle: str, project_id: uuid.UUID) -> None:
    with scoped_session(container):
        container.project_service().join(_auth(_person(container, handle)), project_id)


def _transition(
    container: ServiceContainer, project_id: uuid.UUID, kind: TransitionKind
) -> None:
    with scoped_session(container):
        container.project_service().transition_as(
            _person(container, "ada"), project_id, kind
        )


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


def _memberships(
    container: ServiceContainer, project_id: uuid.UUID, handle: str = "ada"
) -> list[ProjectMember]:
    """The person's memberships of the project, in the order joined, as
    committed."""
    with scoped_session(container) as db:
        memberships = db.scalars(
            select(ProjectMember)
            .join(User, User.id == ProjectMember.user_id)
            .where(ProjectMember.project_id == project_id, User.handle == handle)
            .order_by(ProjectMember.joined_at, ProjectMember.id)
        ).all()
        db.expunge_all()
        return list(memberships)


def _seen(
    container: ServiceContainer, project_id: uuid.UUID, handle: str = "ada"
) -> set[uuid.UUID]:
    """The items the person's memberships of the project were alerted of."""
    with scoped_session(container) as db:
        return set(
            db.scalars(
                select(ItemSighting.item_id)
                .join(ProjectMember, ProjectMember.id == ItemSighting.member_id)
                .join(User, User.id == ProjectMember.user_id)
                .where(ProjectMember.project_id == project_id, User.handle == handle)
            )
        )


def _sent_at(
    container: ServiceContainer, project_id: uuid.UUID, handle: str = "ada"
) -> datetime | None:
    return _memberships(container, project_id, handle)[-1].notification_sent_at


def _push(
    container: ServiceContainer, project_id: uuid.UUID, item_id: uuid.UUID, body: str
) -> FakePush:
    """The push of the item, its text `body`, as the browser decrypts it:
    under the item's id, at its full link, alerting at high urgency, with
    whatever list of what may stand (`TestNotificationReconcileServiceStanding`
    reads it)."""
    with scoped_session(container):
        db = container.db_session()
        project = db.get_one(Project, project_id)
        item = db.get_one(Item, item_id)
        document = db.get(Document, item_id)
        link = f"{container.config().baseurl}/projects/{folder(project)}/" + item_path(
            item.seq, item.title, None if document is None else document.path
        )
    return FakePush(
        title="Camp",
        body=body,
        tag=str(item_id),
        url=link,
        renotify=True,
        urgency="high",
        ttl=86400,
        read_at=ANY,
        standing=ANY,
    )


def _clock(container: ServiceContainer) -> datetime:
    """The database's clock now."""
    with scoped_session(container) as db:
        now = db.scalar(select(func.clock_timestamp()))
    assert now is not None
    return now


def _subscribed(container: ServiceContainer, handle: str) -> list[str]:
    """The endpoints of the person's browsers, in the order subscribed."""
    with scoped_session(container) as db:
        return list(
            db.scalars(
                select(PushSubscription.endpoint)
                .join(User, User.id == PushSubscription.user_id)
                .where(User.handle == handle)
                .order_by(PushSubscription.id)
            )
        )


def _pushes(fake: ServedFakePushService, browser: FakeSubscription) -> list[FakePush]:
    return fake.pushes(browser.endpoint)


def _bodies(fake: ServedFakePushService, browser: FakeSubscription) -> list[str]:
    return [push.body for push in fake.pushes(browser.endpoint)]


def _checked_out(container: ServiceContainer) -> int:
    """The app's pooled database connections in use."""
    pool = container.session_maker().kw["bind"].pool
    assert isinstance(pool, QueuePool)
    return pool.checkedout()


def _turn_free(container: ServiceContainer, project_id: uuid.UUID) -> bool:
    """Whether Ada's turn in the project is free: taken and let go at once,
    on a session of its own."""
    person_id = _memberships(container, project_id)[0].user_id
    with container.session_maker()() as db:
        free: bool = db.scalar(
            select(
                func.pg_try_advisory_xact_lock(
                    cast(literal(NOTIFICATION_LOCK), Integer),
                    cast(literal(turn_key(person_id.bytes, project_id.bytes)), Integer),
                )
            )
        )
        db.rollback()
        return free


class _Window(RoundsHandle):
    """A loop's handle that keeps the seconds of each wait asked and calls
    `between` with their count, on the run's thread, before it sleeps."""

    def __init__(self, between: Callable[[int], None]) -> None:
        super().__init__("test", between)
        self.asked: list[float] = []

    def wait(self, seconds: float) -> bool:
        self.asked.append(seconds)
        return super().wait(seconds)


class _Clock:
    """A clock that stands still until the test moves it."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


class _ClockedWindow(_Window):
    """A `_Window` whose waits take no time: each moves `clock` on by the
    seconds asked, after `between` ran, so that the window ends where the
    run waited for it to."""

    def __init__(self, between: Callable[[int], None], clock: _Clock) -> None:
        super().__init__(between)
        self._clock = clock

    def wait(self, seconds: float) -> bool:
        self.asked.append(seconds)
        self.waits += 1
        self._between(self.waits)
        self._clock.now += timedelta(seconds=seconds)
        return self.stopping


def _started(built: _Built, log: LogWaiter, *project_ids: uuid.UUID) -> None:
    """STARTUP fired, and the reconciles it asked for of `project_ids`
    ended."""
    built.coordinator.fire_startup()
    for project_id in project_ids:
        log.wait_for(rf"Loop {NOTIFICATION_JOB}:{project_id} ended")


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


class TestNotificationReconcileServiceStartup:
    def test_startup_reconciles_every_project_that_may_push_or_forget(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        unpushed = _project(container)
        archived = _project(container, environment_id=None)
        left = _project(container, ("ada", "ben"), environment_id=None)
        untouched = _project(container, environment_id=None)
        tent = _bear(container, unpushed, "decision", "Which tent?", DECISION)
        asks = [_ask(container, project_id) for project_id in (archived, left)]
        _ask(container, untouched)
        earlier = _service(container, supervise, web_push_service)
        _reconcile(earlier, archived)
        _reconcile(earlier, left)
        # Committed, and the process stopped before their reconciles.
        _transition(container, archived, TransitionKind.ARCHIVED)
        _leave(container, "ada", left)
        _transition(container, untouched, TransitionKind.ARCHIVED)
        later = _service(container, supervise, web_push_service)

        _started(later, log, unpushed, archived, left)

        assert [push.tag for push in _pushes(fake_push_service, browsers["ada"])] == [
            *(str(ask) for ask in asks),
            str(tent),
        ]
        assert _seen(container, unpushed) == {tent}
        assert _seen(container, archived) == _seen(container, left) == set()
        assert log.matching(rf"Loop {NOTIFICATION_JOB}:{untouched} .*") == []


class TestNotificationReconcileServiceSpacing:
    def test_a_members_pushes_are_two_seconds_apart(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F94.4: the window the service keeps of its own runs two seconds
        from the member's last push."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service, spacing_seconds=None)
        _ask(container, project_id)
        _reconcile(built, project_id)
        last = _sent_at(container, project_id)
        assert last is not None
        _ask(container, project_id, "Which site?")
        entered: list[datetime] = []

        def stop(waits: int) -> None:
            entered.append(datetime.now(UTC))
            handle._request_stop()

        handle = _Window(stop)
        before = datetime.now(UTC)
        built.service.reconcile(project_id, handle)

        window_end = last + timedelta(seconds=2)
        [asked] = handle.asked
        assert (
            (window_end - entered[0]).total_seconds()
            <= asked
            <= (window_end - before).total_seconds()
        )
        assert len(_pushes(fake_push_service, browsers["ada"])) == 1

    def test_items_come_to_wait_inside_the_window_go_out_at_its_end_a_push_each(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """DB 226: the site and the stove, come to wait inside the window, go
        out at its end, a push each; the wait holds no turn and no database
        connection."""
        project_id = _project(container)
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(built, project_id)
        first = _sent_at(container, project_id)
        assert first is not None
        _ask(container, project_id, "Which site?")
        during: list[tuple[int, int, bool]] = []

        def in_the_window(waits: int) -> None:
            during.append(
                (
                    _checked_out(container),
                    len(_pushes(fake_push_service, browsers["ada"])),
                    _turn_free(container, project_id),
                )
            )
            if waits == 1:
                _ask(container, project_id, "Which stove?")

        built.service.reconcile(project_id, _ClockedWindow(in_the_window, clock))

        assert during[0] == (0, 1, True)
        assert _bodies(fake_push_service, browsers["ada"]) == [
            "Which tent?",
            "Which site?",
            "Which stove?",
        ]
        last = _sent_at(container, project_id)
        assert last is not None and last - first >= timedelta(seconds=SPACING)

    def test_what_the_compare_forgot_inside_the_window_is_forgotten_at_its_end(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """The compare that finds the site due inside the window deletes the
        answered tent's sighting and rolls it back; the write at its end
        deletes it again."""
        project_id = _project(container)
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)
        _answer(container, "ada", tent, "Dome")
        site = _bear(container, project_id, "decision", "Which site?", DECISION)
        during: list[set[uuid.UUID]] = []

        built.service.reconcile(
            project_id,
            _ClockedWindow(
                lambda waits: during.append(_seen(container, project_id)), clock
            ),
        )

        assert during == [{tent}]
        assert _pushes(fake_push_service, browsers["ada"])[1:] == [
            _push(container, project_id, site, "Which site?")
        ]
        assert _seen(container, project_id) == {site}

    def test_an_item_that_stops_waiting_inside_the_window_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(built, project_id)
        site = _bear(container, project_id, "decision", "Which site?", DECISION)

        def answer(waits: int) -> None:
            if waits == 1:
                _answer(container, "ada", site, "Dome")

        built.service.reconcile(project_id, _ClockedWindow(answer, clock))

        assert _bodies(fake_push_service, browsers["ada"]) == ["Which tent?"]

    def test_a_window_is_one_persons_in_one_project(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F94.4: Ada's window in Camp holds neither Ben's push in it nor
        hers in another project."""
        camp = _project(container, ("ada", "ben"))
        lake = _project(container, environment_id=None)
        ada = _subscribe(container, fake_push_service, web_push_service, "ada")
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        tent = _ask(container, camp)
        _reconcile(built, camp)
        ben = _subscribe(container, fake_push_service, web_push_service, "ben")
        site = _ask(container, camp, "Which site?")
        shore = _ask(container, lake, "Which lake?")
        during: list[tuple[int, int]] = []

        def in_the_window(waits: int) -> None:
            if waits == 1:
                _reconcile(built, lake)
                during.append(
                    (
                        len(_pushes(fake_push_service, ada)),
                        len(_pushes(fake_push_service, ben)),
                    )
                )

        built.service.reconcile(camp, _ClockedWindow(in_the_window, clock))

        assert during == [(2, 2)]
        assert [push.tag for push in _pushes(fake_push_service, ada)] == [
            str(tent),
            str(shore),
            str(site),
        ]
        assert [push.tag for push in _pushes(fake_push_service, ben)] == [
            str(tent),
            str(site),
        ]

    def test_a_rejoin_waits_for_the_window_of_the_push_before_its_leave(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container, ("ada", "ben"))
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(built, project_id)
        _leave(container, "ada", project_id)
        _reconcile(built, project_id)
        _join(container, "ada", project_id)
        pushed: list[int] = []

        def in_the_window(waits: int) -> None:
            pushed.append(len(_pushes(fake_push_service, browsers["ada"])))

        built.service.reconcile(project_id, _ClockedWindow(in_the_window, clock))

        assert pushed[0] == 1
        assert _bodies(fake_push_service, browsers["ada"]) == ["Which tent?"] * 2

    def test_a_stop_during_the_wait_pushes_nothing_and_leaves_it_to_the_next_run(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        """A roll's old process drained inside the window pushes nothing;
        what it held is unsighted in the record, which the new one's next
        reconcile of the member pushes."""
        project_id = _project(container)
        clock = _Clock()
        old = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        new = _service(container, supervise, web_push_service)
        _ask(container, project_id)
        _reconcile(old, project_id)
        site = _ask(container, project_id, "Which site?")
        handle = _ClockedWindow(lambda waits: handle._request_stop(), clock)

        old.service.reconcile(project_id, handle)

        assert len(handle.asked) == 1
        assert len(_pushes(fake_push_service, browsers["ada"])) == 1
        log.wait_for(
            rf"The pushes of project {project_id}'s items to "
            rf"{_person_id(container, 'ada')} are left to their next reconcile: "
            "the run stopped inside its window"
        )

        _reconcile(new, project_id)

        assert _pushes(fake_push_service, browsers["ada"])[1:] == [
            _push(container, project_id, site, "Which site?")
        ]

    def test_a_stop_before_a_persons_compare_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        _ask(container, project_id)
        handle = LoopHandle("test")
        handle._request_stop()

        built.service.reconcile(project_id, handle)

        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen(container, project_id) == set()

    def test_two_processes_keep_one_window_and_push_once_at_its_end(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """The new process, which pushed nothing yet, keeps the window of the
        old one's push, and of the two reconciles inside it one pushes."""
        project_id = _project(container)
        clock = _Clock()
        old = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        new = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(old, project_id)
        first = _sent_at(container, project_id)
        assert first is not None
        _ask(container, project_id, "Which site?")
        during: list[int] = []

        def old_reconciles_too(waits: int) -> None:
            during.append(len(_pushes(fake_push_service, browsers["ada"])))
            if waits == 1:
                _ask(container, project_id, "Which stove?")
                old.service.reconcile(project_id, _ClockedWindow(lambda _: None, clock))

        new.service.reconcile(project_id, _ClockedWindow(old_reconciles_too, clock))

        assert during[0] == 1
        assert _bodies(fake_push_service, browsers["ada"]) == [
            "Which tent?",
            "Which site?",
            "Which stove?",
        ]
        last = _sent_at(container, project_id)
        assert last is not None and last - first >= timedelta(seconds=SPACING)


class TestNotificationReconcileServiceBus:
    def test_a_project_changed_asks_for_its_reconcile_and_a_work_moved_alone_not(
        self,
        container: ServiceContainer,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        bus = EngineBus()
        built = _service(container, supervise, web_push_service, engine_bus=bus)
        project_id, work_id = uuid.uuid4(), uuid.uuid4()

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            with scoped_session(container):
                bus.emit(WorkMoved(project_id, work_id))
            with scoped_session(container):
                bus.emit(ProjectChanged(project_id))

        assert [(call.args[0], call.kwargs) for call in start.call_args_list] == [
            (NOTIFICATION_JOB, {"key": str(project_id), "again": True})
        ]

    def test_a_commit_is_reconciled_off_its_thread(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        project_id = _project(container)
        built = _service(
            container, supervise, web_push_service, engine_bus=container.engine_bus()
        )
        _started(built, log, project_id)
        released = threading.Event()
        fake_push_service.on_push = lambda: released.wait(WAIT_SECONDS)

        # The commit returns while the push service holds the reconcile's push.
        item_id = _bear(container, project_id, "decision", "Which tent?", DECISION)

        log.wait_for(rf"Loop {NOTIFICATION_JOB}:{project_id} started", 2)
        released.set()
        log.wait_for(rf"Loop {NOTIFICATION_JOB}:{project_id} ended", 2)
        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, item_id, "Which tent?")
        ]


class TestNotificationReconcileServiceProgress:
    def test_a_change_of_a_work_items_steps_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F145.4: a notification never names a work item's progress,
        so a change of it, heard on the bus and reconciled after, pushes
        nothing. A question waits on Ada, so that something is pushed."""
        project_id = _project(container)
        _bear(container, project_id, "question", "Your boots?", QUESTION)
        worker = _work(container, project_id)
        built = _service(
            container, supervise, web_push_service, engine_bus=container.engine_bus()
        )
        _reconcile(built, project_id)
        pushed = _pushes(fake_push_service, browsers["ada"])
        assert pushed != []
        lists = [
            [
                ProgressStepRequestSchema(
                    code="test", label="Test", state=ProgressState.ACTIVE
                ),
                ProgressStepRequestSchema(code="docs", label="Docs", state=None),
            ],
            [
                ProgressStepRequestSchema(
                    code="test", label="Test", state=ProgressState.DONE
                ),
                ProgressStepRequestSchema(
                    code="docs", label="Docs", state=ProgressState.ACTIVE
                ),
            ],
            [],
        ]

        for steps in lists:
            with scoped_session(container):
                container.pilot_work_service().set_progress(worker, steps)
            _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == pushed


class TestNotificationReconcileServiceTwoProcesses:
    def test_two_processes_take_turns_and_push_the_member_once_each_change(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        old = _service(container, supervise, web_push_service)
        new = _service(container, supervise, web_push_service)
        _ask(container, project_id)
        _reconcile(old, project_id)
        _ask(container, project_id, "Which site?")
        turns = []

        def change_and_reconcile_in_the_other() -> None:
            _ask(container, project_id, "Which stove?")
            turns.append(in_thread(lambda: _reconcile(new, project_id)))
            wait_until(lambda: lock_waits(container) == 1, "the other's turn waiting")

        fake_push_service.on_push = change_and_reconcile_in_the_other

        _reconcile(old, project_id)
        turns[0].result()

        assert _bodies(fake_push_service, browsers["ada"]) == [
            "Which tent?",
            "Which site?",
            "Which stove?",
        ]
        assert len(_seen(container, project_id)) == 3


class TestNotificationReconcileServiceConnections:
    def test_across_the_push_its_lock_is_a_transactions_that_holds_no_table(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """Across the push, a transaction holds the member's lock, as a
        pooler in transaction mode keeps it, and no lock on a row or a
        table."""
        project_id = _project(container)
        _ask(container, project_id)
        built = _service(container, supervise, web_push_service)
        holders: list[tuple[str, list[str]]] = []
        fake_push_service.on_push = lambda: holders.extend(
            turn_holders(container, NOTIFICATION_LOCK)
        )

        _reconcile(built, project_id)

        assert holders == [("idle in transaction", [])]
        assert _pushes(fake_push_service, browsers["ada"])
        assert _seen(container, project_id)

    def test_across_each_of_its_pushes_it_holds_no_table_a_browser_gone_or_not(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """Two items pushed in one turn, Ada's first browser answering the
        first push gone: across every call, the second push's too, the turn
        holds its lock alone, and the gone browser is deleted after them and
        pushed no more."""
        project_id = _project(container)
        asks = {_ask(container, project_id), _ask(container, project_id, "Which site?")}
        desktop = _subscribe(container, fake_push_service, web_push_service, "ada")
        fake_push_service.fail(browsers["ada"].endpoint, "gone")
        built = _service(container, supervise, web_push_service)
        holders: list[tuple[str, list[str]]] = []

        def every_push() -> None:
            holders.extend(turn_holders(container, NOTIFICATION_LOCK))
            fake_push_service.on_push = every_push

        fake_push_service.on_push = every_push

        _reconcile(built, project_id)

        assert holders == [("idle in transaction", [])] * 3
        assert _bodies(fake_push_service, desktop) == ["Which tent?", "Which site?"]
        assert _subscribed(container, "ada") == [desktop.endpoint]
        assert _seen(container, project_id) == asks

    def test_more_turns_at_once_than_the_pool_holds_each_complete(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """A member's turn holds one connection at a time: with as many turns
        in their pushes at once as the pool has connections, and one turn
        more waiting on the pool, each completes."""
        capacity = pool_capacity(container)
        projects = [_project(container) for _ in range(capacity + 1)]
        asks = [_ask(container, project_id) for project_id in projects]
        built = _service(container, supervise, web_push_service)
        held = fake_push_service.hold(capacity)

        turns = [
            in_thread(partial(_reconcile, built, project_id)) for project_id in projects
        ]
        for turn in turns:
            turn.result()

        assert held.is_set()
        assert sorted(
            push.tag for push in _pushes(fake_push_service, browsers["ada"])
        ) == sorted(str(ask) for ask in asks)
        assert all(_seen(container, project_id) for project_id in projects)
