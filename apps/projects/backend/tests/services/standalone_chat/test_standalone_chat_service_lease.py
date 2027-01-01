"""A message to a chat's open run and the lease for it, which Agents has before KubeCoder has
the message: what a step of another process does on the way, a second message beside the
first, one that is refused or fails, and an app that ends. On real commits, since the locks
decide it."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import delete, select

from app import models
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.models import (
    LeaseRegistration,
    StandaloneChatRun,
    StoreUpdate,
    Turn,
    User,
)
from app.models.reference import RecordKind, SessionState, StoreUpdateAct, UserKind
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller_records import FakeControllerProblem
from app.services.lease_sender import HOLDER
from app.services.session_record_service import read_records
from app.services.standalone_chat_use import run_chat
from tests.services.standalone_chat.support import CWD, ENV, ENV_NAME, REPO, _Chats
from tests.support.agents import no_answer, unanswered
from tests.support.app_runs import AppRun, AppRuns
from tests.support.environments import chat_run
from tests.support.fake_controller import FAKE_CONTROLLER_TOKEN, client_of
from tests.support.leases import (
    KEPT_RUNNING,
    by_reason,
    held_at_agents,
    held_here,
    last_list,
    leases,
    registered,
    waiting_lease,
)
from tests.support.locks import in_thread
from tests.support.sign_in import sign_in
from tests.support.supervisor import wait_until

TITLE = "Why the badge renders twice"
WORDS = "And the header?"

ITS_LEASE = {TITLE: (ENV, KEPT_RUNNING)}

UNREGISTERED = "before its registration"
REGISTERED = "behind the registration's commit"
ANSWERED = "behind Agents' answer"
LOCKED = "under the chat's lock"
AT_KUBECODER = "while KubeCoder takes the message"
TAKEN = "behind KubeCoder's answer"
UNCOMMITTED = "before the commit"

POINTS = [REGISTERED, ANSWERED, LOCKED, AT_KUBECODER, TAKEN, UNCOMMITTED]
"""Where a message is on its way with its registration there, in their order."""

NOT_LOCKED = (REGISTERED, ANSWERED)


class _Chat:
    """A chat at rest whose open run has its session at KubeCoder, and Ada, who writes in
    it."""

    def __init__(self, container: ServiceContainer, fake: _Chats) -> None:
        self.container = container
        self.fake = fake
        self.at_kubecoder: list[dict[str, Any]] = []
        """What Agents had as each message came in at KubeCoder."""
        self._then: tuple[str, Callable[[], None]] | None = None

        created = container.controller_sessions().create_headless_session(
            ENV, HeadlessCreateRequest(cwd=CWD)
        )
        self.session = created.name
        container.environment_copies().touch(ENV)
        with scoped_session(container) as db:
            ada = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            db.add(ada)
            run = chat_run(db, SessionState.IDLE, ENV)
            run.controller_session = created.name
            db.flush()
            chat = run_chat(db, run.id)
            assert chat.title == TITLE
            self.ada, self.id, self.run = ada.id, chat.id, run.id
        fake.during_send = self._comes_in

    def says(self, words: str = WORDS) -> Turn:
        with scoped_session(self.container) as db:
            turn: Turn = self.container.standalone_chat_service().send(
                self.id, db.get_one(User, self.ada), words
            )
            self._gets_to(UNCOMMITTED)
            return turn

    def read(self) -> tuple[SessionState, list[str | None]]:
        """The state of its run, and what each Turn of it says, that one's error where it
        has one."""
        with scoped_session(self.container) as db:
            state = db.get_one(models.Session, self.run).state_code
            turns = db.scalars(select(Turn).order_by(Turn.id)).all()
            return state, [turn.error or turn.words for turn in turns]

    def is_marked(self) -> list[bool]:
        """Of each registration, whether it stands ahead of a message."""
        with scoped_session(self.container) as db:
            return [row.ahead_since is not None for row in registered(db)]

    @contextmanager
    def then(self, point: str, what: Callable[[], Any]) -> Iterator[None]:
        """`what` is done once, on another thread, as the next message gets to `point`."""
        lines = self.container.lease_registrations()
        agents = self.container.agents()
        relays = self.container.relay_service()
        steps, take, send = lines.step, agents.take_leases, relays.send

        def step(*args: Any, **kwargs: Any) -> Any:
            self._gets_to(UNREGISTERED)
            return steps(*args, **kwargs)

        def take_leases(*args: Any) -> Any:
            self._gets_to(REGISTERED)
            answer = take(*args)
            self._gets_to(ANSWERED)
            return answer

        def sends(*args: Any, **kwargs: Any) -> Any:
            self._gets_to(LOCKED)
            turn = send(*args, **kwargs)
            self._gets_to(TAKEN)
            return turn

        self._then = (point, what)
        setattr(lines, "step", step)  # noqa: B010
        setattr(agents, "take_leases", take_leases)  # noqa: B010
        setattr(relays, "send", sends)  # noqa: B010
        try:
            yield
        finally:
            for service, call in (
                (lines, "step"),
                (agents, "take_leases"),
                (relays, "send"),
            ):
                delattr(service, call)
            left, self._then = self._then, None
            assert left is None, f"no message got {point}"

    def _gets_to(self, point: str) -> None:
        if self._then is not None and self._then[0] == point:
            what, self._then = self._then[1], None
            in_thread(what).result()

    def _comes_in(self) -> None:
        self.at_kubecoder.append(held_at_agents(self.container))
        self._gets_to(AT_KUBECODER)


@pytest.fixture(autouse=True)
def _ample(ample_checks: None) -> None:
    """The whole apps' checks have the time that they take."""


@pytest.fixture
def fake() -> Iterator[_Chats]:
    served = _Chats(keepalive_seconds=0.2)
    served.add_environment(ENV, name=ENV_NAME, repo=REPO, status="running")
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def chat(committed_app: Flask, fake: _Chats) -> _Chat:
    client_of(committed_app.container, fake)
    return _Chat(committed_app.container, fake)


def _another_start(container: ServiceContainer) -> str | None:
    """The environment that another start gets now."""
    with scoped_session(container) as db:
        lease = waiting_lease(db, REPO)
        container.environment_pool().take(db, REPO, lease.id)
        return lease.environment_id


def _step(container: ServiceContainer, *, looks: bool = False) -> None:
    """A list of another process, which `looks` for a mark that is left over."""
    listed = container.lease_registrations().bring_in_line(looks_for_left_marks=looks)
    container.agents().take_leases(HOLDER, listed.number, listed.leases)


class TestItsWay:
    def test_kubecoder_has_it_behind_its_lease_and_the_commit_takes_the_mark_off(
        self, chat: _Chat
    ) -> None:
        turn = chat.says()

        assert (turn.words, turn.error) == (WORDS, None)
        assert chat.fake.sent == ["The message, from ada:\n" + WORDS]
        assert chat.at_kubecoder == [ITS_LEASE]
        assert chat.read() == (SessionState.RUNNING, [WORDS])
        assert (held_here(chat.container), chat.is_marked()) == (ITS_LEASE, [False])
        _step(chat.container)
        assert held_at_agents(chat.container) == ITS_LEASE

    @pytest.mark.parametrize("looks", [False, True], ids=["a-step", "the-round"])
    @pytest.mark.parametrize("point", POINTS)
    def test_a_step_of_another_process_never_leaves_it_without_its_lease(
        self, chat: _Chat, point: str, looks: bool
    ) -> None:
        """The round takes the mark off where nobody has the chat locked, which is before
        KubeCoder is called: the message then asks for its lease again."""
        behind_the_step: list[dict[str, Any]] = []

        def another() -> None:
            _step(chat.container, looks=looks)
            behind_the_step.append(held_at_agents(chat.container))

        with chat.then(point, another):
            chat.says()

        lets_go = looks and point in NOT_LOCKED
        assert behind_the_step == [{} if lets_go else ITS_LEASE]
        assert chat.at_kubecoder == [ITS_LEASE]
        assert chat.read() == (SessionState.RUNNING, [WORDS])
        _step(chat.container, looks=True)
        assert held_at_agents(chat.container) == ITS_LEASE
        assert chat.is_marked() == [False]

    def test_one_in_the_store_goes_under_the_stores_lease(self, chat: _Chat) -> None:
        with scoped_session(chat.container) as db:
            made = datetime.now(UTC)
            db.add(
                StoreUpdate(
                    act_code=StoreUpdateAct.CREATE,
                    environment_id=ENV,
                    made_at=made,
                    stopped_at=made,
                    acted_at=made,
                    reconciled_at=made,
                    lifted_at=made,
                )
            )

        with unanswered(chat.container, "take_leases", arrived=False) as lost:
            turn = chat.says()

        assert (turn.error, lost) == (None, [])
        assert held_here(chat.container) == {}


class TestInOneOfThePool:
    """Another start that asks for an environment while the message is on its way passes
    over the chat's."""

    @pytest.fixture(autouse=True)
    def _pooled(self, chat: _Chat) -> None:
        with scoped_session(chat.container) as db:
            row = db.get_one(AgentsEnvironment, ENV)
            row.pooled, row.repo = True, REPO
            row.server_created_at = row.server_started_at = datetime.now(UTC)

    @pytest.mark.parametrize(
        ("point", "step"),
        [
            *((point, None) for point in POINTS if point != REGISTERED),
            *((point, "a-step") for point in POINTS),
            *((point, "the-round") for point in POINTS if point not in NOT_LOCKED),
        ],
    )
    def test_from_its_lease_on_no_other_start_gets_it(
        self, chat: _Chat, point: str, step: str | None
    ) -> None:
        """Also where another process brings the registrations in line at that moment."""
        got: list[str | None] = []

        def asks() -> None:
            if step is not None:
                _step(chat.container, looks=step == "the-round")
            got.append(_another_start(chat.container))

        with chat.then(point, asks):
            chat.says()
        asks()

        assert got == [None, None]
        assert [leases[TITLE] for leases in chat.at_kubecoder] == [ITS_LEASE[TITLE]]

    def test_between_its_turns_another_start_gets_it(self, chat: _Chat) -> None:
        _step(chat.container)

        assert _another_start(chat.container) == ENV


class TestASecondMessage:
    @pytest.mark.parametrize("point", [UNREGISTERED, REGISTERED, ANSWERED])
    def test_the_one_that_has_the_chat_first_is_taken_and_the_other_refused(
        self, chat: _Chat, point: str
    ) -> None:
        """Both stand behind the one registration, and the one that is refused takes
        nothing from the other. One that comes to its registration behind the other's
        commit marks a chat in which Claude is answering, and takes that off again."""
        with (
            chat.then(point, lambda: chat.says("The second")),
            pytest.raises(InvalidOperationException, match="a turn is in flight"),
        ):
            chat.says("The first")

        assert chat.read() == (SessionState.RUNNING, ["The second"])
        assert chat.at_kubecoder == [ITS_LEASE]
        assert chat.is_marked() == [False]
        _step(chat.container)
        assert held_at_agents(chat.container) == ITS_LEASE

    def test_one_whose_lease_the_other_let_go_asks_for_it_again(
        self, chat: _Chat
    ) -> None:
        """KubeCoder refuses the second, whose mark was the first's too."""

        def refused() -> None:
            chat.fake.during_send = _refusal(409, "session-busy")
            with pytest.raises(InvalidOperationException):
                chat.says("The second")
            _step(chat.container)
            assert held_at_agents(chat.container) == {}
            chat.fake.during_send = chat._comes_in

        with chat.then(ANSWERED, refused):
            chat.says("The first")

        assert chat.at_kubecoder == [ITS_LEASE]
        assert chat.read() == (SessionState.RUNNING, ["The first"])
        assert chat.is_marked() == [False]


class TestOneThatDoesNotGo:
    def test_refused_by_kubecoder_it_leaves_no_mark_and_no_lease(
        self, chat: _Chat
    ) -> None:
        chat.fake.busy(ENV, chat.session)

        with pytest.raises(InvalidOperationException, match="a turn is in flight"):
            chat.says()

        assert chat.read() == (SessionState.IDLE, [])
        assert chat.is_marked() == [False]
        _step(chat.container)
        assert (held_here(chat.container), held_at_agents(chat.container)) == ({}, {})

    def test_failed_at_kubecoder_it_leaves_no_mark_and_no_lease(
        self, chat: _Chat
    ) -> None:
        chat.fake.during_send = _refusal(502, "worker-unreachable")

        turn = chat.says()

        assert turn.error is not None
        assert chat.is_marked() == [False]
        _step(chat.container)
        assert held_at_agents(chat.container) == {}

    @no_answer
    def test_without_an_answer_it_fails_as_with_a_silent_kubecoder(
        self, chat: _Chat, arrived: bool
    ) -> None:
        with unanswered(chat.container, "take_leases", arrived=arrived):
            turn = chat.says()

        assert turn.error is not None and "did not answer" in turn.error
        assert chat.fake.sent == []
        assert chat.read() == (SessionState.IDLE, [turn.error])
        with scoped_session(chat.container) as db:
            [sent, failed] = read_records(db, chat.run, limit=10)
            assert sent.record.kind_code == RecordKind.SEND
            assert failed.record.payload == {
                "type": "send-failed",
                "reason": turn.error,
            }
        assert chat.is_marked() == [False]
        _step(chat.container)
        assert held_at_agents(chat.container) == {}

        assert chat.says("Again").error is None
        assert chat.at_kubecoder == [ITS_LEASE]

    def test_one_in_an_environment_that_agents_lacks_goes_once_agents_has_it(
        self, chat: _Chat
    ) -> None:
        _forget(chat.container)

        assert chat.says().error is None

        assert chat.at_kubecoder == [ITS_LEASE]

    def test_one_in_an_environment_that_kubecoder_lacks_fails_in_its_words(
        self, chat: _Chat
    ) -> None:
        _forget(chat.container)
        chat.fake.remove_environment(ENV)

        turn = chat.says()

        assert turn.error is not None and f"environment {ENV}" in turn.error
        assert chat.is_marked() == [False]


class TestInARequest:
    def test_the_requests_transaction_ends_before_agents_is_asked(
        self, committed_app: Flask, chat: _Chat
    ) -> None:
        """The guards see one connection at a time, and neither side's tables beside the
        other's."""
        client = committed_app.test_client()
        sign_in(client)

        response = client.post(
            f"/api/projects/ui/chat/{chat.id}/messages", json={"words": WORDS}
        )

        assert (response.status_code, response.get_json()["error"]) == (201, None)
        assert chat.at_kubecoder == [ITS_LEASE]
        assert chat.read() == (SessionState.RUNNING, [WORDS])
        assert chat.is_marked() == [False]


@pytest.fixture
def whole_apps(fake: _Chats, app_runs: AppRuns) -> AppRuns:
    """`app_runs`, whose apps stop while `fake` still serves: asked for behind it, they
    are torn down before it. A stream that the controller ends as its app closes it can
    have that close raise, and the app's later loops are then never told to stop."""
    return app_runs


class TestWholeApps:
    """With their loops, which send a list where one is asked for."""

    @pytest.mark.parametrize(
        "refusal", [(409, "session-busy"), (502, "worker-unreachable")]
    )
    def test_the_lease_of_one_that_does_not_go_goes_by_itself(
        self, whole_apps: AppRuns, fake: _Chats, refusal: tuple[int, str]
    ) -> None:
        chat = _Chat(_app(whole_apps, fake).container, fake)
        fake.during_send = _refusal(*refusal)

        with scoped_session(chat.container) as db:
            person = db.get_one(User, chat.ada)
            try:
                chat.container.standalone_chat_service().send(chat.id, person, WORDS)
            except InvalidOperationException:
                assert refusal[1] == "session-busy"

        wait_until(lambda: held_at_agents(chat.container) == {}, "the lease gone")
        assert held_here(chat.container) == {}

    def test_of_a_run_that_closes_on_the_way_the_next_one_takes_the_message(
        self, whole_apps: AppRuns, fake: _Chats
    ) -> None:
        """Its lease is its start's from there on."""
        chat = _Chat(_app(whole_apps, fake).container, fake)
        fake.put_file(ENV, "/work/Example/README.md", b"# Example\n")

        def close() -> None:
            with scoped_session(chat.container) as db:
                run = db.get_one(StandaloneChatRun, chat.run)
                run.closed_at = datetime.now(UTC)
                db.get_one(models.Session, chat.run).state_code = SessionState.ENDED

        with chat.then(ANSWERED, close):
            turn = chat.says()

        assert turn.session_id != chat.run
        assert chat.is_marked() == [False]
        wait_until(lambda: len(chat.at_kubecoder) == 1, "the message at KubeCoder")
        assert chat.at_kubecoder == [ITS_LEASE]

    @pytest.mark.parametrize(
        ("end", "at_agents", "sent"),
        [
            pytest.param(
                {"behind": "lease_registrations"}, set(), 0, id="before-the-list"
            ),
            pytest.param(
                {"behind": "agents.leases"}, {TITLE}, 0, id="before-kubecoder-has-it"
            ),
            pytest.param({"before": "turns"}, {TITLE}, 1, id="behind-kubecoder"),
        ],
    )
    def test_where_the_app_ends_on_the_way_the_next_one_takes_the_mark_off(
        self,
        whole_apps: AppRuns,
        fake: _Chats,
        end: dict[str, Any],
        at_agents: set[str],
        sent: int,
    ) -> None:
        """The lease stands until then. The record knows nothing of a message that
        KubeCoder had taken already, and the environment is as free as it says."""
        run = _app(whole_apps, fake)
        chat = _Chat(run.container, fake)
        fake.during_send = None
        with run.ended(**end):
            chat.says()

        assert len(fake.sent) == sent
        with run.on_its_own() as db:
            assert by_reason(leases(db)).keys() == at_agents
            [left] = db.scalars(select(LeaseRegistration)).all()
            assert left.ahead_since is not None
            # Long ago, it is as much on its way as before.
            left.ahead_since = datetime(2021, 3, 4, tzinfo=UTC)

        container = _app(whole_apps, fake).container

        wait_until(lambda: held_here(container) == {}, "the registration gone")
        wait_until(lambda: held_at_agents(container) == {}, "the lease gone")

    def test_the_mark_of_a_message_on_its_way_stays_at_another_apps_start(
        self, whole_apps: AppRuns, fake: _Chats
    ) -> None:
        """Two run beside each other for a while, and the new one looks for left marks as
        it starts."""
        chat = _Chat(_app(whole_apps, fake).container, fake)

        def start() -> None:
            before = last_list(chat.container)
            _app(whole_apps, fake)
            wait_until(
                lambda: last_list(chat.container) > before, "the new app's first list"
            )

        with chat.then(AT_KUBECODER, start):
            chat.says()

        assert held_at_agents(chat.container) == ITS_LEASE
        assert chat.is_marked() == [False]


def _app(app_runs: AppRuns, fake: _Chats) -> AppRun:
    return app_runs.start(
        controller_url=fake.url,
        controller_token=FAKE_CONTROLLER_TOKEN,
        scheduler_tick_seconds=3600,
    )


def _forget(container: ServiceContainer) -> None:
    """Agents has none of the environment."""
    with scoped_session(container) as db:
        db.execute(delete(AgentsEnvironment).where(AgentsEnvironment.id == ENV))


def _refusal(status: int, problem: str) -> Callable[[], None]:
    def refuse() -> None:
        raise FakeControllerProblem(status, problem, "not now")

    return refuse
