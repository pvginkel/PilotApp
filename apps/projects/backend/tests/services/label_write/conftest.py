"""The fixtures the label write's tests share."""

import pytest

from app.services.container import ServiceContainer
from app.services.publication_service import PublicationService
from tests.support.vocabularies import vocabularies


@pytest.fixture
def publications(container: ServiceContainer) -> PublicationService:
    container.vocabulary_service().declare(vocabularies())
    return container.publication_service()
