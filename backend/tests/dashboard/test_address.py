"""A view's address (F159): a state checked and written back in its normal
form, an entry's focus filled in from the record (F166.1), and its time
range fixed on request."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.address import AddressService, parents
from app.dashboard.bounds import Bounds
from app.dashboard.catalogue import Catalogue
from app.dashboard.reading import Checked
from app.exceptions import QueryRefusedException, StateRefusedException
from app.models import Project, QuotaWeek, User
from app.services.container import ServiceContainer
from app.services.quota_week_service import Period
from tests.support import transcripts
from tests.support.dashboard import Record, catalogue, labelled, record, sent
from tests.support.labels import DISH, declared, kinds, work_unit

THIS = datetime(2026, 11, 19, 10, tzinfo=UTC)
LAST = THIS - timedelta(days=7)
BEFORE = LAST - timedelta(days=7)
WEEKS = (
    Period(BEFORE, LAST),
    Period(LAST, THIS),
    Period(THIS, THIS + timedelta(days=7)),
)
NOW = datetime(2026, 11, 22, 23, 30, tzinfo=UTC)
"""Monday 23 November 2026, half past midnight in Europe/Amsterdam."""


def _key(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z").replace(":", "%3A")


@pytest.fixture
def service(container: ServiceContainer) -> AddressService:
    return container.address_service()


@pytest.fixture
def held(session: DbSession) -> Catalogue:
    return catalogue(session)


@pytest.fixture
def weeks(session: DbSession) -> None:
    session.execute(delete(QuotaWeek))
    session.add_all(
        QuotaWeek(starts_at=week.starts_at, ends_at=week.ends_at) for week in WEEKS
    )
    session.flush()


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


class TestAddress:
    def test_it_is_the_normal_form_after_dash(self, service: AddressService) -> None:
        found = service.address("#dash/m=cost&by=project&rel=1&dw=cols:off")

        assert found.address == (
            "#dash/t=qw&by=project&m=cost.sum&col=none&rel=1&dw=cols:off"
        )
        assert found.look == ("rel=1", "dw=cols:off")
        assert found.notes == ()

    def test_two_spellings_of_one_view_are_one_address(
        self, service: AddressService
    ) -> None:
        assert (
            service.address(
                "by=session_start&m=cost.sum.call&p=order,session_start"
            ).address
            == service.address("p=order&m=cost&by=psession&col=none").address
        )

    def test_its_notes(self, service: AddressService) -> None:
        assert service.address("m=r:gone").notes == (
            'm=r:gone: no ratio has the key "gone", so the measure is dropped.',
            "m=r:gone: the view keeps no measure, so it takes cost.sum.",
        )

    def test_a_state_with_a_fault_is_refused(self, service: AddressService) -> None:
        with pytest.raises(StateRefusedException) as refused:
            service.address("by=phases")

        assert refused.value.message.splitlines()[0] == (
            "Cannot read the view because its state has 1 fault."
        )

    def test_its_weeks_are_the_records_in_their_order(
        self, service: AddressService, weeks: None
    ) -> None:
        assert service.weeks() == WEEKS


class TestTheByUnderADrill:
    """A state that names a time as its By is By the parts' level under its
    drill: under a project, what a click on the project opens."""

    @pytest.mark.parametrize(
        ("time", "by"), [("all", "menu"), ("c,2026-11-14,", "psession")]
    )
    def test_is_what_the_project_above_it_opens_in_the_views_time(
        self,
        service: AddressService,
        session: DbSession,
        worked: Record,
        time: str,
        by: str,
    ) -> None:
        labelled(session, worked)
        level = f"dr=project:{worked.project.id}@project"

        assert service.address(f"t={time}&by=day&{level}").address == (
            f"#dash/t={time}&by={by}&p=time,day&m=cost.sum&{level}&col=none"
        )

    def test_one_named_stays(
        self, service: AddressService, session: DbSession, worked: Record
    ) -> None:
        labelled(session, worked)
        written = f"t=all&by=psession&p=time,day&m=cost.sum&dr=project:{worked.project.id}@project&col=none"

        assert service.address(written).address == f"#dash/{written}"


@pytest.mark.usefixtures("weeks")
class TestFixTime:
    @pytest.mark.parametrize(
        ("written", "range_"),
        [
            ("qw", f"wk,{_key(THIS)}"),
            ("lqw", f"wk,{_key(LAST)}"),
            ("l2", f"wk,{_key(LAST)},{_key(THIS)}"),
            ("l8", f"wk,{_key(BEFORE)},{_key(LAST)},{_key(THIS)}"),
            ("today", "c,2026-11-23,2026-11-23"),
            ("d2", "c,2026-11-22,2026-11-23"),
            ("d7", "c,2026-11-17,2026-11-23"),
            ("all", "all"),
            ("c,2026-11-01,", "c,2026-11-01,"),
            (f"wk,{_key(LAST)}", f"wk,{_key(LAST)}"),
        ],
    )
    def test_a_range_as_it_stands_now(
        self, service: AddressService, written: str, range_: str
    ) -> None:
        found = service.address(f"t={written}", fix_time=True, now=NOW)

        assert found.address == f"#dash/t={range_}&by=project&m=cost.sum&col=none"

    def test_unasked_a_range_stays_as_written(self, service: AddressService) -> None:
        assert service.address("t=qw", now=NOW).address.startswith("#dash/t=qw&")


class TestEntry:
    def test_a_projects_its_path_by_its_sessions_and_the_weeks_of_its_calls(
        self, service: AddressService, worked: Record
    ) -> None:
        project = worked.project.id
        weeks = f"{_key(datetime(2026, 11, 5, 10, tzinfo=UTC))},{_key(THIS - timedelta(days=7))}"

        found = service.address(f"f=project:{project}")

        assert found.address == (
            f"#dash/t=wk,{weeks}&by=psession&m=cost.sum&m=misses.sum"
            f"&dr=project:{project}@project&col=none&f=project:{project}"
        )
        assert found.notes == ()

    def test_a_pilot_sessions_with_its_project_above_it(
        self, service: AddressService, worked: Record
    ) -> None:
        project, work = worked.project.id, worked.work.id

        found = service.address(f"#dash/f=psession:{work}")

        assert found.address == (
            f"#dash/t=wk,{_key(datetime(2026, 11, 5, 10, tzinfo=UTC))}&by=pturn"
            f"&m=cost.sum&m=misses.sum&dr=project:{project}@project"
            f"&dr=psession:{work}@psession&col=none&f=psession:{work}"
        )

    def test_a_work_unit_kinds_with_the_units_of_the_kinds_above_it(
        self, service: AddressService, session: DbSession, worked: Record
    ) -> None:
        units = labelled(session, worked)
        menu, course = units.menu.id, units.course.id
        project = worked.project.id

        found = service.address(f"f=course:{course}")

        assert found.address == (
            f"#dash/t=wk,{_key(datetime(2026, 11, 5, 10, tzinfo=UTC))}&by=dish"
            f"&m=cost.sum&m=misses.sum&dr=project:{project}@project"
            f"&dr=menu:{menu}@menu&dr=course:{course}@course&col=none"
            f"&f=course:{course}"
        )
        assert found.notes == ()

    def test_a_unit_of_the_widest_kinds_with_its_project_above_it(
        self, service: AddressService, session: DbSession, worked: Record
    ) -> None:
        menu, project = labelled(session, worked).menu.id, worked.project.id

        found = service.address(f"f=menu:{menu}")

        assert found.address == (
            f"#dash/t=wk,{_key(datetime(2026, 11, 5, 10, tzinfo=UTC))}&by=course"
            f"&m=cost.sum&m=misses.sum&dr=project:{project}@project"
            f"&dr=menu:{menu}@menu&col=none&f=menu:{menu}"
        )

    def test_a_unit_whose_calls_lie_partly_in_no_project_names_none_above_it(
        self, service: AddressService, session: DbSession, worked: Record
    ) -> None:
        # A level on the project would leave the loose thread's Call out.
        menu = labelled(session, worked).menu.id
        launch = transcripts.launch(session, worked.loose, work_unit_id=menu)
        worked.calls[-1].launch_id = launch.id
        session.flush()

        found = service.address(f"f=menu:{menu}")

        assert "&dr=project:" not in found.address
        assert f"&dr=menu:{menu}@menu&" in found.address

    def test_a_projects_by_the_widest_kind_where_it_holds_a_unit_of_it(
        self, service: AddressService, session: DbSession, worked: Record
    ) -> None:
        labelled(session, worked)
        project = worked.project.id
        weeks = f"{_key(datetime(2026, 11, 5, 10, tzinfo=UTC))},{_key(THIS - timedelta(days=7))}"

        found = service.address(f"f=project:{project}")

        assert found.address == (
            f"#dash/t=wk,{weeks}&by=menu&m=cost.sum&m=misses.sum"
            f"&dr=project:{project}@project&col=none&f=project:{project}"
        )

    def test_a_kinds_three_below_the_widest_reads_under_its_bound(
        self, service: AddressService, session: DbSession
    ) -> None:
        kinds(session)
        declared(session, models.WorkUnitKind, "garnish")
        session.add(models.WorkUnitKindNesting(inner_code="garnish", outer_code=DISH))
        session.flush()
        garnish = work_unit(session, "kitchen|Parsley", "garnish").id

        found = service.address(f"f=garnish:{garnish}")

        assert found.address == (
            "#dash/t=all&by=conversation&m=cost.sum&m=misses.sum"
            f"&dr=garnish:{garnish}@garnish&col=none&f=garnish:{garnish}"
        )

    def test_its_read_runs_under_the_engines_bounds(
        self, service: AddressService, session: DbSession, worked: Record
    ) -> None:
        with sent(session) as statements:
            service.address(f"f=project:{worked.project.id}")

        reads = [
            at
            for at, one in enumerate(statements)
            if one == "SET TRANSACTION READ ONLY"
        ]
        assert len(reads) == 2
        known, entry = reads
        assert statements[known + 1].startswith("SELECT projects.id")
        assert statements[known + 2].startswith("ROLLBACK")
        assert statements[entry + 1].startswith("SELECT DISTINCT")
        assert statements[entry + 2].startswith("ROLLBACK")

    def test_one_the_record_holds_nothing_of_takes_all_time(
        self, service: AddressService, project_session: models.Session
    ) -> None:
        key = project_session.id

        found = service.address(f"f=psession:{key}")

        assert found.address == (
            f"#dash/t=all&by=pturn&m=cost.sum&m=misses.sum"
            f"&dr=psession:{key}@psession&col=none&f=psession:{key}"
        )
        assert found.notes == (
            "f=psession: it has no calls yet, so the view takes all time.",
        )

    def test_a_focus_with_more_beside_it_is_no_entry(
        self, service: AddressService, project: Project
    ) -> None:
        key = project.id

        assert service.address(f"f=project:{key}&t=all").address == (
            f"#dash/t=all&by=project&m=cost.sum&col=none&f=project:{key}"
        )

    def test_one_that_is_no_focus_is_refused(self, service: AddressService) -> None:
        with pytest.raises(StateRefusedException):
            service.address("f=slice:x")

    def test_a_key_no_thing_has_is_refused_with_the_nearest(
        self, service: AddressService, worked: Record
    ) -> None:
        written = str(worked.work.id)
        near = written[:-1] + ("0" if written[-1] != "0" else "1")

        with pytest.raises(StateRefusedException) as refused:
            service.address(f"f=psession:{near}&t=all")

        assert refused.value.message.splitlines() == [
            "Cannot read the view because its state has 1 fault.",
            f'- f=psession:{near}: no Pilot session has the key "{near}". '
            f'Did you mean "{written}"?',
            "A focus reads f=<dimension>:<key>, as in f=project:<id>.",
        ]


ANSWERS: dict[str, Callable[[ServiceContainer, Record, str], object]] = {
    "rows": lambda held, worked, entry: held.rows_service().rows(entry, now=NOW),
    "items": lambda held, worked, entry: held.items_service().items(entry, now=NOW),
    "calls": lambda held, worked, entry: held.items_service().calls(
        entry, worked.thread.id, now=NOW
    ),
    "values": lambda held, worked, entry: held.counts_service().values(
        entry, "psession", now=NOW
    ),
    "reading": lambda held, worked, entry: held.reader_service().batch(
        entry, worked.thread.id
    ),
}


class TestOneDeadline:
    """An answer whose state is an entry runs its read in what the entry's
    read left of the engine's timeout, so that the two together stay within
    it, and within what the proxies in front of `/api/` wait."""

    @pytest.fixture
    def entry_taking_the_timeout(
        self, container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        container.dashboard_bounds.override(
            providers.Object(Bounds(timeout_seconds=0.5, at_once=2, pool=5))
        )
        entry = AddressService.entry

        def slow(*args: Any, **kwargs: Any) -> Checked:
            filled = entry(*args, **kwargs)
            time.sleep(0.6)
            return filled

        monkeypatch.setattr(AddressService, "entry", slow)

    @pytest.mark.usefixtures("entry_taking_the_timeout", "readings_service")
    @pytest.mark.parametrize("answer", ANSWERS)
    def test_its_read_is_refused_once_the_entrys_took_the_timeout(
        self, container: ServiceContainer, worked: Record, answer: str
    ) -> None:
        with pytest.raises(QueryRefusedException) as refused:
            ANSWERS[answer](container, worked, f"f=project:{worked.project.id}")

        assert refused.value.reason == "timeout"


class TestParents:
    def test_the_parts_above_one_outermost_first(self, held: Catalogue) -> None:
        assert parents(held, "project") == []
        assert parents(held, "psession") == ["project"]
        assert parents(held, "pturn") == ["project", "psession"]

    def test_none_above_a_part_two_name_as_their_next(self, held: Catalogue) -> None:
        assert parents(held, "conversation") == []

    def test_the_project_above_its_sessions_and_the_widest_kind_alike(
        self, session: DbSession
    ) -> None:
        kinds(session)
        index = catalogue(session)

        assert parents(index, "psession") == ["project"]
        assert parents(index, "menu") == ["project"]

    def test_the_project_alone_above_the_widest_of_kinds_that_sit_in_each_other(
        self, session: DbSession
    ) -> None:
        kinds(session)
        session.add(models.WorkUnitKindNesting(inner_code="menu", outer_code="course"))
        session.flush()
        index = catalogue(session)

        widest = index.dimension("project").next_held

        assert widest is not None
        assert parents(index, widest) == ["project"]

    def test_a_work_unit_kinds_are_the_kinds_it_sits_in_by_the_drill(
        self, session: DbSession
    ) -> None:
        kinds(session)
        index = catalogue(session)

        assert parents(index, "course") == ["project", "menu"]
        assert parents(index, "dish") == ["project", "menu", "course"]
