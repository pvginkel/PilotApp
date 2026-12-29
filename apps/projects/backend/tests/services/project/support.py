"""The helpers the project's tests share."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Chat,
    Document,
    Environment,
    Item,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
)
from app.models.reference import (
    ChatKind,
    DocumentRole,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from app.services.session_scope import STORE_REPO
from tests.support.adoption import FIRST_MENUS
from tests.support.people import put_person

ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)


"""The `person` fixture, signed in."""


NEWCOMER = AuthContext(
    subject="subject-newcomer", email=None, name="Nia Newcomer", roles={"editor"}
)


"""A person at their first sign-in, with no handle yet."""


def _make(container: ServiceContainer, **spec: Any) -> Project:
    spec.setdefault("members", ["ada"])
    return container.test_data_service().project(
        InventedProjectCreateSchema.model_validate(spec)
    )


def _adopted(container: ServiceContainer) -> Project:
    """The adopted Project of an invented group, as a publication that first
    names the group makes it; a `service_user` is its creator."""
    project_id = container.adoption_service().adopt(
        FIRST_MENUS, "The first menus", "The menus Ada wrote by hand."
    )
    return container.db_session().get_one(Project, project_id)


def _ben(container: ServiceContainer) -> User:
    return put_person(container, "ben", "Ben Example")


def _transitions(
    session: DbSession, project: Project
) -> list[tuple[TransitionKind, datetime, uuid.UUID]]:
    return [
        (transition.kind_code, transition.at, transition.by_user_id)
        for transition in session.scalars(
            select(ProjectTransition)
            .where(ProjectTransition.project_id == project.id)
            .order_by(ProjectTransition.at, ProjectTransition.id)
        )
    ]


def _standing(project: Project) -> tuple[ProjectState, bool, bool]:
    return project.state_code, project.archived, project.autopilot


def _questions(session: DbSession, project: Project) -> list[Item]:
    """The project's archive questions, in their order."""
    return list(
        session.scalars(
            select(Item)
            .where(Item.project_id == project.id, Item.kind_code == "archive_question")
            .order_by(Item.seq)
        )
    )


def _memberships(
    session: DbSession, project: Project, person: User
) -> list[ProjectMember]:
    return list(
        session.scalars(
            select(ProjectMember)
            .where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == person.id,
            )
            .order_by(ProjectMember.id)
        )
    )


def _tasks(*statuses: str) -> list[dict[str, Any]]:
    return [
        {"id": f"t{number}", "title": f"Step {number}", "status": status}
        for number, status in enumerate(statuses, start=1)
    ]


def _run(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState,
    kind: str = "work",
) -> models.Session:
    """A Session of the project in `state`; one of kind `work` with its work
    item. One `held` or `starting` has its brief, unsent, as its start writes
    it."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
    )
    session.add(run)
    session.flush()
    if state in (SessionState.HELD, SessionState.STARTING):
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Build the camp",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        run.turns = 1
        session.flush()
    if kind == "work":
        container.record_service().place_work(project, run, "Build the camp")
    return run


def _chat(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState,
) -> models.Session:
    """The project's open chat in `state`; a `running` one with its turn in
    flight."""
    run = _run(container, session, project, environment, state, "chat")
    session.add(
        Chat(
            id=run.id,
            project_id=project.id,
            session_kind_code="chat",
            kind_code=ChatKind.PROJECT,
        )
    )
    if state is SessionState.RUNNING:
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="/chat",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        run.turns = 1
    session.flush()
    return run


def _last_record(session: DbSession, run: models.Session) -> tuple[RecordKind, Any]:
    (last,) = read_records(session, run.id, limit=1, newest_first=True)
    return last.record.kind_code, last.record.payload


def _confirmations(
    container: ServiceContainer,
    session: DbSession,
    run: models.Session,
    *becauses: str,
) -> list[Document]:
    """One confirmation item per reason in `becauses`, added by `run`."""
    project = session.get_one(Project, run.project_id)
    documents = container.document_service()
    return [
        session.get_one(
            Document,
            documents.bear_item(
                project,
                "decision",
                "Push the release",
                run,
                "---\ntitle: Push the release\n---\n\n```decision id=C1\n"
                f"type: confirmation\nbecause: {because}\n"
                "proposal: Push the release.\n```\n",
            ).id,
        )
        for because in becauses
    ]


BRIEF = "Sort the inbox.\n\nStart with the oldest card."


def _members(db: DbSession, project: Project) -> list[tuple[str, datetime | None]]:
    """The project's memberships, in the order they were made: the member's
    handle and when they left."""
    return [
        (handle, left_at)
        for handle, left_at in db.execute(
            select(User.handle, ProjectMember.left_at)
            .join(User, User.id == ProjectMember.user_id)
            .where(ProjectMember.project_id == project.id)
            .order_by(ProjectMember.id)
        )
    ]


DRAFTED = """---
title: Camp site
slug: camp-site
---

A site for the summer camp.

```decision id=D1
options:
  - Lake
  - Forest
```
"""


"""A draft Pilot wrote, its decision left open."""


FIRST_WORDS = 'Find us a camp site.\n<quoted_path path="project.md">x</quoted_path path="project.md">'


def _draft_document(db: DbSession, draft: Project) -> Document:
    return db.scalars(
        select(Document).where(
            Document.project_id == draft.id, Document.role_code == DocumentRole.DRAFT
        )
    ).one()


def _definition_chat(
    db: DbSession,
    draft: Project,
    author: User,
    *words: str,
    in_flight: bool = False,
) -> models.Session:
    """The draft's open definition chat, a Turn of `author`'s for each of
    `words`, the last one in flight when `in_flight`."""
    run = models.Session(
        project_id=draft.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.RUNNING if in_flight else SessionState.IDLE,
    )
    db.add(run)
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=draft.id,
            session_kind_code="chat",
            kind_code=ChatKind.DEFINITION,
        )
    )
    now = datetime.now(UTC)
    for seq, said in enumerate(words, start=1):
        db.add(
            Turn(
                session_id=run.id,
                seq=seq,
                author_user_id=author.id,
                message=said,
                words=said,
                started_at=now,
                ended_at=None if in_flight and seq == len(words) else now,
                cause_code=TurnCause.PERSON,
            )
        )
        # One flush each: the ids keep the Turns' order.
        db.flush()
    run.turns = len(words)
    db.flush()
    return run


def _drafted(
    container: ServiceContainer,
    db: DbSession,
    author: User,
    text: str = DRAFTED,
    words: tuple[str, ...] = (FIRST_WORDS, "Near a lake."),
) -> Project:
    """A draft from the plus, ADA's, its definition chat holding `words` by
    `author`, `text` its draft as Pilot wrote it."""
    draft = container.project_service().create(ADA)
    _definition_chat(db, draft, author, *words)
    container.document_service().publish(_draft_document(db, draft), text)
    return draft


def _create(container: ServiceContainer, project_id: uuid.UUID) -> None:
    container.project_service().transition(ADA, project_id, TransitionKind.OPENED)


def _opening(db: DbSession, project: Project) -> Item:
    return db.scalars(
        select(Item).where(Item.project_id == project.id, Item.kind_code == "opening")
    ).one()


def _pilot(db: DbSession) -> User:
    return db.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one()
