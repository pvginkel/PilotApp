"""Where a row of a view leads (F150.17): the view a click on it gives, as
the page's click rules it, each one the engine reads back as written; and
what a project's row opens, the widest kind of work where the project holds
a unit of it in the view's time.

The record is `tests.support.dashboard.record`'s."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.address import AddressService
from app.dashboard.drill import drilled, opening, read_in, rows_opening, timed
from app.dashboard.planner import Plan, Window, plan, series_plan
from app.dashboard.state import PREFIX, State, Value, write
from app.models import Call, Launch, Project, User
from app.services.container import ServiceContainer
from tests.support import transcripts
from tests.support.adoption import adopted_project
from tests.support.dashboard import (
    Labelled,
    Record,
    catalogue,
    labelled,
    named,
    read,
    record,
    sent,
)
from tests.support.labels import DISH, declared, kinds, work_unit
from tests.support.transcripts import OPUS, SONNET, STARTED


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def addresses(container: ServiceContainer) -> AddressService:
    return container.address_service()


@pytest.fixture
def kitchen(session: DbSession, worked: Record) -> Labelled:
    return labelled(session, worked)


def _drilled(addresses: AddressService, written: str, value: Value) -> str | None:
    """The address a click on the row of `value` gives in the view `written`,
    checked as read back."""
    view = addresses.view(written)
    state, held = view.address.state, view.catalogue
    found = plan(state, held, view.weeks, datetime.now(UTC))
    if state.presentation in ("order", "time"):
        found = series_plan(state, held, view.weeks, datetime.now(UTC))
    opens = rows_opening(addresses.db, held, found, state.levels, [value]).row(
        found.by, value, state.levels
    )
    led = drilled(state, held, value, opens)
    return None if led is None else _read_back(addresses, led)


def _read_back(addresses: AddressService, state: State) -> str:
    written = PREFIX + write(state)
    assert addresses.address(written).address == written
    return written


@pytest.mark.usefixtures("worked")
class TestAPartsRow:
    def test_is_a_level_pushed_the_by_one_level_down(
        self, addresses: AddressService, worked: Record
    ) -> None:
        project = worked.project.id

        assert _drilled(
            addresses,
            f"t=all&by=project&o=asc,label&d=items&sel={project}&f=project:{project}",
            project,
        ) == (
            f"#dash/t=all&by=psession&m=cost.sum&dr=project:{project}@project"
            f"&col=none&d=items&f=project:{project}"
        )

    def test_the_row_with_none_moves_to_its_own_next(
        self, addresses: AddressService
    ) -> None:
        assert _drilled(addresses, "t=all&by=project", None) == (
            "#dash/t=all&by=sitting&m=cost.sum&dr=project:~@project&col=none"
        )

    def test_a_level_of_its_dimension_held_is_replaced_with_those_under_it(
        self, addresses: AddressService, worked: Record
    ) -> None:
        other = uuid.uuid4()

        assert _drilled(
            addresses,
            f"t=all&by=project&dr=project:{other}@project"
            f"&dr=psession:{worked.work.id}@psession",
            worked.project.id,
        ) == (
            f"#dash/t=all&by=psession&m=cost.sum&dr=project:{worked.project.id}"
            "@project&col=none"
        )

    @pytest.mark.parametrize(
        ("shown", "asked"), [("p=order", "session_start"), ("p=time,day", "day")]
    )
    def test_from_a_series_lands_on_rows_keeping_what_was_asked(
        self, addresses: AddressService, worked: Record, shown: str, asked: str
    ) -> None:
        view = addresses.view(f"t=all&by=psession&{shown}")

        found = drilled(view.address.state, view.catalogue, worked.work.id, "pturn")

        assert found is not None
        assert _read_back(addresses, found) == (
            f"#dash/t=all&by=pturn&m=cost.sum&dr=psession:{worked.work.id}@{asked}"
            "&col=none"
        )

    def test_over_time_a_row_opens_no_by(
        self, addresses: AddressService, worked: Record
    ) -> None:
        assert _drilled(addresses, "t=all&p=time,day", worked.project.id) is None

    def test_a_table_stays_a_table(
        self, addresses: AddressService, worked: Record
    ) -> None:
        assert _drilled(addresses, "t=all&p=table", worked.project.id) == (
            f"#dash/t=all&by=psession&p=table&m=cost.sum&dr=project:"
            f"{worked.project.id}@project&col=none"
        )


@pytest.mark.usefixtures("worked")
class TestAPointOverTime:
    def _timed(self, addresses: AddressService, written: str, value: Value) -> str:
        view = addresses.view(written)
        return _read_back(addresses, timed(view.address.state, view.catalogue, value))

    @pytest.mark.parametrize(
        ("grain", "value", "time", "finer"),
        [
            (
                "qweek",
                datetime(2026, 11, 12, 10, tzinfo=UTC),
                "wk,2026-11-12T10%3A00%3A00Z",
                "day",
            ),
            ("day", date(2026, 11, 12), "c,2026-11-12,2026-11-12", "hod"),
        ],
    )
    def test_a_weeks_or_a_days_is_the_time_and_the_grain_steps_down(
        self,
        addresses: AddressService,
        worked: Record,
        grain: str,
        value: Value,
        time: str,
        finer: str,
    ) -> None:
        project = worked.project.id
        kept = f"dr=project:{project}@project&c=model:{SONNET}"

        assert self._timed(
            addresses, f"t=all&by=model&p=time,{grain}&{kept}", value
        ) == (f"#dash/t={time}&by=model&p=time,{finer}&m=cost.sum&{kept}&col=none")

    @pytest.mark.parametrize(("grain", "value"), [("weekday", 4), ("hod", 10)])
    def test_a_weekdays_or_an_hours_is_a_chip_in_rows(
        self, addresses: AddressService, grain: str, value: int
    ) -> None:
        assert self._timed(
            addresses,
            f"t=all&by=model&p=time,{grain}&c={grain}:1&c=~{grain}:2",
            value,
        ) == (
            f"#dash/t=all&by=model&m=cost.sum&c=~{grain}:2&c={grain}:{value}&col=none"
        )

    @pytest.mark.parametrize(
        ("grain", "value"), [("day", date(2026, 11, 12)), ("hod", 10)]
    )
    def test_it_lets_the_sort_the_selection_and_the_window_go(
        self, addresses: AddressService, worked: Record, grain: str, value: Value
    ) -> None:
        gone = (
            f"o=asc,label&sel=~&ig=conversation&it=conversation,{worked.thread.id}"
            f"&call={worked.calls[0].id}&z=1,2"
        )
        shown = f"t=all&p=time,{grain}&rel=1&d=items"

        assert self._timed(addresses, f"{shown}&{gone}", value) == self._timed(
            addresses, shown, value
        )


@pytest.mark.usefixtures("worked")
class TestAnAttributesRow:
    def test_is_a_chip_in_place_of_a_plain_one_on_it(
        self, addresses: AddressService
    ) -> None:
        assert _drilled(
            addresses,
            f"t=all&by=model&c=model:{SONNET}&c=!model:~&c=~model:{SONNET}",
            OPUS,
        ) == (
            f"#dash/t=all&by=project&m=cost.sum&c=!model:~&c=~model:{SONNET}"
            f"&c=model:{OPUS}&col=none"
        )

    def test_moves_to_the_parts_level_under_the_drill(
        self, addresses: AddressService, worked: Record
    ) -> None:
        project = worked.project.id

        assert _drilled(
            addresses, f"t=all&by=model&dr=project:{project}@project", None
        ) == (
            f"#dash/t=all&by=psession&m=cost.sum&dr=project:{project}@project"
            "&c=model:~&col=none"
        )

    def test_moves_to_its_own_next_where_it_has_one(
        self, addresses: AddressService
    ) -> None:
        assert _drilled(addresses, "t=all&by=work_type", "work") == (
            "#dash/t=all&by=psession&m=cost.sum&c=work_type:work&col=none"
        )


@pytest.mark.usefixtures("worked")
class TestACallsRow:
    def test_drills_into_no_level(
        self, addresses: AddressService, worked: Record
    ) -> None:
        assert _drilled(addresses, "t=all&by=call", worked.calls[0].id) is None

    def test_opens_the_reader_on_its_conversation_the_call_selected(
        self, addresses: AddressService, worked: Record
    ) -> None:
        call = worked.calls[0]
        state = addresses.view("t=all&by=call&o=asc,label").address.state

        assert _read_back(addresses, read_in(state, call.id, worked.thread.id)) == (
            f"#dash/t=all&by=call&m=cost.sum&col=none&o=asc,label&d=items"
            f"&sel={call.id}&it=conversation,{worked.thread.id}&call={call.id}"
        )

    def test_one_with_no_conversation_opens_the_drawer_on_its_calls(
        self, addresses: AddressService
    ) -> None:
        state = addresses.view("t=all&by=call").address.state

        assert _read_back(addresses, read_in(state, None, None)) == (
            "#dash/t=all&by=call&m=cost.sum&col=none&d=items&sel=~&ig=call"
        )


DAY = timedelta(days=1)


def _held(db: DbSession, within: Window, *projects: uuid.UUID) -> dict[Value, str]:
    """What the row of each of `projects` opens in the window `within`."""
    opens = opening(
        db, catalogue(db), within, [("project", project) for project in projects]
    )
    found = {project: opens.below("project", project) for project in projects}
    return {project: part for project, part in found.items() if part is not None}


@pytest.mark.usefixtures("kitchen")
class TestAProjectsRow:
    """What it opens: the labels hold the project's one menu, the widest kind,
    in whose course the work item's Launch ran, all its Calls on one day."""

    def test_opens_the_widest_kind_where_the_project_holds_a_unit_of_it(
        self, addresses: AddressService, worked: Record
    ) -> None:
        project = worked.project.id

        assert _drilled(addresses, "t=all&by=project", project) == (
            f"#dash/t=all&by=menu&m=cost.sum&dr=project:{project}@project&col=none"
        )
        assert _drilled(addresses, "t=all&by=project", None) == (
            "#dash/t=all&by=sitting&m=cost.sum&dr=project:~@project&col=none"
        )

    @pytest.mark.parametrize(
        ("within", "opened"),
        [
            (None, "menu"),
            (((STARTED, STARTED + DAY),), "menu"),
            (
                ((STARTED - DAY, STARTED), (STARTED + timedelta(minutes=2), None)),
                "menu",
            ),
            # The work item's Launch ran before it, and the chat's Turn in it.
            (((STARTED + timedelta(hours=1), STARTED + DAY),), "psession"),
            ((), "psession"),
        ],
        ids=["all-time", "its-day", "one-of-two-spans", "after-its-calls", "no-time"],
    )
    def test_opens_it_only_in_a_time_a_call_of_its_units_lies_in(
        self, session: DbSession, worked: Record, within: Window, opened: str
    ) -> None:
        assert _held(session, within, worked.project.id) == {worked.project.id: opened}

    def test_each_project_opens_its_own(
        self, session: DbSession, person: User, worked: Record
    ) -> None:
        other = Project(
            name="Bakery",
            number=9,
            state_code=worked.project.state_code,
            created_by_user_id=person.id,
        )
        session.add(other)
        session.flush()

        assert _held(session, None, other.id, worked.project.id) == {
            other.id: "psession",
            worked.project.id: "menu",
        }

    @pytest.mark.parametrize(
        "scope", ["c=source:chat", "c=!menu:{menu}", "c=@items,gt,900,cost.sum.call"]
    )
    def test_what_the_views_chips_keep_changes_nothing(
        self, addresses: AddressService, worked: Record, kitchen: Labelled, scope: str
    ) -> None:
        project = worked.project.id
        chip = scope.format(menu=kitchen.menu.id)

        found = _drilled(addresses, f"t=all&by=project&{chip}", project)

        assert found is not None
        assert found.startswith("#dash/t=all&by=menu&")

    def test_an_attributes_row_under_the_project_opens_the_same(
        self, addresses: AddressService, worked: Record
    ) -> None:
        under = f"by=model&dr=project:{worked.project.id}@project"

        in_all = _drilled(addresses, f"t=all&{under}", OPUS)
        later = _drilled(addresses, f"t=c,2026-11-14,&{under}", OPUS)

        assert in_all is not None and later is not None
        assert "&by=menu&" in in_all
        assert "&by=psession&" in later

    def test_a_launch_that_made_no_call_holds_none(
        self, session: DbSession, worked: Record
    ) -> None:
        for call in worked.calls:
            call.launch_id = None
        session.flush()

        assert _held(session, None, worked.project.id) == {
            worked.project.id: "psession"
        }

    def test_a_sub_agents_call_is_its_launchs(
        self, session: DbSession, worked: Record
    ) -> None:
        for call in worked.calls[:3]:
            call.launch_id = None
        session.flush()

        assert _held(session, None, worked.project.id) == {worked.project.id: "menu"}

    def test_a_unit_below_the_widest_in_none_of_it_holds_none(
        self, session: DbSession, worked: Record
    ) -> None:
        launch = session.get_one(Launch, worked.calls[0].launch_id)
        launch.work_unit_id = work_unit(session, "kitchen|Crumbs", DISH).id
        session.flush()

        assert _held(session, None, worked.project.id) == {
            worked.project.id: "psession"
        }

    def test_an_adopted_projects_thread_no_session_ran_holds_its_units(
        self, session: DbSession, service_user: User, worked: Record
    ) -> None:
        """Its Launch has no Session, so the project is its thread's; and what
        the Launches say is what the Calls' own project and unit say."""
        launch = transcripts.launch(
            session, worked.loose, work_unit_id=work_unit(session, "kitchen|Lunch").id
        )
        adopted = adopted_project(session, service_user)
        worked.loose.adopted_project_id = adopted.id
        by_hand = session.get_one(Call, worked.calls[-1].id)
        by_hand.launch_id = launch.id
        session.flush()

        assert _held(session, None, worked.project.id, adopted.id) == {
            worked.project.id: "menu",
            adopted.id: "menu",
        }
        held = catalogue(session)
        calls = read(session, held, "call", *named(held, "project", "menu"))
        assert {project for project, menu in calls if menu is not None} == {
            worked.project.id,
            adopted.id,
        }

    def test_it_is_read_once_and_only_where_a_row_may_hold_one(
        self, session: DbSession, addresses: AddressService, worked: Record
    ) -> None:
        def read_for(by: str, *values: Value) -> list[str]:
            view = addresses.view(f"t=all&by={by}")
            found: Plan = plan(
                view.address.state, view.catalogue, view.weeks, datetime.now(UTC)
            )
            with sent(session) as statements:
                rows_opening(session, view.catalogue, found, (), values)
            return statements

        assert read_for("psession", worked.work.id) == []
        assert read_for("project", None) == []
        assert len(read_for("project", None, worked.project.id, uuid.uuid4())) == 1


class TestTheWidestKind:
    def test_with_none_declared_a_project_opens_its_sessions(
        self, session: DbSession, worked: Record
    ) -> None:
        with sent(session) as statements:
            held = catalogue(session)
            statements.clear()
            opens = opening(session, held, None, [("project", worked.project.id)])

        assert statements == []
        assert opens.below("project", worked.project.id) == "psession"

    def test_is_the_one_the_most_kinds_sit_in_wherever_it_is_listed(
        self, session: DbSession
    ) -> None:
        # An errand, listed first, holds no other kind; a menu holds two.
        declared(session, models.WorkUnitKind, "errand")
        kinds(session)

        assert catalogue(session).dimension("project").next_held == "menu"

    def test_is_one_the_labeller_still_declares(self, session: DbSession) -> None:
        kinds(session)
        session.get_one(models.WorkUnitKind, "menu").position = None
        session.flush()

        assert catalogue(session).dimension("project").next_held == "course"
