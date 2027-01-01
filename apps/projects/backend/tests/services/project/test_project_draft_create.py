"""Create project (F48): the setup it places, Pilot's first background job (F49, F59), the pause every new project gets, Create by Pilot, and Create refused for F48.1's three reasons and its standing alone."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException
from app.models import Chat, Document, Item, Project, Turn, User, Work
from app.models.reference import (
    CloseCause,
    DocumentRole,
    ProjectState,
    SessionState,
    TransitionKind,
    WorkTrigger,
)
from app.schemas.projects import ProjectStatus
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.job_service import SETUP_TITLE
from app.services.project_draft import (
    ARCHIVED_REFUSAL,
    NO_SLUG_REFUSAL,
    NOTHING_DRAFTED_REFUSAL,
    WRITING_REFUSAL,
)
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.services.working_on_reading import Reading
from app.utils import after_commit as after_commit_module
from tests.services.project.support import (
    ADA,
    DRAFTED,
    FIRST_WORDS,
    _create,
    _definition_chat,
    _draft_document,
    _drafted,
    _make,
    _opening,
    _pilot,
    _transitions,
)
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


def _drafted_by_call(
    container: ServiceContainer, db: DbSession, service_user: User
) -> Project:
    """An unattended draft a call started for ADA, its definition chat
    holding the brief by `service_user`, `DRAFTED` its draft."""
    draft = container.project_service().create_by_call(
        service_user, None, "ada", unattended=True
    )
    _definition_chat(db, draft, service_user, FIRST_WORDS)
    container.document_service().publish(_draft_document(db, draft), DRAFTED)
    return draft


@pytest.fixture
def no_controller(container: ServiceContainer, supervise: Supervise) -> Iterator[None]:
    """The container's session start with no controller configured, of its
    own: the container's is a singleton that keeps the `controller_url` it was
    first built under, an earlier test's override included."""
    unconfigured = configured_starts(container, supervise, controller_configured=False)
    container.session_start_service.override(providers.Object(unconfigured))
    try:
        yield
    finally:
        container.session_start_service.reset_last_overriding()


def _setup(db: DbSession, project: Project) -> Item:
    return db.scalars(
        select(Item).where(Item.project_id == project.id, Item.kind_code == "work")
    ).one()


@pytest.mark.usefixtures("person")
class TestCreateProjectSetup:
    """Create places the setup, Pilot's first background job (F49, F59)."""

    @pytest.mark.usefixtures("starts")
    def test_it_places_the_setup_after_the_opening_a_job_of_pilots(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        _create(container, draft.id)

        setup = _setup(session, draft)
        assert (
            setup.seq,
            setup.title,
            setup.created_by_session_id,
            setup.created_by_user_id,
            setup.done_at,
        ) == (2, SETUP_TITLE, setup.id, None, None)
        work = session.get_one(models.Work, setup.id)
        assert (
            work.session_kind_code,
            work.trigger_code,
            work.trigger_item_id,
            work.repo,
            work.autopilot,
        ) == ("job", WorkTrigger.SETUP, None, None, False)
        job = session.get_one(models.Session, setup.id)
        assert (
            job.kind_code,
            job.cwd,
            job.model,
            job.reasoning_effort,
            job.environment_id,
            job.state_code,
            job.turns,
        ) == ("job", STORE_REPO, "opus", "xhigh", None, SessionState.STARTING, 1)

    @pytest.mark.usefixtures("starts")
    def test_its_brief_is_the_setups_at_creates_instant(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        _create(container, draft.id)

        ((_, at, _), _) = _transitions(session, draft)
        (turn,) = session.scalars(
            select(Turn).where(Turn.session_id == _setup(session, draft).id)
        )
        assert (turn.seq, turn.author_user_id, turn.words, turn.started_at) == (
            1,
            None,
            None,
            at,
        )
        setup = _setup(session, draft)
        assert turn.message == container.brief_service().job(
            draft, session.get_one(Work, setup.id), at, at
        )
        assert f"the opening item {_opening(session, draft).id} holds" in turn.message
        assert turn.message.startswith("/plan\n")

    @pytest.mark.usefixtures("starts")
    def test_its_start_runs_once_create_commits(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        _create(container, draft.id)

        assert "_LoopStart" in {
            type(c).__name__ for c in after_commit_module._callbacks.get()
        }

    @pytest.mark.usefixtures("starts")
    def test_while_the_controller_is_unreachable_it_is_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        draft = _drafted(container, session, person)
        controller_outage.call_unanswered()

        _create(container, draft.id)

        job = session.get_one(models.Session, _setup(session, draft).id)
        assert job.state_code is SessionState.HELD
        assert draft.state_code is ProjectState.OPEN

    @pytest.mark.usefixtures("no_controller")
    def test_with_no_controller_configured_create_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        with pytest.raises(InvalidOperationException) as raised:
            _create(container, draft.id)

        assert raised.value.message == (
            "Cannot create Camp site because no controller is configured"
        )


def _turn_ended(container: ServiceContainer, db: DbSession, job: Item) -> None:
    """The job's turn ended well, as the relay ends it: its Session idle, its
    work item done `turn_ended`."""
    db.get_one(models.Session, job.id).state_code = SessionState.IDLE
    container.record_service().work_done(job.id, datetime.now(UTC))
    db.flush()


def _setup_running(db: DbSession, project: Project) -> models.Session:
    """The setup's start sent: its Session `running`."""
    job = db.get_one(models.Session, _setup(db, project).id)
    job.state_code = SessionState.RUNNING
    db.flush()
    return job


def _placed(starts: SessionStartService, db: DbSession, project: Project) -> Work:
    """A work item the setup places, as its `add_item` of one starts it."""
    return starts.start_work(
        db,
        project.id,
        "example/Camp",
        title="Pitching the tents",
        brief="Pitch the tents.",
        message="Pitch the tents.",
        cwd="/work/Camp",
    )


def _ready_after(container: ServiceContainer, project: Project) -> uuid.UUID | None:
    return container.timeline_service().timeline(project.id).ready_after


def _status(container: ServiceContainer, project: Project) -> ProjectStatus | None:
    return container.project_service().head(ADA, project.id).status


@pytest.mark.usefixtures("person")
class TestCreateProjectPaused:
    """Every new project is paused by Pilot at Create, its setup let through:
    its work items wait for a person's resume, and the timeline says the
    project is ready once the setup's turn ends (D083; D1, D2)."""

    @pytest.mark.usefixtures("starts")
    def test_pilot_pauses_it_right_after_opened_at_creates_instant(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        _create(container, draft.id)

        (opened, paused) = _transitions(session, draft)
        assert opened == (TransitionKind.OPENED, opened[1], person.id)
        assert paused == (TransitionKind.PAUSED, opened[1], _pilot(session).id)
        assert (draft.state_code, draft.paused) == (ProjectState.OPEN, True)

    def test_a_persons_create_of_an_unattended_draft_takes_it_over_after_pilots_pause(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        service_user: User,
        starts: SessionStartService,
    ) -> None:
        """DB 340: their Create is any Create, paused, its ready box shown
        once the setup's turn ends (F48.3)."""
        draft = _drafted_by_call(container, session, service_user)
        before = _transitions(session, draft)

        _create(container, draft.id)

        opened, paused, taken_over = _transitions(session, draft)[len(before) :]
        assert opened == (TransitionKind.OPENED, opened[1], person.id)
        assert paused == (TransitionKind.PAUSED, opened[1], _pilot(session).id)
        assert taken_over == (TransitionKind.UNATTENDED_OFF, opened[1], person.id)
        assert (draft.paused, draft.unattended) == (True, False)
        setup = _setup(session, draft)
        _setup_running(session, draft)
        _turn_ended(container, session, setup)
        assert _ready_after(container, draft) == setup.id

    def test_the_setup_runs_its_work_items_held_and_the_line_shows_once_its_turn_ends_gone_at_the_resume(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        starts: SessionStartService,
    ) -> None:
        draft = _drafted(container, session, person)
        _create(container, draft.id)
        setup = _setup(session, draft)
        assert session.get_one(models.Session, setup.id).state_code is (
            SessionState.STARTING
        )
        assert starts.held(session, session.get_one(models.Session, setup.id)) is None

        _setup_running(session, draft)
        work = _placed(starts, session, draft)

        run = session.get_one(models.Session, work.id)
        held = starts.held(session, run)
        assert run.state_code is SessionState.HELD
        assert held is not None and held.reason is HeldReason.PAUSED
        assert _status(container, draft) is ProjectStatus.PAUSING
        assert _ready_after(container, draft) is None

        _turn_ended(container, session, setup)

        assert _status(container, draft) is ProjectStatus.PAUSED
        assert _ready_after(container, draft) == setup.id
        assert (
            container.timeline_service().badges(
                person, [draft.id], Reading(container.db_session())
            )
            == {}
        )

        container.project_service().transition(ADA, draft.id, TransitionKind.RESUMED)

        assert _ready_after(container, draft) is None
        assert starts.held(session, run) is None
        starts.release(LoopHandle("start:held"))
        assert (
            session.get_one(models.Session, work.id, populate_existing=True).state_code
            is SessionState.STARTING
        )

    def test_a_resume_during_the_setup_cancels_the_pause_and_its_work_items_start(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        starts: SessionStartService,
    ) -> None:
        draft = _drafted(container, session, person)
        _create(container, draft.id)
        setup = _setup(session, draft)
        _setup_running(session, draft)

        container.project_service().transition(ADA, draft.id, TransitionKind.RESUMED)

        assert _status(container, draft) is ProjectStatus.RUNNING
        work = _placed(starts, session, draft)
        assert session.get_one(models.Session, work.id).state_code is (
            SessionState.STARTING
        )
        _turn_ended(container, session, setup)
        assert draft.paused is False
        assert _ready_after(container, draft) is None

    def test_a_failed_setup_and_its_retry_under_the_pause(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        starts: SessionStartService,
    ) -> None:
        """The failed setup shows no line; its Retry goes on under the pause,
        briefed as the setup is, Create's pause said, and once its turn ends
        the line stands under it, the Retry's."""
        draft = _drafted(container, session, person)
        _create(container, draft.id)
        failed = _setup_running(session, draft)
        failed.state_code = SessionState.FAILED
        failed.error = "API error"
        (brief,) = session.scalars(select(Turn).where(Turn.session_id == failed.id))
        brief.ended_at = failed.turn_ended_at = datetime.now(UTC)
        session.flush()
        assert _ready_after(container, draft) is None

        retried = container.job_service(session_start_service=starts).retry(
            failed.id, person
        )

        retry = session.get_one(models.Session, retried.id)
        assert (retry.state_code, draft.paused) == (SessionState.STARTING, True)
        (turn,) = session.scalars(select(Turn).where(Turn.session_id == retry.id))
        assert turn.message.startswith("/plan\n\nPilot's brief · the setup ·")
        assert (
            "Create project paused the project: every work item you add is held"
            " until a person resumes it."
        ) in turn.message
        assert _ready_after(container, draft) is None

        _turn_ended(container, session, session.get_one(Item, retry.id))

        assert _ready_after(container, draft) == retry.id

    def test_a_new_project_resumed_and_paused_again_by_hand_shows_no_line(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        starts: SessionStartService,
    ) -> None:
        draft = _drafted(container, session, person)
        _create(container, draft.id)
        _turn_ended(container, session, _setup(session, draft))
        assert _ready_after(container, draft) is not None

        container.project_service().transition(ADA, draft.id, TransitionKind.RESUMED)
        container.project_service().transition(ADA, draft.id, TransitionKind.PAUSED)

        assert (draft.paused, _status(container, draft)) == (
            True,
            ProjectStatus.PAUSED,
        )
        assert _ready_after(container, draft) is None

    def test_a_project_opened_before_and_paused_by_hand_shows_no_line(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        """Opened and paused by a person, its setup done: no pause of
        Create's, no line, and its open standing untouched."""
        camp = _make(container, name="Camp", paused=True)
        job = models.Session(
            project_id=camp.id,
            kind_code="job",
            cwd=STORE_REPO,
            token_hash=uuid.uuid4().hex * 2,
            state_code=SessionState.RUNNING,
        )
        session.add(job)
        session.flush()
        container.record_service().place_work(
            camp, job, SETUP_TITLE, trigger=WorkTrigger.SETUP
        )
        _turn_ended(container, session, session.get_one(Item, job.id))

        assert [kind for kind, _, _ in _transitions(session, camp)] == [
            TransitionKind.OPENED,
            TransitionKind.PAUSED,
        ]
        assert _ready_after(container, camp) is None

    @pytest.mark.usefixtures("starts")
    @pytest.mark.parametrize("kind", [TransitionKind.FINISHED, TransitionKind.ARCHIVED])
    def test_a_finished_or_archived_project_shows_no_line(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        kind: TransitionKind,
    ) -> None:
        draft = _drafted(container, session, person)
        _create(container, draft.id)
        _turn_ended(container, session, _setup(session, draft))

        container.project_service().transition(ADA, draft.id, kind)

        assert _ready_after(container, draft) is None


def _pilots_create(container: ServiceContainer, project_id: uuid.UUID) -> str | None:
    return container.project_service().create_as_pilot(project_id)


def _called(
    container: ServiceContainer,
    db: DbSession,
    service_user: User,
    text: str = DRAFTED,
    *,
    autopilot: bool = False,
) -> tuple[Project, models.Session]:
    """An unattended draft a call started for ADA, `autopilot` as the call
    set it, `text` its draft, and its definition chat, holding the brief."""
    draft = container.project_service().create_by_call(
        service_user, None, "ada", autopilot=autopilot, unattended=True
    )
    run = _definition_chat(db, draft, service_user, FIRST_WORDS)
    container.document_service().publish(_draft_document(db, draft), text)
    return draft, run


@pytest.mark.usefixtures("person")
class TestPilotsCreate:
    """Create project by Pilot, the server's at the end of a turn of an
    unattended draft's definition chat: as the button's, with no pause and
    the flag left on; refused, nothing written and the refusal answered in
    Create's words (F151.2, F48.3; DB 342; V09, V11)."""

    @pytest.mark.usefixtures("starts")
    def test_it_opens_the_draft_by_pilot_with_no_pause_after_it(
        self, container: ServiceContainer, session: DbSession, service_user: User
    ) -> None:
        draft, _ = _called(container, session, service_user)
        before = _transitions(session, draft)
        started = datetime.now(UTC)

        assert _pilots_create(container, draft.id) is None

        ((kind, at, by),) = _transitions(session, draft)[len(before) :]
        assert (kind, by) == (TransitionKind.OPENED, _pilot(session).id)
        assert started <= at <= datetime.now(UTC)
        assert (draft.state_code, draft.slug, draft.paused, draft.unattended) == (
            ProjectState.OPEN,
            "camp-site",
            False,
            True,
        )

    @pytest.mark.usefixtures("starts")
    @pytest.mark.parametrize("autopilot", [True, False])
    def test_auto_pilot_stays_as_the_call_set_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        service_user: User,
        autopilot: bool,
    ) -> None:
        draft, _ = _called(container, session, service_user, autopilot=autopilot)

        _pilots_create(container, draft.id)

        assert (draft.autopilot, draft.paused) == (autopilot, False)

    @pytest.mark.usefixtures("starts")
    def test_it_is_create_as_the_button_makes_it(
        self, container: ServiceContainer, session: DbSession, service_user: User
    ) -> None:
        """The opening by the call's brief's author, the setup after it, and
        the definition chat closed `created` (F48.2, F49)."""
        draft, run = _called(container, session, service_user)

        _pilots_create(container, draft.id)

        opening = _opening(session, draft)
        assert (opening.seq, opening.title, opening.created_by_user_id) == (
            1,
            "KubeCoder fleet started this project",
            service_user.id,
        )
        assert (_setup(session, draft).seq, _setup(session, draft).title) == (
            2,
            SETUP_TITLE,
        )
        chat = session.get_one(Chat, run.id, populate_existing=True)
        assert chat.close_cause_code is CloseCause.CREATED

    def test_its_setup_runs_unpaused_its_work_items_unheld_and_no_ready_box(
        self,
        container: ServiceContainer,
        session: DbSession,
        service_user: User,
        starts: SessionStartService,
    ) -> None:
        """F48.3's ready box is the pause's, and an unattended Create puts
        none."""
        draft, _ = _called(container, session, service_user)
        _pilots_create(container, draft.id)
        setup = _setup(session, draft)
        _setup_running(session, draft)

        work = _placed(starts, session, draft)

        run = session.get_one(models.Session, work.id)
        assert run.state_code is SessionState.STARTING
        assert starts.held(session, run) is None
        _turn_ended(container, session, setup)
        assert _ready_after(container, draft) is None

    def test_a_refusal_writes_nothing_and_is_answered_in_creates_words(
        self, container: ServiceContainer, session: DbSession, service_user: User
    ) -> None:
        draft, run = _called(container, session, service_user, "# Camp site\n")
        before = _transitions(session, draft)

        refusal = _pilots_create(container, draft.id)

        assert refusal == (
            f"Cannot create {draft.name or 'the untitled project'}"
            f" because {NO_SLUG_REFUSAL}"
        )
        assert _transitions(session, draft) == before
        assert draft.state_code is ProjectState.DRAFT
        assert session.get_one(Chat, run.id).closed_at is None

    @pytest.mark.usefixtures("no_controller")
    def test_a_refusal_after_creates_first_writes_lets_them_go(
        self, container: ServiceContainer, session: DbSession, service_user: User
    ) -> None:
        """The setup refuses once Create wrote `opened`, the handbook and the
        opening: none of them stands."""
        draft, run = _called(container, session, service_user)
        before = _transitions(session, draft)

        refusal = _pilots_create(container, draft.id)

        assert refusal == "Cannot create Camp site because no controller is configured"
        assert _transitions(session, draft) == before
        assert (draft.state_code, draft.slug) == (ProjectState.DRAFT, None)
        assert session.scalars(
            select(Document.role_code).where(Document.project_id == draft.id)
        ).all() == [DocumentRole.DRAFT]
        assert session.get_one(Chat, run.id).closed_at is None


@pytest.mark.usefixtures("person")
class TestCreateProjectRefused:
    """Refused for F48.1's three reasons and its standing alone; the head says
    why (F48.1)."""

    @staticmethod
    def _refused(
        container: ServiceContainer, session: DbSession, draft: Project, reason: str
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            _create(container, draft.id)

        assert raised.value.message == (
            f"Cannot create {draft.name or 'the untitled project'} because {reason}"
        )
        session.refresh(draft)
        assert container.project_service().head(ADA, draft.id).create_refusal == (
            reason
        )
        assert draft.state_code is ProjectState.DRAFT
        assert TransitionKind.OPENED not in [
            kind for kind, _, _ in _transitions(session, draft)
        ]

    def test_while_pilot_writes(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = container.project_service().create(ADA)
        container.document_service().publish(_draft_document(session, draft), DRAFTED)
        _definition_chat(session, draft, person, FIRST_WORDS, "More.", in_flight=True)

        self._refused(container, session, draft, WRITING_REFUSAL)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("", id="empty"),
            pytest.param("---\nslug: camp-site\n---\n", id="front-matter-alone"),
        ],
    )
    def test_while_nothing_is_drafted(
        self, container: ServiceContainer, session: DbSession, person: User, text: str
    ) -> None:
        draft = _drafted(container, session, person, text)

        self._refused(container, session, draft, NOTHING_DRAFTED_REFUSAL)

    def test_while_no_message_started_its_definition_chat(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        """Only a save from outside a chat writes such a draft."""
        draft = container.project_service().create(ADA)
        container.document_service().publish(_draft_document(session, draft), DRAFTED)

        self._refused(container, session, draft, NOTHING_DRAFTED_REFUSAL)

    def test_while_the_draft_names_no_slug(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person, "# Camp site\n")

        self._refused(container, session, draft, NO_SLUG_REFUSAL)

    @pytest.mark.parametrize(
        ("slug", "problem"),
        [
            ("camp-site", "is taken by another project"),
            ("Camp", "is not lower-case letters, digits and hyphens"),
            ("draft-2", "starts with `draft-`"),
            ("chat", "is the address of one of Pilot's own screens"),
            ("dashboard", "is the address of one of Pilot's own screens"),
            ("12345678-1234-5678-1234-567812345678", "reads as a project's id"),
        ],
    )
    def test_while_its_slug_is_no_valid_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        slug: str,
        problem: str,
    ) -> None:
        """A slug the record refuses reaches the draft only past its save's
        check (`bear_draft`, a project's Create since that save)."""
        taken = _make(container, name="Other")
        taken.slug = "camp-site"
        session.flush()
        draft = _drafted(
            container, session, person, f"---\nslug: {slug}\n---\n# Camp\n"
        )

        self._refused(container, session, draft, f"the draft's slug `{slug}` {problem}")

    def test_an_archived_draft(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)
        container.project_service().transition(ADA, draft.id, TransitionKind.ARCHIVED)

        self._refused(container, session, draft, ARCHIVED_REFUSAL)

    def test_an_open_project(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")

        with pytest.raises(InvalidOperationException) as raised:
            _create(container, made.id)

        assert raised.value.message == "Cannot create Camp because it is no draft"
        assert container.project_service().head(ADA, made.id).create_refusal == (
            "it is no draft"
        )

    def test_a_draft_it_can_create_has_no_refusal(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        assert container.project_service().head(ADA, draft.id).create_refusal is None
