"""What `pilot-projects` reads that no screen does (F150.5, F150.8): the tree's files read as text, KubeCoder's fleet adapter's reads one for one."""

import hashlib
import json
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Item, Project, User
from app.services.container import ServiceContainer
from app.services.tree_read_service import READ_MAX_BYTES, READ_MAX_LINES, TreeText
from tests.services.tree_read_service.support import _keep
from tests.support.adoption import adopted_project
from tests.support.statements import sent


def _numbered(first: int, last: int, line: str = "line {n}") -> str:
    return "".join(f"{n}: {line.format(n=n)}\n" for n in range(first, last + 1))


def _read(text: TreeText) -> tuple[str, str, int, bool, bool]:
    """A read, its lines under their numbers."""
    return text.numbered, text.sha256, text.total_count, text.limit_hit, text.line_cut


@pytest.mark.usefixtures("badges")
class TestTreeReadServiceText:
    def test_a_file_is_read_whole_with_its_lines_numbered(
        self, container: ServiceContainer
    ) -> None:
        text = container.tree_read_service().text(
            "badge-colours/project.md", None, None, None
        )

        assert text.numbered == "1: # Badges\n2: Blue or green.\n"
        assert text == TreeText(
            lines=("# Badges", "Blue or green."),
            first=1,
            sha256=hashlib.sha256(b"# Badges\nBlue or green.\n").hexdigest(),
            total_count=2,
            limit_hit=False,
            line_cut=False,
        )

    def test_a_view_is_read_as_it_is_rendered(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        rendering = container.view_service().timeline(badges)

        text = container.tree_read_service().text(
            "./badge-colours//timeline.json", None, None, None
        )

        assert text.sha256 == rendering.hash
        assert text.total_count == rendering.text.count("\n")
        assert text.numbered.startswith('1: {\n2:   "readonly": ')

    def test_the_reference_is_read_at_the_root(
        self, container: ServiceContainer
    ) -> None:
        text = container.tree_read_service().text("reference.json", None, None, None)

        assert text.sha256 == container.view_service().reference().hash

    def test_a_last_line_without_its_newline_is_a_line(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        _keep(container, badges, 1, "notes.txt", b"one\n\ntwo")

        text = container.tree_read_service().text(
            "badge-colours/attachments/1/notes.txt", None, None, None
        )

        assert (text.numbered, text.total_count) == ("1: one\n2: \n3: two\n", 3)

    def test_an_empty_file_has_no_line(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        _keep(container, badges, 1, "empty.txt", b"")
        read = container.tree_read_service()
        path = "badge-colours/attachments/1/empty.txt"

        assert read.text(path, None, None, None) == TreeText(
            (), 1, hashlib.sha256(b"").hexdigest(), 0, False, False
        )
        assert read.text(path, None, None, 5).numbered == ""
        assert read.text(path, 1, 5, None).numbered == ""

    @pytest.mark.parametrize(
        ("start", "end", "content"),
        [
            (2, 4, _numbered(2, 4)),
            (9, None, _numbered(9, 10)),
            (None, 2, _numbered(1, 2)),
            pytest.param(8, 50, _numbered(8, 10), id="an-end-past-the-file"),
            pytest.param(11, None, "", id="a-start-past-the-file"),
            pytest.param(5, 3, "", id="an-end-before-its-start"),
        ],
    )
    def test_a_range_is_its_lines_under_the_files_numbers(
        self,
        container: ServiceContainer,
        badges: Project,
        start: int | None,
        end: int | None,
        content: str,
    ) -> None:
        raw = "".join(f"line {n}\n" for n in range(1, 11)).encode()
        _keep(container, badges, 1, "ten.txt", raw)

        text = container.tree_read_service().text(
            "badge-colours/attachments/1/ten.txt", start, end, None
        )

        assert _read(text) == (
            content,
            hashlib.sha256(raw).hexdigest(),
            10,
            False,
            False,
        )

    @pytest.mark.parametrize(
        ("asked", "first", "lines"),
        [
            pytest.param((None, None, None), 1, ["a: b", "\t2: c \r", ""], id="whole"),
            pytest.param((2, 2, None), 2, ["\t2: c \r"], id="a-range"),
            pytest.param((None, None, 2), 2, ["\t2: c \r", ""], id="a-tail"),
            pytest.param((7, None, None), 7, [], id="a-start-past-the-file"),
        ],
    )
    def test_the_lines_are_as_they_stand_in_the_file_from_their_first(
        self,
        container: ServiceContainer,
        badges: Project,
        asked: tuple[int | None, int | None, int | None],
        first: int,
        lines: list[str],
    ) -> None:
        _keep(container, badges, 1, "odd.txt", b"a: b\n\t2: c \r\n\n")

        text = container.tree_read_service().text(
            "badge-colours/attachments/1/odd.txt", *asked
        )

        assert (text.first, list(text.lines)) == (first, lines)

    @pytest.mark.parametrize(
        ("tail", "content"),
        [(3, _numbered(8, 10)), (10, _numbered(1, 10)), (40, _numbered(1, 10))],
    )
    def test_a_tail_is_the_files_last_lines(
        self, container: ServiceContainer, badges: Project, tail: int, content: str
    ) -> None:
        _keep(
            container,
            badges,
            1,
            "ten.txt",
            "".join(f"line {n}\n" for n in range(1, 11)).encode(),
        )

        text = container.tree_read_service().text(
            "badge-colours/attachments/1/ten.txt", None, None, tail
        )

        assert (text.numbered, text.limit_hit, text.line_cut) == (content, False, False)

    def test_a_range_and_a_tail_are_cut_at_the_line_limit(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        lines = READ_MAX_LINES + 500
        _keep(
            container,
            badges,
            1,
            "long.txt",
            "".join(f"line {n}\n" for n in range(1, lines + 1)).encode(),
        )
        read = container.tree_read_service()
        path = "badge-colours/attachments/1/long.txt"

        whole = read.text(path, None, None, None)
        ranged = read.text(path, 101, None, None)
        tail = read.text(path, None, None, lines)

        assert (whole.numbered, whole.limit_hit) == (_numbered(1, lines), False)
        assert _read(ranged) == (
            _numbered(101, 100 + READ_MAX_LINES),
            whole.sha256,
            lines,
            True,
            False,
        )
        assert _read(tail) == (_numbered(501, lines), whole.sha256, lines, True, False)

    def test_a_file_over_the_byte_limit_is_read_by_a_range_or_a_tail_alone(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        line = "x" * 999
        raw = (f"{line}\n" * 200).encode()
        _keep(container, badges, 1, "wide.txt", raw)
        read = container.tree_read_service()
        path = "badge-colours/attachments/1/wide.txt"
        # A numbered line is its number, a colon, a space, and its 1000 bytes.
        fitting = [n for n in range(1, 201) if 1004 * 9 + 1005 * (n - 9) <= 131072]

        with pytest.raises(InvalidOperationException) as raised:
            read.text(path, None, None, None)
        ranged = read.text(path, 1, None, None)
        tail = read.text(path, None, None, 200)

        assert raised.value.message == (
            f"Cannot read '{path}' whole because it is 200000 bytes and 200 lines,"
            " over the 131072-byte (128 KB) limit of a whole read: ask for a line"
            " range with `start_line` and `end_line`, or the last lines with"
            " `tail_lines`; either answers at most 2000 lines and 128 KB"
            " [file-too-large]"
        )
        assert _read(ranged) == (
            "".join(f"{n}: {line}\n" for n in fitting),
            hashlib.sha256(raw).hexdigest(),
            200,
            True,
            False,
        )
        assert len(ranged.numbered.encode()) <= READ_MAX_BYTES
        assert tail.numbered.startswith("71: x") and tail.numbered.endswith("x\n")
        assert (len(tail.numbered.encode()) <= READ_MAX_BYTES, tail.limit_hit) == (
            True,
            True,
        )

    def test_a_line_over_the_byte_limit_on_its_own_comes_back_cut(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        wide = "é" * 100_000
        _keep(container, badges, 1, "one.txt", f"first\n{wide}z\nlast\n".encode())
        read = container.tree_read_service()
        path = "badge-colours/attachments/1/one.txt"
        kept = (READ_MAX_BYTES - len("2: \n")) // 2

        ranged = read.text(path, 2, 3, None)
        tail = read.text(path, None, None, 2)
        before = read.text(path, 1, 2, None)

        assert ranged.numbered == f"2: {'é' * kept}\n"
        assert (ranged.limit_hit, ranged.line_cut, ranged.total_count) == (
            True,
            True,
            3,
        )
        assert (tail.numbered, tail.limit_hit, tail.line_cut) == (
            "3: last\n",
            True,
            False,
        )
        assert read.text(path, None, None, 1).numbered == "3: last\n"
        assert (before.numbered, before.limit_hit, before.line_cut) == (
            "1: first\n",
            True,
            False,
        )
        cut = read.text(path, None, 2, None)
        assert (cut.numbered, cut.line_cut) == ("1: first\n", False)

    def test_a_tail_ending_in_a_line_over_the_limit_keeps_the_lines_end(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        wide = "a" + "é" * 100_000 + "z"
        _keep(container, badges, 1, "one.txt", f"first\n{wide}\n".encode())
        kept = (READ_MAX_BYTES - len("2: \n") - 1) // 2

        tail = container.tree_read_service().text(
            "badge-colours/attachments/1/one.txt", None, None, 2
        )

        assert tail.numbered == f"2: {'é' * kept}z\n"
        assert (tail.limit_hit, tail.line_cut) == (True, True)

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param(b"\xff\xfe\x00a", id="not-utf-8"),
            pytest.param(b"\x89PNG\r\n\x1a\n", id="an-image"),
            pytest.param(b"text\x00more\n", id="a-nul-byte"),
        ],
    )
    @pytest.mark.parametrize(
        "lines", [(None, None, None), (1, 2, None), (None, None, 3)]
    )
    def test_a_file_that_is_not_text_is_refused(
        self,
        container: ServiceContainer,
        badges: Project,
        content: bytes,
        lines: tuple[int | None, int | None, int | None],
    ) -> None:
        _keep(container, badges, 1, "badge.png", content)

        with pytest.raises(InvalidOperationException) as raised:
            container.tree_read_service().text(
                "badge-colours/attachments/1/badge.png", *lines
            )

        assert raised.value.message == (
            "Cannot read 'badge-colours/attachments/1/badge.png' because it is not"
            " UTF-8 text, and a read answers text alone [not-text]"
        )

    @pytest.mark.parametrize(
        "path", ["badge-colours", "badge-colours/items/", "", ".", "badge-colours/.."]
    )
    def test_a_directory_is_not_a_file(
        self, container: ServiceContainer, path: str
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.tree_read_service().text(path, None, None, None)

        assert raised.value.message == (
            f"Cannot read {path!r} because it is a folder, not a file [not-a-file]"
        )

    @pytest.mark.parametrize(
        "path",
        [
            "badge-colours/notes.md",
            "badge-colours/items/3-nothing.md",
            "nowhere/project.md",
            "project.md",
            "badge-colours/project.md/x",
            pytest.param(
                "draft-{number}/project.md", id="its-draft-folder-once-opened"
            ),
            pytest.param("reference.json\x00", id="a-nul-in-the-path"),
        ],
    )
    def test_nothing_at_the_path_is_not_found(
        self, container: ServiceContainer, badges: Project, path: str
    ) -> None:
        path = path.format(number=badges.number)

        with pytest.raises(RecordNotFoundException) as raised:
            container.tree_read_service().text(path, None, None, None)

        assert raised.value.message == f"File {path!r} was not found [not-found]"

    def test_an_archived_projects_file_is_read(
        self, session: DbSession, container: ServiceContainer, badges: Project
    ) -> None:
        read = container.tree_read_service()
        before = read.text("badge-colours/project.md", None, None, None)
        badges.archived = True
        session.flush()

        assert read.text("badge-colours/project.md", None, None, None) == before

    def test_an_adopted_projects_view_is_read(
        self, session: DbSession, container: ServiceContainer, service_user: User
    ) -> None:
        adopted = adopted_project(session, service_user)
        rendering = container.view_service().timeline(adopted)

        text = container.tree_read_service().text(
            f"draft-{adopted.number}/timeline.json", None, None, None
        )

        assert text.sha256 == rendering.hash

    @pytest.mark.parametrize("path", ["/badge-colours/project.md", "../project.md"])
    def test_a_path_that_leaves_the_tree_is_refused(
        self, container: ServiceContainer, path: str
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            container.tree_read_service().text(path, None, None, None)

        assert raised.value.message == (
            f"Path '{path}' is outside the projects' files: a path runs from their"
            " root, as `<folder>/timeline.json` does, never from `/` and never"
            " above it [path-outside-projects]"
        )

    @pytest.mark.parametrize("lines", [(1, None, 5), (None, 9, 5), (2, 9, 5)])
    def test_a_tail_with_a_range_is_refused(
        self, container: ServiceContainer, lines: tuple[int | None, int | None, int]
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            container.tree_read_service().text("badge-colours/project.md", *lines)

        assert raised.value.message == (
            "Pass either `tail_lines` or `start_line` and `end_line`, not both: a"
            " tail is the file's last lines, a range the lines between two numbers"
        )


SHADE = """# The shade

```decision id=D1
options:
  - Navy
  - Sky
```
"""


PLAN: dict[str, Any] = {
    "ticket": None,
    "repo": None,
    "tasks": [
        {
            "id": "t1",
            "title": "Pick the colour",
            "status": "pending",
            "notes": [{"id": "n1", "summary": "Too dark", "content": "Navy is."}],
        },
        {"id": "t2", "title": "Mix the blue", "status": "pending"},
    ],
    "notes": [],
}


def _linked(path: str) -> str:
    """A link of the suite's stage, to `path` under the projects' address."""
    return f"http://localhost:3500/projects/{path}"


@pytest.fixture
def linked(
    session: DbSession,
    container: ServiceContainer,
    badges: Project,
    project_session: models.Session,
) -> Project:
    """`badges` named "Badges", with a plan, a decision with a block, item 3,
    an attachment, and a work item, item 4."""
    badges.name = "Badges"
    container.plan_service().save(badges, json.dumps(PLAN).encode())
    container.document_service().bear_item(
        badges, "decision", "The shade", project_session, SHADE
    )
    _keep(container, badges, 1, "palette.md", b"# Palette\n")
    container.record_service().place_work(badges, project_session, "Refine it")
    session.flush()
    return badges


class TestTreeReadServiceLinks:
    """F185.5: a link of the stage's reads the file that holds what it
    names, a draft's folder in it naming its project after Create too."""

    @pytest.mark.parametrize(
        ("path", "file"),
        [
            pytest.param("badge-colours/project", "project.md", id="the-draft"),
            pytest.param("badge-colours/handbook", "handbook.md", id="the-handbook"),
            pytest.param(
                "badge-colours/items/1-the-palette",
                "items/1-the-palette.md",
                id="an-item",
            ),
            pytest.param("badge-colours/items/1", "items/1-the-palette.md", id="short"),
            pytest.param(
                "badge-colours/inbox/1-an-old-name",
                "items/1-the-palette.md",
                id="whichever-folder",
            ),
            pytest.param(
                "badge-colours/items/3/blocks/D1-which",
                "items/3-the-shade.md",
                id="a-block",
            ),
            pytest.param("badge-colours/plan/t1-pick", "plan.json", id="a-task"),
            pytest.param("badge-colours/plan/notes/n1", "plan.json", id="a-note"),
            pytest.param(
                "badge-colours/attachments/1/palette.md",
                "attachments/1/palette.md",
                id="an-attachment",
            ),
            pytest.param(
                "draft-{number}/items/1", "items/1-the-palette.md", id="draft"
            ),
        ],
    )
    def test_a_link_reads_the_file_that_holds_what_it_names(
        self, container: ServiceContainer, linked: Project, path: str, file: str
    ) -> None:
        read = container.tree_read_service()
        link = _linked(path.format(number=linked.number))

        assert read.text(link, None, None, None) == read.text(
            f"badge-colours/{file}", None, None, None
        )
        assert read.text(link, 1, 1, None) == read.text(
            f"badge-colours/{file}", 1, 1, None
        )

    def test_a_documents_box_reads_its_documents_file(
        self, container: ServiceContainer, session: DbSession, linked: Project
    ) -> None:
        shade = session.scalars(
            select(Item).where(Item.project_id == linked.id, Item.seq == 3)
        ).one()
        read = container.tree_read_service()

        assert read.text(
            _linked(f"badge-colours/documents/{shade.id}/clarification"),
            None,
            None,
            None,
        ) == read.text("badge-colours/items/3-the-shade.md", None, None, None)

    @pytest.mark.parametrize(
        "link",
        [
            pytest.param(_linked("badge-colours/items/99"), id="no-such-item"),
            pytest.param(
                _linked("badge-colours/items/1/blocks/D9"), id="no-such-block"
            ),
            pytest.param(_linked("badge-colours/chat"), id="no-path-of-a-link"),
            pytest.param(_linked("camp/project"), id="no-such-project"),
            pytest.param("http://localhost:3500/settings", id="no-folder"),
        ],
    )
    def test_a_link_that_names_nothing_is_not_found(
        self, container: ServiceContainer, linked: Project, link: str
    ) -> None:
        with pytest.raises(RecordNotFoundException) as raised:
            container.tree_read_service().text(link, None, None, None)

        assert raised.value.message == (
            f"Link {link!r} names nothing of the projects Pilot manages [not-found]"
        )

    @pytest.mark.parametrize(
        ("path", "named"),
        [
            pytest.param(
                "badge-colours",
                "the project `badge-colours`, 'Badges', not a file of it",
                id="a-project",
            ),
            pytest.param(
                "badge-colours/items/4-refine-it",
                "item 4 of `badge-colours`, 'Refine it', which has no file:"
                " `badge-colours/timeline.json` holds its entry",
                id="an-item-with-no-file",
            ),
            pytest.param(
                "badge-colours/plan/t2",
                "task `t2` of `badge-colours`, 'Mix the blue', which is removed from"
                " its plan",
                id="a-removed-task",
            ),
            pytest.param(
                "badge-colours/plan/notes/n1-too-dark",
                "note `n1` of `badge-colours`, 'Too dark', which is struck from its"
                " plan",
                id="a-struck-note",
            ),
            pytest.param(
                "badge-colours/project/blocks/Q1",
                "block `Q1` of `badge-colours/project.md`, which the draft no longer"
                " holds",
                id="an-ask-the-draft-dropped",
            ),
        ],
    )
    def test_a_link_that_names_what_no_file_holds_says_what_it_names(
        self, container: ServiceContainer, linked: Project, path: str, named: str
    ) -> None:
        container.plan_service().save(
            linked,
            json.dumps({**PLAN, "tasks": [{**PLAN["tasks"][0], "notes": []}]}).encode(),
        )
        link = _linked(path)

        with pytest.raises(InvalidOperationException) as raised:
            container.tree_read_service().text(link, None, None, None)

        assert raised.value.message == (
            f"Cannot read {link!r} because it names {named} [not-a-file]"
        )

    def test_a_link_of_another_stage_is_read_as_a_path(
        self, container: ServiceContainer, linked: Project
    ) -> None:
        link = "https://pilot.example.com/projects/badge-colours/project"

        with pytest.raises(RecordNotFoundException) as raised:
            container.tree_read_service().text(link, None, None, None)

        assert raised.value.message == f"File {link!r} was not found [not-found]"


class TestTreeReadServiceStatements:
    def test_a_read_sends_as_many_statements_whatever_the_number_of_projects(
        self,
        session: DbSession,
        container: ServiceContainer,
        badges: Project,
        project_session: models.Session,
        service_user: User,
    ) -> None:
        read = container.tree_read_service()

        def counted() -> list[int]:
            counts = []
            for call in (
                lambda: read.entries(""),
                lambda: read.matches("**/*.md"),
                lambda: read.text(
                    "badge-colours/items/1-the-palette.md", None, None, None
                ),
            ):
                with sent(session) as statements:
                    call()
                counts.append(len(statements.texts))
            return counts

        # The first reads load what the session holds from then on.
        counted()
        before = counted()
        documents = container.document_service()
        for number in range(3):
            other = Project(created_by_user_id=badges.created_by_user_id)
            session.add(other)
            session.flush()
            documents.bear_draft(other, f"# Camp {number}\n")
            documents.bear_item(other, "notice", "The palette", project_session)
            _keep(container, other, 1, "palette.md", b"# Palette\n")
            other.archived = True
        adopted_project(session, service_user)
        session.flush()

        assert counted() == before
