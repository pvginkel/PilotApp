"""/api/projects/ui/dashboard/series and /api/projects/ui/dashboard/series/events, a
view's series and its events strip (F163.3, F164.6); /api/projects/ui/dashboard/lanes, a
view's lanes (F164.6)."""

from datetime import timedelta

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.bounds import Bounds
from app.services.container import ServiceContainer
from tests.api.dashboard.support import SETUP_ROOM, _busy
from tests.support import transcripts
from tests.support.dashboard import Record, held
from tests.support.labels import work_unit
from tests.support.transcripts import OPUS, STARTED

SERIES = "/api/projects/ui/dashboard/series"


EVENTS = "/api/projects/ui/dashboard/series/events"


def _many_calls(db: DbSession, worked: Record) -> None:
    db.execute(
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


class TestGetSeries:
    def test_it_answers_the_points_and_the_panels_with_their_address(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            SERIES,
            query_string={
                "state": "t=all&p=time,day&m=cost.sum&m=cost.max.conversation&rel=1"
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=all&by=project&p=time,day&m=cost.sum&m=cost.max.conversation"
            "&col=none&rel=1"
        )
        assert (body["look"], body["notes"]) == (["rel=1"], [])
        assert (body["zone"], body["window"], body["presentation"]) == (
            "Europe/Amsterdam",
            None,
            "time",
        )
        assert body["by"] == {"key": "day", "label": "Day", "group": "time"}
        assert body["roll"] == {"read": 10, "before": 15}
        assert body["points"][0] == {
            "key": "2026-11-12",
            "label": None,
            "at": None,
            "focus": False,
            "values": [2.6, 1.75],
            "n": [5, 2],
            "split": None,
            "marks": None,
            "marked": False,
            "next": None,
            "conversation": None,
            "color": None,
            "axis": None,
            "starts_at": "2026-11-11T23:00:00Z",
            "ends_at": "2026-11-12T23:00:00Z",
        }
        assert body["total_points"] == 2
        assert body["off_axis"] is None
        column, items = body["measures"]
        assert (column["key"], column["kind"], column["band"], column["dots"]) == (
            "cost.sum",
            "column",
            None,
            None,
        )
        assert (
            items["kind"],
            items["outliers"],
            items["before"],
            items["total_dots"],
        ) == (
            "items",
            [],
            0,
            3,
        )
        assert items["band"] == [None, None, None]
        assert items["dots"][0] == {
            "point": 0,
            "key": str(worked.thread.id),
            "label": "Work",
            "value": 1.75,
            "at": "2026-11-12T09:31:00Z",
            "focus": False,
            "next": "call",
        }
        assert body["markers"] == []

    def test_a_points_color_is_a_place_among_the_colors_values(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(
            SERIES,
            query_string={"state": "t=all&p=time,day&m=cost.median&col=model"},
        ).get_json()

        assert body["colored_by"] == {
            "key": "cost.sum",
            "label": "Cost",
            "format": "usd",
        }
        assert body["color"] == {
            "key": "model",
            "label": "Model",
            "values": [
                {"key": OPUS, "label": OPUS, "total": 1.9, "others": 0},
                {
                    "key": None,
                    "label": "(Estimate: no model)",
                    "total": 0.75,
                    "others": 0,
                },
            ],
        }
        assert [point["color"] for point in body["points"]] == [0, 0]

    def test_past_its_limits_it_says_how_many_there_are(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        worked: Record,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(container.dashboard_limits(), "points", 1)
        monkeypatch.setattr(container.dashboard_limits(), "dots", 1)

        body = client.get(
            SERIES,
            query_string={"state": "t=all&p=time,day&m=cost.max.conversation"},
        ).get_json()

        assert [point["key"] for point in body["points"]] == ["2026-11-13"]
        assert body["total_points"] == 2
        (measure,) = body["measures"]
        assert [dot["key"] for dot in measure["dots"]] == [str(worked.loose.id)]
        assert (measure["total_dots"], measure["before"]) == (3, 2)

    def test_a_band_and_a_marker_carry_their_numbers_and_times(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        later = transcripts.component_version(session, "claude-code", "2.1.318")
        start = transcripts.launch(
            session, worked.loose, started_at=STARTED + timedelta(days=1)
        )
        session.add(
            models.LaunchComponent(
                launch_id=start.id,
                component_version_id=later.id,
                component_code="claude-code",
            )
        )
        worked.calls[4].launch_id = start.id
        worked.chat.created_at = worked.work.created_at + timedelta(hours=1)
        session.flush()

        body = client.get(
            SERIES, query_string={"state": "t=all&by=psession&p=order&roll=1,1"}
        ).get_json()

        assert body["by"]["key"] == "session_start"
        assert [point["key"] for point in body["points"]] == [
            str(worked.work.id),
            str(worked.chat.id),
        ]
        assert body["measures"][0]["band"] == [
            None,
            {"first": 1.85, "median": 1.85, "third": 1.85},
        ]
        body = client.get(SERIES, query_string={"state": "t=all&p=time,day"}).get_json()
        assert body["markers"] == [
            {
                "kind": "claude_code_version",
                "value": "2.1.318",
                "before": "2.1.317",
                "at": "2026-11-13T09:30:00Z",
            }
        ]

    def test_a_roles_configuration_marker_carries_its_role_and_both_configurations(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        # The work item's Launch carried out a cook's course on Opus at high,
        # and the loose thread's a cook's next course, a day later, on Opus
        # with no effort.
        first = work_unit(session, "kitchen|Soup", role="cook")
        second = work_unit(
            session,
            "kitchen|Fish",
            role="cook",
            started_at=STARTED + timedelta(days=1),
        )
        launch = session.get_one(models.Launch, worked.calls[0].launch_id)
        launch.work_unit_id = first.id
        worked.calls[4].launch_id = transcripts.launch(
            session,
            worked.loose,
            started_at=STARTED + timedelta(days=1),
            work_unit_id=second.id,
        ).id
        session.flush()

        body = client.get(SERIES, query_string={"state": "t=all&p=time,day"}).get_json()

        assert body["markers"] == [
            {
                "kind": "model",
                "role": "cook",
                "value": {"model": OPUS, "effort": None},
                "before": {"model": OPUS, "effort": "high"},
                "at": "2026-11-13T09:30:00Z",
            }
        ]

    def test_a_view_with_no_series_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(SERIES, query_string={"state": "t=all&by=project"})

        assert response.status_code == 400
        body = response.get_json()
        assert body["code"] == "STATE_REFUSED"
        assert body["error"].splitlines()[1].startswith("- p=rows: the view draws rows")

    def test_a_view_past_the_engines_bounds_is_refused_with_why(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        _many_calls(session, worked)
        session.execute(text("SET LOCAL work_mem = '64kB'"))
        session.execute(text("SET LOCAL temp_file_limit = '64kB'"))

        response = client.get(
            SERIES, query_string={"state": "t=all&p=time,day&m=cost.median"}
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_TEMP_FILE_LIMIT"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(SERIES).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(SERIES, query_string={"state": "p=time"}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.get(SERIES, query_string={"state": "p=time"}).status_code == 401
        )


class TestGetSeriesEvents:
    def test_it_answers_each_points_events_by_kind(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            EVENTS, query_string={"state": "t=all&p=time,day&ev=-cache_miss"}
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=all&by=project&p=time,day&m=cost.sum&col=none&ev=-cache_miss"
        )
        assert (body["look"], body["notes"]) == (["ev=-cache_miss"], [])
        assert body["by"] == {"key": "day", "label": "Day", "group": "time"}
        assert body["kinds"][0] == {
            "key": "api_error",
            "label": "api_error",
            "is_error": True,
            "total": 1,
        }
        assert [kind["is_error"] for kind in body["kinds"]] == [True] * 4 + [False] * 6
        assert body["buckets"] == [
            {"key": "2026-11-12", "counts": [1] * 10, "errors": 4}
        ]
        assert body["refused"] is None
        assert (body["zone"], body["window"]) == ("Europe/Amsterdam", None)

    def test_a_view_with_no_series_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(EVENTS, query_string={"state": "p=lanes&by=call"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_a_strip_past_the_engines_bounds_is_refused_with_why(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        bounds = Bounds(timeout_seconds=SETUP_ROOM, at_once=2, pool=5)

        with (
            container.dashboard_bounds.override(providers.Object(bounds)),
            held(bounds, session),
        ):
            response = client.get(EVENTS, query_string={"state": "p=time"})

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(EVENTS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(EVENTS, query_string={"state": "p=time"}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.get(EVENTS, query_string={"state": "p=time"}).status_code == 401
        )


LANES = "/api/projects/ui/dashboard/lanes"


class TestGetLanes:
    def test_it_answers_each_lane_its_runs_its_waits_and_its_events(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(LANES, query_string={"state": "t=all&p=lanes&z=1,2"})

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=all&by=project&p=lanes&m=cost.sum&col=none&z=1,2"
        )
        assert (body["look"], body["notes"]) == (["z=1,2"], [])
        assert body["by"] == {"key": "project", "label": "Project", "group": "part"}
        assert (body["total_lanes"], body["wait_seconds"], body["resolution"]) == (
            2,
            60.0,
            None,
        )
        assert (body["starts_at"], body["ends_at"]) == (
            "2026-11-12T09:31:00Z",
            "2026-11-13T09:30:00Z",
        )
        assert body["weeks"] == ["2026-11-12T10:00:00Z"]
        assert body["kinds"][0] == {
            "key": "api_error",
            "label": "api_error",
            "is_error": True,
            "total": 1,
        }
        lane = body["lanes"][0]
        assert (lane["key"], lane["label"], lane["values"]) == (
            str(worked.project.id),
            "Recipe box",
            [2.6],
        )
        assert (lane["starts_at"], lane["ends_at"]) == (
            "2026-11-12T09:31:00Z",
            "2026-11-12T11:33:00Z",
        )
        assert lane["runs"][:2] == [
            {
                "starts_at": "2026-11-12T09:31:00Z",
                "ends_at": "2026-11-12T09:31:00Z",
                "color": 0,
                "conversation": str(worked.thread.id),
                "n": 1,
                "cost": 0.5,
            },
            {
                "starts_at": "2026-11-12T09:32:00Z",
                "ends_at": "2026-11-12T09:32:30Z",
                "color": 0,
                "conversation": str(worked.thread.id),
                "n": 1,
                "cost": 0.25,
            },
        ]
        assert body["run_color"] == {
            "key": "segment_kind",
            "label": "Segment kind",
            "values": [
                {
                    "key": None,
                    "label": "(No segment)",
                    "total": pytest.approx(2.65),
                    "others": 0,
                }
            ],
        }
        assert lane["waits"][0] == {
            "starts_at": "2026-11-12T09:31:00Z",
            "ends_at": "2026-11-12T09:32:00Z",
            "conversation": str(worked.thread.id),
            "call": worked.calls[1].id,
            "past_ttl": False,
            "n": 1,
        }
        error = lane["events"][0]
        assert error == {
            "at": "2026-11-12T09:31:30Z",
            "kind": "api_error",
            "is_error": True,
            "key": error["key"],
            "conversation": str(worked.thread.id),
            "call": worked.calls[0].id,
            "cost": 0.5,
            "detail": {
                "qualifier": "529",
                "tool": None,
                "characters": None,
                "denial": None,
                "command": None,
                "trigger": None,
                "model": None,
            },
            "n": 1,
        }
        assert error["key"].startswith("api_error:")

    def test_a_view_not_in_lanes_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(LANES, query_string={"state": "p=table"})

        assert response.status_code == 400
        body = response.get_json()
        assert body["code"] == "STATE_REFUSED"
        assert body["error"].splitlines()[1] == (
            "- p=table: the view draws a table, and only a view in lanes has lanes. "
            "Lanes take p=lanes, with a By that is a part."
        )

    def test_lanes_past_the_engines_bounds_are_refused_with_why(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        worked: Record,
    ) -> None:
        response = _busy(client, container, session, LANES, "p=lanes")

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(LANES).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(LANES, query_string={"state": "p=lanes"}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.get(LANES, query_string={"state": "p=lanes"}).status_code == 401
        )
