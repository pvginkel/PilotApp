"""The environment of a held start: kept up for it while it waits for a slot
or the controller, and under the shutdown timer while its project's pause or
a usage halt holds it, from which its start goes on in a tree made anew (F88.1,
F171.1). Agents gets the leases behind what changed, as in a running app."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.agents.environment_claim_stop import ClaimStop
from app.models import Project, User
from app.models.reference import HoldKind, SessionState
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_controller_state import FinishOutcome
from app.services.relay_send import SESSION_GONE
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    CREATING,
    FREE,
    NAMED,
    PREPARING,
    _env,
    _free,
    _held,
    _not_pilots,
    _place_in,
    _read,
    _Recording,
    _release,
    _row,
    _run,
    _sends,
    _server,
    _services,
    _start,
    _usage,
    _verbs,
)
from tests.services.session_start.support_runs import (
    _claim,
    _failed_before_its_first_line,
    _kinds,
    _named,
    _occupying,
    _stopped_item,
    _turn_ends,
)
from tests.support.environments import STOP_AFTER, claim_stop, past_due
from tests.support.leases import send_leases
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")

HOLDS = ("pause", "halt")
"""What holds a start with no claim on its environment: its project's pause,
or the week's usage halt."""


@pytest.fixture
def one_slot(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts with one slot."""
    return _services(container, supervise, work_max=1, project_max=1)[0]


@pytest.fixture
def claims(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> ClaimStop:
    return claim_stop(container, container.environment_service(), supervise)


def _holds(db: DbSession, project: Project, by: str, on: bool = True) -> None:
    """The project paused or the week's halt on, or off again."""
    if by == "pause":
        project.paused = on
        db.flush()
    else:
        _usage(db, week=0.95 if on else 0.1, five_hour=0.1)


def _slot_freed(db: DbSession, project: Project) -> None:
    """The slot `_occupying` took given back."""
    for run in db.query(models.Session).filter_by(
        project_id=project.id, environment_id=None, state_code=SessionState.RUNNING
    ):
        run.state_code = SessionState.IDLE
    db.flush()


def _round(claims: ClaimStop, db: DbSession) -> None:
    """A round of the claim's stop, behind the list of what changed."""
    send_leases(claims._container)
    claims.run(db)


def _due(claims: ClaimStop, db: DbSession, env_id: str) -> datetime:
    """The environment's shutdown deadline made a minute gone, once the list of what
    changed gave it one."""
    send_leases(claims._container)
    row = _row(db, env_id)
    assert row.server_started_at is not None and row.stop_due_at is not None
    row.stop_due_at = past_due()
    db.flush()
    return row.stop_due_at


def _goes_on(starts: SessionStartService, db: DbSession, run_id: uuid.UUID) -> None:
    """The gate's release, and the start loop's run it asks for."""
    _release(starts)
    clear_after_commit_callbacks()
    run = _read(db, run_id)
    assert run.state_code == SessionState.STARTING
    _run(starts, run)
    clear_after_commit_callbacks()
    assert _read(db, run_id).state_code == SessionState.RUNNING


def _lost_before_its_reset(
    container: ServiceContainer,
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    monkeypatch: pytest.MonkeyPatch,
) -> models.Session:
    """A start that took a running environment and lost the controller at the
    stop before its reset: held there by the outage, its claim cleared."""
    _free(db, fake, state="running")
    run = _start(starts, db, project)
    client = container.controller_environments()
    stop = client.stop_environment

    def unanswered(env_id: str) -> Any:
        fake.outage()
        return stop(env_id)

    monkeypatch.setattr(client, "stop_environment", unanswered)
    _run(starts, run)
    monkeypatch.undo()
    fake.outage(on=False)
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert (run.state_code, run.environment_id) == (SessionState.HELD, FREE)
    assert _claim(_row(db, FREE)) == (None, None, None)
    return run


class TestClaimCleared:
    """A start whose environment's claim was cleared for its reset, held by a
    pause or a usage halt: its environment is under Pilot's claim and timer
    again, and its reset is still to make."""

    @pytest.mark.parametrize("stopped", [True, False], ids=["stopped", "still-up"])
    @pytest.mark.parametrize("by", HOLDS)
    def test_a_resume_with_no_conversation_held_so_goes_on_in_a_tree_made_anew(
        self,
        starts: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        by: str,
        stopped: bool,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        _holds(session, project, by)

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()

        assert run.state_code == SessionState.HELD
        send_leases(starts._container)
        claimed, pod, due = _claim(_row(session, env_id))
        assert claimed is not None and pod is None
        assert due is not None and due > datetime.now(UTC)
        _round(claims, session)
        assert fake.environment(env_id).status == "running"
        _due(claims, session, env_id)
        if stopped:
            _round(claims, session)
            assert fake.environment(env_id).status == "stopped"
            assert _claim(_row(session, env_id)) == (None, None, None)

        _holds(session, project, by, on=False)
        _goes_on(starts, session, run.id)

        assert fake.environment(env_id).resets == 1
        assert _env(session, run.id) == env_id
        row = _row(session, env_id)
        assert row.started_pod_at == fake.environment(env_id).pod_started_at
        assert row.stop_due_at is None

    @pytest.mark.parametrize("stopped", [True, False], ids=["stopped", "still-up"])
    @pytest.mark.parametrize("by", HOLDS)
    def test_a_start_that_lost_the_controller_before_its_reset_and_is_then_held_so(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
        by: str,
        stopped: bool,
    ) -> None:
        run = _lost_before_its_reset(
            container, starts, fake, session, project, monkeypatch
        )
        # Waiting for the controller alone, its environment is left to it.
        _round(claims, session)
        assert _claim(_row(session, FREE)) == (None, None, None)

        _holds(session, project, by)
        _release(starts)

        assert _row(session, FREE).server_started_at is not None
        _due(claims, session, FREE)
        if stopped:
            _round(claims, session)
            assert fake.environment(FREE).status == "stopped"

        _holds(session, project, by, on=False)
        controller_outage.probe_answered()
        _goes_on(starts, session, run.id)

        assert fake.environment(FREE).resets == 1
        assert _row(session, FREE).started_pod_at == (
            fake.environment(FREE).pod_started_at
        )

    def test_a_start_that_loses_the_controller_in_a_paused_project_is_held_so_at_once(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _free(session, fake, state="running")
        run = _start(starts, session, project)
        client = container.controller_environments()
        rename = client.rename_environment

        def paused_then_unanswered(env_id: str, name: str) -> Any:
            project.paused = True
            session.flush()
            fake.outage()
            return rename(env_id, name)

        monkeypatch.setattr(client, "rename_environment", paused_then_unanswered)
        _run(starts, run)

        assert _kinds(session, run.id) == [(HoldKind.PAUSE, True)]
        send_leases(container)
        row = _row(session, FREE)
        assert row.server_started_at is not None and row.stop_due_at is not None

    def test_one_that_waits_for_a_slot_afterwards_is_kept_up_its_reset_to_make(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = one_slot
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        _holds(session, project, "pause")
        run = starts.resume(session, failed.id)
        _due(claims, session, env_id)
        _occupying(session, project, 1)

        _holds(session, project, "pause", on=False)
        _release(starts)

        assert _kinds(session, run.id) == [
            (HoldKind.PAUSE, False),
            (HoldKind.SLOT, True),
        ]
        _round(claims, session)
        assert fake.environment(env_id).status == "running"

        _slot_freed(session, project)
        _goes_on(starts, session, run.id)

        assert fake.environment(env_id).resets == 1

    def test_a_release_that_reads_the_same_reason_claims_a_stopped_one_no_more(
        self,
        starts: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        _holds(session, project, "pause")
        starts.resume(session, failed.id)
        _due(claims, session, env_id)
        _round(claims, session)

        _release(starts)

        assert _claim(_row(session, env_id)) == (None, None, None)

    def test_one_reset_before_the_pause_is_reset_again(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Its rows no longer tell whether its claim is the reset's.
        _free(session, fake)
        run = _start(starts, session, project)
        client = container.controller_environments()
        reset = client.reset_environment

        def then_down(env_id: str) -> Any:
            answer = reset(env_id)
            fake.outage()
            return answer

        monkeypatch.setattr(client, "reset_environment", then_down)
        _run(starts, run)
        monkeypatch.undo()
        fake.outage(on=False)
        assert _row(session, FREE).server_started_at is not None
        _holds(session, project, "pause")
        _release(starts)

        _holds(session, project, "pause", on=False)
        controller_outage.probe_answered()
        _goes_on(starts, session, run.id)

        assert fake.environment(FREE).resets == 2

    @pytest.mark.parametrize("leaving", ["deleting", GONE])
    def test_one_that_left_meanwhile_is_let_go_for_another(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        leaving: str,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        _holds(session, project, "pause")
        run = starts.resume(session, failed.id)
        _row(session, env_id).last_state = leaving
        session.flush()

        _holds(session, project, "pause", on=False)
        _goes_on(starts, session, run.id)

        assert _env(session, run.id) != env_id
        assert fake.created == [env_id, _env(session, run.id)]


class TestHeldAtItsFirstSend:
    """A start held once its headless session was made, its brief not sent."""

    def _held_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        db: DbSession,
        project: Project,
        outage: ControllerOutage,
    ) -> models.Session:
        fake.during_snapshot = fake.outage
        run = _start(starts, db, project)
        _run(starts, run)
        fake.outage(on=False)
        _holds(db, project, "pause")
        _release(starts)
        outage.probe_answered()
        clear_after_commit_callbacks()
        run = _read(db, run.id)
        assert run.state_code == SessionState.HELD
        assert run.controller_session is not None and run.conversation_id is None
        assert _kinds(db, run.id)[-1] == (HoldKind.PAUSE, True)
        return run

    def test_it_goes_on_after_its_environments_stop_in_a_session_and_a_tree_made_anew(
        self,
        starts: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        run = self._held_there(starts, fake, session, project, controller_outage)
        env_id, token = _env(session, run.id), run.token_hash
        _due(claims, session, env_id)
        _round(claims, session)
        assert fake.environment(env_id).status == "stopped"

        _holds(session, project, "pause", on=False)
        _goes_on(starts, session, run.id)

        run = _read(session, run.id)
        assert run.environment_id == env_id and run.controller_session is not None
        assert run.token_hash != token
        assert fake.environment(env_id).resets == 1
        assert [each.name for each in fake.sessions(env_id)] == [run.controller_session]
        assert _sends(fake, env_id, run.controller_session) == 1
        records = [payload for _, payload in _server(session, run.id)]
        assert records[:2] == [PREPARING, CREATING]
        assert records[2]["type"] == SESSION_GONE
        assert records[3:] == [PREPARING, CREATING]

    def test_it_goes_on_to_its_brief_alone_where_its_environment_is_still_up(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        run = self._held_there(starts, fake, session, project, controller_outage)
        env_id, name = _env(session, run.id), run.controller_session

        _holds(session, project, "pause", on=False)
        _goes_on(starts, session, run.id)

        run = _read(session, run.id)
        assert run.controller_session == name
        assert fake.environment(env_id).resets == 0
        assert len(fake.create_bodies) == 1
        # Its claim stands: the timer takes the environment at its turn's end.
        assert _row(session, env_id).started_pod_at is not None

    @pytest.mark.parametrize("claim", ["its-own", "the-timers"])
    def test_it_goes_on_in_a_tree_made_anew_whatever_the_claim_there_reads(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        claim: str,
    ) -> None:
        """Its environment stopped with a claim standing there: someone
        stopped it, or the timer did, and a second pause claimed it again."""
        starts = one_slot
        run = self._held_there(starts, fake, session, project, controller_outage)
        env_id = _env(session, run.id)
        if claim == "its-own":
            fake.set_status(env_id, "stopped")
        else:
            _due(claims, session, env_id)
            _round(claims, session)
            _occupying(session, project, 1)
            for paused in (False, True):
                _holds(session, project, "pause", on=paused)
                _release(starts)
            _slot_freed(session, project)
        assert _row(session, env_id).server_started_at is not None

        _holds(session, project, "pause", on=False)
        _goes_on(starts, session, run.id)

        assert fake.environment(env_id).resets == 1

    @pytest.mark.parametrize("ended", ["ended", "spawn-failure"])
    def test_one_that_had_its_brief_and_ended_is_no_session_given_up(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        ended: FinishOutcome,
    ) -> None:
        # Its send's `202` was lost: the turn ran and its session ended.
        run = self._held_there(starts, fake, session, project, controller_outage)
        env_id, name = _env(session, run.id), run.controller_session
        assert name is not None
        starts._client().send_message(env_id, name, "Rename the badge.")
        fake.finish(env_id, name, ended, "The tests failed.")

        _holds(session, project, "pause", on=False)
        _goes_on(starts, session, run.id)

        assert _read(session, run.id).controller_session == name
        assert _sends(fake, env_id, name) == 1
        assert len(fake.create_bodies) == 1


class TestKept:
    """An environment a start waits in for a slot stays up, with no deadline, and
    goes back to its timer once nothing waits there."""

    def _waiting(
        self,
        starts: SessionStartService,
        fake: _Recording,
        db: DbSession,
        project: Project,
        person: User,
    ) -> models.Session:
        """A stopped work item's Resume, held for a slot, its environment up under
        Pilot's claim, which the stop had armed."""
        stopped = _stopped_item(starts, fake, db, project, person)
        env_id = _env(db, stopped.id)
        send_leases(starts._container)
        assert _row(db, env_id).stop_due_at is not None
        _occupying(db, project, 1)
        run = starts.resume(db, stopped.id)
        clear_after_commit_callbacks()
        assert _kinds(db, run.id) == [(HoldKind.SLOT, True)]
        send_leases(starts._container)
        assert _claim(_row(db, env_id))[0] is not None
        assert _row(db, env_id).stop_due_at is None
        return run

    def test_it_goes_on_there_with_no_start_of_the_environment(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = self._waiting(one_slot, fake, session, project, person)
        env_id = _env(session, run.id)

        _round(claims, session)
        _slot_freed(session, project)
        _goes_on(one_slot, session, run.id)

        assert _verbs(fake, env_id) == []
        assert _row(session, env_id).stop_due_at is None

    def test_once_its_start_is_stopped_its_deadline_counts_from_then(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = self._waiting(one_slot, fake, session, project, person)
        env_id = _env(session, run.id)
        _round(claims, session)
        assert _verbs(fake, env_id) == []
        before = datetime.now(UTC)

        one_slot.stop(session, run.id, person)
        clear_after_commit_callbacks()
        _round(claims, session)

        due = _row(session, env_id).stop_due_at
        assert due is not None and due >= before + STOP_AFTER
        assert _verbs(fake, env_id) == []
        _due(claims, session, env_id)
        _round(claims, session)
        assert fake.environment(env_id).status == "stopped"

    def test_once_the_project_is_paused_it_is_stopped_and_starts_again_when_it_goes_on(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = self._waiting(one_slot, fake, session, project, person)
        env_id = _env(session, run.id)

        _holds(session, project, "pause")
        _release(one_slot)
        _due(claims, session, env_id)
        _round(claims, session)

        assert fake.environment(env_id).status == "stopped"

        _holds(session, project, "pause", on=False)
        _slot_freed(session, project)
        _goes_on(one_slot, session, run.id)

        # On its conversation, in the tree as it left it.
        assert _verbs(fake, env_id) == ["stop", "start"]
        assert fake.environment(env_id).resets == 0
        assert fake.create_bodies[-1]["resume"] == run.conversation_id

    def test_one_placed_by_name_is_stopped_and_started_again_as_it_stood(
        self,
        starts: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # The operator's, which Pilot started for the work (F86.9).
        _not_pilots(fake)
        run = _place_in(starts, session, project)
        fake.during_create = fake.outage
        _run(starts, run)
        fake.outage(on=False)
        assert _read(session, run.id).state_code == SessionState.HELD
        starts._outage.probe_answered()
        _holds(session, project, "pause")
        _release(starts)
        _due(claims, session, NAMED)

        _round(claims, session)
        assert fake.environment(NAMED).status == "stopped"
        _holds(session, project, "pause", on=False)
        _goes_on(starts, session, run.id)

        assert _verbs(fake, NAMED) == ["start", "stop", "start"]
        assert fake.environment(NAMED).resets == 0


class TestNewWork:
    """A free environment kept up for a work item that waits for one."""

    @pytest.fixture
    def freed(
        self,
        claims: ClaimStop,
        one_slot: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> Callable[[], str]:
        """A work item run to its end, its environment free and overdue; its
        id."""

        def run_to_its_end() -> str:
            run = _start(one_slot, session, project)
            _run(one_slot, run)
            run = _read(session, run.id)
            _named(fake, run)
            _turn_ends(one_slot, fake, run, "success")
            clear_after_commit_callbacks()
            env_id = _env(session, run.id)
            _row(session, env_id).last_state = "running"
            session.flush()
            _due(claims, session, env_id)
            return env_id

        return run_to_its_end

    def test_the_held_one_takes_it_over_one_stopped_that_was_freed_later(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        freed: Callable[[], str],
    ) -> None:
        env_id = freed()
        _row(session, env_id).delete_due_at = datetime.now(UTC)
        _free(session, fake)
        _occupying(session, project, 1)
        run = _held(one_slot, session, project)

        _round(claims, session)
        assert _verbs(fake, env_id) == []
        _slot_freed(session, project)
        _goes_on(one_slot, session, run.id)

        assert _env(session, run.id) == env_id
        assert _verbs(fake, env_id) == ["rename", "stop", "reset"]
        assert _verbs(fake, FREE) == []

    @pytest.mark.parametrize("ended_by", ["stop", "pause"])
    def test_once_it_waits_no_more_the_environment_is_stopped_at_the_next_round(
        self,
        one_slot: SessionStartService,
        claims: ClaimStop,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        freed: Callable[[], str],
        ended_by: str,
    ) -> None:
        env_id = freed()
        _occupying(session, project, 1)
        run = _held(one_slot, session, project)
        _round(claims, session)
        assert _verbs(fake, env_id) == []

        if ended_by == "stop":
            one_slot.stop(session, run.id, person)
            clear_after_commit_callbacks()
        else:
            _holds(session, project, "pause")
            _release(one_slot)
        _round(claims, session)

        assert fake.environment(env_id).status == "stopped"
