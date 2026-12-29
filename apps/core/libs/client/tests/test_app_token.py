"""The shapes of an app's own token: what it is asked with, and what the answer is."""

from typing import Any

import pytest
from pydantic import ValidationError

from pilot_core_client.app_token import (
    AppTokenRequestSchema,
    AppTokenSchema,
    TokenRefusalSchema,
)

SECRET = "the-ferrys-secret"
TOKEN = "the-ferrys-token"


FORM: dict[str, Any] = {
    "grant_type": "client_credentials",
    "client_id": "the-ferry",
    "client_secret": SECRET,
}


class TestAppTokenRequestSchema:
    def test_it_is_the_form_of_the_client_credentials_grant(self) -> None:
        assert AppTokenRequestSchema(**FORM).model_dump() == FORM

    def test_it_does_not_show_its_secret(self) -> None:
        asked = AppTokenRequestSchema(**FORM)

        assert SECRET not in f"{asked} {asked!r}"


class TestAppTokenSchema:
    def test_what_is_not_known_is_left_out(self) -> None:
        read = AppTokenSchema.model_validate(
            {
                "access_token": TOKEN,
                "expires_in": 300,
                "refresh_expires_in": 0,
                "token_type": "a-newer-kind",
                "scope": "email profile",
            }
        )

        assert read.model_dump() == {
            "access_token": TOKEN,
            "expires_in": 300,
            "token_type": "a-newer-kind",
        }

    def test_nothing_shows_the_token(self) -> None:
        read = AppTokenSchema(access_token=TOKEN, expires_in=300)
        with pytest.raises(ValidationError) as refused:
            AppTokenSchema.model_validate({"access_token": TOKEN})

        assert TOKEN not in f"{read} {read!r} {refused.value} {refused.value!r}"


class TestTokenRefusalSchema:
    def test_the_words_may_be_missing(self) -> None:
        read = TokenRefusalSchema.model_validate({"error": "invalid_client"})

        assert (read.error, read.error_description) == ("invalid_client", "")
