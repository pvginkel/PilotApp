"""Where a row of a view leads (F150.17): the view a click on it gives, as
the page's click rules it, each one the engine reads back as written.

The record is `tests.support.dashboard.record`'s."""

import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.address import AddressService
from app.dashboard.drill import drilled, read_in
from app.dashboard.state import PREFIX, State, Value, write
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.support.dashboard import Record, record
from tests.support.transcripts import OPUS, SONNET


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def addresses(container: ServiceContainer) -> AddressService:
    return container.address_service()


def _drilled(addresses: AddressService, written: str, value: Value) -> str | None:
    """The address a click on the row of `value` gives in the view `written`,
    checked as read back."""
    view = addresses.view(written)
    found = drilled(view.address.state, view.catalogue, value)
    return None if found is None else _read_back(addresses, found)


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
        assert _drilled(addresses, f"t=all&by=psession&{shown}", worked.work.id) == (
            f"#dash/t=all&by=pturn&m=cost.sum&dr=psession:{worked.work.id}@{asked}"
            "&col=none"
        )

    def test_a_table_stays_a_table(
        self, addresses: AddressService, worked: Record
    ) -> None:
        assert _drilled(addresses, "t=all&p=table", worked.project.id) == (
            f"#dash/t=all&by=psession&p=table&m=cost.sum&dr=project:"
            f"{worked.project.id}@project&col=none"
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
