"""/api/projects/ui/dashboard/address, a view's state checked and written back in its
normal form (F159); /api/projects/ui/dashboard/rows, a view's rows (F154.1);
/api/projects/ui/dashboard/counts/attributes and
/api/projects/ui/dashboard/counts/quick-filters, a view's two counts, each started as a
task whose events reach the caller's stream alone (F154.6); and
/api/projects/ui/dashboard/values, an attribute's values for a filter's pane."""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPConnection
from queue import Empty
from typing import Any
from urllib.parse import urlencode

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession
from waitress import create_server

from app.dashboard.bounds import Bounds
from app.database import scoped_session
from app.models import CustomRatio, Project
from app.models.reference import NumberFormat, Origin
from app.schemas.task_schema import TaskStatus
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection
from tests.api.dashboard.support import SAVED_AT, SETUP_ROOM
from tests.support.dashboard import (
    WATCHED,
    Record,
    commit_record,
    ended,
    engine_of,
    held,
    locked,
    waiting,
)
from tests.support.supervisor import WAIT_SECONDS
from tests.support.transcripts import OPUS, STARTED

ADDRESS = "/api/projects/ui/dashboard/address"


class TestGetAddress:
    def test_it_answers_the_normal_form_its_look_and_its_notes(
        self, client: FlaskClient
    ) -> None:
        response = client.get(
            ADDRESS, query_string={"state": "m=cost&m=r:gone&rel=1&by=psession"}
        )

        assert response.status_code == 200
        assert response.get_json() == {
            "address": "#dash/t=qw&by=psession&m=cost.sum&col=none&rel=1",
            "look": ["rel=1"],
            "notes": [
                'm=r:gone: no ratio has the key "gone", so the measure is dropped.'
            ],
        }

    def test_an_address_is_read_as_its_state(self, client: FlaskClient) -> None:
        body = client.get(
            ADDRESS, query_string={"state": "#dash/t=all&by=model"}
        ).get_json()

        assert body["address"] == "#dash/t=all&by=model&m=cost.sum&col=none"

    def test_it_fixes_the_time_on_request(self, client: FlaskClient) -> None:
        body = client.get(
            ADDRESS, query_string={"state": "t=lqw", "fix_time": "true"}
        ).get_json()

        assert body["address"].startswith("#dash/t=wk,")
        assert body["address"].endswith("&by=project&m=cost.sum&col=none")

    def test_it_fills_in_an_entry(self, client: FlaskClient, project: Project) -> None:
        key = project.id

        body = client.get(
            ADDRESS, query_string={"state": f"f=project:{key}"}
        ).get_json()

        assert body["address"] == (
            f"#dash/t=all&by=psession&m=cost.sum&m=misses.sum"
            f"&dr=project:{key}@project&col=none&f=project:{key}"
        )

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(ADDRESS, query_string={"state": "by=phases&rel=2"})

        assert response.status_code == 400
        body = response.get_json()
        assert body["code"] == "STATE_REFUSED"
        assert body["error"].splitlines() == [
            "Cannot read the view because its state has 2 faults.",
            '- by=phases: "phases" is no dimension. By takes a part or an '
            'attribute; describe_data("dimensions") lists them.',
            '- rel=2: "2" is no switch. rel takes 1.',
            "A By reads by=<dimension>, as in by=project.",
            "Relative reads rel=1, as in rel=1.",
        ]

    def test_a_number_no_double_holds_is_refused(self, client: FlaskClient) -> None:
        response = client.get(ADDRESS, query_string={"state": "z=nan,1"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(ADDRESS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(ADDRESS, query_string={"state": ""}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(ADDRESS, query_string={"state": ""}).status_code == 401


ROWS = "/api/projects/ui/dashboard/rows"


class TestGetRows:
    def test_it_answers_the_rows_with_their_address(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            ROWS,
            query_string={
                "state": "t=c,2026-11-12,2026-11-13&m=cost.sum&m=turns.count"
                "&col=model&rel=1"
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=c,2026-11-12,2026-11-13&by=project&m=cost.sum&m=turns.count"
            "&col=model&rel=1"
        )
        assert (body["look"], body["notes"]) == (["rel=1"], [])
        assert body["zone"] == "Europe/Amsterdam"
        assert body["window"] == [
            {"start": "2026-11-11T23:00:00Z", "end": "2026-11-13T23:00:00Z"}
        ]
        assert body["by"] == {"key": "project", "label": "Project", "group": "part"}
        assert [
            (measure["key"], measure["aggregate"], measure["stacks"])
            for measure in body["measures"]
        ] == [("cost.sum", "sum", True), ("turns.count", "count", False)]
        assert body["color"]["key"] == "model"
        assert [value["key"] for value in body["color"]["values"]] == [OPUS, None]
        assert body["all"]["n"] == [6, 2]
        assert body["rows"][0] == {
            "key": str(worked.project.id),
            "label": "Recipe box",
            "at": None,
            "focus": False,
            "values": [2.6, 2.0],
            "n": [5, 2],
            "split": [[1.85, 0.75], None],
            "marks": None,
            "marked": False,
            "next": "psession",
            "conversation": None,
        }
        assert (body["rows"][1]["key"], body["rows"][1]["next"]) == (None, "sitting")
        assert body["total_rows"] == 2
        assert body["sort"] == {"direction": "desc", "column": "cost.sum"}
        assert [measure["stand_in"] for measure in body["measures"]] == [None, None]

    def test_a_calls_row_says_the_conversation_a_click_on_it_reads(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(ROWS, query_string={"state": "t=all&by=call"}).get_json()

        assert {row["key"]: row["conversation"] for row in body["rows"]} == {
            **{call.id: str(call.transcript_id) for call in worked.calls},
            None: None,
        }

    def test_a_marked_chip_marks_rows_and_their_parts(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(
            ROWS, query_string={"state": "t=all&by=psession&c=~miss:1"}
        ).get_json()

        rows = {row["key"]: row for row in body["rows"]}
        assert rows[str(worked.work.id)]["marked"] is True
        assert rows[str(worked.work.id)]["marks"] == [1.0]
        assert rows[str(worked.chat.id)]["marks"] == [0.0]
        assert body["all"]["marks"] == [1.0]

    def test_a_part_of_pilots_work_has_its_name_and_its_time_as_an_instant(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(ROWS, query_string={"state": "t=all&by=pturn"}).get_json()

        rows = {row["key"]: row for row in body["rows"]}
        assert (
            rows[worked.work_turn.id]["label"],
            rows[worked.work_turn.id]["at"],
        ) == (
            "Turn 1 · brief",
            "2026-11-12T09:29:00Z",
        )
        assert (rows[None]["label"], rows[None]["at"]) == ("(No Pilot turn)", None)

    def test_a_time_key_is_an_instant(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(ROWS, query_string={"state": "t=all&by=sitting"}).get_json()

        assert [row["key"] for row in body["rows"]] == [
            None,
            "2026-11-13T09:30:00Z",
        ]

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(ROWS, query_string={"state": "by=phases"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_a_view_past_the_engines_bounds_is_refused_with_why(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        session.execute(
            text(
                """
                INSERT INTO calls (transcript_id, message_id, position, completed_at,
                    model_code, input_tokens, cache_write_5m_tokens,
                    cache_write_1h_tokens, cache_read_tokens, output_tokens, cost)
                SELECT :thread, 'msg_many_' || n, 100 + n, :at, :model, 1, 0, 0, 0,
                    1, n * 0.001
                FROM generate_series(1, 5000) AS n
                """
            ),
            {"thread": worked.thread.id, "at": STARTED, "model": OPUS},
        )
        session.execute(text("SET LOCAL work_mem = '64kB'"))
        session.execute(text("SET LOCAL temp_file_limit = '64kB'"))

        response = client.get(
            ROWS, query_string={"state": "t=all&by=call&m=cost.median"}
        )

        assert response.status_code == 409
        body = response.get_json()
        assert body["code"] == "QUERY_TEMP_FILE_LIMIT"
        assert body["error"] == (
            "Cannot answer the dashboard's view because a statement needed more "
            "temporary disk than the database allows one: a shorter time range or "
            "a narrower scope reads less"
        )

    def test_a_persons_ratio_is_answered_in_the_format_picked(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        """DB 640: calls over turns read as a number, not as a share."""
        session.add(
            CustomRatio(
                origin_code=Origin.PERSON,
                key="person_calls_per_turn",
                name="Calls per turn",
                numerator="calls.count",
                denominator="turns.count",
                format_code=NumberFormat.COUNT,
                saved_at=SAVED_AT,
            )
        )
        session.flush()

        body = client.get(
            ROWS,
            query_string={
                "state": "t=all&m=r:person_calls_per_turn&m=r:per_call&col=none"
            },
        ).get_json()

        assert [
            (measure["key"], measure["label"], measure["format"])
            for measure in body["measures"]
        ] == [
            ("r:person_calls_per_turn", "Calls per turn", "count"),
            ("r:per_call", "Cost per call", "usd"),
        ]

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(ROWS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(ROWS, query_string={"state": ""}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(ROWS, query_string={"state": ""}).status_code == 401

    def test_a_read_whose_client_left_ends_its_statement_and_frees_its_slot(
        self, committed: Flask
    ) -> None:
        bounds = Bounds(timeout_seconds=2 * WAIT_SECONDS, at_once=1, pool=5)
        engine = engine_of(committed)

        with (
            committed.container.dashboard_bounds.override(providers.Object(bounds)),
            _served(committed) as port,
            locked(engine, "calls"),
        ):
            asked = HTTPConnection("127.0.0.1", port, timeout=WATCHED)
            asked.request("GET", f"{ROWS}?{urlencode({'state': 't=all'})}")
            running = waiting(engine)
            asked.close()

            assert ended(engine, running)
            with (
                scoped_session(committed.container) as db,
                bounds.read(db, time.monotonic() + WAIT_SECONDS) as read,
            ):
                assert read.execute(text("SELECT 1")).scalar_one() == 1


@contextmanager
def _served(app: Flask) -> Iterator[int]:
    """`app` served by Waitress as production serves it (`backend/run.py`),
    on a port of its own while the block runs."""
    server = create_server(
        app, host="127.0.0.1", port=0, threads=4, channel_request_lookahead=1
    )
    serving = threading.Thread(target=server.run, daemon=True)
    serving.start()
    try:
        yield server.effective_port
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        serving.join(WATCHED)


ATTRIBUTE_COUNTS = "/api/projects/ui/dashboard/counts/attributes"


QUICK_FILTER_COUNTS = "/api/projects/ui/dashboard/counts/quick-filters"


VALUES = "/api/projects/ui/dashboard/values"


@pytest.fixture
def committed(committed_app: Flask) -> Flask:
    """An app on a database of its own holding `record`'s record, committed,
    so that a task's thread reads it on a session of its own while the
    request that started it ends on another."""
    commit_record(committed_app)
    return committed_app


@pytest.fixture
def streams(committed: Flask) -> Iterator[dict[str, SSEConnection]]:
    """On the committed app, a stream of ada's, who asks, and one of ben's."""
    manager = committed.container.sse_connection_manager()
    opened = {
        subject: manager.on_connect(f"{subject}-1", subject)
        for subject in ("ada", "ben")
    }
    yield opened
    for connection in opened.values():
        manager.on_disconnect(connection)


def _sign_in(client: FlaskClient, subject: str) -> None:
    response = client.post(
        "/api/projects/testing/auth/session",
        json={"subject": subject, "roles": ["editor"]},
    )
    assert response.status_code == 201, response.get_json()


def _task_events(connection: SSEConnection, task_id: str) -> list[dict[str, Any]]:
    """The task's events on the stream, up to its end."""
    events: list[dict[str, Any]] = []
    while not events or events[-1]["event_type"] not in (
        "task_completed",
        "task_failed",
    ):
        frame = connection.next_frame(timeout=30)
        assert frame is not None
        envelope = json.loads(frame.removeprefix("data: "))
        if (
            envelope["type"] == "task_event"
            and envelope["payload"]["task_id"] == task_id
        ):
            events.append(envelope["payload"])
    return events


def _queued(connection: SSEConnection) -> list[str]:
    frames = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return frames
        assert frame is not None
        frames.append(frame)


class TestStartAttributeCounts:
    def test_it_answers_at_once_and_the_counts_come_to_the_caller_alone(
        self, committed: Flask, streams: dict[str, SSEConnection]
    ) -> None:
        client = committed.test_client()
        _sign_in(client, "ada")

        response = client.post(
            ATTRIBUTE_COUNTS,
            query_string={"state": "t=all&b=gone&rel=1", "request_id": "ada-1"},
        )

        assert response.status_code == 202
        body = response.get_json()
        assert (body["address"], body["look"], body["status"]) == (
            "#dash/t=all&by=project&m=cost.sum&col=none&rel=1",
            ["rel=1"],
            "pending",
        )
        assert body["notes"] == [
            'b=gone: no quick filter has the key "gone", so it is dropped.'
        ]
        events = _task_events(streams["ada"], body["task_id"])
        types = [event["event_type"] for event in events]
        assert (types[0], types[-1]) == ("task_started", "task_completed")
        assert len(types) > 4
        assert set(types[1:-1]) == {"progress_update"}
        assert events[-2]["data"]["data"] == {
            "counts": [
                {"dimension": "event_kind", "count": 10},
                {"dimension": "event_error", "count": 2},
            ]
        }
        counts = {
            count["dimension"]: count["count"] for count in events[-1]["data"]["counts"]
        }
        assert (counts["project"], counts["conversation"], counts["call"]) == (2, 4, 6)
        assert _queued(streams["ben"]) == []

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.post(ATTRIBUTE_COUNTS, query_string={"state": "by=phases"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_an_entrys_read_past_the_engines_bounds_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        response = _busy_post(
            client,
            container,
            session,
            ATTRIBUTE_COUNTS,
            f"f=project:{worked.project.id}",
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_its_task_ends_its_statement_when_its_stream_ends(
        self, committed: Flask, streams: dict[str, SSEConnection]
    ) -> None:
        client = committed.test_client()
        _sign_in(client, "ada")
        engine = engine_of(committed)
        tasks = committed.container.task_service()

        with locked(engine, "calls"):
            response = client.post(
                ATTRIBUTE_COUNTS,
                query_string={"state": "t=all", "request_id": "ada-1"},
            )
            running = waiting(engine)
            committed.container.sse_connection_manager().on_disconnect(streams["ada"])

            assert ended(engine, running)

        assert response.status_code == 202
        found = tasks.get_task_status(response.get_json()["task_id"])
        assert found is not None
        assert found.status == TaskStatus.CANCELLED

    def test_a_stream_this_process_does_not_hold_is_refused(
        self, client: FlaskClient
    ) -> None:
        response = client.post(
            ATTRIBUTE_COUNTS,
            query_string={"state": "t=all", "request_id": "elsewhere-1"},
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "NOT_CONNECTED"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.post(ATTRIBUTE_COUNTS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert (
            client.post(ATTRIBUTE_COUNTS, query_string={"state": ""}).status_code == 403
        )

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.post(ATTRIBUTE_COUNTS, query_string={"state": ""}).status_code
            == 401
        )


class TestStartQuickFilterCounts:
    def test_it_answers_at_once_and_the_counts_come_to_the_caller_alone(
        self, committed: Flask, streams: dict[str, SSEConnection]
    ) -> None:
        client = committed.test_client()
        _sign_in(client, "ada")

        response = client.post(
            QUICK_FILTER_COUNTS,
            query_string={"state": "t=all&b=past_ttl", "request_id": "ada-1"},
        )

        assert response.status_code == 202
        body = response.get_json()
        assert (
            body["address"] == "#dash/t=all&by=project&m=cost.sum&b=past_ttl&col=none"
        )
        events = _task_events(streams["ada"], body["task_id"])
        assert [event["event_type"] for event in events] == [
            "task_started",
            "task_completed",
        ]
        assert events[-1]["data"] == {
            "quick_filters": [
                {"key": "compactions", "count": 0, "amount": None},
                {"key": "expensive", "count": 0, "amount": 0.0},
                {"key": "misses", "count": 0, "amount": 0.0},
                {"key": "outliers", "count": 0, "amount": None},
                {"key": "past_ttl", "count": 1, "amount": 0.0},
            ]
        }
        assert _queued(streams["ben"]) == []

    def test_its_task_cancelled_ends_its_statement(
        self, committed: Flask, streams: dict[str, SSEConnection]
    ) -> None:
        client = committed.test_client()
        _sign_in(client, "ada")
        engine = engine_of(committed)

        with locked(engine, "calls"):
            response = client.post(
                QUICK_FILTER_COUNTS,
                query_string={"state": "t=all", "request_id": "ada-1"},
            )
            running = waiting(engine)
            cancelled = client.post(
                f"/api/projects/ui/tasks/{response.get_json()['task_id']}/cancel"
            )

            assert ended(engine, running)

        assert (response.status_code, cancelled.status_code) == (202, 200)

    def test_a_task_whose_read_passes_the_bounds_fails_with_why(
        self, committed: Flask, streams: dict[str, SSEConnection]
    ) -> None:
        client = committed.test_client()
        _sign_in(client, "ada")
        container = committed.container
        bounds = Bounds(timeout_seconds=0.2, at_once=2, pool=5)

        with (
            container.dashboard_bounds.override(providers.Object(bounds)),
            scoped_session(container) as other,
            held(bounds, other, 1, count=True),
        ):
            response = client.post(QUICK_FILTER_COUNTS, query_string={"state": "t=all"})
            events = _task_events(streams["ada"], response.get_json()["task_id"])

        assert response.status_code == 202
        assert events[-1]["event_type"] == "task_failed"
        assert events[-1]["data"]["error"] == (
            "Cannot answer the dashboard's view because the engine already runs "
            "the counts' 1 statements at once and none ended within 0.2 s"
        )

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.post(QUICK_FILTER_COUNTS, query_string={"state": "by=phases"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_an_entrys_read_past_the_engines_bounds_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        response = _busy_post(
            client,
            container,
            session,
            QUICK_FILTER_COUNTS,
            f"f=project:{worked.project.id}",
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.post(QUICK_FILTER_COUNTS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert (
            client.post(QUICK_FILTER_COUNTS, query_string={"state": ""}).status_code
            == 403
        )

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.post(
                QUICK_FILTER_COUNTS, query_string={"state": ""}
            ).status_code
            == 401
        )


def _busy_post(
    client: FlaskClient,
    container: ServiceContainer,
    session: DbSession,
    path: str,
    state: str,
) -> Any:
    """The answer to a start while every slot of the engine's is held."""
    bounds = Bounds(timeout_seconds=SETUP_ROOM, at_once=2, pool=5)
    with (
        container.dashboard_bounds.override(providers.Object(bounds)),
        held(bounds, session),
    ):
        return client.post(path, query_string={"state": state})


class TestGetValues:
    def test_it_answers_an_attributes_values_without_its_own_chips(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            VALUES,
            query_string={
                "state": f"t=all&c=project:{worked.project.id}",
                "dimension": "project",
            },
        )

        assert response.status_code == 200
        assert response.get_json() == {
            "address": (
                f"#dash/t=all&by=project&m=cost.sum&c=project:{worked.project.id}"
                "&col=none"
            ),
            "look": [],
            "notes": [],
            "zone": "Europe/Amsterdam",
            "dimension": {"key": "project", "label": "Project", "group": "part"},
            "values": [
                {
                    "key": str(worked.project.id),
                    "label": "Recipe box",
                    "count": 5,
                    "cost": 2.6,
                },
                {"key": None, "label": "(No project)", "count": 1, "cost": 0.05},
            ],
            "total": 2,
        }

    def test_a_search_keeps_those_whose_label_holds_it(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(
            VALUES,
            query_string={"state": "t=all", "dimension": "day", "search": "11-13"},
        ).get_json()

        assert [(value["key"], value["count"]) for value in body["values"]] == [
            ("2026-11-13", 1)
        ]

    def test_no_such_dimension_is_refused_with_the_nearest(
        self, client: FlaskClient
    ) -> None:
        response = client.get(
            VALUES, query_string={"state": "t=all", "dimension": "projct"}
        )

        assert response.status_code == 400
        assert response.get_json()["code"] == "VALIDATION_FAILED"
        assert 'Did you mean "project"?' in response.get_json()["error"]

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(
            VALUES, query_string={"state": "by=phases", "dimension": "project"}
        )

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_a_read_past_the_engines_bounds_is_refused_with_why(
        self, client: FlaskClient, container: ServiceContainer, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=SETUP_ROOM, at_once=2, pool=5)

        with (
            container.dashboard_bounds.override(providers.Object(bounds)),
            held(bounds, session),
        ):
            response = client.get(
                VALUES, query_string={"state": "t=all", "dimension": "project"}
            )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_no_dimension_is_refused(self, client: FlaskClient) -> None:
        assert client.get(VALUES, query_string={"state": "t=all"}).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert (
            client.get(
                VALUES, query_string={"state": "", "dimension": "project"}
            ).status_code
            == 403
        )

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.get(
                VALUES, query_string={"state": "", "dimension": "project"}
            ).status_code
            == 401
        )
