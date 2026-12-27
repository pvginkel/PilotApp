"""The week's halt that an overrule made ahead stands in for, at the session start, the hard stop,
the halt file and a turn's end: no start held, no work stopped, no halt file, no nudge held, for
whoever asks between the reading's commit and the watcher's decision on it as after it (F135.11; DB
712)."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session as DbSession

from app.app_config import HaltSetting
from app.models import Environment, Project, QuotaOverrule, User
from app.models.reference import OverruleKind, SessionState
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.halt_file_service.support import _service as _halt_files
from tests.services.session_start.support import (
    _held,
    _read,
    _Recording,
    _release,
    _services,
    _start_work,
    _usage,
)
from tests.services.session_start.support_runs import (
    HALTED,
    _done,
    _hard_stop,
    _holds,
    _named,
    _nudge,
    _running,
    _turn_ends,
)
from tests.services.usage_halts.support import _halts
from tests.support.supervisor import Supervise


@pytest.fixture
def ahead(session: DbSession, person: User) -> QuotaOverrule:
    """The allowance made ahead of the halt at the first limit, at 37%."""
    _usage(session, week=0.37, five_hour=0.1)
    made = QuotaOverrule(
        kind_code=OverruleKind.ALLOWANCE,
        made_by_user_id=person.id,
        made_at=datetime.now(UTC),
        target=0.95,
    )
    session.add(made)
    session.flush()
    return made


@pytest.fixture(params=["between", "decided"])
def the_week_at_92(
    request: pytest.FixtureRequest, session: DbSession, ahead: QuotaOverrule
) -> Callable[[], None]:
    """The reading that would bring the halt, recorded, and in one of the two
    runs decided on."""

    def reached() -> None:
        _usage(session, week=0.92, five_hour=0.1)
        if request.param == "decided":
            assert _halts().decide(session) is True
        assert (ahead.took_hold_at is not None) == (request.param == "decided")

    return reached


class TestAHaltAnOverruleStandsInFor:
    def test_a_start_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        the_week_at_92: Callable[[], None],
    ) -> None:
        the_week_at_92()

        work = _start_work(starts, session, project)

        assert _read(session, work.id).state_code == SessionState.STARTING
        assert _holds(session, work.id) == []

    def test_a_start_that_waits_for_a_slot_goes_on_once_one_is_free(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        the_week_at_92: Callable[[], None],
    ) -> None:
        running = _running(slotted, session, project)
        waiting = _held(slotted, session, project)
        the_week_at_92()

        slotted.stop(
            session, running.id, session.get_one(User, project.created_by_user_id)
        )
        clear_after_commit_callbacks()
        _release(slotted)

        assert _read(session, waiting.id).state_code == SessionState.STARTING

    @pytest.mark.parametrize("week_halt", list(HaltSetting))
    def test_a_running_work_item_goes_on_and_its_turns_end_is_its_runs(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        the_week_at_92: Callable[[], None],
        week_halt: HaltSetting,
    ) -> None:
        starts = _services(container, supervise, halts=_halts(week_halt=week_halt))[0]
        halt_files, _ = _halt_files(container, supervise, week=week_halt)
        container.halt_file_service.override(providers.Object(halt_files))
        run = _running(starts, session, project)
        _named(fake, run)
        the_week_at_92()

        _hard_stop(starts)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert halt_files.owed(session) == []

        _turn_ends(starts, fake, run, "success")
        clear_after_commit_callbacks()

        assert _read(session, run.id).nudge_owed_at is None
        assert _done(session, run.id)[0] is True
        assert _holds(session, run.id) == []

    def test_a_run_that_halted_goes_on_at_once(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        the_week_at_92: Callable[[], None],
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        the_week_at_92()
        _turn_ends(starts, fake, run, "success", HALTED)

        _nudge(starts)

        nudged = _read(session, run.id)
        assert (nudged.state_code, nudged.nudge_owed_at) == (
            SessionState.STARTING,
            None,
        )
        assert _holds(session, run.id) == []
