"""The check by what is kept: when it is read, and what goes on while it can't be. The
reads are the suite's own functions; Core's suite has them by its own route."""

import threading
import time
from collections.abc import Callable, Iterator

import pytest

from pilot_core_client.errors import UnavailableError
from pilot_core_client.kept import KeptCheck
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
