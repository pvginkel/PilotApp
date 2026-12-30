"""Core's client package on Core's own routes: what another app's backend does with
them, `pilot_core_client.kept` on `pilot_core_client.core`. What it sends to Core by itself
is in `test_tiny_app_channels.py` and `test_tiny_app_lists.py`."""

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any
from uuid import uuid4

import httpx
import pytest
from flask import Flask, request
from pilot_core_client.core import Core
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.events import PERSON_CHANGED, EventsQuerySchema
from pilot_core_client.kept import KeptCheck, KeptToken
from pilot_core_client.lists import ConditionSchema, ConditionsSchema
from pilot_core_client.people import UserSchema
from pilot_core_client.tokens import (
    CannotCheckYetError,
    TokenExpiredError,
    UnknownKeyError,
)
from pilot_platform.events.stream import read

from app.database import scoped_session
from app.services.fake_keycloak import Person
from tests.support.channels import Site
from tests.support.lists import a_condition, badges
from tests.support.people import a_person, a_service_user
from tests.support.signing_core import AWAY, PROJECTS, SigningCore, bearer

FERRY = ("the-ferry", "the-secret-of-the-ferry")
"""The name and the secret of an app."""

ADA = Person("subject-ada", "Ada Example", "ada@example.com", ["editor"])


def _token(core: SigningCore, expires_in: int = 300) -> str:
    token: str = core.keycloak.sign_in(ADA, expires_in)["access_token"]
    return token


@pytest.fixture
def kept(signing_core: SigningCore) -> KeptCheck:
    """What another app has of a Core that answers."""
    check = KeptCheck(Core(signing_core.url).sign_in_check)
    assert check.read()
    return check


class TestCore:
    def test_it_reads_what_a_sign_in_is_checked_with(
        self, signing_core: SigningCore
    ) -> None:
        given = Core(signing_core.url).sign_in_check()

        assert given == signing_core.container.auth_service().given

    def test_a_core_that_has_nothing_yet_is_no_answer(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()

        with pytest.raises(UnavailableError, match="503"):
            Core(core.url).sign_in_check()

    def test_a_core_that_is_not_there_is_none(self, signing_core: SigningCore) -> None:
        signing_core.stop()

        with pytest.raises(UnavailableError, match="ConnectError"):
            Core(signing_core.url).sign_in_check()

        signing_core.start_again()


class TestKeptCheck:
    def test_a_core_that_was_not_there_yet_comes(
        self, signing_core: SigningCore
    ) -> None:
        token = _token(signing_core)
        signing_core.stop()
        check = KeptCheck(Core(signing_core.url).sign_in_check, retry=0.05)
        check.start()
        time.sleep(0.2)
        with pytest.raises(CannotCheckYetError):
            check.check(token)

        signing_core.start_again()

        deadline = time.perf_counter() + 10
        while check.given is None:
            assert time.perf_counter() < deadline
            time.sleep(0.02)
        check.stop()
        assert check.check(token).subject == "subject-ada"

    def test_it_goes_on_while_core_is_stopped_and_after(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        signing_core.stop()
        assert not kept.read()

        assert kept.check(_token(signing_core)).let_in
        with pytest.raises(TokenExpiredError):
            kept.check(_token(signing_core, expires_in=-60))

        signing_core.start_again()
        assert kept.read()
        assert kept.check(_token(signing_core)).let_in

    def test_a_new_key_of_keycloaks_is_taken_once_core_has_it(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        signing_core.keycloak.change_key()
        # A browser gets no token that Core hasn't checked, by which it has the key.
        browser = signing_core.signed_in()
        assert browser.get("/api/core/ui/auth/self").status_code == 200

        assert kept.check(_token(signing_core)).let_in

    def test_a_made_up_token_is_refused_whether_core_answers_or_not(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        # Of a sign-in of the same names, with a key that no Core has.
        another = signing_core.keycloak.__class__(
            kept.given.issuer, kept.given.audience, kept.given.client, "a-secret"
        ).sign_in(ADA)["access_token"]
        for _ in range(2):
            with pytest.raises(UnknownKeyError):
                kept.check(another)
            signing_core.stop()

        signing_core.start_again()


@pytest.fixture
def ferrys(signing_core: SigningCore) -> KeptToken:
    """The token of an app that calls another one."""
    signing_core.keycloak.add_service(*FERRY, ["editor"])
    core = Core(signing_core.url)
    return KeptToken(lambda: core.app_token(*FERRY))


class TestAnAppCallsAnother:
    def test_the_one_that_is_called_reads_which_app_is_calling(
        self, ferrys: KeptToken, kept: KeptCheck
    ) -> None:
        caller = kept.check(ferrys.token())

        assert (caller.app, caller.let_in) == ("the-ferry", True)

    def test_a_persons_token_names_no_app(
        self, signing_core: SigningCore, kept: KeptCheck
    ) -> None:
        assert kept.check(_token(signing_core)).app is None

    def test_one_of_a_new_key_is_good_at_once(
        self, signing_core: SigningCore, ferrys: KeptToken, kept: KeptCheck
    ) -> None:
        signing_core.keycloak.change_key()

        assert kept.check(ferrys.token()).app == "the-ferry"

    def test_the_calls_after_the_first_ask_nobody(
        self, signing_core: SigningCore, ferrys: KeptToken
    ) -> None:
        first = ferrys.token()
        signing_core.stop()

        assert ferrys.token() == first

        signing_core.start_again()
        assert signing_core.keycloak.asked == ["client_credentials"]


class TestAppToken:
    def test_a_wrong_secret_is_a_refusal(self, signing_core: SigningCore) -> None:
        signing_core.keycloak.add_service(*FERRY, ["editor"])

        with pytest.raises(RefusedError) as refused:
            Core(signing_core.url).app_token("the-ferry", "another-secret")

        assert (refused.value.status, refused.value.error) == (401, "invalid_client")
        assert str(refused.value) == (
            "invalid_client: Invalid client or Invalid client credentials"
        )

    @pytest.mark.parametrize("away", AWAY)
    def test_while_keycloak_or_core_is_away_there_is_no_answer(
        self, signing_core: SigningCore, ferrys: KeptToken, away: str
    ) -> None:
        # In the suite, one that is not there is a Core that is not there too.
        signing_core.take_keycloak_away(away)

        with pytest.raises(UnavailableError, match="ConnectError|503") as failed:
            ferrys.token()

        assert FERRY[1] not in f"{failed.value} {failed.value.__cause__!r}"
        signing_core.bring_keycloak_back()
        assert ferrys.token()

    def test_a_core_that_never_heard_from_keycloak_has_none(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core()
        core.keycloak.add_service(*FERRY, ["editor"])

        with pytest.raises(UnavailableError, match="503"):
            Core(core.url).app_token(*FERRY)

    @pytest.mark.parametrize(
        "answer",
        [
            ("Unauthorized", 401),
            ({"error": "Resource not found", "details": {}}, 404),
            ({"access_token": "a-token-of-the-ferrys"}, 200),
        ],
        ids=["not Core's word", "an older Core", "no end"],
    )
    def test_an_answer_that_is_of_no_use_is_none(
        self, make_signing_core: Callable[..., SigningCore], answer: tuple[Any, int]
    ) -> None:
        core = make_signing_core()
        core.app.before_request(
            lambda: answer if request.path == "/api/core/token" else None
        )

        with pytest.raises(UnavailableError) as failed:
            Core(core.url).app_token(*FERRY)

        assert "a-token-of-the-ferrys" not in str(failed.value)


class TestTheUsers:
    """What an app that keeps a copy of them asks for, and what it follows."""

    @pytest.fixture
    def core(self, committed_core: SigningCore) -> SigningCore:
        """With somebody of each kind, each of whom an event told."""
        for user in (a_person("ada", 1), a_service_user("ferry")):
            with scoped_session(committed_core.container):
                committed_core.container.people_service().make(user)
        return committed_core

    def test_all_of_them(self, core: SigningCore) -> None:
        given = Core(core.url).users(core.services_token())

        assert given.up_to == 2
        assert [(user.handle, user.kind) for user in given.users] == [
            ("agent", "agent"),
            ("ada", "person"),
            ("ferry", "service"),
        ]

    def test_the_one_who_signs_in_with_a_subject(self, core: SigningCore) -> None:
        calls, token = Core(core.url), core.services_token()

        for handle in ("ada", "ferry"):
            user = calls.user(f"subject-{handle}", token)
            assert user is not None
            assert (user.handle, user.subject) == (handle, f"subject-{handle}")
        # As a subject of Keycloak's never looks, and is asked for all the same.
        for unknown in ("subject-ben", "subject-ada&subject=subject-ferry", ""):
            assert calls.user(unknown, token) is None

    def test_an_event_has_the_user_as_the_call_gives_them(
        self, core: SigningCore
    ) -> None:
        calls, token = Core(core.url), core.services_token()
        with httpx.stream(
            "GET",
            calls.events_url,
            params=EventsQuerySchema(after=0).model_dump(),
            headers=bearer(token),
            timeout=5,
        ) as answer:
            events = read(answer.iter_lines())
            told = [next(events), next(events)]

        assert {event.kind for event in told} == {PERSON_CHANGED}
        assert [UserSchema.model_validate(event.data) for event in told] == [
            user for user in calls.users(token).users if user.kind != "agent"
        ]

    def test_where_nobody_signs_in_no_token_is_asked_for(
        self, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core(oidc_enabled=False)

        assert [user.kind for user in Core(core.url).users(None).users] == ["agent"]


class TestHowTheAppsAre:
    def test_an_app_tells_how_it_is_and_every_app_can_read_it(
        self, committed_core: SigningCore
    ) -> None:
        calls = Core(committed_core.url)

        calls.tell("projects", 720.9, committed_core.services_token(client=PROJECTS))

        core, projects = calls.apps(committed_core.services_token())
        assert (core.name, core.told) == ("core", None)
        assert projects.name == "projects"
        assert projects.told is not None
        # Never more than it was.
        assert projects.told.without_trouble_seconds == 720
        since = datetime.now(UTC) - projects.told.at
        assert abs(since) < timedelta(minutes=1)

    def test_another_app_that_tells_it_is_refused(
        self, signing_core: SigningCore
    ) -> None:
        calls, token = Core(signing_core.url), signing_core.services_token()

        with pytest.raises(RefusedError, match="Only projects itself") as refused:
            calls.tell("projects", 720, token)

        assert (refused.value.status, refused.value.error) == (
            403,
            "AUTHORIZATION_FAILED",
        )
        assert [app.told for app in calls.apps(token)] == [None, None]

    def test_whoever_is_not_let_in_reads_nothing(
        self, signing_core: SigningCore
    ) -> None:
        with pytest.raises(RefusedError) as refused:
            Core(signing_core.url).apps(None)

        assert refused.value.status == 401

    def test_a_core_that_doesnt_have_the_app_has_no_answer(
        self, signing_core: SigningCore
    ) -> None:
        with pytest.raises(UnavailableError, match="404"):
            Core(signing_core.url).tell("ships", 720, signing_core.services_token())

    def test_nor_has_one_that_is_away(self, signing_core: SigningCore) -> None:
        calls, token = Core(signing_core.url), signing_core.services_token()
        signing_core.stop()

        with pytest.raises(UnavailableError, match="ConnectError"):
            calls.apps(token)
        with pytest.raises(UnavailableError, match="ConnectError"):
            calls.tell("projects", 720, token)

        signing_core.start_again()

    def test_where_nobody_signs_in_an_app_tells_it_without_a_token(
        self, committed_app: Flask, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        core = make_signing_core(
            oidc_enabled=False,
            database_url=committed_app.config["SQLALCHEMY_DATABASE_URI"],
        )
        calls = Core(core.url)

        calls.tell("projects", 720, None)

        _, projects = calls.apps(None)
        assert projects.told is not None


class TestWhatStandsNow:
    """The calls that send a list. What sends one when it is time to is in
    `test_tiny_app_lists.py`."""

    FOG = ConditionsSchema(
        source="projects/weather",
        conditions=[ConditionSchema.model_validate(a_condition("fog"))],
    )

    def test_an_app_sends_its_conditions_and_its_badges(
        self, committed_core: SigningCore
    ) -> None:
        ada = a_person("ada", 1)
        with committed_core.container.session_maker().begin() as session:
            session.add(ada)
            session.flush()
            crew = badges("projects/crew", (ada.id, "ships"))
        calls = Core(committed_core.url)
        token = committed_core.services_token(client=PROJECTS)

        calls.send_conditions("projects", self.FOG, token)
        calls.send_badges("projects", crew, token)

        site = Site(committed_core.url, committed_core.app, committed_core)
        [shown] = site.read("conditions")["conditions"]
        assert shown.pop("id")
        assert ConditionSchema.model_validate(shown) == self.FOG.conditions[0]
        assert site.read("badges") == {"entries": ["ships"]}

    def test_one_that_breaks_a_rule_of_cores_is_refused_in_its_words(
        self, committed_core: SigningCore
    ) -> None:
        calls = Core(committed_core.url)
        token = committed_core.services_token(client=PROJECTS)
        twice = self.FOG.model_copy(update={"conditions": self.FOG.conditions * 2})
        others = self.FOG.model_copy(update={"source": "ships/weather"})
        unknown = badges("projects/crew", (uuid4(), "ships"))

        for call, why in (
            (partial(calls.send_conditions, "projects", twice), "'fog'"),
            (partial(calls.send_conditions, "projects", others), "'ships/weather'"),
            (
                partial(calls.send_badges, "projects", unknown),
                f"Core has no User {unknown.badges[0].user_id}",
            ),
        ):
            with pytest.raises(RefusedError, match=re.escape(why)) as refused:
                call(token)
            assert (refused.value.status, refused.value.error) == (
                400,
                "VALIDATION_FAILED",
            )

    def test_so_is_one_that_an_older_core_doesnt_know_the_form_of(
        self, committed_core: SigningCore
    ) -> None:
        newer = self.FOG.conditions[0].model_copy(
            update={"icon": "anchor", "weight": "heavy"}
        )
        given = self.FOG.model_copy(update={"conditions": [newer]})

        with (
            pytest.raises(RefusedError) as refused,
            pytest.warns(UserWarning, match="PydanticSerializationUnexpectedValue"),
        ):
            Core(committed_core.url).send_conditions(
                "projects", given, committed_core.services_token(client=PROJECTS)
            )

        assert refused.value.status == 400
        assert refused.value.description.startswith(
            "conditions.0.weight: Input should be a valid integer"
        )
        assert "; conditions.0.icon: Input should be 'server-off'" in (
            refused.value.description
        )

    def test_another_app_isnt_let_in(self, signing_core: SigningCore) -> None:
        calls, token = Core(signing_core.url), signing_core.services_token()

        for call in (
            partial(calls.send_conditions, "projects", self.FOG),
            partial(calls.send_badges, "projects", badges("projects/crew")),
        ):
            with pytest.raises(RefusedError, match="Only projects itself") as refused:
                call(token)
            assert refused.value.status == 403

    @pytest.mark.parametrize(
        "answer",
        [
            ("Bad Request", 400),
            ({"error": "Resource not found", "details": {}}, 404),
            ({"error": "Cannot check", "code": "SIGN_IN_UNAVAILABLE"}, 503),
        ],
        ids=["not Core's word", "an older Core", "not yet"],
    )
    def test_an_answer_that_says_nothing_of_the_list_is_none(
        self, make_signing_core: Callable[..., SigningCore], answer: tuple[Any, int]
    ) -> None:
        core = make_signing_core()
        core.app.before_request(
            lambda: answer if request.path.endswith("/conditions") else None
        )

        with pytest.raises(UnavailableError, match="conditions of projects/weather"):
            Core(core.url).send_conditions("projects", self.FOG, "a-token")

    def test_nor_has_a_core_that_is_away_one(self, signing_core: SigningCore) -> None:
        signing_core.stop()

        with pytest.raises(UnavailableError, match="ConnectError"):
            Core(signing_core.url).send_conditions("projects", self.FOG, None)

        signing_core.start_again()


class TestTheUsersAreNotGiven:
    def _who_may_not(self, core: SigningCore) -> dict[str, str | None]:
        return {
            "no token": None,
            "a made-up one": "made-up",
            "a person's": _token(core),
            "a program's without the role": core.services_token(roles=()),
        }

    @pytest.mark.parametrize(
        ("who", "status", "error"),
        [
            ("no token", 401, "AUTHENTICATION_REQUIRED"),
            ("a made-up one", 401, "AUTHENTICATION_REQUIRED"),
            ("a person's", 403, "AUTHORIZATION_FAILED"),
            ("a program's without the role", 403, "AUTHORIZATION_FAILED"),
        ],
    )
    def test_to_whoever_is_not_let_in(
        self, signing_core: SigningCore, who: str, status: int, error: str
    ) -> None:
        calls, token = Core(signing_core.url), self._who_may_not(signing_core)[who]

        for call in (lambda: calls.users(token), lambda: calls.user("x", token)):
            with pytest.raises(RefusedError) as refused:
                call()
            assert (refused.value.status, refused.value.error) == (status, error)

    def test_while_core_is_away(self, signing_core: SigningCore) -> None:
        token = signing_core.services_token()
        signing_core.stop()

        with pytest.raises(UnavailableError, match="ConnectError"):
            Core(signing_core.url).user("subject-ada", token)

        signing_core.start_again()

    @pytest.mark.parametrize(
        "answer",
        [
            ("Forbidden", 403),
            ({"error": "Resource not found", "details": {}}, 404),
            ({"error": "Cannot check", "code": "SIGN_IN_UNAVAILABLE"}, 503),
            ({"users": []}, 200),
            ({"up_to": 1, "users": [{"email": "ada@example.com"}]}, 200),
        ],
        ids=["not Core's word", "an older Core", "not yet", "no number", "half a User"],
    )
    def test_by_an_answer_that_is_of_no_use(
        self, make_signing_core: Callable[..., SigningCore], answer: tuple[Any, int]
    ) -> None:
        """And never does it say that there is nobody."""
        core = make_signing_core()
        core.app.before_request(
            lambda: answer if request.path == "/api/core/people" else None
        )

        with pytest.raises(UnavailableError) as failed:
            Core(core.url).user("subject-ada", "a-token")

        assert "ada@example.com" not in str(failed.value)
