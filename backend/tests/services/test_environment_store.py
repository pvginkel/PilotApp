"""The store's resolution: the record's store, else the setting's (F170.2;
DB 645)."""

from sqlalchemy.orm import Session as DbSession

from app.app_config import AppSettings
from app.services.container import ServiceContainer
from app.services.environment_service import GONE
from app.services.environment_store import EnvironmentStore, recorded_store
from tests.support.environments import pool_environment, store_environment

RECORDED = "example-store-1"
SETTING = "example-store-2"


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
