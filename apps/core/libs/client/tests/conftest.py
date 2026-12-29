"""The fixtures of the package's suite."""

import pytest

from pilot_core_client.tokens import TokenCheck
from tests.realm import Realm


@pytest.fixture(scope="session")
def realm() -> Realm:
    return Realm()


@pytest.fixture
def check(realm: Realm) -> TokenCheck:
    """The check by what Core gives for the realm."""
    made = TokenCheck()
    made.use(realm.check_with())
    return made
