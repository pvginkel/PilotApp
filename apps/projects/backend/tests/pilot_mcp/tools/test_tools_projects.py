"""`pilot-projects`' tools (F150.5 to F150.9), each one REST call to a route
under `/api/`, behind the sign-in gate, under the service user's token and never
the caller's bearer (F150.13). Here `list_projects` and `get_project`."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.config import Settings
from app.models import Environment, Item, User
from app.models.reference import SessionState, TransitionKind
from app.services.container import ServiceContainer
from pilot_mcp.api import ENVIRONMENT_HEADER, SESSION_HEADER
from pilot_mcp.server import PROJECTS_PATH
from tests.pilot_mcp.tools.support import _adopted, _ask, _ask_each, _make, _refusal
from tests.support.core import SERVICES_SECRET, RunningCore, tampered
from tests.support.estimates import listed, timed
from tests.support.people import put_person
from tests.support.pilot_mcp import (
    API_URL,
    CALLER_ENVIRONMENT,
    CALLER_SESSION,
    PROJECTS_HEADERS,
    PROJECTS_TOKEN,
    ApiRoutes,
    RecordedCredential,
    app_with_projects,
    call,
    error_text,
    mcp_session,
    running_session,
)

pytestmark = pytest.mark.usefixtures("store")


class _Tampered(RecordedCredential):
    """One whose tokens go out with another signature than Core's."""

    async def authorization(self) -> str:
        scheme, token = (await super().authorization()).split()
        return f"{scheme} {tampered(token)}"


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
class TestListProjects:
    async def test_the_projects_are_listed_through_the_list_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
        container: ServiceContainer,
    ) -> None:
        draft = _make(container, state="draft")
        recipes = _make(container, name="Recipe box")
        bikes = _make(container, name="Bike log", paused=True)
        album = _make(container, name="Photo album", state="finished")
        _make(container, name="Old camp", archived=True)

        result = await _ask(projects_app, "list_projects", {})

        assert not result.isError
        assert result.structuredContent == {
            "projects": [
                {
                    "id": str(draft.id),
                    "folder": f"draft-{draft.number}",
                    "name": None,
                    "state": "draft",
                    "status": None,
                },
                {
                    "id": str(recipes.id),
                    "folder": recipes.slug,
                    "name": "Recipe box",
                    "state": "open",
                    "status": "idle",
                },
                {
                    "id": str(bikes.id),
                    "folder": bikes.slug,
                    "name": "Bike log",
                    "state": "open",
                    "status": "paused",
                },
                {
                    "id": str(album.id),
                    "folder": album.slug,
                    "name": "Photo album",
                    "state": "finished",
                    "status": None,
                },
            ]
        }
        [(request, answer)] = gated_routes.calls
        assert (request.method, str(request.url)) == (
            "GET",
            f"{API_URL}/api/projects/projects?archived=false",
        )
        assert answer.status_code == 200

    async def test_archived_lists_the_archived_projects_alone(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
    ) -> None:
        _make(container, name="Recipe box")
        camp = _make(container, name="Old camp", state="finished", archived=True)

        result = await _ask(projects_app, "list_projects", {"archived": True})

        assert [row["id"] for row in result.structuredContent["projects"]] == [
            str(camp.id)
        ]
        [(request, _)] = gated_routes.calls
        assert str(request.url) == f"{API_URL}/api/projects/projects?archived=true"

    async def test_an_adopted_project_is_listed_with_the_archived_ones_as_adopted(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        """F128.2: an archived project in the state `adopted`."""
        _make(container, name="Recipe box")
        adopted = _adopted(container)

        archived, others = await _ask_each(
            projects_app, "list_projects", {"archived": True}, {}
        )

        assert not archived.isError
        (row,) = archived.structuredContent["projects"]
        assert (row["id"], row["name"], row["state"], row["status"]) == (
            str(adopted.id),
            "The first menus",
            "adopted",
            None,
        )
        assert row["folder"] == f"draft-{adopted.number}"
        assert [row["name"] for row in others.structuredContent["projects"]] == [
            "Recipe box"
        ]

    async def test_the_call_goes_under_the_minted_token_never_the_callers_bearer(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
    ) -> None:
        await _ask(projects_app, "list_projects", {})

        [(request, answer)] = gated_routes.calls
        [minted] = credential.minted
        assert request.headers["authorization"] == f"Bearer {minted}"
        assert PROJECTS_TOKEN not in request.headers["authorization"]
        assert answer.status_code == 200

    async def test_one_token_serves_the_calls_while_it_lasts(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
    ) -> None:
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            session,
            _,
        ):
            await session.call_tool("list_projects", {})
            await session.call_tool("list_projects", {"archived": True})

        [minted] = credential.minted
        assert [
            request.headers["authorization"] for request, _ in gated_routes.calls
        ] == [f"Bearer {minted}"] * 2

    async def test_the_caller_travels_on_as_its_two_headers(
        self, projects_app: Starlette, gated_routes: ApiRoutes
    ) -> None:
        await _ask(projects_app, "list_projects", {})

        [(request, _)] = gated_routes.calls
        assert (
            request.headers[ENVIRONMENT_HEADER],
            request.headers[SESSION_HEADER],
        ) == (CALLER_ENVIRONMENT, CALLER_SESSION)

    @pytest.mark.parametrize(
        "session_header", [{}, {SESSION_HEADER: ""}], ids=["absent", "empty"]
    )
    async def test_a_headless_callers_session_is_none(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        session_header: dict[str, str],
    ) -> None:
        headers = {
            "Authorization": PROJECTS_HEADERS["Authorization"],
            ENVIRONMENT_HEADER: CALLER_ENVIRONMENT,
            **session_header,
        }

        result = await call(
            projects_app, "list_projects", {}, headers, path=PROJECTS_PATH
        )

        assert not result.isError
        [(request, _)] = gated_routes.calls
        assert request.headers[ENVIRONMENT_HEADER] == CALLER_ENVIRONMENT
        assert SESSION_HEADER not in request.headers

    @pytest.mark.parametrize(
        ("roles", "as_core_signed_it", "refusal"),
        [
            ((), True, 403),
            (("editor",), False, 401),
        ],
        ids=["no-editor-role", "another-signature"],
    )
    async def test_a_token_the_gate_refuses_is_the_tools_error(
        self,
        gated_routes: ApiRoutes,
        core: RunningCore,
        roles: tuple[str, ...],
        as_core_signed_it: bool,
        refusal: int,
    ) -> None:
        """The call is behind the sign-in gate (F150.13): the door's token
        opens nothing there."""
        core.add_service("subject-fleet", roles)
        kind = RecordedCredential if as_core_signed_it else _Tampered
        app = app_with_projects(
            gated_routes, kind(core.url, "subject-fleet", SERVICES_SECRET)
        )

        result = await _ask(app, "list_projects", {})

        [(_, answer)] = gated_routes.calls
        assert answer.status_code == refusal
        assert error_text(result) == _refusal(gated_routes, "list_projects")


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
class TestGetProject:
    async def test_the_head_is_read_through_its_route_without_the_plans_content(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        test_settings: Settings,
    ) -> None:
        put_person(container, "ben", "Ben Example")
        recipes = _make(
            container,
            name="Recipe box",
            autopilot=True,
            members=["ben", "ada"],
            tasks=[
                {"id": "scope", "title": "Agree the scope", "status": "done"},
                {
                    "id": "build",
                    "title": "Build the card page",
                    "status": "in_progress",
                    "notes": [
                        {
                            "id": "card-layout",
                            "summary": "Cards are one column",
                            "content": "Ben chose one column.",
                        }
                    ],
                },
            ],
            notes=[
                {
                    "id": "print-view",
                    "summary": "A print view is the plan's question",
                    "content": "No task covers printing yet.",
                }
            ],
            open_items=2,
            environment_id=environment.id,
        )
        run = running_session(session, container, recipes, environment)
        work = session.get_one(Item, run.id)

        result = await _ask(projects_app, "get_project", {"project": recipes.slug})

        assert not result.isError
        assert result.structuredContent == {
            "id": str(recipes.id),
            "folder": recipes.slug,
            "name": "Recipe box",
            "state": "open",
            "archived": False,
            "status": "running",
            "autopilot": True,
            "unattended": False,
            "members": ["ben", "ada"],
            "progress": {"done": 1, "total": 2, "in_progress": ["Build the card page"]},
            "running_work": [
                {
                    "seq": work.seq,
                    "title": "Refining the camp",
                    "environment": environment.name,
                    "in_progress": [],
                    "eta": None,
                }
            ],
            "open_items": 2,
            "url": f"{test_settings.baseurl}/projects/{recipes.slug}",
        }
        [(request, answer)] = gated_routes.calls
        assert (request.method, str(request.url)) == (
            "GET",
            f"{API_URL}/api/projects/projects/head?address={recipes.slug}",
        )
        assert answer.status_code == 200
        assert {"tasks", "notes"} <= set(answer.json())
        assert answer.json()["finished_with"] is None

    @pytest.mark.parametrize(
        ("spec", "by_pilot", "settings"),
        [
            ({"autopilot": True}, False, (True, False)),
            ({}, False, (False, False)),
            ({"unattended": True}, False, (False, True)),
            ({"autopilot": True, "unattended": True}, True, (True, True)),
        ],
        ids=["autopilot", "neither", "persons-finish-unattended", "pilots-finish"],
    )
    async def test_a_finished_project_reads_its_settings_as_at_its_finish(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        spec: dict[str, Any],
        by_pilot: bool,
        settings: tuple[bool, bool],
    ) -> None:
        """F150.7: not the switches its Finish turned off."""
        camp = _make(container, name="Camp", **spec)
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()
        container.project_service().transition_as(
            pilot if by_pilot else person, camp.id, TransitionKind.FINISHED
        )

        result = await _ask(projects_app, "get_project", {"project": camp.slug})

        assert not result.isError, result
        head = result.structuredContent
        assert (head["state"], head["autopilot"], head["unattended"]) == (
            "finished",
            *settings,
        )
        [(_, answer)] = gated_routes.calls
        assert answer.json()["autopilot"] is False

    async def test_each_running_work_item_has_its_steps_in_progress_and_its_eta(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """F150.7, F150.23: the time left or that it runs longer than usual as
        the app shows it, with the running step's kind; none where the app
        shows none, as no tool estimates."""
        recipes = _make(container, name="Recipe box")
        ahead, outrun, bare = (
            models.Session(
                project_id=recipes.id,
                environment_id=environment.id,
                kind_code="work",
                cwd="/work/Example",
                token_hash=uuid.uuid4().hex * 2,
                state_code=SessionState.RUNNING,
            )
            for _ in range(3)
        )
        for run, title in (
            (ahead, "Pitching the tents"),
            (outrun, "Laying the fire"),
            (bare, "Fetching water"),
        ):
            session.add(run)
            session.flush()
            container.record_service().place_work(recipes, run, title)
        timed(session, bare.id, "code-writer", 20)
        listed(session, ahead.id, "code-writer", pending=2)
        listed(session, outrun.id, "code-writer", running=30)
        session.commit()

        result = await _ask(projects_app, "get_project", {"project": recipes.slug})

        assert not result.isError, result
        assert [
            (work["title"], work["in_progress"], work["eta"])
            for work in result.structuredContent["running_work"]
        ] == [
            ("Pitching the tents", [], {"line": "40 min left", "kind": None}),
            (
                "Laying the fire",
                ["The step that runs"],
                {
                    "line": (
                        "It runs longer than such work usually takes: it may be stuck."
                    ),
                    "kind": "code-writer",
                },
            ),
            ("Fetching water", [], None),
        ]

    async def test_a_work_item_that_waits_to_start_names_no_environment(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        recipes = _make(container, name="Recipe box")
        run = running_session(session, container, recipes, environment)
        run.state_code = SessionState.HELD
        run.environment_id = None
        session.commit()

        result = await _ask(projects_app, "get_project", {"project": recipes.slug})

        [work] = result.structuredContent["running_work"]
        assert (work["title"], work["environment"]) == ("Refining the camp", None)

    async def test_a_project_is_named_by_its_id(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
    ) -> None:
        recipes = _make(container, name="Recipe box")

        result = await _ask(projects_app, "get_project", {"project": str(recipes.id)})

        assert result.structuredContent["folder"] == recipes.slug
        [(request, _)] = gated_routes.calls
        assert (
            str(request.url)
            == f"{API_URL}/api/projects/projects/head?address={recipes.id}"
        )

    async def test_the_head_says_whether_the_project_is_unattended(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        """F150.7, F151.1: the flag beside auto pilot."""
        draft = _make(container, state="draft", unattended=True)

        result = await _ask(projects_app, "get_project", {"project": str(draft.id)})

        assert not result.isError, result
        assert (
            result.structuredContent["unattended"],
            result.structuredContent["autopilot"],
        ) == (True, False)

    async def test_a_draft_is_named_by_its_folder(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        test_settings: Settings,
    ) -> None:
        draft = _make(container, state="draft")
        folder = f"draft-{draft.number}"

        result = await _ask(projects_app, "get_project", {"project": folder})

        head = result.structuredContent
        assert (head["id"], head["folder"], head["state"], head["status"]) == (
            str(draft.id),
            folder,
            "draft",
            None,
        )
        assert head["url"] == f"{test_settings.baseurl}/projects/{folder}"

    async def test_an_archived_projects_head_is_read(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Old camp", state="finished", archived=True)

        result = await _ask(projects_app, "get_project", {"project": camp.slug})

        head = result.structuredContent
        assert (head["id"], head["archived"]) == (str(camp.id), True)

    async def test_an_adopted_projects_head_is_read_as_an_archived_project_adopted(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        adopted = _adopted(container)

        result = await _ask(projects_app, "get_project", {"project": str(adopted.id)})

        assert not result.isError
        head = result.structuredContent
        assert (head["id"], head["state"], head["archived"], head["status"]) == (
            str(adopted.id),
            "adopted",
            True,
            None,
        )
        assert (head["name"], head["members"]) == ("The first menus", [])

    async def test_the_service_user_is_no_member(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
    ) -> None:
        recipes = _make(container, name="Recipe box")

        result = await _ask(projects_app, "get_project", {"project": recipes.slug})

        assert result.structuredContent["members"] == ["ada"]
        [(_, answer)] = gated_routes.calls
        assert answer.json()["member"] is False

    @pytest.mark.parametrize(
        "path",
        ["", "/items/1-anything", "/plan/t9"],
        ids=["the-project", "an-item", "a-thing-it-has-not"],
    )
    async def test_a_link_names_the_project_of_its_folder(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        test_settings: Settings,
        path: str,
    ) -> None:
        """F185.5: the link's folder names it, its path read for nothing."""
        recipes = _make(container, name="Recipe box")
        _make(container, name="Bike log")
        link = f"{test_settings.baseurl}/projects/{recipes.slug}{path}"

        result = await _ask(projects_app, "get_project", {"project": link})

        assert not result.isError, result
        head = result.structuredContent
        assert (head["id"], head["url"]) == (
            str(recipes.id),
            f"{test_settings.baseurl}/projects/{recipes.slug}",
        )
        [(request, _)] = gated_routes.calls
        assert dict(request.url.params) == {"address": link}

    async def test_a_links_draft_folder_names_its_project_after_create(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        test_settings: Settings,
    ) -> None:
        """F150.4: a link's draft folder goes on naming its project after
        Create project."""
        recipes = _make(container, name="Recipe box")
        link = f"{test_settings.baseurl}/projects/draft-{recipes.number}/project"

        result = await _ask(projects_app, "get_project", {"project": link})

        head = result.structuredContent
        assert (head["id"], head["folder"]) == (str(recipes.id), recipes.slug)

    async def test_a_link_of_another_stage_names_no_project(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        link = f"https://pilot.example.com/projects/{recipes.slug}"

        result = await _ask(projects_app, "get_project", {"project": link})

        assert error_text(result) == (
            f"Error executing tool get_project: Project {link} was not found"
        )

    async def test_a_project_nothing_names_is_the_routes_refusal(
        self, projects_app: Starlette, gated_routes: ApiRoutes
    ) -> None:
        result = await _ask(projects_app, "get_project", {"project": "recipe-box"})

        assert error_text(result) == (
            "Error executing tool get_project: Project recipe-box was not found"
        )
        [(_, answer)] = gated_routes.calls
        assert answer.status_code == 404

    async def test_no_project_is_refused_before_any_call(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
    ) -> None:
        result = await _ask(projects_app, "get_project", {"project": ""})

        assert result.isError
        assert gated_routes.calls == []
        assert credential.minted == []
