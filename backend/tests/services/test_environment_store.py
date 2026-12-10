"""The store's resolution: the record's store, else the setting's (F170.2;
DB 645); and which Sessions are in it, to the store's acts (DB decision
96)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.app_config import AppSettings
from app.models import Environment, Project
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.environment_service import GONE
from app.services.environment_store import EnvironmentStore, recorded_store
from tests.support.environments import pool_environment, store_environment

RECORDED = "example-store-1"
SETTING = "example-store-2"
LOST = "example-store-3"


class TestRecordedStore:
    def test_the_store_of_use_store_not_gone(self, session: DbSession) -> None:
        store_environment(session, RECORDED)

        assert recorded_store(session) == RECORDED

    def test_none_while_the_record_names_none(self, session: DbSession) -> None:
        pool_environment(session)

        assert recorded_store(session) is None

    def test_a_store_gone_is_not_named(self, session: DbSession) -> None:
        store_environment(session, RECORDED, state=GONE)

        assert recorded_store(session) is None

    def test_a_store_no_report_has_reached_is_named(self, session: DbSession) -> None:
        store_environment(session, RECORDED, state=None, seen=False)

        assert recorded_store(session) == RECORDED


class TestEnvironmentStore:
    def test_the_records_store_whatever_the_setting(self, session: DbSession) -> None:
        store_environment(session, RECORDED)

        assert EnvironmentStore(SETTING).store_id(session) == RECORDED

    def test_the_settings_store_while_the_record_names_none(
        self, session: DbSession
    ) -> None:
        store_environment(session, RECORDED, state=GONE)
        pool_environment(session)

        assert EnvironmentStore(SETTING).store_id(session) == SETTING

    def test_with_neither_there_is_no_store(self, session: DbSession) -> None:
        pool_environment(session)

        assert EnvironmentStore("").store_id(session) is None

    def test_a_store_recorded_after_its_construction_is_read(
        self, session: DbSession
    ) -> None:
        stores = EnvironmentStore(SETTING)
        assert stores.store_id(session) == SETTING

        store_environment(session, RECORDED)

        assert stores.store_id(session) == RECORDED

    def test_the_containers_falls_back_on_store_environment_id(
        self, session: DbSession
    ) -> None:
        container = ServiceContainer()
        container.app_config.override(AppSettings(store_environment_id=SETTING))

        assert container.environment_store().store_id(session) == SETTING

    def test_both_the_records_store_and_the_settings_are_a_store(
        self, session: DbSession
    ) -> None:
        store_environment(session, RECORDED)
        stores = EnvironmentStore(SETTING)

        assert stores.is_a_store(session, RECORDED)
        assert stores.is_a_store(session, SETTING)
        assert not stores.is_a_store(session, "example-env-3")


class TestReplaced:
    """The store a create replaces: the setting's (DB 647)."""

    def test_it_is_the_settings_store(self) -> None:
        assert EnvironmentStore(SETTING).replaced(RECORDED) == SETTING

    def test_with_no_setting_it_replaces_none(self) -> None:
        assert EnvironmentStore("").replaced(RECORDED) is None

    def test_the_store_it_created_it_never_replaces(self) -> None:
        assert EnvironmentStore(SETTING).replaced(SETTING) is None


def _session(
    db: DbSession, project: Project, kind: str, env_id: str | None
) -> AgentSession:
    run = AgentSession(
        project_id=project.id,
        environment_id=env_id,
        kind_code=kind,
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(run)
    db.flush()
    return run


def _in_store(
    db: DbSession, container: ServiceContainer, stores: EnvironmentStore
) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(AgentSession.id).where(stores.in_store(container.session_uses()))
        )
    )


class TestInStore:
    """A Session is in the store by where it runs, every Environment that is
    or was the store; one that holds none by where its use starts (DB
    decision 96; design 7 decision 8)."""

    def test_it_runs_in_the_records_store_the_settings_or_one_the_record_lost(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        """The hand-made store's row has no use (F170.2); a store the record
        named and lost keeps its Sessions when a create records another
        (P-558)."""
        store_environment(session, RECORDED)
        session.add(Environment(id=SETTING, name="Hand-made", exempt=True))
        store_environment(session, LOST, name="pilot-store-lost", state=GONE)
        recorded = _session(session, project, "job", RECORDED)
        hand_made = _session(session, project, "chat", SETTING)
        lost = _session(session, project, "conversation", LOST)
        _session(session, project, "work", pool_environment(session).id)

        assert _in_store(session, container, EnvironmentStore(SETTING)) == {
            recorded.id,
            hand_made.id,
            lost.id,
        }

    def test_with_no_setting_an_environment_of_no_use_is_none_of_it(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        session.add(Environment(id=SETTING, name="Hand-made", exempt=True))
        session.flush()
        _session(session, project, "job", SETTING)

        assert _in_store(session, container, EnvironmentStore("")) == set()

    def test_one_holding_none_is_in_it_where_its_use_starts_in_the_store(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        """A held start, or one stopped before it took an Environment."""
        held = {
            _session(session, project, kind, None).id
            for kind in ("job", "chat", "conversation")
        }
        _session(session, project, "work", None)

        assert _in_store(session, container, EnvironmentStore("")) == held
