"""`pilot-projects`' tools (F150.5 to F150.9), each one REST call to a route
under `/api/`, behind the sign-in gate, under the service user's token and never
the caller's bearer (F150.13). Here `list_items`."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app.config import Settings
from app.engine.views import utc_time
from app.models import Environment, Item, User
from app.services.container import ServiceContainer
from tests.pilot_mcp.tools.support import _ask, _ask_each, _canned, _make
from tests.support.debriefs import DEBRIEF, placed_notice
from tests.support.pilot_mcp import (
    API_URL,
    ApiRoutes,
    RecordedCredential,
    error_text,
    running_session,
)
from tests.support.working_on import Camp

pytestmark = pytest.mark.usefixtures("store")


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
class TestListItems:
    async def test_the_open_items_are_listed_with_no_empty_field(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=2, environment_id=environment.id
        )
        run = running_session(session, container, recipes, environment)
        opening, first, second, work = session.scalars(
            select(Item).where(Item.project_id == recipes.id).order_by(Item.seq)
        )
        first.urgent = True
        first.for_user_id = person.id
        second.done_at = datetime.now(UTC)
        second.done_cause_code = "marked"
        session.commit()

        result = await _ask(projects_app, "list_items", {"project": recipes.slug})

        assert not result.isError
        assert result.structuredContent == {
            "items": [
                {
                    "seq": 1,
                    "kind": "opening",
                    "title": "Recipe box",
                    "path": f"{recipes.slug}/items/1-recipe-box.md",
                    "created_at": utc_time(opening.created_at),
                },
                {
                    "seq": 2,
                    "kind": "notice",
                    "title": "Notice 1",
                    "path": f"{recipes.slug}/items/2-notice-1.md",
                    "created_at": utc_time(first.created_at),
                    "for": "ada",
                    "urgent": True,
                },
                {
                    "seq": 4,
                    "kind": "work",
                    "title": "Refining the camp",
                    "created_at": utc_time(work.created_at),
                },
            ],
            "totalCount": 3,
            "limitHit": False,
        }
        assert work.id == run.id
        [(request, answer)] = gated_routes.calls
        assert (request.method, str(request.url)) == (
            "GET",
            f"{API_URL}/api/projects/projects/items?address={recipes.slug}&open=true",
        )
        assert answer.status_code == 200

    async def test_open_false_lists_the_done_items_too_with_their_cause(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=1, environment_id=environment.id
        )
        notice = session.scalars(
            select(Item).where(Item.project_id == recipes.id, Item.seq == 2)
        ).one()
        notice.done_at = datetime.now(UTC)
        notice.done_cause_code = "marked"
        session.commit()

        result = await _ask(
            projects_app, "list_items", {"project": recipes.slug, "open": False}
        )

        assert [
            (item["seq"], item.get("done_cause"))
            for item in result.structuredContent["items"]
        ] == [(1, None), (2, "marked")]
        [(request, _)] = gated_routes.calls
        assert request.url.params["open"] == "false"

    async def test_a_kind_lists_its_items_alone(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=2, environment_id=environment.id
        )

        result = await _ask(
            projects_app, "list_items", {"project": str(recipes.id), "kind": "notice"}
        )

        assert [item["seq"] for item in result.structuredContent["items"]] == [2, 3]
        assert result.structuredContent["totalCount"] == 2
        [(request, _)] = gated_routes.calls
        assert str(request.url) == (
            f"{API_URL}/api/projects/projects/items?address={recipes.id}&open=true&kind=notice"
        )

    async def test_a_debrief_notice_is_listed_by_its_kind_with_no_debrief(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """DB 611: the row `timeline.json` carries, none of the debriefs the
        notice carries in it."""
        recipes = _make(
            container, name="Recipe box", open_items=1, environment_id=environment.id
        )
        run = running_session(session, container, recipes, environment)
        notice = placed_notice(session, container, recipes, run)
        session.commit()

        result = await _ask(
            projects_app,
            "list_items",
            {"project": recipes.slug, "kind": "debrief_notice"},
        )

        assert result.structuredContent == {
            "items": [
                {
                    "seq": 5,
                    "kind": "debrief_notice",
                    "title": "Debrief · Refining the camp",
                    "created_at": utc_time(notice.created_at),
                }
            ],
            "totalCount": 1,
            "limitHit": False,
        }
        assert DEBRIEF not in json.dumps(result.structuredContent)

    async def test_the_fold_the_read_and_pilots_work_are_not_listed(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        session: DbSession,
    ) -> None:
        """F12.3: the route's rows carry them; the brain does not see the
        fold, and the tool answers the fields it answered before them."""
        camp = Camp(container, session)
        run = camp.worker()
        survey = camp.registered(run, read=False)
        lake = camp.own("notice", "The lake", "# The lake\n\nIt froze over.\n")
        container.record_service().fold(camp.project, lake, True)
        session.commit()

        result = await _ask(projects_app, "list_items", {"project": camp.project.slug})

        [(_, answer)] = gated_routes.calls
        routed = {row["seq"]: row for row in answer.json()["items"]}
        assert routed[lake.seq]["folded"] is True
        assert routed[survey.seq]["awaiting_read"] is True
        assert routed[survey.seq]["pilots_work"] is not None
        listed = {item["seq"]: item for item in result.structuredContent["items"]}
        assert listed[lake.seq] == {
            "seq": lake.seq,
            "kind": "notice",
            "title": "The lake",
            "path": f"{camp.project.slug}/items/{lake.seq}-the-lake.md",
            "created_at": utc_time(lake.created_at),
        }
        assert listed[survey.seq] == {
            "seq": survey.seq,
            "kind": "review",
            "created_at": utc_time(survey.created_at),
        }
        assert [
            item.keys() & {"folded", "awaiting_read", "pilots_work"}
            for item in result.structuredContent["items"]
        ] == [set()] * len(routed)

    @pytest.mark.parametrize(
        ("page", "seqs", "more"),
        [
            ({"limit": 2}, [1, 2], True),
            ({"offset": 1, "limit": 2}, [2, 3], True),
            ({"offset": 4, "limit": 2}, [5, 6], False),
            ({"offset": 5}, [6], False),
            ({"offset": 6}, [], False),
            ({}, [1, 2, 3, 4, 5, 6], False),
        ],
    )
    async def test_the_items_are_paged_as_the_files_are(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        environment: Environment,
        page: dict[str, int],
        seqs: list[int],
        more: bool,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=5, environment_id=environment.id
        )

        result = await _ask(
            projects_app, "list_items", {"project": recipes.slug} | page
        )

        listed = result.structuredContent
        assert [item["seq"] for item in listed["items"]] == seqs
        assert (listed["totalCount"], listed["limitHit"]) == (6, more)

    async def test_a_page_is_a_hundred_items_and_a_thousand_at_most(
        self, credential: RecordedCredential
    ) -> None:
        rows = [
            {
                "seq": seq,
                "kind": "notice",
                "title": None,
                "path": None,
                "created_at": "2026-10-12T09:00:00Z",
                "done_cause": None,
                "for_handle": None,
                "urgent": False,
            }
            for seq in range(1, 1501)
        ]
        app = _canned({"items": rows}, credential)

        default, clamped = await _ask_each(
            app,
            "list_items",
            {"project": "recipe-box"},
            {"project": "recipe-box", "limit": 5000},
        )

        assert [
            len(page.structuredContent["items"]) for page in (default, clamped)
        ] == [
            100,
            1000,
        ]
        assert clamped.structuredContent["items"][-1] == {
            "seq": 1000,
            "kind": "notice",
            "created_at": "2026-10-12T09:00:00Z",
        }
        assert (
            clamped.structuredContent["totalCount"],
            clamped.structuredContent["limitHit"],
        ) == (1500, True)

    async def test_a_draft_is_named_by_its_folder(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        draft = _make(container, state="draft")
        run = running_session(session, container, draft, environment, kind="chat")
        container.document_service().bear_item(draft, "notice", "The palette", run)
        session.commit()
        folder = f"draft-{draft.number}"

        result = await _ask(projects_app, "list_items", {"project": folder})

        assert [item["path"] for item in result.structuredContent["items"]] == [
            f"{folder}/items/1-the-palette.md"
        ]

    async def test_a_link_names_the_project_of_its_folder(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        environment: Environment,
        test_settings: Settings,
    ) -> None:
        """F185.5: a link's draft folder naming its project after Create too."""
        recipes = _make(
            container, name="Recipe box", open_items=2, environment_id=environment.id
        )
        link = f"{test_settings.baseurl}/projects/draft-{recipes.number}/items/2"

        by_link, by_slug = await _ask_each(
            projects_app,
            "list_items",
            {"project": link},
            {"project": recipes.slug},
        )

        assert not by_link.isError, by_link
        assert by_link.structuredContent == by_slug.structuredContent
        assert by_link.structuredContent["totalCount"] == 3
        assert [dict(request.url.params) for request, _ in gated_routes.calls] == [
            {"address": link, "open": "true"},
            {"address": recipes.slug, "open": "true"},
        ]

    async def test_a_project_nothing_names_is_the_routes_refusal(
        self, projects_app: Starlette
    ) -> None:
        result = await _ask(projects_app, "list_items", {"project": "recipe-box"})

        assert error_text(result) == (
            "Error executing tool list_items: Project recipe-box was not found"
        )

    @pytest.mark.parametrize(
        "arguments",
        [
            {"project": ""},
            {"project": "recipe-box", "kind": "memo"},
            {"project": "recipe-box", "limit": 0},
            {"project": "recipe-box", "offset": -1},
        ],
    )
    async def test_an_argument_out_of_its_values_is_refused_before_any_call(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "list_items", arguments)

        assert result.isError
        assert gated_routes.calls == []
