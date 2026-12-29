"""The check of a token: who it is of, and how one is refused."""

import base64
import json
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from pilot_core_client.tokens import (
    CannotCheckYetError,
    TokenCheck,
    TokenExpiredError,
    TokenInvalidError,
    UnknownKeyError,
)
from tests.realm import AUDIENCE, CLIENT, KEY, ROLE, Realm, new_key, published


class TestWhoATokenIsOf:
    def test_a_persons_says_who_they_are_and_no_app(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        caller = check.check(realm.token())

        assert caller.subject == "a-rowers-subject"
        assert caller.name == "Rosa Rower"
        assert caller.email == "rosa@example.com"
        assert caller.roles == {ROLE}
        assert caller.let_in
        assert caller.app is None

    def test_a_name_and_an_email_may_be_left_out(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        caller = check.check(realm.token(without=("name", "email")))

        assert (caller.name, caller.email) == (None, None)

    def test_a_services_says_which_app_is_calling(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        caller = check.check(realm.token(azp="the-ferry"))

        assert caller.app == "the-ferry"
        assert caller.let_in

    def test_one_that_names_no_client_is_no_apps(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        assert check.check(realm.token(without=("azp",))).app is None

    def test_the_sign_ins_own_client_may_be_another_than_whom_a_token_is_for(
        self, realm: Realm
    ) -> None:
        check = TokenCheck()
        check.use(realm.check_with(client="the-boathouse"))

        assert check.check(realm.token(azp="the-boathouse")).app is None
        assert check.check(realm.token(azp=AUDIENCE)).app == AUDIENCE

    @pytest.mark.parametrize("algorithm", ["RS256", "RS384", "RS512"])
    def test_any_of_the_algorithms_will_do_whichever_its_key_is_published_for(
        self, realm: Realm, check: TokenCheck, algorithm: str
    ) -> None:
        assert check.check(realm.token(algorithm=algorithm)).let_in

    def test_it_may_be_for_others_too(self, realm: Realm, check: TokenCheck) -> None:
        assert check.check(realm.token(aud=["account", AUDIENCE])).let_in

    def test_one_that_ran_out_less_than_30_seconds_ago_is_still_good(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        assert check.check(realm.token(ends_in=-20)).let_in


class TestTheRoleThatLetsSomebodyIn:
    def test_the_realms_roles_count(self, realm: Realm, check: TokenCheck) -> None:
        caller = check.check(realm.token(realm_access={"roles": [ROLE, "swimmer"]}))

        assert caller.roles == {ROLE, "swimmer"}
        assert caller.let_in

    def test_those_of_the_client_that_the_token_is_for_count(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        caller = check.check(
            realm.token(
                realm_access={"roles": ["swimmer"]},
                resource_access={AUDIENCE: {"roles": [ROLE]}},
            )
        )

        assert caller.roles == {ROLE, "swimmer"}
        assert caller.let_in

    @pytest.mark.parametrize(
        "claims",
        [
            pytest.param({"realm_access": {"roles": ["swimmer"]}}, id="another-role"),
            pytest.param(
                {
                    "realm_access": {"roles": []},
                    "resource_access": {"account": {"roles": [ROLE]}},
                },
                id="another-clients",
            ),
            pytest.param({"without": ("realm_access",)}, id="none-at-all"),
            pytest.param({"realm_access": [ROLE]}, id="no-such-place"),
            pytest.param({"realm_access": {"roles": ROLE}}, id="no-list-there"),
        ],
    )
    def test_one_without_it_is_told_of_and_not_let_in(
        self, realm: Realm, check: TokenCheck, claims: dict[str, Any]
    ) -> None:
        caller = check.check(realm.token(**claims))

        assert caller.subject == "a-rowers-subject"
        assert ROLE not in caller.roles
        assert not caller.let_in


class TestARefusedToken:
    def test_one_that_has_run_out(self, realm: Realm, check: TokenCheck) -> None:
        with pytest.raises(TokenExpiredError, match="^Token has expired$"):
            check.check(realm.token(ends_in=-40))

    def test_one_that_somebody_else_signed(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        # One that says that it ran out too: that is told of a real one alone.
        for ends_in in (300, -40):
            with pytest.raises(TokenInvalidError, match="^Invalid token signature$"):
                check.check(realm.token(key=new_key(), ends_in=ends_in))

    @pytest.mark.parametrize(
        ("claims", "why"),
        [
            ({"iss": "https://sign-in.example.com/realms/sea"}, "issuer or audience"),
            ({"aud": "trains"}, "issuer or audience"),
            ({"without": ("iss",)}, '"iss" claim'),
            ({"without": ("aud",)}, '"aud" claim'),
            ({"without": ("exp",)}, '"exp" claim'),
            ({"without": ("sub",)}, "missing 'sub' claim"),
            ({"sub": ""}, "missing 'sub' claim"),
            ({"nbf": 32_503_680_000}, "not yet valid"),
            ({"named": None}, "names no key"),
        ],
    )
    def test_one_that_does_not_say_all_that_it_has_to(
        self, realm: Realm, check: TokenCheck, claims: dict[str, Any], why: str
    ) -> None:
        with pytest.raises(TokenInvalidError, match=why) as refused:
            check.check(realm.token(**claims))
        assert not isinstance(refused.value, UnknownKeyError)

    def test_one_whose_key_is_not_known_is_told_apart(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        with pytest.raises(UnknownKeyError, match='"a-newer-key"'):
            check.check(realm.token(named="a-newer-key"))

    def test_one_that_is_signed_with_what_is_published(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        # The library that makes the token refuses such a key, so this is by hand.
        public = realm.keys[KEY].public_key()
        pem = public.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        hashed = jwt.get_algorithm_by_name("HS256")
        head = _part({"alg": "HS256", "kid": KEY})
        signed = f"{head}.{realm.token().split('.')[1]}"
        signature = hashed.sign(signed.encode(), pem)

        with pytest.raises(TokenInvalidError, match="alg value is not allowed"):
            check.check(f"{signed}.{_text(signature)}")

    def test_one_that_is_not_signed(self, realm: Realm, check: TokenCheck) -> None:
        head = _part({"alg": "none", "kid": KEY})

        with pytest.raises(TokenInvalidError, match="alg value is not allowed"):
            check.check(f"{head}.{realm.token().split('.')[1]}.")

    def test_one_that_names_a_key_of_another_kind_than_its_algorithm(
        self, realm: Realm
    ) -> None:
        curved = published(
            "curved", ec.generate_private_key(ec.SECP256R1()).public_key()
        )
        check = TokenCheck()
        check.use(realm.check_with(keys=[*realm.given()["keys"], curved]))

        with pytest.raises(TokenInvalidError):
            check.check(realm.token(named="curved"))
        assert check.check(realm.token()).let_in

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "no-token",
            "no.token.either",
            "é.é.é",
            f"{base64.urlsafe_b64encode(b'[' * 99_999).decode()}.e30.e30",
        ],
        ids=["empty", "one-part", "no-json", "no-ascii", "too-deep"],
    )
    def test_what_is_no_token_at_all(self, check: TokenCheck, text: str) -> None:
        with pytest.raises(TokenInvalidError):
            check.check(text)


class TestWhatItIsCheckedWith:
    def test_with_nothing_yet_no_token_can_be_checked(self, realm: Realm) -> None:
        check = TokenCheck()

        for token in (realm.token(), realm.token(ends_in=-40), "no-token"):
            with pytest.raises(CannotCheckYetError):
                check.check(token)

    def test_what_is_given_later_takes_the_place_of_what_it_had(
        self, realm: Realm, check: TokenCheck
    ) -> None:
        newer = new_key()

        check.use(realm.check_with(keys=[published("a-newer-key", newer.public_key())]))

        assert check.check(realm.token(key=newer, named="a-newer-key")).let_in
        with pytest.raises(UnknownKeyError):
            check.check(realm.token())

    def test_a_key_that_is_not_for_signing_signs_no_token(self, realm: Realm) -> None:
        check = TokenCheck()
        check.use(
            realm.check_with(
                keys=[published(KEY, realm.keys[KEY].public_key(), use="enc")]
            )
        )

        with pytest.raises(UnknownKeyError):
            check.check(realm.token())

    def test_of_two_keys_by_one_id_the_first_counts(self, realm: Realm) -> None:
        second = published(KEY, new_key().public_key())
        check = TokenCheck()
        check.use(realm.check_with(keys=[*realm.given()["keys"], second]))

        assert check.check(realm.token()).let_in

    def test_a_key_that_says_nothing_of_its_use_or_its_algorithm_will_do(
        self, realm: Realm
    ) -> None:
        bare = published(KEY, realm.keys[KEY].public_key(), use=None, alg=None)
        check = TokenCheck()
        check.use(realm.check_with(keys=[bare]))

        assert check.check(realm.token()).let_in

    def test_what_a_newer_core_gives_beside_what_is_known_leaves_the_rest_good(
        self, realm: Realm
    ) -> None:
        check = TokenCheck()
        check.use(
            realm.check_with(
                algorithms=["ML-DSA-99", "RS256"],
                keys=[
                    {"kty": "LATTICE", "kid": "of-a-newer-kind", "pub": "AQAB"},
                    {"kty": "RSA", "kid": "of-a-newer-algorithm", "alg": "RS1024"},
                    {"kty": "RSA"},
                    published(KEY, realm.keys[KEY].public_key(), use="seal"),
                    *realm.given()["keys"],
                ],
                role_claims=[["groups"], ["realm_access", "roles"]],
                ends_at="midnight",
            )
        )

        assert check.check(realm.token()).let_in
        assert check.check(realm.token(azp=CLIENT)).app is None


def _text(given: bytes) -> str:
    return base64.urlsafe_b64encode(given).decode().rstrip("=")


def _part(given: dict[str, Any]) -> str:
    return _text(json.dumps(given).encode())
