"""A start on a new conversation in an environment it took runs in it reset
(§13.5; review B3; V02, V05, V19, V20); the start of a work item placed in an
environment by name starts the environment when it is stopped, under the
claim, and makes, takes, names and resets none (F86.9; DB 344); a bring-up
refused at the node's cap stops one idle environment and is made once more
(F171.5, F143.5), the refused start failing only where nothing could be
stopped."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.controller_shapes import EnvironmentStatus
from app.models import Environment, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.relay_send import SEND_FAILED, STARTING
from app.services.relay_service import CONTINUE
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CREATE_ENVIRONMENT,
    CREATING,
    CWD,
    FREE,
    NAMED,
    NAMED_NAME,
    PREPARING,
    REPO,
    STARTING_NAMED,
    _assert_failed,
    _brought_up,
    _calls_on,
    _env,
    _free,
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
    _start_work,
    _turns,
    _verbs,
)
from tests.services.session_start.support_runs import _claim, _named, _turn_ends
from tests.support.environments import agent_session, claim_stop, idle_pool_environment
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.leases import send_leases
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


WAIT = "?wait=settled&waitMs=3600000"


class TestRunResets:
    """A start on a new conversation in an environment it took runs in it
    reset: stopped first unless it is, its settled `stopped` awaited, then
    reset, whose `202` takes the claim and which no start follows (§13.5;
    review B3; V02, V05, V19, V20)."""

    @pytest.mark.parametrize("state", ["running", "stopping"])
    def test_one_not_stopped_is_stopped_and_its_stop_awaited_before_its_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        state: EnvironmentStatus,
    ) -> None:
        old_pod = _free(session, fake, state=state).started_pod_at
        run = _start(starts, session, project)

        _run(starts, run)

        assert _calls_on(fake, FREE)[:5] == [
            f"POST /environments/{FREE}/rename",
            f"POST /environments/{FREE}/stop",
            f"GET /environments/{FREE}{WAIT}",
            f"POST /environments/{FREE}/reset",
            f"GET /environments/{FREE}{WAIT}",
        ]
        assert fake.environment(FREE).resets == 1
        assert _read(session, run.id).state_code == SessionState.RUNNING
        # The claim is the reset's, on the pod it brought up.
        row = _row(session, FREE)
        assert row.server_started_at is not None
        assert row.started_pod_at == fake.environment(FREE).pod_started_at
        assert row.started_pod_at not in (None, old_pod)

    def test_a_reset_the_controller_refuses_fails_the_start_unretried(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        # No time to stand idle: the next tick is due.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        _free(session, fake)
        fake.capped(FREE)
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None
        assert "refused its reset" in run.error and "environment limit" in run.error
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert _verbs(fake, FREE) == ["rename", "stop", "reset"]
        assert fake.environment(FREE).resets == 0
        assert not controller_outage.holds
        # Bound to its item, which shows Resume (D1), and under the timer.
        assert run.environment_id == FREE
        send_leases(container)
        claim_stop(container, environments, supervise).run(session)
        assert _verbs(fake, FREE)[-1] == "stop"
        assert fake.environment(FREE).status == "stopped"

    def test_an_environment_that_settles_error_after_its_reset_fails_the_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _free(session, fake)
        fake.settle_starts(FREE, "error")
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "it settled error" in run.error
        assert fake.environment(FREE).resets == 1
        assert fake.create_bodies == []
        # Its Resume is a fresh start: it is stopped, out of `error`, and reset
        # again (review B1).
        fake.settle_starts(FREE, "running")
        starts.resume(session, run.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, FREE)[-3:] == ["rename", "stop", "reset"]
        assert fake.environment(FREE).resets == 2

    def test_a_reset_whose_202_was_lost_is_made_again(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        _free(session, fake)
        fake.lose_reset = True
        run = _start(starts, session, project)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.HELD, FREE)
        assert controller_outage.holds
        # Made at the controller, but its rows say no claim: still to make.
        assert fake.environment(FREE).resets == 1
        row = _row(session, FREE)
        assert (row.server_started_at, row.started_pod_at) == (None, None)

        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        # The pod the lost reset brought up is stopped, and the tree made anew
        # a second time: no work runs in an unreset tree.
        assert _verbs(fake, FREE) == [
            "rename",
            "stop",
            "reset",
            "rename",
            "stop",
            "reset",
        ]
        assert fake.environment(FREE).resets == 2
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, PREPARING),
            (None, CREATING),
        ]
        row = _row(session, FREE)
        assert row.started_pod_at == fake.environment(FREE).pod_started_at

    def test_a_start_cut_after_its_reset_awaits_its_settle_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _free(session, fake)
        run = _start(starts, session, project)
        client = container.controller_environments()
        reset = client.reset_environment

        def then_down(env_id: str) -> Any:
            reset_answer = reset(env_id)
            fake.outage()
            return reset_answer

        monkeypatch.setattr(client, "reset_environment", then_down)

        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.HELD
        # Its claim says the reset was made, its settle still to await.
        row = _row(session, FREE)
        claimed = row.server_started_at
        assert claimed is not None and row.started_pod_at is None

        monkeypatch.undo()
        fake.outage(on=False)
        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, FREE) == ["rename", "stop", "reset"]
        assert fake.environment(FREE).resets == 1
        row = _row(session, FREE)
        assert row.server_started_at == claimed
        assert row.started_pod_at == fake.environment(FREE).pod_started_at
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, PREPARING),
            (None, CREATING),
        ]

    def test_a_start_held_before_its_reset_and_stopped_leaves_it_under_the_timer(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Taken running under Pilot's claim, its claim cleared at the take, and
        # its stop unanswered (V19; D1).
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        _free(session, fake, state="running")
        run = _start(starts, session, project)
        client = container.controller_environments()
        stop = client.stop_environment

        def unanswered(env_id: str) -> Any:
            fake.outage()
            return stop(env_id)

        monkeypatch.setattr(client, "stop_environment", unanswered)
        _run(starts, run)
        assert _read(session, run.id).state_code == SessionState.HELD
        row = _row(session, FREE)
        assert (row.server_started_at, row.stop_due_at) == (None, None)
        assert fake.environment(FREE).status == "running"
        monkeypatch.undo()
        fake.outage(on=False)
        controller_outage.probe_answered()

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        send_leases(container)

        row = _row(session, FREE)
        assert row.server_started_at is not None and row.stop_due_at is not None
        claim_stop(container, environments, supervise).run(session)
        assert fake.environment(FREE).status == "stopped"
        assert fake.environment(FREE).resets == 0
        row = _row(session, FREE)
        assert (row.server_started_at, row.stop_due_at) == (None, None)
        assert _read(session, run.id).environment_id == FREE


class TestRunPlacedByName:
    """The start of a work item placed in an environment by name (F86.9; DB
    344): it starts the environment when it is stopped, under the claim, and
    makes, takes, names and resets none, in one Pilot did not create as in
    one of Pilot's own."""

    def test_a_stopped_environment_pilot_did_not_create_is_started_under_the_claim(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        run = _place_in(starts, session, project)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, NAMED)
        assert _verbs(fake, NAMED) == ["start"]
        assert fake.created == []
        assert CREATE_ENVIRONMENT not in fake.calls
        assert (fake.environment(NAMED).name, fake.environment(NAMED).resets) == (
            NAMED_NAME,
            0,
        )
        row = _row(session, NAMED)
        assert (row.name, row.server_created_at) == (NAMED_NAME, None)
        # F88.1: Pilot started it, so the shutdown timer has it.
        assert row.server_started_at is not None
        assert row.started_pod_at == fake.environment(NAMED).pod_started_at is not None
        assert _server(session, run.id) == [(None, STARTING_NAMED), (None, CREATING)]
        (headless,) = fake.sessions(NAMED)
        assert run.controller_session == headless.name
        assert fake.create_bodies == [{"cwd": CWD}]
        assert _sends(fake, NAMED, headless.name) == 1

    def test_a_running_one_is_left_as_it_runs_under_no_claim(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake, "running")
        pod = fake.environment(NAMED).pod_started_at
        run = _place_in(starts, session, project)

        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, NAMED) == ["start"]
        assert fake.environment(NAMED).pod_started_at == pod
        assert _claim(_row(session, NAMED)) == (None, None, None)

    def test_one_of_pilots_own_holding_an_earlier_work_items_tree_is_started_as_it_stands(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # P-293: free, so a start by its repository would take and reset it.
        _free(session, fake)
        run = _place_in(starts, session, project, FREE)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, FREE)
        assert _verbs(fake, FREE) == ["start"]
        assert (fake.environment(FREE).name, fake.environment(FREE).resets) == (None, 0)
        assert fake.created == []
        assert _row(session, FREE).name == FREE
        assert _server(session, run.id) == [
            (None, {"type": STARTING, "text": f"Starting {FREE}…"}),
            (None, CREATING),
        ]

    def test_no_start_by_its_repository_takes_it_while_the_work_is_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _free(session, fake)
        named = _place_in(starts, session, project, FREE)
        _run(starts, named)

        by_repository = _start(starts, session, project)
        _run(starts, by_repository)

        (created,) = fake.created
        assert _env(session, by_repository.id) == created != FREE
        assert _verbs(fake, FREE) == ["start"]
        assert fake.environment(FREE).resets == 0

    def test_the_delete_timer_leaves_it_while_the_work_is_there(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts, _, pool, _ = _services(container, supervise)
        _free(session, fake, freed_at=datetime.now(UTC) - timedelta(days=8))
        _place_in(starts, session, project, FREE)

        send_leases(container)
        pool.run_delete_timer(session)

        assert fake.environment(FREE).status == "stopped"
        row = _row(session, FREE)
        assert (row.last_state, row.delete_due_at) == ("stopped", None)

    def test_one_held_at_the_gate_starts_there_once_it_opens(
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
        project.paused = False
        session.flush()

        _release(starts)
        clear_after_commit_callbacks()

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.STARTING, NAMED)
        _run(starts, run)
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, NAMED) == ["start"]
        assert _server(session, run.id) == [(None, STARTING_NAMED), (None, CREATING)]

    def test_one_the_controller_no_longer_has_fails_its_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        run = _place_in(starts, session, project)
        fake.remove_environment(NAMED)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.environment_id == NAMED
        assert fake.created == []

    @pytest.mark.parametrize("pilots_own", [False, True])
    def test_its_resume_with_no_conversation_starts_afresh_there_untaken_and_unreset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        pilots_own: bool,
    ) -> None:
        env_id = FREE if pilots_own else NAMED
        if pilots_own:
            _free(session, fake)
        else:
            _not_pilots(fake)
        fake.refuse_sends = True
        failed = _place_in(starts, session, project, env_id)
        _run(starts, failed)
        fake.refuse_sends = False
        failed = _read(session, failed.id)
        assert failed.state_code == SessionState.FAILED
        assert failed.conversation_id is None
        earlier = failed.controller_session
        assert earlier is not None
        claim = _claim(_row(session, env_id))
        assert claim[0] is not None

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()

        # In a headless session of its own, in the environment as it stands:
        # its claim is the one its first start took.
        assert (run.state_code, run.environment_id, run.controller_session) == (
            SessionState.STARTING,
            env_id,
            None,
        )
        assert _claim(_row(session, env_id))[:2] == claim[:2]
        _run(starts, run)
        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, env_id)
        assert run.controller_session not in (None, earlier)
        assert _verbs(fake, env_id) == ["start", "start"]
        assert fake.environment(env_id).resets == 0
        assert fake.created == []
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, BRIEF]
        assert _server(session, run.id)[-2:] == [
            (
                None,
                {"type": STARTING, "text": f"Starting {_row(session, env_id).name}…"},
            ),
            (None, CREATING),
        ]

    def test_a_stopped_one_resumes_its_conversation_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _not_pilots(fake)
        run = _place_in(starts, session, project)
        _run(starts, run)
        clear_after_commit_callbacks()
        run = _read(session, run.id)
        _named(fake, run)
        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        _turn_ends(starts, fake, run, "interrupted")
        name = run.controller_session

        resumed = starts.resume(session, run.id)
        clear_after_commit_callbacks()
        _run(starts, resumed)

        resumed = _read(session, run.id)
        assert (resumed.state_code, resumed.environment_id) == (
            SessionState.RUNNING,
            NAMED,
        )
        assert resumed.controller_session == name
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, CONTINUE]
        assert _verbs(fake, NAMED) == ["start"]

    def test_one_stopped_while_held_claims_nothing_of_its_environment(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        # One of Pilot's own with no claim: a start by its repository that
        # ends before its reset claims it for the timer, which this never
        # does (DB 344).
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        _free(session, fake)
        project.paused = True
        session.flush()
        run = _place_in(starts, session, project, FREE)
        fake.calls.clear()

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        send_leases(container)
        claim_stop(container, environments, supervise).run(session)

        assert _read(session, run.id).state_code == SessionState.STOPPED
        assert _claim(_row(session, FREE)) == (None, None, None)
        assert _calls_on(fake, FREE) == []


class TestRoomMade:
    """A work item's bring-up refused at the node's cap stops one idle
    environment and is made once more (F171.5, F143.5); the refused start
    fails only where nothing could be stopped (`TestRunFails`)."""

    def test_another_repositorys_free_environment_makes_room_for_its_create(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # P-429's second gap: a free environment of the pool serves the start
        # of a repository it was not made from.
        other = "example-other-free"
        idle_pool_environment(session, fake, other, repo="example/Other")
        fake.capped()
        run = _start(starts, session, project)

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.environment_id == fake.created[0]
        assert fake.environment(other).status == "stopped"
        assert fake.calls.count(CREATE_ENVIRONMENT) == 2


class TestRunFails:
    @pytest.mark.parametrize(
        ("refusal", "repo", "problem"),
        [
            ("capped", REPO, "409 admission-blocked"),
            ("not-whitelisted", REPO, "403 namespace-not-whitelisted"),
            ("invalid", "not-a-repository", "422 validation-error"),
        ],
    )
    def test_a_create_the_controller_refuses_fails_the_session_unretried(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        refusal: str,
        repo: str,
        problem: str,
    ) -> None:
        if refusal == "capped":
            fake.capped()
        elif refusal == "not-whitelisted":
            fake.not_whitelisted("example")
        run = _read(session, _start_work(starts, session, project, repo=repo).id)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and problem in run.error
        assert run.environment_id is None
        assert _server(session, run.id) == [
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert session.scalars(select(Environment.id)).all() == [STORE_ENVIRONMENT_ID]
        assert not controller_outage.holds

    @pytest.mark.parametrize("status", ["error", "stopped"])
    def test_an_environment_that_settles_other_than_running_fails_the_session(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        status: str,
    ) -> None:
        fake.settle_creates(status)
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and f"it settled {status}" in run.error
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert fake.create_bodies == []
        # Bound to its item, which shows Resume (D1).
        assert run.environment_id == fake.created[0]

    def test_a_session_create_the_controller_refuses_fails_the_session(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        fake.during_settle = lambda: fake.unreachable(fake.created[0])
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "worker-unreachable" in run.error
        assert run.controller_session is None
        # The controller answered, about one environment (review O2).
        assert not controller_outage.holds
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, CREATING),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]

    def test_a_brief_whose_send_fails_fails_the_session_with_the_turns_error(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        fake.refuse_sends = True
        run = _start(starts, session, project)

        _run(starts, run)

        (brief,) = _turns(session, run.id)
        assert brief.error is not None and "worker-unreachable" in brief.error
        assert not controller_outage.holds
        run = _assert_failed(session, run.id, brief.error)
        assert run.controller_session is not None
        # The send's own record says so, in the brief's Turn.
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, CREATING),
            (1, {"type": SEND_FAILED, "reason": brief.error}),
        ]

    @pytest.mark.parametrize("failure", ["create", "send"])
    def test_a_failed_start_has_the_environment_pilot_created_stopped(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        failure: str,
    ) -> None:
        # Review r1, B2 (F125): no time to stand idle, so the next tick is due.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        if failure == "create":
            fake.during_settle = lambda: fake.unreachable(fake.created[0])
        else:
            fake.refuse_sends = True
        run = _start(starts, session, project)

        _run(starts, run)

        _assert_failed(session, run.id)
        env_id = _env(session, run.id)
        send_leases(container)
        assert _row(session, env_id).stop_due_at is not None
        claim_stop(container, environments, supervise).run(session)
        assert fake.environment(env_id).status == "stopped"
        row = _row(session, env_id)
        assert (row.stop_due_at, row.server_started_at) == (None, None)

    def test_a_failed_start_leaves_the_timer_unarmed_while_another_session_runs_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        other = agent_session(session, project, SessionState.RUNNING, env_id)
        starts._container.record_service().place_work(project, other, "Another")
        fake.refuse_sends = True

        _run(starts, run)

        _assert_failed(session, run.id)
        send_leases(starts._container)
        row = _row(session, env_id)
        assert row.server_started_at is not None and row.stop_due_at is None

    def test_a_failed_create_arms_no_timer(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        fake.capped()
        run = _start(starts, session, project)

        _run(starts, run)
        send_leases(container)
        claim_stop(container, environments, supervise).run(session)

        _assert_failed(session, run.id)
        assert session.scalars(select(Environment.id)).all() == [STORE_ENVIRONMENT_ID]
        assert [call for call in fake.calls if call.endswith("/stop")] == []
