"""Which environment a start of Pilot's that waits will take, and the order
the pool's free ones are taken in (F171.1, F171.5)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.agents.environment_free import awaited, awaited_by_new_work
from app.agents.models import Environment
from app.models import Project, User
from app.models.reference import HoldKind, SessionState, WorkTrigger
from app.services.container import ServiceContainer
from tests.support.environments import (
    ENV,
    LETS_GO,
    REPO,
    WAITS,
    agent_session,
    chat_run,
    environment_row,
    held_for,
    held_start,
    new_work,
    pool_environment,
    reported_environment,
)

OTHER = "env-b"


def _row(db: Session, env_id: str = ENV) -> Environment:
    row = environment_row(db, env_id)
    assert row is not None
    return row


def _freed(db: Session, env_id: str, state: str, days_ago: float) -> None:
    """A free environment of the pool in `state`, under Pilot's claim while it
    runs, freed `days_ago`."""
    pool_environment(
        db,
        env_id,
        state=state,
        claimed=state != "stopped",
        delete_due=datetime.now(UTC) + timedelta(days=7 - days_ago),
    )


def _awaited(db: Session, *env_ids: str) -> list[str]:
    return [env_id for env_id in env_ids if awaited_by_new_work(db, _row(db, env_id))]


class TestAwaited:
    """A start held in the environment itself."""

    @pytest.mark.parametrize("kind", WAITS)
    def test_one_held_there_by_what_ends_soon_will_take_it(
        self, session: Session, project: Project, kind: HoldKind
    ) -> None:
        reported_environment(session)
        held_start(session, project, kind)

        assert awaited(session, _row(session))

    @pytest.mark.parametrize("kind", LETS_GO)
    def test_one_held_there_by_a_pause_or_a_halt_keeps_nothing_up(
        self, session: Session, project: Project, kind: HoldKind
    ) -> None:
        reported_environment(session)
        held_start(session, project, kind)

        assert not awaited(session, _row(session))

    def test_one_of_two_held_there_is_enough(
        self, session: Session, project: Project
    ) -> None:
        reported_environment(session)
        held_start(session, project, HoldKind.PAUSE)
        held_start(session, project, HoldKind.SLOT)

        assert awaited(session, _row(session))

    def test_its_open_hold_alone_is_read(
        self, session: Session, project: Project
    ) -> None:
        reported_environment(session)
        run = held_start(session, project, HoldKind.PAUSE)

        held_for(session, run, HoldKind.SLOT)
        assert awaited(session, _row(session))

        held_for(session, run, HoldKind.WEEK_HALT)
        assert not awaited(session, _row(session))

    def test_a_chats_run_held_there_will_take_it(self, session: Session) -> None:
        reported_environment(session)
        held_for(session, chat_run(session, SessionState.HELD), HoldKind.OUTAGE)

        assert awaited(session, _row(session))

    @pytest.mark.parametrize(
        "state", [SessionState.STOPPED, SessionState.IDLE, SessionState.FAILED]
    )
    def test_a_session_at_rest_there_is_no_start(
        self, session: Session, project: Project, state: SessionState
    ) -> None:
        reported_environment(session)
        agent_session(session, project, state)

        assert not awaited(session, _row(session))

    def test_one_held_elsewhere_keeps_only_its_own(
        self, session: Session, project: Project
    ) -> None:
        reported_environment(session)
        reported_environment(session, OTHER)
        held_start(session, project, HoldKind.SLOT, OTHER)

        assert not awaited(session, _row(session))


class TestAwaitedByNewWork:
    """A free environment of the repository for each work item with none
    yet, the ones their starts would take in the take's order."""

    def test_with_none_waiting_none_is_kept(self, session: Session) -> None:
        _freed(session, ENV, "running", 1)

        assert _awaited(session, ENV) == []

    @pytest.mark.parametrize("kind", [*WAITS, None])
    def test_one_held_or_on_its_way_to_its_take_keeps_one(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        kind: HoldKind | None,
    ) -> None:
        _freed(session, ENV, "running", 1)
        _freed(session, OTHER, "running", 2)
        run = new_work(session, container, project, kind)

        assert _awaited(session, ENV, OTHER) == [ENV]
        assert awaited(session, _row(session))

        # Its take ends it: it is in one.
        run.environment_id = ENV
        session.flush()
        assert _awaited(session, ENV, OTHER) == []

    @pytest.mark.parametrize("kind", LETS_GO)
    def test_one_held_by_a_pause_or_a_halt_keeps_none(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        kind: HoldKind,
    ) -> None:
        _freed(session, ENV, "running", 1)
        new_work(session, container, project, kind)

        assert _awaited(session, ENV) == []

    def test_as_many_are_kept_as_wait_whatever_their_projects(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        for days_ago, env_id in enumerate((ENV, OTHER, "env-c")):
            _freed(session, env_id, "running", days_ago)
        new_work(session, container, project, HoldKind.SLOT)
        run = new_work(session, container, other, HoldKind.SLOT)

        assert _awaited(session, ENV, OTHER, "env-c") == [ENV, OTHER]

        held_for(session, run, None)
        assert _awaited(session, ENV, OTHER, "env-c") == [ENV]

    def test_one_that_runs_is_kept_before_one_freed_later_that_does_not(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _freed(session, ENV, "stopped", 0)
        _freed(session, OTHER, "running", 5)
        new_work(session, container, project, HoldKind.SLOT)

        assert _awaited(session, ENV, OTHER) == [OTHER]

    def test_another_repositorys_work_keeps_none(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _freed(session, ENV, "running", 1)
        new_work(session, container, project, HoldKind.SLOT, repo="example/Other")

        assert _awaited(session, ENV) == []

    def test_a_held_job_keeps_none(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        # It runs in the store, and has no environment until it starts there.
        _freed(session, ENV, "running", 1)
        job = agent_session(session, project, SessionState.HELD)
        job.environment_id, job.kind_code = None, "job"
        session.flush()
        container.record_service().place_work(
            project, job, "Setting up the project", trigger=WorkTrigger.SETUP
        )

        assert _awaited(session, ENV) == []

    def test_one_that_is_creating_its_own_keeps_none(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _freed(session, ENV, "running", 1)
        creating = new_work(session, container, project, None)

        assert not awaited_by_new_work(session, _row(session), {creating.id})
        assert not awaited(session, _row(session), {creating.id})
        assert awaited_by_new_work(session, _row(session), {uuid.uuid4()})

    @pytest.mark.parametrize(
        ("state", "claimed", "kept"),
        [
            ("provisioning", True, True),
            ("starting", True, True),
            ("starting", False, False),
            ("running", False, False),
            ("error", True, False),
            ("deleting", True, False),
            ("gone", True, False),
        ],
    )
    def test_one_coming_up_counts_as_running_and_one_no_start_takes_does_not(
        self,
        container: ServiceContainer,
        session: Session,
        project: Project,
        state: str,
        claimed: bool,
        kept: bool,
    ) -> None:
        pool_environment(session, state=state, claimed=claimed)
        new_work(session, container, project, HoldKind.SLOT)

        assert _awaited(session, ENV) == ([ENV] if kept else [])

    def test_one_coming_up_takes_no_running_ones_place(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        # Until it runs, the start would take the other.
        _freed(session, ENV, "running", 1)
        pool_environment(session, OTHER, state="starting", claimed=True)
        new_work(session, container, project, HoldKind.SLOT)

        assert _awaited(session, ENV, OTHER) == [ENV, OTHER]

        _row(session, OTHER).last_state = "running"
        session.flush()
        assert _awaited(session, ENV, OTHER) == [OTHER]

    def test_one_a_session_holds_is_not_free_to_keep(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        _freed(session, ENV, "running", 0)
        _freed(session, OTHER, "running", 1)
        held_start(session, project, HoldKind.PAUSE)
        new_work(session, container, project, HoldKind.SLOT)

        assert _awaited(session, ENV, OTHER) == [OTHER]

    def test_one_not_the_pools_is_never_kept(
        self, container: ServiceContainer, session: Session, project: Project
    ) -> None:
        row = reported_environment(session)
        row.repo = REPO
        session.flush()
        new_work(session, container, project, HoldKind.SLOT)

        assert _awaited(session, ENV) == []
