"""/api/projects/ui/dashboard/catalogue, what a view of the dashboard may name, a part
at a call (F154.4), with what the dashboard stores (F155)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import delete
from sqlalchemy.orm import Session as DbSession

from app.dashboard.views import VIEWS
from app.models import (
    Component,
    CustomRatio,
    EventKind,
    Project,
    QuickFilter,
    QuotaWeek,
    SavedView,
)
from app.models.reference import NumberFormat, Origin
from app.services.container import ServiceContainer
from tests.api.dashboard.support import DAY, HOUR, SAVED_AT
from tests.support.transcripts import reference

CATALOGUE = "/api/projects/ui/dashboard/catalogue"


# The starts of weeks 44 to 46 of 2026, a Thursday 10:00 UTC each.
WEEK_44 = datetime(2026, 10, 29, 10, tzinfo=UTC)


WEEK_45 = WEEK_44 + 7 * DAY


WEEK_46 = WEEK_45 + 7 * DAY


def _part(client: FlaskClient, part: str) -> dict[str, Any]:
    response = client.get(CATALOGUE, query_string={"part": part})
    assert response.status_code == 200
    body: dict[str, Any] = response.get_json()
    return body


def _by_key(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {entry["key"]: entry for entry in entries}


class TestGetCatalogue:
    def test_a_part_carries_its_own_fields_and_the_others_null(
        self, client: FlaskClient
    ) -> None:
        fields = {
            "dimensions": {"dimensions", "markers"},
            "measures": {"facts", "figures", "aggregates", "grains", "ratios"},
            "time": {"ranges", "quota_weeks", "zone", "sitting_gap_seconds"},
            "stored": {"saved_views", "quick_filters", "custom_ratios"},
        }

        for part, own in fields.items():
            body = _part(client, part)

            assert body["part"] == part
            assert {key for key, value in body.items() if value is not None} == own | {
                "part"
            }
            assert set(body) == {"part"}.union(*fields.values())

    def test_the_dimensions(self, client: FlaskClient) -> None:
        dimensions = _by_key(_part(client, "dimensions")["dimensions"])

        assert dimensions["project"] == {
            "key": "project",
            "label": "Project",
            "group": "part",
            "line": (
                "The project a Session of Pilot's worked, or the adopted one a "
                "thread is of"
            ),
            "null": "(No project)",
            "facts": ["call", "turn", "event"],
            "values": None,
            "one": "project",
            "many": "projects",
            "next": "psession",
            "next_null": "sitting",
            "next_held": None,
            "base": None,
            "focus": True,
            "unit": None,
        }
        assert dimensions["session_start"]["base"] == "psession"
        assert {
            key: one["unit"]
            for key, one in dimensions.items()
            if one["group"] == "time"
        } == {"qweek": "quota_week", "day": "day", "weekday": None, "hod": None}
        assert [key for key, one in dimensions.items() if one["focus"]] == [
            "project",
            "psession",
        ]
        assert dimensions["miss"]["values"] == [
            {
                "code": "1",
                "name": "Cache miss",
                "line": None,
                "position": None,
                "is_error": None,
            },
            {
                "code": "0",
                "name": "No miss",
                "line": None,
                "position": None,
                "is_error": None,
            },
        ]
        assert {dimension["group"] for dimension in dimensions.values()} == {
            "part",
            "attribute",
            "time",
            "order",
        }

    def test_the_event_kinds_say_which_are_errors(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        reference(session, EventKind, "api_error", is_error=True)

        dimensions = _by_key(_part(client, "dimensions")["dimensions"])

        errors = {
            kind["code"]
            for kind in dimensions["event_kind"]["values"]
            if kind["is_error"]
        }
        assert errors == {
            "api_error",
            "hook_error",
            "max_tokens",
            "model_fallback",
            "refusal",
        }

    def test_a_components_version_is_a_dimension(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        session.add(Component(code="claude-code", name="Claude Code"))
        session.flush()

        dimensions = _by_key(_part(client, "dimensions")["dimensions"])

        assert dimensions["claude_code_version"]["label"] == "Claude Code version"
        assert dimensions["claude_code_version"]["facts"] == ["call", "event"]

    @pytest.mark.usefixtures("service_user")
    def test_the_labellers_declared_rows_are_parts_values_and_figures(
        self, client: FlaskClient, project: Project
    ) -> None:
        loaded = client.post(
            "/api/projects/testing/scenarios",
            json={"scenario": "supper", "projects": {"recipe-box": str(project.id)}},
        )
        assert loaded.status_code == 201

        dimensions = _by_key(_part(client, "dimensions")["dimensions"])
        measures = _part(client, "measures")

        assert dimensions["errand"] == {
            "key": "errand",
            "label": "Errand",
            "group": "part",
            "line": "The widest kind of work.",
            "null": "(No Errand)",
            "facts": ["call", "event", "work_unit"],
            "values": None,
            "one": "Errand",
            "many": "Errand",
            "next": "leg",
            "next_null": "work_unit",
            "next_held": None,
            "base": None,
            "focus": True,
            "unit": None,
        }
        assert dimensions["project"]["next_held"] == "errand"
        assert dimensions["segment_kind"]["values"][0] == {
            "code": "prep",
            "name": "Prep",
            "line": "Looking things over.",
            "position": 1,
            "is_error": None,
        }
        assert _by_key(measures["figures"])["parts"] == {
            "key": "parts",
            "label": "Parts",
            "fact": "work_unit",
            "line": "The units it was cut into.",
            "format": "count",
            "aggregate": "sum",
            "aggregates": ["sum", "median", "mean", "max", "p90"],
            "token_kinds": None,
            "stacks": True,
        }
        assert _by_key(measures["grains"])["leg"]["figures"] == [
            "calls",
            "cost",
            "tokens",
            "misses",
            "miss_cost",
            "ctx",
            "rework_cost",
        ]

    def test_a_components_version_is_a_kind_of_marker(
        self, client: FlaskClient, session: DbSession, container: ServiceContainer
    ) -> None:
        configuration = {
            "key": "model",
            "label": "Model and effort",
            "line": "Where the model or the effort a role ran with changed",
            "dimension": None,
        }
        assert _part(client, "dimensions")["markers"] == [configuration]
        session.add(Component(code="claude-code", name="Claude Code"))
        session.flush()
        container.catalogue_service().drop()

        assert _part(client, "dimensions")["markers"] == [
            {
                "key": "claude_code_version",
                "label": "Claude Code version",
                "line": "Where a version of Claude Code was first seen",
                "dimension": "claude_code_version",
            },
            configuration,
        ]

    def test_the_measures(self, client: FlaskClient) -> None:
        body = _part(client, "measures")

        assert body["facts"] == [
            {"key": "call", "label": "Calls", "counts": "calls", "grain": "call"},
            {
                "key": "turn",
                "label": "Pilot turns",
                "counts": "turns",
                "grain": "pturn",
            },
            {"key": "event", "label": "Events", "counts": "events", "grain": "event"},
            {
                "key": "work_unit",
                "label": "Work units",
                "counts": "units",
                "grain": "work_unit",
            },
        ]
        figures = _by_key(body["figures"])
        assert figures["tokens"] == {
            "key": "tokens",
            "label": "Tokens",
            "fact": "call",
            "line": (
                "The tokens a Call counts: read fresh, written to the cache, "
                "read from it and written by the model"
            ),
            "format": "tokens",
            "aggregate": "sum",
            "aggregates": ["sum", "median", "mean", "max", "p90"],
            "token_kinds": ["input", "cache_write", "cache_read", "output"],
            "stacks": True,
        }
        assert figures["calls"]["aggregates"][-1] == "count"
        assert figures["reported_cost"]["fact"] == "turn"
        assert [aggregate["key"] for aggregate in body["aggregates"]] == [
            "sum",
            "median",
            "mean",
            "max",
            "p90",
            "count",
        ]
        grains = _by_key(body["grains"])
        assert grains["conversation"] == {
            "key": "conversation",
            "one": "conversation",
            "many": "conversations",
            "figures": [
                "calls",
                "cost",
                "tokens",
                "misses",
                "miss_cost",
                "ctx",
                "rework_cost",
            ],
            "shows": [],
        }
        assert grains["call"]["figures"][-2:] == ["miss_cost", "events"]
        assert grains["call"]["shows"] == [
            "conversation",
            "model",
            "effort",
            "call_class",
            "avoidable_kind",
            "miss",
            "miss_cause",
            "rewind",
            "compaction",
            "compact_trigger",
            "person",
            "estimate",
        ]
        assert grains["event"]["shows"] == ["event_kind", "event_error"]
        assert body["ratios"] == [
            {
                "key": "overhead",
                "label": "Overhead ratio",
                "line": (
                    "The cost of Pilot's chats, jobs and runs over the cost of "
                    "its work items; what ran outside Pilot is in neither"
                ),
                "format": "share",
                "numerator": "cost.sum(source=chat|pilot)",
                "denominator": "cost.sum(source=work)",
                "origin": None,
            },
            {
                "key": "miss_share",
                "label": "Miss-cost share",
                "line": "The cost of the cache misses over the cost of all",
                "format": "share",
                "numerator": "miss_cost.sum",
                "denominator": "cost.sum",
                "origin": None,
            },
            {
                "key": "rework_share",
                "label": "Rework share",
                "line": (
                    "The cost of work done again, of any rework kind, over the "
                    "cost of all"
                ),
                "format": "share",
                "numerator": "cost.sum(rework=1)",
                "denominator": "cost.sum",
                "origin": None,
            },
            {
                "key": "per_call",
                "label": "Cost per call",
                "line": "The cost over the number of Calls",
                "format": "usd",
                "numerator": "cost.sum",
                "denominator": "calls.count",
                "origin": None,
            },
        ]

    def test_an_items_figures_and_dimensions_are_the_catalogues(
        self, client: FlaskClient
    ) -> None:
        body = _part(client, "measures")
        figures = _by_key(body["figures"])
        dimensions = _by_key(_part(client, "dimensions")["dimensions"])

        for grain in body["grains"]:
            assert set(grain["figures"]) <= set(figures), grain["key"]
            assert set(grain["shows"]) <= set(dimensions), grain["key"]

    def test_the_time(self, client: FlaskClient) -> None:
        body = _part(client, "time")

        assert body["zone"] == "Europe/Amsterdam"
        assert body["sitting_gap_seconds"] == 14400
        assert body["ranges"][0] == {
            "key": "today",
            "label": "Today",
            "line": "Today, from midnight",
        }
        assert [range_["key"] for range_ in body["ranges"]] == [
            "today",
            "d2",
            "d7",
            "qw",
            "lqw",
            "l2",
            "l4",
            "l8",
            "all",
        ]

    def test_the_quota_weeks_newest_first_each_with_its_label(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        session.execute(delete(QuotaWeek))
        session.add_all(
            QuotaWeek(starts_at=starts_at, ends_at=ends_at)
            for starts_at, ends_at in [
                # Weeks 44 and 45, Thursday 10:00 UTC to the next.
                (WEEK_44, WEEK_45),
                (WEEK_45, WEEK_46),
                # Resets cut the next two weeks short, each holding Thursday
                # 12 November, so both are week 46; the one after them,
                # Friday to Tuesday, holds no Thursday.
                (WEEK_46, WEEK_46 + 2 * HOUR),
                (WEEK_46 + 2 * HOUR, WEEK_46 + DAY + 2 * HOUR),
                (WEEK_46 + DAY + 2 * HOUR, WEEK_46 + 5 * DAY),
            ]
        )
        session.flush()

        weeks = _part(client, "time")["quota_weeks"]

        assert weeks == [
            {
                "starts_at": "2026-11-13T12:00:00Z",
                "ends_at": "2026-11-17T10:00:00Z",
                "year": None,
                "week": None,
                "starts_on": "2026-11-13",
                "running": True,
            },
            {
                "starts_at": "2026-11-12T12:00:00Z",
                "ends_at": "2026-11-13T12:00:00Z",
                "year": 2026,
                "week": 46,
                "starts_on": None,
                "running": False,
            },
            {
                "starts_at": "2026-11-12T10:00:00Z",
                "ends_at": "2026-11-12T12:00:00Z",
                "year": 2026,
                "week": 46,
                "starts_on": None,
                "running": False,
            },
            {
                "starts_at": "2026-11-05T10:00:00Z",
                "ends_at": "2026-11-12T10:00:00Z",
                "year": 2026,
                "week": 45,
                "starts_on": None,
                "running": False,
            },
            {
                "starts_at": "2026-10-29T10:00:00Z",
                "ends_at": "2026-11-05T10:00:00Z",
                "year": 2026,
                "week": 44,
                "starts_on": None,
                "running": False,
            },
        ]

    def test_the_quota_weeks_are_read_at_each_call(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        session.execute(delete(QuotaWeek))
        session.add(QuotaWeek(starts_at=WEEK_44, ends_at=WEEK_45))
        session.flush()
        assert [week["week"] for week in _part(client, "time")["quota_weeks"]] == [44]

        # The weeks follow the usage readings, the catalogue held meanwhile.
        session.add(QuotaWeek(starts_at=WEEK_45, ends_at=WEEK_46))
        session.flush()

        weeks = _part(client, "time")["quota_weeks"]
        assert [(week["week"], week["running"]) for week in weeks] == [
            (45, True),
            (44, False),
        ]

    def test_what_it_stores(self, client: FlaskClient, session: DbSession) -> None:
        session.add(
            SavedView(
                origin_code=Origin.PERSON,
                name="Projects",
                state="t=d7&by=model&m=cost.sum&col=none",
                saved_at=SAVED_AT,
            )
        )
        session.flush()

        body = _part(client, "stored")

        views = body["saved_views"]
        assert [(view["system"], view["name"]) for view in views] == [
            (True, "Projects"),
            (True, "Where the week went"),
            (True, "Work types"),
            (False, "Projects"),
        ]
        assert {key: value for key, value in views[0].items() if key != "saved_at"} == {
            "id": views[0]["id"],
            "system": True,
            "origin": "pilot",
            "key": "projects",
            "name": "Projects",
            "address": "#dash/" + VIEWS[0].state,
            "note": VIEWS[0].note,
        }
        assert views[-1]["origin"] == "person"
        assert views[-1]["key"] is None
        assert views[-1]["address"] == "#dash/t=d7&by=model&m=cost.sum&col=none"
        assert views[-1]["saved_at"] == "2026-11-20T09:30:00Z"
        quick_filters = _by_key(body["quick_filters"])
        assert list(quick_filters) == [
            "compactions",
            "expensive",
            "misses",
            "outliers",
            "past_ttl",
        ]
        assert {
            key: value
            for key, value in quick_filters["past_ttl"].items()
            if key not in ("id", "saved_at")
        } == {
            "key": "past_ttl",
            "label": "Waits past the cache TTL",
            "condition": "past_ttl:1",
            "marks": False,
            "amount": "miss_cost",
            "note": (
                "The Calls that waited longer than the cache their predecessor "
                "wrote lives; the amount is the cost of those that missed it"
            ),
            "offered": True,
        }
        assert body["custom_ratios"] == []

    def test_a_stored_ratio_is_a_measure_with_its_origin(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        session.add(
            CustomRatio(
                origin_code=Origin.PERSON,
                key="person_per_turn",
                name="Cost per turn",
                numerator="reported_cost.sum",
                denominator="turns.count",
                format_code=NumberFormat.USD,
                saved_at=SAVED_AT,
            )
        )
        session.flush()

        ratios = _part(client, "measures")["ratios"]

        assert ratios[-1] == {
            "key": "person_per_turn",
            "label": "Cost per turn",
            "line": None,
            "format": "usd",
            "numerator": "reported_cost.sum",
            "denominator": "turns.count",
            "origin": "person",
        }

    def test_a_persons_ratio_is_in_the_format_picked_a_loaded_ones_its_measures(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        """DB 640: two counts make a share where no person picked a format."""
        session.add_all(
            [
                CustomRatio(
                    origin_code=Origin.PERSON,
                    key="person_calls_per_turn",
                    name="Calls per turn",
                    numerator="calls.count",
                    denominator="turns.count",
                    format_code=NumberFormat.COUNT,
                    saved_at=SAVED_AT,
                ),
                CustomRatio(
                    origin_code=Origin.WORKFLOW,
                    key="calls_per_turn",
                    name="Calls per turn",
                    numerator="calls.count",
                    denominator="turns.count",
                    saved_at=SAVED_AT,
                ),
            ]
        )
        session.flush()

        measures = _part(client, "measures")["ratios"]
        stored = _part(client, "stored")["custom_ratios"]

        assert [
            (ratio["key"], ratio["format"])
            for ratio in measures
            if ratio["origin"] is not None
        ] == [("calls_per_turn", "share"), ("person_calls_per_turn", "count")]
        assert [(ratio["key"], ratio["format"]) for ratio in stored] == [
            ("calls_per_turn", None),
            ("person_calls_per_turn", "count"),
        ]

    def test_what_it_stores_that_no_longer_reads_is_listed_not_offered(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        """A row the catalogue leaves out still holds its key and its name, so
        that the screen shows it, and anyone may remove a person's."""
        session.add_all(
            [
                CustomRatio(
                    origin_code=Origin.PERSON,
                    key="person_per_crate",
                    name="Cost per crate",
                    numerator="cost.sum",
                    denominator="crates.count",
                    format_code=NumberFormat.USD,
                    saved_at=SAVED_AT,
                ),
                QuickFilter(
                    code="crates",
                    label="Crates",
                    condition="crate:1",
                    marks=False,
                    saved_at=datetime.now(UTC),
                ),
            ]
        )
        session.flush()

        body = _part(client, "stored")

        assert [(one["key"], one["offered"]) for one in body["custom_ratios"]] == [
            ("person_per_crate", False)
        ]
        assert body["quick_filters"][-1]["key"] == "crates"
        assert not body["quick_filters"][-1]["offered"]
        assert all(one["offered"] for one in body["quick_filters"][:-1])
        ratios = [ratio["key"] for ratio in _part(client, "measures")["ratios"]]
        assert "person_per_crate" not in ratios

    @pytest.mark.parametrize("query", [{}, {"part": "views"}, {"part": ""}])
    def test_no_part_or_one_it_has_not_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        assert client.get(CATALOGUE, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(CATALOGUE, query_string={"part": "time"}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.get(CATALOGUE, query_string={"part": "time"}).status_code == 401
        )
