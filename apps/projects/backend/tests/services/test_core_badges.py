"""The dot of Chat, as Core has it, a real one of the test's own: which people a page finds it
for, by the clock that a turn's end is stamped with, which the test moves."""

import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from dependency_injector import providers
from flask import Flask
from pilot_core_client import list_sender
from sqlalchemy import func, select

from app.database import scoped_session
from app.models import StandaloneChatRun, Turn, User
from app.models.reference import StandaloneChatKind, TurnCause
from app.services.container import ServiceContainer
from app.services.core_badges import ENTRY, SOURCE, CoreBadges
from app.services.people_copy import PeopleCopy
from app.services.standalone_chat_use import chat_changed
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.clock import AppClock
from tests.support.core import OwnCore, RunningCore
from tests.support.core_pages import page_of_core
from tests.support.dashboard import chat_run
from tests.support.environments import ENV, environment_rows
from tests.support.supervisor import WAIT_SECONDS, listening, wait_until

SENDS = f"list-of-{SOURCE}"
"""The thread that sends the list."""


class ChattingApp:
    """An app whose people send messages in Chat, on a clock that is an hour behind until the
    test moves it, so that a read mark, which has the database's time, is later than all."""

    def __init__(self, app: Flask) -> None:
        self.container: ServiceContainer = app.container  # type: ignore[attr-defined]
        self.runs = LifecycleCoordinator(graceful_shutdown_timeout=20)
        self.clock = AppClock(datetime.now(UTC) - timedelta(hours=1))
        with scoped_session(self.container) as db:
            db.add_all(environment_rows(ENV, "Camp-1"))

    def start(self, every: float = list_sender.EVERY_SECONDS) -> None:
        badges = CoreBadges(
            self.container,
            self.container.core_service(),
            self.runs,
            every=every,
            retry=0.05,
            clock=self.clock,
            start_timer=self.clock.start_timer,
        )
        self.container.core_badges.override(providers.Object(badges))
        self.runs.fire_startup()

    def take_the_people_of(self, core: RunningCore) -> None:
        with scoped_session(self.container) as db:
            PeopleCopy(db).take_all(core.users())

    def chat(self) -> uuid.UUID:
        with scoped_session(self.container) as db:
            run = chat_run(db, StandaloneChatKind.PILOT, ENV)
            return db.get_one(StandaloneChatRun, run.id).standalone_chat_id

    def reply(
        self,
        chat_id: uuid.UUID,
        *handles: str,
        seconds_ago: float = 0,
        told: bool = True,
    ) -> None:
        """Each of these sent a message in the chat, whose reply ends now, or ended so long
        ago. It is told of as the relay tells of one, or not at all."""
        with scoped_session(self.container) as db:
            run_id = db.scalars(
                select(StandaloneChatRun.id).where(
                    StandaloneChatRun.standalone_chat_id == chat_id
                )
            ).one()
            before = db.scalar(select(func.count()).where(Turn.session_id == run_id))
            assert before is not None
            ended = self.clock.now - timedelta(seconds=seconds_ago)
            for seq, handle in enumerate(handles, before + 1):
                db.add(
                    Turn(
                        session_id=run_id,
                        seq=seq,
                        author_user_id=self._user(handle),
                        message="Why does it round down?",
                        words="Why does it round down?",
                        started_at=ended - timedelta(seconds=9),
                        ended_at=ended,
                        cause_code=TurnCause.PERSON,
                    )
                )
            if told:
                chat_changed(self.container, chat_id, "turn_ended", run_id=run_id)

    def change_title(self, chat_id: uuid.UUID) -> None:
        with scoped_session(self.container):
            chat_changed(self.container, chat_id, "titled", run_id=None)

    def read(self, chat_id: uuid.UUID, handle: str) -> None:
        with scoped_session(self.container) as db:
            self.container.standalone_chat_read_service().read(
                chat_id, db.get_one(User, self._user(handle))
            )

    def _user(self, handle: str) -> uuid.UUID:
        db = self.container.db_session()
        user_id: uuid.UUID = db.scalars(
            select(User.id).where(User.handle == handle)
        ).one()
        return user_id


class AtCore:
    """What a person's page finds at the test's Core, which can stop and come back."""

    def __init__(self, own_core: OwnCore) -> None:
        self._own_core = own_core
        self._database = own_core.database()
        self.start()

    def start(self) -> None:
        self.core = self._own_core.start(self._database)

    def stop(self) -> None:
        self._own_core.stop()

    def entries(self, handle: str) -> list[str]:
        """The entries of the navigation that have a dot for them."""
        answer = httpx.get(
            f"{self.core.url}/api/core/ui/badges",
            cookies={"access_token": self.core.token(f"subject-{handle}")},
            timeout=WAIT_SECONDS,
        )
        entries: list[str] = answer.raise_for_status().json()["entries"]
        return entries

    def with_a_dot(self) -> set[str]:
        return {who for who in ("ada", "ben") if self.entries(who) == [ENTRY]}

    def wait_for(self, *handles: str) -> None:
        """Until these have the dot, and nobody else."""
        wait_until(lambda: self.with_a_dot() == set(handles), f"a dot for {handles}")


@pytest.fixture
def chatting(app_of_own_core: Flask) -> Iterator[ChattingApp]:
    chatting = ChattingApp(app_of_own_core)
    yield chatting
    if not chatting.runs.is_shutting_down():
        chatting.runs.shutdown()


@pytest.fixture
def at_core(own_core: OwnCore, chatting: ChattingApp) -> AtCore:
    """A Core with ada and ben and a service user, whom the app has too."""
    at_core = AtCore(own_core)
    core = at_core.core
    core.choose_handle("ada", subject="subject-ada", name="Ada Example")
    core.choose_handle("ben", subject="subject-ben", name="Ben Example")
    core.make_service_user("fleet", "KubeCoder fleet", "subject-fleet")
    chatting.take_the_people_of(core)
    return at_core


def _sends_one() -> bool:
    return SENDS in {thread.name for thread in threading.enumerate()}


class TestADot:
    def test_comes_two_seconds_after_a_reply_and_goes_as_that_is_read(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        bens, adas = chatting.chat(), chatting.chat()
        chatting.start()
        chatting.reply(bens, "ben")
        chatting.clock.wait_for_a_timer()
        chatting.clock.move_on(0.1)
        chatting.reply(adas, "ada")

        # The list that brings ben's dot leaves out hers, which is a tenth of a second short.
        chatting.clock.move_on(1.9)
        at_core.wait_for("ben")
        chatting.clock.wait_for_a_timer()
        chatting.clock.move_on(0.1)
        at_core.wait_for("ada", "ben")

        chatting.read(adas, "ada")
        at_core.wait_for("ben")

    def test_never_comes_for_a_reply_that_was_read_within_the_two_seconds(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        bens, adas = chatting.chat(), chatting.chat()
        chatting.start()
        with page_of_core(at_core.core, "core/badges/ada", "core/badges/ben") as page:
            chatting.reply(adas, "ada")
            chatting.reply(bens, "ben")
            chatting.clock.wait_for_a_timer()
            chatting.clock.move_on(1)
            chatting.change_title(adas)
            chatting.read(adas, "ada")
            chatting.clock.move_on(1)

            # The first that any page hears: ada's dot neither came nor went before.
            assert page.event()["channel"] == "core/badges/ben"
        assert at_core.with_a_dot() == {"ben"}

    def test_is_each_persons_own_where_one_of_two_has_read_the_chat(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        chat_id = chatting.chat()
        chatting.start()
        chatting.reply(chat_id, "ada", "ben")
        chatting.clock.wait_for_a_timer()
        chatting.clock.move_on(2)
        at_core.wait_for("ada", "ben")

        chatting.read(chat_id, "ada")

        at_core.wait_for("ben")

    def test_is_a_persons_alone(self, chatting: ChattingApp, at_core: AtCore) -> None:
        """Core would refuse the whole list for a service user."""
        chatting.reply(chatting.chat(), "ada", "fleet", seconds_ago=2)

        chatting.start()

        at_core.wait_for("ada")


class TestTheList:
    def test_goes_out_whatever_todays_page_is_told_of_a_chat(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        chat_id = chatting.chat()
        chatting.start()
        chatting.reply(chat_id, "ben", seconds_ago=2)
        at_core.wait_for("ben")
        chatting.reply(chat_id, "ada", seconds_ago=2, told=False)

        chatting.change_title(chat_id)

        at_core.wait_for("ada", "ben")

    def test_leaves_out_what_is_young_at_the_apps_start_and_goes_for_each_in_its_time(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        chatting.reply(chatting.chat(), "ada")
        chatting.reply(chatting.chat(), "ben", seconds_ago=1)

        chatting.start()

        chatting.clock.wait_for_a_timer()
        chatting.clock.move_on(1)
        at_core.wait_for("ben")
        chatting.clock.wait_for_a_timer()
        chatting.clock.move_on(1)
        at_core.wait_for("ada", "ben")

    def test_goes_sooner_for_an_older_reply_that_is_saved_behind_a_younger_one(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        chatting.start()
        chatting.reply(chatting.chat(), "ada")
        chatting.clock.wait_for_a_timer()

        chatting.reply(chatting.chat(), "ben", seconds_ago=1)

        bens_time = chatting.clock.now + timedelta(seconds=1)
        wait_until(
            lambda: [timer.at for timer in chatting.clock.waiting] == [bens_time],
            "one timer, for ben's",
        )
        chatting.clock.move_on(1)
        at_core.wait_for("ben")

    def test_leaves_it_out_where_it_goes_every_few_minutes_too(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        chatting.start(every=0.05)

        chatting.reply(chatting.chat(), "ada", told=False)
        chatting.reply(chatting.chat(), "ben", seconds_ago=2, told=False)

        at_core.wait_for("ben")

    def test_keeps_no_reply_waiting_while_core_is_away_and_goes_out_once_it_is_back(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        at_core.stop()
        with listening(list_sender.__name__) as log:
            # A Core of the suite answers before its Keycloak knows this app, and a list that
            # it refuses for that goes again with the next one alone.
            chatting.start(every=0.5)
            log.wait_for(f"The list of {SOURCE} isn't sent: .*")
        chatting.reply(chatting.chat(), "ada", seconds_ago=2)

        at_core.start()

        at_core.wait_for("ada")


class TestHowLongItIsSent:
    def test_until_the_app_ends_which_waits_for_no_reply(
        self, chatting: ChattingApp, at_core: AtCore
    ) -> None:
        chat_id = chatting.chat()
        chatting.start()
        chatting.reply(chat_id, "ada")
        chatting.clock.wait_for_a_timer()
        assert _sends_one()

        chatting.runs.shutdown()

        assert (chatting.clock.waiting, _sends_one()) == ([], False)
        chatting.reply(chat_id, "ada")

    def test_a_command_sends_none(self, chatting: ChattingApp, at_core: AtCore) -> None:
        """An app as the CLI makes it, which fires no STARTUP."""
        chatting.reply(chatting.chat(), "ada", seconds_ago=9)

        assert not _sends_one()
        assert at_core.with_a_dot() == set()

    def test_without_a_core_there_is_none(self, container: ServiceContainer) -> None:
        runs = LifecycleCoordinator(graceful_shutdown_timeout=20)
        badges = CoreBadges(container, container.core_service(), runs)

        runs.fire_startup()
        badges.changed()

        assert not _sends_one()
        runs.shutdown()
