"""`pilot-store`, the brain's tools (TD §4.5, F86): the gate that admits a
chat's or a job's Session while its turn runs, and the tools that act on its
project, each call that changed the record writing its Effect (F41),
`ask_writer` its Writer Question (DB decision 59), and `note` and `alert`
their Pilot Note and Send Alert (DB decision 84)."""

import functools
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine import researches
from app.engine.attachments import MAX_CALL_FILES, MAX_CALL_SIZE, copied
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.claims import standing
from app.engine.paths import TIMELINE, tree_path
from app.exceptions import (
    AuthenticationException,
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
)
from app.models import (
    Attachment,
    Block,
    Chat,
    ClaimAssignment,
    ClarificationRun,
    Document,
    Effect,
    Environment,
    Item,
    ItemAttachment,
    PilotNote,
    PlanTask,
    Project,
    ProjectTransition,
    ResearchAssignment,
    SendAlert,
    Turn,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    AnswerChannel,
    ChatKind,
    EffectKind,
    ProjectState,
    RecordKind,
    SessionState,
    TaskStatus,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_store import AddItemRequestSchema
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_client import FILE_SIZE_CAP, ControllerClient
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.pilot_server import token_hash
from app.services.pilot_store_brain import Brain
from app.services.pilot_store_notes import PASS_QUESTIONS_TOTAL
from app.services.pilot_store_service import PilotStoreService
from app.services.session_record_service import read_records
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.working_on import holds
from app.services.working_on_reading import Reading
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.debriefs import give_debrief, placed_notice
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import (
    GRANTS_OFF,
    GRANTS_ON,
    granted,
    grants_file,
    put_grants,
    store_grants,
)
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise, metric_value
from tests.support.working_on import Camp

TOKEN = "brain-token"

TOOL_USE_ID = "toolu_01"

DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```
"""

CAMP_PLAN = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```question id=Q1
default: The lake
```
"""

SETTLED_PLAN = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```

```question id=Q1
answer: The lake
by: agent
at: 2026-10-12T09:30:00Z
```
"""

NOTICE = "# The lake is open\n"

REVIEW = """---
title: Camp survey
---

The lake and the forest compared.
"""

DRAFT = """---
title: Camp
slug: camp
---

```question id=Q1
default: The lake
```
"""

REGISTERED = "/work/Example/docs/survey.md"

CUT_OVER = """Two actions for the cut-over.

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
note: Rotating the CI token, its own work item
```

```action id=A2
```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""

ONE_BLOCK_SETTLED = """```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""

ONE_BLOCK_CLAIMED = """```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
```
"""

REGISTERED_TEXT = """Two asks about the camp.

```question id=Q1
```

```question id=Q2
```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


def _brain(
    db: DbSession,
    project: Project,
    environment: Environment,
    kind: str = "chat",
    *,
    state: SessionState = SessionState.RUNNING,
    token: str = TOKEN,
) -> models.Session:
    """A Session of `kind` whose bearer is `token`, its one Turn in flight."""
    now = datetime.now(UTC)
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/PilotProjects",
        token_hash=token_hash(token),
        state_code=state,
        turns=1,
        turn_started_at=now,
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Go on.",
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    return run


def _admitted(run: models.Session) -> Brain:
    return Brain(run.id, run.project_id, run.kind_code)


def _chat(
    db: DbSession, run: models.Session, kind: ChatKind = ChatKind.DEFINITION
) -> models.Session:
    """`run` a chat of its project, its draft's definition chat by default."""
    db.add(
        Chat(
            id=run.id,
            project_id=run.project_id,
            session_kind_code="chat",
            kind_code=kind,
        )
    )
    db.flush()
    return run


def _draft_block(db: DbSession, draft: Document, local_id: str) -> Block:
    return db.scalars(
        select(Block).where(Block.document_id == draft.id, Block.local_id == local_id)
    ).one()


def _service(container: ServiceContainer) -> PilotStoreService:
    service: PilotStoreService = container.pilot_store_service()
    return service


def _bear(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    kind: str,
    title: str,
    text: str,
) -> Item:
    return container.document_service().bear_item(project, kind, title, run, text)


def _block(db: DbSession, item: Item, local_id: str) -> Block:
    return db.scalars(
        select(Block).where(Block.document_id == item.id, Block.local_id == local_id)
    ).one()


def _registered(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    text: str = REGISTERED_TEXT,
) -> Item:
    """A document a worker registered, read at its run's end."""
    worker = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash("worker-token"),
        state_code=SessionState.IDLE,
    )
    db.add(worker)
    db.flush()
    documents = container.document_service()
    item = documents.register(project, worker, REGISTERED).item
    documents.publish_read(db.get_one(Document, item.id), text, worker.id)
    return item


def _work(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A work item's Session in `state`, its brief its Turn."""
    now = datetime.now(UTC)
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash(f"work-{uuid.uuid4()}"),
        state_code=state,
        turns=1,
        turn_started_at=now,
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Pitch it.",
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
    )
    container.record_service().place_work(project, run, "Pitching the tent")
    return run


def _pass(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    run: models.Session,
    *,
    token: str = TOKEN,
) -> models.Session:
    """The job after the turn of the worker's run `run`, the pre-ruling pass,
    its turn in flight, its bearer `token`."""
    job = _brain(db, project, environment, "job", token=token)
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling camp/2",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    return job


def _plan_task(project: Project, task_id: str) -> PlanTask:
    return PlanTask(
        project_id=project.id,
        task_id=task_id,
        position=1,
        title="The camp",
        status_code=TaskStatus.PENDING,
    )


def _other_project(db: DbSession, person: User) -> Project:
    other = Project(created_by_user_id=person.id)
    db.add(other)
    db.flush()
    return other


def _opened(db: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug = "camp"
    project.name = "Camp"
    db.flush()
    return project


def _pilot(db: DbSession) -> User:
    return db.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one()


def _moved(events: list[EngineEvent], path: str) -> str:
    """The hash the last of `events` that moved `path`'s gave it."""
    return [
        event.hash
        for event in events
        if isinstance(event, TreeHashMoved) and event.path == path
    ][-1]


def _effects(db: DbSession) -> list[Effect]:
    return list(db.scalars(select(Effect).order_by(Effect.id)))


def _effect_record(db: DbSession, run: models.Session) -> Any:
    """The payload of the Session's one record, its call's effect."""
    [stored] = read_records(db, run.id, limit=10)
    assert (stored.record.kind_code, stored.turn) == (RecordKind.SERVER, 1)
    return stored.record.payload


class TestPilotStoreServiceAdmit:
    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_chats_or_a_jobs_bearer_names_its_session_while_its_turn_runs(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: str,
    ) -> None:
        run = _brain(session, project, environment, kind)
        _brain(session, project, environment, kind, token="another-token")

        brain = _service(container).admit(f"Bearer {TOKEN}")

        assert brain == Brain(run.id, project.id, kind)

    @pytest.mark.parametrize(
        ("authorization", "message"),
        [
            (None, "Cannot call pilot-store because the request carries no bearer"),
            (
                f"bearer {TOKEN}",
                "Cannot call pilot-store because the request carries no bearer",
            ),
            (
                "Bearer an-unknown-token",
                "Cannot call pilot-store because no session has the request's bearer",
            ),
        ],
    )
    def test_no_bearer_or_one_no_session_has_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        authorization: str | None,
        message: str,
    ) -> None:
        _brain(session, project, environment)

        with pytest.raises(AuthenticationException) as refused:
            _service(container).admit(authorization)

        assert refused.value.message == message

    def test_a_work_items_bearer_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "work")

        with pytest.raises(AuthorizationException) as refused:
            _service(container).admit(f"Bearer {TOKEN}")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {run.id} is a work session,"
            " not a chat's or a job's"
        )

    @pytest.mark.parametrize(
        "state",
        [
            SessionState.HELD,
            SessionState.STARTING,
            SessionState.IDLE,
            SessionState.STOPPED,
            SessionState.ENDED,
            SessionState.FAILED,
        ],
    )
    def test_a_session_whose_turn_does_not_run_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        run = _brain(session, project, environment, state=state)

        with pytest.raises(AuthorizationException) as refused:
            _service(container).admit(f"Bearer {TOKEN}")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {run.id} has no turn running"
        )


class TestPilotStoreServiceAnswer:
    def test_the_answer_is_the_persons_through_the_chat_and_its_effect_the_calls(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        line = _service(container).answer(
            _admitted(run),
            f"{item.id}/D1",
            "Dome",
            "ada",
            note="The dome, it stands up in five minutes.",
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        block = _block(session, item, "D1")
        assert (
            block.answer,
            block.answered_by_user_id,
            block.via_code,
            block.note,
        ) == (
            "Dome",
            person.id,
            AnswerChannel.CHAT,
            "The dome, it stands up in five minutes.",
        )
        assert item.done_at is None
        assert (line.verb, line.label) == ("Answered", "D1 · Camp plan")
        payload = _effect_record(session, run)
        assert payload == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Answered",
                "label": "D1 · Camp plan",
                "itemId": str(item.id),
                "blockId": f"{item.id}/D1",
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.block_id, effect.item_id) == (
            EffectKind.ANSWERED,
            block.id,
            None,
        )

    @pytest.mark.usefixtures("placing")
    def test_the_answer_to_a_one_ask_item_is_its_done_and_places_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """A close the chat records on a person's behalf is theirs, and the
        chat's own turn carries it out (P-182), which takes the item: no Undo
        after it (D225)."""
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        _service(container).answer(
            _admitted(run),
            f"{item.id}/D1",
            "Tunnel",
            "ada",
            note=None,
            to=None,
            tool_use_id=None,
        )

        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)
        assert _effect_record(session, run)["toolUseId"] is None
        assert _jobs_after(session, item) == []
        assert item.consumed_session_id == run.id
        assert container.record_service().offers_undo(item) is False

    def test_a_deferral_the_person_asks_for_is_recorded_with_its_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        _service(container).answer(
            _admitted(run),
            f"{item.id}/Q1",
            "deferred",
            "ada",
            note="Ask again at the site.",
            to="plan",
            tool_use_id=TOOL_USE_ID,
        )

        block = _block(session, item, "Q1")
        assert (block.answer, block.via_code) == ("deferred", AnswerChannel.CHAT)

    def test_a_registered_document_with_no_title_is_named_by_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _registered(session, container, project, environment)
        assert item.title is None

        line = _service(container).answer(
            _admitted(run),
            f"{item.id}/Q1",
            "The lake",
            "ada",
            note=None,
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        assert line.label == "Q1 · survey.md"

    def test_a_block_of_another_projects_item_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="theirs"),
            "decision",
            "Which tent?",
            DECISION,
        )
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{theirs.id}/D1",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Item {theirs.id} was not found"
        assert _block(session, theirs, "D1").answer is None

    def test_a_block_of_an_item_with_no_text_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        work = _work(session, container, project)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{work.id}/D1",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Block {work.id}/D1 was not found"

    def test_a_block_its_document_does_not_hold_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{item.id}/D9",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Block {item.id}/D9 was not found"

    @pytest.mark.parametrize("handle", ["nobody", "agent"])
    def test_a_handle_no_person_has_is_not_found_and_nothing_is_recorded(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        handle: str,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{item.id}/D1",
                "Dome",
                handle,
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == f"Person {handle} was not found"
        assert _block(session, item, "D1").answer is None
        assert _effects(session) == []

    def test_an_answer_the_record_refuses_records_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).answer(
                _admitted(run),
                f"{item.id}/D1",
                "deferred",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message.endswith("because `deferred` names no `to`")
        assert _effects(session) == []
        assert read_records(session, run.id, limit=10) == []


class TestPilotStoreServiceAnswerDraft:
    """In a draft's definition chat, `answer` takes the draft's asks by
    `project.md/<local id>` (F47.4, F42.1); nowhere else."""

    def test_in_its_definition_chat_the_drafts_ask_is_answered_into_project_md(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))

        line = _service(container).answer(
            _admitted(run),
            "project.md/Q1",
            "The lake",
            "ada",
            note="By the water, for the swim.",
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        block = _draft_block(session, draft, "Q1")
        assert (
            block.answer,
            block.answered_by_user_id,
            block.via_code,
            block.note,
        ) == ("The lake", person.id, AnswerChannel.CHAT, "By the water, for the swim.")
        assert draft.published_text is not None
        assert "answer: The lake\nby: ada\n" in draft.published_text
        assert project.state_code is ProjectState.DRAFT
        assert (line.verb, line.label) == ("Answered", "Q1 · Camp")
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Answered",
                "label": "Q1 · Camp",
                "blockId": "project.md/Q1",
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.block_id, effect.item_id) == (
            EffectKind.ANSWERED,
            block.id,
            None,
        )

    def test_a_draft_with_no_title_is_named_by_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        container.document_service().bear_draft(project, "```question id=Q1\n```\n")
        run = _chat(session, _brain(session, project, environment))

        line = _service(container).answer(
            _admitted(run),
            "project.md/Q1",
            "The lake",
            "ada",
            note=None,
            to=None,
            tool_use_id=TOOL_USE_ID,
        )

        assert line.label == "Q1 · project.md"

    def test_answering_it_again_replaces_the_answer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))
        answer = functools.partial(
            _service(container).answer,
            _admitted(run),
            "project.md/Q1",
            person="ada",
            note=None,
            to=None,
            tool_use_id=None,
        )

        answer(value="The lake")
        answer(value="The forest")

        assert _draft_block(session, draft, "Q1").answer == "The forest"
        assert len(_effects(session)) == 2

    @pytest.mark.parametrize(
        "kind",
        [
            pytest.param(ChatKind.PROJECT, id="the project's chat"),
            pytest.param(ChatKind.DEFINITION, id="its definition chat past Create"),
        ],
    )
    def test_past_create_no_chat_answers_the_drafts_ask(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: ChatKind,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment), kind)
        _opened(session, project)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).answer(
                _admitted(run),
                "project.md/Q1",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot answer block project.md/Q1 because `project.md` takes answers"
            " in its draft's definition chat alone"
        )
        assert _draft_block(session, draft, "Q1").answer is None
        assert _effects(session) == []

    def test_a_job_answers_no_ask_of_the_draft(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _brain(session, project, environment, "job")

        with pytest.raises(InvalidOperationException):
            _service(container).answer(
                _admitted(run),
                "project.md/Q1",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert _draft_block(session, draft, "Q1").answer is None

    def test_an_ask_the_draft_does_not_hold_is_not_found_by_its_name(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).answer(
                _admitted(run),
                "project.md/Q9",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message == "Block project.md/Q9 was not found"
        assert _effects(session) == []

    def test_the_record_refuses_an_answer_of_an_archived_draft(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT)
        run = _chat(session, _brain(session, project, environment))
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).answer(
                _admitted(run),
                "project.md/Q1",
                "The lake",
                "ada",
                note=None,
                to=None,
                tool_use_id=TOOL_USE_ID,
            )

        assert refused.value.message.endswith("because its project is archived")
        assert _draft_block(session, draft, "Q1").answer is None
        assert _effects(session) == []


class TestPilotStoreServiceMark:
    @pytest.mark.usefixtures("placing")
    def test_done_for_a_person_takes_the_recommendations_and_is_their_mark(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        line = _service(container).mark(
            _admitted(run), item.id, "done", "ada", TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == ("marked", person.id)
        assert item.consumed_session_id == run.id
        assert _block(session, item, "D1").answer == "Dome"
        assert (line.verb, line.label) == ("Marked done", "Camp plan")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Marked done",
            "label": "Camp plan",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.MARKED, item.id)
        assert _jobs_after(session, item) == []

    def test_done_for_a_person_takes_no_recommendation_pilots_note_differs_on(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)
        service = _service(container)
        service.note(
            _admitted(run),
            item.id,
            f"{item.id}/D1",
            text=None,
            suggested_answer="Tunnel",
            suggested_note=None,
            offer=None,
        )

        with pytest.raises(InvalidOperationException) as refused:
            service.mark(_admitted(run), item.id, "done", "ada", TOOL_USE_ID)

        assert refused.value.cause == (
            "these blocks have neither an answer nor a recommendation: D1 (Pilot's"
            " note on D1 suggests another answer than its recommendation)"
        )
        assert item.done_at is None
        assert _block(session, item, "D1").answer is None
        assert _effects(session) == []

    @pytest.mark.parametrize(
        ("kind", "title", "text", "mark", "verb", "undo"),
        [
            ("notice", "The lake is open", NOTICE, "read", "Marked read", True),
            ("review", "Camp survey", REVIEW, "reviewed", "Marked reviewed", False),
        ],
    )
    @pytest.mark.usefixtures("placing")
    def test_read_and_reviewed_are_the_persons_mark_and_start_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        kind: str,
        title: str,
        text: str,
        mark: Any,
        verb: str,
        undo: bool,
    ) -> None:
        """A notice's Read keeps its Undo; a review's Reviewed is carried out
        by the chat's turn, which takes it (D225)."""
        run = _brain(session, project, environment)
        item = _bear(container, project, run, kind, title, text)

        line = _service(container).mark(_admitted(run), item.id, mark, "ada", None)

        assert (item.done_cause_code, item.done_by_user_id) == ("marked", person.id)
        assert (line.verb, line.label) == (verb, title)
        assert _jobs_after(session, item) == []
        assert container.record_service().offers_undo(item) is undo

    def test_without_for_done_is_pilots_on_a_document_it_settled_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", SETTLED_PLAN)

        line = _service(container).mark(
            _admitted(run), item.id, "done", None, TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _pilot(session).id,
        )
        assert (line.verb, line.label) == ("Marked done", "Camp plan")
        assert _jobs_after(session, item) == []

    def test_without_for_a_document_not_settled_whole_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", CAMP_PLAN)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, "done", None, None)

        assert refused.value.message.endswith(
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: D1, Q1"
        )
        assert _effects(session) == []

    @pytest.mark.parametrize("mark", ["read", "reviewed"])
    def test_without_for_read_and_reviewed_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        mark: Any,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake is open", NOTICE)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, mark, None, None)

        assert refused.value.message == (
            f"Cannot mark item {item.id} {mark} because Pilot's own mark is Done, on"
            " a document it settled whole: Read and Reviewed are a person's, named"
            " by `for`"
        )
        assert item.done_at is None

    @pytest.mark.usefixtures("placing")
    def test_read_for_a_member_marks_a_debrief_notice_theirs_with_undo(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 613: on a member's word, as a notice's Read: no job, and no
        Session consumes it."""
        run = _brain(session, project, environment)
        notice = placed_notice(
            session, container, project, _work(session, container, project)
        )

        line = _service(container).mark(
            _admitted(run), notice.id, "read", "ada", TOOL_USE_ID
        )

        assert (notice.done_cause_code, notice.done_by_user_id) == (
            "marked",
            person.id,
        )
        assert notice.consumed_session_id is None
        assert (line.verb, line.label) == ("Marked read", "Debrief · Pitching the tent")
        assert _jobs_after(session, notice) == []
        assert container.record_service().offers_undo(notice) is True

    @pytest.mark.parametrize(
        ("mark", "cause"),
        [
            (
                "read",
                "Pilot's own mark is Done, on a document it settled whole: Read and"
                " Reviewed are a person's, named by `for`",
            ),
            ("done", "a debrief_notice item is not done by Done"),
        ],
    )
    def test_without_for_a_debrief_notice_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        mark: Any,
        cause: str,
    ) -> None:
        """DB 613: Pilot never closes one on its own word."""
        run = _brain(session, project, environment)
        notice = placed_notice(
            session, container, project, _work(session, container, project)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), notice.id, mark, None, None)

        assert refused.value.cause == cause
        assert notice.done_at is None
        assert _effects(session) == []

    def test_a_mark_its_kind_does_not_take_is_the_records_refusal(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, "read", "ada", None)

        assert refused.value.message.endswith("a decision item is not marked Read")
        assert _effects(session) == []

    def test_an_item_of_another_project_and_a_handle_no_person_has_are_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="theirs"),
            "notice",
            "The lake is open",
            NOTICE,
        )
        run = _brain(session, project, environment)
        mine = _bear(container, project, run, "notice", "The lake is open", NOTICE)
        service = _service(container)

        with pytest.raises(RecordNotFoundException) as not_mine:
            service.mark(_admitted(run), theirs.id, "read", "ada", None)
        with pytest.raises(RecordNotFoundException) as no_person:
            service.mark(_admitted(run), mine.id, "read", "nobody", None)

        assert not_mine.value.message == f"Item {theirs.id} was not found"
        assert no_person.value.message == "Person nobody was not found"

    def test_without_for_done_takes_a_registered_document_of_one_block_settled(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment, ONE_BLOCK_SETTLED)
        assert item.kind_code == "question"

        line = _service(container).mark(
            _admitted(run), item.id, "done", None, TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _pilot(session).id,
        )
        assert (line.verb, line.label) == ("Marked done", "survey.md")

    def test_without_for_an_action_claimed_and_not_yet_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment, ONE_BLOCK_CLAIMED)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(_admitted(run), item.id, "done", None, None)

        assert refused.value.message.endswith(
            "Pilot marks done only a document it settled whole, and these blocks"
            " are unanswered: A1"
        )
        assert item.done_at is None
        assert _effects(session) == []


class TestPilotStoreServiceCancelAsk:
    @pytest.mark.usefixtures("placing")
    def test_the_ask_is_called_off_for_the_person_its_effect_a_mark(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        line = _service(container).cancel_ask(
            _admitted(run), item.id, "ada", TOOL_USE_ID
        )

        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        assert _block(session, item, "D1").answer is None
        assert (line.verb, line.label, line.item_id) == (
            "Cancelled",
            "Which tent?",
            item.id,
        )
        assert _effect_record(session, run)["effect"] == {
            "verb": "Cancelled",
            "label": "Which tent?",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.MARKED, item.id)
        assert _jobs_after(session, item) == []

    def test_a_registered_document_is_the_records_refusal_and_writes_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _registered(session, container, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).cancel_ask(_admitted(run), item.id, "ada", TOOL_USE_ID)

        assert refused.value.cause == (
            "a document a work item's run registered is called off by the Cancel"
            " on its page, which ends that run"
        )
        assert item.done_at is None
        assert _effects(session) == []

    def test_a_debrief_notice_is_the_records_refusal_and_writes_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 613: the chat's cancel is refused on it, as on every item DB
        297 does not name."""
        run = _brain(session, project, environment)
        notice = placed_notice(
            session, container, project, _work(session, container, project)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).cancel_ask(
                _admitted(run), notice.id, "ada", TOOL_USE_ID
            )

        assert refused.value.cause == "a debrief_notice item is no ask"
        assert notice.done_at is None
        assert _effects(session) == []

    def test_an_item_of_another_project_and_an_unknown_person_are_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="other-token"),
            "decision",
            "Which tent?",
            DECISION,
        )
        service = _service(container)

        with pytest.raises(RecordNotFoundException) as not_ours:
            service.cancel_ask(_admitted(run), theirs.id, "ada", TOOL_USE_ID)
        with pytest.raises(RecordNotFoundException) as nobody:
            service.cancel_ask(_admitted(run), item.id, "zed", TOOL_USE_ID)

        assert not_ours.value.message == f"Item {theirs.id} was not found"
        assert nobody.value.message == "Person zed was not found"
        assert (item.done_at, theirs.done_at) == (None, None)


CLOSE_REASON = "Replaced by the pitching that takes the groundsheet in"


class TestPilotStoreServiceStopWork:
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.HELD])
    def test_a_work_items_session_is_stopped_by_pilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        run = _brain(session, project, environment)
        work = _work(session, container, project, state)

        line = _service(container).stop_work(_admitted(run), work.id, TOOL_USE_ID)
        clear_after_commit_callbacks()

        assert (work.state_code, work.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot(session).id,
        )
        assert (line.verb, line.label) == ("Stopped", "Pitching the tent")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Stopped",
            "label": "Pitching the tent",
            "itemId": str(work.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.STOPPED, work.id)

    def test_an_item_that_is_no_work_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).stop_work(_admitted(run), item.id, TOOL_USE_ID)

        assert refused.value.message == (
            "Cannot stop Which tent? because it is no work item"
        )

    def test_a_work_item_owed_its_nudge_is_stopped_by_pilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A run halted or paused at its turn's end is stopped, not done
        (D097), and owed its nudge no more."""
        run = _brain(session, project, environment)
        work = _work(session, container, project, SessionState.IDLE)
        work.nudge_owed_at = datetime.now(UTC)

        line = _service(container).stop_work(_admitted(run), work.id, TOOL_USE_ID)
        clear_after_commit_callbacks()

        assert (work.state_code, work.stopped_by_user_id, work.nudge_owed_at) == (
            SessionState.STOPPED,
            _pilot(session).id,
            None,
        )
        assert (line.verb, line.label) == ("Stopped", "Pitching the tent")

    def test_a_work_item_whose_turn_has_ended_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        work = _work(session, container, project, SessionState.IDLE)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).stop_work(_admitted(run), work.id, TOOL_USE_ID)

        assert refused.value.message == (
            "Cannot stop Pitching the tent because its turn has ended"
        )
        assert _effects(session) == []

    def test_a_job_of_pilots_own_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A job has no Resume, so a job Pilot stopped never goes on (F26.3)."""
        run = _brain(session, project, environment)
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash=token_hash(f"job-{uuid.uuid4()}"),
            state_code=SessionState.RUNNING,
        )
        session.add(job)
        session.flush()
        container.record_service().place_work(
            project, job, "Deciding what is next", trigger=WorkTrigger.SETUP
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).stop_work(_admitted(run), job.id, TOOL_USE_ID)

        assert refused.value.message == (
            "Cannot stop Deciding what is next because it is Pilot's own work"
        )
        assert job.state_code is SessionState.RUNNING
        assert _effects(session) == []

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STOPPED])
    def test_with_a_reason_it_is_stopped_and_closed_for_good_in_one_act(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        state: SessionState,
    ) -> None:
        """DB 345, 346, 350: one a Stop takes is stopped by Pilot first; one
        stopped earlier is closed as it stands. The reason is its Work's
        `done_note`, and the call's one Effect stays of kind `stopped`."""
        run = _brain(session, project, environment)
        work = _work(session, container, project, state)
        if state is SessionState.STOPPED:
            work.stopped_by_user_id = person.id
        pilot = _pilot(session)

        line = _service(container).stop_work(
            _admitted(run), work.id, TOOL_USE_ID, reason=CLOSE_REASON
        )
        clear_after_commit_callbacks()

        assert work.state_code == SessionState.STOPPED
        assert work.stopped_by_user_id == (
            pilot.id if state is SessionState.RUNNING else person.id
        )
        item = session.get_one(Item, work.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", pilot.id)
        assert session.get_one(Work, work.id).done_note == CLOSE_REASON
        assert (line.verb, line.label) == ("Closed", "Pitching the tent")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Closed",
            "label": "Pitching the tent",
            "itemId": str(work.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.STOPPED, work.id)

    def test_without_a_reason_one_stopped_already_is_refused_and_stays_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        work = _work(session, container, project, SessionState.STOPPED)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).stop_work(_admitted(run), work.id, TOOL_USE_ID)

        assert refused.value.message == (
            "Cannot stop Pitching the tent because it is stopped already"
        )
        assert session.get_one(Item, work.id).done_at is None

    def test_with_a_reason_a_failed_one_is_closed_as_it_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 345, 347, 350: its Session stays `failed`, and the call's one
        Effect is of kind `stopped`."""
        run = _brain(session, project, environment)
        work = _work(session, container, project, SessionState.FAILED)
        pilot = _pilot(session)

        line = _service(container).stop_work(
            _admitted(run), work.id, TOOL_USE_ID, reason=CLOSE_REASON
        )
        clear_after_commit_callbacks()

        assert (work.state_code, work.stopped_by_user_id) == (SessionState.FAILED, None)
        item = session.get_one(Item, work.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", pilot.id)
        assert session.get_one(Work, work.id).done_note == CLOSE_REASON
        assert (line.verb, line.label) == ("Closed", "Pitching the tent")
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.STOPPED, work.id)

    def test_with_a_reason_one_waiting_on_its_documents_is_closed_as_it_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 345, 350, 651: done at its turn's end, the latest of its
        conversation, a document of it open: its Session stays as that end
        left it, the document open, and the call's one Effect is of kind
        `stopped`."""
        run = _brain(session, project, environment)
        work = _work(session, container, project, SessionState.IDLE)
        work.environment_id = environment.id
        work.conversation_id = "conversation-tent"
        session.flush()
        registered = (
            container.document_service()
            .register(project, work, "/work/Example/docs/tent.md")
            .item
        )
        container.record_service().work_done(work.id, datetime.now(UTC))
        pilot = _pilot(session)

        line = _service(container).stop_work(
            _admitted(run), work.id, TOOL_USE_ID, reason=CLOSE_REASON
        )
        clear_after_commit_callbacks()

        assert work.state_code == SessionState.IDLE
        item = session.get_one(Item, work.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", pilot.id)
        assert session.get_one(Work, work.id).done_note == CLOSE_REASON
        assert registered.done_at is None
        assert (line.verb, line.label) == ("Closed", "Pitching the tent")
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.STOPPED, work.id)

    def test_with_a_reason_one_done_with_no_document_open_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        work = _work(session, container, project, SessionState.IDLE)
        work.conversation_id = "conversation-tent"
        container.record_service().work_done(work.id, datetime.now(UTC))

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).stop_work(
                _admitted(run), work.id, TOOL_USE_ID, reason=CLOSE_REASON
            )

        assert refused.value.message == (
            "Cannot close Pitching the tent because no document of its"
            " conversation is open"
        )
        assert session.get_one(Item, work.id).done_cause_code == "turn_ended"
        assert _effects(session) == []

    def test_with_a_reason_an_item_that_is_no_work_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(RecordNotFoundException):
            _service(container).stop_work(
                _admitted(run), item.id, TOOL_USE_ID, reason=CLOSE_REASON
            )

        assert item.done_at is None

    def test_a_work_item_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _work(session, container, other)
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).stop_work(_admitted(run), theirs.id, TOOL_USE_ID)

        assert refused.value.message == f"Item {theirs.id} was not found"
        assert theirs.state_code == SessionState.RUNNING


class TestPilotStoreServiceFinish:
    def test_the_project_is_finished_by_pilot_its_effect_written_before_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _opened(session, project)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake is open", NOTICE)
        pilot = _pilot(session)

        line = _service(container).finish(_admitted(run), TOOL_USE_ID)
        clear_after_commit_callbacks()

        assert project.state_code == ProjectState.FINISHED
        [transition] = session.scalars(
            select(ProjectTransition).where(
                ProjectTransition.kind_code == TransitionKind.FINISHED
            )
        )
        assert transition.by_user_id == pilot.id
        assert (item.done_cause_code, item.done_by_user_id) == ("finished", pilot.id)
        assert (run.state_code, run.stopped_by_user_id) == (
            SessionState.STOPPED,
            pilot.id,
        )
        assert (line.verb, line.label) == ("Finished", "Camp")
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {"verb": "Finished", "label": "Camp"},
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id, effect.block_id) == (
            EffectKind.FINISHED,
            None,
            None,
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == run.id))
        assert turn.ended_at is None

    @pytest.mark.parametrize(
        ("state", "cause"),
        [
            (ProjectState.DRAFT, "it is a draft"),
            (ProjectState.FINISHED, "it is finished already"),
        ],
    )
    def test_a_draft_or_a_finished_project_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        state: ProjectState,
        cause: str,
    ) -> None:
        if state is ProjectState.FINISHED:
            _opened(session, project).state_code = state
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).finish(_admitted(run), TOOL_USE_ID)

        assert refused.value.message.endswith(f"because {cause}")
        assert run.state_code == SessionState.RUNNING

    def test_a_plain_finish_asks_whether_to_archive_and_archives_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _opened(session, project)
        run = _brain(session, project, environment)

        _service(container).finish(_admitted(run), TOOL_USE_ID)
        clear_after_commit_callbacks()

        assert project.archived is False
        [question] = _archive_questions(session, project)
        assert question.done_at is None
        assert _archived_by(session, project) == []

    def test_with_archive_a_job_archives_as_the_person_whose_close_placed_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        _opened(session, project)
        job = _job_after_close(session, container, project, environment)
        pilot = _pilot(session)

        line = _service(container).finish(_admitted(job), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)
        finished, archived = session.scalars(
            select(ProjectTransition)
            .where(
                ProjectTransition.kind_code.in_(
                    (TransitionKind.FINISHED, TransitionKind.ARCHIVED)
                )
            )
            .order_by(ProjectTransition.id)
        )
        assert (finished.kind_code, finished.by_user_id) == (
            TransitionKind.FINISHED,
            pilot.id,
        )
        assert (archived.kind_code, archived.by_user_id, archived.at) == (
            TransitionKind.ARCHIVED,
            person.id,
            finished.at,
        )
        assert _archive_questions(session, project) == []
        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            pilot.id,
        )
        assert (line.verb, line.label) == ("Finished and archived", "Camp")
        assert _effect_record(session, job) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {"verb": "Finished and archived", "label": "Camp"},
        }
        [effect] = [
            effect
            for effect in _effects(session)
            if effect.kind_code == EffectKind.FINISHED
        ]
        assert (effect.kind_code, effect.item_id, effect.block_id) == (
            EffectKind.FINISHED,
            None,
            None,
        )

    def test_with_archive_an_offers_job_archives_as_the_person_who_took_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        _opened(session, project)
        job = _job_after_offer(session, container, project, environment, person)

        _service(container).finish(_admitted(job), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)
        assert _archived_by(session, project) == [person.id]
        assert _archive_questions(session, project) == []

    def test_with_archive_a_chat_archives_as_the_author_of_its_turn_in_flight(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        _opened(session, project)
        run = _brain(session, project, environment)
        [turn] = session.scalars(select(Turn).where(Turn.session_id == run.id))
        turn.author_user_id = person.id
        turn.words = "Finish and archive it."
        turn.cause_code = TurnCause.PERSON
        session.flush()

        _service(container).finish(_admitted(run), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert project.archived is True
        assert _archived_by(session, project) == [person.id]
        assert _archive_questions(session, project) == []

    def test_with_archive_a_turn_the_server_wrote_archives_as_pilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _opened(session, project)
        run = _brain(session, project, environment)

        _service(container).finish(_admitted(run), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert project.archived is True
        assert _archived_by(session, project) == [_pilot(session).id]
        assert _archive_questions(session, project) == []

    def test_with_archive_a_job_no_persons_close_placed_archives_as_pilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _opened(session, project)
        worker = _work(session, container, project, SessionState.IDLE)
        job = _pass(session, container, project, environment, worker)

        _service(container).finish(_admitted(job), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert project.archived is True
        assert _archived_by(session, project) == [_pilot(session).id]

    def test_with_archive_a_pass_on_a_line_a_person_closed_archives_as_pilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """Only a close places a job as the person's: the job after a worker's
        turn whose line a person marked done is Pilot's own."""
        _opened(session, project)
        worker = _work(session, container, project, SessionState.IDLE)
        line = session.get_one(Item, worker.id)
        line.done_at = datetime.now(UTC)
        line.done_cause_code = "marked"
        line.done_by_user_id = person.id
        session.flush()
        job = _pass(session, container, project, environment, worker)

        _service(container).finish(_admitted(job), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert project.archived is True
        assert _archived_by(session, project) == [_pilot(session).id]

    def test_with_archive_a_refused_finish_archives_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).finish(_admitted(run), TOOL_USE_ID, archive=True)

        assert refused.value.message == (
            "Cannot finish the untitled project because it is a draft"
        )
        assert project.archived is False
        assert _archived_by(session, project) == []

    def test_an_unattended_project_is_archived_with_it_all_by_pilot(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """Without `archive`: `finished`, then at its instant the
        `autopilot_off` and `resumed` it puts and `archived`, each Pilot's, and
        no archive question (F151.5; DB 343; V14)."""
        opened = _opened(session, project)
        opened.unattended = opened.autopilot = opened.paused = True
        session.flush()
        run = _brain(session, project, environment)
        pilot = _pilot(session)

        line = _service(container).finish(_admitted(run), TOOL_USE_ID)
        clear_after_commit_callbacks()

        written = session.execute(
            select(
                ProjectTransition.kind_code,
                ProjectTransition.by_user_id,
                ProjectTransition.at,
            )
            .where(ProjectTransition.project_id == project.id)
            .order_by(ProjectTransition.id)
        ).all()
        at = written[0].at
        assert [tuple(row) for row in written] == [
            (TransitionKind.FINISHED, pilot.id, at),
            (TransitionKind.AUTOPILOT_OFF, pilot.id, at),
            (TransitionKind.RESUMED, pilot.id, at),
            (TransitionKind.ARCHIVED, pilot.id, at),
        ]
        assert (project.state_code, project.archived, project.unattended) == (
            ProjectState.FINISHED,
            True,
            True,
        )
        assert _archive_questions(session, project) == []
        assert (line.verb, line.label) == ("Finished and archived", "Camp")
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {"verb": "Finished and archived", "label": "Camp"},
        }

    def test_an_unattended_projects_archive_is_pilots_whoever_the_call_acts_for(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        _opened(session, project).unattended = True
        session.flush()
        job = _job_after_close(session, container, project, environment)

        line = _service(container).finish(_admitted(job), TOOL_USE_ID, archive=True)
        clear_after_commit_callbacks()

        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)
        assert _archived_by(session, project) == [_pilot(session).id]
        assert _archive_questions(session, project) == []
        assert line.verb == "Finished and archived"


def _job_after_close(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
) -> models.Session:
    """The job after the `person` fixture's close of a decision of Pilot's
    own, its turn in flight, its bearer `TOKEN`."""
    chat = _brain(db, project, environment, token="chat-token")
    item = _bear(container, project, chat, "decision", "Which tent?", DECISION)
    _service(container).answer(
        _admitted(chat),
        f"{item.id}/D1",
        "Tunnel",
        "ada",
        note=None,
        to=None,
        tool_use_id=None,
    )
    job = _brain(db, project, environment, "job")
    container.record_service().place_work(
        project,
        job,
        "Deciding what is next",
        trigger=WorkTrigger.ITEM_DONE,
        trigger_item_id=item.id,
    )
    return job


def _job_after_offer(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    person: User,
) -> models.Session:
    """The job after `person`'s press of Pilot's offer on an open action,
    its turn in flight, its bearer `TOKEN` (DB 630)."""
    noting = _brain(db, project, environment, "job", token="pass-token")
    item = _noted(db, container, project, noting)
    _note(container, noting, item, "A1", offer="Grow the volume")
    note = db.scalars(select(PilotNote)).one()
    note.offer_taken_at = datetime.now(UTC)
    note.offer_taken_by_user_id = person.id
    db.flush()
    job = _brain(db, project, environment, "job")
    container.record_service().place_work(
        project,
        job,
        "Starting the work offered on A1",
        trigger=WorkTrigger.OFFER_TAKEN,
        trigger_note_id=note.id,
    )
    return job


def _archive_questions(db: DbSession, project: Project) -> list[Item]:
    return list(
        db.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "archive_question"
            )
        )
    )


def _archived_by(db: DbSession, project: Project) -> list[uuid.UUID]:
    """Who archived the project, in the order of its `archived` transitions."""
    return list(
        db.scalars(
            select(ProjectTransition.by_user_id)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.ARCHIVED,
            )
            .order_by(ProjectTransition.id)
        )
    )


class TestPilotStoreServiceAskWriter:
    def test_a_jobs_question_is_recorded_with_its_turn_and_counted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        counted = metric_value(PASS_QUESTIONS_TOTAL, project=str(project.id))
        service = _service(container)

        first = service.ask_writer(
            _admitted(job), f"{item.id}/Q2", "Which lake? The north one?"
        )
        second = service.ask_writer(
            _admitted(job), f"{item.id}/Q1", "What does 'the site' mean?"
        )

        assert (first, second) == (["Q2"], ["Q1", "Q2"])
        [turn] = session.scalars(select(Turn).where(Turn.session_id == job.id))
        assert [
            (question.turn_id, question.block_id, question.question)
            for question in session.scalars(
                select(WriterQuestion).order_by(WriterQuestion.id)
            )
        ] == [
            (turn.id, _block(session, item, "Q2").id, "Which lake? The north one?"),
            (turn.id, _block(session, item, "Q1").id, "What does 'the site' mean?"),
        ]
        assert metric_value(PASS_QUESTIONS_TOTAL, project=str(project.id)) == (
            counted + 2
        )
        assert _effects(session) == []
        assert read_records(session, job.id, limit=10) == []

    def test_the_timeline_moves_once_the_question_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        brain, item_id, project_id = _admitted(job), item.id, project.id
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).ask_writer(brain, f"{item_id}/Q1", "Which?")

        assert ProjectChanged(project_id) in engine_events

    def test_a_chats_question_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment, "chat")
        item = _registered(session, container, project, environment)

        with pytest.raises(AuthorizationException) as refused:
            _service(container).ask_writer(_admitted(chat), f"{item.id}/Q1", "Which?")

        assert refused.value.message == (
            f"Cannot ask the writer about block {item.id}/Q1 because session"
            f" {chat.id} is a chat session: the pre-ruling pass, a job's, asks"
        )

    def test_a_blank_question_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "  \n")

        assert refused.value.message.endswith("because the question is blank")

    def test_a_document_pilot_added_is_no_registered_document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _bear(container, project, job, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/D1", "Which?")

        assert refused.value.message.endswith(
            f"because item {item.id} is no registered document"
        )

    def test_a_block_the_document_does_not_hold_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q9", "Which?")

        assert refused.value.message == f"Block {item.id}/Q9 was not found"

    def test_an_answered_block_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        container.record_service().answer(
            session.get_one(Document, item.id), "Q1", person, "The lake"
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        assert refused.value.message.endswith("because block Q1 is answered")

    def test_a_block_asked_about_already_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        service = _service(container)
        service.ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        with pytest.raises(InvalidOperationException) as refused:
            service.ask_writer(_admitted(job), f"{item.id}/Q1", "And?")

        assert refused.value.message.endswith(
            "because its writer was asked about block Q1 already"
        )

    def test_a_done_document_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        container.record_service().close_unanswered(
            _opened(session, project), person, datetime.now(UTC)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        assert refused.value.message.endswith("because the document is done")

    def test_a_document_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _registered(session, container, other, environment)
        job = _brain(session, project, environment, "job")

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).ask_writer(_admitted(job), f"{theirs.id}/Q1", "Which?")

        assert refused.value.message == f"Item {theirs.id} was not found"

    def test_a_job_whose_turn_has_ended_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        for turn in session.scalars(select(Turn).where(Turn.session_id == job.id)):
            turn.ended_at = datetime.now(UTC)
        item = _registered(session, container, project, environment)

        with pytest.raises(AuthorizationException) as refused:
            _service(container).ask_writer(_admitted(job), f"{item.id}/Q1", "Which?")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {job.id} has no turn running"
        )
        assert list(session.scalars(select(WriterQuestion))) == []

    def test_a_retry_of_a_pass_that_asked_asks_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """One round per worker turn: a pass whose run another pass asked
        about, a Retry of it, keeping its trigger item, asks nothing (DB
        254)."""
        run = _work(session, container, project, SessionState.IDLE)
        item = _registered(session, container, project, environment)
        first = _pass(session, container, project, environment, run, token="first")
        service = _service(container)
        service.ask_writer(_admitted(first), f"{item.id}/Q1", "Which?")
        retry = _pass(session, container, project, environment, run)

        with pytest.raises(InvalidOperationException) as refused:
            service.ask_writer(_admitted(retry), f"{item.id}/Q2", "Which lake?")

        assert refused.value.message.endswith(
            "because another pass of the same run asked its writer already:"
            " one round per worker turn"
        )
        assert session.scalar(select(func.count()).select_from(WriterQuestion)) == 1

    def test_a_pass_of_another_run_asks(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        item = _registered(session, container, project, environment)
        first = _pass(
            session,
            container,
            project,
            environment,
            _work(session, container, project, SessionState.IDLE),
            token="first",
        )
        service = _service(container)
        service.ask_writer(_admitted(first), f"{item.id}/Q1", "Which?")
        other = _pass(
            session,
            container,
            project,
            environment,
            _work(session, container, project, SessionState.IDLE),
        )

        assert service.ask_writer(_admitted(other), f"{item.id}/Q2", "Which lake?") == [
            "Q1",
            "Q2",
        ]

    def test_the_pass_after_a_clarification_run_asks_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """One round per worker turn: the job after the writer answered, its
        trigger item the clarification run, asks nothing (DB 256)."""
        run = _work(session, container, project, SessionState.IDLE)
        item = _registered(session, container, project, environment)
        asking = _pass(session, container, project, environment, run, token="first")
        clarifying = _work(session, container, project, SessionState.IDLE)
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        after = _pass(session, container, project, environment, clarifying)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).ask_writer(_admitted(after), f"{item.id}/Q1", "Which?")

        assert refused.value.message.endswith(
            "because the writer has answered the questions of the pass before it:"
            " this pass asks nothing"
        )
        assert list(session.scalars(select(WriterQuestion))) == []


NOTED = """---
title: Camp
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```action id=A1
```

```action id=A2
options:
  - Restart
  - Leave it
```

```question id=Q1
answer: The lake
by: agent
at: 2026-10-12T09:30:00Z
```

```action id=A3
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
done: 2026-10-12T10:00:00Z
```

```action id=A4
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
```
"""
"""Asks a note meets: a decision with a recommendation, an action with no
options, one with options, a question Pilot answered, a claimed action Pilot
did and one it has not done yet."""

CLAIMED = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""
"""An action the pass claimed, the document's one block."""


def _noted(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
) -> Item:
    return _bear(container, project, run, "document", "Camp", NOTED)


def _notes(db: DbSession) -> list[tuple[Any, ...]]:
    """Every Pilot Note in the order written: its place, its four, its turn
    and whether it is withdrawn."""
    return [
        (
            note.item_id,
            note.block_id,
            note.text,
            note.suggested_answer,
            note.suggested_note,
            note.offer,
            note.turn_id,
            note.withdrawn_at is not None,
        )
        for note in db.scalars(select(PilotNote).order_by(PilotNote.id))
    ]


def _turn_id(db: DbSession, run: models.Session) -> int:
    return db.scalars(select(Turn.id).where(Turn.session_id == run.id)).one()


def _with_turn(db: DbSession, run: models.Session) -> models.Session:
    """`run` with a Turn in flight, as its brief starts it."""
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Go on.",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    return run


def _note(
    container: ServiceContainer,
    run: models.Session,
    item: Item,
    local_id: str | None = None,
    **fields: str,
) -> str:
    """`note` as the brain calls it, the four absent but those given."""
    return _service(container).note(
        _admitted(run),
        item.id,
        None if local_id is None else f"{item.id}/{local_id}",
        text=fields.get("text"),
        suggested_answer=fields.get("suggested_answer"),
        suggested_note=fields.get("suggested_note"),
        offer=fields.get("offer"),
    )


LINES = "The third slice in a row whose test phase waited on the suite lock."


def _debriefed(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Session:
    """A worker's run with its debrief given."""
    run = _work(db, container, project)
    give_debrief(db, run)
    return run


class TestPilotStoreServiceWriteNotable:
    """Pilot's lines on a debrief, the pass's alone to write (DB 636)."""

    def test_the_pass_after_the_turn_writes_them_on_its_work_with_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed(session, container, project)
        other = _debriefed(session, container, project)
        job = _pass(session, container, project, environment, run)

        outcome = _service(container).write_notable(_admitted(job), LINES)

        assert outcome == "written"
        assert session.get_one(Work, run.id).debrief_notable == LINES
        assert session.get_one(Work, other.id).debrief_notable is None
        assert _effects(session) == []
        assert read_records(session, job.id, limit=10) == []

    def test_a_later_call_and_a_retrys_replace_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 278, 636: a Retry is another job for the same trigger and
        trigger Item, so its lines land on the same Work."""
        run = _debriefed(session, container, project)
        job = _pass(session, container, project, environment, run)
        retry = _pass(session, container, project, environment, run, token="retry")
        session.get_one(Work, job.id).retried_by_id = retry.id
        session.flush()
        service = _service(container)

        service.write_notable(_admitted(job), LINES)
        again = service.write_notable(_admitted(job), "Its first stop.")
        retried = service.write_notable(_admitted(retry), "The retry's lines.")

        assert (again, retried) == ("replaced", "replaced")
        assert session.get_one(Work, run.id).debrief_notable == "The retry's lines."

    def test_a_chats_call_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed(session, container, project)
        chat = _brain(session, project, environment, "chat")

        with pytest.raises(AuthorizationException) as refused:
            _service(container).write_notable(_admitted(chat), LINES)

        assert refused.value.message == (
            f"Cannot write Pilot's lines on a debrief because session {chat.id} is"
            " a chat session: the job after a work item's turn writes them"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    @pytest.mark.parametrize(
        "trigger",
        [None, WorkTrigger.ITEM_DONE],
        ids=["no-work-item", "after-a-close"],
    )
    def test_a_job_that_follows_no_work_items_turn_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        trigger: WorkTrigger | None,
    ) -> None:
        """DB 636: no other job writes them, the one after the close of the
        very work item included."""
        run = _debriefed(session, container, project)
        job = _brain(session, project, environment, "job")
        if trigger is not None:
            container.record_service().place_work(
                project,
                job,
                "Deciding what is next",
                trigger=trigger,
                trigger_item_id=run.id,
            )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).write_notable(_admitted(job), LINES)

        assert refused.value.message == (
            "Cannot write Pilot's lines on a debrief because this job follows no"
            " work item's turn"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    def test_a_turn_that_gave_no_debrief_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work(session, container, project)
        job = _pass(session, container, project, environment, run)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).write_notable(_admitted(job), LINES)

        assert refused.value.message == (
            f"Cannot write Pilot's lines on the debrief of work item {run.id}"
            " because it gave no debrief"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    def test_lines_written_once_the_notice_stands_move_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """F26.12: a Retry after a failed pass writes them into the notice
        that its failure placed without them."""
        run = _debriefed(session, container, project)
        container.record_service().work_done(run.id, datetime.now(UTC))
        job = _pass(session, container, project, environment, run)
        container.clarification_service().pass_ended(job)
        brain, project_id = _admitted(job), project.id
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).write_notable(brain, LINES)

        timeline = container.view_service().timeline(project)
        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/timeline.json", timeline.hash),
            ProjectChanged(project_id),
        ]
        assert LINES in timeline.text


class TestPilotStoreServiceNote:
    def test_a_note_on_a_block_is_recorded_with_its_turn_and_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment, "chat")
        item = _noted(session, container, project, chat)
        published = session.get_one(Document, item.id).published_text

        written = _note(
            container,
            chat,
            item,
            "D1",
            text="You ruled one tent last week.",
            suggested_answer="Tunnel",
            suggested_note="One tent, as ruled",
        )

        assert written == "written"
        assert _notes(session) == [
            (
                item.id,
                _block(session, item, "D1").id,
                "You ruled one tent last week.",
                "Tunnel",
                "One tent, as ruled",
                None,
                _turn_id(session, chat),
                False,
            )
        ]
        # Neither the text nor the block's answer moves, and nothing goes on
        # the session's log (DB 632).
        assert session.get_one(Document, item.id).published_text == published
        assert _block(session, item, "D1").answer is None
        assert _effects(session) == []
        assert read_records(session, chat.id, limit=10) == []

    def test_a_later_note_replaces_the_one_standing_which_stays_on_the_record(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)

        first = _note(container, job, item, "D1", suggested_answer="Tunnel")
        second = _note(container, job, item, "D1", text="The store keeps a month.")

        assert (first, second) == ("written", "replaced")
        assert [note[2:4] for note in _notes(session)] == [
            (None, "Tunnel"),
            ("The store keeps a month.", None),
        ]

    def test_a_call_that_gives_none_of_the_four_withdraws_the_standing_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        _note(container, job, item, "D1", text="Kept.")
        _note(container, job, item, "D1", text="Standing.")

        assert _note(container, job, item, "D1") == "withdrawn"

        assert [(note[2], note[7]) for note in _notes(session)] == [
            ("Kept.", False),
            ("Standing.", True),
        ]
        with pytest.raises(InvalidOperationException) as refused:
            _note(container, job, item, "D1")
        assert refused.value.message == (
            f"Cannot note {item.id}/D1 because no note of Pilot's stands on"
            f" {item.id}/D1"
        )
        # None stands, so the next is written, not a replacement.
        assert _note(container, job, item, "D1", text="Anew.") == "written"

    def test_a_note_on_the_item_as_a_whole_is_a_place_of_its_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        _note(container, job, item, "D1", text="On the decision.")

        assert _note(container, job, item, text="The wrap-up closed E3.") == "written"
        assert _note(container, job, item, "A1", text="On the action.") == "written"

        assert [(note[1], note[2]) for note in _notes(session)] == [
            (_block(session, item, "D1").id, "On the decision."),
            (None, "The wrap-up closed E3."),
            (_block(session, item, "A1").id, "On the action."),
        ]
        assert _note(container, job, item) == "withdrawn"
        assert [note[7] for note in _notes(session)] == [False, True, False]

    @pytest.mark.parametrize("field", ["suggested_answer", "suggested_note", "offer"])
    def test_a_note_on_the_item_as_a_whole_holds_text_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        field: str,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)

        with pytest.raises(InvalidOperationException) as refused:
            _note(container, job, item, text="Closed E3.", **{field: "Dome"})

        assert refused.value.message == (
            f"Cannot note {item.id} because a note on the item as a whole holds"
            " `text` alone"
        )
        assert _notes(session) == []

    def test_suggestions_and_an_offer_go_on_the_blocks_that_take_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A suggested answer on a decision and on an action with options, a
        suggested note alone and an offer on an open action (DB 626)."""
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)

        _note(container, job, item, "A2", suggested_answer="Leave it")
        _note(container, job, item, "A1", suggested_note="It never worked here")
        _note(container, job, item, "A1", offer="Grow the volume to 20Gi")

        assert [note[3:6] for note in _notes(session)] == [
            ("Leave it", None, None),
            (None, "It never worked here", None),
            (None, None, "Grow the volume to 20Gi"),
        ]

    @pytest.mark.parametrize(
        ("local_id", "fields", "reason"),
        [
            (
                "A1",
                {"suggested_answer": "Done"},
                "action A1 has no options: a suggested answer is on a block that"
                " takes an answer",
            ),
            (
                "D1",
                {"offer": "Pitch the dome"},
                "block D1 is a decision: an offer is on an open action alone",
            ),
        ],
        ids=["an-answer-on-an-action-with-no-options", "an-offer-on-a-decision"],
    )
    def test_a_field_the_block_does_not_take_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        local_id: str,
        fields: dict[str, str],
        reason: str,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)

        with pytest.raises(InvalidOperationException) as refused:
            _note(container, job, item, local_id, text="Why.", **fields)

        assert refused.value.message == (
            f"Cannot note {item.id}/{local_id} because {reason}"
        )
        assert _notes(session) == []

    def test_an_offer_on_an_action_a_person_did_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        container.record_service().done_action(
            session.get_one(Document, item.id), "A1", person, note="Grew it"
        )

        with pytest.raises(InvalidOperationException) as refused:
            _note(container, job, item, "A1", offer="Grow the volume")

        assert refused.value.message.endswith(
            "because action A1 is done: an offer is on an open action alone"
        )
        # The person's Done is no answer of Pilot's: the action takes a note.
        assert _note(container, job, item, "A1", text="It filled again.") == "written"

    @pytest.mark.parametrize(
        "local_id", ["Q1", "A3"], ids=["an-answer", "a-claim-done"]
    )
    def test_a_block_pilot_answered_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        local_id: str,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)

        with pytest.raises(InvalidOperationException) as refused:
            _note(container, job, item, local_id, text="Why.")

        assert refused.value.message == (
            f"Cannot note {item.id}/{local_id} because block {local_id} is answered"
            " by Pilot"
        )

    def test_a_claimed_action_not_yet_done_is_no_answer_of_pilots(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A claim counts as answered only once it is done, as the DSL
        reads it (DB 627)."""
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)

        assert _note(container, job, item, "A4", text="Its work left it undone.") == (
            "written"
        )

    def test_a_block_a_person_answered_takes_a_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        container.record_service().answer(
            session.get_one(Document, item.id), "D1", person, "Tunnel"
        )

        assert _note(container, job, item, "D1", text="The tunnel leaks.") == "written"

    def test_an_item_with_no_block_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        notice = _bear(container, project, job, "notice", "The lake is open", NOTICE)
        work = _work(session, container, project)

        for item in (notice, session.get_one(Item, work.id)):
            with pytest.raises(InvalidOperationException) as refused:
                _note(container, job, item, text="Why.")
            assert refused.value.message == (
                f"Cannot note {item.id} because item {item.id} has no block"
            )

    def test_a_done_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        container.record_service().close_unanswered(
            _opened(session, project), person, datetime.now(UTC)
        )

        with pytest.raises(InvalidOperationException) as refused:
            _note(container, job, item, "D1", text="Why.")

        assert refused.value.message == (
            f"Cannot note {item.id}/D1 because item {item.id} is done"
        )

    def test_an_item_of_another_project_and_a_block_its_item_lacks_are_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        theirs = _noted(session, container, _other_project(session, person), job)
        item = _noted(session, container, project, job)

        with pytest.raises(RecordNotFoundException) as other:
            _note(container, job, theirs, "D1", text="Why.")
        with pytest.raises(RecordNotFoundException) as lacking:
            _note(container, job, item, "D9", text="Why.")

        assert other.value.message == f"Item {theirs.id} was not found"
        assert lacking.value.message == f"Block {item.id}/D9 was not found"

    def test_a_block_of_another_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        other = _noted(session, container, project, job)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).note(
                _admitted(job),
                item.id,
                f"{other.id}/D1",
                text="Why.",
                suggested_answer=None,
                suggested_note=None,
                offer=None,
            )

        assert refused.value.message == (
            f"Cannot note {other.id}/D1 because block {other.id}/D1 is not of item"
            f" {item.id}"
        )

    def test_a_session_whose_turn_has_ended_writes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        for turn in session.scalars(select(Turn).where(Turn.session_id == job.id)):
            turn.ended_at = datetime.now(UTC)

        with pytest.raises(AuthorizationException) as refused:
            _note(container, job, item, "D1", text="Why.")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {job.id} has no turn running"
        )

    def test_the_timeline_moves_once_the_note_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        brain, item_id, project_id = _admitted(job), item.id, project.id
        timeline = tree_path(project, TIMELINE)
        before = container.view_service().timeline(project).hash
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).note(
                brain,
                item_id,
                f"{item_id}/D1",
                text="Why.",
                suggested_answer=None,
                suggested_note=None,
                offer=None,
            )

        assert ProjectChanged(project_id) in engine_events
        assert _moved(engine_events, timeline) != before


class TestPilotStoreServiceNoteOnAHeldBlock:
    """A block a run holds (DB 295) takes a note from the job after the turn
    of one of that run's Works alone, a Retry of it included: the job whose
    plan notes a claimed action its work left undone, which the run holds
    until that job ends."""

    @pytest.fixture
    def camp(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> Camp:
        return Camp(container, session)

    def _held(self, camp: Camp) -> tuple[Item, models.Session]:
        """A claimed action the work item `doing` holds, its turn ended and
        the job after it running."""
        writer = camp.worker()
        cut_over = camp.registered(writer, CLAIMED)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        doing = camp.worker(conversation="conversation-2")
        camp.claim(cut_over, "A1", doing)
        camp.ended(doing)
        return cut_over, doing

    def test_the_job_after_the_holding_runs_turn_notes_it(self, camp: Camp) -> None:
        cut_over, doing = self._held(camp)
        job = _with_turn(camp.session, camp.job_after(doing))
        assert holds(Reading(camp.session), [cut_over.id]).held.keys() == {
            camp.block(cut_over, "A1").id
        }

        written = _note(
            camp.container,
            job,
            cut_over,
            "A1",
            text="The rotation needs the vault's admin; its Done is yours.",
        )

        assert written == "written"

    def test_a_retry_of_that_job_notes_it(self, camp: Camp) -> None:
        cut_over, doing = self._held(camp)
        job = camp.job_after(doing, SessionState.FAILED)
        retry = _with_turn(camp.session, camp.retried(job))

        assert _note(camp.container, retry, cut_over, "A1", text="Undone.") == (
            "written"
        )

    def test_a_chat_and_another_runs_job_are_refused(self, camp: Camp) -> None:
        cut_over, doing = self._held(camp)
        camp.job_after(doing)
        chat = _brain(camp.session, camp.project, camp.environment)
        other = _with_turn(camp.session, camp.job_after(camp.worker(SessionState.IDLE)))

        for brain in (chat, other):
            with pytest.raises(InvalidOperationException) as refused:
                _note(camp.container, brain, cut_over, "A1", text="Undone.")
            assert refused.value.message == (
                f"Cannot note {cut_over.id}/A1 because block A1 is held by another"
                " run of Pilot's"
            )
        assert _notes(camp.session) == []

    def test_once_the_run_hands_it_back_any_session_notes_it(self, camp: Camp) -> None:
        cut_over, doing = self._held(camp)
        camp.ended(camp.job_after(doing))
        chat = _brain(camp.session, camp.project, camp.environment)

        assert _note(camp.container, chat, cut_over, "A1", text="Undone.") == (
            "written"
        )


def _alerts(db: DbSession) -> list[tuple[Any, ...]]:
    """Every Send Alert in the order written: its item, the block it awaits,
    its text, its turn and whether it is withdrawn."""
    return [
        (
            alert.item_id,
            alert.awaits_block_id,
            alert.text,
            alert.turn_id,
            alert.withdrawn_at is not None,
        )
        for alert in db.scalars(select(SendAlert).order_by(SendAlert.id))
    ]


def _alert(
    container: ServiceContainer,
    run: models.Session,
    item: Item,
    text: str | None = None,
    awaits: str | None = None,
) -> str:
    return _service(container).alert(_admitted(run), item.id, text=text, awaits=awaits)


class TestPilotStoreServiceAlert:
    def test_an_alert_is_recorded_with_its_turn_awaiting_another_items_block(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        first = _bear(container, project, job, "decision", "Which tent?", DECISION)
        published = session.get_one(Document, item.id).published_text

        written = _alert(
            container,
            job,
            item,
            "Answer the tent first: sending starts the build.",
            f"{first.id}/D1",
        )

        assert written == "written"
        assert _alerts(session) == [
            (
                item.id,
                _block(session, first, "D1").id,
                "Answer the tent first: sending starts the build.",
                _turn_id(session, job),
                False,
            )
        ]
        assert session.get_one(Document, item.id).published_text == published
        assert _effects(session) == []

    def test_a_later_alert_replaces_the_one_standing_and_neither_withdraws_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment, "chat")
        item = _noted(session, container, project, chat)
        first = _bear(container, project, chat, "decision", "Which tent?", DECISION)

        outcomes = [
            _alert(container, chat, item, "Answer the tent first.", f"{first.id}/D1"),
            _alert(container, chat, item, "The tent, then send.", f"{first.id}/D1"),
            _alert(container, chat, item),
        ]

        assert outcomes == ["written", "replaced", "withdrawn"]
        assert [(alert[2], alert[4]) for alert in _alerts(session)] == [
            ("Answer the tent first.", False),
            ("The tent, then send.", True),
        ]
        with pytest.raises(InvalidOperationException) as refused:
            _alert(container, chat, item)
        assert refused.value.message == (
            f"Cannot alert on item {item.id} because no alert of Pilot's stands on"
            f" item {item.id}"
        )

    @pytest.mark.parametrize(
        ("text", "awaits"),
        [("Answer it first.", None), (None, "{first}/D1")],
        ids=["a-text-alone", "an-awaited-block-alone"],
    )
    def test_a_text_and_an_awaited_block_go_together(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        text: str | None,
        awaits: str | None,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        first = _bear(container, project, job, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _alert(
                container,
                job,
                item,
                text,
                None if awaits is None else awaits.format(first=first.id),
            )

        assert refused.value.message == (
            f"Cannot alert on item {item.id} because an alert gives its `text` and"
            " the block it `awaits` together, or neither to take it off"
        )

    def test_an_item_that_is_no_prose_item_or_is_done_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        work = session.get_one(Item, _work(session, container, project).id)
        item = _noted(session, container, project, job)
        first = _bear(container, project, job, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as no_prose:
            _alert(container, job, work, "Answer it first.", f"{first.id}/D1")
        container.record_service().close_unanswered(
            _opened(session, project), person, datetime.now(UTC)
        )
        with pytest.raises(InvalidOperationException) as done:
            _alert(container, job, item, "Answer it first.", f"{first.id}/D1")

        assert no_prose.value.message.endswith(
            f"because item {work.id} is a work item, no prose item"
        )
        assert done.value.message.endswith(f"because item {item.id} is done")

    def test_an_awaited_block_of_the_item_itself_or_of_a_done_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        first = _bear(container, project, job, "decision", "Which tent?", DECISION)
        first.done_at = datetime.now(UTC)
        first.done_cause_code = "marked"
        first.done_by_user_id = person.id
        session.flush()

        with pytest.raises(InvalidOperationException) as itself:
            _alert(container, job, item, "Answer it first.", f"{item.id}/D1")
        with pytest.raises(InvalidOperationException) as done:
            _alert(container, job, item, "Answer it first.", f"{first.id}/D1")

        assert itself.value.message.endswith(
            f"because block {item.id}/D1 is of the item itself: an alert awaits an"
            " ask of another item"
        )
        assert done.value.message.endswith(
            f"because item {first.id} is done: an alert awaits an ask of an open item"
        )
        assert _alerts(session) == []

    def test_an_awaited_block_not_of_the_project_or_not_held_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        theirs = _bear(
            container,
            _other_project(session, person),
            job,
            "decision",
            "Which tent?",
            DECISION,
        )
        first = _bear(container, project, job, "decision", "Which tent?", DECISION)
        work = _work(session, container, project)

        with pytest.raises(RecordNotFoundException) as other:
            _alert(container, job, item, "First.", f"{theirs.id}/D1")
        with pytest.raises(RecordNotFoundException) as lacking:
            _alert(container, job, item, "First.", f"{first.id}/D9")
        with pytest.raises(RecordNotFoundException) as blockless:
            _alert(container, job, item, "First.", f"{work.id}/D1")

        assert other.value.message == f"Item {theirs.id} was not found"
        assert lacking.value.message == f"Block {first.id}/D9 was not found"
        assert blockless.value.message == f"Block {work.id}/D1 was not found"

    def test_the_timeline_moves_once_the_alert_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        job = _brain(session, project, environment, "job")
        item = _noted(session, container, project, job)
        first = _bear(container, project, job, "decision", "Which tent?", DECISION)
        brain, item_id, awaits, project_id = (
            _admitted(job),
            item.id,
            f"{first.id}/D1",
            project.id,
        )
        timeline = tree_path(project, TIMELINE)
        before = container.view_service().timeline(project).hash
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).alert(brain, item_id, text="First.", awaits=awaits)

        assert ProjectChanged(project_id) in engine_events
        assert _moved(engine_events, timeline) != before


ELSEWHERE = "example-elsewhere"
"""An environment of the fleet Pilot has not touched."""

DESIGN = "/work/Elsewhere/design"

REPO = "example/Example"

BRIEF = "Rename the badge."

LINK = "The project's link: http://localhost:3500/projects/camp/"
"""The trailer's line with the project's link, `_opened`'s on the suite's
stage."""

DUE = "2099-10-25T18:30:00Z"

CARD_WAIT = {
    "kind": "card_wait",
    "title": "The night shift takes SR-1 and SR-4",
    "cards": ["SR-1", "SR-4"],
    "states": ["Done", "Won't fix"],
}
TIMED_WAIT = {"kind": "timed_wait", "title": "ESO refreshes", "due_at": DUE}

NOTE = "SR-4 read Done at 01:14; the card pass goes on"


def _added(**fields: Any) -> AddItemRequestSchema:
    return AddItemRequestSchema.model_validate(fields)


def _document_text(db: DbSession, item: Item) -> str | None:
    return db.get_one(Document, item.id).published_text


def _attachments(db: DbSession, item: Item) -> list[Attachment]:
    return list(
        db.scalars(
            select(Attachment)
            .join(ItemAttachment, ItemAttachment.attachment_id == Attachment.id)
            .where(ItemAttachment.item_id == item.id)
            .order_by(ItemAttachment.position)
        )
    )


def _elsewhere(fake_controller: ServedFakeController) -> None:
    """The environment elsewhere, holding a design folder of two files."""
    fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
    fake_controller.put_file(ELSEWHERE, f"{DESIGN}/README.md", b"# The design\n")
    fake_controller.put_file(ELSEWHERE, f"{DESIGN}/data/model.md", b"The model.\n")


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> SessionStartService:
    """The start on a controller, its loops never run, on a slot of one work
    item per project."""
    return configured_starts(container, supervise, project_max=1)


@pytest.fixture
def placing(container: ServiceContainer, starts: SessionStartService) -> None:
    """The container's start the configured one, through which a person's
    close of an item of Pilot's own places the job after it."""
    container.session_start_service.override(providers.Object(starts))


def _jobs_after(db: DbSession, item: Item) -> list[WorkTrigger | None]:
    """The triggers of the jobs placed after the item's close."""
    return list(
        db.scalars(select(Work.trigger_code).where(Work.trigger_item_id == item.id))
    )


def _starting(
    container: ServiceContainer, starts: SessionStartService
) -> PilotStoreService:
    """The service on `starts`, its work items' start written and never run."""
    service: PilotStoreService = container.pilot_store_service(
        session_start_service=starts
    )
    return service


class TestPilotStoreServiceAddProse:
    def test_a_prose_item_is_born_with_its_title_and_facts_its_path_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        session.add(_plan_task(project, "keys"))
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(
                kind="action",
                title="Put the v4 key into OpenBao",
                step="keys",
                urgent=True,
                summary="The importer needs it.",
                **{"for": "ada"},
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        item = added.item
        assert added.path == (
            f"/work/Projects/draft-{project.number}/items/1-put-the-v4-key-into-openbao.md"
        )
        assert (added.state, added.held) == (None, None)
        assert _document_text(session, item) == (
            "---\n"
            "title: Put the v4 key into OpenBao\n"
            "step: keys\n"
            "urgent: true\n"
            "for: ada\n"
            "summary: The importer needs it.\n"
            "---\n"
        )
        assert (
            item.kind_code,
            item.title,
            item.plan_task_id,
            item.urgent,
            item.for_user_id,
            item.created_by_session_id,
        ) == ("action", "Put the v4 key into OpenBao", "keys", True, person.id, run.id)
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Action · Put the v4 key into OpenBao",
        )
        assert _effect_record(session, run) == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Added",
                "label": "Action · Put the v4 key into OpenBao",
                "itemId": str(item.id),
            },
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, item.id)

    def test_its_markdowns_own_title_stands_and_its_blocks_give_its_kind(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(kind="document", title="Tent", markdown=DECISION),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == DECISION
        assert (added.item.kind_code, added.item.title) == ("decision", "Which tent?")
        assert added.path is not None and added.path.endswith("/items/1-tent.md")
        assert added.line.label == "Decision · Which tent?"

    def test_markdown_with_no_front_matter_title_takes_the_calls(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(kind="notice", title="The lake", markdown="It is open.\n"),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == (
            "---\ntitle: The lake\n---\nIt is open.\n"
        )

    def test_markdown_titled_by_its_first_heading_alone_is_born_with_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run), _added(kind="notice", markdown=NOTICE), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == (
            "---\ntitle: The lake is open\n---\n# The lake is open\n"
        )
        assert added.item.title == "The lake is open"

    @pytest.mark.parametrize(
        ("fields", "faults"),
        [
            pytest.param(
                {"markdown": "It is open.\n"},
                "the item has no title: give it `title` in the front matter or a"
                " first heading",
                id="no-title",
            ),
            pytest.param(
                {"title": "Camp", "markdown": "```decision id=D1\noptions: [\n```\n"},
                "line 5: block D1: the body is not a YAML mapping: while parsing a"
                " flow node, expected the node content, but found '<stream end>'",
                id="does-not-parse",
            ),
            pytest.param(
                {"title": "Camp", "step": "nowhere", "for": "zed"},
                "line 3: front matter: `step: nowhere` names no task of the"
                " project; line 4: front matter: `for: zed` names no handle",
                id="against-the-record",
            ),
        ],
    )
    def test_a_text_with_a_fault_is_refused_with_each_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, str],
        faults: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run), _added(kind="notice", **fields), TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot add a notice item because its text holds faults: {faults}"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    @pytest.mark.parametrize(
        ("kind", "markdown", "fault"),
        [
            pytest.param(
                "decision",
                DECISION.replace(
                    "recommend: Dome\n",
                    "answer: Tunnel\nby: ada\nat: 2026-10-26T10:00:00Z\n",
                ),
                "line 10: block D1: `by: ada` is ada's answer, which the record"
                " does not hold",
                id="answered",
            ),
            pytest.param(
                "action",
                "# Pitch the tent\n\n```action id=A1\nby: ada\n"
                "done: 2026-10-26T10:00:00Z\n```\n",
                "line 4: block A1: `by: ada` is ada's answer, which the record"
                " does not hold",
                id="done",
            ),
        ],
    )
    def test_a_persons_answer_in_the_text_is_refused_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        kind: str,
        markdown: str,
        fault: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run), _added(kind=kind, markdown=markdown), TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot add a {kind} item because its text holds faults: {fault}"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_the_agents_own_answer_in_the_text_is_born(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run),
            _added(kind="document", markdown=SETTLED_PLAN),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _document_text(session, added.item) == SETTLED_PLAN

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {"kind": "question"},
                "it has no title: give `title`, or `markdown` that gives one",
                id="no-title-or-markdown",
            ),
            pytest.param(
                {
                    "kind": "question",
                    "title": "Which lake?",
                    "repo": REPO,
                    "brief": BRIEF,
                },
                "a question item takes no `repo`, `brief`",
                id="work-fields",
            ),
            pytest.param(
                {"kind": "notice", "title": "The lake", "cards": ["SR-4"]},
                "a notice item takes no `cards`",
                id="wait-fields",
            ),
            pytest.param(
                {**CARD_WAIT, "markdown": "SR-4 lands.\n", "urgent": True},
                "a card_wait item takes no `markdown`, `urgent`",
                id="card-wait-prose-fields",
            ),
            pytest.param(
                {**TIMED_WAIT, "repo": REPO, "cards": ["SR-4"]},
                "a timed_wait item takes no `repo`, `cards`",
                id="timed-wait-other-fields",
            ),
            pytest.param(
                {**CARD_WAIT, "due_at": DUE},
                "a card_wait item takes no `due_at`",
                id="card-wait-due-at",
            ),
            pytest.param(
                {"kind": "card_wait", "cards": ["SR-4"]},
                "a card_wait item needs `title`, `states`",
                id="card-wait-short",
            ),
            pytest.param(
                {"kind": "timed_wait", "title": "Tomorrow"},
                "a timed_wait item needs `due_at`",
                id="timed-wait-short",
            ),
        ],
    )
    def test_an_item_its_kind_does_not_take_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, str],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(_admitted(run), _added(**fields), TOOL_USE_ID)

        assert refused.value.message == (
            f"Cannot add a {fields['kind']} item because {cause}"
        )
        assert session.scalars(select(Item)).all() == []


class TestPilotStoreServiceAddWork:
    @pytest.fixture(autouse=True)
    def grants(
        self, controller_client: ControllerClient, fake_controller: ServedFakeController
    ) -> None:
        """The store's checkout holds its grants file."""
        store_grants(fake_controller)

    def test_a_work_item_is_started_on_add_its_brief_followed_by_pilots_trailer(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        opened = _opened(session, project)
        opened.autopilot = True
        session.add(_plan_task(opened, "badge"))
        container.document_service().bear_handbook(opened, "Badges are round.\n")
        run = _brain(session, opened, environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                step="badge",
                agent="reviewer",
                model="sonnet",
                reasoning_effort="high",
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        work = session.get_one(Work, added.item.id)
        started = session.get_one(models.Session, added.item.id)
        assert (added.path, added.state, added.held) == (None, "starting", None)
        assert (added.item.kind_code, added.item.title, added.item.plan_task_id) == (
            "work",
            "Renaming the badge",
            "badge",
        )
        assert (work.repo, work.autopilot, work.brief) == (REPO, True, BRIEF)
        assert (
            started.state_code,
            started.cwd,
            started.agent,
            started.model,
            started.reasoning_effort,
        ) == (SessionState.STARTING, "/work/Example", "reviewer", "sonnet", "high")
        [turn] = session.scalars(select(Turn).where(Turn.session_id == started.id))
        assert turn.message == (
            "Rename the badge.\n\n"
            "From Pilot:\n"
            '- This work item serves plan task badge "The camp": write `step: badge`'
            " into the front matter of every document you register.\n"
            "- Auto pilot is on, and these grants hold for this session:\n"
            f"{granted(GRANTS_ON, 'pilot/camp/badge')}\n"
            f"- {LINK}\n"
            "- The project's handbook:\n"
            "Badges are round.\n"
        )
        assert added.line.label == "Work · Renaming the badge"
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, added.item.id)

    def test_its_brief_is_kept_as_given_in_a_read_only_file_its_row_names(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 652: the brain's text whole, with no trailer, where its first
        Turn's message has the brief cut at its end and the trailer after."""
        opened = _opened(session, project)
        run = _brain(session, opened, environment)
        brief = "Rename the badge.\n\nKeep its colour.\n\n"

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=brief,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert session.get_one(Work, added.item.id).brief == brief
        [turn] = session.scalars(select(Turn).where(Turn.session_id == added.item.id))
        assert turn.message.startswith("Rename the badge.\n\nKeep its colour.\n\nFrom")
        path = f"briefs/{added.item.seq}-renaming-the-badge.md"
        tree = container.tree_service()
        assert tree.read(tree_path(opened, path)).content == brief.encode()
        [row] = [
            item
            for item in json.loads(tree.read(tree_path(opened, TIMELINE)).content)[
                "items"
            ]
            if item["id"] == str(added.item.id)
        ]
        assert row["brief"] == path

    def test_one_that_serves_no_task_takes_its_branch_from_its_title(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        [turn] = session.scalars(select(Turn).where(Turn.session_id == added.item.id))
        assert turn.message == (
            "Rename the badge.\n\n"
            "From Pilot:\n"
            "- Auto pilot is off, and these grants hold for this session:\n"
            f"{granted(GRANTS_OFF, 'pilot/camp/renaming-the-badge')}\n"
            f"- {LINK}"
        )

    def test_the_grants_are_the_stores_as_its_checkout_holds_them_at_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)
        service = _starting(container, starts)
        work = _added(
            kind="work", title="The badge", repo=REPO, cwd="/work/Example", brief=BRIEF
        )
        service.add_item(_admitted(run), work, TOOL_USE_ID)
        put_grants(
            fake_controller, grants_file(off="Ask before `pilot/<project>/<task>`.")
        )

        later = service.add_item(_admitted(run), work, "toolu_02")
        clear_after_commit_callbacks()

        [turn] = session.scalars(select(Turn).where(Turn.session_id == later.item.id))
        assert turn.message.endswith(
            "- Auto pilot is off, and these grants hold for this session:\n"
            "Ask before `pilot/camp/the-badge`.\n"
            f"- {LINK}"
        )

    def test_a_grants_file_the_controller_cannot_read_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.remove_file(STORE_ENVIRONMENT_ID, GRANTS_FILE)
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(ControllerProblem) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message.startswith(
            f"Cannot read {GRANTS_FILE} in environment {STORE_ENVIRONMENT_ID} because"
            " external service failed: the controller answered 404 not-found:"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_store_the_controller_cannot_read_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.unreadable(STORE_ENVIRONMENT_ID)
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(ControllerProblem) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert (
            refused.value.problem_type is ControllerProblemType.ENVIRONMENT_UNREADABLE
        )
        assert session.scalars(select(Item)).all() == []

    def test_a_controller_that_does_not_answer_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.outage()
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(ControllerUnreachable):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert controller_outage.holds
        assert session.scalars(select(Item)).all() == []

    def test_a_grants_file_without_the_workers_section_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        put_grants(fake_controller, "# The grants\n\n## The table\n\n- reads\n")
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            f"Cannot add a work item because the store's {GRANTS_FILE} holds no"
            " section `## In a worker's brief`, where a work item's grants text is"
            " read from"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    @pytest.mark.parametrize(
        ("autopilot", "label"), [(True, "Auto pilot on:"), (False, "Auto pilot off:")]
    )
    def test_a_section_without_the_switchs_block_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        autopilot: bool,
        label: str,
    ) -> None:
        # The file holds the other position's block alone.
        put_grants(
            fake_controller,
            grants_file(
                on=None if autopilot else GRANTS_ON,
                off=GRANTS_OFF if autopilot else None,
            ),
        )
        opened = _opened(session, project)
        opened.autopilot = autopilot
        run = _brain(session, opened, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a work item because the section `## In a worker's brief` of"
            f" the store's {GRANTS_FILE} holds no text block under `{label}`, the"
            " grants text the project's switch selects"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_title_that_names_no_branch_is_refused_where_it_serves_no_task(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        opened = _opened(session, project)
        session.add(_plan_task(opened, "badge"))
        run = _brain(session, opened, environment)
        service = _starting(container, starts)
        work = {
            "kind": "work",
            "title": "?!",
            "repo": REPO,
            "cwd": "/w",
            "brief": BRIEF,
        }

        with pytest.raises(InvalidOperationException) as refused:
            service.add_item(_admitted(run), _added(**work), TOOL_USE_ID)

        assert refused.value.message == (
            "Cannot add a work item because its title holds no letter or digit to"
            " name its topic branch by, and it serves no task: give it a title in"
            " words, or its `step`"
        )
        assert session.scalars(select(Item)).all() == []
        served = service.add_item(
            _admitted(run), _added(**work, step="badge"), TOOL_USE_ID
        )
        clear_after_commit_callbacks()
        [turn] = session.scalars(select(Turn).where(Turn.session_id == served.item.id))
        assert "`pilot/camp/badge`" in turn.message

    def test_with_no_controller_configured_the_add_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)
        unconfigured = configured_starts(
            container, supervise, controller_configured=False
        )

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, unconfigured).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot place a work item because no controller is configured"
        )
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        ("paused", "reason"),
        [(True, HeldReason.PAUSED), (False, HeldReason.CONTROLLER_UNREACHABLE)],
    )
    def test_a_start_the_gate_holds_answers_held_and_why(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_outage: ControllerOutage,
        project: Project,
        environment: Environment,
        paused: bool,
        reason: HeldReason,
    ) -> None:
        project.paused = paused
        session.flush()
        if not paused:
            controller_outage.call_unanswered()
        run = _brain(session, project, environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert (added.state, added.held) == ("held", Held(reason))
        assert session.get_one(models.Session, added.item.id).state_code == (
            SessionState.HELD
        )

    def test_a_start_held_for_the_slot_answers_its_count(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        service = _starting(container, starts)
        work = _added(
            kind="work",
            title="Renaming the badge",
            repo=REPO,
            cwd="/work/Example",
            brief=BRIEF,
        )
        service.add_item(_admitted(run), work, TOOL_USE_ID)

        added = service.add_item(_admitted(run), work, TOOL_USE_ID)
        clear_after_commit_callbacks()

        assert (added.state, added.held) == ("held", Held(HeldReason.SLOT, 1))

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {"title": "Renaming the badge", "repo": REPO},
                "a work item needs `cwd`, `brief`",
                id="missing",
            ),
            pytest.param(
                {"title": "Renaming the badge", "repo": REPO, "brief": BRIEF},
                "a work item needs `cwd`",
                id="no-cwd",
            ),
            pytest.param(
                {
                    "title": "Renaming the badge",
                    "repo": REPO,
                    "cwd": "/work/Example",
                    "brief": BRIEF,
                    "markdown": "Rename it.\n",
                    "urgent": True,
                },
                "a work item takes no `markdown`, `urgent`",
                id="prose-fields",
            ),
            pytest.param(
                {
                    "title": "Renaming the badge",
                    "repo": REPO,
                    "cwd": "/work/Example",
                    "brief": BRIEF,
                    "due_at": DUE,
                },
                "a work item takes no `due_at`",
                id="wait-fields",
            ),
            pytest.param(
                {"title": "Renaming the badge", "cwd": "/work/Example", "brief": BRIEF},
                "a work item names exactly one of `repo` and `environment`",
                id="no-placement",
            ),
            pytest.param(
                {
                    "title": "Renaming the badge",
                    "repo": REPO,
                    "environment": ELSEWHERE,
                    "cwd": "/work/Example",
                    "brief": BRIEF,
                },
                "a work item names exactly one of `repo` and `environment`",
                id="two-placements",
            ),
        ],
    )
    def test_a_work_item_short_of_what_it_needs_or_with_another_kinds_field_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(kind="work", **fields), TOOL_USE_ID
            )

        assert refused.value.message == f"Cannot add a work item because {cause}"
        assert session.scalars(select(Item)).all() == []

    def test_a_task_not_in_the_plan_is_not_found_and_nothing_started(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    step="nowhere",
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == f"Plan task {project.id}/nowhere was not found"
        assert session.scalars(select(Item)).all() == []

    def test_a_finished_project_refuses_the_start(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        _opened(session, project).state_code = ProjectState.FINISHED
        session.flush()
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            f"Cannot place a work item of {REPO} because its project is finished"
        )
        assert _effects(session) == []

    def test_a_work_item_placed_in_an_environment_by_name_is_started_there(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        # F86.9: the environment's row is made at the placing.
        fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
        run = _brain(session, _opened(session, project), environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                environment=ELSEWHERE,
                cwd="/work/Elsewhere",
                brief=BRIEF,
                agent="reviewer",
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        work = session.get_one(Work, added.item.id)
        started = session.get_one(models.Session, added.item.id)
        assert (added.path, added.state, added.held) == (None, "starting", None)
        assert (work.session_kind_code, work.repo) == ("work", None)
        assert (
            started.state_code,
            started.environment_id,
            started.cwd,
            started.agent,
        ) == (SessionState.STARTING, ELSEWHERE, "/work/Elsewhere", "reviewer")
        named = session.get_one(Environment, ELSEWHERE)
        assert (named.name, named.server_created_at, named.repo) == (
            "Elsewhere-1",
            None,
            "example/Example",
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == started.id))
        assert turn.message.startswith("Rename the badge.\n\nFrom Pilot:\n")
        assert added.line.label == "Work · Renaming the badge"
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, added.item.id)
        # It starts the environment, and makes, renames and resets none.
        assert [
            call for call in fake_controller.calls if not call.startswith("GET ")
        ] == []

    def test_one_placed_by_name_in_a_paused_project_is_held_in_its_environment(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
        _opened(session, project).paused = True
        session.flush()
        run = _brain(session, project, environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                environment=ELSEWHERE,
                cwd="/work/Elsewhere",
                brief=BRIEF,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (added.state, added.held) == ("held", Held(HeldReason.PAUSED))
        assert started.environment_id == ELSEWHERE

    @pytest.mark.parametrize("known_to_pilot", [False, True])
    def test_an_environment_the_controller_does_not_have_is_not_found_and_nothing_added(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        known_to_pilot: bool,
    ) -> None:
        if known_to_pilot:
            # A conversation's caller the controller had no report on.
            session.add(Environment(id=ELSEWHERE, name=ELSEWHERE, exempt=False))
            session.flush()
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    environment=ELSEWHERE,
                    cwd="/work/Elsewhere",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == f"Environment {ELSEWHERE} was not found"
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_the_stores_environment_is_refused_and_nothing_added(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    environment=STORE_ENVIRONMENT_ID,
                    cwd="/work/PilotProjects",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because it is the"
            " store's environment, where no work item runs"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_work_item_is_named_for_the_claimed_actions_it_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Rotating the CI token",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{document.id}/A1", f"{document.id}/A2"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _claims(session) == [
            (added.item.id, _block(session, document, "A1").id),
            (added.item.id, _block(session, document, "A2").id),
        ]
        assert _block(session, document, "A1").answer == "Pilot does it"

    def test_a_claimed_action_its_work_item_holds_has_no_handed_at(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """The action Pilot claimed was the person's, handed to them
        earlier; the work item added for it holds it, so it is Pilot's. The
        open action beside it stays theirs, as it was handed."""
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        handed = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
        for local_id in ("A1", "A2"):
            _block(session, document, local_id).handed_at = handed
        session.flush()

        _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Rotating the CI token",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{document.id}/A1"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        session.expire_all()
        assert _block(session, document, "A1").handed_at is None
        assert _block(session, document, "A2").handed_at == handed

    def test_a_work_item_is_named_for_an_open_action_of_an_item_of_pilots_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """D224: a claim names an action of an item a session of Pilot's own
        added, as one of a worker's document."""
        run = _brain(session, project, environment, "job")
        own = _bear(container, project, run, "document", "Cut-over", CUT_OVER)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Rotating the CI token",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{own.id}/A1", f"{own.id}/A2"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _claims(session) == [
            (added.item.id, _block(session, own, "A1").id),
            (added.item.id, _block(session, own, "A2").id),
        ]

    def test_a_retrys_work_item_names_the_block_again_the_earlier_kept(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        service = _starting(container, starts)

        def rotating(title: str) -> Item:
            return service.add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title=title,
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    claims=[f"{document.id}/A1"],
                ),
                TOOL_USE_ID,
            ).item

        first = rotating("Rotating the CI token and the runners")
        retry = rotating("Rotating the CI token")
        clear_after_commit_callbacks()

        a1 = _block(session, document, "A1").id
        assert sorted(_claims(session)) == sorted([(first.id, a1), (retry.id, a1)])
        assert session.execute(standing()).all() == [(a1, retry.id)]

    @pytest.mark.parametrize(
        ("claim", "refusal"),
        [
            pytest.param(
                "D1",
                InvalidOperationException,
                id="no-action",
            ),
            pytest.param("A9", RecordNotFoundException, id="no-block"),
        ],
    )
    def test_a_claim_the_record_refuses_starts_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        claim: str,
        refusal: type[Exception],
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(refusal):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Rotating the CI token",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    claims=[f"{document.id}/{claim}"],
                ),
                TOOL_USE_ID,
            )

        assert session.scalars(select(Work)).all() == []
        assert _claims(session) == []
        assert _effects(session) == []

    def test_a_prose_item_takes_no_claims(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(kind="notice", title="Rotating", claims=[f"{document.id}/A1"]),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a notice item because a notice item takes no `claims`"
        )

    def test_a_work_item_is_named_for_the_blocks_it_researches_beside_its_claims(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Checking which hosts take the key",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{document.id}/A1"],
                researches=[f"{document.id}/D1", f"{document.id}/A2"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _researches(session) == sorted(
            [
                (added.item.id, _block(session, document, "D1").id),
                (added.item.id, _block(session, document, "A2").id),
            ]
        )
        assert _claims(session) == [(added.item.id, _block(session, document, "A1").id)]
        assert _block(session, document, "D1").answer is None
        # DB 292: `add_item`'s naming is at its Work's `created_at`.
        assert set(
            session.scalars(
                select(ResearchAssignment.named_at).where(
                    ResearchAssignment.work_id == added.item.id
                )
            )
        ) == {session.get_one(Item, added.item.id).created_at}

    @pytest.mark.parametrize(
        ("research", "refusal"),
        [
            pytest.param("A1", InvalidOperationException, id="claimed"),
            pytest.param("D9", RecordNotFoundException, id="no-block"),
        ],
    )
    def test_a_research_the_record_refuses_starts_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        research: str,
        refusal: type[Exception],
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(refusal):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Checking which hosts take the key",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    claims=[f"{document.id}/A2"],
                    researches=[f"{document.id}/{research}"],
                ),
                TOOL_USE_ID,
            )

        assert session.scalars(select(Work)).all() == []
        assert _claims(session) == []
        assert _researches(session) == []
        assert _effects(session) == []

    def test_a_prose_item_takes_no_researches(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice", title="Checking", researches=[f"{document.id}/D1"]
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a notice item because a notice item takes no `researches`"
        )


def _researches(db: DbSession) -> list[tuple[uuid.UUID, int]]:
    """Every Research Assignment, its Work's and its Block's ids."""
    return [
        (research.work_id, research.block_id)
        for research in db.scalars(
            select(ResearchAssignment).order_by(
                ResearchAssignment.work_id, ResearchAssignment.block_id
            )
        )
    ]


def _going(
    db: DbSession, container: ServiceContainer, project: Project, standing: str
) -> models.Session:
    """A worker's run in `standing`: a Session state, `failed` with its nudge
    owed (`owed`), or `done`, done at its turn's end."""
    if standing == "owed":
        run = _work(db, container, project, SessionState.FAILED)
        run.nudge_owed_at = datetime.now(UTC)
        db.flush()
        return run
    if standing == "done":
        run = _work(db, container, project, SessionState.IDLE)
        container.record_service().work_done(run.id, datetime.now(UTC))
        return run
    return _work(db, container, project, SessionState(standing))


def _named(db: DbSession, item: Item) -> list[tuple[str, uuid.UUID]]:
    """The document's blocks with a standing research naming, each local id
    with the Work it names, in the document's order."""
    standing_research = researches.standing().subquery()
    return [
        (local_id, work_id)
        for local_id, work_id in db.execute(
            select(Block.local_id, standing_research.c.work_id)
            .join(standing_research, standing_research.c.block_id == Block.id)
            .where(Block.document_id == item.id)
            .order_by(Block.position)
        )
    ]


class TestPilotStoreServiceAddResearches:
    """`add_researches` (F65.5; DB 292, 293): blocks named to a worker's run
    already going, held through it as a researched block is, the latest
    naming standing; no Effect."""

    @pytest.mark.parametrize(
        "standing", ["running", "starting", "held", "idle", "owed"]
    )
    def test_a_run_in_flight_is_named_for_the_blocks_and_holds_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        standing: str,
    ) -> None:
        """DB 294: a run the server goes on with by itself, `failed` at the
        quota wall with its nudge owed among them."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, standing)
        before = datetime.now(UTC)

        named = _service(container).add_researches(
            _admitted(job), run.id, [f"{document.id}/D1", f"{document.id}/Q1"]
        )

        assert named == [f"{document.id}/Q1", f"{document.id}/D1"]
        assert _named(session, document) == [("Q1", run.id), ("D1", run.id)]
        stamps = session.scalars(
            select(ResearchAssignment.named_at).where(
                ResearchAssignment.work_id == run.id
            )
        ).all()
        assert len(stamps) == 2
        assert all(before <= stamp <= datetime.now(UTC) for stamp in stamps)
        held = holds(Reading(session), [document.id]).held
        assert {
            _block(session, document, local_id).id: (hold.work_id, hold.research)
            for local_id in ("Q1", "D1")
            for hold in [held[_block(session, document, local_id).id]]
        } == {
            _block(session, document, "Q1").id: (run.id, True),
            _block(session, document, "D1").id: (run.id, True),
        }
        assert _effects(session) == []
        assert read_records(session, job.id, limit=10) == []

    def test_the_projects_screens_move_once_the_naming_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """The block's line on an open timeline names the run from the
        commit, not from whatever moves the project next."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        brain, run_id, blocks = _admitted(job), run.id, [f"{document.id}/D1"]
        project_id = project.id
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).add_researches(brain, run_id, blocks)

        assert ProjectChanged(project_id) in engine_events

    def test_a_chat_names_them_too_and_the_answer_lists_every_block_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment)
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        container.record_service().research(
            project,
            session.get_one(Work, run.id),
            [_block(session, document, "Q2")],
        )

        named = _service(container).add_researches(
            _admitted(chat), run.id, [f"{document.id}/D1"]
        )

        assert named == [f"{document.id}/Q2", f"{document.id}/D1"]

    def test_the_latest_naming_stands_over_a_later_work_items_earlier_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 292: the latest `named_at` stands, whatever its Work's `seq`;
        the earlier naming is kept, and its run's line names the block no
        more."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        going = _going(session, container, project, "running")
        later = _going(session, container, project, "running")
        d1 = _block(session, document, "D1")
        container.record_service().research(
            project, session.get_one(Work, later.id), [d1]
        )
        assert _named(session, document) == [("D1", later.id)]

        _service(container).add_researches(
            _admitted(job), going.id, [f"{document.id}/D1"]
        )

        assert _named(session, document) == [("D1", going.id)]
        assert _researches(session) == sorted([(going.id, d1.id), (later.id, d1.id)])
        assert holds(Reading(session), [document.id]).held[d1.id].work_id == going.id

    def test_a_block_the_person_had_is_pilots_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A naming moves the block back to Pilot (`handing`)."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        d1 = _block(session, document, "D1")
        d1.handed_at = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
        session.flush()

        _service(container).add_researches(
            _admitted(job), run.id, [f"{document.id}/D1"]
        )

        assert d1.handed_at is None

    @pytest.mark.parametrize(
        ("standing", "reason"),
        [
            ("stopped", "it is not going on: its session is stopped"),
            ("failed", "it is not going on: its session is failed"),
            ("done", "it is done"),
        ],
    )
    def test_a_run_not_in_flight_is_refused_and_nothing_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        standing: str,
        reason: str,
    ) -> None:
        """DB 293, 294: a person's Stop, a failure, a turn's end."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, standing)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_researches(
                _admitted(job), run.id, [f"{document.id}/D1"]
            )

        assert refused.value.message == (
            f"Cannot name blocks to Pitching the tent because {reason}"
        )
        assert _researches(session) == []

    def test_a_job_and_an_item_that_is_no_work_item_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        brain = _brain(session, project, environment)
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        job = _pass(session, container, project, environment, run, token="job-token")
        blocks = [f"{document.id}/D1"]

        with pytest.raises(InvalidOperationException) as own:
            _service(container).add_researches(_admitted(brain), job.id, blocks)
        with pytest.raises(InvalidOperationException) as prose:
            _service(container).add_researches(_admitted(brain), document.id, blocks)

        assert own.value.message == (
            "Cannot name blocks to Pre-ruling camp/2 because it is Pilot's own work"
        )
        assert prose.value.message == (
            "Cannot name blocks to survey.md because it is no work item"
        )
        assert _researches(session) == []

    def test_an_item_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        elsewhere = _going(
            session, container, _other_project(session, person), "running"
        )

        with pytest.raises(RecordNotFoundException):
            _service(container).add_researches(
                _admitted(job), elsewhere.id, [f"{document.id}/D1"]
            )

        assert _researches(session) == []

    @pytest.mark.parametrize(
        ("block", "refusal", "message"),
        [
            pytest.param(
                "A1",
                InvalidOperationException,
                "Cannot name blocks to Pitching the tent because block A1 of"
                " {path} is answered",
                id="claimed",
            ),
            pytest.param("D9", RecordNotFoundException, None, id="no-block"),
        ],
    )
    def test_a_block_the_record_refuses_names_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        block: str,
        refusal: type[Exception],
        message: str | None,
    ) -> None:
        """The same blocks `add_item`'s `researches` takes, with the same
        refusals (`RecordService.researchable`)."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        run = _going(session, container, project, "running")

        with pytest.raises(refusal) as refused:
            _service(container).add_researches(
                _admitted(job), run.id, [f"{document.id}/D1", f"{document.id}/{block}"]
            )

        if message is not None:
            assert isinstance(refused.value, InvalidOperationException)
            path = tree_path(project, session.get_one(Document, document.id).path)
            assert refused.value.message == message.format(path=path)
        assert _researches(session) == []

    def test_a_block_the_run_names_already_is_refused_and_nothing_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 292: a Work names a Block once."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        d1 = _block(session, document, "D1")
        container.record_service().research(
            project, session.get_one(Work, run.id), [d1]
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_researches(
                _admitted(job), run.id, [f"{document.id}/Q1", f"{document.id}/D1"]
            )

        path = tree_path(project, session.get_one(Document, document.id).path)
        assert refused.value.message == (
            f"Cannot name blocks to Pitching the tent because it names block D1 of"
            f" {path} already"
        )
        assert _researches(session) == [(run.id, d1.id)]


def _replaced(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    standing: str,
) -> models.Session:
    """A worker's run in `standing`: a Session state, `idle` with its nudge
    owed, or `waiting`, done at its turn's end, a document of it open."""
    if standing == "waiting":
        run = _work(db, container, project, SessionState.IDLE)
        run.environment_id = environment.id
        run.conversation_id = "conversation-tent"
        db.flush()
        container.document_service().register(
            project, run, "/work/Example/docs/tent.md"
        )
        container.record_service().work_done(run.id, datetime.now(UTC))
        return run
    if standing == "owed":
        run = _work(db, container, project, SessionState.IDLE)
        run.nudge_owed_at = datetime.now(UTC)
        return run
    return _work(db, container, project, SessionState(standing))


REPLACING = {
    "kind": "work",
    "title": "Renaming the badge",
    "repo": REPO,
    "cwd": "/work/Example",
    "brief": BRIEF,
    "reason": CLOSE_REASON,
}

INHERITING = {
    "kind": "work",
    "title": "Renaming the badge",
    "brief": BRIEF,
    "reason": CLOSE_REASON,
}
"""A work item that replaces another and gives none of what it may take
from it (P-543)."""


def _placed(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment_id: str,
    *,
    repo: str | None,
) -> models.Session:
    """A stopped worker's run with every field of its placement: placed by
    `repo` and started in `environment_id`, or, with no `repo`, placed there
    by name."""
    run = _work(db, container, project, SessionState.STOPPED)
    run.environment_id = environment_id
    run.cwd = "/work/Camp"
    run.agent = "reviewer"
    run.model = "opus"
    run.reasoning_effort = "xhigh"
    db.get_one(Work, run.id).repo = repo
    db.flush()
    return run


def _elsewhere_known(db: DbSession, fake_controller: ServedFakeController) -> None:
    """The environment elsewhere, the controller's and Pilot's."""
    fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
    db.add(Environment(id=ELSEWHERE, name=ELSEWHERE, exempt=False))
    db.flush()


class TestPilotStoreServiceAddWorkReplaces:
    """`add_item`'s `replaces` (DB 650): the work item it names closed for
    good by Pilot, with the call's reason, before the new one starts."""

    @pytest.fixture(autouse=True)
    def grants(
        self, controller_client: ControllerClient, fake_controller: ServedFakeController
    ) -> None:
        """The store's checkout holds its grants file."""
        store_grants(fake_controller)

    @pytest.mark.parametrize(
        ("standing", "after"),
        [
            ("running", SessionState.STOPPED),
            ("starting", SessionState.STOPPED),
            ("held", SessionState.STOPPED),
            ("owed", SessionState.STOPPED),
            ("stopped", SessionState.STOPPED),
            ("failed", SessionState.FAILED),
            ("waiting", SessionState.IDLE),
        ],
    )
    def test_the_item_replaced_is_closed_for_good_and_the_new_one_started(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        standing: str,
        after: SessionState,
    ) -> None:
        """DB 345, 346, 350, 650: from any standing a close takes, one a Stop
        takes stopped by Pilot first; the reason is its `done_note`, and the
        call's Effects are the new item's `added` and the replaced one's
        `stopped`. The project's one slot, which a running or starting item
        replaced held, is free for the new one's start."""
        run = _brain(session, project, environment)
        replaced = _replaced(session, container, project, environment, standing)
        pilot = _pilot(session)

        added = _starting(container, starts).add_item(
            _admitted(run), _added(**REPLACING, replaces=replaced.id), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert replaced.state_code == after
        assert replaced.nudge_owed_at is None
        item = session.get_one(Item, replaced.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", pilot.id)
        assert session.get_one(Work, replaced.id).done_note == CLOSE_REASON
        assert (added.state, added.held) == ("starting", None)
        assert session.get_one(Work, added.item.id).done_note is None
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Work · Renaming the badge",
        )
        assert [(effect.kind_code, effect.item_id) for effect in _effects(session)] == [
            (EffectKind.ADDED, added.item.id),
            (EffectKind.STOPPED, replaced.id),
        ]

    @pytest.mark.parametrize("by_repo", [True, False], ids=["by-repo", "by-name"])
    def test_what_it_leaves_out_it_takes_from_the_item_it_replaces(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        by_repo: bool,
    ) -> None:
        """P-543: its `cwd`, its model, its effort and its placement, as one:
        the repository a run placed by one was placed by, never the
        environment it started in, and the environment a run placed by name
        was placed in. Its agent is its own, none."""
        _elsewhere_known(session, fake_controller)
        run = _brain(session, project, environment)
        if by_repo:
            replaced = _placed(session, container, project, environment.id, repo=REPO)
        else:
            replaced = _placed(session, container, project, ELSEWHERE, repo=None)

        added = _starting(container, starts).add_item(
            _admitted(run), _added(**INHERITING, replaces=replaced.id), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (session.get_one(Work, started.id).repo, started.environment_id) == (
            (REPO, None) if by_repo else (None, ELSEWHERE)
        )
        assert (
            started.cwd,
            started.model,
            started.reasoning_effort,
            started.agent,
        ) == ("/work/Camp", "opus", "xhigh", None)
        assert added.state == "starting"
        assert session.get_one(Item, replaced.id).done_cause_code == "cancelled"

    def test_the_fields_it_gives_stand_beside_those_it_takes(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """P-543: a `cwd` and a model given stand; the effort and the
        placement left out are taken."""
        run = _brain(session, project, environment)
        replaced = _placed(session, container, project, environment.id, repo=REPO)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                **INHERITING,
                cwd="/work/Example",
                model="sonnet",
                agent="writer",
                replaces=replaced.id,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (
            session.get_one(Work, started.id).repo,
            started.cwd,
            started.model,
            started.reasoning_effort,
            started.agent,
        ) == (REPO, "/work/Example", "sonnet", "xhigh", "writer")

    @pytest.mark.parametrize("by_repo", [True, False], ids=["by-repo", "by-name"])
    def test_a_placement_it_names_stands_and_takes_nothing_of_the_replaced_ones(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        by_repo: bool,
    ) -> None:
        """P-543: the placement is taken as one: an environment named over a
        run placed by repository is its placement alone, and a repository
        named over a run placed by name its alone."""
        _elsewhere_known(session, fake_controller)
        run = _brain(session, project, environment)
        if by_repo:
            replaced = _placed(session, container, project, environment.id, repo=REPO)
            given: dict[str, str] = {"environment": ELSEWHERE}
        else:
            replaced = _placed(session, container, project, ELSEWHERE, repo=None)
            given = {"repo": "example/Other"}

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(**INHERITING, **given, replaces=replaced.id),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (session.get_one(Work, started.id).repo, started.environment_id) == (
            (None, ELSEWHERE) if by_repo else ("example/Other", None)
        )
        assert started.cwd == "/work/Camp"

    def test_an_environment_it_takes_is_checked_as_one_given_is(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """P-543, DB 344: one the controller no longer has is not found, and
        nothing is closed or added."""
        session.add(Environment(id=ELSEWHERE, name=ELSEWHERE, exempt=False))
        run = _brain(session, project, environment)
        replaced = _placed(session, container, project, ELSEWHERE, repo=None)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**INHERITING, replaces=replaced.id), TOOL_USE_ID
            )

        assert refused.value.message == f"Environment {ELSEWHERE} was not found"
        assert session.get_one(Item, replaced.id).done_at is None
        assert session.scalars(select(Item.id)).all() == [replaced.id]
        assert _effects(session) == []

    def test_a_run_replaced_that_holds_no_placement_leaves_it_to_the_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        replaced = _work(session, container, project, SessionState.STOPPED)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**INHERITING, replaces=replaced.id), TOOL_USE_ID
            )

        assert refused.value.message == (
            "Cannot add a work item because a work item names exactly one of `repo`"
            " and `environment`"
        )
        assert session.get_one(Item, replaced.id).done_at is None

    def test_without_replaces_the_running_item_holds_the_slot(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        running = _work(session, container, project, SessionState.RUNNING)
        fields = {key: value for key, value in REPLACING.items() if key != "reason"}

        added = _starting(container, starts).add_item(
            _admitted(run), _added(**fields), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert (added.state, added.held) == ("held", Held(HeldReason.SLOT, 1))
        assert running.state_code == SessionState.RUNNING
        assert session.get_one(Item, running.id).done_at is None

    @pytest.mark.parametrize(
        ("standing", "cause"),
        [
            ("ended", "its session has ended"),
            ("idle", "its turn has ended"),
            ("done", "no document of its conversation is open"),
        ],
    )
    def test_a_close_the_record_refuses_refuses_the_call_and_adds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        standing: str,
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)
        if standing == "done":
            replaced = _work(session, container, project, SessionState.IDLE)
            replaced.conversation_id = "conversation-tent"
            container.record_service().work_done(replaced.id, datetime.now(UTC))
        else:
            replaced = _replaced(session, container, project, environment, standing)
        before = replaced.state_code

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**REPLACING, replaces=replaced.id), TOOL_USE_ID
            )

        assert (
            refused.value.message == f"Cannot close Pitching the tent because {cause}"
        )
        assert session.scalars(select(Item.id)).all() == [replaced.id]
        assert replaced.state_code == before
        assert session.get_one(Work, replaced.id).done_note is None
        assert _effects(session) == []

    @pytest.mark.parametrize(
        "fields", [REPLACING, INHERITING], ids=["placed", "inheriting"]
    )
    def test_a_job_of_pilots_own_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
    ) -> None:
        """Refused before anything is taken from it: the controller is asked
        nothing."""
        run = _brain(session, project, environment)
        worker = _work(session, container, project, SessionState.IDLE)
        job = _pass(session, container, project, environment, worker, token="job")

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**fields, replaces=job.id), TOOL_USE_ID
            )

        assert refused.value.message == (
            "Cannot close Pre-ruling camp/2 because it is Pilot's own work"
        )
        assert session.get_one(Item, job.id).done_at is None
        assert set(session.scalars(select(Work.id))) == {worker.id, job.id}
        assert fake_controller.calls == []

    def test_an_item_that_is_no_work_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**REPLACING, replaces=item.id), TOOL_USE_ID
            )

        assert refused.value.message == (
            "Cannot close Which tent? because it is no work item"
        )
        assert (item.done_at, session.scalars(select(Work)).all()) == (None, [])

    def test_a_work_item_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        theirs = _work(session, container, _other_project(session, person))
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**REPLACING, replaces=theirs.id), TOOL_USE_ID
            )

        assert refused.value.message == f"Item {theirs.id} was not found"
        assert theirs.state_code == SessionState.RUNNING
        assert session.scalars(select(Item.id)).all() == [theirs.id]

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {"reason": None},
                "a work item that names `replaces` needs `reason`, why the item it"
                " replaces is closed for good",
                id="replaces-alone",
            ),
            pytest.param(
                {"replaces": None},
                "a work item takes `reason` only with `replaces`",
                id="reason-alone",
            ),
            pytest.param(
                {"kind": "notice", "repo": None, "cwd": None, "brief": None},
                "a notice item takes no `replaces`, `reason`",
                id="a-prose-item",
            ),
            pytest.param(
                {"environment": ELSEWHERE},
                "a work item names exactly one of `repo` and `environment`",
                id="two-placements",
            ),
            pytest.param(
                {"repo": None, "cwd": None, "brief": None},
                "a work item needs `brief`",
                id="no-brief",
            ),
        ],
    )
    def test_replaces_and_reason_go_together_on_a_work_item_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)
        replaced = _work(session, container, project, SessionState.STOPPED)
        given = {**REPLACING, "replaces": replaced.id, **fields}
        item = _added(
            **{key: value for key, value in given.items() if value is not None}
        )

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(_admitted(run), item, TOOL_USE_ID)

        assert refused.value.message == (
            f"Cannot add a {item.kind} item because {cause}"
        )
        assert session.get_one(Item, replaced.id).done_at is None
        assert session.scalars(select(Item.id)).all() == [replaced.id]


class TestPilotStoreServiceAddWait:
    def test_a_card_wait_is_added_with_its_lists_and_its_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        session.add(_plan_task(project, "night"))
        run = _brain(session, project, environment, "job")

        added = _service(container).add_item(
            _admitted(run), _added(**CARD_WAIT, step="night"), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        item = added.item
        assert (added.path, added.state, added.held) == (None, None, None)
        assert (
            item.kind_code,
            item.title,
            item.plan_task_id,
            item.created_by_session_id,
        ) == ("card_wait", "The night shift takes SR-1 and SR-4", "night", run.id)
        wait = session.get_one(Wait, item.id)
        assert (wait.cards, wait.states, wait.due_at) == (
            ["SR-1", "SR-4"],
            ["Done", "Won't fix"],
            None,
        )
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Card wait · The night shift takes SR-1 and SR-4",
        )
        assert _effect_record(session, run)["effect"] == {
            "verb": "Added",
            "label": "Card wait · The night shift takes SR-1 and SR-4",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, item.id)

    def test_a_timed_wait_is_added_with_its_due_time(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        added = _service(container).add_item(
            _admitted(run), _added(**TIMED_WAIT), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert (added.item.kind_code, added.item.plan_task_id) == ("timed_wait", None)
        assert session.get_one(Wait, added.item.id).due_at == datetime(
            2099, 10, 25, 18, 30, tzinfo=UTC
        )
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Timed wait · ESO refreshes",
        )

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {**CARD_WAIT, "states": []}, "its `states` list is empty", id="empty"
            ),
            pytest.param(
                {**CARD_WAIT, "cards": ["SR-4", "sr-1"]},
                "`sr-1` is no ticket id, `[A-Z][A-Z0-9_]*-[1-9][0-9]*`",
                id="no-ticket-id",
            ),
            pytest.param(
                {**TIMED_WAIT, "due_at": "2026-10-25T18:30:00+02:00"},
                "its due time, 2026-10-25T16:30:00+00:00, is not ahead",
                id="not-ahead",
            ),
        ],
    )
    def test_a_wait_the_record_refuses_adds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(_admitted(run), _added(**fields), TOOL_USE_ID)

        assert refused.value.message == (
            f"Cannot add a {fields['kind']} item because {cause}"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_task_not_in_the_plan_is_not_found_and_nothing_added(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as not_found:
            _service(container).add_item(
                _admitted(run), _added(**TIMED_WAIT, step="nowhere"), TOOL_USE_ID
            )

        assert not_found.value.message == (
            f"Plan task {project.id}/nowhere was not found"
        )
        assert session.scalars(select(Item)).all() == []


def _wait(container: ServiceContainer, project: Project, run: models.Session) -> Item:
    return container.wait_service().add_card_wait(
        project, run, "SR-4 lands", ["SR-4"], ["Done"], None
    )


class TestPilotStoreServiceMarkWait:
    @pytest.mark.usefixtures("placing")
    def test_done_with_a_note_closes_it_pilots_consumed_by_the_marking_session(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _wait(container, project, run)

        line = _service(container).mark(
            _admitted(run), item.id, "done", None, TOOL_USE_ID, note=NOTE
        )
        clear_after_commit_callbacks()

        assert (
            item.done_cause_code,
            item.done_by_user_id,
            item.consumed_session_id,
        ) == ("marked", _pilot(session).id, run.id)
        assert item.consumed_at == item.done_at
        assert session.get_one(Wait, item.id).done_note == NOTE
        assert (line.verb, line.label) == ("Marked done", "SR-4 lands")
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.MARKED, item.id)
        assert _jobs_after(session, item) == []

    @pytest.mark.parametrize(
        ("mark", "handle", "note", "cause"),
        [
            pytest.param(
                "done",
                "ada",
                NOTE,
                "a wait is closed by Pilot's own `done`, with no `for`",
                id="for",
            ),
            pytest.param(
                "read",
                None,
                NOTE,
                "a wait is closed by Pilot's own `done`, with no `for`",
                id="read",
            ),
            pytest.param(
                "done",
                None,
                None,
                "a wait's `done` takes a `note`: what was read and when, and the"
                " action after it started",
                id="no-note",
            ),
        ],
    )
    def test_any_other_mark_of_a_wait_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        mark: Any,
        handle: str | None,
        note: str | None,
        cause: str,
    ) -> None:
        run = _brain(session, project, environment, "job")
        item = _wait(container, project, run)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(
                _admitted(run), item.id, mark, handle, None, note=note
            )

        assert refused.value.message == (
            f"Cannot mark item {item.id} {mark} because {cause}"
        )
        assert item.done_at is None
        assert session.get_one(Wait, item.id).done_note is None
        assert _effects(session) == []

    def test_a_note_on_any_other_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", SETTLED_PLAN)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).mark(
                _admitted(run), item.id, "done", None, None, note=NOTE
            )

        assert refused.value.message == (
            f"Cannot mark item {item.id} done because a `note` is a wait's, at its"
            " `done`"
        )
        assert item.done_at is None
        assert _effects(session) == []


def _claims(db: DbSession) -> list[tuple[uuid.UUID, int]]:
    """Every Claim Assignment, its Work's and its Block's ids."""
    return [
        (claim.work_id, claim.block_id)
        for claim in db.scalars(
            select(ClaimAssignment).order_by(
                ClaimAssignment.work_id, ClaimAssignment.block_id
            )
        )
    ]


class TestPilotStoreServiceAddItemAttachments:
    def test_attachments_made_and_outside_material_hang_in_their_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        sketch = _bear(container, project, run, "notice", "Sketches", NOTICE)
        [made] = container.attach_service().attach(
            sketch,
            run,
            [copied("sketch.md", "/work/PilotProjects/sketch.md", b"# Sketch\n")],
            environment_id=environment.id,
        )

        added = _service(container).add_item(
            _admitted(run),
            _added(
                kind="decision",
                markdown=DECISION,
                attachments=[f"{ELSEWHERE}:{DESIGN}/README.md", str(made.id)],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        copy, again = _attachments(session, added.item)
        assert again.id == made.id
        assert (
            copy.title,
            copy.filename,
            copy.source_environment_id,
            copy.source_path,
            copy.created_by_session_id,
        ) == ("The design", "README.md", ELSEWHERE, f"{DESIGN}/README.md", run.id)
        assert session.get(Environment, ELSEWHERE) is not None
        assert [
            (e.kind_code, e.item_id, e.attachment_id) for e in _effects(session)
        ] == [
            (EffectKind.ADDED, added.item.id, None),
            (EffectKind.ATTACHED, None, copy.id),
            (EffectKind.ATTACHED, None, made.id),
        ]
        assert added.line.label == "Decision · Which tent?"

    def test_an_attachment_of_another_project_is_not_found_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs_run = _brain(session, other, environment, token="their-token")
        notice = _bear(container, other, theirs_run, "notice", "Theirs", NOTICE)
        [theirs] = container.attach_service().attach(
            notice,
            theirs_run,
            [copied("a.md", "/work/PilotProjects/a.md", b"A")],
            environment_id=environment.id,
        )
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(kind="notice", markdown=NOTICE, attachments=[str(theirs.id)]),
                TOOL_USE_ID,
            )

        assert refused.value.message == f"Attachment {theirs.id} was not found"
        assert (
            session.scalars(select(Item).where(Item.project_id == project.id)).all()
            == []
        )

    def test_material_that_cannot_be_copied_is_refused_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice",
                    markdown=NOTICE,
                    attachments=[f"{ELSEWHERE}:{DESIGN}/gone.md"],
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a notice item because the controller answered 404"
            f" not-found: no such file or directory: '{DESIGN}/gone.md'"
        )
        assert session.scalars(select(Item)).all() == []
        assert session.scalars(select(Attachment)).all() == []


class TestPilotStoreServiceAddItemCaps:
    def test_sources_over_the_calls_cap_of_files_together_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        for number in range(MAX_CALL_FILES):
            fake_controller.put_file(ELSEWHERE, f"{DESIGN}/{number}.md", b"x")
        fake_controller.put_file(ELSEWHERE, "/work/Elsewhere/one.md", b"x")
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice",
                    markdown=NOTICE,
                    attachments=[
                        f"{ELSEWHERE}:{DESIGN}",
                        f"{ELSEWHERE}:/work/Elsewhere/one.md",
                    ],
                ),
                TOOL_USE_ID,
            )

        assert refused.value.cause == (
            f"its material is {MAX_CALL_FILES + 1} files, over the"
            f" {MAX_CALL_FILES}-file cap of one call"
        )
        assert session.scalars(select(Item)).all() == []

    def test_sources_over_the_calls_cap_of_bytes_together_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        for number in range(MAX_CALL_SIZE // FILE_SIZE_CAP):
            fake_controller.put_file(
                ELSEWHERE, f"{DESIGN}/{number}.bin", bytes(FILE_SIZE_CAP)
            )
        fake_controller.put_file(ELSEWHERE, "/work/Elsewhere/one.md", b"x")
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice",
                    markdown=NOTICE,
                    attachments=[
                        f"{ELSEWHERE}:{DESIGN}",
                        f"{ELSEWHERE}:/work/Elsewhere/one.md",
                    ],
                ),
                TOOL_USE_ID,
            )

        assert refused.value.cause == (
            f"its material is over the {MAX_CALL_SIZE}-byte cap of one call"
        )
        assert session.scalars(select(Attachment)).all() == []


class TestPilotStoreServiceAttachFile:
    def test_a_file_is_copied_from_its_environment_and_hung_on_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        attached = _service(container).attach_file(
            _admitted(run), f"{ELSEWHERE}:{DESIGN}/README.md", item.id, TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        [attachment] = attached.attachments
        assert _attachments(session, item) == [attachment]
        assert (
            attachment.title,
            attachment.source_environment_id,
            attachment.source_path,
            attachment.created_by_session_id,
        ) == ("The design", ELSEWHERE, f"{DESIGN}/README.md", run.id)
        assert session.get_one(Environment, ELSEWHERE).name == "Elsewhere-1"
        assert (attached.line.verb, attached.line.label) == ("Attached", "The design")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Attached",
            "label": "The design",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.attachment_id) == (
            EffectKind.ATTACHED,
            attachment.id,
        )

    def test_a_folder_is_one_batch_one_attachment_per_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        attached = _service(container).attach_file(
            _admitted(run), f"{ELSEWHERE}:{DESIGN}", item.id, TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert [
            (attachment.batch, attachment.filename)
            for attachment in attached.attachments
        ] == [(1, "README.md"), (1, "data/model.md")]
        assert attached.line.label == "design, 2 files"
        assert len(_effects(session)) == 2

    def test_without_to_it_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", None, TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot attach {ELSEWHERE}:{DESIGN} because it names no item to hang"
            " on: give `to`"
        )

    def test_without_to_in_a_drafts_definition_chat_it_hangs_on_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _chat(session, _brain(session, project, environment))

        attached = _service(container).attach_file(
            _admitted(run), f"{ELSEWHERE}:{DESIGN}", None, TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert [
            (attachment.project_id, attachment.batch, attachment.filename)
            for attachment in attached.attachments
        ] == [(project.id, 1, "README.md"), (project.id, 1, "data/model.md")]
        assert session.scalars(select(ItemAttachment)).all() == []
        assert _effect_record(session, run)["effect"] == {
            "verb": "Attached",
            "label": "design, 2 files",
        }
        assert [
            (effect.kind_code, effect.attachment_id) for effect in _effects(session)
        ] == [
            (EffectKind.ATTACHED, attachment.id) for attachment in attached.attachments
        ]

    @pytest.mark.parametrize(
        "kind",
        [
            pytest.param(ChatKind.PROJECT, id="the project's chat"),
            pytest.param(ChatKind.DEFINITION, id="its definition chat past Create"),
        ],
    )
    def test_without_to_past_create_it_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: ChatKind,
    ) -> None:
        run = _chat(session, _brain(session, project, environment), kind)
        _opened(session, project)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", None, TOOL_USE_ID
            )

        assert refused.value.message.endswith("it names no item to hang on: give `to`")
        assert session.scalars(select(Attachment)).all() == []

    def test_a_to_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="their-token"),
            "notice",
            "Theirs",
            NOTICE,
        )
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", theirs.id, TOOL_USE_ID
            )

        assert refused.value.message == f"Item {theirs.id} was not found"

    def test_an_environment_the_controller_does_not_have_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake", NOTICE)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", item.id, TOOL_USE_ID
            )

        assert refused.value.message == f"Environment {ELSEWHERE} was not found"
        assert session.get(Environment, ELSEWHERE) is None

    def test_a_file_the_controller_refuses_is_refused_and_nothing_attached(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake", NOTICE)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:/etc/passwd", item.id, TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot attach {ELSEWHERE}:/etc/passwd because the controller answered"
            " 403 path-outside-work: the path is outside the environment's /work;"
            " '/etc/passwd' leaves /work; only absolute paths under /work are"
            " reachable"
        )
        assert session.scalars(select(Attachment)).all() == []
        assert _effects(session) == []
