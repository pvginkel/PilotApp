"""The helpers the notification reconcile service's tests share."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from unittest.mock import ANY

from sqlalchemy import func, select

from app import models
from app.database import scoped_session
from app.engine.bus import EngineBus
from app.engine.paths import folder
from app.engine.permalinks import item_path
from app.models import Document, Item, ItemSighting, Project, ProjectMember, User
from app.models.reference import SessionState, TransitionKind
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.app_page_service import AppPageService
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.fake_push_service import FakePush, FakeSubscription
from app.services.notification_reconcile_service import NotificationReconcileService
from app.services.pilot_work_service import Worker
from app.services.push_subscription_service import PushSubscriptionService
from app.services.supervisor import LoopHandle, Supervisor
from app.services.web_push import WebPushService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.fake_push_service import ServedFakePushService
from tests.support.supervisor import Supervise

ENV = "env-a"


LOGGER = "app.services.notification_reconcile_service"


SUPERVISOR_LOGGER = "app.services.supervisor"


DECISION = "```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n"


QUESTION = "```question id=Q1\n```\n"


@dataclass(frozen=True)
class _Built:
    service: NotificationReconcileService
    supervisor: Supervisor
    coordinator: LifecycleCoordinator
    pages: AppPageService
    """The pages on the same supervisor, which the reconcile does not read."""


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


def _pushes(fake: ServedFakePushService, browser: FakeSubscription) -> list[FakePush]:
    return fake.pushes(browser.endpoint)


def _bodies(fake: ServedFakePushService, browser: FakeSubscription) -> list[str]:
    return [push.body for push in fake.pushes(browser.endpoint)]
