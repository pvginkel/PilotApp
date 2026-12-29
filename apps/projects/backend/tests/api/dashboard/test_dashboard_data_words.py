"""/api/projects/dashboard/words, what a view shows told in words for a data tool
(F150.17, F150.20); /api/projects/dashboard/master-data, the master data a view's
state is written from, a part at a call, for a data tool (F150.21)."""

import json

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.bounds import Bounds
from app.services.container import ServiceContainer
from tests.api.dashboard.support import DAY, HOUR, IN_WORDS, MASTER_DATA, SETUP_ROOM
from tests.support.dashboard import Record, held
from tests.support.transcripts import OPUS, STARTED


class TestGetViewInWords:
    def test_it_tells_the_rows_in_words(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        worked.chat.ended_at = worked.work.ended_at = STARTED + DAY
        session.add(models.Walk(ended_at=STARTED + HOUR))
        session.flush()

        response = client.get(
            IN_WORDS,
            query_string={
                "state": "t=c,2026-11-12,2026-11-13&by=psession&col=model",
                "rows": "1",
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body == {
            "address": "#dash/t=c,2026-11-12,2026-11-13&by=psession&m=cost.sum&col=model",
            "as_of": "2026-11-12T11:30:00+01:00",
            "shown": (
                "Cost (sum) by Pilot session, in rows, from 2026-11-12 to "
                "2026-11-13, colored by Model"
            ),
            "presentation": "rows",
            "scope": [],
            "window": [
                {
                    "start": "2026-11-12T00:00:00+01:00",
                    "end": "2026-11-14T00:00:00+01:00",
                }
            ],
            "by": {"key": "psession", "label": "Pilot session", "group": "part"},
            "order": "By Cost (sum), the largest first",
            "measures": [
                {
                    "key": "cost.sum",
                    "name": "Cost (sum)",
                    "unit": "US dollars",
                    "definition": (
                        "A Call's tokens of each kind at the Price in force when "
                        "it ran, in US dollars; an estimate's is its Turn's own "
                        "reported cost. Sum over the calls: the items' figures "
                        "added up."
                    ),
                    "total": 2.65,
                    "baseline": {
                        "median": 1.3,
                        "first": 1.025,
                        "third": 1.575,
                        "count": 2,
                        "over": "2 ended Pilot sessions",
                    },
                    "refused": None,
                    "stand_in": None,
                    "band": None,
                }
            ],
            "rows": [
                {
                    "token": f"psession:{worked.work.id}",
                    "label": "Work",
                    "at": None,
                    "rank": 1,
                    "focus": False,
                    "marked": False,
                    "values": [1.85],
                    "times": [1.42],
                    "drill": (
                        "#dash/t=c,2026-11-12,2026-11-13&by=pturn&m=cost.sum"
                        f"&dr=psession:{worked.work.id}@psession&col=model"
                    ),
                    "open": None,
                    "conversation": None,
                    "starts_at": None,
                    "ends_at": None,
                }
            ],
            "total_rows": 3,
            "color": {
                "key": "model",
                "label": "Model",
                "measure": "cost.sum",
                "values": [
                    {"token": f"model:{OPUS}", "label": OPUS, "total": 1.9},
                    {
                        "token": "model:~",
                        "label": "(Estimate: no model)",
                        "total": 0.75,
                    },
                ],
                "more": 0,
            },
            "markers": None,
            "notes": [
                "m=cost.sum: its median is over 2 ended Pilot sessions, fewer than "
                "5 peers."
            ],
            "cut": [],
        }

    def test_a_calls_row_names_its_conversation_and_no_text_of_it(
        self, client: FlaskClient, worked: Record
    ) -> None:
        call = worked.calls[0]

        body = client.get(
            IN_WORDS,
            query_string=[
                ("state", "t=all&by=call"),
                ("rows", "0"),
                ("things", f"call:{call.id}"),
            ],
        ).get_json()

        (row,) = body["rows"]
        assert (row["conversation"], row["drill"]) == (
            {"token": f"conversation:{worked.thread.id}", "label": "Work"},
            f"#dash/t=all&by=call&m=cost.sum&col=none&d=items&sel={call.id}"
            f"&it=conversation,{worked.thread.id}&call={call.id}",
        )

    def test_past_its_budget_it_cuts_and_says_what_it_cut(
        self, client: FlaskClient, worked: Record
    ) -> None:
        whole = client.get(
            IN_WORDS, query_string={"state": "t=all&by=call", "rows": "6"}
        ).get_json()
        budget = len(json.dumps(whole, separators=(",", ":")).encode()) - 1

        body = client.get(
            IN_WORDS,
            query_string={"state": "t=all&by=call", "rows": "6", "budget": budget},
        ).get_json()

        assert len(json.dumps(body, separators=(",", ":")).encode()) <= budget
        assert body["rows"] == whole["rows"][:5]
        assert body["cut"] == [
            f"rows: the leading rows from rank 6 on, 1 of them, past the answer's "
            f"{budget} bytes"
        ]

    def test_a_view_whose_own_parts_pass_its_budget_is_refused(
        self, client: FlaskClient, worked: Record
    ) -> None:
        asked = {"state": "t=all&by=call&m=cost.sum&m=calls.count", "rows": "0"}
        whole = client.get(IN_WORDS, query_string=asked).get_json()
        assert (whole["rows"], whole["color"], whole["markers"]) == ([], None, None)
        size = len(json.dumps(whole, separators=(",", ":")).encode())

        response = client.get(IN_WORDS, query_string=asked | {"budget": size - 1})

        assert response.status_code == 400
        body = response.get_json()
        assert body["code"] == "STATE_REFUSED"
        assert body["error"].splitlines()[1] == (
            "- m=cost.sum&m=calls.count: the view's own parts, its address, its "
            "line, its scope, its measures with their definitions and its notes, "
            f"take {size} bytes, and no answer cuts them: with every row, value of "
            f"the color and marker cut, the answer takes {size}, past its "
            f"{size - 1}. Fewer measures fit."
        )

    def test_a_series_is_told_by_its_points_with_its_band_and_markers(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(
            IN_WORDS, query_string={"state": "t=all&p=time,day", "rows": "1"}
        ).get_json()

        assert (body["presentation"], body["markers"], body["total_rows"]) == (
            "time",
            [],
            2,
        )
        (row,) = body["rows"]
        assert (row["token"], row["starts_at"], row["ends_at"], row["drill"]) == (
            "day:2026-11-12",
            "2026-11-12T00:00:00+01:00",
            "2026-11-13T00:00:00+01:00",
            "#dash/t=c,2026-11-12,2026-11-12&by=project&p=time,hod&m=cost.sum&col=none",
        )
        assert body["measures"][0]["band"] is None

    def test_a_budget_past_sixteen_kilobytes_is_refused(
        self, client: FlaskClient
    ) -> None:
        response = client.get(IN_WORDS, query_string={"state": "", "budget": "16385"})

        assert response.status_code == 400

    def test_the_things_asked_for_whatever_their_rank(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(
            IN_WORDS,
            query_string=[
                ("state", "t=all&by=psession"),
                ("rows", "0"),
                ("things", "psession:~"),
                ("things", f"psession:{worked.chat.id}"),
            ],
        ).get_json()

        assert [(row["token"], row["rank"]) for row in body["rows"]] == [
            (f"psession:{worked.chat.id}", 2),
            ("psession:~", 3),
        ]

    def test_one_thing_asked_for_is_a_list_of_one(
        self, client: FlaskClient, worked: Record
    ) -> None:
        body = client.get(
            IN_WORDS,
            query_string={
                "state": "t=all&by=psession",
                "rows": "0",
                "things": "psession:7",
            },
        ).get_json()

        assert (body["rows"], body["notes"]) == (
            [],
            [
                "things=psession:7: no row of the view holds it.",
                "m=cost.sum: no peer has a value, so the view draws no median.",
            ],
        )

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(IN_WORDS, query_string={"state": "by=phases"})

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"

    def test_fewer_than_no_rows_is_refused(self, client: FlaskClient) -> None:
        response = client.get(IN_WORDS, query_string={"state": "", "rows": "-1"})

        assert response.status_code == 400

    def test_no_state_is_refused(self, client: FlaskClient) -> None:
        assert client.get(IN_WORDS).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(IN_WORDS, query_string={"state": ""}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(IN_WORDS, query_string={"state": ""}).status_code == 401


class TestGetMasterData:
    def test_a_part_carries_its_own_fields_and_the_others_null(
        self, client: FlaskClient
    ) -> None:
        fields = {
            "dimensions": {"dimensions", "markers"},
            "measures": {"figures", "aggregates", "grains", "ratios"},
            "time": {"ranges", "quota_weeks", "zone"},
            "views": {"saved_views", "quick_filters"},
        }
        every = {"part", "as_of", "notes", "cut", "dimension", "address", "values"}

        for part, own in fields.items():
            response = client.get(MASTER_DATA, query_string={"part": part})

            assert response.status_code == 200
            body = response.get_json()
            assert body["part"] == part
            assert {key for key, value in body.items() if value is not None} == own | {
                "part",
                "notes",
                "cut",
            }
            assert set(body) == every | {"total"}.union(*fields.values())

    def test_the_dimensions_each_defined(self, client: FlaskClient) -> None:
        body = client.get(
            MASTER_DATA, query_string={"part": "dimensions", "keys": "project"}
        ).get_json()

        assert body["dimensions"] == [
            {
                "key": "project",
                "label": "Project",
                "group": "part",
                "definition": (
                    "The project a Session of Pilot's worked, or the adopted one a "
                    "thread is of"
                ),
                "focus": True,
                "closed": False,
                "base": None,
                "unit": None,
            }
        ]
        assert body["markers"] == []

    def test_the_measures_a_figure_with_what_it_takes(
        self, client: FlaskClient
    ) -> None:
        body = client.get(
            MASTER_DATA,
            query_string=[("part", "measures"), ("keys", "cost"), ("keys", "cots")],
        ).get_json()

        (cost,) = body["figures"]
        assert (cost["unit"], cost["of"], cost["aggregates"][:2]) == (
            "US dollars",
            "calls",
            ["sum", "median"],
        )
        assert body["notes"] == [
            "keys=cots: no figure, aggregate, grain or ratio has that key. Did you "
            'mean "cost"?'
        ]

    def test_the_values_in_a_states_scope(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            MASTER_DATA,
            query_string={
                "part": "values",
                "dimension": "project",
                "state": "t=c,2026-11-12,2026-11-13",
                "words": "recipe",
            },
        )

        assert response.status_code == 200
        body = response.get_json()
        assert body["address"] == (
            "#dash/t=c,2026-11-12,2026-11-13&by=project&m=cost.sum&col=none"
        )
        assert body["dimension"] == {
            "key": "project",
            "label": "Project",
            "group": "part",
        }
        assert body["values"] == [
            {
                "token": f"project:{worked.project.id}",
                "label": "Recipe box",
                "count": 5,
                "cost": 2.6,
                "definition": None,
            }
        ]
        assert body["total"] == 1

    def test_the_time_its_weeks_with_their_offset(self, client: FlaskClient) -> None:
        body = client.get(MASTER_DATA, query_string={"part": "time"}).get_json()

        assert body["zone"] == "Europe/Amsterdam"
        assert body["ranges"][-1]["key"] == "all"
        week = body["quota_weeks"][0]
        assert week["running"]
        assert week["key"].endswith("Z")
        assert week["starts_at"][-6:] in ("+01:00", "+02:00")

    def test_the_views_each_with_its_address(self, client: FlaskClient) -> None:
        body = client.get(
            MASTER_DATA, query_string={"part": "views", "keys": "outliers"}
        ).get_json()

        assert body["saved_views"] == []
        assert body["quick_filters"] == [
            {
                "key": "outliers",
                "label": "Outlier rows",
                "note": "The By's rows whose first measure is an outlier among them",
                "condition": "@outliers",
                "marks": False,
                "amount": None,
                "address": "#dash/t=qw&by=project&m=cost.sum&b=outliers&col=none",
            }
        ]

    def test_past_its_budget_it_cuts_and_says_what_it_cut(
        self, client: FlaskClient
    ) -> None:
        whole = client.get(MASTER_DATA, query_string={"part": "dimensions"}).get_json()
        budget = len(json.dumps(whole, separators=(",", ":")).encode()) - 1

        body = client.get(
            MASTER_DATA, query_string={"part": "dimensions", "budget": budget}
        ).get_json()

        assert len(json.dumps(body, separators=(",", ":")).encode()) <= budget
        assert body["markers"] == []
        assert body["dimensions"] == whole["dimensions"]
        assert body["cut"] == [
            f"markers: the last 1 of 1, past the answer's {budget} bytes"
        ]

    @pytest.mark.parametrize(
        "query",
        [{}, {"part": "stored"}, {"part": "time", "budget": "16385"}],
    )
    def test_no_part_one_there_is_not_or_a_budget_past_16_kb_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        assert client.get(MASTER_DATA, query_string=query).status_code == 400

    @pytest.mark.parametrize(
        "query",
        [
            {"part": "values"},
            {"part": "values", "dimension": "projct"},
            {"part": "time", "words": "week"},
        ],
    )
    def test_the_values_with_no_dimension_or_another_part_narrowed_so_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        response = client.get(MASTER_DATA, query_string=query)

        assert response.status_code == 400
        assert response.get_json()["code"] == "VALIDATION_FAILED"

    def test_a_state_with_faults_is_refused_with_its_text(
        self, client: FlaskClient
    ) -> None:
        response = client.get(
            MASTER_DATA,
            query_string={"part": "values", "dimension": "model", "state": "by=phases"},
        )

        assert response.status_code == 400
        assert response.get_json()["code"] == "STATE_REFUSED"
        assert 'describe_data("dimensions") lists them' in response.get_json()["error"]

    def test_a_read_past_the_engines_bounds_is_refused_with_why(
        self, client: FlaskClient, container: ServiceContainer, session: DbSession
    ) -> None:
        bounds = Bounds(timeout_seconds=SETUP_ROOM, at_once=2, pool=5)

        with (
            container.dashboard_bounds.override(providers.Object(bounds)),
            held(bounds, session),
        ):
            response = client.get(
                MASTER_DATA, query_string={"part": "values", "dimension": "project"}
            )

        assert response.status_code == 409
        assert response.get_json()["code"] == "QUERY_BUSY"

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(MASTER_DATA, query_string={"part": "time"}).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert (
            oidc_client.get(MASTER_DATA, query_string={"part": "time"}).status_code
            == 401
        )
