"""The state of a sign-in on its way: only Core reads it, and for ten minutes."""

import pytest
from cryptography.fernet import Fernet

from app.exceptions import ValidationException
from app.services.oidc_client_service import AuthState
from app.utils.auth import (
    _derive_fernet_key,
    deserialize_auth_state,
    get_token_expiry_seconds,
    renew_in,
    serialize_auth_state,
)

STATE = AuthState("a-verifier", "/projects/7", "https://pilot.example.com")


class TestAuthState:
    def test_it_comes_back_as_it_went(self) -> None:
        carried = serialize_auth_state(STATE, "a-key")

        assert deserialize_auth_state(carried, "a-key") == STATE
        assert "a-verifier" not in carried

    def test_no_other_key_reads_it(self) -> None:
        with pytest.raises(ValidationException):
            deserialize_auth_state(serialize_auth_state(STATE, "a-key"), "another-key")

    @pytest.mark.parametrize(("age", "good"), [(590, True), (610, False)])
    def test_it_is_good_for_ten_minutes(
        self, monkeypatch: pytest.MonkeyPatch, age: int, good: bool
    ) -> None:
        carried = serialize_auth_state(STATE, "a-key")
        written_at = _written_at(carried)
        monkeypatch.setattr("cryptography.fernet.time.time", lambda: written_at + age)

        if good:
            assert deserialize_auth_state(carried, "a-key") == STATE
        else:
            with pytest.raises(ValidationException, match="expired"):
                deserialize_auth_state(carried, "a-key")


class TestRenewIn:
    @pytest.mark.parametrize(
        ("expires_in", "due"), [(300, 240), (60, 0), (20, 0), (0, 0)]
    )
    def test_it_is_a_minute_ahead_of_the_end(self, expires_in: int, due: int) -> None:
        assert renew_in(expires_in) == due


class TestGetTokenExpirySeconds:
    def test_a_token_that_says_nothing_of_it_has_none(self) -> None:
        assert get_token_expiry_seconds("not-a-token") is None


def _written_at(carried: str) -> int:
    return Fernet(_derive_fernet_key("a-key")).extract_timestamp(carried.encode())
