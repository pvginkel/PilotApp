"""The helpers the wait service's tests share."""

import json
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import (
    CardTransition,
    Item,
    Project,
    User,
    Wait,
    WaitFiring,
)
from app.models.reference import ProjectState, SessionState, UserKind, WorkTrigger
from app.services.container import ServiceContainer
from app.services.wait_service import ReportedTransition, WaitService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.environments import environment_rows

NOTE = "ANS-312 read Done at 09:40; the rollout goes on"


def _service(container: ServiceContainer) -> WaitService:
    service: WaitService = container.wait_service()
    return service


def _pilot(db: DbSession) -> User:
    return db.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one()


def _ahead(hours: int = 1) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) + timedelta(hours=hours)


def _card_wait(
    container: ServiceContainer, project: Project, creator: models.Session
) -> Item:
    return _service(container).add_card_wait(
        project, creator, "Slice 058 completes", ["ANS-312"], ["Done"], None
    )


def _opened(db: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug = "camp"
    project.name = "Camp"
    db.flush()
    return project


AT = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)


def _transition(card: str = "ANS-312", to_state: str = "Done") -> ReportedTransition:
    return ReportedTransition(
        card=card, from_state="In Progress", to_state=to_state, at=AT, by="pieter"
    )


def _other_project(session: DbSession, person: User) -> tuple[Project, models.Session]:
    """A second open project, with a work Session of its own."""
    other = Project(
        created_by_user_id=person.id,
        state_code=ProjectState.OPEN,
        slug="soup-club",
        name="Soup club",
    )
    session.add(other)
    session.flush()
    run = models.Session(
        project_id=other.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash="2" * 64,
        state_code=SessionState.RUNNING,
    )
    session.add(run)
    session.flush()
    return other, run


def _overdue(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    creator: models.Session,
) -> Item:
    """A timed wait whose due time passed five minutes ago, as a restart
    finds one that came due while no process ran."""
    added = _service(container).add_timed_wait(
        project, creator, "ESO refreshes", _ahead(), None
    )
    session.get_one(Wait, added.id).due_at = datetime.now(UTC) - timedelta(minutes=5)
    session.flush()
    return added


def _firings(db: DbSession, wait_id: uuid.UUID) -> list[WaitFiring]:
    return list(
        db.scalars(
            select(WaitFiring)
            .where(WaitFiring.wait_id == wait_id)
            .order_by(WaitFiring.seq)
        )
    )


def _transitions(db: DbSession) -> list[CardTransition]:
    return list(db.scalars(select(CardTransition).order_by(CardTransition.id)))


def _shown_firings(
    container: ServiceContainer, project: Project, wait_id: uuid.UUID
) -> list[dict[str, object]]:
    """The wait's firings as the project's `timeline.json` carries them."""
    text = container.view_service().timeline(project).text
    item = next(
        each for each in json.loads(text)["items"] if each["id"] == str(wait_id)
    )
    firings: list[dict[str, object]] = item["firings"]
    return firings


def _not_firable(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    wait: Item,
    creator: models.Session,
    how: str,
) -> None:
    """`wait` left where the server fires it not: done, or its project
    finished, archived or a draft."""
    match how:
        case "done":
            _service(container).close(
                project,
                session.get_one(Wait, wait.id),
                _pilot(session),
                creator.id,
                NOTE,
            )
        case "finished":
            project.state_code = ProjectState.FINISHED
        case "archived":
            project.archived = True
        case "draft":
            project.state_code = ProjectState.DRAFT
            project.slug = None
    session.flush()
    clear_after_commit_callbacks()


NOT_FIRABLE = ["done", "finished", "archived", "draft"]


def _committed_overdue(container: ServiceContainer) -> uuid.UUID:
    """An open project's timed wait whose due time has passed, committed."""
    with scoped_session(container) as db:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add_all([person, *environment_rows("env-1", "Example-1")])
        db.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="camp",
            name="Camp",
        )
        db.add(project)
        db.flush()
        run = models.Session(
            project_id=project.id,
            environment_id="env-1",
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        db.add(run)
        db.flush()
        return _overdue(db, container, project, run).id


def _in_thread[T](run: Callable[[], T]) -> T:
    """`run`'s result, run on a thread of its own: another process's
    transaction, on a database session of its own."""
    results: list[T] = []
    thread = threading.Thread(target=lambda: results.append(run()))
    thread.start()
    thread.join(timeout=30)
    assert results, "the other process did not finish"
    return results[0]


def _fired(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    creator: models.Session,
    ago: timedelta = timedelta(minutes=1),
) -> Item:
    """An open card wait of `project`'s, fired once by a transition `ago`."""
    _opened(session, project)
    added = _card_wait(container, project, creator)
    assert _service(container).fire_transition(_transition()) == 1
    for firing in _firings(session, added.id):
        firing.fired_at = datetime.now(UTC) - ago
    session.flush()
    clear_after_commit_callbacks()
    return added


def _run(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    wait: Item,
    state: SessionState,
    *,
    turns: int = 1,
    conversation: str | None = None,
    turn_ended_at: datetime | None = None,
) -> models.Work:
    """A run of `wait`, a `wait_fired` job in `state`, as the batcher places
    it and the gate and the relay leave it."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex,
        state_code=state,
        turns=turns,
        conversation_id=conversation,
        turn_ended_at=turn_ended_at,
    )
    session.add(job)
    session.flush()
    work = container.record_service().place_work(
        project,
        job,
        "Checking the wait",
        trigger=WorkTrigger.WAIT_FIRED,
        trigger_item_id=wait.id,
    )
    clear_after_commit_callbacks()
    return work
