"""This app follows Core: its copy of the Users, kept by the events of the real one. Each
test has a Core of its own, whose people are made, called and put right there alone."""

import logging
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from pilot_platform.events.following import STUCK_EVENT_SECONDS
from sqlalchemy import create_engine, delete, select, text, update
from sqlalchemy.pool import NullPool

from app.database import scoped_session
from app.models import FOLLOWED_APPS, User
from app.services import health_service
from app.services.core_following import CoreFollowing
from app.services.supervisor import Supervisor
from app.services.test_data_service import PILOT
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.clock import clock_by_hand
from tests.support.core import OwnCore, seed_core
from tests.support.people import in_the_copy
from tests.support.supervisor import Supervise, listening, metric_value, wait_until

ADA = {"subject": "subject-ada", "name": "Ada Example", "email": "ada@example.com"}
BEN = {"subject": "subject-ben", "name": "Ben Example"}


class FollowingApp:
    """An app that follows Core, on a supervisor of the test's own."""

    def __init__(self, app: Flask, supervise: Supervise) -> None:
        self.app = app
        self._supervise = supervise
        self._runs: LifecycleCoordinator | None = None

    def start(self) -> None:
        container = self.app.container
        supervisor: Supervisor
        supervisor, self._runs = self._supervise(container, controller_configured=False)
        CoreFollowing(
            container,
            supervisor,
            container.core_service(),
            container.health_service(),
            first_pause=0.05,
            longest_pause=0.2,
        )
        self._runs.fire_startup()

    def stop(self) -> None:
        """As the app's end does. The job is over by then, though its stream is open."""
        assert self._runs is not None
        self._runs.shutdown()
        assert "job-core" not in {thread.name for thread in threading.enumerate()}

    @property
    def people(self) -> dict[str, Any]:
        with scoped_session(self.app.container) as session:
            return in_the_copy(session)

    @property
    def last_event(self) -> int | None:
        with scoped_session(self.app.container) as session:
            return session.scalar(select(FOLLOWED_APPS.table.c.last_event))

    @property
    def problems(self) -> dict[str, str]:
        """What it says of itself, still ready whatever that is."""
        answer = self.app.test_client().get("/health/readyz")
        body = answer.get_json()
        problems: dict[str, str] = body.get("problems", {})
        assert answer.status_code == 200
        assert not problems or body["status"] == "degraded"
        return problems

    @property
    def stuck_seconds(self) -> float:
        return metric_value(STUCK_EVENT_SECONDS, follows="core")

    def row(self, handle: str) -> User:
        with scoped_session(self.app.container) as session:
            return session.scalars(select(User).where(User.handle == handle)).one()

    def write(self, *statements: Any) -> None:
        with scoped_session(self.app.container) as session:
            for statement in statements:
                session.execute(statement)


@pytest.fixture
def following(
    ample_checks: None, app_of_own_core: Flask, supervise: Supervise
) -> FollowingApp:
    return FollowingApp(app_of_own_core, supervise)


@pytest.fixture
def new(following: FollowingApp) -> FollowingApp:
    """The app on a database as a deploy makes it, which has nobody."""
    following.write(delete(User))
    return following


def _has(app: FollowingApp, core: OwnCore) -> Callable[[], bool]:
    """Whether the app has what Core has, of each User."""
    everybody = {user.handle: user for user in core.running.users()}
    return lambda: app.people == everybody


class TestHowItStarts:
    def test_in_a_new_database_with_everybody_whom_core_has(
        self, new: FollowingApp, own_core: OwnCore
    ) -> None:
        core = own_core.start(own_core.database())
        core.choose_handle("ada", **ADA)
        core.make_service_user("fleet", "KubeCoder fleet", "subject-fleet")

        with listening("app.services.core_following") as log:
            new.start()
            log.wait_for(r"Took Core's 3 Users, current up to event \d+")

        assert _has(new, own_core)()
        assert new.people.keys() == {"agent", "ada", "fleet"}
        assert new.people["agent"].id == PILOT.id
        ada = new.row("ada")
        assert (ada.join_calls, ada.alarm_seen_at) == (True, None)
        assert (new.problems, new.stuck_seconds) == ({}, 0)

    def test_on_rows_that_are_there_it_changes_what_is_cores_and_nothing_else(
        self, new: FollowingApp, own_core: OwnCore
    ) -> None:
        """As on the two stages, whose rows were Pilot's before they were Core's."""
        core = own_core.start(own_core.database())
        core.choose_handle("ada", **ADA)
        new.start()
        wait_until(_has(new, own_core), "Ada in the copy")
        new.stop()
        seen = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)
        new.write(
            delete(FOLLOWED_APPS.table),
            update(User)
            .where(User.handle == "ada")
            .values(name="Ada", join_calls=False, alarm_seen_at=seen, alarms=False),
        )

        new.start()

        wait_until(_has(new, own_core), "Ada as Core has her")
        ada = new.row("ada")
        assert (ada.name, ada.alarms) == ("Ada Example", True)
        assert (ada.join_calls, ada.alarm_seen_at) == (False, seen)

    def test_it_serves_with_nobody_until_core_is_there(
        self, new: FollowingApp, own_core: OwnCore
    ) -> None:
        new.start()
        wait_until(lambda: "core_connection" in new.problems, "a lost connection")

        assert new.app.test_client().get("/api/projects/projects").status_code == 503
        assert (new.people, new.last_event, new.stuck_seconds) == ({}, None, 0)

        own_core.start(own_core.database())
        wait_until(lambda: new.people.keys() == {"agent"}, "Core's Users")
        assert new.problems == {}


class TestWhatCoreTells:
    def test_a_new_user_another_name_and_a_turned_switch_are_here_by_themselves(
        self, following: FollowingApp, own_core: OwnCore
    ) -> None:
        core = own_core.start(own_core.database())
        following.start()
        wait_until(lambda: following.last_event == 0, "the start")

        core.choose_handle("ada", **ADA)
        core.make_service_user("fleet", "KubeCoder fleet", "subject-fleet")
        wait_until(_has(following, own_core), "both new Users")
        assert following.people.keys() == {"agent", "ada", "fleet"}

        core.open_the_page(**{**ADA, "name": "Ada B. Example", "email": None})
        wait_until(_has(following, own_core), "the new name")
        ada = following.people["ada"]
        assert (ada.name, ada.email) == ("Ada B. Example", None)

        core.switch_alarms(False, **ADA)
        wait_until(_has(following, own_core), "the switch")
        assert following.people["ada"].alarms is False
        assert following.last_event == 4

    def test_the_switch_for_joining_and_the_last_alarm_stay_as_they_are(
        self, following: FollowingApp, own_core: OwnCore
    ) -> None:
        core = own_core.start(own_core.database())
        core.choose_handle("ada", **ADA)
        following.start()
        wait_until(_has(following, own_core), "Ada")
        seen = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)
        following.write(
            update(User)
            .where(User.handle == "ada")
            .values(join_calls=False, alarm_seen_at=seen)
        )

        core.switch_alarms(False, **ADA)
        core.open_the_page(**{**ADA, "name": "Ada B. Example"})

        wait_until(_has(following, own_core), "both changes")
        ada = following.row("ada")
        assert (ada.name, ada.alarms) == ("Ada B. Example", False)
        assert (ada.join_calls, ada.alarm_seen_at) == (False, seen)


class TestABreak:
    def test_of_cores_it_goes_on_where_it_stood(
        self, following: FollowingApp, own_core: OwnCore
    ) -> None:
        database = own_core.database()
        core = own_core.start(database)
        core.choose_handle("ada", **ADA)
        following.start()
        wait_until(_has(following, own_core), "Ada")

        own_core.stop()
        wait_until(
            lambda: list(following.problems) == ["core_connection"], "a lost connection"
        )
        assert following.people.keys() == {"agent", "ada"}
        assert following.stuck_seconds == 0

        with listening("app.services.core_following") as log:
            core = own_core.start(database)
            core.choose_handle("ben", **BEN)
            wait_until(_has(following, own_core), "Ben")
            assert log.records == []
        assert following.problems == {}

    def test_of_its_own_it_gets_what_came_meanwhile(
        self, following: FollowingApp, own_core: OwnCore
    ) -> None:
        core = own_core.start(own_core.database())
        following.start()
        wait_until(lambda: following.last_event == 0, "the start")
        following.stop()

        core.choose_handle("ada", **ADA)
        core.switch_alarms(False, **ADA)
        with listening("app.services.core_following") as log:
            following.start()
            wait_until(_has(following, own_core), "Ada, with her alarms off")
            assert log.records == []


class TestWhereTheTwoDontFit:
    @pytest.fixture
    def fitting(
        self, following: FollowingApp, own_core: OwnCore
    ) -> Iterator[tuple[FollowingApp, str]]:
        """The app with Ada and Ben in its copy, and the database that Core had them
        in, on which it doesn't run any more."""
        database = own_core.database()
        core = own_core.start(database)
        core.choose_handle("ada", **ADA)
        core.choose_handle("ben", **BEN)
        following.start()
        wait_until(_has(following, own_core), "both")
        own_core.stop()
        yield following, database

    def test_a_core_made_anew_changes_nobody_and_shows(
        self,
        fitting: tuple[FollowingApp, str],
        own_core: OwnCore,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        following, before = fitting
        had = following.people

        with caplog.at_level(logging.ERROR, "pilot_platform.events.following"):
            own_core.start(own_core.database())
            wait_until(lambda: "core_event" in following.problems, "a problem")

        said = following.problems["core_event"]
        assert "Core doesn't have ada, ben, whom this app has" in said
        assert "put Core's Users back" in said
        # The log has it right behind the health check.
        wait_until(lambda: said in caplog.text, "a line in the log")
        assert following.stuck_seconds > 0
        assert following.people == had

        # Core's Users are put back.
        own_core.stop()
        own_core.start(before)
        wait_until(lambda: following.problems == {}, "well again")
        assert following.stuck_seconds == 0
        assert following.people == had

    def test_so_does_one_that_was_set_back(
        self, following: FollowingApp, own_core: OwnCore
    ) -> None:
        database = own_core.database()
        core = own_core.start(database)
        core.choose_handle("ada", **ADA)
        own_core.stop()
        dump = own_core.database(copy_of=database)
        core = own_core.start(database)
        core.choose_handle("ben", **BEN)
        following.start()
        wait_until(_has(following, own_core), "both")
        own_core.stop()

        own_core.start(dump)

        wait_until(lambda: "core_event" in following.problems, "a problem")
        assert "Core doesn't have ben, whom" in following.problems["core_event"]
        assert following.people.keys() == {"agent", "ada", "ben"}

    def test_a_new_one_that_gave_out_the_number_shows_it_at_the_next_event(
        self, fitting: tuple[FollowingApp, str], own_core: OwnCore
    ) -> None:
        following, _ = fitting
        had = following.people
        number = following.last_event
        # Nothing was asked for since, so another Core can get as far unseen.
        following.stop()
        core = own_core.start(own_core.database())
        core.make_service_user("fleet", "KubeCoder fleet", "subject-fleet")
        core.make_service_user("board", "The board", "subject-board")
        following.start()
        wait_until(lambda: following.problems == {}, "an open stream")
        assert following.last_event == number

        core.choose_handle("ada", **ADA)

        wait_until(lambda: "core_event" in following.problems, "a problem")
        said = following.problems["core_event"]
        assert "Core's ada has the handle of this app's ada, who is another" in said
        assert following.stuck_seconds > 0
        assert (following.people, following.last_event) == (had, number)


class TestCoresCleanUp:
    def test_the_old_events_go_and_this_app_follows_on(
        self, following: FollowingApp, own_core: OwnCore
    ) -> None:
        """They go once both apps have been without trouble for an hour: this one by what
        it told, whose clock the test moves on, and Core by the row that it is given."""
        container = following.app.container
        database = own_core.database()
        core = own_core.start(database)
        core.choose_handle("ada", **ADA)
        following.start()
        wait_until(_has(following, own_core), "Ada")
        at_core = create_engine(database, poolclass=NullPool)
        with at_core.begin() as connection:
            connection.execute(
                text("UPDATE app_events SET saved_at = now() - interval '2 hours'")
            )
            connection.execute(
                text(
                    "INSERT INTO apps VALUES ('core', 7200, now())"
                    " ON CONFLICT (name) DO UPDATE SET without_trouble_seconds = 7200"
                )
            )
        with clock_by_hand(health_service) as move_on:
            container.health_service().report_problem("the start", "it is just now")
            container.health_service().end_problem("the start")
            move_on(3700)
            wait_until(lambda: following.problems == {}, "an open stream")
            container.core_telling().tell()
        assert core.told() is not None

        # Core cleans up as it starts.
        own_core.stop()
        core = own_core.start(database)

        def left() -> int:
            with at_core.connect() as connection:
                return connection.scalar(text("SELECT count(*) FROM app_events"))

        wait_until(lambda: left() == 0, "the clean-up")
        core.switch_alarms(False, **ADA)
        wait_until(_has(following, own_core), "the switch")
        assert (following.problems, following.last_event) == ({}, 2)


class TestTheDevSeeds:
    def test_the_two_fit(self, new: FollowingApp, own_core: OwnCore) -> None:
        with scoped_session(new.app.container):
            new.app.container.test_data_service().load_all()
        seeded = new.people
        database = own_core.database()
        seed_core(database)
        own_core.start(database)

        new.start()

        wait_until(_has(new, own_core), "Core's seed")
        assert new.problems == {}
        # Pilot's own User is as old as Core's database.
        taken = {**new.people, "agent": seeded["agent"]}
        assert taken == seeded
        assert seeded.keys() == {"agent", "ada", "ben"}
