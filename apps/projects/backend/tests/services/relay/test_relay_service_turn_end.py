"""The relay at a turn's end: a brain session's follow-up turn while a save of its own is still held (F79; design 3 §5.1), and the Create an unattended draft's definition chat's turn end runs (F151.2). The relay's run is called as its loop calls it, once the fake holds the turn."""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.models import Chat, Document, Project, ProjectTransition, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    DocumentRole,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.brief_service import create_refused
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller_state import FinishOutcome
from app.services.project_uses import project_folder
from app.services.relay_service import RelayService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.relay.support import (
    CREATABLE,
    ENV,
    STOP_AFTER,
    _agent_session,
    _environment_row,
    _headless,
    _item_done,
    _jobs_after,
    _project_chat,
    _records,
    _relay,
    _relay_service,
    _row,
    _send,
    _stopped,
    _turn_of,
    _turns,
)
from tests.support.fake_controller import ServedFakeController, client_of, raw_turn
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class _Answering(ServedFakeController):
    """The fake, ending each turn as soon as it is sent, as `outcomes` says
    in turn and well once they are spent, keeping each send's message. With
    `restarts` on, the next send's environment restarts under it and is
    running again, its controller session gone, instead."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sent: list[str] = []
        self.outcomes: list[FinishOutcome] = []
        self.restarts = False

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        response = super()._send(request, env_id, name)
        self.sent.append((request.get_json(silent=True) or {})["message"])
        if self.restarts:
            self.restarts = False
            self.restart(env_id)
            self.set_status(env_id, "running")
            return response
        outcome = self.outcomes.pop(0) if self.outcomes else "success"
        self.finish(env_id, name, outcome, "Fixed.")
        return response


@pytest.fixture
def answering(
    session: DbSession, container: ServiceContainer, supervise: Supervise
) -> Iterator[tuple[RelayService, _Answering, str]]:
    """The relays on `_Answering`, with the environment running and its row,
    and an idle headless session in it; its name."""
    fake = _Answering(keepalive_seconds=0.2)
    client = client_of(container, fake)
    name = _headless(fake, client)
    _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
    try:
        yield _relay_service(container, supervise)[0], fake, name
    finally:
        fake.close()


HELD_SAVE = b"""# Badges

```decision id=D1
options:
  - Red
recommend: Blue
```
"""


"""A save of the draft whose block's `recommend` names no option: held."""


def _held_save(
    container: ServiceContainer, db: DbSession, project: Project, run: models.Session
) -> str:
    """The Session's save of the project's draft, held; its path from the
    tree's root."""
    container.document_service().bear_draft(project, "# Badges\n")
    path = f"draft-{project.number}/project.md"
    answer = container.ingest_service().ingest(path, HELD_SAVE, None, _row(db), run)
    assert answer.held
    return path


class TestFollowUpTurn:
    """A brain session's turn that ends with a save of its own still held
    gets the server's follow-up turn, one per turn (F79; design 3 §5.1; the D1
    ruling; V08)."""

    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_brain_turn_ending_with_its_save_held_gets_the_follow_up(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
        kind: str,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = kind
        if kind == "chat":
            _project_chat(session, run)
        _send(relays, session, run, "Write the palette")
        path = _held_save(container, session, project, run)

        _relay(relays, run)

        first, follow_up = _turns(session, run)
        assert first.ended_at is not None
        assert (follow_up.author_user_id, follow_up.words, follow_up.ended_at) == (
            None,
            None,
            None,
        )
        assert follow_up.message == container.brief_service().follow_up([path])
        assert follow_up.cause_code is TurnCause.FOLLOW_UP
        assert follow_up.message.startswith(f"Your save of `{path}` is held: `{path}:")
        assert (run.state_code, run.turns, run.turn_ended_at) == (
            SessionState.RUNNING,
            2,
            None,
        )
        assert run.current_line is not None
        assert [s.record.kind_code for s in _records(session, run.id)][-1] == (
            RecordKind.RESULT
        )

    def test_the_relays_next_run_sends_it_and_its_own_held_end_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        _project_chat(session, run)
        _send(relays, session, run, "Write the palette")
        path = _held_save(container, session, project, run)
        _relay(relays, run)
        # The brain saves the draft again in the follow-up turn, held still.
        container.ingest_service().ingest(path, HELD_SAVE, None, _row(session), run)

        _relay(relays, run)

        assert fake.sent[1:] == [container.brief_service().follow_up([path])]
        assert len(_turns(session, run)) == 2
        assert run.state_code is SessionState.IDLE

    def test_a_jobs_work_item_is_done_at_its_follow_ups_end_not_its_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        """The follow-up is the job's second turn (design 3 §5.1): its end,
        held still or not, is the job's, and gets no follow-up of its own."""
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, run, "/plan")
        path = _held_save(container, session, project, run)

        _relay(relays, run)

        assert run.state_code is SessionState.RUNNING
        assert _item_done(session, run) == (None, None, None)

        container.ingest_service().ingest(path, HELD_SAVE, None, _row(session), run)
        _relay(relays, run)

        done_at, cause, by = _item_done(session, run)
        assert (cause, by) == ("turn_ended", None)
        assert done_at == _turns(session, run)[1].ended_at
        assert run.state_code is SessionState.IDLE
        assert len(_turns(session, run)) == 2

    def test_a_jobs_follow_up_keeps_its_place_and_its_end_lets_the_next_job_go_on(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        """The project's next job goes on once the job's last turn ends, its
        follow-up's (F59.2; design 3 §5.1)."""
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, run, "/plan")
        path = _held_save(container, session, project, run)
        told: list[None] = []
        relays._slots.subscribe(lambda: told.append(None))

        _relay(relays, run)

        assert told == []
        container.ingest_service().ingest(path, HELD_SAVE, None, _row(session), run)
        _relay(relays, run)
        assert told == [None]

    def test_a_jobs_turn_ending_clean_is_its_last(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, run, "/plan")

        _relay(relays, run)

        (turn,) = _turns(session, run)
        assert _item_done(session, run) == (turn.ended_at, "turn_ended", None)
        # A job's run is not a worker's: no job follows it.
        assert _jobs_after(session, run.id) == []
        assert run.state_code is SessionState.IDLE

    def test_a_work_items_turn_ending_with_its_save_held_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        _send(relays, session, run, "Write the palette")
        _held_save(container, session, project, run)

        _relay(relays, run)

        assert len(_turns(session, run)) == 1
        assert run.state_code is SessionState.IDLE

    def test_a_brain_turn_ending_clean_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        _project_chat(session, run)
        container.document_service().bear_draft(project, "# Badges\n")
        _send(relays, session, run, "Write the palette")
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            run,
        )

        _relay(relays, run)

        assert len(_turns(session, run)) == 1
        assert run.state_code is SessionState.IDLE

    def test_a_brain_session_stopped_under_its_turn_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        _project_chat(session, idle)
        _send(relays, session, idle)
        _held_save(container, session, project, idle)
        _stopped(idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, idle)

        assert len(_turns(session, idle)) == 1
        assert idle.state_code is SessionState.STOPPED


NO_SLUG = "# Camp site\n"


"""A draft Create refuses: it names no slug."""


THE_BRIEF = "Find us a camp site."


def _called_chat(
    container: ServiceContainer,
    db: DbSession,
    name: str,
    service_user: User,
    text: str = CREATABLE,
    *,
    unattended: bool = True,
) -> tuple[Project, models.Session]:
    """A draft a call started for ada, unattended unless `unattended` is off,
    `text` its draft, and its definition chat, idle on the fake's headless
    session `name`."""
    draft = container.project_service().create_by_call(
        service_user, None, "ada", unattended=unattended
    )
    _publish_draft(container, db, draft, text)
    return draft, _definition_chat(db, draft, name)


def _definition_chat(db: DbSession, draft: Project, name: str) -> models.Session:
    """A definition chat of `draft`, idle on the fake's headless session
    `name`."""
    run = _agent_session(db, draft, name)
    run.kind_code = "chat"
    # Before the Chat, whose key names the Session's kind.
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=draft.id,
            session_kind_code="chat",
            kind_code=ChatKind.DEFINITION,
        )
    )
    db.flush()
    return run


def _publish_draft(
    container: ServiceContainer, db: DbSession, draft: Project, text: str
) -> None:
    container.document_service().publish(
        db.scalars(
            select(Document).where(
                Document.project_id == draft.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        ).one(),
        text,
    )


def _since_birth(
    db: DbSession, draft: Project
) -> list[tuple[TransitionKind, UserKind]]:
    """The draft's transitions after its birth's, each with its writer's kind."""
    return [
        (kind, by)
        for kind, by in db.execute(
            select(ProjectTransition.kind_code, User.kind_code)
            .join(User, User.id == ProjectTransition.by_user_id)
            .where(
                ProjectTransition.project_id == draft.id,
                ProjectTransition.at > draft.created_at,
            )
            .order_by(ProjectTransition.id)
        )
    ]


def _refused(draft: Project) -> str:
    """The server's turn carrying Create's refusal of the draft `NO_SLUG`."""
    return create_refused(
        f"Cannot create {draft.name or 'the untitled project'}"
        " because the draft names no slug"
    )


@pytest.mark.usefixtures("person")
class TestCreateAtTheTurnEnd:
    """An unattended draft's definition chat's turn end runs Create, Pilot's,
    the project not paused; a refusal goes back to the chat as the server's
    next Turn, three at most, and one more try after the third (F151.2; DB
    342; D1, D2; V09, V11)."""

    def test_a_turn_ending_idle_creates_the_draft_by_pilot_not_paused(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user)
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
        assert (draft.state_code, draft.paused, draft.unattended) == (
            ProjectState.OPEN,
            False,
            True,
        )
        chat = session.get_one(Chat, run.id, populate_existing=True)
        assert chat.close_cause_code is CloseCause.CREATED
        assert (len(_turns(session, run)), run.state_code) == (1, SessionState.IDLE)

    def test_a_turn_ended_in_error_counts(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """A chat's errored turn leaves it idle (DB 342: "when a turn of its
        definition chat ends")."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user)
        fake.outcomes = ["error"]
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        session.refresh(draft)
        assert (draft.state_code, draft.paused) == (ProjectState.OPEN, False)

    def test_an_attended_drafts_turn_end_creates_nothing(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(
            container, session, name, service_user, unattended=False
        )
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )
        assert (len(_turns(session, run)), run.state_code) == (1, SessionState.IDLE)

    def test_a_refusal_goes_to_the_chat_as_the_servers_next_turn(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        brief, refusal = _turns(session, run)
        assert brief.ended_at is not None
        assert (
            refusal.message,
            refusal.cause_code,
            refusal.author_user_id,
            refusal.words,
            refusal.ended_at,
        ) == (_refused(draft), TurnCause.CREATE_REFUSAL, None, None, None)
        assert run.state_code is SessionState.RUNNING
        # It shows in no chat: no `send` record is written for it.
        assert [s.record.kind_code for s in _records(session, run.id)].count(
            RecordKind.SEND
        ) == 1
        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )

    def test_the_draft_mended_in_the_refusals_turn_is_created_at_its_end(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        _relay(relays, run)
        _publish_draft(container, session, draft, CREATABLE)

        _relay(relays, run)

        assert fake.sent[1:] == [_refused(draft)]
        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
        assert (len(_turns(session, run)), run.state_code) == (2, SessionState.IDLE)

    @pytest.mark.parametrize(
        "outcome", ["success", "error"], ids=["ended-well", "ended-in-error"]
    )
    def test_three_refusals_are_sent_then_one_try_more_and_none_after(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
        person: User,
        outcome: FinishOutcome,
    ) -> None:
        """D2's bound, counted from the refusals' Turns (DB decision 77):
        turns ended in error spend it as any other. Once spent, a mended
        draft waits for a member's Create."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        fake.outcomes = [outcome] * 4
        _send(relays, session, run, THE_BRIEF, author=service_user)

        for _ in range(4):
            _relay(relays, run)

        assert [turn.cause_code for turn in _turns(session, run)] == [
            TurnCause.PERSON,
            TurnCause.CREATE_REFUSAL,
            TurnCause.CREATE_REFUSAL,
            TurnCause.CREATE_REFUSAL,
        ]
        assert fake.sent[1:] == [_refused(draft)] * 3
        assert run.state_code is SessionState.IDLE
        _publish_draft(container, session, draft, CREATABLE)
        _send(relays, session, run, "Go on.", author=person)
        _relay(relays, run)
        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )
        assert len(_turns(session, run)) == 5

    def test_the_draft_mended_in_the_last_refusals_turn_is_created_at_its_end(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """D2's one try more, at the end of the turn the third refusal
        started."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        for _ in range(3):
            _relay(relays, run)
        _publish_draft(container, session, draft, CREATABLE)

        _relay(relays, run)

        assert fake.sent[1:] == [_refused(draft)] * 3
        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
        assert (len(_turns(session, run)), run.state_code) == (4, SessionState.IDLE)

    def test_a_follow_up_carries_the_last_refusals_turn_on_to_its_try(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """The follow-up's end is the end of the turn it follows up."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        for _ in range(3):
            _relay(relays, run)
        path = f"draft-{draft.number}/project.md"
        ingests = container.ingest_service()
        assert ingests.ingest(path, HELD_SAVE, None, _row(session), run).held
        _relay(relays, run)
        assert _turns(session, run)[-1].cause_code is TurnCause.FOLLOW_UP
        ingests.ingest(path, CREATABLE.encode(), None, _row(session), run)

        _relay(relays, run)

        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]

    def test_a_resume_carries_the_last_refusals_turn_on_to_its_try(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """A re-create's turn's end is the end of the turn it carries on."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        for _ in range(3):
            _relay(relays, run)
        _publish_draft(container, session, draft, CREATABLE)
        # The re-create boxes the chat to its cwd and its draft's folder.
        for folder in (run.cwd, project_folder(draft)):
            fake.put_file(ENV, f"{folder}/README.md", b"An invented file.\n")
        fake.restarts = True

        _relay(relays, run)

        assert _turns(session, run)[-1].cause_code is TurnCause.CARRY_ON
        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]

    def test_the_bound_is_the_setting(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        supervise: Supervise,
        service_user: User,
    ) -> None:
        _, fake, name = answering
        relays = _relay_service(container, supervise, create_refusals_max=1)[0]
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)
        _relay(relays, run)

        assert fake.sent[1:] == [_refused(draft)]
        assert (len(_turns(session, run)), run.state_code) == (2, SessionState.IDLE)

    def test_the_drafts_definition_chats_share_the_bound(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        """The refusals are counted from the Turns that carried them,
        whichever of the draft's definition chats they went to (DB decision
        77): the draft archived under its first chat's second refusal and
        brought back, its next chat is sent the third, and after that turn's
        try nothing more."""
        relays, fake, name = answering
        draft, first = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, first, THE_BRIEF, author=service_user)
        for _ in range(2):
            _relay(relays, first)
        projects = container.project_service()
        for kind in (TransitionKind.ARCHIVED, TransitionKind.BROUGHT_BACK):
            projects.transition_as(person, draft.id, kind)
            clear_after_commit_callbacks()
        second = _definition_chat(
            session,
            draft,
            client_of(container, fake)
            .sessions.create_headless_session(ENV, HeadlessCreateRequest())
            .name,
        )
        _send(relays, session, second, "Go on.", author=person)

        for _ in range(2):
            _relay(relays, second)

        assert [turn.cause_code for turn in _turns(session, first)] == [
            TurnCause.PERSON,
            TurnCause.CREATE_REFUSAL,
            TurnCause.CREATE_REFUSAL,
        ]
        assert [turn.cause_code for turn in _turns(session, second)] == [
            TurnCause.PERSON,
            TurnCause.CREATE_REFUSAL,
        ]
        assert fake.sent[-2:] == ["Go on.", _refused(draft)]
        assert second.state_code is SessionState.IDLE
        session.refresh(draft)
        assert (draft.state_code, draft.unattended) == (ProjectState.DRAFT, True)

    def test_a_turn_a_person_stopped_creates_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        container: ServiceContainer,
        fake_controller: ServedFakeController,
        controller_session: str,
        service_user: User,
        person: User,
    ) -> None:
        """F67.1: the chat's "Stopped" waits on the person who stopped it."""
        _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
        draft, run = _called_chat(container, session, controller_session, service_user)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        _stopped(run, person)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, run)

        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )
        assert (len(_turns(session, run)), run.state_code) == (
            1,
            SessionState.STOPPED,
        )

    def test_the_follow_ups_end_is_the_one_create_waits_for(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """A later Turn in flight, the server's follow-up for held saves
        among them, is no turn end for Create; its own end is."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        path = f"draft-{draft.number}/project.md"
        assert (
            container.ingest_service()
            .ingest(path, HELD_SAVE, None, _row(session), run)
            .held
        )

        _relay(relays, run)

        assert [turn.cause_code for turn in _turns(session, run)] == [
            TurnCause.PERSON,
            TurnCause.FOLLOW_UP,
        ]
        session.refresh(draft)
        assert draft.state_code is ProjectState.DRAFT
        container.ingest_service().ingest(
            path, CREATABLE.encode(), None, _row(session), run
        )

        _relay(relays, run)

        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
