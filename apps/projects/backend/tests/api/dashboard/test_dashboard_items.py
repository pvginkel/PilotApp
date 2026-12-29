"""/api/projects/ui/dashboard/items and a conversation's calls, a view's items (F165),
and a conversation's reading in the reader under the size rule (F154.7)."""

from datetime import timedelta
from typing import Any

import pytest
from flask.testing import FlaskClient
from pilot_collection.reading import ReadingSchema
from sqlalchemy.orm import Session as DbSession

from app.services.container import ServiceContainer
from tests.api.dashboard.support import _busy
from tests.support import transcripts
from tests.support.dashboard import Record
from tests.support.fake_collector import ServedFakeCollector
from tests.support.transcripts import OPUS, STARTED

ITEMS = "/api/projects/ui/dashboard/items"


def _calls_path(thread: object) -> str:
    return f"/api/projects/ui/dashboard/conversations/{thread}/calls"


class TestGetItems:
    def test_it_answers_the_items_of_the_row_selected_with_their_columns(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            ITEMS,
            query_string={
                "state": f"t=all&d=items&sel={worked.project.id}&ig=conversation"
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=all&by=project&m=cost.sum&col=none&d=items"
            f"&sel={worked.project.id}&ig=conversation"
        )
        assert body["look"] == ["d=items"]
        assert body["grain"]["key"] == "conversation"
        assert body["by"] == {"key": "project", "label": "Project", "group": "part"}
        assert body["selected"] == {"key": str(worked.project.id)}
        assert body["opened"] is None
        assert body["figures"][2] == {
            "key": "tokens",
            "label": "Tokens",
            "format": "tokens",
            "kinds": ["input", "cache_write", "cache_read", "output"],
        }
        assert body["shows"] == []
        assert body["total"] == 3
        assert body["items"][0] == {
            "key": str(worked.thread.id),
            "label": "Work",
            "first": "2026-11-12T09:31:00Z",
            "last": "2026-11-12T09:33:00Z",
            "values": [3.0, 1.75, 166_488.0, 1.0, 1.0, 52_626.0, None],
            "kinds": [
                None,
                None,
                [3_612.0, 9_930.0, 144_336.0, 8_610.0],
                None,
                None,
                None,
                None,
            ],
            "shown": [],
            "focus": False,
            "conversation": None,
            "session": None,
            "turn_seq": None,
            "call": None,
            "detail": None,
        }

    def test_a_call_carries_what_it_shows_and_an_event_its_detail(
        self, client: FlaskClient, worked: Record
    ) -> None:
        calls = client.get(ITEMS, query_string={"state": "t=all&ig=call"}).get_json()
        events = client.get(ITEMS, query_string={"state": "t=all&ig=event"}).get_json()

        assert [dimension["key"] for dimension in calls["shows"]][:3] == [
            "conversation",
            "model",
            "effort",
        ]
        assert calls["figures"][-1]["key"] == "events"
        first = calls["items"][0]
        assert (first["label"], first["values"][-1], first["kinds"][-1]) == (
            "Call 1",
            2.0,
            None,
        )
        assert (first["key"], first["call"], first["session"], first["turn_seq"]) == (
            worked.calls[0].id,
            worked.calls[0].id,
            str(worked.work.id),
            1,
        )
        assert first["shown"][:3] == [
            {"key": str(worked.thread.id), "label": "Work"},
            {"key": OPUS, "label": OPUS},
            {"key": "high", "label": None},
        ]
        assert events["items"][0]["detail"]["qualifier"] == "529"
        assert events["items"][0]["shown"] == [
            {"key": "api_error", "label": "api_error"},
            {"key": 1, "label": "Error"},
        ]

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(ITEMS, query_string={"state": "it=event,a%2Cb"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_items_past_the_engines_bounds_are_refused_with_why(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        response = _busy(client, container, session, ITEMS, "ig=call")

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(ITEMS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(ITEMS, query_string={"state": "t=qw"}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(ITEMS, query_string={"state": "t=qw"}).status_code == 401


class TestGetConversationCalls:
    def test_it_answers_every_call_with_its_events_and_whether_the_view_holds_it(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            _calls_path(worked.thread.id), query_string={"state": "t=all&c=miss:1"}
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == "#dash/t=all&by=project&m=cost.sum&c=miss:1&col=none"
        assert body["conversation"] == str(worked.thread.id)
        assert body["total"] == 3
        assert [call["position"] for call in body["calls"]] == [1, 2, 3]
        assert [call["in_scope"] for call in body["calls"]] == [False, False, True]
        second = body["calls"][1]
        # waited, took, the miss's cost, the events
        assert second["label"] == "Call 2"
        assert second["values"][3:] == [30.0, 30.0, None, 5.0]
        assert second["kinds"][1] == [1_204.0, 3_310.0, 48_112.0, 2_870.0]
        assert [event["kind"] for event in second["events"]] == [
            "denied",
            "max_tokens",
            "model_fallback",
            "past_ttl",
            "rewind",
        ]
        fallback = second["events"][2]
        assert (fallback["label"], fallback["is_error"], fallback["at"]) == (
            "Model fallback",
            True,
            "2026-11-12T09:32:00Z",
        )
        assert fallback["detail"]["model"] == OPUS
        assert fallback["key"] == f"model_fallback:{worked.calls[1].id}"

    @pytest.mark.usefixtures("worked")
    def test_a_thread_the_record_does_not_hold_is_not_found(
        self, client: FlaskClient
    ) -> None:
        response = client.get(
            _calls_path("0b5e3c1a-7d42-4f6e-9a18-2c4d6e8f0a1b"),
            query_string={"state": "t=all"},
        )

        assert response.status_code == 404
        assert response.get_json()["code"] == "RECORD_NOT_FOUND"

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            _calls_path(worked.thread.id), query_string={"state": "t=never"}
        )

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_calls_past_the_engines_bounds_are_refused_with_why(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        response = _busy(
            client, container, session, _calls_path(worked.thread.id), "t=all"
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_no_state_is_refused(self, client: FlaskClient, worked: Record) -> None:
        assert client.get(_calls_path(worked.thread.id)).status_code == 400

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, worked: Record
    ) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert (
            client.get(
                _calls_path(worked.thread.id), query_string={"state": "t=all"}
            ).status_code
            == 403
        )

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient, worked: Record
    ) -> None:
        assert (
            oidc_client.get(
                _calls_path(worked.thread.id), query_string={"state": "t=all"}
            ).status_code
            == 401
        )


def _reading_path(thread: object, route: str = "") -> str:
    return f"/api/projects/ui/dashboard/conversations/{thread}/reading{route}"


def _thread_reading(after: list[dict[str, Any]]) -> ReadingSchema:
    """A reading of the record's thread, each of its three Calls answered."""
    at = STARTED + timedelta(minutes=1)
    return ReadingSchema.model_validate(
        {
            "session_id": transcripts.CAMP,
            "agent_id": None,
            "file_size": 48_112,
            "file_modified_at": STARTED + timedelta(minutes=12),
            "calls": [
                {
                    "message_id": f"msg_{position:04}",
                    "received": [
                        {"kind": "user", "at": at, "writer": "person", "text": asked}
                    ],
                    "sent": [
                        {
                            "kind": "tool_call",
                            "at": at,
                            "tool_use_id": f"toolu_{position:02}",
                            "tool": "Bash",
                            "input": {"command": "make soup"},
                            "started": None,
                            "result": None,
                        }
                    ],
                }
                for position, asked in enumerate(
                    ("Halve the soup", "Now for two", "And the bread?"), start=1
                )
            ],
            "after": after,
        }
    )


@pytest.mark.usefixtures("readings_service")
class TestGetConversationReading:
    def test_it_answers_a_batch_of_calls_with_their_blocks_cut(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        long = "a" * 1_501
        fake_collector.serve(
            _thread_reading(
                after=[
                    {
                        "kind": "user",
                        "at": STARTED + timedelta(minutes=4),
                        "writer": "person",
                        "text": long,
                    }
                ]
            )
        )
        third = worked.calls[2].id

        response = client.get(
            _reading_path(worked.thread.id),
            query_string={
                "state": f"t=all&it=conversation,{worked.thread.id}&call={third}"
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=all&by=project&m=cost.sum&col=none"
            f"&it=conversation,{worked.thread.id}&call={third}"
        )
        assert (body["status"], body["why"], body["conversation"]) == (
            "served",
            None,
            str(worked.thread.id),
        )
        assert (body["label"], body["started_by"]) == ("Work", None)
        assert (body["total"], body["held"], body["stopped"]) == (3, 3, False)
        assert (body["batches"], body["batch"]) == ([0], 0)
        assert body["characters"] == 1_501 + 3 * len("make soup") + len(
            "Halve the soupNow for twoAnd the bread?"
        )
        assert body["whole"] is True
        assert [call["call"] for call in body["calls"]] == [
            call.id for call in worked.calls[:3]
        ]
        first = body["calls"][0]
        assert first["held"] is True
        assert first["received"] == [
            {
                "block": {
                    "kind": "user",
                    "at": "2026-11-12T09:31:00Z",
                    "writer": "person",
                    "person": None,
                    "text": "Halve the soup",
                },
                "length": None,
            }
        ]
        assert first["sent"][0]["block"]["input"] == {"command": "make soup"}
        (line,) = body["calls"][2]["after"]
        assert (len(line["block"]["text"]), line["length"]) == (1_500, 1_501)

    def test_it_answers_who_sent_a_message_and_the_conversations_it_names(
        self,
        client: FlaskClient,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        worked.chat.conversation_id = transcripts.OTHER
        worked.sub_agent.session_id = transcripts.OTHER
        worked.sub_agent.main_id = worked.loose.id
        asked = transcripts.tool_call(session, worked.calls[4])
        worked.sub_agent.spawned_by_id = asked.id
        worked.sub_agent.spawned_by_tool_use_id = asked.tool_use_id
        session.flush()
        sent_at = worked.chat_turn.started_at + timedelta(seconds=3)
        fake_collector.serve(
            ReadingSchema.model_validate(
                {
                    "session_id": transcripts.OTHER,
                    "agent_id": None,
                    "file_size": 48_112,
                    "file_modified_at": STARTED + timedelta(days=1),
                    "calls": [
                        {
                            "message_id": "msg_0001",
                            "received": [
                                {
                                    "kind": "user",
                                    "at": sent_at,
                                    "writer": "brief",
                                    "text": worked.chat_turn.message,
                                }
                            ],
                            "sent": [
                                {
                                    "kind": "tool_call",
                                    "at": sent_at,
                                    "tool_use_id": asked.tool_use_id,
                                    "tool": "Agent",
                                    "input": {},
                                    "started": transcripts.SUB_AGENT,
                                    "result": None,
                                }
                            ],
                        }
                    ],
                    "after": [],
                }
            )
        )

        main = client.get(
            _reading_path(worked.loose.id), query_string={"state": "t=all"}
        ).get_json()
        started = client.get(
            _reading_path(worked.sub_agent.id), query_string={"state": "t=all"}
        ).get_json()

        (call,) = main["calls"]
        assert call["received"][0]["block"] == {
            "kind": "user",
            "at": "2026-11-12T11:30:03Z",
            "writer": "person",
            "person": {
                "handle": "ada",
                "name": "Ada Example",
                "initials": "AE",
                "avatar_slot": 1,
            },
            "text": "How is the scaling going?",
        }
        assert call["sent"][0]["block"]["conversation"] == str(worked.sub_agent.id)
        assert (started["status"], started["label"]) == ("gone", "Explore")
        assert started["started_by"] == {
            "conversation": str(worked.loose.id),
            "label": main["label"],
            "call": worked.calls[4].id,
        }

    def test_it_answers_the_batch_asked(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        fake_collector.serve(_thread_reading(after=[]))

        response = client.get(
            _reading_path(worked.thread.id),
            query_string={"state": "t=all", "batch": 1},
        )

        assert response.status_code == 200
        assert (response.get_json()["batch"], response.get_json()["calls"]) == (1, [])

    def test_a_transcript_gone_from_the_home_is_an_answer_of_its_own(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        response = client.get(
            _reading_path(worked.thread.id), query_string={"state": "t=all"}
        )

        assert response.status_code == 200
        body = response.get_json()
        assert (body["status"], body["batches"], body["batch"], body["calls"]) == (
            "gone",
            [],
            None,
            [],
        )
        assert (body["characters"], body["whole"]) == (None, None)

    def test_a_refused_read_says_why(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        fake_collector.refuse("unreadable")

        response = client.get(
            _reading_path(worked.thread.id), query_string={"state": "t=all"}
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["status"] == "refused"
        assert body["why"].startswith("the collector answered 500")

    def test_it_answers_the_full_texts_in_one_answer(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        long = "a" * 1_501
        fake_collector.serve(
            _thread_reading(
                after=[
                    {"kind": "user", "at": STARTED, "writer": "person", "text": long}
                ]
            )
        )

        response = client.get(
            _reading_path(worked.thread.id, "/texts"), query_string={"state": "t=all"}
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["whole"] is True
        assert [
            (text["call"], text["part"], text["index"], text["block"]["text"])
            for text in body["texts"]
        ] == [(worked.calls[2].id, "after", 0, long)]

    def test_it_answers_one_block_whole(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        fake_collector.serve(_thread_reading(after=[]))
        fake_collector.too_large(transcripts.CAMP)

        response = client.get(
            _reading_path(worked.thread.id, "/block"),
            query_string={
                "state": "t=all",
                "call": worked.calls[2].id,
                "part": "after",
                "index": 0,
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["whole"] is False
        assert (body["block"]["call"], body["block"]["part"]) == (
            worked.calls[2].id,
            "after",
        )
        assert len(body["block"]["block"]["text"]) == 3_000_000

    def test_a_block_the_reading_lacks_is_not_found(
        self,
        client: FlaskClient,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        fake_collector.serve(_thread_reading(after=[]))

        response = client.get(
            _reading_path(worked.thread.id, "/block"),
            query_string={
                "state": "t=all",
                "call": worked.calls[0].id,
                "part": "after",
                "index": 0,
            },
        )

        assert response.status_code == 404
        assert response.get_json()["code"] == "RECORD_NOT_FOUND"

    @pytest.mark.usefixtures("worked")
    @pytest.mark.parametrize("route", ["", "/texts", "/block"])
    def test_a_thread_the_record_does_not_hold_is_not_found(
        self, client: FlaskClient, route: str
    ) -> None:
        response = client.get(
            _reading_path("0b5e3c1a-7d42-4f6e-9a18-2c4d6e8f0a1b", route),
            query_string={"state": "t=all", "call": 1, "part": "sent", "index": 0},
        )

        assert response.status_code == 404
        assert response.get_json()["code"] == "RECORD_NOT_FOUND"

    @pytest.mark.parametrize("route", ["", "/texts", "/block"])
    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient, worked: Record, route: str
    ) -> None:
        response = client.get(
            _reading_path(worked.thread.id, route),
            query_string={
                "state": "t=never",
                "call": worked.calls[0].id,
                "part": "sent",
                "index": 0,
            },
        )

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_a_block_with_no_place_is_refused(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            _reading_path(worked.thread.id, "/block"),
            query_string={"state": "t=all", "part": "elsewhere", "index": -1},
        )

        assert response.status_code == 400

    def test_a_read_past_the_engines_bounds_is_refused_with_why(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        response = _busy(
            client, container, session, _reading_path(worked.thread.id), "t=all"
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"
