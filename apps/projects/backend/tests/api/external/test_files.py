"""The projects' files as a service reads them, beside what the old set of tools says of the
same ones."""

import hashlib
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app.models import User
from app.services.container import ServiceContainer
from app.services.tree_read_service import READ_MAX_BYTES, READ_MAX_LINES
from pilot_mcp.api_projects import FileEntry, FileListing, FileText, FoundFiles
from tests.api.external.support import (
    NOBODY,
    answer_of,
    answered,
    old_tools,
    refused,
)
from tests.api.projects.support import BASE_URL
from tests.services.tree_read_service.support import _keep
from tests.support.core import RunningCore
from tests.support.working_on import Camp

FILES = "/api/projects/files"
MATCHES = f"{FILES}/matches"
TEXT = f"{FILES}/text"

LAKE = "# The lake\n\nIt froze over.\n"

WIDE = "é" * 100_000
"""A line that is over the limit of bytes alone."""

KEPT = {
    "ten.txt": "".join(f"line {number}\n" for number in range(1, 11)),
    "odd.txt": "3: a number of its own\n\n\ttabbed \r\nno newline after it",
    "empty.txt": "",
    "long.txt": "".join(f"{number}\n" for number in range(1, READ_MAX_LINES + 501)),
    "wide.txt": f"{'x' * 999}\n" * 200,
    "one.txt": f"first\n{WIDE}z\nlast\n",
}
"""What the files hold that the reads here are of."""


@pytest.fixture
def camp(container: ServiceContainer, session: Session, person: User) -> Camp:
    """A project with a notice, a work item and the files of `KEPT`."""
    camp = Camp(container, session)
    camp.worker()
    camp.own("notice", "The lake", LAKE)
    for name, text in KEPT.items():
        _keep(container, camp.project, 1, name, text.encode())
    session.commit()
    return camp


def _kept(camp: Camp, name: str) -> str:
    return f"{camp.project.slug}/attachments/1/{name}"


def _numbered(text: dict[str, Any]) -> str:
    """The lines of an answer under their numbers, as the old answer has them."""
    return "".join(
        f"{number}: {line}\n"
        for number, line in enumerate(text["lines"], text["first_line"])
    )


class TestListFiles:
    def test_the_root_and_a_folder(self, client: FlaskClient, camp: Camp) -> None:
        at = camp.project.slug

        assert answered(client, FILES) == {
            "entries": [
                {"path": f"{at}/", "is_folder": True},
                {"path": "reference.json", "is_folder": False},
            ]
        }
        # Folders first.
        assert [
            (entry["path"], entry["is_folder"])
            for entry in answered(client, FILES, path=at)["entries"]
        ][:3] == [
            (f"{at}/attachments/", True),
            (f"{at}/items/", True),
            (f"{at}/chat.md", False),
        ]

    @pytest.mark.parametrize("path", ["", "{at}", "{at}/items/"])
    def test_all_that_the_old_tool_says_can_be_said_from_it(
        self, client: FlaskClient, core: RunningCore, camp: Camp, path: str
    ) -> None:
        path = path.format(at=camp.project.slug)
        todays = answer_of(old_tools(client, core).list_files(NOBODY, path, 0, 100))

        entries = answered(client, FILES, path=path)["entries"]

        assert todays == FileListing(
            files=[
                FileEntry(path=entry["path"], is_directory=entry["is_folder"])
                for entry in entries
            ],
            total_count=len(entries),
            limit_hit=False,
        )
        assert entries

    @pytest.mark.parametrize(
        ("path", "refusal"),
        [
            (
                "bike-log",
                (
                    404,
                    "RECORD_NOT_FOUND",
                    "Folder 'bike-log' was not found [not-found]",
                ),
            ),
            (
                "reference.json",
                (
                    409,
                    "INVALID_OPERATION",
                    "Cannot list 'reference.json' because it is a file, not a folder"
                    " [not-a-directory]",
                ),
            ),
            (
                "../work",
                (
                    400,
                    "VALIDATION_FAILED",
                    "Path '../work' is outside the projects' files: a path runs from"
                    " their root, as `<folder>/timeline.json` does, never from `/` and"
                    " never above it [path-outside-projects]",
                ),
            ),
        ],
    )
    def test_what_is_refused_in_the_words_of_today(
        self,
        client: FlaskClient,
        camp: Camp,
        path: str,
        refusal: tuple[int, str, str],
    ) -> None:
        assert refused(client, FILES, path=path) == refusal


class TestFindFiles:
    def test_all_that_the_old_tool_says_can_be_said_from_it(
        self, client: FlaskClient, core: RunningCore, camp: Camp
    ) -> None:
        pattern = "**/*.json"
        todays = answer_of(old_tools(client, core).find_files(NOBODY, pattern, 0, 100))

        paths = answered(client, MATCHES, pattern=pattern)["paths"]

        assert paths == [
            f"{camp.project.slug}/plan.json",
            f"{camp.project.slug}/timeline.json",
            "reference.json",
        ]
        assert todays == FoundFiles(
            pattern=pattern, files=paths, total_count=3, limit_hit=False
        )

    def test_where_none_matches(self, client: FlaskClient, camp: Camp) -> None:
        assert answered(client, MATCHES, pattern="*.pdf") == {"paths": []}

    @pytest.mark.parametrize(
        ("asked", "words"),
        [
            ({}, "pattern: Field required"),
            ({"pattern": ""}, "pattern: String should have at least 1 character"),
            (
                {"pattern": "/work/**"},
                "Pattern '/work/**' is outside the projects' files: a path runs from"
                " their root, as `<folder>/timeline.json` does, never from `/` and never"
                " above it [path-outside-projects]",
            ),
        ],
    )
    def test_a_pattern_that_it_does_not_take(
        self, client: FlaskClient, asked: dict[str, str], words: str
    ) -> None:
        assert refused(client, MATCHES, **asked) == (400, "VALIDATION_FAILED", words)


class TestReadFile:
    def test_its_lines_are_as_they_stand_in_it(
        self, client: FlaskClient, camp: Camp
    ) -> None:
        raw = KEPT["odd.txt"].encode()

        assert answered(client, TEXT, path=_kept(camp, "odd.txt")) == {
            "lines": [
                "3: a number of its own",
                "",
                "\ttabbed \r",
                "no newline after it",
            ],
            "first_line": 1,
            "total_lines": 4,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "cut": False,
            "line_cut": False,
        }

    @pytest.mark.parametrize(
        ("name", "asked", "first", "cuts"),
        [
            pytest.param("ten.txt", {}, 1, (False, False), id="whole"),
            pytest.param("odd.txt", {}, 1, (False, False), id="no newline at its end"),
            pytest.param("empty.txt", {}, 1, (False, False), id="empty"),
            pytest.param(
                "empty.txt", {"tail_lines": 3}, 1, (False, False), id="empty's tail"
            ),
            pytest.param("long.txt", {}, 1, (False, False), id="whole and long"),
            pytest.param(
                "ten.txt",
                {"start_line": 3, "end_line": 5},
                3,
                (False, False),
                id="a range",
            ),
            pytest.param(
                "ten.txt", {"end_line": 4}, 1, (False, False), id="a range's end alone"
            ),
            pytest.param(
                "ten.txt", {"start_line": 11}, 11, (False, False), id="past its end"
            ),
            pytest.param("ten.txt", {"tail_lines": 3}, 8, (False, False), id="a tail"),
            pytest.param(
                "long.txt",
                {"start_line": 101},
                101,
                (True, False),
                id="a range over the lines",
            ),
            pytest.param(
                "long.txt",
                {"tail_lines": 2400},
                501,
                (True, False),
                id="a tail over the lines",
            ),
            pytest.param(
                "wide.txt",
                {"start_line": 1},
                1,
                (True, False),
                id="a range over the bytes",
            ),
            pytest.param(
                "wide.txt",
                {"tail_lines": 200},
                71,
                (True, False),
                id="a tail over the bytes",
            ),
            pytest.param(
                "one.txt",
                {"start_line": 2, "end_line": 3},
                2,
                (True, True),
                id="a line over the bytes",
            ),
            pytest.param(
                "one.txt",
                {"start_line": 1, "end_line": 3},
                1,
                (True, False),
                id="up to a line over the bytes",
            ),
        ],
    )
    def test_todays_numbered_lines_from_it_character_for_character(
        self,
        client: FlaskClient,
        core: RunningCore,
        camp: Camp,
        name: str,
        asked: dict[str, int],
        first: int,
        cuts: tuple[bool, bool],
    ) -> None:
        path = _kept(camp, name)
        lines = {"start_line": None, "end_line": None, "tail_lines": None} | asked
        todays = answer_of(old_tools(client, core).read_file(NOBODY, path, **lines))

        text = answered(client, TEXT, path=path, **asked)

        assert todays == FileText(
            content=_numbered(text),
            sha256=text["sha256"],
            total_count=text["total_lines"],
            limit_hit=text["cut"],
            line_cut=text["line_cut"],
        )
        assert (text["first_line"], (text["cut"], text["line_cut"])) == (first, cuts)

    def test_a_tail_that_ends_in_a_line_over_the_bytes_keeps_its_end(
        self, client: FlaskClient, core: RunningCore, camp: Camp
    ) -> None:
        path = _kept(camp, "last.txt")
        _keep(camp.container, camp.project, 1, "last.txt", f"a\n{WIDE}z".encode())
        camp.session.commit()
        todays = answer_of(
            old_tools(client, core).read_file(
                NOBODY, path, start_line=None, end_line=None, tail_lines=2
            )
        )

        text = answered(client, TEXT, path=path, tail_lines=2)

        assert _numbered(text) == todays.content
        assert len(todays.content.encode()) in (READ_MAX_BYTES, READ_MAX_BYTES - 1)
        (line,) = text["lines"]
        assert line.endswith("éz")
        assert (text["first_line"], text["cut"], text["line_cut"]) == (2, True, True)

    @pytest.mark.parametrize(
        ("path", "asked", "refusal"),
        [
            (
                "{at}/notes.md",
                {},
                (
                    404,
                    "RECORD_NOT_FOUND",
                    "File '{at}/notes.md' was not found [not-found]",
                ),
            ),
            (
                "{at}/items",
                {},
                (
                    409,
                    "INVALID_OPERATION",
                    "Cannot read '{at}/items' because it is a folder, not a file"
                    " [not-a-file]",
                ),
            ),
            (
                BASE_URL + "/projects/{at}",
                {},
                (
                    409,
                    "INVALID_OPERATION",
                    f"Cannot read '{BASE_URL}/projects/{{at}}' because it names the"
                    " project `{at}`, 'Camp', not a file of it [not-a-file]",
                ),
            ),
            (
                BASE_URL + "/projects/{at}/items/99",
                {},
                (
                    404,
                    "RECORD_NOT_FOUND",
                    f"Link '{BASE_URL}/projects/{{at}}/items/99' names nothing of the"
                    " projects Pilot manages [not-found]",
                ),
            ),
            (
                "{at}/attachments/1/wide.txt",
                {},
                (
                    409,
                    "INVALID_OPERATION",
                    "Cannot read '{at}/attachments/1/wide.txt' whole because it is"
                    " 200000 bytes and 200 lines, over the 131072-byte (128 KB) limit"
                    " of a whole read: ask for a line range with `start_line` and"
                    " `end_line`, or the last lines with `tail_lines`; either answers"
                    " at most 2000 lines and 128 KB [file-too-large]",
                ),
            ),
            (
                "reference.json",
                {"start_line": 1, "tail_lines": 2},
                (
                    400,
                    "VALIDATION_FAILED",
                    "Pass either `tail_lines` or `start_line` and `end_line`, not both:"
                    " a tail is the file's last lines, a range the lines between two"
                    " numbers",
                ),
            ),
            (
                "reference.json",
                {"start_line": 0},
                (
                    400,
                    "VALIDATION_FAILED",
                    "start_line: Input should be greater than or equal to 1",
                ),
            ),
            (
                "",
                {"tail_lines": "all"},
                (
                    400,
                    "VALIDATION_FAILED",
                    "path: String should have at least 1 character; tail_lines: Input"
                    " should be a valid integer, unable to parse string as an integer",
                ),
            ),
        ],
    )
    def test_what_is_refused_in_the_words_of_today(
        self,
        client: FlaskClient,
        camp: Camp,
        path: str,
        asked: dict[str, Any],
        refusal: tuple[int, str, str],
    ) -> None:
        at = camp.project.slug
        status, code, words = refusal

        assert refused(client, TEXT, path=path.format(at=at), **asked) == (
            status,
            code,
            words.format(at=at),
        )

    def test_what_is_no_text(self, client: FlaskClient, camp: Camp) -> None:
        path = _kept(camp, "badge.png")
        _keep(camp.container, camp.project, 1, "badge.png", b"\x89PNG\r\n\x1a\n")
        camp.session.commit()

        assert refused(client, TEXT, path=path) == (
            409,
            "INVALID_OPERATION",
            f"Cannot read '{path}' because it is not UTF-8 text, and a read answers text"
            " alone [not-text]",
        )


class TestWhatTheyGive:
    def test_it_names_the_files_to_the_next_call(
        self, client: FlaskClient, camp: Camp
    ) -> None:
        """A folder's entry to the list again, and each file's path to the read."""
        seen: dict[str, Any] = {}
        folders = [""]
        while folders:
            for entry in answered(client, FILES, path=folders.pop())["entries"]:
                if entry["is_folder"]:
                    folders.append(entry["path"])
                else:
                    text = answered(client, TEXT, path=entry["path"], tail_lines=1)
                    seen[entry["path"]] = text["total_lines"]

        assert sorted(seen) == answered(client, MATCHES, pattern="**")["paths"]
        assert seen[_kept(camp, "ten.txt")] == 10

    def test_an_items_path_and_its_link_read_its_file(
        self, client: FlaskClient, camp: Camp
    ) -> None:
        items = answered(client, "/api/projects/project-items", project=camp.project.id)
        (lake,) = (each for each in items["items"] if each["kind"] == "notice")

        by_path = answered(client, TEXT, path=lake["path"])

        assert by_path["lines"][-3:] == LAKE.splitlines()
        assert answered(client, TEXT, path=lake["link"]) == by_path

    @pytest.mark.parametrize(
        ("address", "asked"),
        [(FILES, {}), (MATCHES, {"pattern": "**"}), (TEXT, {"path": "reference.json"})],
    )
    def test_two_services_get_the_same(
        self,
        oidc_client: FlaskClient,
        core: RunningCore,
        camp: Camp,
        service_user: User,
        address: str,
        asked: dict[str, str],
    ) -> None:
        """One of them with no User that stands for it."""
        camp.session.commit()

        fleets, ferrys = (
            oidc_client.get(
                address,
                query_string=asked,
                headers={"Authorization": f"Bearer {core.service_token(service)}"},
            )
            for service in ("subject-fleet", "the-ferry")
        )

        assert fleets.status_code == 200
        assert fleets.get_json() == ferrys.get_json()
