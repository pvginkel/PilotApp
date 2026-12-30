"""The tools on the projects' files."""

import hashlib
from typing import Any

import pytest

from tests.support.agent import Agent
from tests.support.fleet import Fleet

_LINES = [f"line {number}" for number in range(1, 2502)]

THE_LOG = "".join(f"{line}\n" for line in _LINES).encode()
"""A text that has more lines than a read of a part of it gives."""

ON_ONE_LINE = b"a" * 140_000 + b"\nthe end"
"""A text whose first line alone is more than a read gives."""

THE_BADGE = b"\x89PNG\r\n\x1a\n"
"""What is no text."""


@pytest.fixture(scope="module")
def folder(fleet: Fleet) -> str:
    """A folder with the three of them, and an empty file."""
    return fleet.folder_of(
        {
            "badge.png": THE_BADGE,
            "log.txt": THE_LOG,
            "nothing.txt": b"",
            "one-line.txt": ON_ONE_LINE,
        }
    )


@pytest.fixture(scope="module")
def crowded(fleet: Fleet) -> str:
    """A folder with more files than any page has."""
    return fleet.folder_of({f"{number:04}.txt": b"x" for number in range(1001)})


def _numbered(lines: list[str], first: int = 1) -> str:
    return "".join(f"{number}: {line}\n" for number, line in enumerate(lines, first))


class TestListFiles:
    def test_a_folder_has_its_folders_and_then_its_files(
        self, agent: Agent, folder: str
    ) -> None:
        project = folder.partition("/")[0]

        assert agent.answer("list_files", path=project) == {
            "files": [
                {"path": f"{project}/attachments/", "isDirectory": True},
                {"path": f"{project}/items/", "isDirectory": True},
                {"path": f"{project}/chat.md", "isDirectory": False},
                {"path": f"{project}/handbook.md", "isDirectory": False},
                {"path": f"{project}/journal.md", "isDirectory": False},
                {"path": f"{project}/plan.json", "isDirectory": False},
                {"path": f"{project}/project.md", "isDirectory": False},
                {"path": f"{project}/timeline.json", "isDirectory": False},
            ],
            "totalCount": 8,
            "limitHit": False,
        }

    def test_the_root_without_a_path(self, agent: Agent, folder: str) -> None:
        project = folder.partition("/")[0]

        listed = agent.answer("list_files", limit=1000)["files"]

        assert {"path": f"{project}/", "isDirectory": True} in listed
        assert listed[-1] == {"path": "reference.json", "isDirectory": False}

    def test_a_page_of_it(self, agent: Agent, folder: str) -> None:
        page = agent.answer("list_files", path=f"{folder}/", offset=1, limit=2)

        assert page == {
            "files": [
                {"path": f"{folder}/log.txt", "isDirectory": False},
                {"path": f"{folder}/nothing.txt", "isDirectory": False},
            ],
            "totalCount": 4,
            "limitHit": True,
        }

    def test_a_page_has_a_hundred_and_a_thousand_at_most(
        self, agent: Agent, crowded: str
    ) -> None:
        pages = [
            agent.answer("list_files", path=crowded, **asked)
            for asked in ({}, {"limit": 1001})
        ]

        assert [len(page["files"]) for page in pages] == [100, 1000]
        assert [page["totalCount"] for page in pages] == [1001, 1001]
        assert all(page["limitHit"] for page in pages)

    @pytest.mark.parametrize(
        ("path", "refusal"),
        [
            ("the-lighthouse", "Folder 'the-lighthouse' was not found [not-found]"),
            (
                "reference.json",
                "Cannot list 'reference.json' because it is a file, not a folder"
                " [not-a-directory]",
            ),
            (
                "/work",
                "Path '/work' is outside the projects' files: a path runs from their"
                " root, as `<folder>/timeline.json` does, never from `/` and never"
                " above it [path-outside-projects]",
            ),
        ],
    )
    def test_what_is_no_folder_is_refused_in_projects_words(
        self, agent: Agent, path: str, refusal: str
    ) -> None:
        assert agent.error("list_files", path=path) == refusal


class TestFindFiles:
    def test_those_that_a_pattern_matches(self, agent: Agent, folder: str) -> None:
        pattern = f"{folder}/{{log,one-*}}.txt"

        assert agent.answer("find_files", path_pattern=pattern) == {
            "pattern": pattern,
            "files": [f"{folder}/log.txt", f"{folder}/one-line.txt"],
            "totalCount": 2,
            "limitHit": False,
        }

    def test_a_page_of_them(self, agent: Agent, folder: str) -> None:
        pattern = f"{folder}/*"

        page = agent.answer("find_files", path_pattern=pattern, offset=1, limit=2)

        assert page == {
            "pattern": pattern,
            "files": [f"{folder}/log.txt", f"{folder}/nothing.txt"],
            "totalCount": 4,
            "limitHit": True,
        }

    def test_a_page_has_fifty_and_two_hundred_at_most(
        self, agent: Agent, crowded: str
    ) -> None:
        pages = [
            agent.answer("find_files", path_pattern=f"{crowded}/*", **asked)
            for asked in ({}, {"limit": 201})
        ]

        assert [len(page["files"]) for page in pages] == [50, 200]
        assert [page["totalCount"] for page in pages] == [1001, 1001]
        assert all(page["limitHit"] for page in pages)

    def test_a_pattern_that_is_none_is_refused_in_projects_words(
        self, agent: Agent
    ) -> None:
        assert agent.error("find_files", path_pattern="**/[ab].md") == (
            "Invalid glob pattern: character class '[' at index 3 is not supported"
            " (supported: *, **, ?, {a,b}) [validation-error]"
        )


class TestReadFile:
    @pytest.mark.parametrize(
        ("asked", "read"),
        [
            (
                {"start_line": 3, "end_line": 5},
                {"content": _numbered(_LINES[2:5], 3), "limitHit": False},
            ),
            ({"end_line": 2}, {"content": _numbered(_LINES[:2]), "limitHit": False}),
            (
                {"tail_lines": 2},
                {"content": _numbered(_LINES[-2:], 2500), "limitHit": False},
            ),
            (
                {"start_line": 1},
                {"content": _numbered(_LINES[:2000]), "limitHit": True},
            ),
            (
                {"tail_lines": 2501},
                {"content": _numbered(_LINES[501:], 502), "limitHit": True},
            ),
            ({}, {"content": _numbered(_LINES), "limitHit": False}),
        ],
        ids=["a range", "to a line", "a tail", "a cut range", "a cut tail", "whole"],
    )
    def test_its_lines_come_with_their_numbers_in_the_file(
        self, agent: Agent, folder: str, asked: dict[str, int], read: dict[str, Any]
    ) -> None:
        assert agent.answer("read_file", path=f"{folder}/log.txt", **asked) == {
            **read,
            "sha256": hashlib.sha256(THE_LOG).hexdigest(),
            "totalCount": 2501,
            "lineCut": False,
        }

    def test_an_empty_file(self, agent: Agent, folder: str) -> None:
        assert agent.answer("read_file", path=f"{folder}/nothing.txt") == {
            "content": "",
            "sha256": hashlib.sha256(b"").hexdigest(),
            "totalCount": 0,
            "limitHit": False,
            "lineCut": False,
        }

    def test_a_line_that_is_too_long_comes_cut(self, agent: Agent, folder: str) -> None:
        read = agent.answer("read_file", path=f"{folder}/one-line.txt", start_line=1)

        assert read["content"].startswith("1: aaaa")
        assert read["content"].endswith("aaaa\n")
        assert len(read["content"]) == 128 * 1024
        assert (read["totalCount"], read["limitHit"], read["lineCut"]) == (
            2,
            True,
            True,
        )

    def test_a_link_reads_the_file_that_has_what_it_names(
        self, agent: Agent, folder: str
    ) -> None:
        project = folder.partition("/")[0]
        link = f"https://pilot.example.com/projects/{project}/project"

        assert agent.answer("read_file", path=link) == agent.answer(
            "read_file", path=f"{project}/project.md"
        )

    @pytest.mark.parametrize(
        ("path", "refusal"),
        [
            (
                "{folder}/badge.png",
                "Cannot read '{folder}/badge.png' because it is not UTF-8 text, and a"
                " read answers text alone [not-text]",
            ),
            (
                "{folder}",
                "Cannot read '{folder}' because it is a folder, not a file"
                " [not-a-file]",
            ),
            (
                "{folder}/notes.md",
                "File '{folder}/notes.md' was not found [not-found]",
            ),
        ],
    )
    def test_what_is_no_text_is_refused_in_projects_words(
        self, agent: Agent, folder: str, path: str, refusal: str
    ) -> None:
        said = agent.error("read_file", path=path.format(folder=folder))

        assert said == refusal.format(folder=folder)


@pytest.mark.parametrize(
    ("tool", "wrong"),
    [
        ("list_files", {"limit": 0}),
        ("list_files", {"offset": -1}),
        ("find_files", {}),
        ("find_files", {"path_pattern": ""}),
        ("find_files", {"path_pattern": "**", "limit": 0}),
        ("read_file", {}),
        ("read_file", {"path": ""}),
        ("read_file", {"path": "a.md", "start_line": 0}),
        ("read_file", {"path": "a.md", "end_line": 0}),
        ("read_file", {"path": "a.md", "tail_lines": 0}),
    ],
)
def test_a_wrong_argument_is_refused_without_a_call(
    alone: Agent, tool: str, wrong: dict[str, Any]
) -> None:
    assert alone.error(tool, **wrong).startswith(
        f"1 validation error for {tool}Arguments"
    )
