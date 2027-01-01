"""The facts of Pilot's warnings on an act of the Environments popup's, read
from the leases on the environment (F177.9, F177.13): the work items running
there, those waiting there between their turns, and whether it is the store.

No app's jobs run here, so every lease that Agents has is of a list that the question
itself sent."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.agents.calls import LeaseStrength, ListedLease
from app.models import Item, Project, User
from app.models import Session as AgentSession
from app.models.reference import HoldKind, SessionState
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.environment_warnings import EnvironmentWarnings
from app.services.lease_registrations import STORES_REASON, UNTITLEDS_REASON
from tests.support.agents import no_answer, unanswered
from tests.support.environments import (
    ENV,
    LETS_GO,
    WAITS,
    agent_session,
    chat_run,
    held_for,
    names_the_store,
    pool_environment,
    registered_document,
    store_elsewhere,
    store_environment,
)
from tests.support.leases import KEPT_IDLE, KEPT_RUNNING, Record, by_reason, leases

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

    @pytest.mark.parametrize("hold", [*WAITS, *LETS_GO])
    def test_one_held_there_is_running_whatever_holds_it(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        hold: HoldKind,
    ) -> None:
        """A pause or a usage halt too, though Pilot may stop the environment
        meanwhile."""
        run = _work_item(
            container, session, project, SessionState.HELD, "Renaming the badge"
        )
        held_for(session, run, hold)

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "running": ["Renaming the badge"]
        }

    def test_each_question_has_the_record_as_it_opens(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        """No list of the leases but its own has gone out since the turn stopped."""
        warnings = _warnings(container)
        run = _work_item(
            container, session, project, SessionState.RUNNING, "Renaming the badge"
        )
        assert warnings.read(ENV).running == ["Renaming the badge"]

        run.state_code = SessionState.STOPPED
        session.flush()

        assert warnings.read(ENV).model_dump() == NONE | {
            "waiting": ["Renaming the badge"]
        }

    def test_each_running_there_is_named_in_the_order_they_were_placed(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        """One line per work item (F177.9). Placed in one transaction, all three were at
        one moment."""
        _work_item(container, session, project, SessionState.RUNNING, "First")
        _work_item(container, session, project, SessionState.HELD, "Second")
        _work_item(container, session, project, SessionState.STARTING, "Third")

        assert _warnings(container).read(ENV).running == ["First", "Second", "Third"]

    def test_the_one_placed_first_is_first_whatever_its_place_on_its_timeline(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        """Two projects' work items in one environment, by its name."""
        other = Project(created_by_user_id=project.created_by_user_id)
        session.add(other)
        session.flush()
        state = SessionState.STOPPED
        _work_item(container, session, project, state, "Placed today")
        _work_item(container, session, other, state, "Elsewhere", "env-b")
        run = _work_item(container, session, other, state, "Placed yesterday")
        session.get_one(Item, run.id).created_at = datetime.now(UTC) - timedelta(days=1)
        session.flush()

        waiting = _warnings(container).read(ENV).waiting

        assert waiting == ["Placed yesterday", "Placed today"]

    def test_one_that_has_no_title_is_named_as_that(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _work_item(container, session, project, SessionState.RUNNING, "  ")

        assert _warnings(container).read(ENV).running == [UNTITLEDS_REASON]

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
        """A chat is no work item (F177.9), though its lease keeps the environment."""
        chat_run(session, SessionState.RUNNING, ENV)

        assert _warnings(container).read(ENV).model_dump() == NONE

        [lease] = leases(session)
        assert (lease.environment_id, lease.strength) == (ENV, KEPT_RUNNING)

    def test_nor_does_a_projects_chat(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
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

    def test_what_another_app_holds_a_lease_for_is_not_named(
        self, container: ServiceContainer
    ) -> None:
        """Only its holder reads what a lease is for."""
        lease = ListedLease(
            id=uuid.uuid4(),
            held_for="work/1",
            reason="Somebody is typing",
            strength=LeaseStrength.KEPT_RUNNING,
            since=datetime.now(UTC),
            environment_id=ENV,
        )
        container.agents().take_leases("code", 1, [lease])

        assert _warnings(container).read(ENV).model_dump() == NONE


@pytest.mark.usefixtures("environment")
class TestNoAnswer:
    @no_answer
    @pytest.mark.parametrize("call", ["take_leases", "known_environment"])
    def test_without_one_the_question_never_reads_as_if_nothing_were_there(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        call: str,
        arrived: bool,
    ) -> None:
        _work_item(
            container, session, project, SessionState.RUNNING, "Renaming the badge"
        )

        with (
            unanswered(container, call, arrived=arrived) as asked,
            pytest.raises(ControllerUnreachable),
        ):
            _warnings(container).read(ENV)

        assert len(asked) == 1
        assert _warnings(container).read(ENV).running == ["Renaming the badge"]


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
        hand_made = store_elsewhere(container, session, "hand-made")
        store_environment(session, "env-store", name="pilot-store")

        assert _warnings(container).read(hand_made).model_dump() == NONE
        assert _warnings(container).read("env-store").model_dump() == NONE | {
            "store": True
        }

        # Each has the store's lease, which names no work item.
        assert {(lease.environment_id, lease.reason) for lease in leases(session)} == {
            (hand_made, STORES_REASON),
            ("env-store", STORES_REASON),
        }

    @pytest.mark.parametrize(
        ("state", "hold", "needs"),
        [
            (SessionState.RUNNING, None, KEPT_RUNNING),
            (SessionState.HELD, HoldKind.PAUSE, KEPT_IDLE),
        ],
    )
    def test_a_job_running_in_the_store_is_named_beside_it(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        state: SessionState,
        hold: HoldKind | None,
        needs: LeaseStrength,
    ) -> None:
        store_environment(session, ENV, name="pilot-store")
        record = Record(session, container, project)
        record.job("A job", state, needs, store=ENV, hold=hold)

        assert _warnings(container).read(ENV).model_dump() == NONE | {
            "running": ["A job"],
            "store": True,
        }

        assert by_reason(leases(session)) == {
            "A job": (ENV, needs),
            STORES_REASON: (ENV, KEPT_RUNNING),
        }
