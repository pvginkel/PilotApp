"""Agents' rows of its environments: what each report of KubeCoder's writes there, and
which of them is told of by an event."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.controller_shapes import ControllerEnvironment, EnvironmentList
from app.agents.environment_answers import ENVIRONMENT_CHANGED, GONE
from app.agents.environment_rows import (
    as_it_is,
    everything,
    report,
    report_first,
    report_gone,
    report_list,
    write,
)
from app.agents.models import EVENTS, Environment
from app.database import scoped_savepoint
from tests.support.environments import ENV, environment_row, reported_environment
from tests.support.fake_controller import ControllerClient, ServedFakeController

EVENT = EVENTS.table.c

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)

RUNNING = {"id": ENV, "name": "Alpha", "repo": "example/Example", "state": "running"}


@pytest.fixture
def reported(
    controller_client: ControllerClient, fake_controller: ServedFakeController
) -> ControllerEnvironment:
    """KubeCoder's report of a running environment."""
    fake_controller.add_environment(ENV, name="Alpha", status="running")
    return controller_client.environments.get_environment(ENV)


def _told(session: Session) -> list[dict[str, Any]]:
    """What the events have, once the transaction commits."""
    session.commit()
    rows = session.execute(select(EVENT.kind, EVENT.data).order_by(EVENT.id)).all()
    assert {row.kind for row in rows} <= {ENVIRONMENT_CHANGED}
    return [row.data for row in rows]


class TestReport:
    def test_the_first_makes_the_row_and_is_told_of(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        report(session, reported, NOW)

        row = environment_row(session)
        assert row is not None
        assert (row.name, row.repo, row.last_state) == (
            "Alpha",
            "example/Example",
            "running",
        )
        assert (row.last_seen_at, row.exempt, row.pooled) == (NOW, False, False)
        assert row.server_created_at is None
        assert _told(session) == [RUNNING]

    @pytest.mark.parametrize(
        ("changed", "told"),
        [
            ({"name": "Beta"}, {"name": "Beta"}),
            ({"name": None}, {"name": ENV}),
            ({"repo": "example/Moved"}, {"repo": "example/Moved"}),
            ({"status": "stopping"}, {"state": "stopping"}),
            ({"status": "provisioning"}, {"state": "provisioning"}),
        ],
        ids=["name", "no-name", "repository", "state", "a-state-between"],
    )
    def test_a_change_of_the_three_is_told_whole(
        self,
        session: Session,
        reported: ControllerEnvironment,
        changed: dict[str, Any],
        told: dict[str, Any],
    ) -> None:
        report(session, reported, NOW)

        report(session, reported.model_copy(update=changed), NOW)

        assert _told(session) == [RUNNING | told]

    def test_any_other_report_writes_the_row_and_tells_of_nothing(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        """KubeCoder reports an environment far more often than one of the three
        changes."""
        report(session, reported, NOW)
        assert len(_told(session)) == 1
        later = NOW + timedelta(minutes=1)

        report(session, reported.model_copy(update={"last_env_activity": later}), later)

        row = environment_row(session)
        assert row is not None and row.last_seen_at == later
        assert len(_told(session)) == 1

    def test_two_changes_in_one_transaction_are_one_event_with_what_is_so_then(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        report(session, reported.model_copy(update={"status": "starting"}), NOW)
        report(session, reported, NOW)

        assert _told(session) == [RUNNING]

    def test_a_first_report_leaves_a_row_that_is_there(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        reported_environment(session)

        assert not report_first(session, reported, NOW)

        row = environment_row(session)
        assert row is not None and row.name == "Env-A"
        assert _told(session) == []

    def test_a_change_that_is_rolled_back_is_not_told_of(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        report(session, reported, NOW)
        session.rollback()

        assert _told(session) == []

    def test_nor_is_one_of_a_savepoint_that_is_while_the_others_are(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        reported_environment(session, "env-b")
        report(session, reported, NOW)
        with pytest.raises(ValueError, match="no more"), scoped_savepoint(session):
            other = reported.model_copy(update={"env_id": "env-b"})
            report(session, other, NOW)
            raise ValueError("no more")
        with scoped_savepoint(session):
            kept = reported.model_copy(update={"env_id": "env-c"})
            report(session, kept, NOW)

        assert [each["id"] for each in _told(session)] == [ENV, "env-c"]


class TestReportGone:
    def test_it_leaves_the_fleet_and_is_told_of_once(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        report(session, reported, NOW)
        assert len(_told(session)) == 1

        report_gone(session, ENV)
        report_gone(session, ENV)

        assert _told(session)[1:] == [RUNNING | {"state": GONE}]

    def test_one_that_nobody_reported_gets_no_row(self, session: Session) -> None:
        report_gone(session, ENV)

        assert environment_row(session) is None
        assert _told(session) == []


class TestReportList:
    def test_each_on_it_is_as_reported_and_every_other_is_gone(
        self, session: Session, reported: ControllerEnvironment
    ) -> None:
        reported_environment(session, ENV)
        reported_environment(session, "env-left")
        reported_environment(session, "env-gone").last_state = GONE
        reported_environment(session, "env-unread")
        new = reported.model_copy(update={"env_id": "env-new"})

        report_list(
            session,
            EnvironmentList.model_construct(
                items=[new, reported], unprojectable=["env-unread", "env-unheard"]
            ),
            NOW,
        )

        told = _told(session)
        assert {row.id: row.last_state for row in session.query(Environment)} == {
            ENV: "running",
            "env-gone": GONE,
            "env-left": GONE,
            "env-new": "running",
            "env-unread": "running",
        }
        assert {each["id"]: each["state"] for each in told} == {
            ENV: "running",
            "env-left": GONE,
            "env-new": "running",
        }


class TestHowItStands:
    def test_an_answer_has_the_callers_own_change_and_a_number_below_its_event(
        self, committed_app: Any
    ) -> None:
        container = committed_app.container
        with container.session_maker().begin() as db:
            reported_environment(db)
        with container.session_maker().begin() as db:
            write(db.get_one(Environment, ENV), name="Renamed")
            answer = as_it_is(db, ENV)

        assert answer is not None and answer.environment.name == "Renamed"
        with container.session_maker().begin() as db:
            [event] = db.scalars(select(EVENT.id))
            assert event > answer.as_of
            again = as_it_is(db, ENV)
        assert again is not None and again.as_of == event

    def test_one_with_no_row_has_none(self, session: Session) -> None:
        assert as_it_is(session, ENV) is None

    def test_everything_is_each_as_the_event_would_tell_of_it_the_gone_too(
        self, session: Session
    ) -> None:
        reported_environment(session, "env-b").last_state = GONE
        reported_environment(session, "env-a")
        session.flush()

        assert list(everything(session)) == [
            (
                ENVIRONMENT_CHANGED,
                {"id": env_id, "name": name, "repo": None, "state": state},
            )
            for env_id, name, state in (
                ("env-a", "Env-A", "running"),
                ("env-b", "Env-B", GONE),
            )
        ]
