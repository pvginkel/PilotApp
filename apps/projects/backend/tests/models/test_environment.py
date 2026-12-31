"""Environment: what a row must hold."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session as DbSession

from app.models import Environment
from app.models.reference import EnvironmentUse
from tests.support.database import violated_constraint
from tests.support.environments import reported_environment

CREATED_AT = datetime(2026, 10, 24, 9, 30, tzinfo=UTC)


def _own(**overrides: object) -> Environment:
    """An environment Pilot created from a repository for its pool."""
    values: dict[str, object] = {
        "id": "pvginkel-example-3f9a2c",
        "name": "example",
        "exempt": False,
        "use_code": EnvironmentUse.POOL,
        "server_created_at": CREATED_AT,
        "repo": "pvginkel/Example",
    }
    values.update(overrides)
    return Environment(**values)


class TestEnvironment:
    def test_one_pilot_did_not_create_has_no_use_no_repository_and_no_deadline(
        self, session: DbSession
    ) -> None:
        environment = reported_environment(session)
        session.expire(environment)

        assert environment.use_code is None
        assert environment.server_created_at is None
        assert environment.repo is None
        assert environment.delete_due_at is None

    def test_one_pilot_did_not_create_holds_the_repository_reported(
        self, session: DbSession
    ) -> None:
        """DB 644: any other has the `repo` the controller last reported for
        it (decision 95)."""
        environment = reported_environment(session)
        environment.repo = "example/Downloads"
        session.flush()
        session.expire(environment)

        assert (environment.use_code, environment.repo) == (None, "example/Downloads")

    def test_pilots_own_holds_its_use_its_repository_and_its_delete_deadline(
        self, session: DbSession
    ) -> None:
        own = _own(delete_due_at=CREATED_AT + timedelta(days=7))
        session.add(own)
        session.flush()
        session.expire(own)

        assert own.use_code == EnvironmentUse.POOL
        assert own.server_created_at == CREATED_AT
        assert own.repo == "pvginkel/Example"
        assert own.delete_due_at == CREATED_AT + timedelta(days=7)

    def test_pilots_own_was_created_from_a_repository(self, session: DbSession) -> None:
        session.add(_own(repo=None))

        assert violated_constraint(session) == "ck_environments_repo"

    def test_only_pilots_own_has_a_use(self, session: DbSession) -> None:
        session.add(_own(server_created_at=None))

        assert violated_constraint(session) == "ck_environments_repo"

    def test_only_pilots_own_has_a_delete_deadline(
        self, session: DbSession, environment: Environment
    ) -> None:
        environment.delete_due_at = CREATED_AT

        assert violated_constraint(session) == "ck_environments_delete_due_at"

    def test_the_store_is_pilots_own_with_no_use_and_no_delete_deadline(
        self, session: DbSession
    ) -> None:
        """Its Store Update names it; and only the pool's is ever deleted
        (DB 242)."""
        store = _own(use_code=None)
        session.add(store)
        session.flush()

        store.delete_due_at = CREATED_AT

        assert violated_constraint(session) == "ck_environments_delete_due_at"
