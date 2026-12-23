"""The lookup of a Session's use by its Session Kind, every kind the record
has finding its use, and a use added beside the project's with no change to a
shared step (design 7 decisions 1, 5 and 7; F184.1, F184.3, F184.7)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select, true
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent
from app.models import Project, SessionKind, Turn
from app.models.reference import RecordKind, SessionState, Surface
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.conversation_use import ConversationUse
from app.services.job_use import JobUse
from app.services.project_chat_use import ProjectChatUse
from app.services.session_use import SessionUse, SessionUses, kind_surface
from app.services.standalone_chat_use import StandaloneChatUse
from app.services.start_gate import Held, WorkSlots, held_reason
from app.services.work_item_use import WorkItemUse
from tests.support.statements import sent
from tests.support.uses import PROBE_KIND, ProbeUse, probe_session, turn_end

USES: dict[str, type[SessionUse]] = {
    "chat": ProjectChatUse,
    "conversation": ConversationUse,
    "job": JobUse,
    "work": WorkItemUse,
}
"""The project's four uses, by their Session Kind."""


def _session(db: DbSession, project: Project, kind: str) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code=kind,
        cwd="/work/Example",
        token_hash="1" * 64,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


class TestSessionUses:
    def test_every_session_kind_the_record_has_finds_its_use(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        """The project's four uses, and Chat's for `standalone`, whose
        Sessions work no Project."""
        uses = container.session_uses()
        kinds = set(session.scalars(select(SessionKind.code)))

        assert kinds == {*USES, "standalone"}
        for kind in kinds:
            assert (
                type(uses.kind(kind)) is {**USES, "standalone": StandaloneChatUse}[kind]
            )
            assert uses.kind(kind).kind == kind
        assert {use.kind for use in uses} == kinds

    @pytest.mark.parametrize("kind", sorted(USES))
    def test_a_sessions_use_is_its_kinds(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        kind: str,
    ) -> None:
        uses = container.session_uses()

        assert uses.of(_session(session, project, kind)) is uses.kind(kind)

    def test_a_use_added_is_found_beside_the_projects(
        self,
        session: DbSession,
        container: ServiceContainer,
        probe_use: ProbeUse,
    ) -> None:
        uses = container.session_uses()

        assert uses.of(probe_session(session)) is probe_use
        assert uses.kind(PROBE_KIND) is probe_use
        assert {type(use) for use in uses} == {*USES.values(), ProbeUse}
        assert StandaloneChatUse not in {type(use) for use in uses}

    def test_an_unknown_kind_has_none(self, container: ServiceContainer) -> None:
        with pytest.raises(KeyError):
            SessionUses([WorkItemUse(container)]).kind("chat")


class TestLetThrough:
    def test_a_pause_lets_no_start_through_but_where_its_use_says(
        self, session: DbSession, probe_use: ProbeUse
    ) -> None:
        assert probe_use.let_through(session, probe_session(session)) is False


class TestWhatAUseLeavesOut:
    """A use that answers its kind, its gate, where it starts and its scope
    alone, as a use on no project does: no pause and no slot hold it, the
    pool places it nowhere, its release locks nothing first, it writes no
    brief, a move of it hands no Block, its failed start says its sentence
    and asks for nothing, and the report of its environment stopped reaches none of its Sessions
    between their turns (F184.7)."""

    def test_the_shared_steps_find_no_project_in_its_answers(
        self, session: DbSession, project: Project, probe_use: ProbeUse
    ) -> None:
        project.paused = True
        run = probe_session(session)
        slots = WorkSlots(work_max=0, project_max=0)

        probe_use.lock_release(session, run)
        probe_use.brief(session, run, datetime.now(UTC))

        assert probe_use.in_store(session, run) is True
        assert probe_use.paused(session, run) is False
        assert probe_use.filled(session, run, slots) is None
        assert probe_use.pool(session, run) is None
        assert probe_use.sides(session, run) is None
        assert probe_use.start_failed(session, run, "Failed", None) is None
        assert probe_use.start_reason("The sentence", "words") == "The sentence"
        assert probe_use.stop_reaches() is None
        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )

    def test_it_locks_no_row_ahead_and_tells_the_browsers_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        probe_use: ProbeUse,
        engine_events: list[EngineEvent],
    ) -> None:
        """A use on no project starts its lock order at its Session's row, and
        its acts raise no project's event (design 7 decision 2)."""
        run = probe_session(session)

        with scoped_session(container) as db, sent(db) as statements:
            probe_use.lock(db, run)
            probe_use.lock(db, run, exclusive=True)
            probe_use.lock_turn_end(db, run)
            probe_use.moved(db, run, state=True)
            probe_use.run_moved(db, run)
            probe_use.recorded(db, run, RecordKind.SEND, None)
            probe_use.send_failed(db, run)

        assert statements.texts == []
        assert engine_events == []

    def test_its_turns_end_asks_for_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        probe_use: ProbeUse,
        engine_events: list[EngineEvent],
    ) -> None:
        """A use on no project lets nothing go at its turn's end, leaves its
        Session as the relay wrote it, gets no server's Turn after it, owes
        nothing for a stop, and is carried on by the relay's "continue"
        (design 7 decision 3)."""
        run = probe_session(session)
        run.state_code = SessionState.IDLE
        end = turn_end(session, run, held=("Projects/camp-site/notes.md",))

        with scoped_session(container) as db, sent(db) as statements:
            let_go = probe_use.let_go(db, run)
            probe_use.ended(db, run, end)
            following = probe_use.next_turn(db, run, end)
            probe_use.stopped(db, run)
            probe_use.stopped_turn_ended(db, run)
            carried_on = probe_use.carry_on(db, run)

        assert (let_go, following, carried_on) == ((), None, None)
        assert statements.texts == []
        assert run.state_code == SessionState.IDLE
        assert engine_events == []

    def test_the_stores_acts_owe_it_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        probe_use: ProbeUse,
        engine_events: list[EngineEvent],
    ) -> None:
        """A use whose Sessions alone are in the store has nothing of its own
        that the store's stop closes or its switch binds, and the move of its
        Sessions tells the browsers nothing."""
        run = probe_session(session)

        with scoped_session(container) as db, sent(db) as statements:
            probe_use.store_stopped(db, true(), datetime.now(UTC))
            probe_use.follow_store(db, "example-store-1", "example-store-2")
            probe_use.switched(db, [run])

        assert statements.texts == []
        assert engine_events == []


class TestGate:
    """A use's gate is the reasons the gate reads for it, in the gate's own
    order (`held_reason`)."""

    def test_a_use_on_no_project_is_held_for_its_own_reasons_alone(
        self, session: DbSession, probe_use: ProbeUse
    ) -> None:
        run = probe_session(session)

        def held(unreachable: bool) -> Held | None:
            return held_reason(
                gate=probe_use.gate(session, run),
                halted=None,
                paused=True,
                let_through=False,
                updating=True,
                unreachable=unreachable,
                filled=3,
                queued=True,
                conversing=True,
            )

        assert (held(False), held(True)) == (
            None,
            Held(HeldReason.CONTROLLER_UNREACHABLE),
        )


class TestKindSurface:
    @pytest.mark.parametrize(
        ("kind", "surface"),
        [
            ("work", Surface.WORK),
            ("chat", Surface.STORE),
            ("conversation", Surface.STORE),
            ("job", Surface.STORE),
        ],
    )
    def test_it_is_its_session_kinds_column(
        self, session: DbSession, project: Project, kind: str, surface: Surface
    ) -> None:
        assert kind_surface(session, _session(session, project, kind)) is surface
