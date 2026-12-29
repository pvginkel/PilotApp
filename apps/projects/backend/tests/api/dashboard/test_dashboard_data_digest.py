"""/api/projects/dashboard/things, things found by words, for a data tool (F150.18);
/api/projects/dashboard/digest, the digest of a thing, for a data tool (F150.19); and
a data tool's answer sent as the bytes its cap counted."""

import json
from datetime import timedelta

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app.dashboard.digest import GAP_MIN_MOST
from app.dashboard.search import NUMBER_MOST
from tests.api.dashboard.support import IN_WORDS, MASTER_DATA
from tests.support.dashboard import Record, labelled
from tests.support.transcripts import STARTED

THINGS = "/api/projects/dashboard/things"


class TestFindThings:
    def test_it_answers_the_things_found_with_their_calls(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        course = labelled(session, worked).course
        course.card = "P-230"
        session.flush()

        response = client.get(THINGS, query_string={"words": "p-230"})

        assert response.status_code == 200
        assert response.get_json() == {
            "words": "p-230",
            "as_of": None,
            "things": [
                {
                    "token": f"course:{course.id}",
                    "kind": "course",
                    "kind_name": "Course",
                    "name": "Soup",
                    "project": {
                        "token": f"project:{worked.project.id}",
                        "label": "Recipe box",
                    },
                    "state": "running",
                    "first_call": "2026-11-12T10:31:00+01:00",
                    "last_call": "2026-11-12T10:33:00+01:00",
                    "cost": 1.85,
                    "open": None,
                }
            ],
            "total": 1,
            "notes": [],
            "cut": [],
        }

    def test_a_kind_and_a_project_narrow_them(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        labels = labelled(session, worked)

        body = client.get(
            THINGS,
            query_string={
                "words": "dinner",
                "kind": "course",
                "project": f"draft-{worked.project.number}",
            },
        ).get_json()

        assert [one["token"] for one in body["things"]] == [
            f"course:{labels.course.id}"
        ]

    def test_past_its_budget_it_cuts_the_things_and_says_so(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        labelled(session, worked)

        body = client.get(
            THINGS, query_string={"words": "dinner", "budget": 600}
        ).get_json()

        assert len(body["things"]) == 1
        assert body["total"] == 2
        assert body["cut"] == ["things: the last 1 of 2, past the answer's 600 bytes"]
        assert len(json.dumps(body, separators=(",", ":")).encode()) <= 600

    def test_a_number_past_any_items_is_found_as_words_alone(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(THINGS, query_string={"words": str(NUMBER_MOST + 1)})

        assert response.status_code == 200
        assert response.get_json()["things"] == []

    @pytest.mark.parametrize(
        "query", [{"words": ""}, {"words": " "}, {"words": "soup", "kind": "cours"}]
    )
    def test_no_words_or_a_kind_no_thing_is_of_is_refused(
        self, client: FlaskClient, worked: Record, query: dict[str, str]
    ) -> None:
        response = client.get(THINGS, query_string=query)

        assert response.status_code == 400

    def test_a_project_none_is_at_is_not_found(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(
            THINGS, query_string={"words": "soup", "project": "spice-rack"}
        )

        assert response.status_code == 404

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert client.get(THINGS, query_string={"words": "soup"}).status_code == 403


DIGEST = "/api/projects/dashboard/digest"


class TestDigest:
    def test_it_answers_where_a_running_thing_stands_and_its_figures(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        course = labelled(session, worked).course

        response = client.get(DIGEST, query_string={"thing": f"course:{course.id}"})

        assert response.status_code == 200
        body = response.get_json()
        assert {key: body[key] for key in ("thing", "kind", "kind_name", "name")} == {
            "thing": f"course:{course.id}",
            "kind": "course",
            "kind_name": "Course",
            "name": "Soup",
        }
        assert body["project"] == {
            "token": f"project:{worked.project.id}",
            "label": "Recipe box",
        }
        now = body["now"]
        assert {key: now[key] for key in now if key != "address"} == {
            "state": "running",
            "since": None,
            "held": None,
            "asks": [],
            "runs": [],
            "last_call": "2026-11-12T10:33:00+01:00",
            "ended_at": None,
            "outcome": None,
        }
        assert now["address"].endswith(f"&f=course:{course.id}")
        figures = body["figures"]
        assert figures["partial"] is True
        assert figures["figures"][0] == {
            "key": "cost.sum",
            "name": "Cost (sum)",
            "unit": "US dollars",
            "definition": (
                "A Call's tokens of each kind at the Price in force when it ran, "
                "in US dollars; an estimate's is its Turn's own reported cost. "
                "Sum over the calls: the items' figures added up."
            ),
            "value": 1.85,
            "project": None,
            "every": None,
        }
        assert figures["address"].startswith("#dash/t=all&by=course&m=cost.sum&")
        assert body["cut"] == []

    def test_an_ended_thing_says_when_and_how_and_the_sections_choose(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        course = labelled(session, worked).course
        course.ended_at = STARTED + timedelta(minutes=8)
        session.flush()

        body = client.get(
            DIGEST, query_string={"thing": f"course:{course.id}", "sections": "now"}
        ).get_json()

        assert body["figures"] is None
        assert (
            body["now"]["state"],
            body["now"]["ended_at"],
            body["now"]["outcome"],
        ) == ("ended", "2026-11-12T10:38:00+01:00", "Served")

    def test_it_answers_the_timeline_and_the_problems(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        course = labelled(session, worked).course

        body = client.get(
            DIGEST,
            query_string={
                "thing": f"course:{course.id}",
                "sections": ["timeline", "problems"],
                "gap_min": 1,
            },
        ).get_json()

        assert (body["now"], body["figures"]) == (None, None)
        timeline = body["timeline"]
        assert timeline["parts"] == [
            {
                "token": None,
                "name": "(No Dish)",
                "start": "2026-11-12T10:31:00+01:00",
                "end": "2026-11-12T10:33:00+01:00",
                "active": 120,
                "cost": 1.85,
                "round": None,
                "outcome": None,
            }
        ]
        assert timeline["gap_min"] == 1
        assert timeline["gaps"] == [
            {
                "start": "2026-11-12T10:31:00+01:00",
                "end": "2026-11-12T10:32:00+01:00",
                "seconds": 60,
                "cause": "unknown",
                "detail": None,
                "before": "(No Dish)",
            }
        ]
        assert "&p=lanes&" in timeline["address"]
        problems = body["problems"]
        assert (problems["none"], problems["over"], problems["more"]) == (
            False,
            None,
            0,
        )
        assert problems["troubles"][1] == {
            "key": "misses",
            "name": "Cache misses",
            "definition": "The Calls that wrote again what their predecessor left cached.",
            "count": 1,
            "median": None,
            "amount": 1,
            "amount_median": None,
            "by": [{"label": "compaction", "count": 1, "amount": 1}],
        }
        assert problems["outliers"] == []
        assert "&by=event_kind&" in problems["address"]

    def test_past_its_budget_it_cuts_and_says_so(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        course = labelled(session, worked).course

        body = client.get(
            DIGEST,
            query_string={
                "thing": f"course:{course.id}",
                "sections": ["now", "figures"],
                "budget": 2000,
            },
        ).get_json()

        assert body["cut"][0].startswith("figures: the last ")
        assert body["cut"][0].endswith(", past the answer's 2000 bytes")
        assert len(json.dumps(body, separators=(",", ":")).encode()) <= 2000

    @pytest.mark.parametrize("asked", [{"sections": "trouble"}, {"gap_min": 0}])
    def test_a_section_there_is_not_or_no_gap_is_refused_for_a_thing_there_is(
        self,
        client: FlaskClient,
        session: DbSession,
        worked: Record,
        asked: dict[str, object],
    ) -> None:
        course = labelled(session, worked).course

        response = client.get(
            DIGEST, query_string={"thing": f"course:{course.id}", **asked}
        )

        assert response.status_code == 400

    def test_a_gap_past_what_a_duration_holds_is_refused(
        self, client: FlaskClient, session: DbSession, worked: Record
    ) -> None:
        course = labelled(session, worked).course
        asked = {"thing": f"course:{course.id}", "sections": "timeline"}

        longest = client.get(DIGEST, query_string={**asked, "gap_min": GAP_MIN_MOST})
        past = client.get(DIGEST, query_string={**asked, "gap_min": GAP_MIN_MOST + 1})

        assert longest.status_code == 200
        assert longest.get_json()["timeline"]["gaps"] == []
        assert past.status_code == 400

    def test_a_thing_no_thing_is_is_refused_whole(
        self, client: FlaskClient, worked: Record
    ) -> None:
        response = client.get(DIGEST, query_string={"thing": "slice:042"})

        assert response.status_code == 400
        body = response.get_json()
        assert body["code"] == "STATE_REFUSED"
        assert body["error"].splitlines() == [
            "Cannot read the work because its thing has 1 fault.",
            '- thing=slice:042: "slice" is no focus. A focus is project or psession.',
            "A thing reads <dimension>:<key>, its part one a view opens on, as "
            "find_work hands it back, as in psession:<id>.",
        ]

    @pytest.mark.parametrize(
        "query",
        [
            {},
            {"thing": ""},
            {"thing": "project:1", "sections": "trouble"},
            {"thing": "project:1", "gap_min": 0},
        ],
    )
    def test_no_thing_or_a_section_there_is_not_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        assert client.get(DIGEST, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "someone", "roles": []},
        )

        assert (
            client.get(DIGEST, query_string={"thing": "project:1"}).status_code == 403
        )


@pytest.mark.parametrize(
    ("path", "query"),
    [
        (THINGS, {"words": "Küche"}),
        (DIGEST, {"thing": "project:{project}"}),
        (IN_WORDS, {"state": "t=all&by=project"}),
        (MASTER_DATA, {"part": "values", "dimension": "project"}),
    ],
    ids=["find_work", "read_work", "read_view", "describe_data"],
)
def test_a_data_tools_answer_is_sent_as_the_bytes_its_cap_counted(
    client: FlaskClient,
    session: DbSession,
    worked: Record,
    path: str,
    query: dict[str, str],
) -> None:
    worked.project.name = "Küche · Rezepte → 菜谱"
    session.flush()
    query = {
        name: value.format(project=worked.project.id) for name, value in query.items()
    }
    whole = client.get(path, query_string=query).get_json()
    budget = len(json.dumps(whole, ensure_ascii=False, separators=(",", ":")).encode())

    response = client.get(path, query_string=query | {"budget": str(budget)})

    assert response.get_json()["cut"] == []
    assert len(response.get_data()) <= budget
