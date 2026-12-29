"""The collector's routes (F152.2, F152.3, F152.6, F152.14):
`GET /api/projects/collector/inventory`, `POST /api/projects/collector/publications`,
`POST /api/projects/collector/labels`, `PUT /api/projects/collector/vocabularies` and
`POST /api/projects/collector/walks` under the
collector's bearer, outside the sign-in gate, each answer pinned beside the
protocol's version."""

import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from queue import Empty
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.test import TestResponse

from app.models import (
    Document,
    FileClass,
    Hold,
    Transcript,
    Turn,
    User,
    Walk,
    WorkUnitKind,
    WorkUnitKindNesting,
)
from app.models.reference import HoldKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.publication_service import (
    COLLECTOR_PROTOCOL_MAX,
    COLLECTOR_PROTOCOL_MIN,
)
from app.services.sse_connection_manager import SSEConnection
from app.services.walk_service import EVENT_NAME
from tests.api.collector.support import INVENTORY, URL, _body, _camp, _post
from tests.support.database import writes
from tests.support.publications import (
    COLLECTOR_TOKEN,
    STAMP,
    appended,
    call,
    collector_headers,
    labelling,
    sub_agent,
    whole,
)
from tests.support.transcripts import CAMP, OTHER, SUB_AGENT
from tests.support.vocabularies import (
    VERSION,
    declared,
    lists,
    nesting,
    value,
    vocabularies,
)
from tests.support.working_on import Camp

WALKS = "/api/projects/collector/walks"


VOCABULARIES = "/api/projects/collector/vocabularies"


def _configure(container: ServiceContainer, token: str) -> None:
    """The app settings with `token` as the collector's bearer, for this
    test."""
    settings = container.app_config().model_copy(update={"collector_token": token})
    container.app_config.override(providers.Object(settings))


def _configure_walks(
    container: ServiceContainer, interval: float, settling: float
) -> None:
    """The app settings with those two as the walk's, for this test."""
    settings = container.app_config().model_copy(
        update={
            "collector_walk_interval_seconds": interval,
            "collector_settling_seconds": settling,
        }
    )
    container.app_config.override(providers.Object(settings))


class TestCollectorProtocolVersion:
    def test_the_shapes_pinned_here_are_the_accepted_range(self) -> None:
        # A change to a shape these tests or `tests/schemas/test_publication.py`
        # pin bumps COLLECTOR_PROTOCOL_MAX, and COLLECTOR_PROTOCOL_MIN with it
        # when the server cannot serve the old collector. 3 adds the labels
        # alone, a route a collector of 2 does not call.
        assert (COLLECTOR_PROTOCOL_MIN, COLLECTOR_PROTOCOL_MAX) == (1, 3)


class TestCollectorGate:
    """The gate every call of a collector's passes."""

    def test_a_call_without_the_bearer_is_401(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        headers = collector_headers()
        del headers["Authorization"]

        with writes(session) as wrote:
            response = _post(client, _body(_camp()), headers)

        assert response.status_code == 401
        assert response.json["code"] == "AUTHENTICATION_REQUIRED"
        assert wrote == {}

    @pytest.mark.parametrize(
        "authorization",
        ["Bearer another-token", COLLECTOR_TOKEN, f"bearer {COLLECTOR_TOKEN}"],
    )
    def test_a_call_with_another_bearer_is_401(
        self, session: DbSession, client: FlaskClient, authorization: str
    ) -> None:
        headers = {**collector_headers(), "Authorization": authorization}

        with writes(session) as wrote:
            response = _post(client, _body(_camp()), headers)

        assert response.status_code == 401
        assert wrote == {}

    def test_every_call_is_401_while_the_token_is_empty(
        self, session: DbSession, container: ServiceContainer, client: FlaskClient
    ) -> None:
        _configure(container, "")

        with writes(session) as wrote:
            for bearer in (f"Bearer {COLLECTOR_TOKEN}", "Bearer ", "Bearer"):
                headers = {**collector_headers(), "Authorization": bearer}
                assert _post(client, _body(_camp()), headers).status_code == 401

        assert wrote == {}

    @pytest.mark.parametrize("version", ["0", "4", "one", "+1", "1.0", ""])
    def test_a_version_outside_the_range_is_426_with_the_range(
        self,
        session: DbSession,
        client: FlaskClient,
        caplog: pytest.LogCaptureFixture,
        version: str,
    ) -> None:
        headers = {**collector_headers(), "X-Pilot-Collector-Protocol": version}

        with writes(session) as wrote, caplog.at_level(logging.WARNING):
            response = _post(client, _body(_camp()), headers)

        assert response.status_code == 426
        assert response.json == {
            "min": COLLECTOR_PROTOCOL_MIN,
            "max": COLLECTOR_PROTOCOL_MAX,
        }
        assert repr(version) in caplog.text
        assert wrote == {}

    def test_a_collector_of_the_oldest_version_is_taken(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        """It sends no labelling, which a call of today's may leave out."""
        headers = {
            **collector_headers(),
            "X-Pilot-Collector-Protocol": str(COLLECTOR_PROTOCOL_MIN),
        }

        response = _post(client, _body(_camp()), headers)

        assert response.status_code == 204
        assert session.scalars(select(Transcript.session_id)).all() == [CAMP]

    def test_a_call_naming_no_version_is_426(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        headers = collector_headers()
        del headers["X-Pilot-Collector-Protocol"]

        with writes(session) as wrote:
            response = _post(client, _body(_camp()), headers)

        assert response.status_code == 426
        assert response.json == {"min": 1, "max": 3}
        assert wrote == {}

    def test_the_bearer_is_asked_for_before_the_version(
        self, client: FlaskClient
    ) -> None:
        headers = {"X-Pilot-Collector-Protocol": "4"}

        assert _post(client, _body(_camp()), headers).status_code == 401

    def test_a_refused_call_is_refused_before_its_body_is_read(
        self, client: FlaskClient
    ) -> None:
        headers = {**collector_headers(), "Authorization": "Bearer another-token"}

        response = client.post(URL, data=b"no publication", headers=headers)

        assert response.status_code == 401

    def test_the_route_is_outside_the_oidc_gate(
        self, session: DbSession, coreless_app: Flask, coreless_client: FlaskClient
    ) -> None:
        assert coreless_app.container.auth_service().enabled

        response = _post(coreless_client, _body(_camp()))

        assert response.status_code == 204
        assert session.scalars(select(Transcript.session_id)).all() == [CAMP]


class TestInventory:
    def test_a_record_with_no_transcript_answers_the_walks_settings_alone(
        self, client: FlaskClient
    ) -> None:
        response = client.get(INVENTORY, headers=collector_headers())

        assert response.status_code == 200
        assert response.json == {
            "walk_interval_seconds": 30.0,
            "settling_seconds": 600.0,
            "transcripts": [],
            "conversations": [],
        }

    def test_each_transcript_pilot_holds_is_named_as_its_last_publication_left_it(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        """A main thread grown since its whole publication, its sub-agent's
        thread, and another main thread read under another version."""
        another = whole(
            session_id=OTHER,
            file_size=912,
            file_modified_at="2026-11-12T11:02:03.456789+01:00",
            collector={"version": "1.1.0"},
        )
        grown = appended(
            call=2,
            launch=2,
            prompt=2,
            calls=[call(2, predecessor="msg_0001"), call(3, predecessor="msg_0002")],
        )
        for publication in (another, _camp(), sub_agent(), grown):
            assert _post(client, _body(publication)).status_code == 204

        response = client.get(INVENTORY, headers=collector_headers())

        assert response.status_code == 200
        assert response.json["transcripts"] == [
            {
                "session_id": CAMP,
                "agent_id": None,
                "file_size": 61_000,
                "file_modified_at": "2026-11-12T10:00:00Z",
                "replayed_size": 48_112,
                "collector": "1.0.0",
                "labeller": None,
                "stamp": None,
            },
            {
                "session_id": CAMP,
                "agent_id": SUB_AGENT,
                "file_size": 48_112,
                "file_modified_at": "2026-11-12T09:42:00Z",
                "replayed_size": 48_112,
                "collector": "1.0.0",
                "labeller": None,
                "stamp": None,
            },
            {
                "session_id": OTHER,
                "agent_id": None,
                "file_size": 912,
                "file_modified_at": "2026-11-12T10:02:03.456789Z",
                "replayed_size": 912,
                "collector": "1.1.0",
                "labeller": None,
                "stamp": None,
            },
        ]

    def test_a_labelled_transcript_and_a_conversation_pilot_ran_are_named_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        client: FlaskClient,
        person: User,
    ) -> None:
        """The labeller half's shape: a main thread labelled under the
        labeller's version and stamp, and its conversation, which a worker's
        run held for a slot ran, with the document it registered."""
        container.vocabulary_service().declare(vocabularies())
        camp = Camp(container, session)
        worker = camp.worker(state=SessionState.HELD, conversation=CAMP)
        worker.created_at = datetime(2026, 11, 12, 9, 0, tzinfo=UTC)
        session.add_all(
            [
                Hold(
                    session_id=worker.id,
                    kind_code=HoldKind.SLOT,
                    started_at=datetime(2026, 11, 12, 9, 0, 1, tzinfo=UTC),
                ),
                Turn(
                    session_id=worker.id,
                    seq=1,
                    message="Survey the lake.",
                    started_at=datetime(2026, 11, 12, 9, 0, 5, 250_000, tzinfo=UTC),
                    cause_code=TurnCause.BRIEF,
                ),
            ]
        )
        survey = camp.registered(worker, read=False)
        source_path = session.get_one(Document, survey.id).source_path
        assert _post(client, _body(whole(labelling=labelling()))).status_code == 204

        response = client.get(INVENTORY, headers=collector_headers())

        assert response.status_code == 200
        [held] = response.json["transcripts"]
        assert (held["labeller"], held["stamp"]) == (VERSION, STAMP)
        assert response.json["conversations"] == [
            {
                "session_id": CAMP,
                "sessions": [
                    {
                        "id": str(worker.id),
                        "kind": "work",
                        "created_at": "2026-11-12T09:00:00Z",
                        "brief": "Survey the lake.",
                        "repo": "example/Camp",
                        "clarification": False,
                        "holds": [
                            {
                                "kind": "slot",
                                "started_at": "2026-11-12T09:00:01Z",
                                "ended_at": None,
                            }
                        ],
                        "turns": [
                            {
                                "started_at": "2026-11-12T09:00:05.250000Z",
                                "cause": "brief",
                            }
                        ],
                    }
                ],
                "documents": [
                    {
                        "id": str(survey.id),
                        "session": str(worker.id),
                        "source_path": source_path,
                    }
                ],
            }
        ]

    def test_the_walks_settings_are_the_servers(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        _configure_walks(container, interval=300.0, settling=0.0)

        response = client.get(INVENTORY, headers=collector_headers())

        assert response.json == {
            "walk_interval_seconds": 300.0,
            "settling_seconds": 0.0,
            "transcripts": [],
            "conversations": [],
        }

    def test_the_inventory_writes_nothing(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        assert _post(client, _body(_camp())).status_code == 204

        with writes(session) as wrote:
            assert client.get(INVENTORY, headers=collector_headers()).status_code == 200

        assert wrote == {}

    def test_a_call_without_the_bearer_is_401(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        assert _post(client, _body(_camp())).status_code == 204
        headers = {**collector_headers(), "Authorization": "Bearer another-token"}

        response = client.get(INVENTORY, headers=headers)

        assert response.status_code == 401
        assert response.json["code"] == "AUTHENTICATION_REQUIRED"
        assert "transcripts" not in response.json

    def test_every_call_is_401_while_the_token_is_empty(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        _configure(container, "")

        for bearer in (f"Bearer {COLLECTOR_TOKEN}", "Bearer ", "Bearer"):
            headers = {**collector_headers(), "Authorization": bearer}
            assert client.get(INVENTORY, headers=headers).status_code == 401

    @pytest.mark.parametrize("version", ["0", "4", None])
    def test_a_version_outside_the_range_is_426_with_the_range(
        self, client: FlaskClient, version: str | None
    ) -> None:
        headers = collector_headers()
        if version is None:
            del headers["X-Pilot-Collector-Protocol"]
        else:
            headers["X-Pilot-Collector-Protocol"] = version

        response = client.get(INVENTORY, headers=headers)

        assert response.status_code == 426
        assert response.json == {
            "min": COLLECTOR_PROTOCOL_MIN,
            "max": COLLECTOR_PROTOCOL_MAX,
        }

    def test_the_route_is_outside_the_oidc_gate(
        self, coreless_app: Flask, coreless_client: FlaskClient
    ) -> None:
        assert coreless_app.container.auth_service().enabled

        response = coreless_client.get(INVENTORY, headers=collector_headers())

        assert response.status_code == 200
        assert response.json["transcripts"] == []

    def test_no_other_method_is_served(self, client: FlaskClient) -> None:
        for method in ("POST", "PUT", "DELETE"):
            response = client.open(
                INVENTORY, method=method, headers=collector_headers()
            )
            assert response.status_code == 405


@pytest.fixture
def ada(container: ServiceContainer, person: User) -> Iterator[SSEConnection]:
    """A connection of the person's."""
    manager = container.sse_connection_manager()
    connection = manager.on_connect("ada-1", person.subject)
    yield connection
    manager.on_disconnect(connection)


def _events(connection: SSEConnection) -> list[dict[str, Any]]:
    """The events queued on the connection, in order."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


class TestEndWalk:
    def test_a_walks_end_is_204_and_the_walk_is_stamped(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        before = datetime.now(UTC)

        response = client.post(WALKS, headers=collector_headers())

        assert (response.status_code, response.data) == (204, b"")
        [ended_at] = session.scalars(select(Walk.ended_at)).all()
        assert before <= ended_at <= datetime.now(UTC)

    def test_a_walk_that_published_raises_one_event_once_the_call_committed(
        self, client: FlaskClient, session: DbSession, ada: SSEConnection
    ) -> None:
        """F152.14, F154.8: one per walk, whatever it published."""
        assert _post(client, _body(_camp())).status_code == 204
        assert _post(client, _body(sub_agent())).status_code == 204
        assert _events(ada) == []

        assert client.post(WALKS, headers=collector_headers()).status_code == 204

        [ended_at] = session.scalars(select(Walk.ended_at)).all()
        assert _events(ada) == [
            {
                "type": EVENT_NAME,
                "payload": {"as_of": ended_at.isoformat().replace("+00:00", "Z")},
            }
        ]

    def test_a_walk_that_published_nothing_raises_none(
        self, client: FlaskClient, session: DbSession, ada: SSEConnection
    ) -> None:
        assert _post(client, _body(_camp())).status_code == 204
        assert client.post(WALKS, headers=collector_headers()).status_code == 204
        _events(ada)

        assert client.post(WALKS, headers=collector_headers()).status_code == 204

        assert _events(ada) == []
        assert len(session.scalars(select(Walk.id)).all()) == 2

    def test_a_call_without_the_bearer_is_401_and_stamps_no_walk(
        self, session: DbSession, client: FlaskClient, ada: SSEConnection
    ) -> None:
        assert _post(client, _body(_camp())).status_code == 204
        headers = {**collector_headers(), "Authorization": "Bearer another-token"}

        with writes(session) as wrote:
            response = client.post(WALKS, headers=headers)

        assert response.status_code == 401
        assert response.json["code"] == "AUTHENTICATION_REQUIRED"
        assert wrote == {}
        assert _events(ada) == []

    def test_every_call_is_401_while_the_token_is_empty(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        _configure(container, "")

        for bearer in (f"Bearer {COLLECTOR_TOKEN}", "Bearer ", "Bearer"):
            headers = {**collector_headers(), "Authorization": bearer}
            assert client.post(WALKS, headers=headers).status_code == 401

    @pytest.mark.parametrize("version", ["0", "4", None])
    def test_a_version_outside_the_range_is_426_with_the_range(
        self, session: DbSession, client: FlaskClient, version: str | None
    ) -> None:
        headers = collector_headers()
        if version is None:
            del headers["X-Pilot-Collector-Protocol"]
        else:
            headers["X-Pilot-Collector-Protocol"] = version

        with writes(session) as wrote:
            response = client.post(WALKS, headers=headers)

        assert response.status_code == 426
        assert response.json == {
            "min": COLLECTOR_PROTOCOL_MIN,
            "max": COLLECTOR_PROTOCOL_MAX,
        }
        assert wrote == {}

    def test_the_route_is_outside_the_oidc_gate(
        self, coreless_app: Flask, coreless_client: FlaskClient
    ) -> None:
        assert coreless_app.container.auth_service().enabled

        response = coreless_client.post(WALKS, headers=collector_headers())

        assert response.status_code == 204

    def test_no_other_method_is_served(self, client: FlaskClient) -> None:
        for method in ("GET", "PUT", "DELETE"):
            response = client.open(WALKS, method=method, headers=collector_headers())
            assert response.status_code == 405


class TestDeclareVocabularies:
    def _put(
        self,
        client: FlaskClient,
        body: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> TestResponse:
        return client.put(
            VOCABULARIES,
            json=body,
            headers=collector_headers() if headers is None else headers,
        )

    def test_a_declaration_is_204_and_pilot_holds_its_lists(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        response = self._put(client, declared())

        assert (response.status_code, response.data) == (204, b"")
        assert session.scalars(
            select(WorkUnitKind.code).order_by(WorkUnitKind.position)
        ).all() == ["menu", "course", "dish"]
        recipe = session.get(FileClass, "recipe")
        assert recipe is not None
        assert (recipe.name, recipe.position, recipe.counted) == ("Recipe", 1, True)
        assert session.execute(
            select(
                WorkUnitKindNesting.inner_code, WorkUnitKindNesting.outer_code
            ).order_by(WorkUnitKindNesting.inner_code)
        ).all() == [("course", "menu"), ("dish", "course")]

    def test_the_same_declaration_again_writes_nothing(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        assert self._put(client, declared()).status_code == 204

        with writes(session) as wrote:
            response = self._put(client, declared())

        assert response.status_code == 204
        assert wrote == {}

    def test_a_list_the_record_has_no_place_for_is_400(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        body = declared(
            lists=lists() | {"batchable_condition": [value("alone", 1)]},
            groups=[],
        )

        with writes(session) as wrote:
            response = self._put(client, body)

        assert response.status_code == 400
        assert {tuple(fault["loc"]) for fault in response.json} == {
            ("lists", "batchable_condition"),
            ("groups",),
        }
        assert wrote == {}

    def test_a_body_that_is_not_json_is_400(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        with writes(session) as wrote:
            response = client.put(
                VOCABULARIES, data=b"no vocabularies", headers=collector_headers()
            )

        assert response.status_code == 400
        assert wrote == {}

    def test_a_call_that_contradicts_itself_is_400_with_every_fault_named(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        body = declared(
            lists=lists(rework_kind=[value("recooked", 1), value("recooked", 2)]),
            nesting=nesting(("pudding", "menu")),
        )

        with writes(session) as wrote:
            response = self._put(client, body)

        assert response.status_code == 400
        assert response.json["code"] == "VALIDATION_FAILED"
        assert response.json["error"] == (
            f"Cannot take the vocabularies of the labeller {VERSION} because"
            " `rework_kind`: the code `recooked` is declared 2 times;"
            " the nesting of `pudding` in `menu`: `pudding` is no Work Unit Kind"
            " the call declares"
        )
        assert wrote == {}

    def test_a_call_without_the_bearer_is_401(
        self, session: DbSession, client: FlaskClient
    ) -> None:
        headers = {**collector_headers(), "Authorization": "Bearer another-token"}

        with writes(session) as wrote:
            response = self._put(client, declared(), headers)

        assert response.status_code == 401
        assert response.json["code"] == "AUTHENTICATION_REQUIRED"
        assert wrote == {}

    def test_every_call_is_401_while_the_token_is_empty(
        self, session: DbSession, container: ServiceContainer, client: FlaskClient
    ) -> None:
        _configure(container, "")

        with writes(session) as wrote:
            for bearer in (f"Bearer {COLLECTOR_TOKEN}", "Bearer ", "Bearer"):
                headers = {**collector_headers(), "Authorization": bearer}
                assert self._put(client, declared(), headers).status_code == 401

        assert wrote == {}

    @pytest.mark.parametrize("version", ["0", "4", None])
    def test_a_version_outside_the_range_is_426_with_the_range(
        self, session: DbSession, client: FlaskClient, version: str | None
    ) -> None:
        headers = collector_headers()
        if version is None:
            del headers["X-Pilot-Collector-Protocol"]
        else:
            headers["X-Pilot-Collector-Protocol"] = version

        with writes(session) as wrote:
            response = self._put(client, declared(), headers)

        assert response.status_code == 426
        assert response.json == {
            "min": COLLECTOR_PROTOCOL_MIN,
            "max": COLLECTOR_PROTOCOL_MAX,
        }
        assert wrote == {}

    def test_the_route_is_outside_the_oidc_gate(
        self, session: DbSession, coreless_app: Flask, coreless_client: FlaskClient
    ) -> None:
        assert coreless_app.container.auth_service().enabled

        response = self._put(coreless_client, declared())

        assert response.status_code == 204
        assert session.get(WorkUnitKind, "menu") is not None

    def test_a_body_over_the_cap_is_413(
        self,
        session: DbSession,
        app: Flask,
        client: FlaskClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 256)

        with writes(session) as wrote:
            response = self._put(client, declared())

        assert response.status_code == 413
        assert wrote == {}

    def test_no_other_method_is_served(self, client: FlaskClient) -> None:
        for method in ("GET", "POST", "DELETE"):
            response = client.open(
                VOCABULARIES, method=method, headers=collector_headers()
            )
            assert response.status_code == 405
