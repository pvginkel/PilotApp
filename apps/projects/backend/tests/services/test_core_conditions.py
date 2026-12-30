"""The conditions that hold all work, as Core has them, a real one of the test's own: the list
that a page reads there follows what today's page is told. Its words are in
`test_condition_words.py`."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from dependency_injector import providers
from flask import Flask
from pilot_core_client import list_sender
from pilot_core_client.lists import ConditionSchema
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.database import scoped_session
from app.models.reference import UsageWindow
from app.services.condition_service import ConditionService
from app.services.condition_words import condition_at_core
from app.services.container import ServiceContainer
from app.services.controller_shapes import ControllerUsageReading
from app.services.core_conditions import SOURCE, CoreConditions
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.conftest_infrastructure import wait_for_the_sign_in_check
from tests.support.core import OwnCore, RunningCore
from tests.support.people import put_person
from tests.support.store_updates import hold
from tests.support.supervisor import WAIT_SECONDS, Supervise, listening, wait_until

SENDS = f"list-of-{SOURCE}"
"""The thread that sends the list."""


class HoldingApp:
    """An app whose work can be held, with ada in it, on a supervisor of the test's own. It
    tries again sooner than a server does."""

    def __init__(self, app: Flask, supervise: Supervise) -> None:
        self.app = app
        self.container: ServiceContainer = app.container  # type: ignore[attr-defined]
        supervisor, self.runs = supervise(self.container, controller_configured=False)
        self.container.supervisor.override(providers.Object(supervisor))
        with scoped_session(self.container):
            put_person(self.container, "ada", "Ada Example")
        # It hears each reading from here on, and what it calls at a halt's turn has jobs of
        # the supervisor's, which are to be there before it starts.
        self.container.usage_watcher()
        self.container.session_start_service()
        self.container.halt_file_service()
        self._taken_at = datetime.now(UTC) - timedelta(minutes=30)

    @property
    def conditions(self) -> ConditionService:
        return self.container.condition_service()

    def start(self, every: float = list_sender.EVERY_SECONDS) -> None:
        CoreConditions(
            self.container.core_service(),
            self.conditions,
            self.runs,
            every=every,
            retry=0.05,
        )
        self.runs.fire_startup()

    def read_usage(
        self, week: float, five_hour: float = 0.1, stale: bool = False
    ) -> None:
        """The controller serves a reading with these shares, a minute after the last."""
        self._taken_at += timedelta(minutes=1)
        self.container.usage_service().receive(
            ControllerUsageReading.model_validate(
                {
                    "taken_at": self._taken_at,
                    "stale": stale,
                    "stale_reason": None,
                    "windows": [
                        {
                            "window": window,
                            "share": share,
                            "resets_at": self._taken_at + timedelta(days=1),
                        }
                        for window, share in (
                            (UsageWindow.SEVEN_DAY.value, week),
                            (UsageWindow.FIVE_HOUR.value, five_hour),
                        )
                    ],
                }
            )
        )

    @contextmanager
    def without_its_readings(self) -> Iterator[None]:
        """No read of the usage halts goes through for the block."""
        self._execute("ALTER TABLE usage_readings RENAME TO out_of_reach")
        try:
            yield
        finally:
            self._execute("ALTER TABLE out_of_reach RENAME TO usage_readings")

    def _execute(self, statement: str) -> None:
        with scoped_session(self.container) as db:
            db.execute(text(statement))


@pytest.fixture
def holding(app_of_own_core: Flask, supervise: Supervise) -> HoldingApp:
    return HoldingApp(app_of_own_core, supervise)


class AtCore:
    """What a page reads at a Core of the conditions."""

    def __init__(self, core: RunningCore) -> None:
        self._url = f"{core.url}/api/core/ui/conditions"
        self.cookies = {"access_token": core.token()}

    def read(self) -> list[dict[str, Any]]:
        answer = httpx.get(self._url, cookies=self.cookies, timeout=WAIT_SECONDS)
        conditions: list[dict[str, Any]] = answer.raise_for_status().json()[
            "conditions"
        ]
        return conditions

    def keys(self) -> list[str]:
        return [condition["key"] for condition in self.read()]

    def wait_for(self, *keys: str) -> list[dict[str, Any]]:
        """Until these stand, and no other."""
        wait_until(lambda: self.keys() == list(keys), f"at Core: {keys}")
        return self.read()


@pytest.fixture
def at_core(own_core: OwnCore) -> AtCore:
    return AtCore(own_core.start(own_core.database()))


def _sends_one() -> bool:
    return SENDS in {thread.name for thread in threading.enumerate()}


class TestWhatCoreHas:
    def test_is_all_that_holds_in_the_order_of_todays_bar(
        self, holding: HoldingApp, at_core: AtCore
    ) -> None:
        holding.container.controller_outage().call_unanswered()
        with scoped_session(holding.container) as db:
            hold(db)
        holding.read_usage(week=0.92, five_hour=0.8, stale=True)

        holding.start()

        told = at_core.wait_for("outage", "store_update", "week_halt", "five_hour_halt")
        todays = holding.conditions.conditions().conditions
        assert [condition["key"] for condition in told] == [
            condition.code.value for condition in todays
        ]
        # A page gets the order and not the weight.
        assert [
            ConditionSchema.model_validate({**each, "weight": 0}) for each in told
        ] == [
            condition_at_core(each).model_copy(update={"weight": 0}) for each in todays
        ]

    def test_follows_a_halt_that_begins_changes_and_ends_by_a_press_on_its_button(
        self, holding: HoldingApp, at_core: AtCore
    ) -> None:
        holding.start()
        assert at_core.read() == []

        holding.read_usage(week=0.92)
        [begun] = at_core.wait_for("week_halt")
        assert begun["button"]["words"] == "Go on to 97%"

        holding.read_usage(week=0.98)
        wait_until(
            lambda: at_core.read()[0]["button"]["words"] == "Run it out",
            "the second limit's button",
        )
        [changed] = at_core.read()
        assert changed["detail"][0].startswith("98% of the week’s quota is used. ")
        assert (changed["id"], changed["since"]) == (begun["id"], begun["since"])

        holding.container.auth_service().startup()
        wait_for_the_sign_in_check(holding.container.auth_service())
        page = holding.app.test_client()
        page.set_cookie("access_token", at_core.cookies["access_token"], path="/")
        pressed = page.post(changed["button"]["address"])

        assert (pressed.status_code, pressed.get_json()) == (
            201,
            {"done": "Work items go on until the week’s quota runs out."},
        )
        at_core.wait_for()

    def test_follows_the_outage(self, holding: HoldingApp, at_core: AtCore) -> None:
        holding.start()
        outage = holding.container.controller_outage()

        outage.call_unanswered()
        at_core.wait_for("outage")
        outage.probe_answered()
        at_core.wait_for()

    def test_has_what_nobody_was_told_of_with_the_next_list(
        self, holding: HoldingApp, at_core: AtCore
    ) -> None:
        holding.start(every=0.05)
        with scoped_session(holding.container) as db:
            hold(db)

        at_core.wait_for("store_update")


class TestWhatIsNotSent:
    def test_while_core_is_away_the_app_goes_on_and_core_then_has_what_holds(
        self, holding: HoldingApp, own_core: OwnCore
    ) -> None:
        holding.read_usage(week=0.92)
        with listening(list_sender.__name__) as log:
            # A Core of the suite answers before its Keycloak knows this app, and a list that
            # it refuses for that goes again with the next one alone.
            holding.start(every=0.5)
            log.wait_for(f"The list of {SOURCE} isn't sent: .*")
        assert holding.container.health_service()._problems == {}

        database = own_core.database()
        AtCore(own_core.start(database)).wait_for("week_halt")
        own_core.stop()
        holding.read_usage(week=0.1, five_hour=0.8)

        AtCore(own_core.start(database)).wait_for("five_hour_halt")

    def test_a_list_that_cant_be_read_leaves_core_with_what_it_had(
        self, holding: HoldingApp, at_core: AtCore
    ) -> None:
        holding.read_usage(week=0.92)
        holding.start()
        at_core.wait_for("week_halt")

        with listening(list_sender.__name__) as log:
            with holding.without_its_readings():
                with pytest.raises(ProgrammingError, match="usage_readings"):
                    holding.conditions.tell()
                log.wait_for(
                    f"The list of {SOURCE} isn't sent: the app can't read it: .*"
                )
                assert at_core.keys() == ["week_halt"]
            log.wait_for(f"The list of {SOURCE} is sent again")
        assert at_core.keys() == ["week_halt"]


class TestHowLongItIsSent:
    def test_until_the_app_ends(self, holding: HoldingApp, at_core: AtCore) -> None:
        holding.start()
        assert _sends_one()

        holding.runs.shutdown()

        assert not _sends_one()
        holding.conditions.tell()

    def test_a_command_sends_none(self, holding: HoldingApp, at_core: AtCore) -> None:
        """An app as the CLI makes it, which fires no STARTUP."""
        holding.container.controller_outage().call_unanswered()
        holding.container.core_conditions()

        holding.conditions.tell()

        assert not _sends_one()
        assert at_core.read() == []

    def test_without_a_core_there_is_none(self, container: ServiceContainer) -> None:
        runs = LifecycleCoordinator(graceful_shutdown_timeout=20)
        CoreConditions(container.core_service(), container.condition_service(), runs)

        runs.fire_startup()
        container.condition_service().tell()

        assert not _sends_one()
        runs.shutdown()
