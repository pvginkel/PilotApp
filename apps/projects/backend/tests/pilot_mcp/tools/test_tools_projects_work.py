"""`pilot-projects`' tools (F150.16 to F150.23), each one REST call to a route
under `/api/`, behind the sign-in gate, under the service user's token and never
the caller's bearer (F150.13); its data tools on the invented scenario, their
answers, baselines and addresses and their refusals' texts pinned (F122.6). Here
`load_workflow_views`, `find_work` and `read_work`."""

import json
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.config import Settings
from app.models import Environment, Item, Turn
from app.models.reference import Origin
from app.services.container import ServiceContainer
from tests.pilot_mcp.tools.support import (
    AS_OF,
    SECTIONS,
    Supper,
    _ask,
    _ask_each,
    _near,
    _passed_on,
    _query,
    _refusal,
    _token,
)
from tests.support.estimates import listed, timed
from tests.support.pilot_mcp import (
    API_URL,
    ApiRoutes,
    TokenEndpoint,
    error_text,
    running_session,
)
from tests.support.workflow_views import arguments as workflow_file

pytestmark = pytest.mark.usefixtures("store")


def _with_ratio(**ratio: Any) -> dict[str, Any]:
    """The invented file, its first ratio with `ratio`'s fields."""
    written = workflow_file()
    written["ratios"][0] |= ratio
    return written


@pytest.mark.anyio
class TestLoadWorkflowViews:
    """`load_workflow_views` (F155.3): the workflow's file loaded by the
    command that reads it, called as the service user through the sign-in
    gate, on an invented file that names nothing of a workflow."""

    async def test_the_file_is_loaded_by_one_put_to_its_route_under_the_minted_token(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
        session: DbSession,
    ) -> None:
        result = await _ask(projects_app, "load_workflow_views", workflow_file())

        assert not result.isError, result
        [(request, answer)] = gated_routes.calls
        [minted] = token_endpoint.minted
        assert (request.method, str(request.url), answer.status_code) == (
            "PUT",
            f"{API_URL}/api/projects/dashboard/workflow",
            200,
        )
        assert json.loads(request.content) == workflow_file()
        assert request.headers["authorization"] == f"Bearer {minted}"
        assert result.structuredContent == {
            "views": {"added": 3, "changed": 0, "removed": 0},
            "ratios": {"added": 2, "changed": 0, "removed": 0},
            "notes": [],
        }
        assert session.scalars(
            select(models.SavedView.key)
            .where(models.SavedView.origin_code == Origin.WORKFLOW)
            .order_by(models.SavedView.key)
        ).all() == ["errands", "legs", "rides"]
        assert session.scalars(
            select(models.CustomRatio.key).order_by(models.CustomRatio.key)
        ).all() == ["per_ride", "per_serving"]

    async def test_a_load_with_a_fault_is_the_routes_refusal_its_reason_whole(
        self, projects_app: Starlette, gated_routes: ApiRoutes, session: DbSession
    ) -> None:
        result = await _ask(
            projects_app, "load_workflow_views", _with_ratio(numerator="cots.sum")
        )

        assert error_text(result) == (
            "Error executing tool load_workflow_views: Cannot load the views and"
            " ratios because their entries have 1 fault.\n"
            '- ratio "per_serving", m=cots.sum: "cots" is no figure. Did you mean'
            ' "cost"? describe_data("measures") lists the figures.\n'
            "A measure reads m=<figure>.<aggregate>[.<grain>][(<filter>;…)],"
            " m=r:<ratio> or m=r:<name>:<measure>/<measure>, as in"
            " m=cost.median.conversation or m=cost.sum(miss=1)."
        )
        [(_, answer)] = gated_routes.calls
        assert answer.status_code == 400
        assert session.scalars(select(models.CustomRatio)).all() == []

    @pytest.mark.parametrize(
        "arguments",
        [
            {"views": []},
            _with_ratio(key="per-serving"),
            _with_ratio(name="Cost per\nserving"),
            _with_ratio(note=" "),
            _with_ratio(colour="red"),
            {"views": [], "ratios": [workflow_file()["ratios"][0]] * 201},
        ],
        ids=[
            "no-ratios",
            "a-key-with-a-hyphen",
            "a-name-of-two-lines",
            "a-blank-note",
            "a-field-it-takes-no",
            "201-ratios",
        ],
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "load_workflow_views", arguments)

        assert result.isError
        assert gated_routes.calls == []
        assert token_endpoint.forms == []


@pytest.mark.anyio
class TestFindWork:
    """`find_work` (F150.18), on the invented scenario: things found by their
    name, their card or their number, of every project."""

    async def test_a_thing_is_found_by_its_name_through_one_call_to_its_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
        supper: Supper,
    ) -> None:
        result = await _ask(projects_app, "find_work", {"words": "Halve the stew"})

        assert not result.isError, result
        assert result.structuredContent == {
            "words": "Halve the stew",
            "as_of": AS_OF,
            "things": [
                {
                    "token": _token("leg", supper.stew.id),
                    "kind": "leg",
                    "kind_name": "Leg",
                    "name": "Halve the stew",
                    "project": {
                        "token": _token("project", supper.recipes.id),
                        "label": "Recipe box",
                    },
                    "state": "ended",
                    "first_call": "2026-11-12T12:14:07+01:00",
                    "last_call": "2026-11-12T12:17:29+01:00",
                    "cost": 0.6503,
                    "open": None,
                }
            ],
            "total": 1,
            "notes": [],
            "cut": [],
        }
        assert _query(gated_routes) == (
            "/api/projects/dashboard/things",
            [("words", "Halve the stew")],
        )
        _passed_on(gated_routes, result)
        [(request, _)] = gated_routes.calls
        [minted] = token_endpoint.minted
        assert request.headers["authorization"] == f"Bearer {minted}"

    async def test_a_kind_and_a_project_narrow_the_search(
        self, projects_app: Starlette, gated_routes: ApiRoutes, supper: Supper
    ) -> None:
        result = await _ask(
            projects_app,
            "find_work",
            {"words": "Work", "kind": "psession", "project": supper.recipes.slug},
        )

        assert not result.isError, result
        assert sorted(
            (thing["token"], thing["project"]["label"])
            for thing in result.structuredContent["things"]
        ) == sorted(
            [
                (_token("psession", supper.again.id), "Recipe box"),
                (_token("psession", supper.halving.id), "Recipe box"),
            ]
        )
        assert _query(gated_routes) == (
            "/api/projects/dashboard/things",
            [("words", "Work"), ("kind", "psession"), ("project", supper.recipes.slug)],
        )
        _passed_on(gated_routes, result)

    async def test_a_link_narrows_the_search_to_the_project_of_its_folder(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        test_settings: Settings,
        supper: Supper,
    ) -> None:
        """F185.5: a link's draft folder naming its project after Create too,
        its path read for nothing."""
        link = f"{test_settings.baseurl}/projects/draft-{supper.recipes.number}/items/1"
        asked = {"words": "Work", "kind": "psession"}

        by_link, by_slug = await _ask_each(
            projects_app,
            "find_work",
            asked | {"project": link},
            asked | {"project": supper.recipes.slug},
        )

        assert not by_link.isError, by_link
        assert by_link.structuredContent == by_slug.structuredContent
        assert {
            thing["project"]["label"] for thing in by_link.structuredContent["things"]
        } == {"Recipe box"}
        assert [
            list(request.url.params.multi_items()) for request, _ in gated_routes.calls
        ] == [
            [("words", "Work"), ("kind", "psession"), ("project", link)],
            [("words", "Work"), ("kind", "psession"), ("project", supper.recipes.slug)],
        ]

    @pytest.mark.parametrize(
        ("arguments", "refusal"),
        [
            (
                {"words": " "},
                "Cannot find work because no words are given: a name, a card or"
                ' a number, as in find_work("Scale the recipes").',
            ),
            (
                {"words": "stew", "kind": "erand"},
                'Cannot find work of the kind "erand" because no thing is of that'
                ' kind. Did you mean "errand"? The kinds are "project",'
                ' "psession", "errand" and "leg"; describe_data("dimensions")'
                " defines each, its focus true.",
            ),
            (
                {"words": "stew", "project": "nowhere"},
                "Project nowhere was not found",
            ),
        ],
        ids=["blank-words", "a-kind-no-thing-is-of", "a-project-nothing-names"],
    )
    async def test_a_refusal_is_its_routes_reason_whole(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        supper: Supper,
        arguments: dict[str, Any],
        refusal: str,
    ) -> None:
        result = await _ask(projects_app, "find_work", arguments)

        assert error_text(result) == f"Error executing tool find_work: {refusal}"
        assert error_text(result) == _refusal(gated_routes, "find_work")

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"words": ""},
            {"words": "stew", "kind": ""},
            {"words": "stew", "project": ""},
        ],
        ids=["no-words", "empty-words", "an-empty-kind", "an-empty-project"],
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "find_work", arguments)

        assert result.isError
        assert gated_routes.calls == []
        assert token_endpoint.forms == []


def _its_turn(session: DbSession, run: models.Session) -> str:
    return _token(
        "pturn", session.scalars(select(Turn.id).where(Turn.session_id == run.id)).one()
    )


@pytest.mark.anyio
class TestReadWork:
    """`read_work` (F150.19, F150.23), on the invented scenario: the digest of
    a thing of any kind, its figures against its project's peers and every
    project's, each section ending on its address."""

    async def test_the_digest_is_read_through_one_call_to_its_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        session: DbSession,
        supper: Supper,
    ) -> None:
        thing = _token("psession", supper.halving.id)
        entry = (
            f"&dr=project:{supper.recipes.id}@project&dr={thing}@psession"
            f"&col=none&f={thing}"
        )
        week = "#dash/t=wk,2026-11-12T10%3A00%3A00Z"

        result = await _ask(projects_app, "read_work", {"thing": thing})

        assert not result.isError, result
        digest = result.structuredContent
        assert {key: digest[key] for key in digest if key not in SECTIONS} == {
            "thing": thing,
            "kind": "psession",
            "kind_name": "Pilot session",
            "name": "Work",
            "project": {
                "token": _token("project", supper.recipes.id),
                "label": "Recipe box",
            },
            "as_of": AS_OF,
            "cut": [],
        }
        assert digest["now"] == {
            "state": "ended",
            "since": "2026-11-12T12:17:32+01:00",
            "held": None,
            "asks": [],
            "runs": [],
            "last_call": "2026-11-12T12:17:29+01:00",
            "ended_at": "2026-11-12T12:17:32+01:00",
            "outcome": "ended",
            "address": f"{week}&by=pturn&m=cost.sum&m=misses.sum{entry}",
        }
        figures = digest["figures"]
        assert figures["partial"] is False
        assert figures["figures"][0] == {
            "key": "cost.sum",
            "name": "Cost (sum)",
            "unit": "US dollars",
            "definition": (
                "A Call's tokens of each kind at the Price in force when it ran,"
                " in US dollars; an estimate's is its Turn's own reported cost."
                " Sum over the calls: the items' figures added up."
            ),
            "value": 0.6503,
            "project": {
                "baseline": {
                    "median": 0.6503,
                    "first": 0.6503,
                    "third": 0.6503,
                    "count": 1,
                    "over": "1 ended Pilot session",
                },
                "times": 1.0,
                "rank": 1,
                "of": 2,
            },
            "every": {
                "baseline": {
                    "median": 0.6503,
                    "first": 0.6503,
                    "third": 0.6503,
                    "count": 2,
                    "over": "2 ended Pilot sessions",
                },
                "times": 1.0,
                "rank": 1,
                "of": 3,
            },
        }
        assert [figure["key"] for figure in figures["figures"]] == [
            "cost.sum",
            "calls.count",
            "elapsed",
            "held",
            "waited_on_person",
            "active",
            "miss_cost.sum",
            "r:rework_share",
            "ctx.max",
            "calls.count.pturn",
            "cost.mean.pturn",
        ]
        assert figures["address"] == (
            "#dash/t=all&by=psession&m=cost.sum&m=calls.count&m=miss_cost.sum"
            "&m=r:rework_share&m=ctx.max&m=calls.count.pturn&m=cost.mean.pturn"
            f"&col=none&f={thing}"
        )
        assert digest["timeline"] == {
            "parts": [
                {
                    "token": _its_turn(session, supper.halving),
                    "name": "Turn 1 · brief",
                    "start": "2026-11-12T12:14:07+01:00",
                    "end": "2026-11-12T12:17:29+01:00",
                    "active": 202.0,
                    "cost": 0.6503,
                    "round": None,
                    "outcome": None,
                }
            ],
            "gap_min": 30,
            "gaps": [],
            "address": f"{week}&by=pturn&p=lanes&m=cost.sum&m=misses.sum{entry}",
        }
        problems = digest["problems"]
        assert {key: problems[key] for key in problems if key != "troubles"} == {
            "none": True,
            "over": "2 ended Pilot sessions",
            "outliers": [],
            "more": 0,
            "address": (
                f"{week}&by=event_kind&m=events.count&m=error_events.sum{entry}"
            ),
        }
        assert [
            (trouble["key"], trouble["count"], trouble["median"])
            for trouble in problems["troubles"]
        ] == [
            ("error_events", 3.0, 3.0),
            ("failed_turns", 0.0, 0.0),
            ("misses", 1.0, 1.0),
            ("past_ttl", 0.0, 0.0),
            ("compactions", 1.0, 1.0),
            ("rewinds", 0.0, 0.0),
            ("flaky_test_runs", 0.0, 0.0),
        ]
        assert _query(gated_routes) == (
            "/api/projects/dashboard/digest",
            [("thing", thing), ("gap_min", "30")],
        )
        _passed_on(gated_routes, result)

    async def test_its_sections_and_its_shortest_gap_are_passed_on(
        self, projects_app: Starlette, gated_routes: ApiRoutes, supper: Supper
    ) -> None:
        thing = _token("errand", supper.errand.id)

        result = await _ask(
            projects_app,
            "read_work",
            {"thing": thing, "sections": ["now", "figures"], "gap_min": 5},
        )

        assert not result.isError, result
        digest = result.structuredContent
        assert (digest["timeline"], digest["problems"]) == (None, None)
        assert (digest["now"]["state"], digest["figures"]["partial"]) == (
            "running",
            True,
        )
        assert digest["figures"]["figures"][0]["value"] == 0.6503
        assert (
            digest["figures"]["figures"][0]["project"],
            digest["figures"]["figures"][0]["every"],
        ) == (None, None)
        assert _query(gated_routes) == (
            "/api/projects/dashboard/digest",
            [
                ("thing", thing),
                ("gap_min", "5"),
                ("sections", "now"),
                ("sections", "figures"),
            ],
        )
        _passed_on(gated_routes, result)

    async def test_a_running_work_item_has_its_steps_and_its_eta_as_the_app_shows_it(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        supper: Supper,
    ) -> None:
        """F150.23: longer than usual where the app shows it so, with the
        running step's kind; no tool estimates."""
        run = running_session(session, container, supper.recipes, environment)
        timed(session, run.id, "code-writer", 20)
        listed(session, run.id, "code-writer", running=30)
        session.commit()
        seq = session.get_one(Item, run.id).seq

        result = await _ask(
            projects_app,
            "read_work",
            {"thing": _token("project", supper.recipes.id), "sections": ["now"]},
        )

        assert not result.isError, result
        [going] = result.structuredContent["now"]["runs"]
        assert {key: going[key] for key in going if key != "steps"} == {
            "token": _token("psession", run.id),
            "name": f"#{seq} Refining the camp",
            "eta": {
                "line": "It runs longer than such work usually takes: it may be stuck.",
                "kind": "code-writer",
            },
            "open": f"/projects/{supper.recipes.slug}/sessions/{run.id}",
        }
        assert (going["steps"]["done"], going["steps"]["in_progress"]) == (
            0,
            ["The step that runs"],
        )

    @pytest.mark.parametrize(
        ("thing", "fault"),
        [
            (
                lambda supper: f"erand:{supper.errand.id}",
                lambda supper: (
                    f'- thing=erand:{supper.errand.id}: "erand" is no focus. Did you'
                    ' mean "errand"? A focus is project, psession, errand or leg.'
                ),
            ),
            (
                lambda supper: _token("psession", _near(supper.halving.id)),
                lambda supper: (
                    f"- thing=psession:{_near(supper.halving.id)}: no Pilot session"
                    f' has the key "{_near(supper.halving.id)}". Did you mean'
                    f' "{supper.halving.id}"?'
                ),
            ),
        ],
        ids=["a-kind-no-view-opens-on", "a-key-no-thing-has"],
    )
    async def test_a_refusal_is_its_routes_reason_whole_with_what_was_meant(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        supper: Supper,
        thing: Callable[[Supper], str],
        fault: Callable[[Supper], str],
    ) -> None:
        result = await _ask(projects_app, "read_work", {"thing": thing(supper)})

        assert error_text(result) == (
            "Error executing tool read_work: Cannot read the work because its"
            f" thing has 1 fault.\n{fault(supper)}\nA thing reads"
            " <dimension>:<key>, its part one a view opens on, as find_work hands"
            " it back, as in psession:<id>."
        )
        assert error_text(result) == _refusal(gated_routes, "read_work")

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"thing": ""},
            {"thing": "project:1", "gap_min": 0},
            {"thing": "project:1", "sections": ["later"]},
        ],
        ids=["no-thing", "an-empty-thing", "a-gap-of-none", "a-section-there-is-not"],
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "read_work", arguments)

        assert result.isError
        assert gated_routes.calls == []
        assert token_endpoint.forms == []
