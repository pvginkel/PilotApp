"""The fixtures the dashboard store service's tests share."""

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from app.models import SavedView
from app.models.reference import Origin
from app.services.container import ServiceContainer
from app.services.dashboard_store_service import DashboardStoreService
from tests.services.dashboard_store_service.support import EARLIER, LARDER, PANTRY


@pytest.fixture
def service(container: ServiceContainer) -> DashboardStoreService:
    return container.dashboard_store_service()


@pytest.fixture
def stored(session: DbSession, service: DashboardStoreService) -> None:
    """No saved view but the workflow's two, loaded earlier."""
    session.execute(delete(SavedView))
    service.load_views(Origin.WORKFLOW, (PANTRY, LARDER), EARLIER)
