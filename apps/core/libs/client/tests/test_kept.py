"""What is kept: when what a token is checked with is read, and what goes on while it
can't be, and when an app's own token is asked for. The reads and the askings are the
suite's own functions; Core's suite has them by its own routes."""

import threading
import time
from collections.abc import Callable, Iterator

import pytest

from pilot_core_client.app_token import AppTokenSchema
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.kept import AHEAD_SECONDS, KeptCheck, KeptToken
from pilot_core_client.sign_in import SignInCheckSchema
from pilot_core_client.tokens import CannotCheckYetError, UnknownKeyError
from tests.realm import Realm, new_key

SECOND = "the-second-key"


class Given:
    """What the realm gives, and nothing while it is away; `reads` counts how often it
    was asked."""

    def __init__(self, realm: Realm) -> None:
        self.realm = realm
        self.reads = 0
        self.away = False

    def __call__(self) -> SignInCheckSchema:
        self.reads += 1
        if self.away:
            raise UnavailableError("the realm is away")
        return self.realm.check_with()


@pytest.fixture
def given() -> Given:
    return Given(Realm())


@pytest.fixture
def start() -> Iterator[Callable[[KeptCheck], KeptCheck]]:
    """Starts a check, which the test's end stops."""
    started: list[KeptCheck] = []

    def begin(check: KeptCheck) -> KeptCheck:
        started.append(check)
        check.start()
        return check

    yield begin
    for check in started:
        check.stop()


def until(there: Callable[[], bool]) -> None:
    deadline = time.perf_counter() + 5
    while not there():
        assert time.perf_counter() < deadline, "it did not come in time"
        time.sleep(0.005)


class TestWhenItIsRead:
    def test_nothing_can_be_checked_before_it_was(self, given: Given) -> None:
        check = KeptCheck(given)

        assert check.given is None
        with pytest.raises(CannotCheckYetError):
            check.check(given.realm.token())
        assert given.reads == 0

    def test_it_goes_on_trying_until_it_is_there(
        self, given: Given, start: Callable[[KeptCheck], KeptCheck]
    ) -> None:
        given.away = True
        check = start(KeptCheck(given, retry=0.01))
        until(lambda: given.reads > 2)
        assert check.given is None

        given.away = False
        until(lambda: check.given is not None)

        assert check.check(given.realm.token()).let_in

    def test_it_is_read_again_now_and_then(
        self, given: Given, start: Callable[[KeptCheck], KeptCheck]
    ) -> None:
        start(KeptCheck(given, every=0.01))

        until(lambda: given.reads > 3)

    def test_one_that_was_read_waits_for_the_next_and_not_for_a_try(
        self, given: Given, start: Callable[[KeptCheck], KeptCheck]
    ) -> None:
        check = start(KeptCheck(given, every=60, retry=0.001))
        until(lambda: check.given is not None)
        time.sleep(0.05)

        assert given.reads == 1

    def test_stopped_it_reads_no_more_and_goes_on_checking(self, given: Given) -> None:
        check = KeptCheck(given, every=0.01)
        check.start()
        until(lambda: given.reads > 1)

        check.stop()
        time.sleep(0.05)
        reads = given.reads
        time.sleep(0.05)

        assert given.reads == reads
        assert check.check(given.realm.token()).let_in

    def test_a_check_reads_nothing(self, given: Given) -> None:
        check = KeptCheck(given)
        check.read()

        for _ in range(5):
            check.check(given.realm.token())

        assert given.reads == 1


class TestWhileNobodyAnswers:
    def test_it_goes_on_with_what_it_has(self, given: Given) -> None:
        check = KeptCheck(given)
        assert check.read()
        kept = check.given

        given.away = True

        assert not check.read()
        assert check.given == kept
        assert check.check(given.realm.token()).let_in

    def test_the_log_says_it_once_and_when_it_is_over(
        self, given: Given, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level("INFO")
        check = KeptCheck(given)
        given.away = True
        for _ in range(3):
            check.read()
        given.away = False
        for _ in range(3):
            check.read()

        assert [record.getMessage() for record in caplog.records] == [
            "Cannot read what a sign-in is checked with: the realm is away",
            "What a sign-in is checked with was read again",
        ]


class TestAKeyThatIsNotKnown:
    def test_it_is_read_again_and_the_token_is_good(self, given: Given) -> None:
        check = KeptCheck(given)
        check.read()
        given.realm.keys[SECOND] = new_key()

        token = given.realm.token(key=given.realm.keys[SECOND], named=SECOND)

        assert check.check(token).let_in
        assert given.reads == 2

    def test_made_up_tokens_have_it_read_once_in_a_while(self, given: Given) -> None:
        check = KeptCheck(given)
        check.read()

        for number in range(5):
            with pytest.raises(UnknownKeyError):
                check.check(given.realm.token(named=f"made-up-{number}"))

        assert given.reads == 2

    def test_a_while_later_it_is_read_again(self, given: Given) -> None:
        check = KeptCheck(given, pause=0.02)
        check.read()
        with pytest.raises(UnknownKeyError):
            check.check(given.realm.token(named="made-up"))
        time.sleep(0.03)
        given.realm.keys[SECOND] = new_key()

        token = given.realm.token(key=given.realm.keys[SECOND], named=SECOND)

        assert check.check(token).let_in

    def test_while_nobody_answers_the_token_is_no_good(self, given: Given) -> None:
        check = KeptCheck(given)
        check.read()
        given.away = True

        with pytest.raises(UnknownKeyError):
            check.check(given.realm.token(named=SECOND))

        assert check.check(given.realm.token()).let_in

    def test_those_that_come_at_once_wait_for_one_read(self, given: Given) -> None:
        asked = threading.Event()
        answer = threading.Event()
        held = False

        def read() -> SignInCheckSchema:
            if held:
                asked.set()
                assert answer.wait(5)
            return given()

        check = KeptCheck(read)
        check.read()
        held = True
        given.realm.keys[SECOND] = new_key()
        token = given.realm.token(key=given.realm.keys[SECOND], named=SECOND)
        let_in: list[bool] = []
        calls = [
            threading.Thread(target=lambda: let_in.append(check.check(token).let_in))
            for _ in range(4)
        ]
        for call in calls:
            call.start()
        assert asked.wait(5)
        answer.set()
        for call in calls:
            call.join(5)

        assert let_in == [True] * 4
        assert given.reads == 2


class Asked:
    """Gives a token of its own at each asking, the next of `raises` in its place where
    there is one. `clock` is the time, which nothing but the test moves."""

    def __init__(self, expires_in: int = 300) -> None:
        self.expires_in = expires_in
        self.times = 0
        self.raises: list[BaseException] = []
        self.now = 1000.0

    def __call__(self) -> AppTokenSchema:
        self.times += 1
        if self.raises:
            raise self.raises.pop(0)
        return AppTokenSchema(
            access_token=f"token-{self.times}", expires_in=self.expires_in
        )

    def clock(self) -> float:
        return self.now


class TestKeptToken:
    def test_it_is_asked_for_by_the_first_call(self) -> None:
        asked = Asked()
        kept = KeptToken(asked)
        assert asked.times == 0

        assert [kept.token() for _ in range(3)] == ["token-1"] * 3
        assert asked.times == 1

    def test_it_is_kept_until_shortly_before_its_end(self) -> None:
        asked = Asked(expires_in=300)
        kept = KeptToken(asked, clock=asked.clock)
        kept.token()

        asked.now += 300 - AHEAD_SECONDS - 1
        still = kept.token()
        asked.now += 1
        new = kept.token()
        asked.now += 300 - AHEAD_SECONDS - 1
        new_still = kept.token()

        assert (still, new, new_still) == ("token-1", "token-2", "token-2")

    def test_its_end_counts_from_the_asking_and_not_from_the_answer(self) -> None:
        asked = Asked(expires_in=300)

        def slowly() -> AppTokenSchema:
            asked.now += 20
            return asked()

        kept = KeptToken(slowly, clock=asked.clock)
        kept.token()
        asked.now += 300 - AHEAD_SECONDS - 20

        assert kept.token() == "token-2"

    def test_one_that_lives_no_longer_than_that_is_used_once(self) -> None:
        asked = Asked(expires_in=int(AHEAD_SECONDS))
        kept = KeptToken(asked)

        assert [kept.token() for _ in range(2)] == ["token-1", "token-2"]

    @pytest.mark.parametrize(
        "failure",
        [
            UnavailableError("Core is away"),
            RefusedError(401, "invalid_client", "Invalid client credentials"),
        ],
    )
    def test_a_failure_is_the_calls_and_the_next_one_asks_again(
        self, failure: Exception
    ) -> None:
        asked = Asked()
        asked.raises = [failure]
        kept = KeptToken(asked)

        with pytest.raises(type(failure)) as raised:
            kept.token()

        assert raised.value is failure
        assert kept.token() == "token-2"

    def test_those_that_come_at_once_wait_for_one_asking(self) -> None:
        asked = Asked()
        assert _at_once(asked) == ["token-1"] * 4
        assert asked.times == 1

    def test_those_that_come_at_once_get_one_failure(self) -> None:
        asked = Asked()
        failure = UnavailableError("Core is away")
        asked.raises = [failure]

        assert _at_once(asked) == [failure] * 4
        assert asked.times == 1


def _at_once(asked: Asked) -> list[str | Exception]:
    """What each of four calls gives or raises, let go once all are under way."""
    let_go = threading.Event()
    under_way = threading.Barrier(5)
    came: list[str | Exception] = []

    def held() -> AppTokenSchema:
        assert let_go.wait(5)
        return asked()

    kept = KeptToken(held)

    def call() -> None:
        under_way.wait(5)
        try:
            came.append(kept.token())
        except Exception as error:
            came.append(error)

    calls = [threading.Thread(target=call) for _ in range(4)]
    for each in calls:
        each.start()
    under_way.wait(5)
    time.sleep(0.05)
    assert came == []
    let_go.set()
    for each in calls:
        each.join(5)
    return came
