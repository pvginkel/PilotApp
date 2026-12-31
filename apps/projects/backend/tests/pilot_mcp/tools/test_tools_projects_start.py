"""`pilot-projects`' tools (F150.5 to F150.9, F173.4), each one REST call to a
route under `/api/`, behind the sign-in gate, under the service user's token and
never the caller's bearer (F150.13). Here `find_repositories` and
`start_project`, and each read's one call."""

import json
import uuid
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app.agents.repository_index_service import RepositoryIndexService
from app.config import Settings
from app.models import Chat, Project, ProjectMember, ProjectTransition, Turn, User
from app.models.reference import ChatKind, ProjectState, TransitionKind
from app.services.container import ServiceContainer
from pilot_mcp.api import ENVIRONMENT_HEADER, SESSION_HEADER
from pilot_mcp.server import PROJECTS_PATH
from tests.pilot_mcp.tools.support import _ask, _numbered, _refusal
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.pilot_mcp import (
    API_URL,
    CALLER_ENVIRONMENT,
    CALLER_SESSION,
    PROJECTS_HEADERS,
    ApiRoutes,
    RecordedCredential,
    error_text,
    mcp_session,
)

pytestmark = pytest.mark.usefixtures("store")


@pytest.fixture
def fleet(
    oidc_app: Flask, fake_controller: ServedFakeController
) -> ServedFakeController:
    """The gated routes' index on a controller configured, the fake one:
    two environments of RecipeBox's, one of them cloning its spec repo, one
    of the spec repo itself, and one the controller cannot read."""
    container = oidc_app.container
    client_of(container, fake_controller)
    container.repository_index_service.override(
        providers.Factory(
            RepositoryIndexService,
            controller_environments=container.controller_environments.provider,
            controller_configured=True,
        )
    )
    fake_controller.add_environment(
        "env-1",
        name="RecipeBox-1",
        repo="example/RecipeBox",
        status="running",
        managed_by="pilot",
        extras=[
            {
                "url": "git@github.com:example/RecipeBoxSpecs.git",
                "dir": "/work/RecipeBoxSpecs",
                "shared": True,
            }
        ],
    )
    fake_controller.add_environment("env-2", repo="example/RecipeBoxSpecs")
    fake_controller.add_environment("env-3", repo="example/Ledger")
    fake_controller.unprojectable("env-3")
    return fake_controller


_RECIPE_BOX_1 = {
    "env_id": "env-1",
    "name": "RecipeBox-1",
    "status": "running",
    "managed_by": "pilot",
}


@pytest.mark.anyio
class TestFindRepositories:
    async def test_the_index_is_read_through_its_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        fleet: ServedFakeController,
    ) -> None:
        result = await _ask(projects_app, "find_repositories", {})

        assert not result.isError
        assert result.structuredContent == {
            "repositories": [
                {
                    "repo": "example/RecipeBox",
                    "holders": [
                        {
                            "repo": "example/RecipeBox",
                            "own": True,
                            "environments": [
                                {
                                    **_RECIPE_BOX_1,
                                    "dir": "/work/RecipeBox",
                                    "shared": False,
                                }
                            ],
                        }
                    ],
                },
                {
                    "repo": "example/RecipeBoxSpecs",
                    "holders": [
                        {
                            "repo": "example/RecipeBoxSpecs",
                            "own": True,
                            "environments": [
                                {
                                    "env_id": "env-2",
                                    "name": None,
                                    "status": "stopped",
                                    "managed_by": None,
                                    "dir": "/work/RecipeBoxSpecs",
                                    "shared": False,
                                }
                            ],
                        },
                        {
                            "repo": "example/RecipeBox",
                            "own": False,
                            "environments": [
                                {
                                    **_RECIPE_BOX_1,
                                    "dir": "/work/RecipeBoxSpecs",
                                    "shared": True,
                                }
                            ],
                        },
                    ],
                },
            ],
            "unprojectable": ["env-3"],
        }
        [(request, answer)] = gated_routes.calls
        assert (request.method, str(request.url)) == (
            "GET",
            f"{API_URL}/api/projects/repositories",
        )
        assert answer.status_code == 200

    @pytest.mark.parametrize(
        ("text", "found"),
        [
            ("SPECS", ["example/RecipeBoxSpecs"]),
            ("example/recipe", ["example/RecipeBox", "example/RecipeBoxSpecs"]),
            ("nothing", []),
        ],
    )
    async def test_a_text_keeps_the_repositories_it_matches(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        fleet: ServedFakeController,
        text: str,
        found: list[str],
    ) -> None:
        result = await _ask(projects_app, "find_repositories", {"text": text})

        assert not result.isError
        index = result.structuredContent
        assert [entry["repo"] for entry in index["repositories"]] == found
        assert index["unprojectable"] == ["env-3"]
        [(request, _)] = gated_routes.calls
        assert dict(request.url.params) == {"q": text}

    async def test_a_found_repository_keeps_all_its_holders(
        self, projects_app: Starlette, fleet: ServedFakeController
    ) -> None:
        result = await _ask(projects_app, "find_repositories", {"text": "specs"})

        [specs] = result.structuredContent["repositories"]
        assert [group["repo"] for group in specs["holders"]] == [
            "example/RecipeBoxSpecs",
            "example/RecipeBox",
        ]

    async def test_a_controller_that_does_not_answer_is_the_routes_reason_whole(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        fleet: ServedFakeController,
    ) -> None:
        fleet.outage(answer="ingress")

        result = await _ask(projects_app, "find_repositories", {})

        assert error_text(result) == _refusal(gated_routes, "find_repositories")
        [(_, answer)] = gated_routes.calls
        assert answer.status_code == 502
        assert answer.json()["error"].startswith(
            "Cannot list the controller's environments because external service"
            " failed: the controller did not answer"
        )

    async def test_a_pilot_with_no_controller_is_the_routes_refusal(
        self, projects_app: Starlette, gated_routes: ApiRoutes
    ) -> None:
        result = await _ask(projects_app, "find_repositories", {})

        assert error_text(result) == (
            "Error executing tool find_repositories: Cannot read the index of the"
            " fleet's repositories because no controller is configured"
        )
        [(_, answer)] = gated_routes.calls
        assert answer.status_code == 409

    async def test_an_empty_text_is_refused_before_any_call(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
    ) -> None:
        result = await _ask(projects_app, "find_repositories", {"text": ""})

        assert result.isError
        assert gated_routes.calls == []
        assert credential.minted == []


BRIEF = "Sort the inbox.\n\nStart with the oldest card."


def _member_handles(session: DbSession, project: Project) -> list[str]:
    return list(
        session.scalars(
            select(User.handle)
            .join(ProjectMember, ProjectMember.user_id == User.id)
            .where(ProjectMember.project_id == project.id)
            .order_by(ProjectMember.id)
        )
    )


@pytest.mark.anyio
@pytest.mark.usefixtures("person", "gated_starts")
class TestStartProject:
    """`start_project`, attended (F150.9; V18 to V20): the plus's create,
    called as the service user through the sign-in gate. With
    `tests/api/projects/test_projects_create.py`, `TestCreateProjectByCall`, the successor of
    the refusal `tests/test_service_user.py` pinned under a bearer token."""

    async def test_the_draft_is_started_by_one_post_to_the_pluss_create_under_the_minted_token(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
        session: DbSession,
        service_user: User,
        test_settings: Settings,
    ) -> None:
        result = await _ask(
            projects_app,
            "start_project",
            {"brief": BRIEF, "title": "Sort the inbox", "for": "ada"},
        )

        assert not result.isError, result
        [(request, answer)] = gated_routes.calls
        [minted] = credential.minted
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/api/projects/projects",
        )
        assert json.loads(request.content) == {
            "words": BRIEF,
            "title": "Sort the inbox",
            "for": "ada",
        }
        assert request.headers["authorization"] == f"Bearer {minted}"
        assert (
            request.headers[ENVIRONMENT_HEADER],
            request.headers[SESSION_HEADER],
        ) == (CALLER_ENVIRONMENT, CALLER_SESSION)
        assert answer.status_code == 201
        draft = session.scalars(select(Project)).one()
        assert result.structuredContent == {
            "id": str(draft.id),
            "folder": f"draft-{draft.number}",
            "url": f"{test_settings.baseurl}/projects/draft-{draft.number}",
        }
        assert (draft.state_code, draft.name, draft.created_by_user_id) == (
            ProjectState.DRAFT,
            "Sort the inbox",
            service_user.id,
        )
        assert _member_handles(session, draft) == ["ada"]
        (chat,) = session.scalars(select(Chat)).all()
        assert (chat.project_id, chat.kind_code) == (draft.id, ChatKind.DEFINITION)
        turn = session.scalars(select(Turn)).one()
        assert (turn.session_id, turn.author_user_id, turn.words) == (
            chat.id,
            service_user.id,
            BRIEF,
        )
        assert turn.message.endswith(
            f"Started by a call from {CALLER_ENVIRONMENT}, for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}"
        )

    async def test_a_brief_alone_sends_no_title_and_no_for(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: User,
    ) -> None:
        container.people_service().switch_join_calls(person, False)

        result = await _ask(projects_app, "start_project", {"brief": BRIEF})

        assert not result.isError, result
        [(request, _)] = gated_routes.calls
        assert json.loads(request.content) == {"words": BRIEF}
        draft = session.scalars(select(Project)).one()
        assert (draft.name, _member_handles(session, draft)) == (None, [])
        assert session.scalars(select(Turn.words)).one() == BRIEF

    async def test_the_draft_it_answers_is_read_by_its_id_and_its_folder(
        self, projects_app: Starlette, session: DbSession
    ) -> None:
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            calls,
            _,
        ):
            started = (
                await calls.call_tool(
                    "start_project", {"brief": BRIEF, "title": "Sort the inbox"}
                )
            ).structuredContent
            head = await calls.call_tool("get_project", {"project": started["id"]})
            text = await calls.call_tool(
                "read_file", {"path": f"{started['folder']}/project.md"}
            )

        assert (
            head.structuredContent["id"],
            head.structuredContent["folder"],
            head.structuredContent["state"],
            head.structuredContent["members"],
            head.structuredContent["url"],
        ) == (started["id"], started["folder"], "draft", ["ada"], started["url"])
        assert text.structuredContent["content"] == _numbered(
            ["---", "title: Sort the inbox", "---"]
        )

    async def test_its_switches_are_sent_and_written_at_the_drafts_birth(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        session: DbSession,
        service_user: User,
    ) -> None:
        """F150.9, F151; DB 340."""
        result = await _ask(
            projects_app,
            "start_project",
            {"brief": BRIEF, "for": "ada", "autopilot": True, "unattended": True},
        )

        assert not result.isError, result
        [(request, _)] = gated_routes.calls
        assert json.loads(request.content) == {
            "words": BRIEF,
            "for": "ada",
            "autopilot": True,
            "unattended": True,
        }
        draft = session.scalars(select(Project)).one()
        assert (draft.autopilot, draft.unattended) == (True, True)
        assert [
            (transition.kind_code, transition.at, transition.by_user_id)
            for transition in session.scalars(
                select(ProjectTransition).order_by(ProjectTransition.id)
            )
        ] == [
            (TransitionKind.AUTOPILOT_ON, draft.created_at, service_user.id),
            (TransitionKind.UNATTENDED_ON, draft.created_at, service_user.id),
        ]

    async def test_unattended_with_nobody_to_reach_is_the_routes_refusal(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        session: DbSession,
        container: ServiceContainer,
        person: User,
    ) -> None:
        """F151.6; DB 341: reported as a `for` that names no person is."""
        container.people_service().switch_join_calls(person, False)

        result = await _ask(
            projects_app, "start_project", {"brief": BRIEF, "unattended": True}
        )

        assert error_text(result) == (
            "Error executing tool start_project: Cannot start an unattended"
            " project because it has nobody to reach: name a person for it, or"
            " start it attended"
        )
        [(_, answer)] = gated_routes.calls
        assert answer.status_code == 409
        assert session.scalars(select(Project)).all() == []

    async def test_a_for_that_names_no_person_is_the_routes_refusal(
        self, projects_app: Starlette, gated_routes: ApiRoutes, session: DbSession
    ) -> None:
        result = await _ask(
            projects_app, "start_project", {"brief": BRIEF, "for": "nobody"}
        )

        assert error_text(result) == (
            "Error executing tool start_project: Person nobody was not found"
        )
        [(_, answer)] = gated_routes.calls
        assert answer.status_code == 404
        assert session.scalars(select(Project)).all() == []

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"brief": " \n"},
            {"brief": BRIEF, "title": " "},
            {"brief": BRIEF, "title": "Sort\nthe inbox"},
            {"brief": BRIEF, "for": ""},
            {"brief": BRIEF, "autopilot": "sometimes"},
            {"brief": BRIEF, "unattended": None},
        ],
    )
    async def test_no_brief_or_a_title_or_for_that_is_none_is_refused_before_any_call(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "start_project", arguments)

        assert result.isError
        assert gated_routes.calls == []
        assert credential.minted == []


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("list_items", {"project": "recipe-box"}),
        ("list_conversations", {}),
        ("get_conversation", {"conversation": str(uuid.UUID(int=7))}),
        ("list_files", {}),
        ("find_files", {"path_pattern": "**"}),
        ("read_file", {"path": "reference.json"}),
        ("find_repositories", {}),
        ("find_work", {"words": "stew"}),
        ("read_work", {"thing": "project:1"}),
        ("read_view", {"state": "t=all"}),
        ("describe_data", {"part": "time"}),
    ],
)
async def test_each_read_is_one_call_under_the_minted_token_with_the_callers_headers(
    projects_app: Starlette,
    gated_routes: ApiRoutes,
    credential: RecordedCredential,
    tool: str,
    arguments: dict[str, Any],
) -> None:
    await _ask(projects_app, tool, arguments)

    [(request, _)] = gated_routes.calls
    [minted] = credential.minted
    assert request.method == "GET"
    assert request.url.path.startswith("/api/projects/")
    assert request.headers["authorization"] == f"Bearer {minted}"
    assert (request.headers[ENVIRONMENT_HEADER], request.headers[SESSION_HEADER]) == (
        CALLER_ENVIRONMENT,
        CALLER_SESSION,
    )
