"""This app's copies of the environments, which are Agents': by whose word each changes,
of which environments there is one, and what follows on a stop."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from pilot_platform.events.saved import Event
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.calls import (
    ENVIRONMENT_CHANGED,
    GONE,
    EnvironmentAnswer,
    FleetAnswer,
    ToldEnvironment,
)
from app.database import scoped_session
from app.models import Environment
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.environment_copies import EnvironmentCopies
from app.utils.after_commit import (
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)
from tests.support.agents import no_answer, unanswered
from tests.support.environments import (
    ENV,
    add_environment,
    environment_copy,
    environment_row,
    named_alone,
    reported_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController

OTHER = "env-b"


@pytest.fixture
def copies(container: ServiceContainer) -> EnvironmentCopies:
    copies: EnvironmentCopies = container.environment_copies()
    return copies


@pytest.fixture
def stopped(container: ServiceContainer, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The environments whose stop is followed, once a commit is over."""
    clear_after_commit_callbacks()
    heard: list[str] = []
    monkeypatch.setattr(container.environment_stops(), "stopped", heard.append)
    return heard


def _told(name: str, state: str = "running", env_id: str = ENV) -> ToldEnvironment:
    return ToldEnvironment(id=env_id, name=name, repo="example/Example", state=state)


def _by_an_answer(
    copies: EnvironmentCopies, db: DbSession, told: ToldEnvironment, number: int
) -> None:
    copies.take(db, EnvironmentAnswer(told, number, ()))


def _by_an_event(
    copies: EnvironmentCopies, db: DbSession, told: ToldEnvironment, number: int
) -> None:
    copies.changed(db, Event(number, ENVIRONMENT_CHANGED, told.model_dump(mode="json")))


def _as_it_stands(
    copies: EnvironmentCopies, db: DbSession, told: ToldEnvironment, number: int
) -> None:
    data = told.model_dump(mode="json")
    copies.changed(db, Event(number, ENVIRONMENT_CHANGED, data, as_it_stands=True))


type Way = Callable[[EnvironmentCopies, DbSession, ToldEnvironment, int], None]

EACH_WAY = {
    "an-answer": _by_an_answer,
    "an-event": _by_an_event,
    "as-it-stands": _as_it_stands,
}

each_way = pytest.mark.parametrize("way", EACH_WAY.values(), ids=EACH_WAY.keys())


def _copy(db: DbSession, env_id: str = ENV) -> tuple[Any, ...] | None:
    copy = environment_copy(db, env_id)
    return copy and (copy.name, copy.repo, copy.last_state, copy.as_of)


class TestItsNumber:
    @each_way
    def test_a_copy_takes_what_has_a_higher_one(
        self, session: DbSession, copies: EnvironmentCopies, way: Way
    ) -> None:
        add_environment(session, ENV, "Before", last_state="running").as_of = 7
        session.flush()

        way(copies, session, _told("After", "error"), 8)

        assert _copy(session) == ("After", "example/Example", "error", 8)

    @each_way
    @pytest.mark.parametrize("number", [6, 7])
    def test_and_nothing_that_has_not(
        self,
        session: DbSession,
        copies: EnvironmentCopies,
        stopped: list[str],
        way: Way,
        number: int,
    ) -> None:
        """An older event that comes in behind an answer, say."""
        add_environment(session, ENV, "Newer", last_state="running").as_of = 7
        session.flush()

        way(copies, session, _told("Older", "stopped"), number)

        assert _copy(session) == ("Newer", None, "running", 7)
        run_after_commit_callbacks()
        assert stopped == []

    @each_way
    def test_a_copy_that_agents_never_told_of_takes_any(
        self, session: DbSession, copies: EnvironmentCopies, way: Way
    ) -> None:
        session.add(named_alone(ENV, ENV, last_state=GONE))
        session.flush()

        way(copies, session, _told("Alpha"), 0)

        assert _copy(session) == ("Alpha", "example/Example", "running", 0)

    def test_what_is_this_apps_own_stays(
        self, session: DbSession, copies: EnvironmentCopies
    ) -> None:
        asked_at = datetime.now(UTC)
        add_environment(session, ENV, "Before", halt_requested_at=asked_at)

        _by_an_event(copies, session, _told("After"), 8)

        copy = environment_copy(session)
        assert copy is not None
        assert (copy.name, copy.halt_requested_at) == ("After", asked_at)


class TestOfWhichThereIsOne:
    @pytest.mark.parametrize("way", [_by_an_event, _as_it_stands])
    def test_an_event_makes_none(
        self, session: DbSession, copies: EnvironmentCopies, way: Way
    ) -> None:
        """Agents tells of the whole fleet, and a text's names are read from every
        copy."""
        way(copies, session, _told("Untouched"), 8)

        assert _copy(session) is None

    def test_an_answer_makes_one(
        self, session: DbSession, copies: EnvironmentCopies
    ) -> None:
        _by_an_answer(copies, session, _told("Alpha"), 8)

        assert _copy(session) == ("Alpha", "example/Example", "running", 8)


class TestTheFirstTouch:
    """Pilot's first touch of an environment, the controller asked for it: by a caller
    that has no more to do with it, or by one that writes what names it, `asking-first`
    and taking the answer then."""

    @pytest.fixture(params=["alone", "asking-first"])
    def touch(
        self,
        request: pytest.FixtureRequest,
        session: DbSession,
        copies: EnvironmentCopies,
    ) -> Callable[[str], None]:
        if request.param == "alone":
            return copies.touch

        def ask_first(env_id: str) -> None:
            answer = copies.first_told(session, env_id)
            if answer is not None:
                copies.take(session, answer)

        return ask_first

    @pytest.mark.parametrize("named", [False, True])
    def test_it_asks_once_and_makes_a_row_on_each_side(
        self,
        session: DbSession,
        touch: Callable[[str], None],
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        named: bool,
    ) -> None:
        """`named` where a transcript or a conversation has named it before."""
        if named:
            session.add(named_alone(ENV, ENV))
            session.flush()
        fake_controller.add_environment(
            ENV, name="Alpha", status="running", exempt=True
        )

        touch(ENV)
        touch(ENV)

        copy = _copy(session)
        assert copy is not None
        assert copy[:3] == ("Alpha", "example/Example", "running")
        assert copy[3] is not None
        row = environment_row(session)
        assert row is not None and (row.name, row.exempt) == ("Alpha", True)
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_a_copy_that_agents_told_of_is_left_and_nobody_is_asked(
        self,
        session: DbSession,
        touch: Callable[[str], None],
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        add_environment(session, ENV, "Held", last_state=GONE)

        touch(ENV)

        assert _copy(session) == ("Held", None, GONE, 0)
        assert fake_controller.calls == []

    @pytest.mark.parametrize("known", ["nowhere", "as-gone", "by-its-name"])
    def test_one_that_kubecoder_has_not_is_its_refusal(
        self,
        session: DbSession,
        touch: Callable[[str], None],
        controller_client: ControllerClient,
        known: str,
    ) -> None:
        if known == "as-gone":
            reported_environment(session).last_state = GONE
            session.delete(environment_copy(session))
        elif known == "by-its-name":
            session.add(named_alone(ENV, ENV))
        session.flush()
        had = _copy(session)

        with pytest.raises(ControllerProblem) as refused:
            touch(ENV)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        assert _copy(session) == had

    @no_answer
    def test_one_that_agents_doesnt_answer_makes_no_copy_and_can_be_made_again(
        self,
        container: ServiceContainer,
        session: DbSession,
        copies: EnvironmentCopies,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        arrived: bool,
    ) -> None:
        fake_controller.add_environment(ENV, name="Alpha", status="running")
        with unanswered(container, "environment", arrived=arrived):
            with pytest.raises(ControllerUnreachable):
                copies.touch(ENV)
        assert _copy(session) is None
        assert (environment_row(session) is not None) is arrived

        copies.touch(ENV)

        copy = _copy(session)
        assert copy is not None and copy[0] == "Alpha"
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_the_answer_alone_makes_no_copy(
        self,
        session: DbSession,
        copies: EnvironmentCopies,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        """What is refused behind the ask leaves the record without one."""
        fake_controller.add_environment(ENV, name="Alpha")

        assert copies.first_told(session, ENV) is not None

        assert _copy(session) is None

    @pytest.mark.parametrize("known", [False, True])
    def test_kubecoder_is_asked_for_one_that_has_to_be_there_whoever_has_it(
        self,
        session: DbSession,
        copies: EnvironmentCopies,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        known: bool,
    ) -> None:
        """A work item is placed by name where it is to start (DB 344)."""
        if known:
            reported_environment(session)

        with pytest.raises(ControllerProblem) as refused:
            copies.asked(session, ENV)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        assert fake_controller.calls == [f"GET /environments/{ENV}"]

    def test_the_ask_ends_the_transaction_and_lets_its_locks_go(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Agents has a transaction of its own, on a connection that the caller has to
        have given back, and may need what the caller had locked."""
        container: ServiceContainer = committed_app.container
        fake_controller.add_environment(ENV, name="Alpha")
        with scoped_session(container) as db:
            add_environment(db, OTHER, "Locked")
        agents = container.agents()
        ask = agents.environment
        open_at_the_ask: list[bool] = []

        def environment(env_id: str, *, afresh: bool = False) -> EnvironmentAnswer:
            open_at_the_ask.append(db.in_transaction())
            answer: EnvironmentAnswer = ask(env_id, afresh=afresh)
            return answer

        monkeypatch.setattr(agents, "environment", environment)
        with scoped_session(container) as db:
            db.scalars(select(Environment).with_for_update()).all()

            answer = container.environment_copies().first_told(db, ENV)

        assert answer is not None and answer.environment.name == "Alpha"
        assert open_at_the_ask == [False]


class TestAnAnswerToAnAct:
    """Of what is no touch of Pilot's: a person's act on an environment, say."""

    def test_it_brings_the_copy_up_to_date(
        self, session: DbSession, copies: EnvironmentCopies
    ) -> None:
        add_environment(session, ENV, "Before", last_state="running")

        copies.heard(session, EnvironmentAnswer(_told("After"), 8, ()))

        assert _copy(session) == ("After", "example/Example", "running", 8)

    def test_it_makes_none(self, session: DbSession, copies: EnvironmentCopies) -> None:
        copies.heard(session, EnvironmentAnswer(_told("Untouched"), 8, ()))

        assert _copy(session) is None


class TestAMention:
    """By its id in the transaction that names it, and as Agents has it behind the
    commit of that."""

    @pytest.fixture(autouse=True)
    def nothing_to_follow(self) -> None:
        clear_after_commit_callbacks()

    def test_it_is_as_agents_has_it_with_nobody_asked(
        self, session: DbSession, copies: EnvironmentCopies
    ) -> None:
        reported_environment(session)
        session.delete(environment_copy(session))
        session.flush()

        copies.mention(session, ENV)

        assert _copy(session) == (ENV, None, None, None)
        run_after_commit_callbacks()
        copy = _copy(session)
        assert copy is not None
        assert (copy[0], copy[2], copy[3] is not None) == ("Env-A", "running", True)

    def test_it_is_so_behind_the_commit_that_named_it(
        self, committed_app: Flask
    ) -> None:
        """Agents is asked once the caller has given its connection back."""
        container: ServiceContainer = committed_app.container
        container.agents().put_environment(ENV, "Alpha")

        with scoped_session(container) as db:
            container.environment_copies().mention(db, ENV)
            assert _copy(db) == (ENV, None, None, None)

        with scoped_session(container) as db:
            copy = _copy(db)
            assert copy is not None and copy[0] == "Alpha"

    @pytest.mark.parametrize("known", [False, True])
    def test_one_of_no_environment_of_the_fleet_goes_by_its_id(
        self, session: DbSession, copies: EnvironmentCopies, known: bool
    ) -> None:
        if known:
            reported_environment(session).last_state = GONE
            session.delete(environment_copy(session))
            session.flush()

        copies.mention(session, ENV)
        run_after_commit_callbacks()

        assert _copy(session) == (ENV, None, None, None)

    @no_answer
    def test_one_that_agents_doesnt_answer_for_stays_by_its_id_until_it_is_told_of(
        self,
        container: ServiceContainer,
        session: DbSession,
        copies: EnvironmentCopies,
        arrived: bool,
    ) -> None:
        """Its next event brings it in, or the next list of the fleet."""
        reported_environment(session)
        session.delete(environment_copy(session))
        session.flush()

        with unanswered(container, "known_environment", arrived=arrived):
            copies.mention(session, ENV)
            run_after_commit_callbacks()

        assert _copy(session) == (ENV, None, None, None)
        _by_an_event(copies, session, _told("Alpha"), 8)
        assert _copy(session) == ("Alpha", "example/Example", "running", 8)

    def test_one_that_is_there_is_left(
        self, session: DbSession, copies: EnvironmentCopies
    ) -> None:
        reported_environment(session).name = "Renamed since"
        session.flush()

        copies.mention(session, ENV)
        run_after_commit_callbacks()

        copy = _copy(session)
        assert copy is not None and copy[0] == "Env-A"


class TestAList:
    def test_it_fills_the_copies_that_agents_never_told_of_or_they_are_gone(
        self, session: DbSession, copies: EnvironmentCopies
    ) -> None:
        for env_id in ("env-listed", "env-unread", "env-left"):
            session.add(named_alone(env_id, env_id))
        add_environment(session, "env-told", "Told", last_state="stopped")
        session.flush()

        copies.listed(
            FleetAnswer(
                environments={
                    env_id: _told("Listed", env_id=env_id)
                    for env_id in ("env-listed", "env-untouched")
                },
                unread=frozenset({"env-unread"}),
                as_of=3,
            )
        )

        assert _copy(session, "env-listed") == (
            "Listed",
            "example/Example",
            "running",
            3,
        )
        assert _copy(session, "env-unread") == ("env-unread", None, None, None)
        assert _copy(session, "env-left") == ("env-left", None, GONE, None)
        # Agents tells of it by an event.
        assert _copy(session, "env-told") == ("Told", None, "stopped", 0)
        assert _copy(session, "env-untouched") is None


class TestThePages:
    """They read a chat's environment from its copy, and read it at each change of the
    fleet. Agents tells them of one as KubeCoder reports it, before the copy has it."""

    @pytest.fixture
    def pages(
        self, container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
    ) -> list[str]:
        """Each time that they are told to read again."""
        clear_after_commit_callbacks()
        told: list[str] = []
        monkeypatch.setattr(
            container.environment_pages(), "read_again", lambda: told.append("again")
        )
        return told

    @each_way
    @pytest.mark.parametrize(
        "to",
        [("Renamed", "running"), ("Alpha", GONE)],
        ids=["renamed", "gone"],
    )
    def test_they_read_again_once_the_copy_is_committed(
        self,
        session: DbSession,
        copies: EnvironmentCopies,
        pages: list[str],
        way: Way,
        to: tuple[str, str],
    ) -> None:
        add_environment(
            session, ENV, "Alpha", repo="example/Example", last_state="running"
        )

        way(copies, session, _told(*to), 8)

        assert pages == []
        run_after_commit_callbacks()
        assert pages == ["again"]

    def test_a_change_that_no_page_shows_of_a_copy_has_them_read_nothing(
        self, session: DbSession, copies: EnvironmentCopies, pages: list[str]
    ) -> None:
        add_environment(
            session, ENV, "Alpha", repo="example/Example", last_state="running"
        )

        _by_an_event(copies, session, _told("Alpha", "stopping"), 8)

        run_after_commit_callbacks()
        assert pages == []


class TestAStop:
    @each_way
    @pytest.mark.parametrize("state", ["stopping", "stopped", "deleting", GONE])
    def test_it_is_followed_once_the_copy_is_committed(
        self,
        session: DbSession,
        copies: EnvironmentCopies,
        stopped: list[str],
        way: Way,
        state: str,
    ) -> None:
        add_environment(session, ENV, "Alpha", last_state="running")

        way(copies, session, _told("Alpha", state), 8)

        assert stopped == []
        run_after_commit_callbacks()
        assert stopped == [ENV]

    @pytest.mark.parametrize("state", ["provisioning", "starting", "running", "error"])
    def test_a_restart_or_a_running_one_is_not(
        self,
        session: DbSession,
        copies: EnvironmentCopies,
        stopped: list[str],
        state: str,
    ) -> None:
        add_environment(session, ENV, "Alpha", last_state="stopped")

        _by_an_event(copies, session, _told("Alpha", state), 8)

        run_after_commit_callbacks()
        assert stopped == []
