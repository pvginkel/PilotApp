"""The store's update's retries of the jobs it stopped and the lift (design 5 D7; DB 281), the tick, and the wait for its sidecar's reconcile (design 5 D6). `TestLift`, `TestTimer` and `TestReconciled` call the loop's run, the tick and the sync's note on the test's session, as their callers do."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.models import Environment, Item, Project, StoreUpdate, User, Work
from app.models.reference import SessionState, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.environment_service import GONE
from app.services.environment_store import NO_STORE
from app.services.handing import sides
from app.services.job_service import retry_refusal
from app.services.session_start_held import RELEASE_KEY, START_JOB
from app.services.start_gate import queued
from app.services.store_updater import STORE_UPDATE_JOB, StoreUpdater
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.store_updater.support import (
    _asked,
    _brain,
    _jobs,
    _pilot_id,
    _project,
    _retry_of,
    _run,
    _session,
    _tells,
    _update,
)
from tests.support.debriefs import give_debrief
from tests.support.store_updates import hold, lift, stopped_job
from tests.support.supervisor import LogWaiter
from tests.support.working_on import Camp

pytestmark = pytest.mark.usefixtures("store")


def _tick(updater: StoreUpdater, container: ServiceContainer) -> None:
    """The timer's tick, as the supervisor runs it: in a transaction, whose
    after-commit callbacks run at its end."""
    with scoped_session(container) as db:
        updater.run_timer(db)


def _at_lift(db: DbSession, *, asked: bool = False) -> StoreUpdate:
    """An update at its lift: the store reset and its tree reconciled, or its
    lift asked."""
    update = hold(db)
    update.stopped_at = update.acted_at = datetime.now(UTC)
    if asked:
        update.lift_requested_at = datetime.now(UTC)
    else:
        update.reconciled_at = datetime.now(UTC)
    db.flush()
    return update


def _closed(
    db: DbSession, item_id: uuid.UUID
) -> tuple[datetime | None, str | None, uuid.UUID | None]:
    """When the Item was done, how and by whom."""
    item = db.get_one(Item, item_id, populate_existing=True)
    return (item.done_at, item.done_cause_code, item.done_by_user_id)


def _retry(db: DbSession, job: models.Session) -> models.Session:
    """The job a Retry placed for `job`."""
    retry_id = _retry_of(db, job)
    assert retry_id is not None
    return _session(db, retry_id)


def _retried(db: DbSession) -> set[uuid.UUID]:
    """The jobs a Retry placed a job for."""
    return set(db.scalars(select(Work.id).where(Work.retried_by_id.is_not(None))))


_PITCH = """# Where do we pitch?

```question id=Q1
```
"""


class TestLift:
    """Before `lifted_at`, each job the update stopped is retried once
    through a person's Retry (design 5 D7; DB 281)."""

    @pytest.mark.parametrize("asked", [False, True], ids=["reconciled", "lift asked"])
    def test_it_retries_each_job_it_stopped_in_the_order_made_held_behind_the_held_jobs(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        monkeypatch: pytest.MonkeyPatch,
        asked: bool,
    ) -> None:
        update = _at_lift(session, asked=asked)
        soup = _project(session, session.get_one(User, camp.created_by_user_id), "soup")
        first = stopped_job(container, session, camp, datetime.now(UTC))
        second = stopped_job(container, session, soup, datetime.now(UTC))
        third = stopped_job(container, session, camp, datetime.now(UTC))
        # A job of camp's placed under the hold, held at the gate.
        waiting = _brain(
            container, session, camp, "job", SessionState.HELD, briefed=False
        )
        loops = _asked(updater, monkeypatch)

        _run(updater)

        retries = [_retry(session, job) for job in (first, second, third)]
        assert [retry.state_code for retry in retries] == [SessionState.HELD] * 3
        # Each job retried closed at its retry, by Pilot (DB 278).
        assert [_closed(session, job.id) for job in (first, second, third)] == [
            (retry.created_at, "cancelled", _pilot_id(session)) for retry in retries
        ]
        assert retries[0].created_at < retries[1].created_at < retries[2].created_at
        seqs = [session.get_one(Item, retry.id).seq for retry in retries[::2]]
        assert session.get_one(Item, waiting.id).seq < seqs[0] < seqs[1]
        assert queued(session, [retries[0].id, retries[2].id]) == {
            retries[0].id,
            retries[2].id,
        }
        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None
        assert lifted.lifted_at > retries[2].created_at
        assert f"{START_JOB}:{RELEASE_KEY}" in loops

    def test_a_job_its_retry_refuses_is_logged_and_left_to_a_persons_retry(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        updater_log: LogWaiter,
    ) -> None:
        update = _at_lift(session)
        camp.archived = True
        left = stopped_job(container, session, camp, datetime.now(UTC))

        _run(updater)

        assert _retry_of(session, left) is None
        assert _update(session, update.id).lifted_at is not None
        assert updater_log.matching(
            rf"The store's update {update.id}: left {left.id} to a person's "
            "Retry: Cannot retry Setting up the project because its project is "
            "archived"
        )

    def test_a_retry_refused_after_its_writes_leaves_none_and_the_job_keeps_its_retry(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        engine_events: list[EngineEvent],
        updater_log: LogWaiter,
        store: Environment,
    ) -> None:
        update = _at_lift(session)
        left = stopped_job(container, session, camp, datetime.now(UTC))
        jobs = _jobs(session)
        # The start refuses once the Retry has placed its job and marked the
        # job it retries.
        store.last_state = GONE
        session.flush()
        clear_after_commit_callbacks()

        _run(updater)

        assert _retry_of(session, left) is None
        assert _closed(session, left.id) == (None, None, None)
        assert _jobs(session) == jobs
        assert not [
            event for event in engine_events if isinstance(event, TreeHashMoved)
        ]
        assert _update(session, update.id).lifted_at is not None
        assert updater_log.matching(
            rf"The store's update {update.id}: left {left.id} to a person's "
            f"Retry: Cannot retry Setting up the project because {NO_STORE}"
        )
        # The job keeps its Retry.
        assert (
            retry_refusal(
                session,
                session.get_one(Project, camp.id, populate_existing=True),
                _session(session, left.id),
                session.get_one(Work, left.id, populate_existing=True),
                session.get_one(Item, left.id, populate_existing=True),
            )
            is None
        )

    def test_a_job_its_retry_refuses_has_its_project_changed_at_the_lift(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        # Its pass's documents are the person's from the lift on: the badge,
        # the status and the phone hear of it then (DB 296).
        _at_lift(session)
        camp.archived = True
        stopped_job(container, session, camp, datetime.now(UTC))
        clear_after_commit_callbacks()

        _run(updater)

        assert ProjectChanged(camp.id) in engine_events

    def test_a_pass_its_retry_refuses_hands_its_documents_blocks_at_the_lift(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        person: User,
    ) -> None:
        update = _at_lift(session)
        record = Camp(container, session)
        writer = record.worker()
        pitch = record.registered(writer, _PITCH)
        record.ended(writer)
        left = record.job_after(writer, SessionState.STOPPED)
        left.stopped_at = left.turn_started_at = left.turn_ended_at = datetime.now(UTC)
        left.stopped_by_user_id = record.pilot().id
        left.turns = 1
        record.project.archived = True
        session.flush()
        asked = record.block(pitch, "Q1")
        assert asked.id in sides(session, record.project.id).pilots

        _run(updater)

        assert _retry_of(session, left) is None
        lifted_at = _update(session, update.id).lifted_at
        assert lifted_at is not None
        session.refresh(asked)
        assert asked.id not in sides(session, record.project.id).pilots
        assert asked.handed_at == lifted_at

    @pytest.mark.parametrize("refused", [True, False], ids=["refused", "retried"])
    def test_a_pass_its_retry_refuses_has_its_runs_debriefs_notice_placed_at_the_lift(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        person: User,
        store: Environment,
        refused: bool,
    ) -> None:
        """Left to a person's Retry, the pass is at its end, which places the
        notice without Pilot's lines; one the lift retried has it placed at
        the retry's end (F26.12; DB 609, 281)."""
        update = _at_lift(session)
        record = Camp(container, session)
        writer = record.worker()
        give_debrief(session, writer)
        record.ended(writer)
        left = record.job_after(writer, SessionState.STOPPED)
        left.stopped_at = left.turn_started_at = left.turn_ended_at = datetime.now(UTC)
        left.stopped_by_user_id = record.pilot().id
        left.turns = 1
        session.flush()
        if refused:
            # The start refuses the Retry's job: no store environment.
            store.last_state = GONE
            session.flush()
        clear_after_commit_callbacks()

        _run(updater)

        assert (_retry_of(session, left) is None) is refused
        assert _update(session, update.id).lifted_at is not None
        notices = session.scalars(
            select(Item).where(
                Item.project_id == record.project.id,
                Item.kind_code == "debrief_notice",
            )
        ).all()
        carrying = session.get_one(
            Work, writer.id, populate_existing=True
        ).debrief_notice_id
        if refused:
            [notice] = notices
            assert carrying == notice.id
            assert notice.seq == session.get_one(Item, left.id).seq + 1
        else:
            assert (notices, carrying) == ([], None)

    def test_a_stopped_turn_still_ending_holds_the_lift_to_a_later_run(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        update = _at_lift(session)
        first = stopped_job(container, session, camp, datetime.now(UTC))
        ending = stopped_job(container, session, camp, datetime.now(UTC))
        ending.turn_ended_at = None
        session.flush()

        _run(updater)

        assert _retry_of(session, first) is not None
        assert _retry_of(session, ending) is None
        assert _update(session, update.id).lifted_at is None

        _session(session, ending.id).turn_ended_at = datetime.now(UTC)
        session.flush()
        _run(updater)

        assert _retried(session) == {first.id, ending.id}
        assert _update(session, update.id).lifted_at is not None

    def test_it_retries_no_other_job(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        update = _at_lift(session)
        person = session.get_one(User, camp.created_by_user_id)
        before = stopped_job(
            container, session, camp, update.made_at - timedelta(minutes=1)
        )
        stopped_job(container, session, camp, datetime.now(UTC), by=person)
        done = stopped_job(container, session, camp, datetime.now(UTC))
        line = session.get_one(Item, done.id)
        line.done_at, line.done_cause_code = datetime.now(UTC), "turn_ended"
        retried = stopped_job(container, session, camp, datetime.now(UTC))
        session.get_one(Work, retried.id).retried_by_id = before.id
        _brain(container, session, camp, "job", SessionState.FAILED)
        chat = _brain(container, session, camp, "chat", SessionState.STOPPED)
        chat.stopped_at, chat.stopped_by_user_id = datetime.now(UTC), _pilot_id(session)
        session.flush()
        jobs = session.scalar(
            select(func.count())
            .select_from(models.Session)
            .where(models.Session.kind_code == "job")
        )

        _run(updater)

        assert _retried(session) == {retried.id}
        assert (
            session.scalar(
                select(func.count())
                .select_from(models.Session)
                .where(models.Session.kind_code == "job")
            )
            == jobs
        )
        assert _update(session, update.id).lifted_at is not None


class TestTimer:
    def test_it_tells_the_conditions_once_each_time_the_update_turns(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
    ) -> None:
        told = _tells(container)

        _tick(updater, container)
        assert told == []
        update = hold(session)
        # A tick rolled back tells nothing, and leaves it to the next.
        updater.run_timer(session)
        clear_after_commit_callbacks()
        assert told == []
        with scoped_session(container) as db:
            updater.run_timer(db)
            assert told == []
        assert told == [None]
        _tick(updater, container)
        assert told == [None]
        lift(session, update)
        _tick(updater, container)
        _tick(updater, container)
        assert told == [None, None]

    def test_it_asks_the_gate_again_once_each_time_the_update_turns(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The command that makes an update tells no one: the tick has the
        release read the gate for the held jobs and Chats, whose reason, and
        Hold, the update moved (DB 362)."""
        release = f"{START_JOB}:{RELEASE_KEY}"
        loops = _asked(updater, monkeypatch)

        _tick(updater, container)
        assert release not in loops
        update = hold(session)
        _tick(updater, container)
        assert loops.count(release) == 1
        _tick(updater, container)
        assert loops.count(release) == 1
        # Lifted elsewhere, by another process: the tick finds it gone.
        lift(session, update)
        _tick(updater, container)
        _tick(updater, container)
        assert loops.count(release) == 2

    def test_it_runs_the_sequence_while_an_update_stands_not_waiting_for_the_sync(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loops = _asked(updater, monkeypatch)

        updater.run_timer(session)
        assert loops == []
        update = hold(session)
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]
        update.stopped_at = update.acted_at = datetime.now(UTC)
        session.flush()
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]
        update.reconciled_at = datetime.now(UTC)
        session.flush()
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB, STORE_UPDATE_JOB]


class TestReconciled:
    """The sync's note of a manifest with an empty shadow (design 5 D6)."""

    def test_it_writes_reconciled_at_after_stopped_at_and_runs_the_sequence(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        update = hold(session)
        update.stopped_at = datetime.now(UTC)
        session.flush()
        loops = _asked(updater, monkeypatch)

        with scoped_session(updater._container) as db:
            updater.reconciled(db, fresh=True)

        reconciled = _update(session, update.id)
        assert reconciled.reconciled_at is not None
        assert reconciled.reconciled_at >= update.stopped_at
        assert loops == [STORE_UPDATE_JOB]

    def test_it_is_written_once(
        self, updater: StoreUpdater, session: DbSession
    ) -> None:
        update = hold(session)
        update.stopped_at = update.reconciled_at = datetime.now(UTC)
        session.flush()
        first = update.reconciled_at

        updater.reconciled(session, fresh=True)

        assert _update(session, update.id).reconciled_at == first

    @pytest.mark.parametrize(
        "standing",
        ["none", "not stopped", "lift asked", "lifted"],
    )
    def test_it_writes_nothing_without_a_stopped_update_and_no_lift_asked(
        self,
        updater: StoreUpdater,
        session: DbSession,
        standing: str,
    ) -> None:
        """Before `stopped_at` the manifest is the store's before its stop;
        after a lift asked no phase is written but `lifted_at` (DB 279)."""
        update = None if standing == "none" else hold(session)
        if update is not None:
            if standing != "not stopped":
                update.stopped_at = datetime.now(UTC)
            if standing == "lift asked":
                update.lift_requested_at = datetime.now(UTC)
            if standing == "lifted":
                lift(session, update)
            session.flush()

        updater.reconciled(session, fresh=True)
        clear_after_commit_callbacks()

        assert (
            session.scalar(
                select(StoreUpdate.id).where(StoreUpdate.reconciled_at.is_not(None))
            )
            is None
        )

    def test_a_manifest_that_kept_its_shadow_is_no_resets(
        self, updater: StoreUpdater, session: DbSession
    ) -> None:
        """A sidecar that kept its shadow is the store's before its stop."""
        update = hold(session)
        update.stopped_at = datetime.now(UTC)
        session.flush()

        updater.reconciled(session, fresh=False)
        clear_after_commit_callbacks()

        assert _update(session, update.id).reconciled_at is None

    @pytest.mark.parametrize("fresh", [True, False])
    def test_any_manifest_after_a_restarts_act_writes_it_and_runs_the_sequence(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
        fresh: bool,
    ) -> None:
        """The sidecar keeps its shadow across a restart (DB 279)."""
        update = hold(session, StoreUpdateAct.RESTART)
        update.acted_at = datetime.now(UTC)
        session.flush()
        loops = _asked(updater, monkeypatch)

        with scoped_session(updater._container) as db:
            updater.reconciled(db, fresh=fresh)

        reconciled = _update(session, update.id)
        assert reconciled.reconciled_at is not None
        assert reconciled.reconciled_at >= update.acted_at
        assert reconciled.stopped_at is None
        assert loops == [STORE_UPDATE_JOB]

    @pytest.mark.parametrize("fresh", [True, False])
    def test_a_manifest_before_a_restarts_act_writes_nothing(
        self, updater: StoreUpdater, session: DbSession, fresh: bool
    ) -> None:
        """The old pod's sidecar, or the new one's before `acted_at`."""
        update = hold(session, StoreUpdateAct.RESTART)

        updater.reconciled(session, fresh=fresh)
        clear_after_commit_callbacks()

        assert _update(session, update.id).reconciled_at is None
