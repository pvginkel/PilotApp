"""A Block's `handed_at` at the moves of the work item whose run holds it (DB
decision 79). A work item's or a job's row in `timeline.json` names its
environment, its controller session and its Session's state (F74.1), each
write that moves one moving the timeline's hash once it commits."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.bus import EngineEvent, TreeHashMoved, _Delivery
from app.engine.paths import TIMELINE, tree_path
from app.models import (
    Block,
    ClaimAssignment,
    Document,
    Project,
    Turn,
    User,
)
from app.models.reference import SessionState, TurnCause, WorkTrigger
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CWD,
    FREE,
    REPO,
    _assert_failed,
    _brought_up,
    _env,
    _free,
    _read,
    _Recording,
    _row,
    _run,
    _start,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    STORE_REPO,
    _failed_before_its_first_line,
    _handed_at,
    _jobs_after,
    _named,
    _nudge,
    _pilot_id,
    _running,
    _stopped_item,
    _store,
    _store_tree,
    _turn_ends,
)
from tests.support.environments import environment_rows
from tests.support.fake_controller import raw_turn
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID

pytestmark = pytest.mark.usefixtures("store")


CUT_OVER_TEXT = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""


def _claim_of(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> Block:
    """A claimed action of a document another run registered, read at that
    run's end with no pass after it, that the work item `run` is named for:
    while `run` is in flight, its run holds the Block."""
    db.add_all(environment_rows("writer-env", "Writer-1"))
    db.flush()
    writer = models.Session(
        project_id=project.id,
        environment_id="writer-env",
        kind_code="work",
        conversation_id="conv-writer",
        cwd=CWD,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(writer)
    db.flush()
    records = container.record_service()
    records.place_work(project, writer, "Writing the cut-over", repo=REPO)
    records.work_done(writer.id, datetime.now(UTC))
    documents = container.document_service()
    item = documents.register(project, writer, "/work/Example/docs/cut-over.md").item
    documents.publish_read(db.get_one(Document, item.id), CUT_OVER_TEXT, writer.id)
    block = db.scalars(select(Block).where(Block.document_id == item.id)).one()
    db.add(ClaimAssignment(work_id=run.id, block_id=block.id))
    db.flush()
    clear_after_commit_callbacks()
    return block


class TestHandedAt:
    """A Block's `handed_at` at the moves of the work item whose run holds it
    (DB decision 79): written when the move leaves the Block to a person,
    none again once the run holds it."""

    def test_a_stop_hands_the_block_its_run_held_at_the_stop(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        block = _claim_of(session, container, project, run)
        assert _handed_at(session, block) is None

        stopped = starts.stop(session, run.id, person)

        assert stopped.stopped_at is not None
        assert _handed_at(session, block) == stopped.stopped_at

    def test_a_resume_takes_the_block_back_and_its_next_stop_hands_it_later(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)
        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        _turn_ends(starts, fake, run, "interrupted")
        first = _handed_at(session, block)
        assert first == _read(session, run.id).stopped_at

        starts.resume(session, run.id)

        assert _handed_at(session, block) is None
        again = starts.stop(session, run.id, person)
        assert again.stopped_at is not None and again.stopped_at > first
        assert _handed_at(session, block) == again.stopped_at

    def test_pilots_close_of_a_running_work_item_hands_it_at_the_close(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        block = _claim_of(session, container, project, run)

        closed = starts.close(
            session,
            run.id,
            session.get_one(User, _pilot_id(session)),
            reason="Replaced by another work item.",
        )

        assert closed.stopped_at is not None
        assert _handed_at(session, block) == closed.stopped_at

    def test_a_turn_that_ends_in_error_hands_it_at_the_turns_end(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)

        _turn_ends(starts, fake, run, "error")

        assert _read(session, run.id).state_code == SessionState.FAILED
        ended = _turns(session, run.id)[-1].ended_at
        assert ended is not None
        assert _handed_at(session, block) == ended

    def test_a_turn_that_ends_well_leaves_it_pilots_for_the_job_after_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """The run is done with the Block only once the job after its turn
        has ended."""
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)

        _turn_ends(starts, fake, run, "success")

        assert _jobs_after(session, run.id) != []
        assert _handed_at(session, block) is None

    def test_a_start_that_fails_hands_it_at_the_failure(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        fake.capped()
        run = _start(starts, session, project)
        block = _claim_of(session, container, project, run)

        _run(starts, run)

        _assert_failed(session, run.id)
        ended = _turns(session, run.id)[-1].ended_at
        assert ended is not None
        assert _handed_at(session, block) == ended

    def test_the_walls_settle_of_a_wall_a_reading_decided_missed_hands_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)
        _usage(session, week=0.5, five_hour=0.1)
        assert run.environment_id is not None and run.controller_session is not None
        fake.play(run.environment_id, run.controller_session, raw_turn("turn_wall"))
        _turn_ends(starts, fake, run, "error")
        clear_after_commit_callbacks()
        # Owed its nudge at the wall, the work item is still in flight.
        assert _read(session, run.id).nudge_owed_at is not None
        assert _handed_at(session, block) is None
        _usage(session, week=0.51, five_hour=0.1)
        before = datetime.now(UTC)

        _nudge(starts)

        assert _read(session, run.id).nudge_owed_at is None
        handed = _handed_at(session, block)
        assert handed is not None and before <= handed <= datetime.now(UTC)


def _timeline(
    container: ServiceContainer, project: Project
) -> tuple[str, dict[uuid.UUID, dict[str, Any]]]:
    """The project's `timeline.json` as the record has it: its hash, and its
    rows by their ids."""
    rendering = container.view_service().timeline(project)
    rows = json.loads(rendering.text)["items"]
    return rendering.hash, {uuid.UUID(row["id"]): row for row in rows}


def _ran_in(rows: dict[uuid.UUID, dict[str, Any]], run_id: uuid.UUID) -> Any:
    """The environment and the controller session the run's row names."""
    return (rows[run_id]["environment"], rows[run_id]["session"])


def _timeline_moves(events: list[EngineEvent], project: Project) -> list[str]:
    """The hashes of the project's `timeline.json` the bus told of, in order."""
    path = tree_path(project, TIMELINE)
    return [
        event.hash
        for event in events
        if isinstance(event, TreeHashMoved) and event.path == path
    ]


def _owed_timeline_moves(project: Project) -> list[str]:
    """The hashes of the project's `timeline.json` the bus tells of once the
    transaction commits."""
    return _timeline_moves(
        [
            callback.event
            for callback in after_commit_module._callbacks.get()
            if isinstance(callback, _Delivery)
        ],
        project,
    )


def _created(
    starts: SessionStartService,
    container: ServiceContainer,
    db: DbSession,
    run: models.Session,
) -> models.Session:
    """The start loop's run told to stop once the controller has created the
    Session's headless session: the controller session recorded, the Session
    still `starting`, its Turn not sent."""
    client = container.controller_sessions()
    create = client.create_headless_session
    handle = LoopHandle(f"start:{run.id}")

    def stopped_once_created(*args: Any) -> Any:
        created = create(*args)
        handle._request_stop()
        return created

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(client, "create_headless_session", stopped_once_created)
        starts.run(run.id, handle)
    run = _read(db, run.id)
    assert run.state_code == SessionState.STARTING
    assert run.controller_session is not None
    return run


class TestTheTimelineFollowsTheRun:
    """A work item's or a job's row in `timeline.json` names its environment,
    its controller session and its Session's state (F74.1): each write that
    gives its run one, or clears or replaces one, or moves its state, moves
    the timeline's hash once it commits, the last hash told the file's as
    committed. A transaction that moves the state as well tells a hash for
    each move, in its order."""

    def test_the_environment_its_start_creates_and_its_session_each_move_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _brought_up(starts, session, project)

        brought, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (run.environment_id, None)
        assert _timeline_moves(engine_events, project) == [brought]
        heard = len(engine_events)

        run = _created(starts, container, session, run)

        created, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (run.environment_id, run.controller_session)
        assert _timeline_moves(engine_events[heard:], project) == [created]
        heard = len(engine_events)

        _run(starts, run)

        started, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "running"
        assert _timeline_moves(engine_events[heard:], project) == [started]

    def test_a_free_environment_its_start_takes_moves_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        _free(session, fake)

        run = _brought_up(starts, session, project)

        taken, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (FREE, None)
        assert _timeline_moves(engine_events, project) == [taken]

    def test_the_store_a_job_takes_and_its_session_each_move_it(
        self,
        container: ServiceContainer,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        _store(fake)
        _store_tree(fake)
        now = datetime.now(UTC)
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd=STORE_REPO,
            model="opus",
            reasoning_effort="xhigh",
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.HELD,
            turns=1,
            turn_started_at=now,
        )
        session.add(job)
        session.flush()
        session.add(
            Turn(
                session_id=job.id,
                seq=1,
                message=BRIEF,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        container.record_service().place_work(
            project, job, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        boxing.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()
        cut = LoopHandle(f"start:{job.id}")
        cut._request_stop()

        boxing.run(job.id, cut)

        stored, rows = _timeline(container, project)
        assert _ran_in(rows, job.id) == (STORE_ENVIRONMENT_ID, None)
        assert _timeline_moves(engine_events, project) == [stored]
        heard = len(engine_events)

        job = _created(boxing, container, session, job)

        created, rows = _timeline(container, project)
        assert _ran_in(rows, job.id) == (STORE_ENVIRONMENT_ID, job.controller_session)
        assert _timeline_moves(engine_events[heard:], project) == [created]
        heard = len(engine_events)

        _run(boxing, job)

        started, rows = _timeline(container, project)
        assert rows[job.id]["state"] == "running"
        assert _timeline_moves(engine_events[heard:], project) == [started]

    @pytest.mark.parametrize("leaving", [False, True])
    def test_a_fresh_resume_moves_it_with_its_write(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        leaving: bool,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        if leaving:
            fake.remove_environment(env_id)
            _row(session, env_id).last_state = "gone"
            session.flush()
        clear_after_commit_callbacks()

        starts.resume(session, failed.id)

        resumed, rows = _timeline(container, project)
        assert _ran_in(rows, failed.id) == (None if leaving else env_id, None)
        assert _owed_timeline_moves(project)[-1:] == [resumed]

    def test_a_gone_session_its_resume_gives_up_and_the_new_one_each_move_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        fake.restart(env_id)
        fake.set_status(env_id, "running")
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        heard = len(engine_events)
        cut = LoopHandle(f"start:{run.id}")
        cut._request_stop()

        starts.run(run.id, cut)

        lost, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (env_id, None)
        assert _timeline_moves(engine_events[heard:], project) == [lost]
        heard = len(engine_events)

        run = _created(starts, container, session, run)

        created, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (env_id, run.controller_session)
        assert _timeline_moves(engine_events[heard:], project) == [created]
        heard = len(engine_events)

        _run(starts, run)

        resumed, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "running"
        assert _timeline_moves(engine_events[heard:], project) == [resumed]

    def test_a_stop_moves_it_with_the_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        _, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "running"

        starts.stop(session, run.id, person)

        stopped, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "stopped"
        assert _owed_timeline_moves(project)[-1:] == [stopped]

    def test_a_turn_ended_in_error_moves_it_with_the_state_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """The relay's write: the Session `failed`, its work item still open,
        so nothing else of the row moves."""
        run = _running(starts, session, project)
        _named(fake, run)
        heard = len(engine_events)

        _turn_ends(starts, fake, run, "error")

        failed, rows = _timeline(container, project)
        assert (rows[run.id]["state"], rows[run.id]["done"]) == ("failed", None)
        assert _timeline_moves(engine_events[heard:], project)[-1:] == [failed]
