"""What Core keeps of what each app tells of itself. Who may tell it over the API is in
`tests/api/test_apps.py`."""

from datetime import UTC, datetime, timedelta

import pytest
from pilot_core_client.apps import AppSchema
from sqlalchemy.orm import Session

from app.models import PilotApp
from app.services.apps_service import AppsService
from app.services.container import ServiceContainer


@pytest.fixture
def apps_service(container: ServiceContainer) -> AppsService:
    service: AppsService = container.apps_service()
    return service


class TestApps:
    def test_each_of_the_list_is_there_before_it_told_anything(
        self, apps_service: AppsService
    ) -> None:
        assert apps_service.apps() == [
            AppSchema(name="core", told=None),
            AppSchema(name="projects", told=None),
        ]

    def test_what_one_told_stands_as_it_was_told_however_long_ago(
        self, apps_service: AppsService, session: Session
    ) -> None:
        at = datetime.now(UTC) - timedelta(days=3)
        session.add(PilotApp(name="projects", without_trouble_seconds=720, told_at=at))
        session.flush()

        core, projects = apps_service.apps()

        assert core.told is None
        assert projects.told is not None
        assert (projects.told.at, projects.told.without_trouble_seconds) == (at, 720)

    def test_one_that_is_no_more_on_the_list_is_not_there(
        self, apps_service: AppsService, session: Session
    ) -> None:
        session.add(
            PilotApp(
                name="ships", without_trouble_seconds=720, told_at=datetime.now(UTC)
            )
        )
        session.flush()

        assert [app.name for app in apps_service.apps()] == ["core", "projects"]


class TestKeep:
    def test_what_an_app_tells_takes_the_place_of_what_it_told_before(
        self, apps_service: AppsService
    ) -> None:
        apps_service.keep("projects", 720)
        _, before = apps_service.apps()

        apps_service.keep("projects", 0)

        core, after = apps_service.apps()
        assert core.told is None
        assert before.told is not None and after.told is not None
        assert before.told.without_trouble_seconds == 720
        assert after.told.without_trouble_seconds == 0
        assert before.told.at < after.told.at
        assert abs(datetime.now(UTC) - after.told.at) < timedelta(minutes=1)
