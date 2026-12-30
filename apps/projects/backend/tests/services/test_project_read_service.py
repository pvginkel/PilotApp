"""One project with its open work, as an app reads it: what the answer of a call has is
`tests/api/external/test_projects_one.py`'s."""

import pytest
from sqlalchemy.orm import Session

from app.exceptions import RecordNotFoundException
from app.models import User
from app.models.reference import SessionState
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer
from app.services.work_now import WorkState
from tests.support.working_on import Camp


@pytest.fixture
def camp(container: ServiceContainer, session: Session, person: User) -> Camp:
    return Camp(container, session)


class TestAt:
    def test_its_open_work_in_timeline_order_and_no_other_projects(
        self, container: ServiceContainer, camp: Camp
    ) -> None:
        stopped = camp.worker(SessionState.STOPPED)
        done = camp.worker()
        camp.ended(done)
        camp.own("notice", "The lake", "# The lake\n\nIt froze over.\n")
        runs = camp.worker()
        made = container.test_data_service().project(
            InventedProjectCreateSchema(name="Harbour", members=["ada"])
        )
        assert camp.project.slug is not None and made.slug is not None

        read = container.project_read_service().at(camp.project.slug)

        assert read.one.project is camp.project
        assert [(now.item.id, now.state) for now in read.work] == [
            (stopped.id, WorkState.STOPPED),
            (runs.id, WorkState.RUNNING),
        ]
        assert container.project_read_service().at(made.slug).work == ()

    def test_an_address_that_no_project_is_at(
        self, container: ServiceContainer
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Project harbour"):
            container.project_read_service().at("harbour")
