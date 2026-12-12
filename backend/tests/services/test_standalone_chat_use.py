"""The use of Chat's runs, Sessions of Session Kind `standalone` on no
project: what it answers the shared steps for a chat in an environment
(design 7 decisions 1, 2 and 5, §8; DB 229, 673, 679, 683; F179.4, F183.2)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent
from app.models import Environment, StandaloneChat, StandaloneChatRun, Turn
from app.models.reference import (
    CloseCause,
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    TurnCause,
    UserKind,
)
from app.schemas.timeline import HeldReason
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.environment_store import EnvironmentStore
from app.services.session_use import Scope
from app.services.standalone_chat_use import (
    STANDALONE_KIND,
    StandaloneChatUse,
    _TitleAsked,
    _Told,
)
from app.services.start_gate import WorkSlots
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.environments import store_environment
from tests.support.statements import sent
from tests.support.uses import turn_end

ENV = "example-camp-1a2b3c"


@pytest.fixture(autouse=True)
def _no_callbacks() -> None:
    clear_after_commit_callbacks()


def _run(
    db: DbSession,
    *,
    env_id: str = ENV,
    state: SessionState = SessionState.STARTING,
    conversation_id: str | None = None,
) -> models.Session:
    """A chat in the environment `env_id`, with its open run, the run's
    Session `state`."""
    if db.get(Environment, env_id) is None:
        db.add(Environment(id=env_id, name="Camp-1", exempt=False))
    now = datetime.now(UTC)
    chat = StandaloneChat(
        kind_code=StandaloneChatKind.ENVIRONMENT,
        environment_id=env_id,
        cwd="/work/Camp",
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        title="Why the badge renders twice",
        last_message_at=now,
    )
    db.add(chat)
    run = models.Session(
        kind_code=STANDALONE_KIND,
        environment_id=env_id,
        cwd="/work/Camp",
        conversation_id=conversation_id,
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id, session_kind_code=STANDALONE_KIND, standalone_chat_id=chat.id
        )
    )
    db.flush()
    return run


def _turn(
    db: DbSession, run: models.Session, *, ended: bool = True, error: str | None = None
) -> Turn:
    """A person's Turn of the run, ended at once unless not `ended`."""
    person = models.User(
        kind_code=UserKind.PERSON,
        subject=f"subject-{uuid.uuid4().hex}",
        handle="ada",
        name="Ada Example",
        avatar_slot=1,
    )
    db.add(person)
    db.flush()
    now = datetime.now(UTC)
    turn = Turn(
        session_id=run.id,
        seq=run.turns + 1,
        author_user_id=person.id,
        message="Why does the badge render twice?",
        words="Why does the badge render twice?",
        started_at=now,
        ended_at=now if ended else None,
        error=error,
        cause_code=TurnCause.PERSON,
    )
    db.add(turn)
    run.turns = turn.seq
    db.flush()
    return turn


def _closed_at(db: DbSession, run: models.Session) -> datetime | None:
    return db.get_one(StandaloneChatRun, run.id, populate_existing=True).closed_at


def _chat(db: DbSession, run: models.Session) -> StandaloneChat:
    chat_id = db.get_one(StandaloneChatRun, run.id).standalone_chat_id
    return db.get_one(StandaloneChat, chat_id, populate_existing=True)


def _use(container: ServiceContainer) -> StandaloneChatUse:
    use = container.session_uses().kind(STANDALONE_KIND)
    assert isinstance(use, StandaloneChatUse)
    return use


def _told() -> list[tuple[uuid.UUID, str]]:
    return [
        (callback.chat_id, callback.change)
        for callback in after_commit_module._callbacks.get()
        if isinstance(callback, _Told)
    ]


class TestTheLookup:
    def test_a_runs_use_is_chats(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session)

        assert container.session_uses().of(run) is _use(container)


class TestTheGate:
    """The controller holds a run's start, and the store's update too where
    its run is in the store (DB 229); nothing else does (F183.2)."""

    def test_outside_the_store_the_controller_alone(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        assert _use(container).gate(session, _run(session)) == frozenset(
            {HeldReason.CONTROLLER_UNREACHABLE}
        )

    @pytest.mark.parametrize("gone", [False, True])
    def test_in_the_store_the_store_update_too(
        self, container: ServiceContainer, session: DbSession, gone: bool
    ) -> None:
        """A store the record named and lost keeps its Sessions in the store."""
        store_environment(session, ENV, state="gone" if gone else "running")

        assert _use(container).gate(session, _run(session)) == frozenset(
            {HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE}
        )

    def test_in_the_store_the_setting_names(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        container.environment_store.override(providers.Object(EnvironmentStore(ENV)))
        try:
            gate = _use(container).gate(session, _run(session))
        finally:
            container.environment_store.reset_last_overriding()

        assert HeldReason.STORE_UPDATE in gate


class TestWhereItStarts:
    """In the environment its chat is bound to, by name, started for a
    person (DB 674, 683)."""

    def test_by_name_for_a_person_never_the_store_or_the_pools(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        use = _use(container)
        run = _run(session)

        assert use.in_store(session, run) is False
        assert use.takes_store() is None
        assert use.pool(session, run) is None
        assert use.for_person(session, run) is True

    def test_no_pause_slot_or_setup_holds_it_and_it_writes_no_brief(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        use = _use(container)
        run = _run(session)

        use.brief(session, run, datetime.now(UTC))

        assert use.paused(session, run) is False
        assert use.setup(session, run) is False
        assert use.filled(session, run, WorkSlots(work_max=0, project_max=0)) is None
        assert use.sides(session, run) is None
        assert run.turns == 0


class TestItsCreate:
    def test_it_is_unboxed_and_handed_no_surface(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        """F179.4; DB 679."""
        assert _use(container).scope(session, _run(session)) == Scope(None, None)


class TestItsLocks:
    """A send and a turn's end take its chat's row before its Session's
    (design 7 §8, point 3)."""

    def test_a_send_and_a_turns_end_lock_its_chats_row(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session)
        use = _use(container)

        with scoped_session(container) as db, sent(db) as statements:
            use.lock(db, run)
            use.lock_turn_end(db, run)

        locks = [text for text in statements.texts if "FOR NO KEY UPDATE" in text]
        assert len(locks) == 2
        assert all("FROM standalone_chats" in text for text in locks)


class TestWhatItTells:
    """Chat's own event, never a project's (F182.13)."""

    @pytest.mark.parametrize(
        "state", [SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED]
    )
    def test_a_move_out_of_its_turn_tells_its_turn_ended(
        self,
        container: ServiceContainer,
        session: DbSession,
        engine_events: list[EngineEvent],
        state: SessionState,
    ) -> None:
        run = _run(session, state=state)

        _use(container).moved(session, run, state=True)

        assert _told() == [(_chat(session, run).id, "turn_ended")]
        assert engine_events == []

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.STARTING, SessionState.RUNNING]
    )
    def test_a_move_within_its_turn_tells_nothing(
        self, container: ServiceContainer, session: DbSession, state: SessionState
    ) -> None:
        use = _use(container)
        run = _run(session, state=state)

        use.moved(session, run, state=True)
        use.moved(session, _run(session, state=SessionState.IDLE))
        use.run_moved(session, run)

        assert _told() == []

    def test_a_failed_send_tells_its_turn_ended(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session, state=SessionState.IDLE)

        _use(container).send_failed(session, run)

        assert _told() == [(_chat(session, run).id, "turn_ended")]

    def test_its_session_ended_at_a_close_tells_no_turn_ended(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        """The close tells it (`close`)."""
        run = _run(session, state=SessionState.ENDED)

        _use(container).moved(session, run, state=True)

        assert _told() == []


class TestAFailedStart:
    """A turn that cannot start ends as a failed Turn with its reason, and
    closes its run at that Turn's end (DB 675; F180.4)."""

    def test_its_turn_fails_with_the_reason_and_its_run_closes(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session, state=SessionState.FAILED)
        turn = _turn(session, run)
        run.error = "The environment's pod cannot start"
        session.flush()

        follows = _use(container).start_failed(session, run)

        assert follows is None
        assert turn.error == "The environment's pod cannot start"
        assert _closed_at(session, run) == turn.ended_at
        assert _told() == [(_chat(session, run).id, "closed")]

    def test_a_turn_whose_send_failed_keeps_its_own_error(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session, state=SessionState.FAILED)
        turn = _turn(session, run, error="the controller refused the message")
        run.error = "the controller refused the message"
        session.flush()

        _use(container).start_failed(session, run)

        assert turn.error == "the controller refused the message"


class TestItsClose:
    """The close timer closes an open run, its close's record keeping the
    cause (DB 675; decision 93.9; F180.2)."""

    def test_the_timer_takes_its_open_runs_alone(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        open_run = _run(session, state=SessionState.IDLE)
        closed_run = _run(session, state=SessionState.IDLE)
        session.get_one(StandaloneChatRun, closed_run.id).closed_at = datetime.now(UTC)
        session.flush()

        taken = session.scalars(
            select(models.Session.id).where(_use(container).timed_close())
        ).all()

        assert taken == [open_run.id]

    def test_its_close_closes_its_run_alone_and_tells_it(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session, state=SessionState.ENDED, conversation_id="thread-1")
        chat = _chat(session, run)
        chat.conversation_id = "thread-1"
        session.flush()
        at = datetime.now(UTC) - timedelta(seconds=5)

        _use(container).close(session, run, CloseCause.TIMEOUT, at)

        assert _closed_at(session, run) == at
        assert _chat(session, run).conversation_id == "thread-1"
        assert _told() == [(chat.id, "closed")]

    def test_its_cause_is_its_close_records_once_its_run_is_closed(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        use = _use(container)
        run = _run(session, state=SessionState.ENDED)
        records = container.session_record_service()
        records.append(
            run.id, RecordKind.SERVER, payload={"type": CLOSED, "cause": "timeout"}
        )

        assert use.closed(session, run) is None

        session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
        session.flush()

        assert use.closed(session, run) is CloseCause.TIMEOUT

    def test_a_run_closed_with_no_close_record_has_no_cause(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        """A failed start and a Stop before the run came up end in their
        Turn (DB decision 93.9)."""
        run = _run(session, state=SessionState.FAILED)
        session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
        session.flush()

        assert _use(container).closed(session, run) is None


class TestItsTurnsEnd:
    """The first of a chat's runs to come up gives it its conversation, once
    (DB 673); nothing else follows a turn."""

    @pytest.mark.parametrize("stopped", [False, True])
    def test_its_run_that_came_up_gives_the_chat_its_conversation(
        self, container: ServiceContainer, session: DbSession, stopped: bool
    ) -> None:
        use = _use(container)
        run = _run(session, state=SessionState.IDLE, conversation_id="thread-1")

        if stopped:
            use.stopped_turn_ended(session, run)
        else:
            use.ended(session, run, turn_end(session, run))

        assert _chat(session, run).conversation_id == "thread-1"

    def test_a_chat_with_one_keeps_it(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session, state=SessionState.IDLE, conversation_id="thread-2")
        _chat(session, run).conversation_id = "thread-1"
        session.flush()

        _use(container).ended(session, run, turn_end(session, run))

        assert _chat(session, run).conversation_id == "thread-1"

    def test_a_run_that_never_came_up_gives_none(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        run = _run(session, state=SessionState.STOPPED)

        _use(container).stopped_turn_ended(session, run)

        assert _chat(session, run).conversation_id is None

    @pytest.mark.parametrize("stopped", [False, True])
    def test_its_end_asks_for_its_title_once_it_commits(
        self, container: ServiceContainer, session: DbSession, stopped: bool
    ) -> None:
        """No read holds a turn's end on the controller (DB 681)."""
        use = _use(container)
        run = _run(session, state=SessionState.IDLE, conversation_id="thread-1")

        if stopped:
            use.stopped_turn_ended(session, run)
        else:
            use.ended(session, run, turn_end(session, run))

        assert [
            callback.chat_id
            for callback in after_commit_module._callbacks.get()
            if isinstance(callback, _TitleAsked)
        ] == [_chat(session, run).id]

    def test_no_follow_up_no_nudge_and_the_relays_continue(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        use = _use(container)
        run = _run(session, state=SessionState.IDLE, conversation_id="thread-1")
        end = turn_end(session, run, error=True)

        use.ended(session, run, end)

        assert (use.let_go(session, run), use.next_turn(session, run, end)) == (
            (),
            None,
        )
        assert use.carry_on(session, run) is None
        assert (run.state_code, run.nudge_owed_at) == (SessionState.IDLE, None)
