"""PermalinkService: what a link of Pilot's names, read on the record as it
stands, many links in one read (F185.1, F185.2, F186.3, F186.4; DB decision
98, 691, 694 to 697)."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Attachment, Item, PlanNote, PlanTask, Project, User
from app.models.reference import (
    AttachmentSource,
    BlockKind,
    DocumentRole,
    ProjectState,
    TaskStatus,
)
from app.schemas.permalinks import ThingKind
from app.services.container import ServiceContainer
from app.services.permalink_service import (
    EXCERPT_WORDS,
    LinkedBlock,
    Named,
    PermalinkService,
    Thing,
    cut_name,
)
from tests.support.statements import sent

DRAFT = """# Camp

A weekend by the lake, for the two families.

## Who comes

The children are welcome.

```question id=Q1
default: Both families
```
"""

DECISION = """---
title: Which tent?
summary: The tent for the weekend.
---

# Which tent?

We sleep four, and the forecast is wet.

```decision id=D2
proposal: Cook on the fire.
```

## The tent's size

It must hold *four* and their bags.

```decision id=tent-size
options:
  - Four
  - Six
```
"""


# A document's asks, each `B` and its place among them.
DECIDE = "```decision id=B{n}\noptions:\n  - Dome\n  - Tunnel\n```\n"
CONFIRM = (
    "```decision id=B{n}\ntype: confirmation\nbecause: irreversible\n"
    "proposal: Book the lake site\n```\n"
)
ASK = "```question id=B{n}\ndefault: The lake\n```\n"
ACT = "```action id=B{n}\n```\n"


def _plan(tasks: list[dict[str, object]], notes: list[dict[str, object]]) -> bytes:
    return json.dumps(
        {"ticket": None, "repo": None, "tasks": tasks, "notes": notes}
    ).encode()


TASKS = [
    {
        "id": "t1",
        "title": "Book the site",
        "status": "in_progress",
        "notes": [
            {"id": "n1", "summary": "The lake site", "content": "It takes tents."},
            {"id": "n2", "summary": "Pay ahead!", "content": "By card."},
        ],
    },
    {"id": "t2", "title": "Pack the car", "status": "pending", "notes": []},
    {"id": "tvmaze-spike", "title": "Try the other site", "status": "pending"},
]


@pytest.fixture
def camp(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
) -> Project:
    """An open project, `camp`: its draft with an ask, its handbook, its
    journal, a plan, and a decision with two blocks."""
    documents = container.document_service()
    documents.bear_draft(project, DRAFT)
    project.name = "Camp"
    project.slug = "camp"
    project.state_code = ProjectState.OPEN
    documents.bear_handbook(project, "# House rules\n\nKeep it short.\n")
    documents.bear_journal(project)
    container.plan_service().save(
        project,
        _plan(TASKS, [{"id": "n3", "summary": "Rain", "content": "Bring tarps."}]),
    )
    documents.bear_item(project, "decision", "Which tent?", project_session, DECISION)
    session.flush()
    return project


def _link(path: str = "") -> str:
    return f"http://localhost:3500/projects/camp{path}"


def _one(container: ServiceContainer, link: str) -> Named:
    (named,) = container.permalink_service().named([link])
    return named


def _thing(container: ServiceContainer, link: str) -> Thing:
    thing = _one(container, link).thing
    assert thing is not None
    return thing


def _item(session: DbSession, project: Project, seq: int) -> Item:
    return session.scalars(
        select(Item).where(Item.project_id == project.id, Item.seq == seq)
    ).one()


class TestItems:
    def test_an_item_is_named_by_its_number_whatever_words_follow_it(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        decision = _item(session, camp, 1)
        links = [
            _link("/items/1-which-tent"),
            _link("/items/1"),
            _link("/items/1-an-old-title"),
            # `items/<number>` names any item, whichever folder its file is in.
            _link("/inbox/1"),
        ]

        things = [named.thing for named in container.permalink_service().named(links)]

        assert (
            things
            == [
                Thing(
                    ThingKind.ITEM,
                    _link("/items/1-which-tent"),
                    "Which tent?",
                    "Which tent?",
                    "We sleep four, and the forecast is wet. The tent's size It must "
                    "hold four and their bags.",
                    item=decision,
                    item_icon="decision",
                    file="items/1-which-tent.md",
                )
            ]
            * 4
        )

    def test_an_items_words_are_its_first_43_cut_with_an_ellipsis(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        words = " ".join(f"w{number}" for number in range(1, 60))
        container.document_service().bear_item(
            camp, "notice", "Long", project_session, f"{words}\n"
        )

        excerpt = _thing(container, _link("/items/2")).excerpt

        assert excerpt is not None
        assert excerpt.removesuffix("…").split() == [
            f"w{number}" for number in range(1, EXCERPT_WORDS + 1)
        ]
        assert excerpt.endswith("w43…")

    def test_a_registered_document_untitled_is_named_by_its_file_under_inbox(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        registration = container.document_service().register(
            camp, project_session, "/work/Camp/Close out.md"
        )

        thing = _thing(container, _link("/items/2"))

        assert (thing.link, thing.name, thing.title, thing.excerpt) == (
            _link("/inbox/2-close-out"),
            "Close out.md",
            "Close out.md",
            None,
        )
        assert thing.item == registration.item

    def test_a_work_items_link_is_its_titles_and_its_words_its_brief(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(
            camp,
            project_session,
            "Run slice 033: the store's update",
            brief="# The brief\n\nRead the **plan**, then [the handbook](x).\n",
        )

        thing = _thing(container, _link("/items/2"))

        assert (thing.kind, thing.link, thing.name, thing.excerpt) == (
            ThingKind.ITEM,
            _link("/items/2-run-slice-033-the-store-s-update"),
            "Run slice 033: the store's update",
            "The brief Read the plan, then the handbook.",
        )

    def test_an_item_with_no_file_has_none(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        """F185.5: a work item, and a registered document before its text
        arrives, are held in no file a link names."""
        container.record_service().place_work(
            camp, project_session, "Run slice 033", brief="The brief.\n"
        )
        container.document_service().register(
            camp, project_session, "/work/Camp/Close out.md"
        )

        work, registered = container.permalink_service().named(
            [_link("/items/2"), _link("/items/3")]
        )

        assert work.thing is not None and registered.thing is not None
        assert (work.thing.file, registered.thing.file) == (None, None)

    @pytest.mark.parametrize(
        ("asks", "icon"),
        [
            pytest.param([DECIDE, ACT], "decision", id="decisions-tie-actions"),
            pytest.param([ACT, ASK, ASK, ACT], "question", id="questions-tie-actions"),
            pytest.param([ASK, DECIDE], "decision", id="decisions-tie-questions"),
            pytest.param([DECIDE, ACT, ACT], "action", id="actions-lead"),
            pytest.param([CONFIRM, ASK], "decision", id="a-confirmation-decides"),
            pytest.param([], "document", id="no-ask"),
        ],
    )
    def test_a_documents_icon_is_its_most_common_asks_the_first_of_a_tie(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
        asks: list[str],
        icon: str,
    ) -> None:
        """F186.3 by F12.1's rule: decisions before questions before actions,
        a confirmation counted as the decision it is, the page where it holds
        no ask; a block of it carries its item's too."""
        text = "We pack on Friday.\n\n" + "\n".join(
            ask.format(n=number) for number, ask in enumerate(asks, 1)
        )
        container.document_service().bear_item(
            camp, "document", "Packing", project_session, text
        )
        links = [_link("/items/2")]
        if asks:
            links.append(_link("/items/2/blocks/B1"))

        icons = [_thing(container, link).item_icon for link in links]

        assert icons == [icon] * len(links)

    def test_any_other_items_icon_is_its_own_kinds(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(
            camp, project_session, "Run slice 033", brief="The brief.\n"
        )
        container.document_service().register(
            camp, project_session, "/work/Camp/Close out.md"
        )

        assert [
            _thing(container, _link(f"/items/{seq}")).item_icon for seq in (1, 2, 3)
        ] == ["decision", "work", "review"]

    def test_an_unknown_number_names_nothing_in_its_project(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        for path in ("/items/9", "/items/abc", "/items/0", "/inbox/-1"):
            named = _one(container, _link(path))

            assert (named.own, named.project, named.thing) == (True, camp, None)


class TestBlocks:
    def test_a_block_is_named_by_the_longest_part_of_its_id_that_names_one(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        decision = _item(session, camp, 1)

        things = [
            named.thing
            for named in container.permalink_service().named(
                [
                    _link("/items/1-which-tent/blocks/tent-size-the-tent-s-size"),
                    _link("/items/1/blocks/tent-size"),
                    _link("/inbox/1/blocks/tent-size-of-old"),
                ]
            )
        ]

        assert (
            things
            == [
                Thing(
                    ThingKind.BLOCK,
                    _link("/items/1-which-tent/blocks/tent-size-the-tent-s-size"),
                    "The tent's size",
                    "The tent's size",
                    "It must hold four and their bags.",
                    item=decision,
                    item_icon="decision",
                    block=LinkedBlock("tent-size", BlockKind.DECISION, False),
                    file="items/1-which-tent.md",
                )
            ]
            * 3
        )

    def test_a_block_with_no_heading_is_named_by_its_documents_title_and_id(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        thing = _thing(container, _link("/items/1/blocks/D2"))

        assert (thing.link, thing.name, thing.title, thing.excerpt) == (
            _link("/items/1-which-tent/blocks/D2-which-tent"),
            "Which tent? · D2",
            "Which tent?",
            "Cook on the fire.",
        )

    def test_two_blocks_under_one_heading_are_each_named_by_the_title_and_their_id(
        self,
        container: ServiceContainer,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        """A heading over two asks is neither's own (F186.3); the next one's is."""
        container.document_service().bear_item(
            camp,
            "document",
            "Packing",
            project_session,
            "What we take.\n\n## Gear\n\n"
            f"{DECIDE.format(n=1)}\n{DECIDE.format(n=2)}\n"
            f"## Stove\n\n{DECIDE.format(n=3)}",
        )

        names = [
            _thing(container, _link(f"/items/2/blocks/B{number}")).name
            for number in (1, 2, 3)
        ]

        assert names == ["Packing · B1", "Packing · B2", "Stove"]

    def test_an_items_block_it_has_not_names_nothing(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        assert _one(container, _link("/items/1/blocks/D9")).thing is None
        assert _one(container, _link("/items/9/blocks/D2")).thing is None

    def test_a_drafts_ask_is_under_project(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        thing = _thing(container, _link("/project/blocks/Q1"))

        assert thing == Thing(
            ThingKind.BLOCK,
            _link("/project/blocks/Q1-who-comes"),
            "Who comes",
            "Who comes",
            "The children are welcome.",
            block=LinkedBlock("Q1", BlockKind.QUESTION, False),
            role=DocumentRole.DRAFT,
            file="project.md",
        )

    def test_an_ask_the_draft_dropped_is_gone(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        thing = _thing(container, _link("/project/blocks/Q7-who-drives"))

        assert thing == Thing(
            ThingKind.BLOCK,
            _link("/project/blocks/Q7"),
            "Q7",
            "Q7",
            None,
            gone=True,
            block=LinkedBlock("Q7", None, False),
            role=DocumentRole.DRAFT,
        )


class TestPlan:
    def test_a_task_is_named_by_its_title_its_words_its_open_notes(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        task = session.get_one(PlanTask, (camp.id, "t1"))

        thing = _thing(container, _link("/plan/t1-a-title-it-had-once"))

        assert thing == Thing(
            ThingKind.TASK,
            _link("/plan/t1-book-the-site"),
            "Book the site",
            "Book the site",
            "The lake site. It takes tents. Pay ahead! By card.",
            task=task,
            file="plan.json",
        )

    def test_a_tasks_id_holding_a_hyphen_is_the_longest_part_that_names_one(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        thing = _thing(container, _link("/plan/tvmaze-spike-try-the-other-site"))

        assert (thing.name, thing.link, thing.excerpt) == (
            "Try the other site",
            _link("/plan/tvmaze-spike-try-the-other-site"),
            None,
        )

    def test_a_removed_task_and_a_struck_note_are_gone(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        container.plan_service().save(camp, _plan(TASKS[:1], []))

        task, note = (
            named.thing
            for named in container.permalink_service().named(
                [_link("/plan/t2"), _link("/plan/notes/n3")]
            )
        )

        assert task is not None and note is not None
        assert (
            task.kind,
            task.name,
            task.gone,
            task.task is not None,
            task.file,
        ) == (ThingKind.TASK, "Pack the car", True, True, None)
        assert (
            note.kind,
            note.link,
            note.name,
            note.excerpt,
            note.gone,
            note.file,
        ) == (
            ThingKind.NOTE,
            _link("/plan/notes/n3-rain"),
            "Rain",
            "Bring tarps.",
            True,
            None,
        )

    def test_a_notes_id_saved_twice_names_the_open_one_else_the_latest_struck(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        """DB 691: two notes saved before decision 98 may share an id."""
        for summary, struck in (("First", 1), ("Second", 2), ("Open", None)):
            session.add(
                PlanNote(
                    project_id=camp.id,
                    note_id="n9",
                    summary=summary,
                    content="Words.",
                    deleted_at=(
                        None
                        if struck is None
                        else datetime(2026, 12, struck, tzinfo=UTC)
                    ),
                )
            )
            session.flush()

        assert _thing(container, _link("/plan/notes/n9")).name == "Open"
        session.execute(
            PlanNote.__table__.update()
            .where(PlanNote.note_id == "n9", PlanNote.summary == "Open")
            .values(deleted_at=datetime(2026, 11, 1, tzinfo=UTC))
        )
        assert _thing(container, _link("/plan/notes/n9")).name == "Second"

    def test_a_task_and_a_note_are_held_in_the_plans_file(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        """F185.5: the file a link to either names."""
        files = [
            named.thing and named.thing.file
            for named in container.permalink_service().named(
                [_link("/plan/t2"), _link("/plan/notes/n1"), _link("/plan/notes/n3")]
            )
        ]

        assert files == ["plan.json"] * 3

    def test_a_tasks_status_rides_with_it(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        task = _thing(container, _link("/plan/t1")).task

        assert task is not None and task.status_code is TaskStatus.IN_PROGRESS

    def test_an_unknown_task_or_note_names_nothing(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        for path in ("/plan/t9", "/plan/notes/n99", "/plan", "/plan/notes"):
            assert _one(container, _link(path)).thing is None, path


class TestProjectDocuments:
    def test_each_is_named_by_its_role_and_titled_as_decision_32_reads_it(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        draft, handbook, journal = (
            named.thing
            for named in container.permalink_service().named(
                [_link("/project"), _link("/handbook"), _link("/journal")]
            )
        )

        assert draft == Thing(
            ThingKind.DOCUMENT,
            _link("/project"),
            "Camp",
            "Camp",
            "A weekend by the lake, for the two families. Who comes The children "
            "are welcome.",
            role=DocumentRole.DRAFT,
            file="project.md",
        )
        assert handbook == Thing(
            ThingKind.DOCUMENT,
            _link("/handbook"),
            "House rules",
            "House rules",
            "Keep it short.",
            role=DocumentRole.HANDBOOK,
            file="handbook.md",
        )
        assert journal == Thing(
            ThingKind.DOCUMENT,
            _link("/journal"),
            "Journal",
            "Journal",
            None,
            role=DocumentRole.JOURNAL,
            file="journal.md",
        )

    def test_a_draft_has_no_handbook(
        self, container: ServiceContainer, project: Project
    ) -> None:
        container.document_service().bear_draft(project, "")
        base = f"http://localhost:3500/projects/draft-{project.number}"

        draft, handbook = container.permalink_service().named(
            [f"{base}/project", f"{base}/handbook"]
        )

        assert draft.thing is not None
        assert (draft.thing.name, draft.thing.link) == (
            "New project",
            f"{base}/project",
        )
        assert (handbook.project, handbook.thing) == (project, None)


class TestAttachments:
    def _keep(
        self,
        container: ServiceContainer,
        project: Project,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> Attachment:
        attachment = Attachment(
            project_id=project.id,
            batch=2,
            title=filename.rsplit("/", 1)[-1].split(".")[0].capitalize(),
            filename=filename,
            content_type=content_type,
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        )
        container.attachment_store().put(attachment, content)
        return attachment

    def test_an_attachment_is_named_by_its_batch_and_its_file(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        chart = self._keep(
            container,
            camp,
            "charts/tide chart.md",
            "text/markdown",
            b"---\ntitle: Tides\n---\n\n# Tides\n\nHigh water at *six*.\n",
        )

        thing = _thing(container, _link("/attachments/2/charts/tide%20chart.md"))

        assert thing == Thing(
            ThingKind.ATTACHMENT,
            _link("/attachments/2/charts/tide%20chart.md"),
            "Tide chart",
            "Tide chart",
            "High water at six.",
            attachment=chart,
            file="attachments/2/charts/tide chart.md",
        )

    def test_a_text_attachments_words_are_read_from_its_first_bytes_alone(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        self._keep(container, camp, "log.txt", "text/plain", b"ok " * 100_000)

        excerpt = _thing(container, _link("/attachments/2/log.txt")).excerpt

        assert excerpt == " ".join(["ok"] * EXCERPT_WORDS) + "…"

    def test_an_attachment_not_served_as_text_has_no_words(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        self._keep(container, camp, "map.png", "image/png", b"PNG")
        self._keep(container, camp, "page.html", "text/html", b"<p>Hi</p>")

        things = [
            named.thing
            for named in container.permalink_service().named(
                [_link("/attachments/2/map.png"), _link("/attachments/2/page.html")]
            )
        ]

        assert [(thing.name, thing.excerpt) for thing in things if thing] == [
            ("Map", None),
            ("Page", None),
        ]

    def test_an_unknown_file_names_nothing(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        for path in ("/attachments/2/none.md", "/attachments/2", "/attachments/x/a"):
            assert _one(container, _link(path)).thing is None, path


class TestAddresses:
    def test_the_addresses_by_id_before_decision_98_name_their_things(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        decision = _item(session, camp, 1)
        attachment = Attachment(
            project_id=camp.id,
            batch=1,
            title="Map",
            filename="map.png",
            content_type="image/png",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        )
        container.attachment_store().put(attachment, b"PNG")
        base = f"http://localhost:3500/projects/{camp.id}"

        links = [
            named.thing.link if named.thing else None
            for named in container.permalink_service().named(
                [
                    f"{base}/items/{decision.id}",
                    f"{base}/documents/{decision.id}",
                    f"{base}/items/{decision.id}/blocks/D2",
                    f"{base}/attachments/{attachment.id}",
                    f"{base}/items/{decision.id}/attachments/{attachment.id}",
                    f"{base}/documents/{decision.id}/attachments/{attachment.id}",
                    f"{base}/project-document",
                    f"{base}/",
                ]
            )
        ]

        assert links == [
            _link("/items/1-which-tent"),
            _link("/items/1-which-tent"),
            _link("/items/1-which-tent/blocks/D2-which-tent"),
            _link("/attachments/1/map.png"),
            _link("/attachments/1/map.png"),
            _link("/attachments/1/map.png"),
            _link("/project"),
            _link(),
        ]

    def test_a_documents_box_names_its_document(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        decision = _item(session, camp, 1)
        base = f"http://localhost:3500/projects/{camp.id}"

        assert _thing(
            container, f"{base}/documents/{decision.id}/clarification"
        ) == _thing(container, _link("/items/1"))

    def test_an_id_whose_first_part_is_digits_names_its_item_not_a_number(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        wait = Item(
            id=uuid.UUID("74559527-303a-4b90-9dfc-3a2334de26c9"),
            project_id=camp.id,
            seq=2,
            kind_code="timed_wait",
            title="The site opens",
            created_by_session_id=project_session.id,
        )
        session.add(wait)
        session.flush()

        thing = _thing(container, _link(f"/items/{wait.id}"))

        assert thing.link == _link("/items/2-the-site-opens")

    def test_an_id_names_a_thing_of_the_links_own_project_alone(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        decision = _item(session, camp, 1)
        draft = Project(created_by_user_id=camp.created_by_user_id)
        session.add(draft)
        session.flush()

        named = _one(
            container,
            f"http://localhost:3500/projects/draft-{draft.number}/items/{decision.id}",
        )

        assert (named.project, named.thing) == (draft, None)

    def test_a_drafts_folder_goes_on_naming_its_project_after_create(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        base = f"http://localhost:3500/projects/draft-{camp.number}"

        thing = _thing(container, f"{base}/plan/t1")

        assert thing.link == _link("/plan/t1-book-the-site")

    def test_the_projects_own_link_names_it(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        named = _one(container, _link("/"))

        assert named.thing == Thing(ThingKind.PROJECT, _link(), "Camp", "Camp", None)


class TestStages:
    def test_another_projects_thing_is_named_as_the_texts_own_is(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id, name="Tide tables")
        session.add(other)
        session.flush()
        container.document_service().bear_draft(other, "# Tide tables\n")
        base = f"http://localhost:3500/projects/draft-{other.number}"

        camps, tides = container.permalink_service().named(
            [_link("/plan/t1"), f"{base}/project"]
        )

        assert (camps.project, tides.project) == (camp, other)
        assert tides.thing is not None
        assert tides.thing.name == "Tide tables"

    def test_a_link_of_another_site_or_stage_is_no_link_of_pilots(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        links = [
            "https://pilot-dev.example.com/projects/camp/items/1",
            "https://example.org/projects/camp/items/1",
            "not a link",
        ]

        assert container.permalink_service().named(links) == [
            Named(link, False, None, None) for link in links
        ]

    def test_a_link_of_the_stage_that_names_no_project_names_nothing(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        links = [
            "http://localhost:3500/profile",
            "http://localhost:3500/projects/",
            "http://localhost:3500/projects/tide-tables/items/1",
            "http://localhost:3500/projects/draft-99999999999/items/1",
            _link("/sessions/x"),
        ]

        assert [
            (named.own, named.project, named.thing)
            for named in container.permalink_service().named(links)
        ] == [(True, None, None)] * 4 + [(True, camp, None)]

    def test_the_stage_is_the_deployments_address(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = PermalinkService(session, "https://pilot.example.com")

        (named,) = service.named(["https://pilot.example.com/projects/camp/plan/t2"])

        assert named.thing is not None
        assert named.thing.link == (
            "https://pilot.example.com/projects/camp/plan/t2-pack-the-car"
        )


class TestOneRead:
    def test_many_links_read_in_as_many_statements_as_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        project_session: models.Session,
    ) -> None:
        for number in range(2, 12):
            container.document_service().bear_item(
                camp, "notice", f"Notice {number}", project_session, "Words.\n"
            )
        kinds = [
            _link("/items/1/blocks/D2"),
            _link("/plan/t1"),
            _link("/plan/notes/n1"),
            _link("/handbook"),
            _link("/project/blocks/Q1"),
        ]
        service = container.permalink_service()

        with sent(session) as one:
            service.named([_link("/items/2"), *kinds])
        with sent(session) as many:
            named = service.named(
                [_link(f"/items/{number}") for number in range(2, 12)] + kinds
            )

        assert all(each.thing is not None for each in named)
        assert len(many.texts) == len(one.texts)


class TestWorded:
    """A link of Pilot's as plain words outside the page, a push's (F186.1)."""

    def test_a_link_to_a_thing_is_written_as_its_name(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        texts = [f"Book it: {_link('/plan/t1')}.", f"Then {_link('/items/1')}"]

        assert container.permalink_service().worded(texts, 80) == [
            "Book it: Book the site.",
            "Then Which tent?",
        ]

    def test_a_name_past_the_count_is_cut(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        assert container.permalink_service().worded(
            [f"{_link('/plan/t1')} first"], 5
        ) == ["Book… first"]

    def test_what_is_gone_nothing_and_any_other_link_stay_as_written(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        container.plan_service().save(camp, _plan(TASKS[:1], []))
        text = (
            f"{_link('/plan/t2')} {_link('/items/9')}"
            " https://pilot-dev.example.com/projects/camp/items/1"
            " https://example.org/projects/camp"
        )

        assert container.permalink_service().worded([text], 40) == [text]

    def test_texts_with_no_link_of_the_stages_read_nothing(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        texts = ["No link", "https://example.org/projects/camp/items/1"]

        with sent(session) as read:
            worded = container.permalink_service().worded(texts, 40)

        assert (worded, read.texts) == (texts, [])

    def test_every_texts_links_are_read_at_once(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = container.permalink_service()

        with sent(session) as one:
            service.worded([_link("/items/1")], 40)
        with sent(session) as two:
            worded = service.worded(
                [_link("/items/1"), _link("/items/1/blocks/D2")], 40
            )

        assert worded == ["Which tent?", "Which tent? · D2"]
        assert len(two.texts) == len(one.texts)


class TestCutName:
    def test_a_name_within_the_count_is_whole(self) -> None:
        assert cut_name("Which tent?", 11) == "Which tent?"

    def test_past_it_the_cuts_trailing_spaces_and_punctuation_go_before_the_cut(
        self,
    ) -> None:
        assert cut_name("Which tent, or a tarp?", 11) == "Which tent…"
        assert cut_name("Pay ahead! By card", 11) == "Pay ahead…"
        assert cut_name("Book the site", 8) == "Book the…"
