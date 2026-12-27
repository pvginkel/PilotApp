"""A JSON document made one `jsonb` takes."""

from typing import Any

import pytest
from sqlalchemy import cast, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.utils.jsonb import storable

KEPT = {"n": None, "t": True, "i": 7, "f": 12.5, "l": [], "o": {}, "s": "Heron 🪶"}


class TestStorable:
    @pytest.mark.parametrize(
        ("value", "stored"),
        [
            ({"s": "a\x00b"}, {"s": "a\ufffdb"}),
            ({"s": "\ud83d and \ude00"}, {"s": "\ufffd and \ufffd"}),
            (
                {"a\x00": [{"b\x00": ["c\x00", {"d": "\x00"}]}]},
                {"a\ufffd": [{"b\ufffd": ["c\ufffd", {"d": "\ufffd"}]}]},
            ),
            (KEPT, KEPT),
        ],
        ids=["a NUL", "surrogates no pair completes", "in keys, nested", "none"],
    )
    def test_each_character_jsonb_refuses_is_replaced_and_the_rest_is_kept(
        self, session: Session, value: dict[str, Any], stored: dict[str, Any]
    ) -> None:
        taken = storable(value)

        assert taken == stored
        assert session.scalar(select(cast(taken, JSONB))) == stored
