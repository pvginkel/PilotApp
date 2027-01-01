"""Every headless create the start makes hands its session Pilot's MCP server,
with a token minted for that create (TD §4.5; F84; V02); a free environment of
Pilot's own taken before one is created, and renamed after the taking Project
(§13.5; DB 240; refinement D1; V01, V10, V17, V18)."""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import inspect
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, Turn, User
from app.models.reference import SessionState, TurnCause, WorkTrigger
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.pilot_server import token_hash
from app.services.relay_send import STARTING
from app.services.relay_service import STOPPED_UNSENT
from app.services.session_start_service import SessionStartService
from app.services.timeline_status import work_status
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CREATE_ENVIRONMENT,
    CREATING,
    CWD,
    FREE,
    MCP_URL,
    PREPARING,
    REPO,
    SLUG,
    _assert_failed,
    _brought_up,
    _calls_on,
    _env,
    _free,
    _project_named,
    _read,
    _Recording,
    _records,
    _release,
    _row,
    _run,
    _sends,
    _server,
    _services,
    _start,
    _start_work,
    _token,
)
from tests.services.session_start.support_runs import (
    _failed_before_its_first_line,
    _stopped_item,
)
from tests.support.environments import brought, environment_rows
from tests.support.estimates import ESTIMATES
from tests.support.leases import KEPT_RUNNING, leased_as, send_leases
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestPilotServerHanded:
    """Every headless create the start makes hands its session Pilot's MCP
    server, with a token minted for that create (TD §4.5; F84; V02)."""

    @pytest.fixture
    def starts(
        self, container: ServiceContainer, fake: _Recording, supervise: Supervise
    ) -> SessionStartService:
        return _services(container, supervise, mcp_url=MCP_URL)[0]

    def test_the_create_carries_the_token_and_the_server_and_the_session_takes_its_hash(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        placed = run.token_hash

        _run(starts, run)

        (body,) = fake.create_bodies
        token = _token(body)
        assert body["env"] == [f"PILOT_TOKEN={token}", f"PILOT_MCP_URL={MCP_URL}"]
        (entry,) = body["mcpConfig"]
        assert json.loads(entry) == {
            "mcpServers": {
                "pilot": {
                    "type": "http",
                    "url": MCP_URL,
                    "headers": {"Authorization": "Bearer ${PILOT_TOKEN}"},
                }
            }
        }
        assert "strictMcpConfig" not in body
        assert body["cwd"] == CWD
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.token_hash == token_hash(token)
        assert run.token_hash != placed
        assert run.environment_id is not None and run.controller_session is not None
        created = fake.session(run.environment_id, run.controller_session)
        assert created.create_body == body
        # A check acting as the session is handed what it was (V22).
        assert fake.session_env(run.environment_id, run.controller_session) == {
            "PILOT_TOKEN": token,
            "PILOT_MCP_URL": MCP_URL,
        }

    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_brain_sessions_create_hands_pilot_store(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        kind: str,
    ) -> None:
        fake.add_environment("store-env", name="Store", status="running")
        # A brain session's create is boxed: its cwd and its folder on disk.
        fake.put_file("store-env", "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake.put_file("store-env", f"/work/Projects/{SLUG}/plan.json", b"{}")
        session.add_all(environment_rows("store-env", "Store", exempt=True))
        now = datetime.now(UTC)
        run = models.Session(
            project_id=project.id,
            environment_id="store-env",
            kind_code=kind,
            cwd="/work/PilotProjects",
            token_hash="1" * 64,
            state_code=SessionState.STARTING,
            turns=1,
            turn_started_at=now,
        )
        session.add(run)
        session.flush()
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message=BRIEF,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()
        if kind == "job":
            container.record_service().place_work(
                project, run, "Placing the next steps", trigger=WorkTrigger.ITEM_DONE
            )

        _run(starts, run)

        (body,) = fake.create_bodies
        (entry,) = body["mcpConfig"]
        assert json.loads(entry)["mcpServers"]["pilot"]["url"] == f"{MCP_URL}/store"

    def test_the_tokens_plaintext_is_in_no_row_record_or_log_line(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        run = _start(starts, session, project)

        with caplog.at_level(logging.DEBUG):
            _run(starts, run)

        token = _token(fake.create_bodies[0])
        assert token not in caplog.text
        for stored in _records(session, run.id):
            assert token not in json.dumps(stored.record.payload)
        row = _read(session, run.id)
        for column in inspect(models.Session).column_attrs:
            assert token not in str(getattr(row, column.key))

    def test_each_start_gets_a_token_of_its_own(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        first = _start(starts, session, project)
        second = _start(starts, session, project)

        _run(starts, first)
        _run(starts, second)

        tokens = {_token(body) for body in fake.create_bodies}
        assert len(tokens) == 2
        assert {
            _read(session, first.id).token_hash,
            _read(session, second.id).token_hash,
        } == {token_hash(token) for token in tokens}

    def test_a_session_already_created_keeps_the_token_its_create_carried(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A run cut after the create and its record.
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        name = (
            container.controller_sessions()
            .create_headless_session(env_id, HeadlessCreateRequest())
            .name
        )
        run.controller_session = name
        session.flush()
        carried = run.token_hash

        _run(starts, run)

        assert fake.create_bodies == [{}]
        assert _read(session, run.id).token_hash == carried

    def test_a_resume_to_a_controller_session_that_stands_keeps_its_token(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        carried = stopped.token_hash
        creates = len(fake.create_bodies)

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert len(fake.create_bodies) == creates
        assert run.token_hash == carried == token_hash(_token(fake.create_bodies[0]))

    def test_a_resume_whose_controller_session_is_gone_gets_a_token_of_its_own(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        first = _token(fake.create_bodies[0])
        fake.restart(env_id)
        fake.set_status(env_id, "running")

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        body = fake.create_bodies[-1]
        assert body["resume"] == "conv-1"
        assert _token(body) != first
        assert run.token_hash == token_hash(_token(body))

    def test_a_fresh_resume_gets_a_token_of_its_own(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        first = _token(fake.create_bodies[0])

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        token = _token(fake.create_bodies[-1])
        assert token != first
        assert run.token_hash == token_hash(token)

    def test_with_no_server_configured_the_create_carries_neither(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        unhanded = _services(container, supervise)[0]
        run = _start(unhanded, session, project)

        _run(unhanded, run)

        assert fake.create_bodies == [{"cwd": CWD}]
        assert _read(session, run.id).state_code == SessionState.RUNNING


class TestRunTakes:
    """A free environment of Pilot's own taken before one is created, and
    renamed after the taking Project (§13.5; DB 240; refinement D1; V01, V10,
    V17, V18)."""

    def test_a_free_environment_of_its_repository_is_taken_renamed_and_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _free(session, fake)
        run = _start(starts, session, project)

        _run(starts, run)

        assert fake.created == []
        assert CREATE_ENVIRONMENT not in fake.calls
        assert _env(session, run.id) == FREE
        assert fake.environment(FREE).name == SLUG
        row = _row(session, FREE)
        assert (row.name, row.delete_due_at) == (SLUG, None)
        # Renamed, then reset, stopped as it is: a reset ends in a running pod,
        # and no start follows it; its `202` took the claim.
        assert _calls_on(fake, FREE)[:4] == [
            f"POST /environments/{FREE}/rename",
            f"POST /environments/{FREE}/stop",
            f"POST /environments/{FREE}/reset",
            f"GET /environments/{FREE}?wait=settled&waitMs=3600000",
        ]
        assert f"POST /environments/{FREE}/start" not in fake.calls
        assert fake.environment(FREE).resets == 1
        assert row.server_started_at is not None
        assert row.started_pod_at == fake.environment(FREE).pod_started_at is not None
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]
        (headless,) = fake.sessions(FREE)
        assert _sends(fake, FREE, headless.name) == 1

    def test_the_most_recently_freed_is_taken(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        now = datetime.now(UTC)
        _free(session, fake, "example-example-older", freed_at=now - timedelta(days=3))
        _free(session, fake, FREE, freed_at=now - timedelta(minutes=5))
        run = _start(starts, session, project)

        _run(starts, run)

        assert _env(session, run.id) == FREE
        assert _calls_on(fake, "example-example-older") == []

    def test_a_name_the_fleet_holds_is_suffixed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # An operator's environment holds the slug.
        fake.add_environment("operators-env", name=SLUG)
        _free(session, fake)
        run = _start(starts, session, project)

        _run(starts, run)

        assert fake.environment(FREE).name == "camp-2"
        assert _row(session, FREE).name == "camp-2"
        assert _server(session, run.id)[0] == (
            None,
            {"type": STARTING, "text": "Preparing camp-2…"},
        )

    def test_a_drafts_take_clears_the_name(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        person: User,
    ) -> None:
        # Freed since the delete timer's last tick: it still has a name.
        _free(session, fake, name="dune")
        draft = Project(created_by_user_id=person.id)
        session.add(draft)
        session.flush()
        run = _start(starts, session, draft)

        _run(starts, run)

        assert _env(session, run.id) == FREE
        assert fake.environment(FREE).name is None
        assert _row(session, FREE).name == FREE

    def test_a_stopped_work_items_environment_is_never_taken(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        # It may resume there (refinement D1): the next start creates another.
        first = _start(starts, session, project)
        _run(starts, first)
        bound = _env(session, first.id)
        starts.stop(session, first.id, person)
        clear_after_commit_callbacks()
        fake.set_status(bound, "stopped")
        _row(session, bound).last_state = "stopped"
        session.flush()
        calls = len(_calls_on(fake, bound))

        second = _start(starts, session, project)
        _run(starts, second)

        assert len(fake.created) == 2
        assert _env(session, second.id) == fake.created[1] != bound
        assert len(_calls_on(fake, bound)) == calls
        assert _read(session, first.id).environment_id == bound

    def test_an_environment_pilot_did_not_create_is_never_taken_renamed_or_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # An operator's of the repository, the store, and one a work item placed
        # by id before slice 020 ran in, its turn ended.
        others = ("env-operators", "env-store", "env-placed-by-id")
        for env_id in others:
            fake.add_environment(env_id, name=env_id.upper(), repo=REPO)
            session.add_all(
                environment_rows(
                    env_id,
                    env_id.upper(),
                    exempt=env_id == "env-store",
                    last_state="stopped",
                )
            )
        session.flush()
        session.add(
            models.Session(
                project_id=project.id,
                environment_id="env-placed-by-id",
                kind_code="work",
                cwd=CWD,
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.IDLE,
            )
        )
        session.flush()
        run = _start(starts, session, project)

        _run(starts, run)

        (created,) = fake.created
        assert _env(session, run.id) == created
        for env_id in others:
            assert _calls_on(fake, env_id) == []
            assert fake.environment(env_id).name == env_id.upper()

    def test_a_stop_while_it_is_renamed_leaves_it_free_under_the_timer(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _free(session, fake)
        work = _start_work(starts, session, project)
        client = container.controller_environments()
        rename = client.rename_environment

        def stopped_meanwhile(*args: Any) -> Any:
            renamed = rename(*args)
            starts.stop(session, work.id, person)
            session.flush()
            return renamed

        monkeypatch.setattr(client, "rename_environment", stopped_meanwhile)

        _run(starts, _read(session, work.id))
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.STOPPED, None)
        # Nothing of its start: the stop's record alone.
        assert _server(session, run.id) == [(1, {"type": STOPPED_UNSENT})]
        assert fake.sessions(FREE) == []
        # Nothing of it is reset, and it was claimed as it was taken, so the
        # timer stops it once its lease has gone.
        assert fake.environment(FREE).resets == 0
        send_leases(container)
        assert leased_as(session, FREE) == []
        row = _row(session, FREE)
        assert row.server_started_at is not None and row.stop_due_at is not None
        assert row.started_pod_at is None
        assert row.delete_due_at is None

    def test_a_rename_the_controller_does_not_answer_holds_the_start_until_it_does(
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
        rename = client.rename_environment

        def unanswered(*args: Any) -> Any:
            fake.outage()
            return rename(*args)

        monkeypatch.setattr(client, "rename_environment", unanswered)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.HELD, None)
        assert _server(session, run.id) == []
        row = _row(session, FREE)
        # Its lease has it, and no other start gets it: its deadline cleared, its
        # name not yet the slug.
        send_leases(container)
        assert leased_as(session, FREE) == [KEPT_RUNNING]
        assert (row.delete_due_at, row.name) == (None, FREE)
        assert controller_outage.holds

        monkeypatch.undo()
        fake.outage(on=False)
        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert fake.environment(FREE).name == SLUG
        assert fake.created == []
        # Its phase is the rename's, in the name the take gave it.
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]

    def test_a_rename_the_controller_refuses_fails_the_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # Its row a report behind: it is deleting.
        _free(session, fake)
        fake.set_status(FREE, "deleting")
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "409 conflict" in run.error
        assert run.environment_id is None

    def test_a_free_environment_is_taken_by_the_next_start_named_after_its_project(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        starts, _, pool, _ = _services(container, supervise)
        first = _start(starts, session, project)
        _run(starts, first)
        env_id = _env(session, first.id)
        # Its turn ended: done, the environment free.
        _read(session, first.id).state_code = SessionState.IDLE
        session.flush()

        send_leases(container)
        pool.run_delete_timer(session)

        assert fake.environment(env_id).name is None
        row = _row(session, env_id)
        assert row.name == env_id and row.delete_due_at is not None
        brought(session, container, env_id)
        chip = work_status(
            session,
            [first.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[first.id]
        assert chip.environment is not None and chip.environment.name == env_id

        # The shutdown timer stopped it, as the fleet reports.
        fake.set_status(env_id, "stopped")
        row.last_state = "stopped"
        session.flush()
        second = _start(starts, session, _project_named(session, person, "dune"))
        _run(starts, second)

        assert fake.created == [env_id]
        assert [each["envId"] for each in fake.managed()] == [env_id]
        assert _env(session, second.id) == env_id
        # The second fresh start runs in it reset; the first, which created it,
        # did not reset it.
        assert fake.environment(env_id).resets == 1
        assert fake.environment(env_id).name == "dune"
        row = _row(session, env_id)
        assert (row.name, row.delete_due_at) == ("dune", None)
        # The env chip shows the row as it stands.
        chip = work_status(
            session,
            [first.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[first.id]
        assert chip.environment is not None and chip.environment.name == "dune"
