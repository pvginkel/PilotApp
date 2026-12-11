"""The facts of Pilot's warnings on an act of the Environments popup's, read
from Pilot's record (F177.9, F177.13): the work items running in the
environment, those waiting there between their turns, and whether it is the
store."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.models import Project, User
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.environment_warnings import EnvironmentWarnings
from tests.support.environments import (
    ENV,
    agent_session,
    names_the_store,
    pool_environment,
    registered_document,
    store_environment,
)

NONE = {"running": [], "waiting": [], "store": False}


def _warnings(container: ServiceContainer) -> EnvironmentWarnings:
    return container.environment_warnings()


def _work_item(
    container: ServiceContainer,
    session: Session,
    project: Project,
    state: SessionState,
    title: str,
    env_id: str = ENV,
) -> AgentSession:
    """A work item of `project` whose run is in the environment, in `state`."""
    run = agent_session(session, project, state, env_id)
    container.record_service().place_work(project, run, title)
    return run


@pytest.fixture
def environment(session: Session) -> None:
    pool_environment(session)
    pool_environment(session, "env-b")


@pytest.mark.usefixtures("environment")
class TestWorkItems:
    def test_none_there_warns_of_nothing(self, container: ServiceContainer) -> None:
        assert _warnings(container).read(ENV).model_dump() == NONE

    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.STARTING, SessionState.HELD]
    )
    def test_a_turn_running_starting_or_held_to_resume_there_is_running(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        _work_item(container, session, project, state, "Renaming the badge")

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "running": ["Renaming the badge"]
        }

    def test_each_running_there_is_named_in_the_order_they_were_placed(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        """One line per work item (F177.9)."""
        _work_item(container, session, project, SessionState.RUNNING, "First")
        _work_item(container, session, project, SessionState.HELD, "Second")
        _work_item(container, session, project, SessionState.STARTING, "Third")

        assert _warnings(container).read(ENV).running == ["First", "Second", "Third"]

    @pytest.mark.parametrize("state", [SessionState.STOPPED, SessionState.FAILED])
    def test_an_open_one_stopped_or_failed_there_is_waiting(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        """It may resume there (F143.2)."""
        _work_item(container, session, project, state, "Renaming the badge")

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "waiting": ["Renaming the badge"]
        }

    def test_one_owed_its_nudge_there_is_waiting(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        run = _work_item(
            container, session, project, SessionState.IDLE, "Renaming the badge"
        )
        run.nudge_owed_at = datetime.now(UTC)
        session.flush()

        assert _warnings(container).read(ENV).waiting == ["Renaming the badge"]

    def test_one_whose_run_registered_a_document_there_still_open_is_waiting(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        """Its next turn resumes there once each is closed."""
        run = _work_item(
            container, session, project, SessionState.IDLE, "Renaming the badge"
        )
        registered_document(session, container, project, run, "awaiting")
        registered_document(session, container, project, run, "published")

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "waiting": ["Renaming the badge"]
        }

    def test_one_running_there_is_not_also_waiting(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        run = _work_item(
            container, session, project, SessionState.RUNNING, "Renaming the badge"
        )
        registered_document(session, container, project, run, "awaiting")

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "running": ["Renaming the badge"]
        }

    def test_running_and_waiting_ones_are_each_named_once(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _work_item(container, session, project, SessionState.STOPPED, "Stopped")
        _work_item(container, session, project, SessionState.RUNNING, "Running")
        documented = _work_item(
            container, session, project, SessionState.IDLE, "Documented"
        )
        registered_document(session, container, project, documented, "awaiting")

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "running": ["Running"],
            "waiting": ["Stopped", "Documented"],
        }

    def test_one_closed_for_good_binds_it_no_more(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        person: User,
    ) -> None:
        run = _work_item(
            container, session, project, SessionState.STOPPED, "Renaming the badge"
        )

        container.record_service().close_work(
            project, run.id, person, "close Renaming the badge"
        )

        assert _warnings(container).read(ENV).model_dump() == NONE

    @pytest.mark.parametrize("state", [SessionState.IDLE, SessionState.ENDED])
    def test_one_at_rest_with_nothing_open_is_not_named(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        state: SessionState,
    ) -> None:
        _work_item(container, session, project, state, "Renaming the badge")

        assert _warnings(container).read(ENV).model_dump() == NONE

    def test_ones_in_another_environment_are_not_named(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _work_item(
            container, session, project, SessionState.RUNNING, "Running", "env-b"
        )
        run = _work_item(
            container, session, project, SessionState.IDLE, "Documented", "env-b"
        )
        registered_document(session, container, project, run, "awaiting")

        assert _warnings(container).read(ENV).model_dump() == NONE

    def test_a_chat_answering_there_adds_nothing(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        """A chat is no work item (F177.9)."""
        session.add(
            AgentSession(
                project_id=project.id,
                environment_id=ENV,
                kind_code="chat",
                cwd="/work/Example",
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.RUNNING,
            )
        )
        session.flush()

        assert _warnings(container).read(ENV).model_dump() == NONE


class TestStore:
    def test_the_store_the_record_names_is_the_store(
        self, container: ServiceContainer, session: Session
    ) -> None:
        store_environment(session, ENV, name="pilot-store")

        assert _warnings(container).read(ENV).model_dump() == NONE | {"store": True}

    def test_the_settings_while_the_record_names_none_is_the_store(
        self, container: ServiceContainer, session: Session
    ) -> None:
        """F177.13: the hand-made store before the switch."""
        names_the_store(container, ENV)

        assert _warnings(container).read(ENV).store is True

    def test_the_hand_made_store_a_create_replaced_is_not(
        self, container: ServiceContainer, session: Session
    ) -> None:
        """F177.13: the replaced PilotProjects, an ordinary environment with
        no warning, though the setting still names it."""
        names_the_store(container, ENV)
        store_environment(session, "env-store", name="pilot-store")

        assert _warnings(container).read(ENV).store is False
        assert _warnings(container).read("env-store").store is True

    def test_work_running_in_the_store_is_named_beside_it(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        store_environment(session, ENV, name="pilot-store")
        _work_item(container, session, project, SessionState.RUNNING, "A job")

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "running": ["A job"],
            "store": True,
        }
