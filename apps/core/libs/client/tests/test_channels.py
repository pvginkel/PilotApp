"""An event for the pages, and what Core says of one that it dropped. Each side can be the
newer of the two."""

import pytest
from pydantic import ValidationError

from pilot_core_client.channels import ChannelEventSchema, RefusedEventSchema


def test_what_a_newer_core_adds_leaves_the_rest_as_it_was() -> None:
    said = {"refused": "It is on another app's channel", "of": 2}

    assert RefusedEventSchema.model_validate(said) == RefusedEventSchema(
        refused="It is on another app's channel", channel=None
    )


def test_an_event_without_a_part_of_it_is_none_and_the_error_tells_nothing_of_it() -> (
    None
):
    with pytest.raises(ValidationError) as error:
        ChannelEventSchema.model_validate({"name": "said", "data": "a person's words"})

    assert [each["loc"] for each in error.value.errors()] == [("channel",)]
    assert "a person's words" not in str(error.value)


def test_nothing_is_data_too() -> None:
    event = ChannelEventSchema.model_validate(
        {"channel": "ships/7", "name": "sailed", "data": None}
    )

    assert event.data is None
