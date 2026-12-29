"""One renewal for all who ask for the same sign-in at about the same moment."""

import threading
import time
from collections.abc import Callable

import jwt
import pytest

from app.exceptions import AuthenticationException, SignInUnavailableException
from app.services.fake_keycloak import Person
from app.services.oidc_client_service import TokenResponse
from app.services.renewal_service import REMEMBERED_SECONDS, RenewalService
from tests.support.signing_core import SECRET, SigningCore

ADA = Person("subject-ada", roles=["editor"])


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def renewals(signing_core: SigningCore, clock: Clock) -> RenewalService:
    container = signing_core.container
    return RenewalService(
        container.oidc_client_service(), container.auth_service(), clock
    )


def _refresh_token(core: SigningCore, person: Person = ADA) -> str:
    token: str = core.keycloak.sign_in(person)["refresh_token"]
    return token


class TestRenew:
    def test_those_that_ask_together_get_one_answer(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        token = _refresh_token(signing_core)
        signing_core.keycloak.start_outage(silent=True)

        came = _under_way_together(
            4, lambda: renewals.renew(token), signing_core.keycloak.end_outage
        )

        assert isinstance(came[0], TokenResponse)
        assert came == [came[0]] * 4
        assert signing_core.keycloak.asked == ["refresh_token"]

    def test_those_that_ask_together_get_one_refusal(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        token = _refresh_token(signing_core)
        signing_core.keycloak.end_sign_ins()
        signing_core.keycloak.start_outage(silent=True)

        came = _under_way_together(
            3, lambda: renewals.renew(token), signing_core.keycloak.end_outage
        )

        assert [type(each) for each in came] == [AuthenticationException] * 3
        assert signing_core.keycloak.asked == ["refresh_token"]

    @pytest.mark.parametrize("by_the_new_one", [True, False])
    def test_who_asks_a_little_later_gets_it_again(
        self,
        signing_core: SigningCore,
        renewals: RenewalService,
        clock: Clock,
        by_the_new_one: bool,
    ) -> None:
        token = _refresh_token(signing_core)
        first = renewals.renew(token)
        assert first.refresh_token is not None
        clock.now += REMEMBERED_SECONDS - 1

        again = renewals.renew(first.refresh_token if by_the_new_one else token)

        assert again == first
        assert signing_core.keycloak.asked == ["refresh_token"]

    def test_who_asks_much_later_gets_a_new_one(
        self, signing_core: SigningCore, renewals: RenewalService, clock: Clock
    ) -> None:
        token = _refresh_token(signing_core)
        first = renewals.renew(token)
        clock.now += REMEMBERED_SECONDS + 1

        assert renewals.renew(token).access_token != first.access_token

        assert signing_core.keycloak.asked == ["refresh_token"] * 2

    def test_one_whose_token_runs_out_sooner_is_given_again_for_less_long(
        self, signing_core: SigningCore, renewals: RenewalService, clock: Clock
    ) -> None:
        signing_core.keycloak.expires_in = 4
        token = _refresh_token(signing_core)
        first = renewals.renew(token)
        clock.now += 1
        assert renewals.renew(token) == first
        clock.now += 2

        assert renewals.renew(token) != first

    def test_a_token_that_is_no_good_is_no_renewal(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        signing_core.keycloak.expires_in = -60

        with pytest.raises(SignInUnavailableException, match="no good"):
            renewals.renew(_refresh_token(signing_core))

    def test_another_sign_in_is_another_renewal(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        ada = renewals.renew(_refresh_token(signing_core))
        bob = renewals.renew(_refresh_token(signing_core, Person("subject-bob")))

        assert _subject(ada) == "subject-ada"
        assert _subject(bob) == "subject-bob"

    def test_a_made_up_token_that_names_the_same_sign_in_gets_nothing(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        token = _refresh_token(signing_core)
        renewals.renew(token)
        said = jwt.decode(token, options={"verify_signature": False})

        with pytest.raises(AuthenticationException):
            renewals.renew(jwt.encode(said, "made-up" * 10, algorithm="HS512"))

    def test_what_failed_is_asked_again(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        token = _refresh_token(signing_core)
        signing_core.keycloak.client_secret = "another-secret"
        with pytest.raises(SignInUnavailableException):
            renewals.renew(token)
        signing_core.keycloak.client_secret = SECRET

        assert _subject(renewals.renew(token)) == "subject-ada"

    def test_core_knows_the_key_of_the_token_that_it_gives(
        self, signing_core: SigningCore, renewals: RenewalService
    ) -> None:
        auth_service = signing_core.container.auth_service()
        token = _refresh_token(signing_core)
        signing_core.keycloak.change_key()

        renewals.renew(token)

        published = signing_core.keycloak.published_keys()["keys"]
        assert [key.kid for key in auth_service.given.keys] == [
            key["kid"] for key in published
        ]


def _subject(tokens: TokenResponse) -> str:
    said = jwt.decode(tokens.access_token, options={"verify_signature": False})
    subject: str = said["sub"]
    return subject


def _under_way_together(
    count: int, call: Callable[[], TokenResponse], let_go: Callable[[], None]
) -> list[object]:
    """What each of so many calls gave or raised, let go once all are under way."""
    came: list[object] = []
    begun = threading.Barrier(count + 1)

    def run() -> None:
        begun.wait(5)
        try:
            came.append(call())
        except Exception as error:
            came.append(error)

    calls = [threading.Thread(target=run) for _ in range(count)]
    for each in calls:
        each.start()
    begun.wait(5)
    time.sleep(0.1)
    assert came == []
    let_go()
    for each in calls:
        each.join(10)
    return came
