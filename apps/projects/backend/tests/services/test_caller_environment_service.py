"""The name of the environment a call to the projects surface came from
(F150.1): Pilot's own row's, else the controller's report's, else its id, and
no call refused for it (V09, V20); and the row of one a Conversation is opened
from, written at its first call (DB decision 77; 331)."""

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.models import Environment
from app.services.caller_environment_service import CallerEnvironmentService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from tests.support.agents import no_answer, unanswered
from tests.support.environments import environment_row, environment_rows, named_alone
from tests.support.fake_controller import ControllerClient, ServedFakeController

CALLER = "example-recipebox-1a2b3c"


@pytest.fixture
def names(
    session: DbSession,
    container: ServiceContainer,
    controller_outage: ControllerOutage,
    controller_client: ControllerClient,
) -> CallerEnvironmentService:
    """The service with a controller configured, the fake one, on an outage
    of the test's own."""
    return CallerEnvironmentService(
        db=session,
        controller_configured=True,
        environment_copies=container.environment_copies(),
    )


def _rows(session: DbSession) -> list[str]:
    return list(session.scalars(select(Environment.id)))


class TestName:
    def test_pilots_own_row_names_it_and_the_controller_is_not_asked(
        self,
        session: DbSession,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        session.add_all(environment_rows(CALLER, "RecipeBox-2"))
        session.flush()
        fake_controller.add_environment(CALLER, name="Renamed since")

        assert names.name(CALLER) == "RecipeBox-2"

    def test_without_a_row_the_controllers_report_names_it_and_no_row_is_written(
        self,
        session: DbSession,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(CALLER, name="RecipeBox-2")

        assert names.name(CALLER) == "RecipeBox-2"
        assert _rows(session) == []

    def test_an_environment_the_controller_reports_without_a_name_is_named_by_its_id(
        self, names: CallerEnvironmentService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(CALLER)

        assert names.name(CALLER) == CALLER

    def test_an_environment_neither_knows_is_named_by_its_id(
        self, session: DbSession, names: CallerEnvironmentService
    ) -> None:
        assert names.name(CALLER) == CALLER
        assert _rows(session) == []

    def test_a_controller_that_does_not_answer_leaves_it_named_by_its_id(
        self, names: CallerEnvironmentService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(CALLER, name="RecipeBox-2")
        fake_controller.outage()

        assert names.name(CALLER) == CALLER

    @no_answer
    def test_one_that_agents_does_not_answer_for_is_named_by_its_id(
        self,
        container: ServiceContainer,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
        arrived: bool,
    ) -> None:
        fake_controller.add_environment(CALLER, name="RecipeBox-2")

        with unanswered(container, "environment", arrived=arrived):
            assert names.name(CALLER) == CALLER

    def test_agents_is_asked_once_the_reads_before_it_are_over(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """On commits that are real: within the caller's transaction it would take a
        second connection, which fails a test here."""
        container: ServiceContainer = committed_app.container
        fake_controller.add_environment(CALLER, name="RecipeBox-2")

        with scoped_session(container) as db:
            names = CallerEnvironmentService(db, True, container.environment_copies())
            assert names.name(CALLER) == "RecipeBox-2"
            assert _rows(db) == []

    def test_with_no_controller_configured_none_is_asked(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        names = CallerEnvironmentService(
            db=session,
            controller_configured=False,
            environment_copies=container.environment_copies(),
        )

        assert names.name(CALLER) == CALLER


def _row(session: DbSession) -> Environment:
    return session.scalars(
        select(Environment).execution_options(populate_existing=True)
    ).one()


class TestRow:
    def test_the_controllers_report_gives_the_row_its_name_and_its_state(
        self,
        session: DbSession,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(CALLER, name="RecipeBox-2", status="running")

        row = names.row(CALLER, names.reported(CALLER))

        assert row is _row(session)
        assert (row.id, row.name, row.last_state) == (CALLER, "RecipeBox-2", "running")
        assert row.as_of is not None

    def test_it_is_not_one_of_pilots_own(
        self,
        session: DbSession,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        """No start takes it, and no timer of the server's stops or deletes
        it; it keeps the repository the controller reports for it (DB 644)."""
        fake_controller.add_environment(
            CALLER, name="RecipeBox-2", repo="example/RecipeBox"
        )

        row = names.row(CALLER, names.reported(CALLER))

        assert row.repo == "example/RecipeBox"
        agents = environment_row(session, CALLER)
        assert agents is not None
        assert (
            agents.pooled,
            agents.server_created_at,
            agents.server_started_at,
            agents.stop_due_at,
            agents.delete_due_at,
            agents.repo,
        ) == (False, None, None, None, None, "example/RecipeBox")

    def test_an_environment_the_controller_does_not_know_is_named_by_its_id(
        self, session: DbSession, names: CallerEnvironmentService
    ) -> None:
        report = names.reported(CALLER)

        row = names.row(CALLER, report)

        assert report is None
        assert (row.id, row.name, row.last_state, row.as_of) == (
            CALLER,
            CALLER,
            None,
            None,
        )
        assert _row(session) is row
        assert environment_row(session, CALLER) is None

    def test_an_environment_reported_without_a_name_is_named_by_its_id(
        self, names: CallerEnvironmentService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(CALLER)

        assert names.row(CALLER, names.reported(CALLER)).name == CALLER

    def test_a_controller_that_does_not_answer_leaves_it_named_by_its_id(
        self, names: CallerEnvironmentService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(CALLER, name="RecipeBox-2")
        fake_controller.outage()

        assert names.row(CALLER, names.reported(CALLER)).name == CALLER

    def test_with_no_controller_configured_none_is_asked(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        names = CallerEnvironmentService(
            db=session,
            controller_configured=False,
            environment_copies=container.environment_copies(),
        )

        assert names.row(CALLER, names.reported(CALLER)).name == CALLER

    def test_a_row_pilot_has_is_left_as_it_is_and_the_controller_is_not_asked(
        self,
        session: DbSession,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        session.add_all(environment_rows(CALLER, "RecipeBox-2", last_state="gone"))
        session.flush()
        fake_controller.add_environment(CALLER, name="Renamed since", status="running")

        report = names.reported(CALLER)
        row = names.row(CALLER, report)

        assert report is None
        assert fake_controller.calls == []
        assert (row.name, row.last_state) == ("RecipeBox-2", "gone")

    def test_a_row_written_since_the_report_was_read_is_left_as_it_is(
        self,
        session: DbSession,
        names: CallerEnvironmentService,
        fake_controller: ServedFakeController,
    ) -> None:
        """Two first calls from one environment: the second's write changes
        nothing of the first's row."""
        fake_controller.add_environment(CALLER, name="RecipeBox-2")
        report = names.reported(CALLER)
        session.add(named_alone(CALLER, "Written first"))
        session.flush()

        assert names.row(CALLER, report).name == "Written first"
