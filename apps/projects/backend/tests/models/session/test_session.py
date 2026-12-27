"""Session, Turn, Hold and Token Count: what a row must hold."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Document,
    Environment,
    Hold,
    Item,
    Project,
    Session,
    TokenCount,
    Turn,
    User,
)
from app.models.reference import HoldKind, SessionState, TurnCause
from tests.models.session.support import SENT_AT, _block, _session, _turn
from tests.support.database import violated_constraint

TURN_KINDS = ("input", "cache_write", "cache_read", "output")


"""The Token Kinds a Turn is counted in."""


class TestSession:
    def test_a_session_is_written(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        run = _session(project, environment)
        session.add(run)
        session.flush()
        session.refresh(run)

        assert run.turns == 0
        assert run.created_at is not None
        assert run.current_line is None

    def test_a_start_the_gate_holds_is_held(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        run = _session(project, environment, state_code=SessionState.HELD)
        session.add(run)
        session.flush()
        session.expire(run)

        assert run.state_code == SessionState.HELD

    def test_a_held_start_has_no_environment_yet(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        run = _session(
            project, environment, environment_id=None, state_code=SessionState.HELD
        )
        session.add(run)
        session.flush()
        session.expire(run)

        assert run.environment_id is None

    def test_its_kind_is_a_session_kind(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        session.add(_session(project, environment, kind_code="other"))

        assert violated_constraint(session) == "sessions_kind_code_fkey"

    def test_a_standalone_chat_run_works_no_project(
        self, session: DbSession, environment: Environment
    ) -> None:
        """DB 593, 667: a `standalone` Session is a Standalone Chat Run's."""
        run = Session(
            environment_id=environment.id,
            kind_code="standalone",
            cwd="/work/Downloads",
            token_hash="0" * 64,
            state_code=SessionState.STARTING,
        )
        session.add(run)
        session.flush()
        session.expire(run)

        assert (run.project_id, run.kind_code) == (None, "standalone")

    def test_a_standalone_chat_run_names_no_project(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        session.add(_session(project, environment, kind_code="standalone"))

        assert violated_constraint(session) == "ck_sessions_project"

    @pytest.mark.parametrize("kind", ["chat", "work", "job", "conversation"])
    def test_every_other_session_works_a_project(
        self, session: DbSession, project: Project, environment: Environment, kind: str
    ) -> None:
        """DB 593: no Session but a Standalone Chat Run works none."""
        session.add(_session(project, environment, kind_code=kind, project_id=None))

        assert violated_constraint(session) == "ck_sessions_project"

    def test_a_token_names_one_session(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        session.add_all([_session(project, environment) for _ in range(2)])

        assert violated_constraint(session) == "uq_sessions_token_hash"

    def test_the_current_line_is_one_jsonb_value(
        self, session: DbSession, project_session: Session
    ) -> None:
        line = {
            "state": "working",
            "since": "2026-10-19T09:31:00Z",
            "step": {"tool": "Read", "input": {"file_path": "client.py"}},
        }
        project_session.current_line = line
        session.flush()
        session.expire(project_session)

        assert project_session.current_line == line

    def test_no_current_line_is_sql_null(
        self, session: DbSession, project_session: Session
    ) -> None:
        """Null between turns is the column's NULL, not a JSON `null`."""
        project_session.current_line = {"state": "thinking"}
        session.flush()
        project_session.current_line = None
        session.flush()

        assert session.scalar(
            text("SELECT current_line IS NULL FROM sessions WHERE id = :id"),
            {"id": project_session.id},
        )


class TestTurn:
    def test_a_persons_turn_is_written(
        self,
        session: DbSession,
        project_session: Session,
        person: User,
        item: Item,
    ) -> None:
        message = (
            f'<quoted_item id="{item.id}">Which colour for the badge?'
            f'</quoted_item id="{item.id}"> Blue, please.'
        )
        sent = _turn(
            project_session,
            author_user_id=person.id,
            message=message,
            words=message,
            quote_item_id=item.id,
        )
        session.add(sent)
        session.flush()

        assert sent.id is not None
        assert sent.ended_at is None
        assert sent.error is None

    def test_a_persons_words_are_kept_beside_what_was_sent(
        self, session: DbSession, project_session: Session, person: User
    ) -> None:
        """A chat's first Turn sends its brief before the words (DB 251)."""
        words = "Blue, please."
        sent = _turn(
            project_session,
            author_user_id=person.id,
            message=f"The chat's brief.\n\n{words}",
            words=words,
        )
        session.add(sent)
        session.flush()
        session.expire(sent)

        assert (sent.message, sent.words) == (f"The chat's brief.\n\n{words}", words)

    @pytest.mark.parametrize(
        ("authored", "words"),
        [
            pytest.param(True, None, id="a-persons-without-words"),
            pytest.param(False, "Blue, please.", id="the-servers-with-words"),
        ],
    )
    def test_a_turn_has_words_exactly_when_a_person_wrote_it(
        self,
        session: DbSession,
        project_session: Session,
        person: User,
        authored: bool,
        words: str | None,
    ) -> None:
        session.add(
            _turn(
                project_session,
                author_user_id=person.id if authored else None,
                words=words,
            )
        )

        assert violated_constraint(session) == "ck_turns_words"

    def test_the_servers_own_turn_quotes_nothing(
        self, session: DbSession, project_session: Session, item: Item
    ) -> None:
        """A quote is read from a person's words (DB 159, 251)."""
        session.add(_turn(project_session, quote_item_id=item.id))

        assert violated_constraint(session) == "ck_turns_words"

    @pytest.mark.parametrize(
        "cause", [cause for cause in TurnCause if cause is not TurnCause.PERSON]
    )
    def test_the_servers_own_turn_keeps_its_cause(
        self, session: DbSession, project_session: Session, cause: TurnCause
    ) -> None:
        sent = _turn(project_session, cause_code=cause)
        session.add(sent)
        session.flush()
        session.expire(sent)

        assert sent.cause_code is cause

    def test_a_persons_turn_keeps_its_cause(
        self, session: DbSession, project_session: Session, person: User
    ) -> None:
        sent = _turn(project_session, author_user_id=person.id, words="Blue, please.")
        session.add(sent)
        session.flush()
        session.expire(sent)

        assert sent.cause_code is TurnCause.PERSON

    def test_a_turn_without_a_cause_is_refused(
        self, session: DbSession, project_session: Session
    ) -> None:
        """Every Turn is classified by one Turn Cause (DB 352)."""
        session.add(_turn(project_session, cause_code=None))

        with pytest.raises(IntegrityError) as raised:
            session.flush()
        assert raised.value.orig.diag.column_name == "cause_code"

    def test_a_cause_outside_the_closed_list_is_refused(
        self, session: DbSession, project_session: Session
    ) -> None:
        with pytest.raises(DataError, match="turn_cause"):
            session.execute(
                text(
                    "INSERT INTO turns (session_id, seq, message, started_at,"
                    " cause_code) VALUES (:session, 1, 'Go.', now(), 'paused')"
                ),
                {"session": project_session.id},
            )

    @pytest.mark.parametrize(
        ("authored", "cause"),
        [
            pytest.param(True, TurnCause.BRIEF, id="a-persons-as-the-servers"),
            pytest.param(False, TurnCause.PERSON, id="the-servers-as-a-persons"),
        ],
    )
    def test_a_turn_is_a_persons_exactly_when_it_has_an_author(
        self,
        session: DbSession,
        project_session: Session,
        person: User,
        authored: bool,
        cause: TurnCause,
    ) -> None:
        session.add(
            _turn(
                project_session,
                author_user_id=person.id if authored else None,
                words="Blue, please." if authored else None,
                cause_code=cause,
            )
        )

        assert violated_constraint(session) == "ck_turns_cause"

    def test_a_seq_is_one_turn_of_its_session(
        self, session: DbSession, project_session: Session, turn: Turn
    ) -> None:
        session.add(_turn(project_session))

        assert violated_constraint(session) == "turns_session_id_seq_key"

    def test_seq_counts_from_one(
        self, session: DbSession, project_session: Session
    ) -> None:
        session.add(_turn(project_session, seq=0))

        assert violated_constraint(session) == "ck_turns_seq"

    def test_it_quotes_an_item_or_a_block_never_both(
        self,
        session: DbSession,
        project_session: Session,
        person: User,
        item: Item,
        draft_document: Document,
    ) -> None:
        block = _block(draft_document)
        session.add(block)
        session.flush()
        session.add(
            _turn(
                project_session,
                author_user_id=person.id,
                words="Fix the client for v4.",
                quote_item_id=item.id,
                quote_block_id=block.id,
            )
        )

        assert violated_constraint(session) == "ck_turns_quote"

    def test_a_removed_draft_block_leaves_the_turn_quoting_none(
        self,
        session: DbSession,
        project_session: Session,
        person: User,
        draft_document: Document,
    ) -> None:
        block = _block(draft_document)
        session.add(block)
        session.flush()
        quoting = _turn(
            project_session,
            author_user_id=person.id,
            words="Fix the client for v4.",
            quote_block_id=block.id,
        )
        session.add(quoting)
        session.flush()

        session.delete(block)
        session.flush()
        session.expire(quoting)

        assert quoting.quote_block_id is None
        assert quoting.words == "Fix the client for v4."

    def test_a_turn_has_no_cost_until_its_result_line_gives_one(
        self, session: DbSession, turn: Turn
    ) -> None:
        assert turn.cost is None

    def test_its_cost_keeps_the_figure_the_line_gives_exactly(
        self, session: DbSession, turn: Turn
    ) -> None:
        turn.cost = Decimal("0.0023345450000000004")
        session.flush()
        session.expire(turn)

        assert turn.cost == Decimal("0.0023345450000000004")


class TestHold:
    """DB Usage, Hold; assertions 360 to 362 and 559."""

    def test_a_hold_keeps_its_session_its_kind_and_its_period(
        self, session: DbSession, project_session: Session
    ) -> None:
        ended = SENT_AT + timedelta(seconds=39)
        session.add_all(
            [
                Hold(
                    session_id=project_session.id,
                    kind_code=HoldKind.SLOT,
                    started_at=SENT_AT,
                    ended_at=ended,
                ),
                Hold(
                    session_id=project_session.id,
                    kind_code=HoldKind.PAUSE,
                    started_at=ended,
                ),
            ]
        )
        session.flush()
        session.expire_all()

        assert session.execute(
            select(Hold.kind_code, Hold.started_at, Hold.ended_at)
            .where(Hold.session_id == project_session.id)
            .order_by(Hold.id)
        ).all() == [(HoldKind.SLOT, SENT_AT, ended), (HoldKind.PAUSE, ended, None)]

    def test_every_kind_is_stored(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        for kind in HoldKind:
            run = _session(project, environment, token_hash=uuid.uuid4().hex)
            session.add(run)
            session.flush()
            session.add(Hold(session_id=run.id, kind_code=kind, started_at=SENT_AT))
        session.flush()

        assert set(session.scalars(select(Hold.kind_code))) == set(HoldKind)

    def test_a_session_has_at_most_one_open_hold(
        self, session: DbSession, project_session: Session
    ) -> None:
        session.add_all(
            Hold(session_id=project_session.id, kind_code=kind, started_at=SENT_AT)
            for kind in (HoldKind.SLOT, HoldKind.PAUSE)
        )

        assert violated_constraint(session) == "uq_holds_open_session_id"

    def test_a_hold_never_ends_before_it_started(
        self, session: DbSession, project_session: Session
    ) -> None:
        session.add(
            Hold(
                session_id=project_session.id,
                kind_code=HoldKind.OUTAGE,
                started_at=SENT_AT,
                ended_at=SENT_AT - timedelta(microseconds=1),
            )
        )

        assert violated_constraint(session) == "ck_holds_period"

    def test_a_hold_may_end_the_moment_it_started(
        self, session: DbSession, project_session: Session
    ) -> None:
        session.add(
            Hold(
                session_id=project_session.id,
                kind_code=HoldKind.OUTAGE,
                started_at=SENT_AT,
                ended_at=SENT_AT,
            )
        )

        session.flush()

    def test_a_hold_keeps_a_session_waiting(self, session: DbSession) -> None:
        session.add(
            Hold(session_id=uuid.uuid4(), kind_code=HoldKind.QUEUE, started_at=SENT_AT)
        )

        assert violated_constraint(session) == "holds_session_id_fkey"

    def test_a_kind_outside_the_list_is_refused(
        self, session: DbSession, project_session: Session
    ) -> None:
        with pytest.raises(DataError):
            session.execute(
                text(
                    "INSERT INTO holds (session_id, kind_code, started_at)"
                    " VALUES (:id, 'paused', now())"
                ),
                {"id": project_session.id},
            )


class TestTokenCount:
    def test_a_turn_is_counted_per_kind(self, session: DbSession, turn: Turn) -> None:
        session.add_all(
            TokenCount(turn_id=turn.id, token_kind_code=kind, tokens=tokens)
            for kind, tokens in zip(TURN_KINDS, (6, 31_400, 0, 820), strict=True)
        )
        session.flush()

        counts = session.execute(
            select(TokenCount.token_kind_code, TokenCount.tokens).where(
                TokenCount.turn_id == turn.id
            )
        ).all()
        assert dict(counts) == {
            "input": 6,
            "cache_write": 31_400,
            "cache_read": 0,
            "output": 820,
        }

    def test_a_count_passes_what_an_int_holds(
        self, session: DbSession, turn: Turn
    ) -> None:
        count = TokenCount(turn_id=turn.id, token_kind_code="cache_read", tokens=2**40)
        session.add(count)
        session.flush()
        session.expire(count)

        assert count.tokens == 2**40

    def test_a_turn_has_at_most_one_count_per_kind(
        self, session: DbSession, turn: Turn
    ) -> None:
        session.add_all(
            TokenCount(turn_id=turn.id, token_kind_code="output", tokens=tokens)
            for tokens in (820, 821)
        )

        assert (
            violated_constraint(session) == "token_counts_turn_id_token_kind_code_key"
        )

    def test_a_count_counts_a_turn(self, session: DbSession) -> None:
        session.add(TokenCount(turn_id=404, token_kind_code="input", tokens=6))

        assert violated_constraint(session) == "token_counts_turn_id_fkey"

    def test_a_count_is_never_negative(self, session: DbSession, turn: Turn) -> None:
        session.add(TokenCount(turn_id=turn.id, token_kind_code="input", tokens=-1))

        assert violated_constraint(session) == "ck_token_counts_tokens"

    @pytest.mark.parametrize("kind", ["cache_write_5m", "cache_write_1h"])
    def test_a_turn_is_counted_in_no_kind_within_another(
        self, session: DbSession, turn: Turn, kind: str
    ) -> None:
        session.add(TokenCount(turn_id=turn.id, token_kind_code=kind, tokens=6))

        assert violated_constraint(session) == "ck_token_counts_kind"
