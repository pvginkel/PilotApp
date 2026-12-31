"""The nudge of a work item whose turn ended on a `halted:` line (F135.3,
F141.3; D379, D380): it goes once no usage halt holds, its project is not paused
and the halt file is gone from its environment, at once where nothing is in the
way as the turn ends; and its words are the pause's where the pause is what
stopped it, else the quota's."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import Environment, Item, Project, QuotaOverrule, User
from app.models.reference import (
    OverruleKind,
    SessionState,
    TransitionKind,
    TurnCause,
)
from app.services.container import ServiceContainer
from app.services.session_start_held import START_JOB
from app.services.session_start_resume import (
    NUDGE,
    NUDGE_AFTER_A_PAUSE,
    NUDGE_AFTER_A_STOP,
    NUDGE_KEY,
)
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    _committed,
    _committed_env,
    _committed_project,
    _committed_work,
    _env,
    _read,
    _Recording,
    _services,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    HALTED,
    _done,
    _halted_end,
    _hard_stop,
    _jobs_after,
    _named,
    _naming,
    _nudge,
    _nudges_asked,
    _paused_end,
    _running,
    _transition,
    _turn_ends,
    _walled_end,
)
from tests.support.environments import environment_rows
from tests.support.supervisor import Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")

AT_A_LIMIT = (
    "halted: before the third badge — the account's usage limit, resets"
    " 2026-10-24T09:00+00:00: You've hit your weekly limit"
)
"""One whose reset had passed as the turn ended: the clock holds no nudge."""


def _ended(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    during: Callable[[], None] = lambda: None,
    result: str = HALTED,
) -> models.Session:
    """A work item whose turn, `during` happening while it ran, ended well on
    `result`."""
    run = _running(starts, db, project)
    _named(fake, run)
    during()
    _turn_ends(starts, fake, run, "success", result)
    clear_after_commit_callbacks()
    return _read(db, run.id)


class TestWhenItGoes:
    def test_with_nothing_holding_it_goes_at_once(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Asked for at the turn's end, with no reading, resume or tick to
        wait for."""
        asked = _nudges_asked(starts, monkeypatch)
        halted = _ended(starts, fake, session, project)
        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]

        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        _, nudged = _turns(session, run.id)
        assert (nudged.message, nudged.cause_code) == (NUDGE, TurnCause.NUDGE)
        assert _done(session, run.id)[0] is False

    def test_a_halt_that_lifted_before_the_turn_ended_holds_it_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """P-657: "even if the halt lifted before the turn ended"."""

        def lifted() -> None:
            _usage(session, week=0.95, five_hour=0.1)
            _usage(session, week=0.5, five_hour=0.1)

        halted = _ended(starts, fake, session, project, lifted)

        _nudge(starts)

        assert _read(session, halted.id).state_code == SessionState.STARTING
        assert _turns(session, halted.id)[-1].message == NUDGE

    def test_a_pause_resumed_before_the_turn_ended_holds_it_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        def resumed() -> None:
            _transition(session, project, person, TransitionKind.PAUSED)
            _transition(session, project, person, TransitionKind.RESUMED)

        halted = _ended(starts, fake, session, project, resumed)

        _nudge(starts)

        assert _read(session, halted.id).state_code == SessionState.STARTING
        assert _turns(session, halted.id)[-1].message == NUDGE_AFTER_A_PAUSE

    def test_one_nudged_at_its_resume_is_nudged_once(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _paused_end(starts, fake, session, project, person)
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)
        _nudge(starts)

        assert [turn.cause_code for turn in _turns(session, halted.id)] == [
            TurnCause.BRIEF,
            TurnCause.NUDGE,
        ]

    @pytest.mark.parametrize("cause", ["halt", "pause"])
    def test_one_that_finished_gets_none_once_what_held_lifts(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        cause: str,
    ) -> None:
        """P-657, D380: "only work that stopped halfway goes on"."""

        def holds() -> None:
            if cause == "halt":
                _usage(session, week=0.95, five_hour=0.1)
            else:
                _transition(session, project, person, TransitionKind.PAUSED)

        finished = _ended(starts, fake, session, project, holds, "All done.")
        assert _done(session, finished.id)[:2] == (True, "turn_ended")

        _usage(session, week=0.5, five_hour=0.1)
        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)

        run = _read(session, finished.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.IDLE, None)
        assert len(_turns(session, run.id)) == 1

    def test_it_waits_until_the_halt_file_is_gone_from_its_environment(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The controller may refuse the delete for a while, and a run nudged
        before it lands would stop at the file again."""
        halted = _halted_end(starts, fake, session, project)
        environment = session.get_one(Environment, _env(session, halted.id))
        environment.halt_requested_at = datetime.now(UTC)
        _usage(session, week=0.5, five_hour=0.1)
        asked = _nudges_asked(starts, monkeypatch)

        starts.run_nudge_timer(session)
        _nudge(starts)

        assert asked == []
        assert _read(session, halted.id).nudge_owed_at is not None

        session.refresh(environment)
        environment.halt_requested_at = None
        session.flush()
        starts.run_nudge_timer(session)
        _nudge(starts)

        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]
        assert _read(session, halted.id).state_code == SessionState.STARTING

    def test_a_file_written_since_the_loop_read_what_is_owed_holds_it_too(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _ended(starts, fake, session, project)
        session.get_one(
            Environment, _env(session, halted.id)
        ).halt_requested_at = datetime.now(UTC)
        session.flush()

        starts._nudge_one(session, halted.id)

        assert _read(session, halted.id).nudge_owed_at is not None

    def test_a_file_in_another_environment_does_not_hold_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _ended(starts, fake, session, project)
        session.add_all(
            environment_rows("env-other", "Other", halt_requested_at=datetime.now(UTC))
        )
        session.flush()

        _nudge(starts)

        assert _read(session, halted.id).state_code == SessionState.STARTING

    def test_the_hard_stops_and_the_quota_walls_go_as_before_the_file_there(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """They wait for the halts and the wall alone (F135.6; D098)."""
        walled = _walled_end(hard_starts, fake, session, project, week=0.5)
        stopped = _running(hard_starts, session, project)
        _named(fake, stopped, "conv-2")
        # The reading that confirms the wall, and brings the halt.
        _usage(session, week=1.0, five_hour=0.1)
        _hard_stop(hard_starts)
        _turn_ends(hard_starts, fake, stopped, "interrupted")
        for run in (walled, stopped):
            session.get_one(
                Environment, _env(session, run.id)
            ).halt_requested_at = datetime.now(UTC)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(hard_starts)

        assert [
            (_read(session, run.id).state_code, _turns(session, run.id)[-1].message)
            for run in (walled, stopped)
        ] == [
            (SessionState.STARTING, NUDGE),
            (SessionState.STARTING, NUDGE_AFTER_A_STOP),
        ]


class TestItsWords:
    """The pause's where the project was paused as the turn ended, or at a
    moment of the turn while no usage halt held during it; the quota's in
    every other case, a line that names a usage limit among them."""

    def _nudged(
        self,
        starts: SessionStartService,
        db: DbSession,
        project: Project,
        person: User,
        halted: models.Session,
    ) -> str:
        """The words it is nudged with once everything has lifted."""
        _usage(db, week=0.1, five_hour=0.1)
        if project.paused:
            _transition(db, project, person, TransitionKind.RESUMED)
        _nudge(starts)
        nudged = _turns(db, halted.id)[-1]
        assert nudged.cause_code is TurnCause.NUDGE
        return nudged.message

    @pytest.mark.parametrize(
        ("steps", "words"),
        [
            ((), NUDGE),
            (("halt",), NUDGE),
            (("halt", "lift"), NUDGE),
            (("pause",), NUDGE_AFTER_A_PAUSE),
            (("pause", "resume"), NUDGE_AFTER_A_PAUSE),
            (("halt", "pause"), NUDGE_AFTER_A_PAUSE),
            (("halt", "lift", "pause", "resume"), NUDGE),
            (("pause", "resume", "halt"), NUDGE),
        ],
        ids=lambda each: (
            (" ".join(each) or "nothing")
            if isinstance(each, tuple)
            else {NUDGE: "quota", NUDGE_AFTER_A_PAUSE: "pause"}[each]
        ),
    )
    def test_they_are_read_from_what_held_during_the_turn(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        steps: tuple[str, ...],
        words: str,
    ) -> None:
        def during() -> None:
            for step in steps:
                match step:
                    case "halt":
                        _usage(session, week=0.95, five_hour=0.1)
                    case "lift":
                        _usage(session, week=0.5, five_hour=0.1)
                    case "pause":
                        _transition(session, project, person, TransitionKind.PAUSED)
                    case "resume":
                        _transition(session, project, person, TransitionKind.RESUMED)

        halted = _ended(starts, fake, session, project, during)

        assert self._nudged(starts, session, project, person, halted) == words

    def test_a_pause_resumed_before_the_turn_began_is_none_of_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _transition(session, project, person, TransitionKind.PAUSED)
        _transition(session, project, person, TransitionKind.RESUMED)
        halted = _ended(starts, fake, session, project)

        assert self._nudged(starts, session, project, person, halted) == NUDGE

    def test_a_pause_that_began_after_the_turn_ended_is_none_of_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _ended(starts, fake, session, project)
        _transition(session, project, person, TransitionKind.PAUSED)

        assert self._nudged(starts, session, project, person, halted) == NUDGE

    def test_a_halt_an_overrule_lifted_throughout_the_turn_is_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The share over its limit, and no halt: the pause is what stopped
        the run."""
        _usage(session, week=0.92, five_hour=0.1)
        now = datetime.now(UTC)
        overrule = QuotaOverrule(
            kind_code=OverruleKind.ALLOWANCE,
            made_by_user_id=person.id,
            made_at=now,
            took_hold_at=now,
            target=0.97,
        )
        session.add(overrule)
        session.flush()

        def resumed() -> None:
            _transition(session, project, person, TransitionKind.PAUSED)
            _transition(session, project, person, TransitionKind.RESUMED)

        halted = _ended(starts, fake, session, project, resumed)
        overrule.ended_at = datetime.now(UTC)

        assert (
            self._nudged(starts, session, project, person, halted)
            == NUDGE_AFTER_A_PAUSE
        )

    def test_a_line_that_names_a_usage_limit_is_the_quotas_under_the_pause_too(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The limit is what stopped the run, and the pause what held it."""
        halted = _ended(
            starts,
            fake,
            session,
            project,
            lambda: _transition(session, project, person, TransitionKind.PAUSED),
            AT_A_LIMIT,
        )

        assert self._nudged(starts, session, project, person, halted) == NUDGE


class TestHaltedLoop:
    """From the turn's end to the run's, on a database of its own."""

    def test_a_run_that_halted_with_nothing_holding_goes_on_and_is_done_at_its_end(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container: ServiceContainer = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, _naming("conv-1"))
        with scoped_session(container) as db:
            db.get_one(models.Session, work_id).conversation_id = "conv-1"

        committed_fake.finish(env_id, name, result=HALTED)
        wait_until(lambda: committed_fake.sent[-1] == NUDGE, "the nudge sent")
        committed_fake.finish(env_id, name, result="All four are renamed.")

        def done() -> bool:
            with scoped_session(container) as db:
                return db.get_one(Item, work_id).done_at is not None

        wait_until(done, "the run done at the nudge's end")
        with scoped_session(container) as db:
            assert len(_jobs_after(db, work_id)) == 1
            assert [turn.cause_code for turn in _turns(db, work_id)] == [
                TurnCause.BRIEF,
                TurnCause.NUDGE,
            ]
