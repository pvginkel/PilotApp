"""`pilot-projects`' tools (F150.5 to F150.9), each one REST call to a route
under `/api/`, behind the sign-in gate, under the service user's token and never
the caller's bearer (F150.13). Here `list_files`, `find_files` and
`read_file`."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.config import Settings
from app.models import Attachment
from app.models.reference import AttachmentSource
from app.services.container import ServiceContainer
from pilot_mcp.api import ENVIRONMENT_HEADER
from tests.pilot_mcp.tools.support import (
    _adopted,
    _ask,
    _ask_each,
    _canned,
    _make,
    _numbered,
)
from tests.support.pilot_mcp import (
    API_URL,
    CALLER_ENVIRONMENT,
    ApiRoutes,
    TokenEndpoint,
    error_text,
)

pytestmark = pytest.mark.usefixtures("store")


@pytest.fixture
def recipes(container: ServiceContainer, session: DbSession) -> models.Project:
    """An open project with an attachment that is no text, committed."""
    project = _make(container, name="Recipe box")
    container.attachment_store().put(
        Attachment(
            project_id=project.id,
            batch=1,
            title="The badge",
            filename="badge.png",
            content_type="image/png",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        ),
        b"\x89PNG\r\n\x1a\n",
    )
    session.commit()
    return project


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
class TestListFiles:
    async def test_the_root_is_listed_without_a_path(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        recipes: models.Project,
    ) -> None:
        draft = _make(container, state="draft")
        camp = _make(container, name="Old camp", state="finished", archived=True)
        adopted = _adopted(container)
        folders = [
            f"draft-{draft.number}/",
            f"draft-{adopted.number}/",
            f"{camp.slug}/",
            f"{recipes.slug}/",
        ]

        result = await _ask(projects_app, "list_files", {})

        assert not result.isError
        assert result.structuredContent == {
            "files": [
                *({"path": folder, "isDirectory": True} for folder in sorted(folders)),
                {"path": "reference.json", "isDirectory": False},
            ],
            "totalCount": 5,
            "limitHit": False,
        }
        [(request, answer)] = gated_routes.calls
        assert (request.method, str(request.url)) == (
            "GET",
            f"{API_URL}/api/projects/tree/entries?path=",
        )
        assert answer.status_code == 200

    async def test_a_listed_folder_is_listed_folders_first(
        self, projects_app: Starlette, recipes: models.Project
    ) -> None:
        result = await _ask(projects_app, "list_files", {"path": f"{recipes.slug}/"})

        assert result.structuredContent == {
            "files": [
                {"path": f"{recipes.slug}/attachments/", "isDirectory": True},
                {"path": f"{recipes.slug}/items/", "isDirectory": True},
                {"path": f"{recipes.slug}/chat.md", "isDirectory": False},
                {"path": f"{recipes.slug}/handbook.md", "isDirectory": False},
                {"path": f"{recipes.slug}/journal.md", "isDirectory": False},
                {"path": f"{recipes.slug}/plan.json", "isDirectory": False},
                {"path": f"{recipes.slug}/project.md", "isDirectory": False},
                {"path": f"{recipes.slug}/timeline.json", "isDirectory": False},
            ],
            "totalCount": 8,
            "limitHit": False,
        }

    @pytest.mark.parametrize(
        ("page", "names", "more"),
        [
            ({"limit": 3}, ["attachments/", "items/", "chat.md"], True),
            ({"offset": 2, "limit": 2}, ["chat.md", "handbook.md"], True),
            ({"offset": 6, "limit": 2}, ["project.md", "timeline.json"], False),
            ({"offset": 8}, [], False),
        ],
    )
    async def test_a_listing_is_paged_by_offset_and_limit(
        self,
        projects_app: Starlette,
        recipes: models.Project,
        page: dict[str, int],
        names: list[str],
        more: bool,
    ) -> None:
        result = await _ask(projects_app, "list_files", {"path": recipes.slug} | page)

        listed = result.structuredContent
        assert [entry["path"] for entry in listed["files"]] == [
            f"{recipes.slug}/{name}" for name in names
        ]
        assert (listed["totalCount"], listed["limitHit"]) == (8, more)

    async def test_a_page_is_a_hundred_entries_and_a_thousand_at_most(
        self, token_endpoint: TokenEndpoint
    ) -> None:
        entries = [
            {"path": f"recipe-box/items/{n}-a.md", "is_directory": False}
            for n in range(1500)
        ]
        app = _canned({"entries": entries}, token_endpoint)

        default, clamped = await _ask_each(
            app,
            "list_files",
            {"path": "recipe-box/items"},
            {"path": "recipe-box/items", "limit": 1001},
        )

        assert [
            len(page.structuredContent["files"]) for page in (default, clamped)
        ] == [
            100,
            1000,
        ]
        assert (
            clamped.structuredContent["totalCount"],
            clamped.structuredContent["limitHit"],
        ) == (1500, True)

    @pytest.mark.parametrize(
        ("path", "refusal"),
        [
            ("bike-log", "Folder 'bike-log' was not found [not-found]"),
            (
                "reference.json",
                "Cannot list 'reference.json' because it is a file, not a folder"
                " [not-a-directory]",
            ),
            (
                "/work",
                "Path '/work' is outside the projects' files: a path runs from"
                " their root, as `<folder>/timeline.json` does, never from `/` and"
                " never above it [path-outside-projects]",
            ),
        ],
    )
    async def test_a_path_that_is_no_folder_is_the_routes_refusal(
        self, projects_app: Starlette, recipes: models.Project, path: str, refusal: str
    ) -> None:
        result = await _ask(projects_app, "list_files", {"path": path})

        assert error_text(result) == f"Error executing tool list_files: {refusal}"

    async def test_an_archived_projects_folder_is_listed(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Old camp", state="finished", archived=True)

        result = await _ask(projects_app, "list_files", {"path": camp.slug})

        assert not result.isError
        assert [entry["path"] for entry in result.structuredContent["files"]] == [
            f"{camp.slug}/items/",
            f"{camp.slug}/chat.md",
            f"{camp.slug}/handbook.md",
            f"{camp.slug}/journal.md",
            f"{camp.slug}/plan.json",
            f"{camp.slug}/project.md",
            f"{camp.slug}/timeline.json",
        ]

    async def test_the_tool_takes_no_environment(
        self, projects_app: Starlette, gated_routes: ApiRoutes
    ) -> None:
        result = await _ask(projects_app, "list_files", {"env": "example-1a2b3c"})

        assert not result.isError
        [(request, _)] = gated_routes.calls
        assert dict(request.url.params) == {"path": ""}
        assert request.headers[ENVIRONMENT_HEADER] == CALLER_ENVIRONMENT


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
class TestFindFiles:
    async def test_the_files_a_glob_matches_are_found_in_path_order(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        recipes: models.Project,
    ) -> None:
        camp = _make(container, name="Old camp", state="finished", archived=True)

        result = await _ask(
            projects_app, "find_files", {"path_pattern": "**/{plan,timeline}.json"}
        )

        assert not result.isError
        assert result.structuredContent == {
            "pattern": "**/{plan,timeline}.json",
            "files": sorted(
                [
                    f"{camp.slug}/plan.json",
                    f"{camp.slug}/timeline.json",
                    f"{recipes.slug}/plan.json",
                    f"{recipes.slug}/timeline.json",
                ]
            ),
            "totalCount": 4,
            "limitHit": False,
        }
        [(request, answer)] = gated_routes.calls
        assert (request.method, request.url.path, dict(request.url.params)) == (
            "GET",
            "/api/projects/tree/matches",
            {"pattern": "**/{plan,timeline}.json"},
        )
        assert answer.status_code == 200

    async def test_the_matches_are_paged_by_offset_and_limit(
        self, projects_app: Starlette, recipes: models.Project
    ) -> None:
        pattern = f"{recipes.slug}/*"

        first, last = await _ask_each(
            projects_app,
            "find_files",
            {"path_pattern": pattern, "limit": 2},
            {"path_pattern": pattern, "offset": 4, "limit": 2},
        )

        assert first.structuredContent == {
            "pattern": pattern,
            "files": [f"{recipes.slug}/chat.md", f"{recipes.slug}/handbook.md"],
            "totalCount": 6,
            "limitHit": True,
        }
        assert last.structuredContent == {
            "pattern": pattern,
            "files": [f"{recipes.slug}/project.md", f"{recipes.slug}/timeline.json"],
            "totalCount": 6,
            "limitHit": False,
        }

    async def test_a_page_is_fifty_files_and_two_hundred_at_most(
        self, token_endpoint: TokenEndpoint
    ) -> None:
        paths = [f"recipe-box/items/{n}-a.md" for n in range(300)]
        app = _canned({"paths": paths}, token_endpoint)

        default, clamped = await _ask_each(
            app,
            "find_files",
            {"path_pattern": "**"},
            {"path_pattern": "**", "limit": 201},
        )

        assert [
            len(page.structuredContent["files"]) for page in (default, clamped)
        ] == [
            50,
            200,
        ]
        assert (
            clamped.structuredContent["totalCount"],
            clamped.structuredContent["limitHit"],
        ) == (300, True)

    @pytest.mark.parametrize(
        ("pattern", "refusal"),
        [
            (
                "**/[ab].md",
                "Invalid glob pattern: character class '[' at index 3 is not"
                " supported (supported: *, **, ?, {a,b}) [validation-error]",
            ),
            (
                "/work/**",
                "Pattern '/work/**' is outside the projects' files: a path runs"
                " from their root, as `<folder>/timeline.json` does, never from"
                " `/` and never above it [path-outside-projects]",
            ),
        ],
    )
    async def test_a_pattern_the_search_does_not_take_is_the_routes_refusal(
        self, projects_app: Starlette, pattern: str, refusal: str
    ) -> None:
        result = await _ask(projects_app, "find_files", {"path_pattern": pattern})

        assert error_text(result) == f"Error executing tool find_files: {refusal}"

    async def test_a_glob_that_matches_nothing_finds_no_file(
        self, projects_app: Starlette, recipes: models.Project
    ) -> None:
        result = await _ask(projects_app, "find_files", {"path_pattern": "*.md"})

        assert result.structuredContent == {
            "pattern": "*.md",
            "files": [],
            "totalCount": 0,
            "limitHit": False,
        }


@pytest.mark.anyio
@pytest.mark.usefixtures("person")
class TestReadFile:
    async def test_a_file_is_read_whole_with_its_lines_numbered(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        recipes: models.Project,
    ) -> None:
        path = f"{recipes.slug}/timeline.json"
        rendering = container.view_service().timeline(recipes)

        result = await _ask(projects_app, "read_file", {"path": path})

        assert not result.isError
        lines = rendering.text.splitlines()
        assert result.structuredContent == {
            "content": _numbered(lines),
            "sha256": rendering.hash,
            "totalCount": len(lines),
            "limitHit": False,
            "lineCut": False,
        }
        [(request, answer)] = gated_routes.calls
        assert (request.method, request.url.path, dict(request.url.params)) == (
            "GET",
            "/api/projects/tree/text",
            {"path": path},
        )
        assert answer.status_code == 200

    async def test_a_range_and_a_tail_read_their_lines(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        recipes: models.Project,
    ) -> None:
        path = f"{recipes.slug}/timeline.json"
        lines = container.view_service().timeline(recipes).text.splitlines()

        ranged, tail = await _ask_each(
            projects_app,
            "read_file",
            {"path": path, "start_line": 3, "end_line": 5},
            {"path": path, "tail_lines": 2},
        )

        assert ranged.structuredContent["content"] == _numbered(lines[2:5], 3)
        assert tail.structuredContent["content"] == _numbered(
            lines[-2:], len(lines) - 1
        )
        assert [dict(request.url.params) for request, _ in gated_routes.calls] == [
            {"path": path, "start_line": "3", "end_line": "5"},
            {"path": path, "tail_lines": "2"},
        ]

    async def test_a_long_file_is_cut_at_the_line_limit(
        self,
        projects_app: Starlette,
        container: ServiceContainer,
        session: DbSession,
        recipes: models.Project,
    ) -> None:
        lines = [f"line {n}" for n in range(1, 2502)]
        container.attachment_store().put(
            Attachment(
                project_id=recipes.id,
                batch=1,
                title="The log",
                filename="log.txt",
                content_type="text/plain",
                source_code=AttachmentSource.DRAFT,
                copied_at=datetime.now(UTC),
            ),
            "".join(f"{line}\n" for line in lines).encode(),
        )
        session.commit()
        path = f"{recipes.slug}/attachments/1/log.txt"

        ranged, tail = await _ask_each(
            projects_app,
            "read_file",
            {"path": path, "start_line": 1},
            {"path": path, "tail_lines": 2501},
        )

        assert ranged.structuredContent | {"sha256": ""} == {
            "content": _numbered(lines[:2000]),
            "sha256": "",
            "totalCount": 2501,
            "limitHit": True,
            "lineCut": False,
        }
        assert tail.structuredContent["content"] == _numbered(lines[501:], 502)
        assert tail.structuredContent["limitHit"] is True

    @pytest.mark.parametrize(
        ("path", "refusal"),
        [
            (
                "{folder}/attachments/1/badge.png",
                "Cannot read '{folder}/attachments/1/badge.png' because it is not"
                " UTF-8 text, and a read answers text alone [not-text]",
            ),
            (
                "{folder}/items",
                "Cannot read '{folder}/items' because it is a folder, not a file"
                " [not-a-file]",
            ),
            (
                "{folder}/notes.md",
                "File '{folder}/notes.md' was not found [not-found]",
            ),
            (
                "/work/PilotProjects/{folder}/project.md",
                "Path '/work/PilotProjects/{folder}/project.md' is outside the"
                " projects' files: a path runs from their root, as"
                " `<folder>/timeline.json` does, never from `/` and never above it"
                " [path-outside-projects]",
            ),
        ],
    )
    async def test_a_path_that_is_no_text_file_is_the_routes_refusal(
        self, projects_app: Starlette, recipes: models.Project, path: str, refusal: str
    ) -> None:
        result = await _ask(
            projects_app, "read_file", {"path": path.format(folder=recipes.slug)}
        )

        assert error_text(result) == (
            f"Error executing tool read_file: {refusal.format(folder=recipes.slug)}"
        )

    async def test_a_link_reads_the_file_that_holds_what_it_names(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        recipes: models.Project,
        test_settings: Settings,
    ) -> None:
        """F185.5: a link's draft folder naming its project after Create too."""
        link = f"{test_settings.baseurl}/projects/draft-{recipes.number}/project"
        path = f"{recipes.slug}/project.md"

        by_link, by_path = await _ask_each(
            projects_app, "read_file", {"path": link}, {"path": path}
        )

        assert not by_link.isError, by_link
        assert by_link.structuredContent == by_path.structuredContent
        assert [dict(request.url.params) for request, _ in gated_routes.calls] == [
            {"path": link},
            {"path": path},
        ]

    @pytest.mark.parametrize(
        ("path", "refusal"),
        [
            (
                "",
                "Cannot read '{link}' because it names the project `{folder}`,"
                " 'Recipe box', not a file of it [not-a-file]",
            ),
            (
                "/items/99",
                "Link '{link}' names nothing of the projects Pilot manages [not-found]",
            ),
        ],
        ids=["the-project", "nothing"],
    )
    async def test_a_link_that_names_no_file_is_the_routes_refusal(
        self,
        projects_app: Starlette,
        recipes: models.Project,
        test_settings: Settings,
        path: str,
        refusal: str,
    ) -> None:
        link = f"{test_settings.baseurl}/projects/{recipes.slug}{path}"

        result = await _ask(projects_app, "read_file", {"path": link})

        assert error_text(result) == (
            "Error executing tool read_file:"
            f" {refusal.format(link=link, folder=recipes.slug)}"
        )

    async def test_a_tail_with_a_range_is_the_routes_refusal(
        self, projects_app: Starlette
    ) -> None:
        result = await _ask(
            projects_app,
            "read_file",
            {"path": "reference.json", "start_line": 1, "tail_lines": 2},
        )

        assert error_text(result) == (
            "Error executing tool read_file: Pass either `tail_lines` or"
            " `start_line` and `end_line`, not both: a tail is the file's last"
            " lines, a range the lines between two numbers"
        )

    async def test_an_archived_projects_file_is_read(
        self, projects_app: Starlette, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Old camp", state="finished", archived=True)
        path = f"{camp.slug}/project.md"

        result = await _ask(projects_app, "read_file", {"path": path})

        assert not result.isError
        assert result.structuredContent["sha256"] == (
            container.tree_read_service().text(path, None, None, None).sha256
        )

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"path": ""},
            {"path": "reference.json", "start_line": 0},
            {"path": "reference.json", "end_line": 0},
            {"path": "reference.json", "tail_lines": 0},
        ],
    )
    async def test_an_argument_out_of_its_values_is_refused_before_any_call(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "read_file", arguments)

        assert result.isError
        assert gated_routes.calls == []
