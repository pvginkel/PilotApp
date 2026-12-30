"""The conversations with Pilot as an app has them. Projects can be the newer of the two."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from pilot_projects_client.conversations import (
    ConversationsQuerySchema,
    ConversationsSchema,
    ReplySchema,
    SendMessageSchema,
    SentMessageSchema,
    StartConversationSchema,
)

STOCK: dict[str, Any] = {
    "id": "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "link": "https://pilot.example.com/projects/soup-club/conversations/"
    "0b0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "project_id": "5e0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10",
    "environment": "example-harbour-1a2b3c",
    "session": None,
    "opened_at": "2026-12-24T09:30:00Z",
    "closed_at": "2026-12-24T10:05:00Z",
    "close_cause": "ended",
    "turns": 2,
    "running": False,
}


class TestWhatIsAnswered:
    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        known, newer = ConversationsSchema.model_validate(
            {
                "of": 2,
                "conversations": [STOCK, {**STOCK, "close_cause": "bored", "legs": 4}],
            }
        ).conversations

        assert newer == known.model_copy(update={"close_cause": "bored"})
        assert known.opened_at == datetime(2026, 12, 24, 9, 30, tzinfo=UTC)
        assert ReplySchema(turn=2, state="dreaming", text=None).state == "dreaming"

    def test_a_message_that_was_sent_says_that_nothing_went_wrong(self) -> None:
        sent = {"conversation": STOCK["id"], "turn": 2, "error": None}

        assert SentMessageSchema.model_validate(sent).error is None
        # By its absence nobody could tell.
        del sent["error"]
        with pytest.raises(ValidationError, match="error"):
            SentMessageSchema.model_validate(sent)


class TestWhatIsAsked:
    def test_those_about_any_project_unless_one_is_named(self) -> None:
        assert ConversationsQuerySchema().model_dump() == {"project": None}
        with pytest.raises(ValidationError, match="project"):
            ConversationsQuerySchema(project="")

    def test_a_message_is_word_for_word_and_has_words(self) -> None:
        assert SendMessageSchema(message=" And the bread?\n").message == (
            " And the bread?\n"
        )
        for asked in ({"message": " \n"}, {"message": " \n", "project": "soup-club"}):
            shape = StartConversationSchema if "project" in asked else SendMessageSchema
            with pytest.raises(ValidationError, match="It has no words"):
                shape.model_validate(asked)

    def test_a_conversation_is_about_a_project(self) -> None:
        with pytest.raises(ValidationError, match="project"):
            StartConversationSchema.model_validate({"message": "How is it going?"})
