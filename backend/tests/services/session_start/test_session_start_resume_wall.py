"""The readings after a turn that died at the quota wall, for a work item and
for a job: only the first fresh one whose shares have not dropped decides that
it was no wall, and a drop means that the quota is back (the ruling on the
wall; F135.3; DB 232, 266)."""

from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Item, Project, User, Work
from app.models.reference import SessionState, TransitionKind
from app.services.container import ServiceContainer
from app.services.job_service import retry_refusal
from app.services.session_start_resume import NUDGE
from app.services.session_start_service import SessionStartService
from app.services.start_gate import JOB_KIND
from tests.services.session_start.support import _read, _Recording, _turns, _usage
from tests.services.session_start.support_runs import (
    _nudge,
    _nudges_asked,
    _transition,
    _walled_end,
    _walled_job,
)

pytestmark = pytest.mark.usefixtures("store")

type Dies = Callable[[float, float], models.Session]
"""A turn that dies at the wall, the reading at its end with these shares, the
week's and the five hours'."""

WAITS = "waits for its nudge"
MISSED = "failed, no nudge owed"
NUDGED = "nudged"


@pytest.fixture(params=["work", "job"])
def dies(
    request: pytest.FixtureRequest,
    container: ServiceContainer,
    starts: SessionStartService,
    fake: _Recording,
    session: DbSession,
    project: Project,
    environment: Environment,
) -> Dies:
    def dies(week: float, five_hour: float) -> models.Session:
        if request.param == "work":
            return _walled_end(
                starts, fake, session, project, week=week, five_hour=five_hour
            )
        return _walled_job(
            container, session, project, environment, week=week, five_hour=five_hour
        )

    return dies


@pytest.fixture
def after(starts: SessionStartService, session: DbSession) -> Callable[..., str]:
    """What follows a reading for the run: the nudges' loop's run once it is
    recorded, as the halts' watcher asks for it."""

    def after(
        run: models.Session,
        week: float | None,
        five_hour: float | None,
        *,
        stale: bool,
    ) -> str:
        _usage(session, week=week, five_hour=five_hour, stale=stale)
        _nudge(starts)
        return _follows(session, run)

    return after


def _follows(db: DbSession, run: models.Session) -> str:
    """How the run stands, a job's Retry with it: refused while it waits for
    its nudge, and taken once the wall is missed."""
    run = _read(db, run.id)
    if run.state_code != SessionState.FAILED:
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(db, run.id)[-1].message == NUDGE
        return NUDGED
    assert len(_turns(db, run.id)) == 1
    if run.kind_code == JOB_KIND:
        refusal = retry_refusal(
            db,
            db.get_one(Project, run.project_id),
            run,
            db.get_one(Work, run.id),
            db.get_one(Item, run.id),
        )
        assert refusal == (
            None
            if run.nudge_owed_at is None
            else "it waits for its nudge at the quota wall"
        )
    return MISSED if run.nudge_owed_at is None else WAITS


class TestReadingsAfterTheWall:
    def test_one_that_died_just_before_the_reset_is_nudged_at_the_new_weeks_first(
        self, dies: Dies, after: Callable[..., str]
    ) -> None:
        run = dies(0.97, 0.1)

        assert after(run, 0.01, 0.1, stale=False) == NUDGED

    def test_stale_ones_decide_nothing_and_the_fresh_one_after_them_misses_it(
        self,
        dies: Dies,
        after: Callable[..., str],
        starts: SessionStartService,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)
        run = dies(0.5, 0.1)

        assert after(run, 0.5, 0.1, stale=True) == WAITS
        assert after(run, 0.5, 0.1, stale=True) == WAITS
        starts.run_nudge_timer(session)
        assert asked == []
        assert after(run, 0.51, 0.1, stale=False) == MISSED
        # A later drop does not open it again.
        assert after(run, 0.01, 0.1, stale=False) == MISSED

    def test_a_fresh_one_at_the_limit_after_stale_ones_confirms_it(
        self, dies: Dies, after: Callable[..., str]
    ) -> None:
        run = dies(0.5, 0.1)

        assert after(run, 0.5, 0.1, stale=True) == WAITS
        assert after(run, 0.5, 0.1, stale=True) == WAITS
        assert after(run, 1.0, 0.1, stale=False) == WAITS
        assert after(run, 0.01, 0.1, stale=False) == NUDGED

    def test_a_stale_one_at_the_limit_confirms_it(
        self, dies: Dies, after: Callable[..., str]
    ) -> None:
        run = dies(0.5, 0.1)

        assert after(run, 1.0, 0.1, stale=True) == WAITS
        assert after(run, 0.6, 0.1, stale=False) == NUDGED

    def test_one_without_figures_decides_nothing(
        self, dies: Dies, after: Callable[..., str]
    ) -> None:
        run = dies(0.97, 0.7)

        assert after(run, None, None, stale=False) == WAITS
        assert after(run, None, None, stale=True) == WAITS
        assert after(run, 0.98, 0.7, stale=False) == MISSED

    def test_one_without_figures_between_two_hides_no_drop(
        self, dies: Dies, after: Callable[..., str]
    ) -> None:
        run = dies(0.97, 0.7)

        assert after(run, None, None, stale=False) == WAITS
        assert after(run, 0.01, 0.7, stale=False) == NUDGED

    @pytest.mark.parametrize("five_hour", [0.02, None], ids=["lower", "none open"])
    def test_a_drop_of_the_five_hours_alone_nudges_it(
        self, dies: Dies, after: Callable[..., str], five_hour: float | None
    ) -> None:
        run = dies(0.5, 0.7)

        assert after(run, 0.5, 0.7, stale=True) == WAITS
        assert after(run, 0.51, five_hour, stale=False) == NUDGED


class TestDropHeld:
    """What holds any nudge holds one a drop lets go."""

    def test_a_halt_holds_a_work_items(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        after: Callable[..., str],
    ) -> None:
        run = _walled_end(starts, fake, session, project, week=0.95, five_hour=0.7)

        assert after(run, 0.95, None, stale=False) == WAITS
        assert after(run, 0.96, 0.1, stale=False) == WAITS
        assert after(run, 0.01, 0.1, stale=False) == NUDGED

    def test_the_pause_holds_it_until_the_resume(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        after: Callable[..., str],
    ) -> None:
        run = _walled_end(starts, fake, session, project, week=0.97)
        _transition(session, project, person, TransitionKind.PAUSED)

        assert after(run, 0.01, 0.1, stale=False) == WAITS

        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)

        assert _follows(session, run) == NUDGED
