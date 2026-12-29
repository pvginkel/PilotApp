"""The shape of what a sign-in is checked with."""

from typing import Any

import pytest
from pydantic import ValidationError

from pilot_core_client.sign_in import SignInCheckSchema
from tests.realm import AUDIENCE, ISSUER, KEY, Realm


class TestSignInCheckSchema:
    def test_it_is_plain_json_both_ways(self, realm: Realm) -> None:
        given = realm.given()

        read = SignInCheckSchema.model_validate(given)

        assert read.issuer == ISSUER
        assert read.role_claims[1] == ["resource_access", AUDIENCE, "roles"]
        assert read.keys[0].kid == KEY
        assert read.model_dump(mode="json") == given

    def test_a_field_that_is_not_known_is_left_out(self, realm: Realm) -> None:
        read = SignInCheckSchema.model_validate(realm.given(ends_at="midnight"))

        assert read == realm.check_with()

    def test_what_a_key_of_another_kind_has_is_kept(self, realm: Realm) -> None:
        curved = {"kty": "EC", "kid": "curved", "crv": "P-256", "x": "AQ", "y": "Ag"}

        read = realm.check_with(keys=[curved])

        assert read.keys[0].model_dump(exclude_none=True) == curved

    @pytest.mark.parametrize(
        ("field", "empty"),
        [
            ("issuer", ""),
            ("audience", ""),
            ("client", ""),
            ("role", ""),
            ("role_claims", []),
            ("role_claims", [[]]),
            ("algorithms", []),
            ("keys", []),
        ],
    )
    def test_an_answer_with_a_part_of_it_is_none(
        self, realm: Realm, field: str, empty: Any
    ) -> None:
        without = realm.given()
        del without[field]

        for given in (without, realm.given(**{field: empty}), {}):
            with pytest.raises(ValidationError):
                SignInCheckSchema.model_validate(given)
