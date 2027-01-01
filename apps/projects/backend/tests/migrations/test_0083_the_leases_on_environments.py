"""Revision 0083: what needs an environment as the revision runs has its lease on both
sides, by the rule that the app then goes by."""

from typing import Any

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from app.agents.calls import ListedLease
from app.agents.models import Environment, Lease, LeaseHolder
from app.models import LeaseRegistration, Project
from app.services.container import ServiceContainer
from app.services.fake_controller_records import CLIENT_NAME
from app.services.lease_registrations import Need, _as_listed
from app.services.lease_sender import HOLDER
from tests.support.environments import REPO, past_due
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import (
    KEPT_RUNNING,
    add_the_stores,
    by_reason,
    leases,
    record_of_every_kind,
    registered,
    waiting_lease,
)
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences

TABLES = {
    "public": {"lease_registrations"},
    "agents": {"leases", "lease_holders"},
}


def _made_anew(session: DbSession) -> None:
    run_revision(session, "0085", "downgrade")
    run_revision(session, "0084", "downgrade")
    run_revision(session, "0083", "downgrade")
    run_revision(session, "0083", "upgrade")
    run_revision(session, "0084", "upgrade")
    run_revision(session, "0085", "upgrade")


def _what(row: LeaseRegistration) -> Need:
    return Need(
        **{column: getattr(row, column) for column in Need.__dataclass_fields__}
    )


class TestRevision0083:
    def test_its_way_down_drops_both_sides_and_its_way_up_makes_them(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")

        database = inspect(session.connection())
        for schema, tables in TABLES.items():
            assert tables.isdisjoint(database.get_table_names(schema=schema))
        assert _named_like_it(session) == []

        run_revision(session, "0083", "upgrade")
        run_revision(session, "0084", "upgrade")
        run_revision(session, "0085", "upgrade")

        assert schema_differences(session) == []

    def test_each_kind_of_row_has_the_registration_that_the_app_works_out(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        record = record_of_every_kind(session, container, project)
        store = add_the_stores(record)
        needs = container.lease_registrations().needs(session)

        _made_anew(session)

        rows = registered(session)
        assert {_what(row) for row in rows} == set(needs)
        assert by_reason(rows).items() >= record.leases.items()
        assert (store, KEPT_RUNNING) in by_reason(rows).values()
        # The app's first list finds them as they are.
        ids = {row.id for row in rows}
        listed = container.lease_registrations().bring_in_line()
        assert {lease.id for lease in listed.leases} == ids

    def test_agents_has_each_as_the_list_would_have_it(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        add_the_stores(record_of_every_kind(session, container, project))

        _made_anew(session)

        assert {_listed(lease) for lease in leases(session)} == {
            _as_listed(row) for row in registered(session)
        }
        assert {lease.holder for lease in leases(session)} == {HOLDER}

    def test_one_on_an_environment_that_agents_has_none_of_is_left_out(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        store = add_the_stores(record_of_every_kind(session, container, project))
        session.delete(session.get_one(Environment, store))
        session.flush()

        _made_anew(session)

        assert store in {row.environment_id for row in registered(session)}
        assert store not in {lease.environment_id for lease in leases(session)}

    def test_the_holder_is_there_and_the_apps_first_list_is_above_its_last(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        """With nothing to hold too."""
        _made_anew(session)

        assert session.query(Lease).all() == []
        last = session.get_one(LeaseHolder, HOLDER).last_list
        assert container.lease_registrations().bring_in_line().number > last


class TestTheFirstRoundBehindIt:
    """Agents' timers and a start that is the first to ask, before the app has sent a
    list."""

    @pytest.mark.parametrize("stops_first", [True, False])
    def test_nothing_that_was_held_is_stopped_deleted_or_given_away(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        stops_first: bool,
    ) -> None:
        record = record_of_every_kind(session, container, project)
        store = add_the_stores(record)
        pooled = set(record.pooled) - {"gone under it", "left behind"}
        for env_id in (*pooled, store):
            fake_controller.add_environment(
                env_id, name=env_id, status="running", managed_by=CLIENT_NAME
            )
            row = session.get_one(Environment, env_id)
            row.server_started_at = row.stop_due_at = past_due()
            row.delete_due_at = past_due() if row.pooled else None
        session.flush()
        on = [(env_id, strength) for env_id, strength in record.leases.values()]
        kept_running = {env_id for env_id, strength in on if strength is KEPT_RUNNING}
        held = {env_id for env_id, _ in on}

        _made_anew(session)
        rounds = [
            container.environment_claim_stop().run,
            container.environment_pool().run_delete_timer,
        ]
        for each in rounds if stops_first else reversed(rounds):
            each(session)

        deleted = _asked(fake_controller, "DELETE", "")
        assert deleted == pooled - held
        stopped = _asked(fake_controller, "POST", "/stop")
        assert stopped - deleted == (pooled & held) - kept_running
        assert _asked(fake_controller, "POST", "/rename") == set()
        # All that is left of the pool is held, so the first start gets none of it.
        lease = waiting_lease(session, REPO)
        assert container.environment_pool().take(session, REPO, lease.id) is None


def _asked(fake: ServedFakeController, method: str, act: str) -> set[str]:
    """The environments that KubeCoder was asked this of."""
    before, after = f"{method} /environments/", act
    return {
        call.removeprefix(before).removesuffix(after)
        for call in fake.calls
        if call.startswith(before) and call.endswith(after)
    }


def _named_like_it(session: DbSession) -> list[Any]:
    """The types and the sequences of the leases that there are."""
    return list(
        session.scalars(
            text(
                "SELECT typname FROM pg_type WHERE typname LIKE 'lease%'"
                " UNION ALL SELECT relname FROM pg_class WHERE relname LIKE 'lease%'"
            )
        )
    )


def _listed(lease: Lease) -> ListedLease:
    return ListedLease(**{c: getattr(lease, c) for c in ListedLease._fields})
