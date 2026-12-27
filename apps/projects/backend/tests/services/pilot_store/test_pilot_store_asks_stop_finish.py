"""`pilot-store`'s `stop_work` and `finish` (TD §4.5, F86), each call that changed the record writing its Effect (F41)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Environment,
    Item,
    PilotNote,
    Project,
    ProjectTransition,
    Turn,
    User,
    Work,
)
from app.models.reference import (
    EffectKind,
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.pilot_server import token_hash
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    CLOSE_REASON,
    DECISION,
    NOTICE,
    TOOL_USE_ID,
    _admitted,
    _bear,
    _brain,
    _effect_record,
    _effects,
    _note,
    _noted,
    _opened,
    _other_project,
    _pass,
    _pilot,
    _service,
    _work,
)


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
