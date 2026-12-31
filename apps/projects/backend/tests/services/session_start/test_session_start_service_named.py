"""A work item placed in an environment by name (F86.9; DB 344): no repository,
its Session there from its birth, through the gate as any; the environment is
the controller's, its row made at the placing (DB 344, Environment). The
store's grants file is read off its checkout, through the controller."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.core_exceptions import ExternalServiceException
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project
from app.models.reference import ProjectState, SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.environment_store import NO_STORE
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_service import THE_STORE, SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CWD,
    FREE,
    NAMED,
    NAMED_NAME,
    REPO,
    STARTING_NAMED,
    _free,
    _not_pilots,
    _place_in,
    _read,
    _Recording,
    _row,
    _server,
    _services,
    _start,
    _turns,
    _verbs,
)
from tests.services.session_start.support_runs import OTHER_STORE, _callbacks, _claim
from tests.support.environments import environment_rows, names_the_store, told
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import grants_file, put_grants, store_grants
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestNamedEnvironment:
    """The environment a work item is placed in by name is the controller's,
    its row made at the placing (F86.9; DB 344, Environment)."""

    def test_the_first_touch_makes_its_row_from_the_controllers_report(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        _not_pilots(fake, "running")

        starts.named_environment(session, NAMED)

        row = _row(session, NAMED)
        assert (row.name, row.last_state, row.exempt) == (NAMED_NAME, "running", False)
        # Never one of Pilot's own, and under no claim; its repository the
        # one the controller reports (DB 644).
        assert (row.pooled, row.server_created_at) == (False, None)
        assert row.repo == "example/Other"
        assert _claim(row) == (None, None, None)

    def test_a_row_pilot_has_is_left_as_it_is_and_the_controller_still_asked(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        free = _free(session, fake, name="camp")
        fake.calls.clear()

        starts.named_environment(session, FREE)

        assert fake.calls == [f"GET /environments/{FREE}"]
        row = _row(session, FREE)
        assert (row.name, row.repo, row.delete_due_at) == (
            "camp",
            REPO,
            free.delete_due_at,
        )

    @pytest.mark.parametrize("known_to_pilot", [False, True])
    def test_one_the_controller_does_not_have_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        known_to_pilot: bool,
    ) -> None:
        if known_to_pilot:
            # A conversation's caller, named by its id: the controller had no
            # report on it at the opening.
            session.add_all(environment_rows(NAMED, NAMED))
            session.flush()

        with pytest.raises(RecordNotFoundException, match=NAMED):
            starts.named_environment(session, NAMED)

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
    ) -> None:
        _not_pilots(fake)
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            starts.named_environment(session, NAMED)

        assert fake.calls == []

    def test_a_controller_that_fails_otherwise_is_raised_as_it_is(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        fake.close()

        with pytest.raises(ExternalServiceException) as refused:
            starts.named_environment(session, NAMED)

        assert not isinstance(refused.value, RecordNotFoundException)
        assert session.get(Environment, NAMED) is None


class TestStoreGrants:
    """The store's grants file is read off its checkout, through the
    controller."""

    def test_the_file_is_read_as_the_stores_checkout_holds_it(
        self, starts: SessionStartService, fake: _Recording, session: DbSession
    ) -> None:
        store_grants(fake)
        fake.calls.clear()

        assert starts.store_grants(session) == grants_file()
        assert fake.calls == [
            f"GET /environments/{STORE_ENVIRONMENT_ID}/file"
            "?path=%2Fwork%2FPilotProjects%2Frules%2Fgrants.md"
        ]

    def test_a_stopped_stores_file_is_read_and_a_later_read_is_the_file_then(
        self, starts: SessionStartService, fake: _Recording, session: DbSession
    ) -> None:
        store_grants(fake)
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "stopped"
        starts.store_grants(session)
        put_grants(fake, "# The grants, rewritten — in words\n")

        assert starts.store_grants(session) == "# The grants, rewritten — in words\n"

    def test_the_settings_store_is_read_while_the_record_names_none(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(OTHER_STORE, name="PilotProjects")
        fake.put_file(OTHER_STORE, GRANTS_FILE, grants_file().encode())

        assert starts.store_grants(session) == grants_file()
        assert fake.calls == [
            f"GET /environments/{OTHER_STORE}/file"
            "?path=%2Fwork%2FPilotProjects%2Frules%2Fgrants.md"
        ]

    def test_with_no_store_it_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        store: Environment,
    ) -> None:
        store_grants(fake)
        fake.calls.clear()
        store.last_state = GONE
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            starts.store_grants(session)

        assert refused.value.message == (f"Cannot place a work item because {NO_STORE}")
        assert fake.calls == []

    def test_a_checkout_without_the_file_is_the_controllers_refusal(
        self, starts: SessionStartService, fake: _Recording, session: DbSession
    ) -> None:
        fake.add_environment(STORE_ENVIRONMENT_ID, name="PilotProjects")

        with pytest.raises(ControllerProblem) as refused:
            starts.store_grants(session)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        assert refused.value.operation == (
            f"read {GRANTS_FILE} in environment {STORE_ENVIRONMENT_ID}"
        )

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
    ) -> None:
        store_grants(fake)
        fake.calls.clear()
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(InvalidOperationException) as refused:
            starts.store_grants(session)

        assert refused.value.message == (
            "Cannot place a work item because no controller is configured"
        )
        assert fake.calls == []


class TestStartWorkIn:
    """A work item placed in an environment by name (F86.9; DB 344): no
    repository, its Session there from its birth, through the gate as any."""

    def test_its_session_is_in_the_environment_from_its_birth_and_its_work_keeps_no_repository(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        starts.named_environment(session, NAMED)
        fake.calls.clear()

        work = starts.start_work_in(
            session,
            project.id,
            NAMED,
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
            agent="reviewer",
            model="opus",
            reasoning_effort="high",
        )

        item = session.get_one(Item, work.id)
        run = _read(session, work.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Renaming the badge",
            1,
        )
        assert (work.session_kind_code, work.repo, work.autopilot) == (
            "work",
            None,
            project.autopilot,
        )
        assert work.brief == BRIEF
        assert (run.state_code, run.environment_id, run.kind_code, run.cwd) == (
            SessionState.STARTING,
            NAMED,
            "work",
            CWD,
        )
        assert (run.agent, run.model, run.reasoning_effort) == (
            "reviewer",
            "opus",
            "high",
        )
        assert (run.controller_session, run.conversation_id) == (None, None)
        (brief,) = _turns(session, run.id)
        assert (brief.seq, brief.message, brief.ended_at) == (1, BRIEF, None)
        # It enters the phase that starts the environment: none prepares it.
        assert _server(session, run.id) == [(None, STARTING_NAMED)]
        assert "_LoopStart" in _callbacks()
        clear_after_commit_callbacks()
        # No controller call in the placing.
        assert fake.calls == []

    def test_it_works_on_the_plans_task_and_one_not_in_the_plan_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        starts.named_environment(session, NAMED)

        with pytest.raises(RecordNotFoundException, match="Plan task"):
            starts.start_work_in(
                session,
                project.id,
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
                plan_task_id="nope",
            )

    def test_in_a_paused_project_it_is_held_in_its_environment_with_nothing_run(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        project.paused = True
        session.flush()

        run = _place_in(starts, session, project)

        assert (run.state_code, run.environment_id) == (SessionState.HELD, NAMED)
        held = starts.held(session, run)
        assert held is not None and held.reason == "paused"
        assert _server(session, run.id) == []
        assert _verbs(fake, NAMED) == []

    def test_it_counts_for_the_slot_as_any_work_item(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, work_max=1)[0]
        _not_pilots(fake)
        first = _place_in(starts, session, project)

        second = _start(starts, session, project)

        assert first.state_code == SessionState.STARTING
        assert second.state_code == SessionState.HELD
        held = starts.held(session, second)
        assert held is not None and (held.reason, held.running) == ("slot", 1)

    def test_two_placed_in_one_environment_are_both_placed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)

        first = _place_in(starts, session, project)
        second = _place_in(starts, session, project)

        assert first.id != second.id
        assert [(run.state_code, run.environment_id) for run in (first, second)] == [
            (SessionState.STARTING, NAMED),
            (SessionState.STARTING, NAMED),
        ]

    def test_the_stores_environment_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        fake.add_environment(STORE_ENVIRONMENT_ID, name="PilotProjects", exempt=True)
        starts.named_environment(session, STORE_ENVIRONMENT_ID)

        with pytest.raises(InvalidOperationException) as refused:
            starts.start_work_in(
                session,
                project.id,
                STORE_ENVIRONMENT_ID,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert str(refused.value) == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because {THE_STORE}"
        )
        assert session.scalars(select(Item)).all() == []
        assert session.scalars(select(models.Session)).all() == []

    def test_the_settings_store_is_refused_while_the_record_names_none(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(OTHER_STORE, name="PilotProjects", exempt=True)
        starts.named_environment(session, OTHER_STORE)

        with pytest.raises(InvalidOperationException) as refused:
            starts.start_work_in(
                session,
                project.id,
                OTHER_STORE,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert str(refused.value) == (
            f"Cannot place a work item in {OTHER_STORE} because {THE_STORE}"
        )

    def test_the_store_a_create_replaced_is_refused(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        """The record names the store the create made; the setting still the
        one it replaced, which the server never starts again (DB 647)."""
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(OTHER_STORE, name="PilotProjects", exempt=True)
        starts.named_environment(session, OTHER_STORE)

        with pytest.raises(InvalidOperationException) as refused:
            starts.start_work_in(
                session,
                project.id,
                OTHER_STORE,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert str(refused.value) == (
            f"Cannot place a work item in {OTHER_STORE} because {THE_STORE}"
        )
        assert session.scalars(select(models.Session)).all() == []

    def test_a_store_gone_is_not_the_store(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        told(session, store)

        work = starts.start_work_in(
            session,
            project.id,
            STORE_ENVIRONMENT_ID,
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
        )

        assert _read(session, work.id).environment_id == STORE_ENVIRONMENT_ID

    @pytest.mark.parametrize(
        ("standing", "refusal"),
        [
            ({"state_code": ProjectState.FINISHED}, "its project is finished"),
            ({"archived": True}, "its project is archived"),
        ],
    )
    def test_a_finished_or_archived_project_refuses_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        standing: dict[str, Any],
        refusal: str,
    ) -> None:
        _not_pilots(fake)
        starts.named_environment(session, NAMED)
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        with pytest.raises(
            InvalidOperationException,
            match=f"Cannot place a work item in {NAMED} because {refusal}",
        ):
            starts.start_work_in(
                session,
                project.id,
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert session.scalars(select(Item)).all() == []

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            starts.start_work_in(
                session,
                project.id,
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

    def test_an_unknown_project_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Project"):
            starts.start_work_in(
                session,
                uuid.uuid4(),
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )
