"""The weeks' figures (`pilot_scenario.weeks`): the scenario of four quota
weeks loaded on two projects, read through the dashboard's series, its events
strip and a conversation's calls as the page reads them. They are what the
screen's specs over time rest on, so a change to the scenario or to the engine
that moves one shows here first."""

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

import pytest
from flask.testing import FlaskClient
from pilot_scenario import WEEKS
from sqlalchemy.orm import Session as DbSession

from app.models import Project, Transcript, User
from app.models.reference import UserKind
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer

ERRORS = {"api_error": 3, "api_retry": 1, "hook_error": 1, "max_tokens": 1}

OTHERS = {
    "cache_miss": 17,
    "past_ttl": 16,
    "burnt": 3,
    "compaction": 1,
    "denied": 1,
    "output_saved": 1,
}
"""The scenario's events by their kind, `burnt` the labeller's own."""


@pytest.fixture
def ben(session: DbSession) -> User:
    user = User(
        kind_code=UserKind.PERSON,
        subject="subject-ben",
        handle="ben",
        name="Ben Example",
        avatar_slot=2,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def projects(
    container: ServiceContainer, person: User, ben: User
) -> tuple[Project, Project]:
    made = container.test_data_service()
    recipes = made.project(InventedProjectCreateSchema(name="Recipes", members=["ada"]))
    bikes = made.project(InventedProjectCreateSchema(name="Bikes", members=["ada"]))
    return recipes, bikes


@pytest.fixture
def threads(
    container: ServiceContainer, projects: tuple[Project, Project]
) -> list[Transcript]:
    """The weeks loaded, the recipe box "Recipes" and the bike log "Bikes"."""
    recipes, bikes = projects
    return container.scenario_service().load(
        WEEKS, {"recipe-box": recipes.id, "bike-log": bikes.id}
    )


class Reads:
    """The dashboard's answers to a view of the two projects over all time."""

    def __init__(self, client: FlaskClient, projects: tuple[Project, Project]) -> None:
        self.client = client
        self.chip = "c=project:" + ",".join(str(project.id) for project in projects)

    def series(self, state: str) -> dict[str, Any]:
        return self.read(
            "/api/projects/ui/dashboard/series", f"t=all&{state}&{self.chip}"
        )

    def events(self, state: str) -> dict[str, Any]:
        return self.read(
            "/api/projects/ui/dashboard/series/events", f"t=all&{state}&{self.chip}"
        )

    def read(self, path: str, state: str) -> dict[str, Any]:
        response = self.client.get(path, query_string={"state": state})
        assert response.status_code == 200, response.get_json()
        answer: dict[str, Any] = response.get_json()
        return answer


@pytest.fixture
def reads(
    client: FlaskClient, projects: tuple[Project, Project], threads: list[Transcript]
) -> Reads:
    return Reads(client, projects)


class TestOverTime:
    def test_its_points_and_a_dot_for_each_of_its_204_turns_at_each_grain(
        self, reads: Reads
    ) -> None:
        calls = {
            "qweek": [102] * 4,
            "day": [20, 20, 20, 20, 22] * 4,
            "weekday": [80, 80, 88, 80, 80],
            "hod": [120, 160, 120, 8],
        }
        found = {
            grain: reads.series(f"p=time,{grain}&m=calls.count&m=cost.median.pturn")
            for grain in calls
        }

        assert {
            grain: [point["values"][0] for point in series["points"]]
            for grain, series in found.items()
        } == calls
        for series in found.values():
            dots = series["measures"][1]
            assert (dots["kind"], dots["total_dots"]) == ("items", 204)
            assert len(dots["dots"]) == 204
            # What is drawn past 200 dots in view.
            assert 0 < len(dots["outliers"]) < 50
        by_week = found["qweek"]["measures"][1]["dots"]
        assert Counter(dot["point"] for dot in by_week) == {0: 51, 1: 51, 2: 51, 3: 51}

    def test_a_marker_of_each_kind_a_launch_can_have_all_in_the_third_week(
        self, reads: Reads
    ) -> None:
        by_week = reads.series("p=time,qweek&m=cost.sum")
        by_day = reads.series("p=time,day&m=cost.sum")

        third = by_week["points"][2]
        start, end = (
            datetime.fromisoformat(third[moment]) for moment in ("starts_at", "ends_at")
        )
        for found in (by_week, by_day):
            assert Counter(marker["kind"] for marker in found["markers"]) == {
                "claude_code_version": 5,
                "plugin_pantry_version": 1,
                "model": 2,
            }
            assert all(
                start <= datetime.fromisoformat(marker["at"]) < end
                for marker in found["markers"]
            )

    def test_where_the_week_went_colors_the_overhead_by_source(
        self, reads: Reads
    ) -> None:
        found = reads.series("p=time,qweek&m=cost.sum&m=r:overhead&col=source")

        assert [value["key"] for value in found["color"]["values"]] == [
            "work",
            "chat",
            "pilot",
        ]
        assert len(found["points"]) == 4


class TestInOrder:
    def test_its_errands_and_its_turns_each_in_their_order(self, reads: Reads) -> None:
        errands = reads.series("by=errand&p=order&m=cost.sum")
        turns = reads.series("by=pturn&p=order&m=cost.sum")

        assert (errands["total_points"], turns["total_points"]) == (40, 204)
        assert [point["label"] for point in errands["points"][:3]] == [
            "Cook supper 1",
            "Tune the bike 1",
            "Cook supper 2",
        ]
        assert errands["off_axis"]["n"] == [168]


class TestItsEvents:
    def test_errors_and_others_in_several_buckets(self, reads: Reads) -> None:
        by_day = reads.events("p=time,day")
        by_week = reads.events("p=time,qweek")

        for found in (by_day, by_week):
            assert {
                kind["key"]: kind["total"]
                for kind in found["kinds"]
                if kind["is_error"]
            } == ERRORS
            assert {
                kind["key"]: kind["total"]
                for kind in found["kinds"]
                if not kind["is_error"]
            } == OTHERS
        assert [bucket["errors"] for bucket in by_week["buckets"]] == [1, 2, 2, 1]
        # Two days hold no event, and thirteen no error.
        assert len(by_day["buckets"]) == 18
        assert sum(bucket["errors"] > 0 for bucket in by_day["buckets"]) == 5


class TestItsChat:
    def test_its_conversations_waits_run_over_the_nights(
        self, client: FlaskClient, reads: Reads, threads: list[Transcript]
    ) -> None:
        found = reads.read(
            f"/api/projects/ui/dashboard/conversations/{threads[-1].id}/calls", "t=all"
        )

        waited = [figure["key"] for figure in found["figures"]].index("waited")
        waits = [call["values"][waited] for call in found["calls"]]
        assert len(waits) == 40
        assert waits[0] is None
        assert (
            sum(wait > timedelta(hours=12).total_seconds() for wait in waits[1:]) == 4
        )
        assert sum(300 <= wait < 3_600 for wait in waits[1:]) == 15


class TestPastTheLimits:
    """What a spec reads of a cut series and a cut conversation, once
    `PUT /api/projects/testing/dashboard-bounds` has set the limits low."""

    @pytest.fixture(autouse=True)
    def _low(self, client: FlaskClient) -> Any:
        low = {"points": 3, "dots": 5, "items": 2, "calls": 4, "batch": 3}
        assert (
            client.put("/api/projects/testing/dashboard-bounds", json=low).status_code
            == 200
        )
        yield
        assert (
            client.put("/api/projects/testing/dashboard-bounds", json={}).status_code
            == 200
        )

    def test_a_series_answers_its_latest_and_how_many_there_are(
        self, reads: Reads
    ) -> None:
        found = reads.series("p=time,day&m=cost.median.pturn")

        assert (len(found["points"]), found["total_points"]) == (3, 20)
        dots = found["measures"][0]
        assert (len(dots["dots"]), dots["total_dots"]) == (5, 204)

    def test_a_list_answers_its_earliest_items(self, reads: Reads) -> None:
        found = reads.read(
            "/api/projects/ui/dashboard/items",
            f"t=all&by=project&ig=errand&{reads.chip}",
        )

        assert [item["label"] for item in found["items"]] == [
            "Cook supper 1",
            "(No Errand)",
        ]
        assert found["total"] == 41

    @pytest.mark.usefixtures("readings_service")
    def test_a_conversation_stops_and_comes_in_batches(
        self, client: FlaskClient, reads: Reads, threads: list[Transcript]
    ) -> None:
        path = f"/api/projects/ui/dashboard/conversations/{threads[-1].id}"

        calls = reads.read(f"{path}/calls", "t=all")
        batch = reads.read(f"{path}/reading", "t=all")

        assert (len(calls["calls"]), calls["total"]) == (4, 40)
        assert (batch["held"], batch["total"], batch["stopped"]) == (4, 40, True)
        assert (batch["batches"], len(batch["calls"])) == ([0, 1], 3)
        # A message is its person's, in their own words alone.
        (said,) = [
            shown["block"]
            for shown in batch["calls"][1]["received"]
            if shown["block"]["kind"] == "user"
        ]
        assert (said["person"], said["text"]) == (
            {
                "handle": "ben",
                "name": "Ben Example",
                "initials": "BE",
                "avatar_slot": 2,
            },
            "Question 2: How far did we ride?",
        )
