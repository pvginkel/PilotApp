"""A Work's debrief's subject and notice, Progress Step and Debrief Entry: what a row must hold."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.models import (
    DebriefEntry,
    Environment,
    Item,
    ProgressStep,
    Project,
    Session,
    StepKind,
    User,
    Work,
)
from app.models.reference import ProgressState
from tests.models.work.support import _job
from tests.support.database import violated_constraint

STARTED = datetime(2026, 11, 2, 11, 20, tzinfo=UTC)


ENDED = STARTED + timedelta(minutes=21)


def _step(
    work_id: uuid.UUID, code: str, position: int, **overrides: object
) -> ProgressStep:
    values: dict[str, object] = {
        "work_id": work_id,
        "code": code,
        "label": f"Step {code}",
        "position": position,
        "state_code": ProgressState.PENDING,
    }
    values.update(overrides)
    return ProgressStep(**values)


def _violated_at_commit(session: DbSession) -> str:
    """Flush, check the deferred constraints as a commit does, and return the
    name of the one violated."""
    session.flush()
    with pytest.raises(IntegrityError) as raised:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    return raised.value.orig.diag.constraint_name


class TestProgressStep:
    """The steps a Work's run lists (DB decision 69, assertions 283 to 288)."""

    @pytest.fixture
    def run(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> uuid.UUID:
        return _job(
            session, project, environment, project_session, seq=2, kind_code="work"
        )

    def test_a_work_lists_its_steps_in_order_with_their_states_and_stamps(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add_all(
            [
                _step(run, "docs", 3),
                _step(
                    run,
                    "P1.code",
                    1,
                    label="P1 · the v4 client",
                    state_code=ProgressState.DONE,
                    started_at=STARTED,
                    ended_at=ENDED,
                ),
                _step(
                    run, "test", 2, state_code=ProgressState.ACTIVE, started_at=ENDED
                ),
            ]
        )
        session.flush()
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.expire_all()

        steps = session.scalars(
            select(ProgressStep)
            .where(ProgressStep.work_id == run)
            .order_by(ProgressStep.position)
        ).all()

        assert [
            (step.code, step.label, step.state_code, step.started_at, step.ended_at)
            for step in steps
        ] == [
            ("P1.code", "P1 · the v4 client", ProgressState.DONE, STARTED, ENDED),
            ("test", "Step test", ProgressState.ACTIVE, ENDED, None),
            ("docs", "Step docs", ProgressState.PENDING, None, None),
        ]

    def test_its_code_is_unique_in_its_work(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(_step(run, "test", 1))
        session.flush()
        session.add(_step(run, "test", 2))

        assert violated_constraint(session) == "progress_steps_pkey"

    def test_two_works_may_list_one_code(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        run: uuid.UUID,
    ) -> None:
        other = _job(
            session, project, environment, project_session, seq=3, kind_code="work"
        )
        session.add_all([_step(run, "test", 1), _step(other, "test", 1)])
        session.flush()
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

        assert session.get(ProgressStep, (other, "test")) is not None

    def test_its_position_is_unique_in_its_work(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add_all([_step(run, "test", 1), _step(run, "docs", 1)])

        assert _violated_at_commit(session) == "uq_progress_steps_work_id_position"

    def test_a_whole_list_is_reordered_in_one_transaction(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """The positions' uniqueness is checked at the commit, so a replace's
        updates may pass through a repeated position on the way."""
        first, second = _step(run, "test", 1), _step(run, "docs", 2)
        session.add_all([first, second])
        session.flush()
        first.position = 2
        session.flush()
        second.position = 1
        session.flush()
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.expire_all()

        assert session.scalars(
            select(ProgressStep.code)
            .where(ProgressStep.work_id == run)
            .order_by(ProgressStep.position)
        ).all() == ["docs", "test"]

    def test_its_position_starts_at_one(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(_step(run, "test", 0))

        assert violated_constraint(session) == "ck_progress_steps_position"

    def test_an_active_step_has_its_start(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(_step(run, "test", 1, state_code=ProgressState.ACTIVE))

        assert violated_constraint(session) == "ck_progress_steps_started"

    def test_a_done_step_has_its_start(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(
            _step(run, "test", 1, state_code=ProgressState.DONE, ended_at=ENDED)
        )

        assert violated_constraint(session) == "ck_progress_steps_started"

    def test_a_step_moved_back_to_pending_keeps_its_start(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(_step(run, "test", 1, started_at=STARTED))
        session.flush()
        session.expire_all()

        assert session.get_one(ProgressStep, (run, "test")).started_at == STARTED

    def test_a_done_step_has_its_end(self, session: DbSession, run: uuid.UUID) -> None:
        session.add(
            _step(run, "test", 1, state_code=ProgressState.DONE, started_at=STARTED)
        )

        assert violated_constraint(session) == "ck_progress_steps_ended"

    def test_only_a_done_step_has_an_end(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(
            _step(
                run,
                "test",
                1,
                state_code=ProgressState.ACTIVE,
                started_at=STARTED,
                ended_at=ENDED,
            )
        )

        assert violated_constraint(session) == "ck_progress_steps_ended"

    def test_it_is_a_works_step(self, session: DbSession) -> None:
        session.add(_step(uuid.uuid4(), "test", 1))

        assert violated_constraint(session) == "progress_steps_work_id_fkey"

    def test_a_step_may_carry_a_why(self, session: DbSession, run: uuid.UUID) -> None:
        """DB 327: a short line under its label, none where not given."""
        session.add_all(
            [
                _step(run, "P1.code-2", 1, why="The reviewer found the gap"),
                _step(run, "P1.review-2", 2),
            ]
        )
        session.flush()
        session.expire_all()

        assert [
            session.get_one(ProgressStep, (run, code)).why
            for code in ("P1.code-2", "P1.review-2")
        ] == ["The reviewer found the gap", None]

    def test_a_step_holds_its_kind_its_listing_and_its_mark(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """DB decision 79: listed ahead, or first seen running; marked by the
        workflow, or not."""
        session.add(StepKind(code="code-writer", name="code-writer"))
        session.flush()
        session.add_all(
            [
                _step(
                    run,
                    "P1.code-writer-1",
                    1,
                    kind_code="code-writer",
                    listed_ahead=True,
                    marked=False,
                ),
                _step(
                    run,
                    "P1.code-writer-2",
                    2,
                    kind_code="code-writer",
                    listed_ahead=False,
                    marked=True,
                ),
            ]
        )
        session.flush()
        session.expire_all()

        assert [
            (step.kind_code, step.listed_ahead, step.marked)
            for step in session.scalars(
                select(ProgressStep).order_by(ProgressStep.position)
            )
        ] == [("code-writer", True, False), ("code-writer", False, True)]

    def test_a_step_published_with_none_of_them_holds_none(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        """No kind and no mark where the publication gave none, and a listing
        unknown."""
        session.add(_step(run, "read", 1))
        session.flush()
        session.expire_all()

        step = session.get_one(ProgressStep, (run, "read"))
        assert (step.kind_code, step.listed_ahead, step.marked) == (None, None, None)

    def test_its_kind_is_a_step_kind(self, session: DbSession, run: uuid.UUID) -> None:
        session.add(_step(run, "P1.review-1", 1, kind_code="review"))

        assert violated_constraint(session) == "progress_steps_kind_code_fkey"


def _account(work_id: uuid.UUID, position: int, **overrides: object) -> DebriefEntry:
    values: dict[str, object] = {
        "work_id": work_id,
        "position": position,
        "section": "P1 · The client",
        "round": 1,
        "role": "code-writer",
        "duration": 540,
    }
    values.update(overrides)
    return DebriefEntry(**values)


class TestDebriefEntry:
    """A Work's debrief and its accounts (DB decision 76, assertions 322 to
    325)."""

    @pytest.fixture
    def run(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> uuid.UUID:
        return _job(
            session, project, environment, project_session, seq=2, kind_code="work"
        )

    def test_a_work_holds_its_debrief_and_its_entries_in_order(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.get_one(Work, run).debrief = "It went well, if slowly."
        session.add_all(
            [
                _account(
                    run,
                    2,
                    section="Completion check",
                    role="sweep",
                    duration=0,
                    passed=False,
                    why="Red again",
                ),
                _account(run, 1, words="One finding, and a fair one."),
                _account(run, 3, section="Completion check", role="consult", round=2),
            ]
        )
        session.flush()
        session.expire_all()

        entries = session.scalars(
            select(DebriefEntry)
            .where(DebriefEntry.work_id == run)
            .order_by(DebriefEntry.position)
        ).all()

        assert session.get_one(Work, run).debrief == "It went well, if slowly."
        assert [
            (
                entry.section,
                entry.round,
                entry.role,
                entry.duration,
                entry.words,
                entry.passed,
                entry.why,
            )
            for entry in entries
        ] == [
            (
                "P1 · The client",
                1,
                "code-writer",
                540,
                "One finding, and a fair one.",
                None,
                None,
            ),
            ("Completion check", 1, "sweep", 0, None, False, "Red again"),
            ("Completion check", 2, "consult", 540, None, None, None),
        ]

    def test_only_a_workers_run_has_a_debrief(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        """DB 323: a job, handed `pilot-store`, gives none."""
        job = _job(session, project, environment, project_session, seq=3)
        session.get_one(Work, job).debrief = "It went well."

        assert violated_constraint(session) == "ck_work_debrief"

    def test_its_position_is_unique_in_its_work(
        self, session: DbSession, run: uuid.UUID
    ) -> None:
        session.add(_account(run, 1))
        session.flush()
        session.add(_account(run, 1, role="code-reviewer"))

        assert violated_constraint(session) == "debrief_entries_pkey"

    @pytest.mark.parametrize(
        ("overrides", "constraint"),
        [
            ({"position": 0}, "ck_debrief_entries_position"),
            ({"round": 0}, "ck_debrief_entries_round"),
            ({"duration": -1}, "ck_debrief_entries_duration"),
            ({"words": "Fine.", "passed": True}, "ck_debrief_entries_result"),
        ],
        ids=["position", "round", "duration", "words-and-passed"],
    )
    def test_an_entry_outside_its_bounds_is_refused(
        self,
        session: DbSession,
        run: uuid.UUID,
        overrides: dict[str, object],
        constraint: str,
    ) -> None:
        entry = _account(run, 1)
        for name, value in overrides.items():
            setattr(entry, name, value)
        session.add(entry)

        assert violated_constraint(session) == constraint

    def test_it_is_a_works_entry(self, session: DbSession) -> None:
        session.add(_account(uuid.uuid4(), 1))

        assert violated_constraint(session) == "debrief_entries_work_id_fkey"


def _notice(session: DbSession, project: Project, seq: int, kind_code: str) -> Item:
    """An Item of `kind_code` Pilot placed, as it places a Debrief Notice."""
    pilot = session.scalars(select(User).where(User.handle == "agent")).one()
    notice = Item(
        project_id=project.id,
        seq=seq,
        kind_code=kind_code,
        title="Debrief · Slice 058 · The search page",
        created_by_user_id=pilot.id,
    )
    session.add(notice)
    session.flush()
    return notice


class TestDebriefNotice:
    """A debrief's subject, whether it completes it, and the Debrief Notice
    that carries it (DB decision 82, assertions 606 to 610)."""

    @pytest.fixture
    def run(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> Work:
        work = session.get_one(
            Work,
            _job(
                session, project, environment, project_session, seq=2, kind_code="work"
            ),
        )
        work.debrief = "It went well, if slowly."
        return work

    def test_a_debrief_holds_its_subject_and_whether_it_completes_it(
        self, session: DbSession, run: Work
    ) -> None:
        run.debrief_subject = "Slice 058 · The search page"
        run.debrief_completes = False
        session.flush()
        session.expire_all()

        work = session.get_one(Work, run.id)

        assert (work.debrief_subject, work.debrief_completes) == (
            "Slice 058 · The search page",
            False,
        )

    def test_a_debrief_given_before_them_has_neither(
        self, session: DbSession, run: Work
    ) -> None:
        """DB 609: no notice is placed for a debrief given before decision 82,
        which named neither."""
        session.flush()
        session.expire_all()

        work = session.get_one(Work, run.id)

        assert (work.debrief_subject, work.debrief_completes) == (None, None)

    @pytest.mark.parametrize(
        "fields",
        [
            {"debrief_subject": "Slice 058 · The search page"},
            {"debrief_completes": True},
            {"debrief_figures": "Phases: 3. Rounds: 4."},
            {"debrief_notable": "Its first stop."},
        ],
        ids=["subject", "completes", "figures", "notable"],
    )
    def test_a_work_with_no_debrief_has_none_of_them(
        self, session: DbSession, run: Work, fields: dict[str, object]
    ) -> None:
        """DB 608, 635, 636: a Work with no debrief has no subject, no
        completion, no figures and none of Pilot's lines."""
        run.debrief = None
        for name, value in fields.items():
            setattr(run, name, value)

        assert violated_constraint(session) == "ck_work_debrief_fields"

    def test_a_debrief_holds_its_figures_and_pilots_lines(
        self, session: DbSession, run: Work
    ) -> None:
        """DB 635, 636."""
        run.debrief_figures = "Phases: 3. Rounds: 4."
        run.debrief_notable = "Its first stop."
        session.flush()
        session.expire_all()

        work = session.get_one(Work, run.id)

        assert (work.debrief_figures, work.debrief_notable) == (
            "Phases: 3. Rounds: 4.",
            "Its first stop.",
        )

    def test_a_debrief_left_to_a_later_one_names_its_subject(
        self, session: DbSession, run: Work
    ) -> None:
        """DB 608: completes false with no subject is refused."""
        run.debrief_completes = False

        assert violated_constraint(session) == "ck_work_debrief_fields"

    def test_a_completing_debrief_may_name_no_subject(
        self, session: DbSession, run: Work
    ) -> None:
        """DB 609: its notice carries it alone, titled with its work item's
        title."""
        run.debrief_completes = True
        session.flush()

        assert session.get_one(Work, run.id).debrief_subject is None

    def test_a_work_names_the_debrief_notice_that_carries_it(
        self, session: DbSession, project: Project, run: Work
    ) -> None:
        """DB 607: the notice Pilot placed, its kind carried with it."""
        notice = _notice(session, project, 3, "debrief_notice")
        run.debrief_subject = "Slice 058 · The search page"
        run.debrief_completes = True
        run.debrief_notice_id = notice.id
        run.debrief_notice_kind_code = "debrief_notice"
        session.flush()
        session.expire_all()

        work = session.get_one(Work, run.id)

        assert (work.debrief_notice_id, work.debrief_notice_kind_code) == (
            notice.id,
            "debrief_notice",
        )

    def test_its_notice_is_a_debrief_notice(
        self, session: DbSession, project: Project, run: Work
    ) -> None:
        notice = _notice(session, project, 3, "archive_question")
        run.debrief_completes = True
        run.debrief_notice_id = notice.id
        run.debrief_notice_kind_code = "archive_question"

        assert violated_constraint(session) == "ck_work_debrief_notice"

    def test_its_notice_is_of_the_kind_it_carries(
        self, session: DbSession, project: Project, run: Work
    ) -> None:
        """The key reaches the Item with its kind: an Item of another kind
        is not named as a Debrief Notice."""
        notice = _notice(session, project, 3, "archive_question")
        run.debrief_completes = True
        run.debrief_notice_id = notice.id
        run.debrief_notice_kind_code = "debrief_notice"

        assert violated_constraint(session) == (
            "work_debrief_notice_id_debrief_notice_kind_code_fkey"
        )

    @pytest.mark.parametrize(
        "fields",
        [{"debrief_notice_kind_code": None}, {"debrief_notice_id": None}],
        ids=["no-kind", "no-notice"],
    )
    def test_the_notice_and_its_kind_are_named_together(
        self,
        session: DbSession,
        project: Project,
        run: Work,
        fields: dict[str, object],
    ) -> None:
        notice = _notice(session, project, 3, "debrief_notice")
        run.debrief_completes = True
        run.debrief_notice_id = notice.id
        run.debrief_notice_kind_code = "debrief_notice"
        for name, value in fields.items():
            setattr(run, name, value)

        assert violated_constraint(session) == "ck_work_debrief_notice"

    def test_a_debrief_given_before_them_is_carried_by_none(
        self, session: DbSession, project: Project, run: Work
    ) -> None:
        """DB 609: nothing is backfilled."""
        notice = _notice(session, project, 3, "debrief_notice")
        run.debrief_notice_id = notice.id
        run.debrief_notice_kind_code = "debrief_notice"

        assert violated_constraint(session) == "ck_work_debrief_notice"
