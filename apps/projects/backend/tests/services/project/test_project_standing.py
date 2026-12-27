"""What changes a project's standing: its transitions (F4.1, F5, F6, F128, F141.2; DB 170, 171), auto pilot, Finish and Archive in one act, and a pause and a resume."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.engine.bus import EngineEvent, ManifestChanged, ProjectChanged
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Block, Document, Environment, Item, User, Work
from app.models.reference import (
    AnswerChannel,
    ProjectState,
    SessionState,
    TransitionKind,
    WorkTrigger,
)
from app.schemas.projects import ProjectStatus
from app.services.container import ServiceContainer
from app.utils import after_commit as after_commit_module
from tests.services.project.support import (
    ADA,
    _confirmations,
    _make,
    _questions,
    _run,
    _standing,
    _transitions,
)

pytestmark = pytest.mark.usefixtures("store")


class _HaltFiles:
    """The halt files, as a transition asks for their sweep."""

    def request(self) -> None:
        raise AssertionError("the sweep runs only once the transition commits")


def _answered(
    session: DbSession, document: Document
) -> tuple[str | None, uuid.UUID | None, AnswerChannel | None]:
    block = session.scalars(select(Block).where(Block.document_id == document.id)).one()
    return block.answer, block.answered_by_user_id, block.via_code


@pytest.mark.usefixtures("person")
class TestTransition:
    @pytest.mark.parametrize(
        ("spec", "kind", "standing"),
        [
            (
                {"state": "open"},
                TransitionKind.FINISHED,
                (ProjectState.FINISHED, False, False),
            ),
            (
                {"state": "finished"},
                TransitionKind.REOPENED,
                (ProjectState.OPEN, False, False),
            ),
            (
                {"state": "draft"},
                TransitionKind.ARCHIVED,
                (ProjectState.DRAFT, True, False),
            ),
            (
                {"state": "open", "autopilot": True},
                TransitionKind.ARCHIVED,
                (ProjectState.OPEN, True, True),
            ),
            (
                {"state": "finished"},
                TransitionKind.ARCHIVED,
                (ProjectState.FINISHED, True, False),
            ),
            (
                {"state": "draft", "archived": True},
                TransitionKind.BROUGHT_BACK,
                (ProjectState.DRAFT, False, False),
            ),
            (
                {"state": "open", "autopilot": True, "archived": True},
                TransitionKind.BROUGHT_BACK,
                (ProjectState.OPEN, False, True),
            ),
            (
                {"state": "finished", "archived": True},
                TransitionKind.BROUGHT_BACK,
                (ProjectState.FINISHED, False, False),
            ),
            (
                {"state": "open"},
                TransitionKind.AUTOPILOT_ON,
                (ProjectState.OPEN, False, True),
            ),
            (
                {"state": "open", "autopilot": True},
                TransitionKind.AUTOPILOT_OFF,
                (ProjectState.OPEN, False, False),
            ),
        ],
    )
    def test_a_transition_its_standing_allows(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        spec: dict[str, Any],
        kind: TransitionKind,
        standing: tuple[ProjectState, bool, bool],
    ) -> None:
        made = _make(container, name="Camp", **spec)
        before = _transitions(session, made)
        started = datetime.now(UTC)

        container.project_service().transition(ADA, made.id, kind)

        ((written, at, by),) = _transitions(session, made)[len(before) :]
        assert (written, by) == (kind, person.id)
        assert started <= at <= datetime.now(UTC)
        assert _standing(made) == standing

    def test_finish_turns_auto_pilot_off_at_its_instant_by_its_person(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp", autopilot=True)
        before = _transitions(session, made)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)

        finished, autopilot_off = _transitions(session, made)[len(before) :]
        assert finished[0] is TransitionKind.FINISHED
        assert autopilot_off == (TransitionKind.AUTOPILOT_OFF, *finished[1:])
        assert finished[2] == person.id
        assert _standing(made) == (ProjectState.FINISHED, False, False)

    def test_auto_pilot_on_with_the_yes_answers_what_the_switch_takes_as_its_persons(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        off, rider, kept = _confirmations(
            container, session, run, "auto-pilot-off", "rider", "standing-grant"
        )
        before = _transitions(session, made)
        service = container.project_service()

        service.transition(
            ADA, made.id, TransitionKind.AUTOPILOT_ON, autopilot_yes=True
        )

        ((written, _, by),) = _transitions(session, made)[len(before) :]
        assert (written, by) == (TransitionKind.AUTOPILOT_ON, person.id)
        assert made.autopilot
        yes = ("Yes", person.id, AnswerChannel.AUTOPILOT)
        assert [_answered(session, each) for each in (off, rider, kept)] == [
            yes,
            yes,
            (None, None, None),
        ]
        assert service.head(ADA, made.id).autopilot_may_take == 0

    def test_auto_pilot_on_without_the_yes_answers_nothing_and_asks_again(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        run = _run(container, session, made, environment, SessionState.RUNNING)
        (off,) = _confirmations(container, session, run, "auto-pilot-off")
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.AUTOPILOT_ON)

        assert made.autopilot
        assert _answered(session, off) == (None, None, None)
        assert service.head(ADA, made.id).autopilot_may_take == 1

        service.transition(ADA, made.id, TransitionKind.AUTOPILOT_OFF)
        service.transition(
            ADA, made.id, TransitionKind.AUTOPILOT_ON, autopilot_yes=True
        )

        assert _answered(session, off) == ("Yes", person.id, AnswerChannel.AUTOPILOT)

    @pytest.mark.usefixtures("starts")
    def test_the_yes_to_an_item_of_pilots_own_places_the_job_after_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        brain = _run(container, session, made, environment, SessionState.IDLE, "chat")
        (off,) = _confirmations(container, session, brain, "auto-pilot-off")

        container.project_service().transition(
            ADA, made.id, TransitionKind.AUTOPILOT_ON, autopilot_yes=True
        )

        (job,) = session.scalars(
            select(Work).where(
                Work.trigger_code == WorkTrigger.ITEM_DONE,
                Work.trigger_item_id == off.id,
            )
        )
        assert job.session_kind_code == "job"
        item = session.get_one(Item, off.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("answered", person.id)

    def test_transition_as_is_the_users_finish_as_the_callers_is(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(
            container,
            name="Camp",
            autopilot=True,
            open_items=1,
            environment_id=environment.id,
        )
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()
        before = _transitions(session, made)

        container.project_service().transition_as(
            pilot, made.id, TransitionKind.FINISHED
        )

        finished, autopilot_off = _transitions(session, made)[len(before) :]
        assert (finished[0], finished[2]) == (TransitionKind.FINISHED, pilot.id)
        assert autopilot_off == (TransitionKind.AUTOPILOT_OFF, *finished[1:])
        assert _standing(made) == (ProjectState.FINISHED, False, False)
        [notice] = session.scalars(
            select(Item).where(Item.project_id == made.id, Item.kind_code == "notice")
        )
        assert (notice.done_cause_code, notice.done_by_user_id) == (
            "finished",
            pilot.id,
        )

    def test_transition_as_is_refused_as_the_callers_is(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp", state="finished")
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition_as(
                pilot, made.id, TransitionKind.FINISHED
            )

        assert refused.value.message == (
            "Cannot finish Camp because it is finished already"
        )

    def test_finish_and_archive_is_the_finishers_finish_and_the_archivers_archive(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(
            container,
            name="Camp",
            autopilot=True,
            paused=True,
            open_items=1,
            environment_id=environment.id,
        )
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()
        before = _transitions(session, made)

        container.project_service().finish_and_archive(pilot, person, made.id)

        after = _transitions(session, made)[len(before) :]
        assert [(kind, by) for kind, _, by in after] == [
            (TransitionKind.FINISHED, pilot.id),
            (TransitionKind.AUTOPILOT_OFF, pilot.id),
            (TransitionKind.RESUMED, pilot.id),
            (TransitionKind.ARCHIVED, person.id),
        ]
        assert len({at for _, at, _ in after}) == 1
        assert _standing(made) == (ProjectState.FINISHED, True, False)
        assert made.paused is False
        [notice] = session.scalars(
            select(Item).where(Item.project_id == made.id, Item.kind_code == "notice")
        )
        assert (notice.done_cause_code, notice.done_by_user_id) == (
            "finished",
            pilot.id,
        )

    def test_finish_and_archive_places_no_archive_question(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(
            container, name="Camp", open_items=1, environment_id=environment.id
        )
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()

        container.project_service().finish_and_archive(pilot, person, made.id)

        assert _questions(session, made) == []
        open_items = session.scalars(
            select(Item.id).where(
                Item.project_id == made.id,
                Item.done_at.is_(None),
                Item.kind_code != "opening",
            )
        ).all()
        assert open_items == []

    def test_finish_and_archive_announces_the_manifest_once_committed(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        made = _make(container, name="Camp")
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().finish_and_archive(pilot, person, made.id)
            assert engine_events == []

        assert engine_events[-1] == ManifestChanged()
        assert ProjectChanged(made.id) in engine_events

    @pytest.mark.parametrize(
        ("spec", "cause"),
        [
            ({"state": "draft"}, "it is a draft"),
            ({"state": "finished"}, "it is finished already"),
            (
                {"state": "open", "archived": True},
                "it is archived, and an archived project takes Bring back alone",
            ),
        ],
    )
    def test_finish_and_archive_is_refused_as_a_finish_is_and_archives_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        spec: dict[str, Any],
        cause: str,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()
        before = (_transitions(session, made), _standing(made))

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().finish_and_archive(pilot, person, made.id)

        assert refused.value.message == f"Cannot finish Camp because {cause}"
        assert (_transitions(session, made), _standing(made)) == before

    def test_finish_and_archive_of_no_project_is_not_found(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()

        with pytest.raises(RecordNotFoundException):
            container.project_service().finish_and_archive(pilot, person, uuid.uuid4())

    @pytest.mark.parametrize(
        ("spec", "kind", "paused"),
        [
            ({"state": "open"}, TransitionKind.PAUSED, True),
            ({"state": "open", "autopilot": True}, TransitionKind.PAUSED, True),
            ({"state": "open", "paused": True}, TransitionKind.RESUMED, False),
            (
                {"state": "open", "autopilot": True, "paused": True},
                TransitionKind.RESUMED,
                False,
            ),
        ],
    )
    def test_a_pause_and_a_resume_are_the_callers_transitions(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        spec: dict[str, Any],
        kind: TransitionKind,
        paused: bool,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        before = (_transitions(session, made), _standing(made))
        started = datetime.now(UTC)

        container.project_service().transition(ADA, made.id, kind)

        ((written, at, by),) = _transitions(session, made)[len(before[0]) :]
        assert (written, by) == (kind, person.id)
        assert started <= at <= datetime.now(UTC)
        assert made.paused is paused
        # The grants are untouched: the switch stays where it is (F141.3).
        assert _standing(made) == before[1]

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.PAUSED),
            ({"state": "open", "paused": True}, TransitionKind.RESUMED),
            ({"state": "open", "paused": True}, TransitionKind.FINISHED),
        ],
    )
    def test_a_pause_and_a_resume_sweep_the_halt_files_once_they_commit(
        self, container: ServiceContainer, spec: dict[str, Any], kind: TransitionKind
    ) -> None:
        """The halt file written where the project's work items run, or
        deleted where nothing holds it any more (F141.3)."""
        made = _make(container, name="Camp", **spec)
        halt_files = _HaltFiles()
        container.halt_file_service.override(providers.Object(halt_files))
        after_commit_module.clear_after_commit_callbacks()
        try:
            container.project_service().transition(ADA, made.id, kind)

            assert halt_files.request in after_commit_module._callbacks.get()
        finally:
            after_commit_module.clear_after_commit_callbacks()

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.AUTOPILOT_ON),
            ({"state": "open", "paused": True}, TransitionKind.ARCHIVED),
        ],
    )
    def test_a_transition_that_keeps_the_pause_sweeps_nothing(
        self, container: ServiceContainer, spec: dict[str, Any], kind: TransitionKind
    ) -> None:
        made = _make(container, name="Camp", **spec)
        halt_files = _HaltFiles()
        container.halt_file_service.override(providers.Object(halt_files))
        after_commit_module.clear_after_commit_callbacks()
        try:
            container.project_service().transition(ADA, made.id, kind)

            assert halt_files.request not in after_commit_module._callbacks.get()
        finally:
            after_commit_module.clear_after_commit_callbacks()

    def test_finish_resumes_a_paused_project_at_its_instant_by_its_person(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp", autopilot=True, paused=True)
        before = _transitions(session, made)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)

        finished, autopilot_off, resumed = _transitions(session, made)[len(before) :]
        assert finished[0] is TransitionKind.FINISHED
        assert autopilot_off == (TransitionKind.AUTOPILOT_OFF, *finished[1:])
        assert resumed == (TransitionKind.RESUMED, *finished[1:])
        assert finished[2] == person.id
        assert made.paused is False

    def test_a_reopened_project_is_not_paused(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp", paused=True)
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        before = _transitions(session, made)

        service.transition(ADA, made.id, TransitionKind.REOPENED)

        assert [kind for kind, _, _ in _transitions(session, made)[len(before) :]] == [
            TransitionKind.REOPENED
        ]
        assert made.paused is False

    def test_archive_keeps_the_pause_and_bring_back_returns_it(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp", paused=True)
        service = container.project_service()
        before = _transitions(session, made)

        service.transition(ADA, made.id, TransitionKind.ARCHIVED)
        archived = made.paused
        service.transition(ADA, made.id, TransitionKind.BROUGHT_BACK)

        assert [kind for kind, _, _ in _transitions(session, made)[len(before) :]] == [
            TransitionKind.ARCHIVED,
            TransitionKind.BROUGHT_BACK,
        ]
        assert (archived, made.paused) == (True, True)
        assert service.head(ADA, made.id).status is ProjectStatus.PAUSED
