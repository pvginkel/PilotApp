"""What `pilot-projects` reads that no screen does (F150.5, F150.8): the index of a project's `timeline.json`, and the tree's files listed and found."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.views import utc_time
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Item, Project, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.services.tree_read_service import IndexedItem, TreeEntry
from tests.services.tree_read_service.support import _keep
from tests.support.debriefs import placed_notice
from tests.support.working_on import Camp

PAGES = "http://localhost:3500/projects"
"""Where the projects' pages are, by the suite's `baseurl`."""


def _items(session: DbSession, project: Project) -> list[Item]:
    return list(session.query(Item).filter_by(project_id=project.id).order_by(Item.seq))


class TestTreeReadServiceItems:
    def test_the_index_is_a_row_per_item_in_seq_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        badges: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        container.record_service().place_work(badges, project_session, "Refine it")
        notice, decision, work = _items(session, badges)
        decision.urgent = True
        decision.for_user_id = person.id
        session.flush()

        index = container.tree_read_service().items(badges, True, None)

        assert index == [
            IndexedItem(
                id=notice.id,
                link=f"{PAGES}/badge-colours/items/1-the-palette",
                seq=1,
                kind="notice",
                title="The palette",
                path="badge-colours/items/1-the-palette.md",
                created_at=utc_time(notice.created_at),
                done_cause=None,
                for_handle=None,
                urgent=False,
                folded=False,
                awaiting_read=False,
                pilots_work=None,
            ),
            IndexedItem(
                id=decision.id,
                link=f"{PAGES}/badge-colours/items/2-which-colour",
                seq=2,
                kind="decision",
                title="Which colour?",
                path="badge-colours/items/2-which-colour.md",
                created_at=utc_time(decision.created_at),
                done_cause=None,
                for_handle="ada",
                urgent=True,
                folded=False,
                awaiting_read=False,
                pilots_work=None,
            ),
            IndexedItem(
                id=work.id,
                link=f"{PAGES}/badge-colours/items/3-refine-it",
                seq=3,
                kind="work",
                title="Refine it",
                path=None,
                created_at=utc_time(work.created_at),
                done_cause=None,
                for_handle=None,
                urgent=False,
                folded=False,
                awaiting_read=False,
                pilots_work=None,
            ),
        ]

    def test_the_open_items_alone_or_every_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        badges: Project,
        person: User,
    ) -> None:
        notice, _ = _items(session, badges)
        notice.done_at = datetime.now(UTC)
        notice.done_cause_code = "marked"
        notice.done_by_user_id = person.id
        session.flush()
        read = container.tree_read_service()

        assert [item.seq for item in read.items(badges, True, None)] == [2]
        assert [
            (item.seq, item.done_cause) for item in read.items(badges, False, None)
        ] == [(1, "marked"), (2, None)]

    def test_a_kind_lists_its_items_alone(
        self, container: ServiceContainer, badges: Project
    ) -> None:
        read = container.tree_read_service()

        assert [item.seq for item in read.items(badges, True, "decision")] == [2]
        assert read.items(badges, True, "question") == []

    def test_a_debrief_notice_is_listed_by_its_kind(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """DB 611: its row, with no file and none of the debriefs it
        carries."""
        container.record_service().place_work(project, project_session, "Renaming")
        notice = placed_notice(session, container, project, project_session)

        assert container.tree_read_service().items(project, True, "debrief_notice") == [
            IndexedItem(
                id=notice.id,
                link=f"{PAGES}/draft-{project.number}/items/3-debrief-renaming",
                seq=3,
                kind="debrief_notice",
                title="Debrief · Renaming",
                path=None,
                created_at=utc_time(notice.created_at),
                done_cause=None,
                for_handle=None,
                urgent=False,
                folded=False,
                awaiting_read=False,
                pilots_work=None,
            )
        ]

    def test_a_path_runs_from_a_drafts_folder_while_it_is_a_draft(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        container.document_service().bear_item(
            project, "notice", "The palette", project_session
        )

        [item] = container.tree_read_service().items(project, True, None)

        assert item.path == f"draft-{project.number}/items/1-the-palette.md"

    def test_a_registered_document_without_its_text_has_no_path(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(project, project_session, "Refine it")
        container.document_service().register(
            project, project_session, "/work/Example/refinement.md"
        )

        [item] = container.tree_read_service().items(project, True, "review")

        assert (item.kind, item.path) == ("review", None)

    def test_each_row_carries_its_entrys_fold_read_and_pilots_work(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        """F150.8, F12.3: as the timeline's entry reads each at the same
        moment, though `timeline.json` holds none of them."""
        camp = Camp(container, session)
        run = camp.worker()
        survey = camp.registered(run, read=False)
        lake = camp.own("notice", "The lake", "# The lake\n\nIt froze over.\n")
        ice = camp.own("notice", "The ice", "# The ice\n\nIt held.\n")
        records = container.record_service()
        records.fold(camp.project, lake, True)
        records.fold(camp.project, ice, True)
        ice.done_at = datetime.now(UTC)
        ice.done_cause_code = "marked"
        ice.done_by_user_id = person.id
        session.flush()
        entries = container.timeline_service().timeline(camp.project.id).items

        index = container.tree_read_service().items(camp.project, False, None)

        assert {
            row.seq: (row.folded, row.awaiting_read, row.pilots_work) for row in index
        } == {
            entry.seq: (entry.folded, entry.awaiting_read, entry.pilots_work)
            for entry in entries
        }
        assert {
            row.seq: (row.folded, row.awaiting_read, row.pilots_work is not None)
            for row in index
            if row.seq in (survey.seq, lake.seq, ice.seq)
        } == {
            survey.seq: (False, True, True),
            lake.seq: (True, False, False),
            ice.seq: (False, False, False),
        }
        rendered = json.loads(container.view_service().timeline(camp.project).text)
        assert [
            row.keys() & {"folded", "awaiting_read", "pilots_work"}
            for row in rendered["items"]
        ] == [set()] * len(index)

    def test_an_archived_projects_index_is_read_and_its_paths_with_it(
        self, session: DbSession, container: ServiceContainer, badges: Project
    ) -> None:
        badges.archived = True
        session.flush()
        read = container.tree_read_service()

        index = read.items(badges, True, None)

        assert [item.seq for item in index] == [1, 2]
        assert [
            read.text(item.path, None, None, None).total_count
            for item in index
            if item.path is not None
        ] == [3, 3]

    def test_another_projects_items_are_not_in_the_index(
        self, session: DbSession, container: ServiceContainer, badges: Project
    ) -> None:
        other = Project(created_by_user_id=badges.created_by_user_id)
        session.add(other)
        session.flush()

        assert container.tree_read_service().items(other, False, None) == []


@pytest.fixture
def filed(
    session: DbSession, container: ServiceContainer, badges: Project, adopted: str
) -> str:
    """`badge-colours` with attachments in a batch, two files and one in
    folders, beside a draft, an archived project, `old-camp`, and an adopted
    one; the draft's folder."""
    _keep(container, badges, 1, "Zebra.md", b"# Zebra\n")
    _keep(container, badges, 1, "apple.md", b"# Apple\n")
    _keep(container, badges, 1, "survey/colours/palette.md", b"# Palette\n")
    draft = Project(created_by_user_id=badges.created_by_user_id)
    archived = Project(created_by_user_id=badges.created_by_user_id)
    session.add_all([draft, archived])
    session.flush()
    container.document_service().bear_draft(draft, "# Bikes\n")
    container.document_service().bear_draft(archived, "# Old\n")
    archived.slug = "old-camp"
    archived.state_code = ProjectState.OPEN
    archived.archived = True
    session.flush()
    return f"draft-{draft.number}"


@pytest.mark.usefixtures("filed")
class TestTreeReadServiceEntries:
    @pytest.mark.parametrize("path", ["", ".", "./", "badge-colours/.."])
    def test_the_root_holds_the_reference_and_every_projects_folder(
        self, container: ServiceContainer, filed: str, adopted: str, path: str
    ) -> None:
        folders = ["badge-colours/", f"{filed}/", f"{adopted}/", "old-camp/"]

        assert container.tree_read_service().entries(path) == [
            *(TreeEntry(folder, True) for folder in sorted(folders)),
            TreeEntry("reference.json", False),
        ]

    def test_an_archived_or_adopted_projects_folder_lists_its_files(
        self, container: ServiceContainer, adopted: str
    ) -> None:
        read = container.tree_read_service()

        assert read.entries("old-camp") == [
            TreeEntry("old-camp/chat.md", False),
            TreeEntry("old-camp/plan.json", False),
            TreeEntry("old-camp/project.md", False),
            TreeEntry("old-camp/timeline.json", False),
        ]
        assert read.entries(adopted) == [
            TreeEntry(f"{adopted}/chat.md", False),
            TreeEntry(f"{adopted}/plan.json", False),
            TreeEntry(f"{adopted}/timeline.json", False),
        ]

    @pytest.mark.parametrize(
        "path",
        [
            "badge-colours",
            "badge-colours/",
            "badge-colours//",
            "./badge-colours/items/..",
        ],
    )
    def test_a_folder_lists_its_directories_then_its_files(
        self, container: ServiceContainer, path: str
    ) -> None:
        assert container.tree_read_service().entries(path) == [
            TreeEntry("badge-colours/attachments/", True),
            TreeEntry("badge-colours/items/", True),
            TreeEntry("badge-colours/chat.md", False),
            TreeEntry("badge-colours/handbook.md", False),
            TreeEntry("badge-colours/plan.json", False),
            TreeEntry("badge-colours/project.md", False),
            TreeEntry("badge-colours/timeline.json", False),
        ]

    def test_each_group_is_in_case_insensitive_name_order(
        self, container: ServiceContainer
    ) -> None:
        read = container.tree_read_service()

        assert read.entries("badge-colours/attachments") == [
            TreeEntry("badge-colours/attachments/1/", True)
        ]
        assert read.entries("badge-colours/attachments/1") == [
            TreeEntry("badge-colours/attachments/1/survey/", True),
            TreeEntry("badge-colours/attachments/1/apple.md", False),
            TreeEntry("badge-colours/attachments/1/Zebra.md", False),
        ]
        assert read.entries("badge-colours/attachments/1/survey/") == [
            TreeEntry("badge-colours/attachments/1/survey/colours/", True)
        ]

    def test_a_listed_path_is_one_the_reads_take(
        self, container: ServiceContainer
    ) -> None:
        read = container.tree_read_service()

        [items, *_] = [
            entry for entry in read.entries("badge-colours") if "items" in entry.path
        ]
        [first, second] = read.entries(items.path)

        assert (first, second) == (
            TreeEntry("badge-colours/items/1-the-palette.md", False),
            TreeEntry("badge-colours/items/2-which-colour.md", False),
        )
        assert read.text(first.path, None, None, None).total_count == 3

    def test_a_files_path_is_not_a_directory(self, container: ServiceContainer) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.tree_read_service().entries("badge-colours/project.md")

        assert raised.value.message == (
            "Cannot list 'badge-colours/project.md' because it is a file, not a"
            " folder [not-a-directory]"
        )

    @pytest.mark.parametrize(
        "path",
        [
            "nowhere",
            "badge-colours/notes",
            "badge-colours/item",
            "badge-colours/project.md/x",
            pytest.param("draft-{number}", id="an-opened-projects-draft-folder"),
        ],
    )
    def test_nothing_at_the_path_is_not_found(
        self, container: ServiceContainer, badges: Project, path: str
    ) -> None:
        path = path.format(number=badges.number)

        with pytest.raises(RecordNotFoundException) as raised:
            container.tree_read_service().entries(path)

        assert raised.value.message == f"Folder '{path}' was not found [not-found]"

    @pytest.mark.parametrize(
        "path", ["/", "/badge-colours", "..", "badge-colours/../..", "./../x"]
    )
    def test_a_path_that_leaves_the_tree_is_refused(
        self, container: ServiceContainer, path: str
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            container.tree_read_service().entries(path)

        assert raised.value.message == (
            f"Path '{path}' is outside the projects' files: a path runs from their"
            " root, as `<folder>/timeline.json` does, never from `/` and never"
            " above it [path-outside-projects]"
        )


@pytest.mark.usefixtures("filed")
class TestTreeReadServiceMatches:
    @pytest.mark.parametrize(
        ("pattern", "paths"),
        [
            (
                "**/project.md",
                [
                    "badge-colours/project.md",
                    "DRAFT/project.md",
                    "old-camp/project.md",
                ],
            ),
            ("*.json", ["reference.json"]),
            (
                "badge-colours/items/*.md",
                [
                    "badge-colours/items/1-the-palette.md",
                    "badge-colours/items/2-which-colour.md",
                ],
            ),
            (
                "badge-colours/**/*.md",
                [
                    "badge-colours/attachments/1/Zebra.md",
                    "badge-colours/attachments/1/apple.md",
                    "badge-colours/attachments/1/survey/colours/palette.md",
                    "badge-colours/chat.md",
                    "badge-colours/handbook.md",
                    "badge-colours/items/1-the-palette.md",
                    "badge-colours/items/2-which-colour.md",
                    "badge-colours/project.md",
                ],
            ),
            (
                "DRAFT/{plan.json,timeline.json}",
                ["DRAFT/plan.json", "DRAFT/timeline.json"],
            ),
            ("draft-*/p???.json", ["ADOPTED/plan.json", "DRAFT/plan.json"]),
            pytest.param(
                "old-camp/**",
                [
                    "old-camp/chat.md",
                    "old-camp/plan.json",
                    "old-camp/project.md",
                    "old-camp/timeline.json",
                ],
                id="an-archived-projects-files",
            ),
            pytest.param(
                "ADOPTED/*",
                ["ADOPTED/chat.md", "ADOPTED/plan.json", "ADOPTED/timeline.json"],
                id="an-adopted-projects-files",
            ),
            pytest.param("badge-colours/items", [], id="a-directory-is-no-file"),
            pytest.param("../**", [], id="no-path-climbs"),
        ],
    )
    def test_the_files_a_glob_matches_in_path_order(
        self,
        container: ServiceContainer,
        filed: str,
        adopted: str,
        pattern: str,
        paths: list[str],
    ) -> None:
        def named(path: str) -> str:
            return path.replace("DRAFT", filed).replace("ADOPTED", adopted)

        found = container.tree_read_service().matches(named(pattern))

        assert found == sorted(named(path) for path in paths)

    def test_glob_syntax_that_is_not_supported_is_refused_by_name(
        self, container: ServiceContainer
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            container.tree_read_service().matches("badge-colours/items/[12]-*.md")

        assert raised.value.message == (
            "Invalid glob pattern: character class '[' at index 20 is not supported"
            " (supported: *, **, ?, {a,b}) [validation-error]"
        )

    def test_a_pattern_from_the_filesystems_root_is_refused(
        self, container: ServiceContainer
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            container.tree_read_service().matches("/work/**/*.md")

        assert raised.value.message == (
            "Pattern '/work/**/*.md' is outside the projects' files: a path runs"
            " from their root, as `<folder>/timeline.json` does, never from `/`"
            " and never above it [path-outside-projects]"
        )
