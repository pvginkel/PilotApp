"""`pilot-work`'s `set_progress`, the work item's steps (F85.3, F145.1; DB 285 to 289, a step's why 327), a step's kind, mark and conversations, and whether it was listed ahead (F156.1; DB 353 to 358, 562 to 565, 572, 573)."""

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import AuthorizationException, InvalidOperationException
from app.models import Environment, Project, StepTranscript
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.services.pilot_work_service.support import (
    ACTIVE,
    CODE_WRITER,
    DONE,
    EARLIER,
    OTHER_THREAD,
    PENDING,
    REVIEW,
    THIRD_THREAD,
    THREAD,
    WHY,
    _Clock,
    _kinds,
    _listed,
    _session,
    _step,
    _stored,
    _turn_in_flight,
    _worker,
)
from tests.support import transcripts
from tests.support.statements import sent


class TestPilotWorkServiceSetProgress:
    def test_a_list_published_to_a_new_work_is_stamped_at_the_call(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """Steps already done when a list is published whole, as a resume
        after Done publishes it, are stamped at that call (DB 287)."""
        run = _session(session, container, project, environment)

        with _Clock() as clock:
            answered = container.pilot_work_service().set_progress(
                _worker(run),
                [
                    _step("P1.code", "P1 · the client", DONE),
                    _step("test", "Test", ACTIVE),
                    _step("docs", "Docs"),
                ],
            )

        assert _listed(answered) == [
            ("P1.code", "P1 · the client", 1, DONE),
            ("test", "Test", 2, ACTIVE),
            ("docs", "Docs", 3, PENDING),
        ]
        assert _listed(_stored(session, run)) == _listed(answered)
        code, test, docs = answered
        assert clock.stamped(code.started_at)
        assert code.ended_at == code.started_at
        assert clock.stamped(test.started_at)
        assert test.ended_at is None
        assert (docs.started_at, docs.ended_at) == (None, None)

    def test_a_kept_code_keeps_its_row_its_stamps_and_where_none_is_given_its_state(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run), [_step("P1.code", state=DONE), _step("test", state=ACTIVE)]
        )
        [code, test] = _stored(session, run)
        code.started_at = code.ended_at = test.started_at = EARLIER
        session.flush()

        answered = pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.review", "P1 · review"),
                _step("test", "Test, again"),
                _step("P1.code", "P1 · the client"),
            ],
        )

        assert _listed(answered) == [
            ("P1.review", "P1 · review", 1, PENDING),
            ("test", "Test, again", 2, ACTIVE),
            ("P1.code", "P1 · the client", 3, DONE),
        ]
        _, test, code = _stored(session, run)
        assert (test.started_at, test.ended_at) == (EARLIER, None)
        assert (code.started_at, code.ended_at) == (EARLIER, EARLIER)

    def test_a_kept_steps_given_state_moves_it_and_back_keeps_its_start(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("test", state=DONE)])
        [test] = _stored(session, run)
        test.started_at = test.ended_at = EARLIER
        session.flush()

        [moved] = pilot_work.set_progress(_worker(run), [_step("test", state=ACTIVE)])

        assert (moved.state_code, moved.started_at, moved.ended_at) == (
            ACTIVE,
            EARLIER,
            None,
        )

    def test_a_code_left_out_goes_and_no_steps_remove_the_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run), [_step("P1.code"), _step("test"), _step("docs")]
        )

        kept = pilot_work.set_progress(_worker(run), [_step("docs"), _step("P1.code")])

        assert _listed(kept) == [
            ("docs", "docs", 1, PENDING),
            ("P1.code", "P1.code", 2, PENDING),
        ]
        assert pilot_work.set_progress(_worker(run), []) == []
        assert _stored(session, run) == []

    def test_a_repeated_code_is_refused_and_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("test", state=ACTIVE)])

        with pytest.raises(InvalidOperationException) as refused:
            pilot_work.set_progress(
                _worker(run), [_step("test"), _step("docs"), _step("test", "Test")]
            )

        assert refused.value.message == (
            f"Cannot set the progress of work item {run.id} because code test is"
            " repeated"
        )
        assert _listed(_stored(session, run)) == [("test", "test", 1, ACTIVE)]

    def test_a_turn_ended_after_the_gate_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        worker = _worker(run)
        run.state_code = SessionState.STOPPED
        session.flush()

        with pytest.raises(AuthorizationException) as refused:
            container.pilot_work_service().set_progress(worker, [_step("test")])

        assert refused.value.message == (
            f"Cannot call pilot-work because session {run.id} has no turn running"
        )
        assert _stored(session, run) == []

    def test_only_the_workers_own_work_item_is_listed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """Each work item a list of its own (F145.1); no Session writes
        another Work's steps (DB 286)."""
        run = _session(session, container, project, environment)
        other = _session(session, container, project, environment, token="other")
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(other), [_step("reproduce", state=ACTIVE)])

        pilot_work.set_progress(_worker(run), [_step("test")])

        assert _listed(_stored(session, other)) == [
            ("reproduce", "reproduce", 1, ACTIVE)
        ]
        assert _listed(_stored(session, run)) == [("test", "test", 1, PENDING)]

    def test_a_steps_why_stands_as_the_last_call_gave_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 327: taken on any step, as its label is; a step the call gives
        without one has none, and a step moved keeps its own."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run),
            [_step("P1.code", state=DONE, why="First"), _step("P1.code-2", why=WHY)],
        )

        moved = [
            step.why
            for step in pilot_work.set_progress_step(_worker(run), "P1.code-2", ACTIVE)
        ]
        published = [
            step.why
            for step in pilot_work.set_progress(
                _worker(run),
                [_step("P1.code", state=DONE), _step("P1.code-2", why="Again")],
            )
        ]

        assert moved == ["First", WHY]
        assert published == [None, "Again"]
        assert [step.why for step in _stored(session, run)] == [None, "Again"]


def _named(session: DbSession, run: models.Session) -> list[tuple[str, str]]:
    """The conversations the run's steps name, by step and id."""
    return [
        (naming.code, naming.session_id)
        for naming in session.scalars(
            select(StepTranscript)
            .where(StepTranscript.work_id == run.id)
            .order_by(StepTranscript.code, StepTranscript.session_id)
        )
    ]


class TestPilotWorkServiceSetProgressKindMarkAndConversations:
    def test_a_steps_kind_and_mark_stand_as_the_last_call_gave_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """As its why does: a step the call gives without one has none, and a
        step moved keeps its own."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", state=ACTIVE, kind=CODE_WRITER, marked=False),
                _step("P1.review", kind=REVIEW),
            ],
        )

        moved = [
            (step.kind_code, step.marked)
            for step in pilot_work.set_progress_step(_worker(run), "P1.code", DONE)
        ]
        published = [
            (step.kind_code, step.marked)
            for step in pilot_work.set_progress(
                _worker(run),
                [_step("P1.code"), _step("P1.review", kind=CODE_WRITER, marked=True)],
            )
        ]

        assert moved == [(CODE_WRITER, False), (REVIEW, None)]
        assert published == [(None, None), (CODE_WRITER, True)]
        assert [(step.kind_code, step.marked) for step in _stored(session, run)] == [
            (None, None),
            (CODE_WRITER, True),
        ]

    def test_a_kind_is_met_once_as_given_and_read_out_of_no_code(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """F156.1: opaque, stored as given, its name the kind itself
        (`design/database/physical-appendix.md`, Enum or table); a step with
        none has none, whatever its code says."""
        run = _session(session, container, project, environment)
        other = _session(session, container, project, environment, token="other")
        pilot_work = container.pilot_work_service()

        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code-writer-1", kind=" Code Writer "),
                _step("P1.review-1"),
                _step("P2.code-writer-1", kind=" Code Writer "),
            ],
        )
        pilot_work.set_progress(_worker(other), [_step("x", kind=" Code Writer ")])

        assert _kinds(session) == [(" Code Writer ", " Code Writer ")]
        assert [step.kind_code for step in _stored(session, run)] == [
            " Code Writer ",
            None,
            " Code Writer ",
        ]

    def test_a_mark_is_taken_on_a_step_in_any_state(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)

        listed = container.pilot_work_service().set_progress(
            _worker(run),
            [
                _step("a", state=PENDING, marked=True),
                _step("b", state=ACTIVE, marked=True),
                _step("c", state=DONE, marked=True),
                _step("d", state=ACTIVE, marked=False),
            ],
        )

        assert [step.marked for step in listed] == [True, True, True, False]

    def test_a_step_names_the_conversations_its_last_call_gave_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 355: replaced with the step's list; a step given without any
        names none, and one moved keeps its own."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", state=ACTIVE, conversations=[THREAD, OTHER_THREAD]),
                _step("test", conversations=[THREAD]),
            ],
        )
        first = _named(session, run)

        pilot_work.set_progress_step(_worker(run), "P1.code", DONE)
        moved = _named(session, run)
        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", conversations=[OTHER_THREAD, THIRD_THREAD]),
                _step("test"),
                _step("docs", conversations=[]),
            ],
        )

        assert first == [
            ("P1.code", THREAD),
            ("P1.code", OTHER_THREAD),
            ("test", THREAD),
        ]
        assert moved == first
        assert _named(session, run) == [
            ("P1.code", THIRD_THREAD),
            ("P1.code", OTHER_THREAD),
        ]

    def test_a_step_that_names_a_conversation_places_the_launch_pilot_holds_of_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 538; F152.9: the round's transcript was published before its
        step named it, and stands under the work item from the naming on."""
        run = _session(session, container, project, environment)
        turn = _turn_in_flight(session, run)
        thread = transcripts.transcript(
            session, transcripts.component_version(session), session_id=THREAD
        )
        launch = transcripts.launch(
            session, thread, started_at=turn.started_at + timedelta(seconds=30)
        )
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("P1.code", state=ACTIVE)])
        unnamed = (launch.session_id, launch.turn_seq)

        pilot_work.set_progress(
            _worker(run), [_step("P1.code", state=ACTIVE, conversations=[THREAD])]
        )

        session.refresh(launch)
        assert unnamed == (None, None)
        assert (launch.session_id, launch.turn_seq) == (run.id, turn.seq)

    def test_a_conversation_a_step_names_already_is_not_placed_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A list published again takes no conversation's turn: a Launch
        that came since is its publication's to place."""
        run = _session(session, container, project, environment)
        turn = _turn_in_flight(session, run)
        pilot_work = container.pilot_work_service()
        steps = [_step("P1.code", state=ACTIVE, conversations=[THREAD])]
        pilot_work.set_progress(_worker(run), steps)
        thread = transcripts.transcript(
            session, transcripts.component_version(session), session_id=THREAD
        )
        launch = transcripts.launch(
            session, thread, started_at=turn.started_at + timedelta(seconds=30)
        )

        with sent(session) as statements:
            pilot_work.set_progress(_worker(run), steps)

        session.refresh(launch)
        assert (launch.session_id, launch.turn_seq) == (None, None)
        assert not any("pg_advisory_xact_lock" in each for each in statements.texts)

    def test_a_step_left_out_takes_its_conversations_with_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 356; and no Session names another Work's conversations."""
        run = _session(session, container, project, environment)
        other = _session(session, container, project, environment, token="other")
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(other), [_step("P1.code", conversations=[THREAD])]
        )
        pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.code", conversations=[THREAD]),
                _step("test", conversations=[OTHER_THREAD]),
            ],
        )

        pilot_work.set_progress(_worker(run), [_step("test")])
        kept = _named(session, run)
        pilot_work.set_progress(_worker(run), [_step("P1.code")])

        assert kept == []
        assert _named(session, run) == []
        assert _named(session, other) == [("P1.code", THREAD)]

    def test_a_conversation_two_work_items_name_on_one_step_is_each_ones_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A continuation publishes its predecessor's done steps again, with
        the conversations that did them: a work item reads and removes its
        own steps' alone, so that the second names the conversation too and
        dropping it leaves the first's."""
        first = _session(session, container, project, environment)
        then = _session(session, container, project, environment, token="other")
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(first), [_step("P1.code", conversations=[THREAD])]
        )

        pilot_work.set_progress(
            _worker(then), [_step("P1.code", conversations=[THREAD])]
        )
        named = _named(session, then)
        pilot_work.set_progress(_worker(then), [_step("P1.code")])

        assert named == [("P1.code", THREAD)]
        assert _named(session, then) == []
        assert _named(session, first) == [("P1.code", THREAD)]


class TestPilotWorkServiceListedAhead:
    """F156.1, DB decision 79: the server's own observation, written with a
    step's first start."""

    def test_a_works_first_list_leaves_a_begun_steps_listing_unknown(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A continuation's running step, and its done ones; a step still
        pending has not begun."""
        run = _session(session, container, project, environment)

        listed = container.pilot_work_service().set_progress(
            _worker(run),
            [_step("a", state=DONE), _step("b", state=ACTIVE), _step("c")],
        )

        assert [step.listed_ahead for step in listed] == [None, None, None]

    def test_a_step_that_stood_pending_was_listed_ahead_whichever_call_begins_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(
            _worker(run), [_step("a", state=ACTIVE), _step("b"), _step("c"), _step("d")]
        )

        pilot_work.set_progress_step(_worker(run), "b", ACTIVE)
        listed = pilot_work.set_progress(
            _worker(run),
            [_step("a"), _step("b"), _step("c", state=DONE), _step("d")],
        )

        assert [step.listed_ahead for step in listed] == [None, True, True, None]

    def test_a_step_a_later_list_brings_begun_was_not_listed_ahead(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A repeat round first seen running, or first seen done."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("P1.review-1", state=ACTIVE)])

        listed = pilot_work.set_progress(
            _worker(run),
            [
                _step("P1.review-1", state=DONE),
                _step("P1.code-2", state=DONE),
                _step("P1.review-2", state=ACTIVE),
                _step("test"),
            ],
        )

        assert [step.listed_ahead for step in listed] == [None, False, False, None]

    def test_a_listing_is_written_once_with_the_steps_first_start(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A step moved back to pending and begun again keeps it, as it keeps
        its start (DB 287)."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a", state=ACTIVE), _step("b")])
        pilot_work.set_progress(
            _worker(run), [_step("a"), _step("b"), _step("c", state=ACTIVE)]
        )

        for state in (PENDING, ACTIVE, PENDING):
            pilot_work.set_progress_step(_worker(run), "a", state)
            pilot_work.set_progress_step(_worker(run), "c", state)
        listed = pilot_work.set_progress(
            _worker(run),
            [_step("a", state=DONE), _step("b"), _step("c", state=DONE)],
        )

        assert [step.listed_ahead for step in listed] == [None, None, False]

    def test_a_list_published_after_the_list_was_removed_is_a_first_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """Pilot holds no list the step could have stood pending on."""
        run = _session(session, container, project, environment)
        pilot_work = container.pilot_work_service()
        pilot_work.set_progress(_worker(run), [_step("a")])
        pilot_work.set_progress(_worker(run), [])

        [begun] = pilot_work.set_progress(_worker(run), [_step("a", state=ACTIVE)])

        assert begun.listed_ahead is None
