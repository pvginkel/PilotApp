"""The read-only views: `reference.json`, `timeline.json` and `chat.md`, their
shapes pinned, each with its hash computed on render."""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.closed_chats import ClosedChats
from app.engine.views import (
    CONVERSATION_HEADING,
    READONLY,
    Rendering,
    ViewService,
    caller_named,
    project_chats,
    utc_time,
)
from app.models import (
    Attachment,
    CardTransition,
    Document,
    Environment,
    Item,
    ItemAttachment,
    PlanTask,
    Project,
    User,
    Wait,
    WaitFiring,
    Work,
)
from app.models.reference import (
    AttachmentSource,
    ChatKind,
    CloseCause,
    FiringCause,
    ProjectState,
    RecordKind,
    SessionState,
    TaskStatus,
    UserKind,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.chats import (
    ChatWriter,
    close_chat,
    close_conversation,
    open_chat,
    open_conversation,
)
from tests.support.debriefs import (
    DEBRIEF,
    FIGURES,
    give_debrief,
    pass_ended,
    placed_notice,
)
from tests.support.pilot_notes import a_turn, alerted, noted

_CONTENT = b"# Palette\n\nThe two colours compared.\n"


NOTED = """---
title: Camp plan
---

```question id=Q1
default: By the lake
```

```action id=A1
```
"""

SITE = """---
title: Camp site
---

```decision id=D1
options:
  - Lake
  - Hill
```
"""


def _json(rendering: Rendering) -> Any:
    """The view's data, after checking its text is the data's one rendering
    and its hash that text's."""
    data = json.loads(rendering.text)
    assert rendering.text == json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    assert rendering.hash == hashlib.sha256(rendering.text.encode()).hexdigest()
    return data


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 12, hour, minute, tzinfo=UTC)


def _published(text: str) -> dict[str, Any]:
    """A document's published columns, holding `text`."""
    return {
        "published_text": text,
        "published_hash": hashlib.sha256(text.encode()).hexdigest(),
        "published_at": _at(9),
    }


def _attachment(
    project: Project, batch: int, filename: str, **values: Any
) -> Attachment:
    return Attachment(
        project_id=project.id,
        batch=batch,
        title="Palette",
        filename=filename,
        content_type="text/markdown",
        size=len(_CONTENT),
        sha256=hashlib.sha256(_CONTENT).hexdigest(),
        content=_CONTENT,
        copied_at=_at(9),
        **values,
    )


class TestViewService:
    def test_reference_lists_decision_34s_values(
        self, container: ServiceContainer
    ) -> None:
        assert _json(container.view_service().reference()) == {
            "readonly": READONLY,
            "confirmation_reasons": [
                {
                    "code": "auto-pilot-off",
                    "name": "Auto pilot off",
                    "description": (
                        "A granted act (a push that deploys, a prd apply or"
                        " promotion, an operator action Pilot can run), asked"
                        " only while auto pilot is off."
                    ),
                    "asks_under_autopilot": False,
                },
                {
                    "code": "irreversible",
                    "name": "Irreversible",
                    "description": (
                        "An irreversible act, of the kept column: asked under"
                        " auto pilot too."
                    ),
                    "asks_under_autopilot": True,
                },
                {
                    "code": "product-hold",
                    "name": "Product hold",
                    "description": (
                        "A product hold, of the kept column: asked under auto pilot too."
                    ),
                    "asks_under_autopilot": True,
                },
                {
                    "code": "rider",
                    "name": "Rider",
                    "description": (
                        "A push with riders, other commits going out with it,"
                        " asked only while auto pilot is off."
                    ),
                    "asks_under_autopilot": False,
                },
                {
                    "code": "self-approval",
                    "name": "Self-approval",
                    "description": (
                        "Self-approval, of the kept column: asked under auto pilot too."
                    ),
                    "asks_under_autopilot": True,
                },
                {
                    "code": "standing-grant",
                    "name": "Standing grant",
                    "description": (
                        "A standing grant, a permission meant to outlast the project"
                        " or reach past it, of the kept column: asked under auto"
                        " pilot too."
                    ),
                    "asks_under_autopilot": True,
                },
            ],
            "item_kinds": [
                {"code": "action", "name": "Action", "form": "prose"},
                {
                    "code": "archive_question",
                    "name": "Archive question",
                    "form": "prose",
                },
                {"code": "card_wait", "name": "Card wait", "form": "wait"},
                {"code": "confirmation", "name": "Confirmation", "form": "prose"},
                {
                    "code": "debrief_notice",
                    "name": "Debrief notice",
                    "form": "debrief_notice",
                },
                {"code": "decision", "name": "Decision", "form": "prose"},
                {"code": "document", "name": "Document", "form": "prose"},
                {"code": "notice", "name": "Notice", "form": "prose"},
                {"code": "opening", "name": "Opening", "form": "prose"},
                {"code": "question", "name": "Question", "form": "prose"},
                {"code": "review", "name": "Review", "form": "prose"},
                {"code": "timed_wait", "name": "Timed wait", "form": "wait"},
                {"code": "work", "name": "Work", "form": "work"},
            ],
            "task_statuses": ["pending", "in_progress", "done"],
        }

    def test_the_confirmation_reasons_are_in_references_order(
        self, container: ServiceContainer
    ) -> None:
        views = container.view_service()
        reference = _json(views.reference())

        assert [reason.code for reason in views.confirmation_reasons()] == [
            reason["code"] for reason in reference["confirmation_reasons"]
        ]

    def test_a_drafts_timeline_has_no_items(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert _json(container.view_service().timeline(project)) == {
            "readonly": READONLY,
            "project": {
                "id": str(project.id),
                "folder": f"draft-{project.number}",
                "name": None,
                "state": "draft",
                "archived": False,
                "autopilot": False,
            },
            "items": [],
            "attachments": [],
        }

    def test_the_timeline_shows_items_in_the_files_vocabulary(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        project.slug = "badge-colours"
        project.state_code = ProjectState.OPEN
        project.name = "Badge colours"
        project.autopilot = True
        session.add(
            PlanTask(
                project_id=project.id,
                task_id="pick",
                position=1,
                title="Pick a colour",
                status_code=TaskStatus.PENDING,
            )
        )
        session.flush()
        opening = Item(
            project_id=project.id,
            seq=1,
            kind_code="opening",
            title="Badge colours",
            created_by_user_id=person.id,
            created_at=_at(9),
        )
        decision = Item(
            project_id=project.id,
            seq=2,
            kind_code="decision",
            title="Which colour for the badge?",
            plan_task_id="pick",
            urgent=True,
            for_user_id=person.id,
            created_by_session_id=project_session.id,
            created_at=_at(9, 30),
            done_at=_at(10),
            done_cause_code="answered",
            done_by_user_id=person.id,
        )
        session.add_all([opening, decision])
        session.flush()
        session.add_all(
            [
                Document(
                    id=opening.id, path="items/1-badge-colours.md", **_published("")
                ),
                Document(
                    id=decision.id,
                    path="items/2-which-colour-for-the-badge.md",
                    summary="Blue or green.",
                    **_published(""),
                ),
            ]
        )
        draft_copy = _attachment(
            project, 1, "project.md", source_code=AttachmentSource.DRAFT
        )
        survey = _attachment(
            project,
            2,
            "survey/colours.md",
            source_code=AttachmentSource.FILE,
            source_environment_id=environment.id,
            source_path="/work/Example/colours.md",
            created_by_session_id=project_session.id,
        )
        session.add_all([draft_copy, survey])
        session.flush()
        session.add_all(
            [
                ItemAttachment(
                    item_id=opening.id,
                    attachment_id=draft_copy.id,
                    position=1,
                    attached_at=_at(9),
                ),
                ItemAttachment(
                    item_id=decision.id,
                    attachment_id=survey.id,
                    position=1,
                    attached_at=_at(9, 30),
                ),
            ]
        )
        session.flush()

        assert _json(container.view_service().timeline(project)) == {
            "readonly": READONLY,
            "project": {
                "id": str(project.id),
                "folder": "badge-colours",
                "name": "Badge colours",
                "state": "open",
                "archived": False,
                "autopilot": True,
            },
            "items": [
                {
                    "id": str(opening.id),
                    "seq": 1,
                    "kind": "opening",
                    "title": "Badge colours",
                    "path": "items/1-badge-colours.md",
                    "step": None,
                    "urgent": False,
                    "for": None,
                    "summary": None,
                    "created_at": "2026-10-12T09:00:00Z",
                    "done": None,
                    "attachments": [
                        {"id": str(draft_copy.id), "path": "attachments/1/project.md"}
                    ],
                    "notes": [],
                    "alert": None,
                },
                {
                    "id": str(decision.id),
                    "seq": 2,
                    "kind": "decision",
                    "title": "Which colour for the badge?",
                    "path": "items/2-which-colour-for-the-badge.md",
                    "step": "pick",
                    "urgent": True,
                    "for": "ada",
                    "summary": "Blue or green.",
                    "created_at": "2026-10-12T09:30:00Z",
                    "done": {
                        "at": "2026-10-12T10:00:00Z",
                        "cause": "answered",
                        "by": "ada",
                    },
                    "attachments": [
                        {
                            "id": str(survey.id),
                            "path": "attachments/2/survey/colours.md",
                        }
                    ],
                    "notes": [],
                    "alert": None,
                },
            ],
            "attachments": [
                {
                    "id": str(draft_copy.id),
                    "path": "attachments/1/project.md",
                    "title": "Palette",
                    "source": None,
                },
                {
                    "id": str(survey.id),
                    "path": "attachments/2/survey/colours.md",
                    "title": "Palette",
                    "source": "example-env-1:/work/Example/colours.md",
                },
            ],
        }

    def test_a_registered_document_with_no_text_names_no_path(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        item = documents.register(
            project, project_session, "/work/Example/refinement.md"
        ).item

        [entry] = _json(container.view_service().timeline(project))["items"]
        assert (entry["id"], entry["kind"], entry["title"], entry["path"]) == (
            str(item.id),
            "review",
            None,
            None,
        )

        documents.publish(session.get_one(Document, item.id), "# Refinement\n")

        [entry] = _json(container.view_service().timeline(project))["items"]
        assert (entry["title"], entry["path"]) == (
            "Refinement",
            "inbox/1-refinement.md",
        )

    def test_an_items_attachments_keep_their_order_on_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        item: Item,
    ) -> None:
        first = _attachment(project, 2, "b.md", source_code=AttachmentSource.DRAFT)
        second = _attachment(project, 1, "a.md", source_code=AttachmentSource.DRAFT)
        session.add_all([first, second])
        session.flush()
        session.add_all(
            [
                ItemAttachment(
                    item_id=item.id,
                    attachment_id=second.id,
                    position=2,
                    attached_at=_at(9),
                ),
                ItemAttachment(
                    item_id=item.id,
                    attachment_id=first.id,
                    position=1,
                    attached_at=_at(9),
                ),
            ]
        )
        session.flush()

        timeline = _json(container.view_service().timeline(project))

        assert [a["path"] for a in timeline["items"][0]["attachments"]] == [
            "attachments/2/b.md",
            "attachments/1/a.md",
        ]
        assert [a["path"] for a in timeline["attachments"]] == [
            "attachments/1/a.md",
            "attachments/2/b.md",
        ]

    def test_a_done_line_without_a_person_names_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        item: Item,
    ) -> None:
        item.done_at = _at(10)
        item.done_cause_code = "turn_ended"
        session.flush()

        timeline = _json(container.view_service().timeline(project))

        assert timeline["items"][0]["done"] == {
            "at": "2026-10-12T10:00:00Z",
            "cause": "turn_ended",
            "by": None,
        }
        assert timeline["items"][0]["path"] is None

    def test_a_debrief_notice_is_its_items_row_with_no_debrief_it_carries(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """DB 611, 328: its kind, title, task and done, as a wait's row has,
        with no lines where the pass wrote none, and nothing of the debriefs
        it carries, their figures included, which no chat reads."""
        container.record_service().place_work(project, project_session, "Renaming")
        notice = placed_notice(session, container, project, project_session)
        session.get_one(Work, project_session.id).debrief_figures = FIGURES
        session.flush()

        rendering = container.view_service().timeline(project)

        assert _json(rendering)["items"][2] == {
            "id": str(notice.id),
            "seq": 3,
            "kind": "debrief_notice",
            "title": "Debrief · Renaming",
            "path": None,
            "step": None,
            "urgent": False,
            "for": None,
            "summary": None,
            "created_at": utc_time(notice.created_at),
            "done": None,
            "attachments": [],
            "notable": [],
        }
        assert DEBRIEF not in rendering.text
        assert FIGURES not in rendering.text

    def test_a_debrief_notice_carries_pilots_lines_of_its_works_in_their_order(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 611: the `debrief_notable` of each Work it carries, in the
        Works' order on the timeline, a Work with none giving none; no other
        row has the key, and another notice's lines stay its own. The order
        is the timeline's, whatever order the database hands the Works back
        in: the same Works, the planning's and the run's places on the
        timeline exchanged, give the lines the other way round."""
        records = container.record_service()

        def done(title: str, lines: str | None, **debrief: Any) -> models.Session:
            run = models.Session(
                project_id=project.id,
                environment_id=environment.id,
                kind_code="work",
                cwd="/work/Example",
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.RUNNING,
            )
            session.add(run)
            session.flush()
            records.place_work(project, run, title)
            give_debrief(session, run, **debrief).debrief_notable = lines
            at = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)
            records.work_done(run.id, at)
            pass_ended(session, container, project, run, at)
            return run

        def shown() -> list[tuple[str, list[str] | None]]:
            """The rows but the passes' own."""
            rendering = container.view_service().timeline(project)
            assert DEBRIEF not in rendering.text
            return [
                (row["title"], row.get("notable"))
                for row in _json(rendering)["items"]
                if row["title"] != "Pre-ruling"
            ]

        subject = "Slice 4 · The tent list"
        planning = session.get_one(
            Item,
            done(
                "Planning",
                "The plan took two rounds.",
                subject=subject,
                completes=False,
            ).id,
        )
        done("Planning again", None, subject=subject, completes=False)
        done("Renaming", "Another notice's lines.")
        running = session.get_one(
            Item, done("Running", "Its first stop.", subject=subject).id
        )

        assert shown() == [
            ("Planning", None),
            ("Planning again", None),
            ("Renaming", None),
            ("Debrief · Renaming", ["Another notice's lines."]),
            ("Running", None),
            (
                f"Debrief · {subject}",
                ["The plan took two rounds.", "Its first stop."],
            ),
        ]

        # An item's `seq` is unique in its project at every statement, so the
        # exchange goes through a place no item has.
        first, last = planning.seq, running.seq
        for item, seq in ((planning, last + 100), (running, first), (planning, last)):
            item.seq = seq
            session.flush()

        assert shown() == [
            ("Running", None),
            ("Planning again", None),
            ("Renaming", None),
            ("Debrief · Renaming", ["Another notice's lines."]),
            ("Planning", None),
            (
                f"Debrief · {subject}",
                ["Its first stop.", "The plan took two rounds."],
            ),
        ]

    def test_a_wait_carries_what_it_waits_on_its_firings_and_its_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        card, marked, finished = (
            Item(
                project_id=project.id,
                seq=seq,
                kind_code=kind,
                title=title,
                created_by_session_id=project_session.id,
                created_at=_at(9),
                **done,
            )
            for seq, kind, title, done in (
                (1, "card_wait", "The night shift takes SR-1 and SR-4", {}),
                (
                    2,
                    "timed_wait",
                    "ESO refreshes",
                    {
                        "done_at": _at(10),
                        "done_cause_code": "marked",
                        "done_by_user_id": pilot.id,
                        "consumed_at": _at(10),
                        "consumed_session_id": project_session.id,
                    },
                ),
                (
                    3,
                    "timed_wait",
                    "A 24-hour soak",
                    {
                        "done_at": _at(11),
                        "done_cause_code": "finished",
                        "done_by_user_id": person.id,
                    },
                ),
            )
        )
        session.add_all([card, marked, finished])
        session.flush()
        transition = CardTransition(
            card="SR-4",
            from_state="In Progress",
            to_state="Done",
            at=_at(9, 30),
            by="pieter",
            received_at=_at(9, 31),
        )
        session.add_all(
            [
                Wait(
                    id=card.id,
                    kind_code="card_wait",
                    cards=["SR-1", "SR-4"],
                    states=["Done", "Won't fix"],
                ),
                Wait(
                    id=marked.id,
                    kind_code="timed_wait",
                    due_at=_at(9, 45),
                    done_note="Read the ESO sync at 09:46; the importer goes on",
                ),
                Wait(id=finished.id, kind_code="timed_wait", due_at=_at(12)),
                transition,
            ]
        )
        session.flush()
        session.add_all(
            [
                WaitFiring(
                    wait_id=card.id,
                    wait_kind_code="card_wait",
                    seq=2,
                    cause_code=FiringCause.REQUESTED,
                    requested_by_user_id=person.id,
                    fired_at=_at(9, 40),
                ),
                WaitFiring(
                    wait_id=card.id,
                    wait_kind_code="card_wait",
                    seq=1,
                    cause_code=FiringCause.TRANSITION,
                    transition_id=transition.id,
                    fired_at=_at(9, 31),
                ),
                WaitFiring(
                    wait_id=marked.id,
                    wait_kind_code="timed_wait",
                    seq=1,
                    cause_code=FiringCause.DUE,
                    fired_at=_at(9, 45),
                ),
            ]
        )
        session.flush()

        items = _json(container.view_service().timeline(project))["items"]

        common = {
            "path": None,
            "step": None,
            "urgent": False,
            "for": None,
            "summary": None,
            "created_at": "2026-10-12T09:00:00Z",
            "attachments": [],
        }
        assert items == [
            {
                "id": str(card.id),
                "seq": 1,
                "kind": "card_wait",
                "title": "The night shift takes SR-1 and SR-4",
                **common,
                "done": None,
                "cards": ["SR-1", "SR-4"],
                "states": ["Done", "Won't fix"],
                "firings": [
                    {
                        "seq": 1,
                        "cause": "transition",
                        "fired_at": "2026-10-12T09:31:00Z",
                        "transition": {
                            "card": "SR-4",
                            "from": "In Progress",
                            "to": "Done",
                            "at": "2026-10-12T09:30:00Z",
                            "by": "pieter",
                        },
                        "requested_by": None,
                        "job": None,
                    },
                    {
                        "seq": 2,
                        "cause": "requested",
                        "fired_at": "2026-10-12T09:40:00Z",
                        "transition": None,
                        "requested_by": "ada",
                        "job": None,
                    },
                ],
            },
            {
                "id": str(marked.id),
                "seq": 2,
                "kind": "timed_wait",
                "title": "ESO refreshes",
                **common,
                "done": {
                    "at": "2026-10-12T10:00:00Z",
                    "cause": "marked",
                    "by": "agent",
                    "note": "Read the ESO sync at 09:46; the importer goes on",
                },
                "due_at": "2026-10-12T09:45:00Z",
                "firings": [
                    {
                        "seq": 1,
                        "cause": "due",
                        "fired_at": "2026-10-12T09:45:00Z",
                        "transition": None,
                        "requested_by": None,
                        "job": None,
                    }
                ],
            },
            {
                "id": str(finished.id),
                "seq": 3,
                "kind": "timed_wait",
                "title": "A 24-hour soak",
                **common,
                "done": {
                    "at": "2026-10-12T11:00:00Z",
                    "cause": "finished",
                    "by": "ada",
                    "note": None,
                },
                "due_at": "2026-10-12T12:00:00Z",
                "firings": [],
            },
        ]

    def test_a_prose_items_row_carries_pilots_notes_and_its_alert(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        camp = documents.bear_item(
            project, "document", "Camp plan", project_session, NOTED
        )
        site = documents.bear_item(
            project, "decision", "Camp site", project_session, SITE
        )
        turn = a_turn(session, project_session)
        noted(session, camp, "Q1", turn, text="The lake froze.")
        on_q1 = noted(
            session,
            camp,
            "Q1",
            turn,
            suggested_answer="On the hill",
            suggested_note="The lake froze over",
        )
        on_a1 = noted(
            session,
            camp,
            "A1",
            turn,
            offer="Book the gear",
            offer_taken_at=_at(10),
            offer_taken_by_user_id=person.id,
        )
        whole = noted(session, camp, None, turn, text="Read the survey first.")
        noted(session, site, "D1", turn, text="Gone.", withdrawn=True)
        alert = alerted(session, camp, site, "D1", turn, "Pick the site first.")
        for row in (on_q1, on_a1, whole, alert):
            session.refresh(row)

        items = _json(container.view_service().timeline(project))["items"]

        assert [(item["notes"], item["alert"]) for item in items] == [
            (
                [
                    {
                        "block": None,
                        "text": "Read the survey first.",
                        "suggested_answer": None,
                        "suggested_note": None,
                        "offer": None,
                        "offer_taken": False,
                        "at": utc_time(whole.created_at),
                    },
                    {
                        "block": "Q1",
                        "text": None,
                        "suggested_answer": "On the hill",
                        "suggested_note": "The lake froze over",
                        "offer": None,
                        "offer_taken": False,
                        "at": utc_time(on_q1.created_at),
                    },
                    {
                        "block": "A1",
                        "text": None,
                        "suggested_answer": None,
                        "suggested_note": None,
                        "offer": "Book the gear",
                        "offer_taken": True,
                        "at": utc_time(on_a1.created_at),
                    },
                ],
                {
                    "text": "Pick the site first.",
                    "awaits": f"{site.id}/D1",
                    "at": utc_time(alert.created_at),
                },
            ),
            ([], None),
        ]

    def test_a_row_that_is_no_prose_items_carries_no_notes(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(
            project, project_session, "Pitch the tent", repo="example/Camp"
        )

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry["kind"] == "work"
        assert "notes" not in entry
        assert "alert" not in entry

    def test_a_work_items_row_carries_its_runs_facts_beside_the_common_keys(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        project_session.model = "opus"
        project_session.reasoning_effort = "xhigh"
        project_session.controller_session = "camp-1"
        container.record_service().place_work(
            project, project_session, "Pitch the tent", repo="example/Camp"
        )
        placed = session.get_one(Item, project_session.id)

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry == {
            "id": str(project_session.id),
            "seq": 1,
            "kind": "work",
            "title": "Pitch the tent",
            "path": None,
            "step": None,
            "urgent": False,
            "for": None,
            "summary": None,
            "created_at": utc_time(placed.created_at),
            "done": None,
            "attachments": [],
            "repo": "example/Camp",
            "environment": environment.id,
            "cwd": "/work/Example",
            "model": "opus",
            "reasoning_effort": "xhigh",
            "session": "camp-1",
            "state": "running",
            "session_kind": "work",
            "brief": None,
        }

    def test_a_jobs_row_carries_them_with_no_repository(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            model="opus",
            reasoning_effort="high",
            controller_session="pilotprojects-3",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(job)
        session.flush()
        container.record_service().place_work(
            project, job, "Setting up the project", trigger=WorkTrigger.SETUP
        )

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert {key: entry[key] for key in _RUN_FACTS} == {
            "repo": None,
            "environment": environment.id,
            "cwd": "/work/PilotProjects",
            "model": "opus",
            "reasoning_effort": "high",
            "session": "pilotprojects-3",
            "state": "running",
            "session_kind": "job",
            "brief": None,
        }

    def test_a_run_not_yet_started_is_null_but_its_repository_and_no_other_kind_has_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        item: Item,
    ) -> None:
        run = models.Session(
            project_id=project.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="3" * 64,
            state_code=SessionState.STARTING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Pitch the tent", repo="example/Camp"
        )

        decision, work = _json(container.view_service().timeline(project))["items"]

        assert (decision["kind"], work["kind"]) == ("decision", "work")
        assert not set(_RUN_FACTS) & set(decision)
        assert {key: work[key] for key in _RUN_FACTS} == {
            "repo": "example/Camp",
            "environment": None,
            "cwd": "/work/Example",
            "model": None,
            "reasoning_effort": None,
            "session": None,
            "state": "starting",
            "session_kind": "work",
            "brief": None,
        }

    @pytest.mark.parametrize("state", list(SessionState))
    def test_a_rows_state_is_its_sessions_as_the_record_holds_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        """F74.1: the state as stored, with nothing derived from it."""
        container.record_service().place_work(project, project_session, "Pitch it")
        project_session.state_code = state
        session.flush()

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry["state"] == state.value

    def test_a_done_rows_state_stays_its_sessions(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        records = container.record_service()
        records.place_work(project, project_session, "Pitch the tent")
        project_session.state_code = SessionState.IDLE
        records.work_done(project_session.id, datetime.now(UTC))

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry["done"]["cause"] == "turn_ended"
        assert (entry["state"], entry["session_kind"]) == ("idle", "work")

    def test_a_workers_run_names_its_brief_and_a_later_run_its_conversations_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 652: every run of a conversation shows the brief its first run
        was given, a run not yet on a conversation its own, a job none."""
        records = container.record_service()

        def run(title: str, conversation: str | None, kind: str = "work") -> None:
            placed = models.Session(
                project_id=project.id,
                environment_id=environment.id,
                kind_code=kind,
                conversation_id=conversation,
                cwd="/work/Example",
                token_hash=hashlib.sha256(title.encode()).hexdigest(),
                state_code=SessionState.IDLE,
            )
            session.add(placed)
            session.flush()
            records.place_work(
                project,
                placed,
                title,
                trigger=WorkTrigger.SETUP if kind == "job" else None,
                brief=None if title.startswith("Its") or kind == "job" else "Do it.",
            )

        run("Pitch the tent", "c-1")
        run("Setting up", None, kind="job")
        run("Fold the chairs", None)
        run("Its follow-up", "c-1")
        run("Its clarification", "c-1")
        run("Its own run", "c-2")

        items = _json(container.view_service().timeline(project))["items"]

        assert [(item["title"], item["brief"]) for item in items] == [
            ("Pitch the tent", "briefs/1-pitch-the-tent.md"),
            ("Setting up", None),
            ("Fold the chairs", "briefs/3-fold-the-chairs.md"),
            ("Its follow-up", "briefs/1-pitch-the-tent.md"),
            ("Its clarification", "briefs/1-pitch-the-tent.md"),
            ("Its own run", None),
        ]

    def test_run_moved_tells_the_bus_of_a_work_items_timeline_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(
            project, project_session, "Pitch the tent", repo="example/Camp"
        )
        chat = open_chat(session, project)
        clear_after_commit_callbacks()
        views = container.view_service()
        with scoped_session(container):
            # Before the write: an event of the chat's would carry the hash
            # before it, and so stand beside the work item's, not merge into it.
            views.run_moved(chat)
            project_session.controller_session = "camp-1"
            views.run_moved(project_session)
            assert engine_events == []

        [entry] = _json(views.timeline(project))["items"]
        assert entry["session"] == "camp-1"
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json", views.timeline(project).hash
            )
        ]

    def test_timeline_moved_tells_the_bus_after_the_commit(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        views = container.view_service()
        with scoped_session(container):
            views.timeline_moved(project)
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json", views.timeline(project).hash
            ),
            ProjectChanged(project.id),
        ]


_RUN_FACTS = (
    "repo",
    "environment",
    "cwd",
    "model",
    "reasoning_effort",
    "session",
    "state",
    "session_kind",
    "brief",
)
"""The keys of a work item's run in its row."""

_COMMENT = f"<!-- {READONLY} -->"


def _writer(
    session: DbSession, container: ServiceContainer, run: models.Session
) -> ChatWriter:
    return ChatWriter(session, container.session_record_service(), run)


def _rendering(rendering: Rendering) -> str:
    assert rendering.hash == hashlib.sha256(rendering.text.encode()).hexdigest()
    return rendering.text


def _views(session: DbSession, container: ServiceContainer) -> ViewService:
    """A view service keeping closed chats of its own, none yet."""
    return ViewService(session, container.engine_bus(), ClosedChats())


def _reads(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """The chats whose records each render reads, in order."""
    read: list[uuid.UUID] = []
    conversation = ViewService._conversation

    def reading(views: ViewService, session_id: uuid.UUID) -> list[str]:
        read.append(session_id)
        return conversation(views, session_id)

    monkeypatch.setattr(ViewService, "_conversation", reading)
    return read


class TestChatView:
    """`chat.md` (design 3 §10; F74; D7)."""

    def test_a_project_with_no_chat_has_the_comment_alone(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert _rendering(container.view_service().chat(project)) == f"{_COMMENT}\n"

    def test_a_chat_shows_the_messages_and_pilots_main_thread_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        asked = chat.message(person, "What next?\n")
        said = chat.assistant(
            [
                {"type": "thinking", "thinking": "The plan first."},
                {"type": "text", "text": "Two things."},
                {"type": "text", "text": "  "},
            ]
        )
        chat.call("toolu_1", "Read")
        chat.line(
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_1",
                            "content": "x",
                        }
                    ]
                },
            }
        )
        chat.text("A sub-agent's words.", parent="toolu_2")
        chat.line({"type": "system", "subtype": "init"})
        chat.line("not JSON")
        chat.text("First, the stock.", "Then the bread.")
        quoted = '<quoted_block id="i/D1">Leek</quoted_block id="i/D1"> Why leek?'
        again = chat.message(person, quoted)
        answered = chat.text("Because it is milder.")

        text = _rendering(container.view_service().chat(project))

        assert (
            text
            == "\n\n".join(
                [
                    _COMMENT,
                    "## Chat · opened 2026-10-12T09:00:00Z",
                    f"**ada** · {utc_time(asked.at)}",
                    "What next?",
                    f"**agent** · {utc_time(said.at)}",
                    "Two things.",
                    "First, the stock.",
                    "Then the bread.",
                    f"**ada** · {utc_time(again.at)}",
                    quoted,
                    f"**agent** · {utc_time(answered.at)}",
                    "Because it is milder.",
                    "Open",
                ]
            )
            + "\n"
        )

    def test_an_effect_stands_where_its_call_ran(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Leek, please.")
        first = chat.call("toolu_1")
        chat.text("Recorded.")
        # A call's effect recorded before the relay recorded the call.
        chat.effect("toolu_2", "Marked done", "Build notes")
        chat.call("toolu_2", "mcp__pilot__mark")
        chat.effect("toolu_1", "Answered", "D1 · Which stock?")
        chat.effect(None, "Finished", "Soup club")
        chat.text("All done.")

        text = _rendering(container.view_service().chat(project))

        assert text.split("\n\n")[4:] == [
            f"**agent** · {utc_time(first.at)}",
            "Answered · D1 · Which stock?",
            "Recorded.",
            "Marked done · Build notes",
            "Finished · Soup club",
            "All done.",
            "Open\n",
        ]

    def test_a_chat_pilot_speaks_first_in_opens_with_its_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.server_turn("Your save of `draft-1/project.md` is held.")
        fixed = chat.effect("toolu_1", "Added", "Action · Store the key")

        text = _rendering(container.view_service().chat(project))

        assert text.split("\n\n")[2:] == [
            f"**agent** · {utc_time(fixed.at)}",
            "Added · Action · Store the key",
            "Open\n",
        ]

    def test_the_chats_are_oldest_first_the_definition_chat_first_each_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        earlier = open_chat(session, project, opened_at=_at(10))
        close_chat(session, earlier, _at(10, 30), CloseCause.TIMEOUT)
        definition = open_chat(
            session, project, kind=ChatKind.DEFINITION, opened_at=_at(12)
        )
        close_chat(session, definition, _at(12, 5), CloseCause.CREATED)
        later = open_chat(session, project, opened_at=_at(11))
        _writer(session, container, later).message(person, "Later.")

        text = _rendering(container.view_service().chat(project))

        assert [
            paragraph
            for paragraph in text.rstrip("\n").split("\n\n")
            if paragraph.startswith(("## ", "Closed", "Open"))
        ] == [
            "## Chat · opened 2026-10-12T12:00:00Z",
            "Closed 2026-10-12T12:05:00Z",
            "## Chat · opened 2026-10-12T10:00:00Z",
            "Closed 2026-10-12T10:30:00Z",
            "## Chat · opened 2026-10-12T11:00:00Z",
            "Open",
        ]
        assert [listed.chat.id for listed in project_chats(session, project.id)] == [
            definition.id,
            earlier.id,
            later.id,
        ]

    def test_a_closed_chat_is_read_once_and_an_open_one_at_every_render(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        closed = open_chat(session, project, opened_at=_at(9))
        _writer(session, container, closed).message(person, "Earlier.")
        close_chat(session, closed, _at(9, 30), CloseCause.TIMEOUT)
        running = open_chat(session, project, opened_at=_at(10))
        _writer(session, container, running).message(person, "Now.")
        views = _views(session, container)
        read = _reads(monkeypatch)

        first = views.chat(project)
        again = views.chat(project)

        assert again == first
        assert "Earlier." in first.text
        assert read == [closed.id, running.id, running.id]

    def test_the_containers_view_services_share_one_read_of_a_closed_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Each request and transaction builds a ViewService of its own; the
        # container hands every one the same ClosedChats.
        closed = open_chat(session, project, opened_at=_at(9))
        _writer(session, container, closed).message(person, "Earlier.")
        close_chat(session, closed, _at(9, 30), CloseCause.TIMEOUT)
        one, other = container.view_service(), container.view_service()
        read = _reads(monkeypatch)

        first = one.chat(project)
        again = other.chat(project)

        assert one is not other
        assert again == first
        assert "Earlier." in first.text
        assert read == [closed.id]

    def test_a_record_a_closed_chat_takes_after_its_render_shows_in_the_next(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        # A Finish or Reopen while the chat's start sends its brief leaves the
        # turn's records after the close (slice 022's B7).
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Finish it.")
        close_chat(session, run, _at(9, 30), CloseCause.FINISHED)
        views = _views(session, container)
        views.chat(project)

        chat.text("Finished.")

        assert "Finished." in _rendering(views.chat(project))

    def test_a_record_taken_while_a_closed_chat_is_read_shows_in_the_next_render(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Finish it.")
        close_chat(session, run, _at(9, 30), CloseCause.FINISHED)
        views = _views(session, container)
        conversation = ViewService._conversation
        late: list[str] = []

        def reading(views: ViewService, session_id: uuid.UUID) -> list[str]:
            paragraphs = conversation(views, session_id)
            if not late:
                late.append("Late.")
                chat.text("Late.")
            return paragraphs

        monkeypatch.setattr(ViewService, "_conversation", reading)

        assert "Late." not in views.chat(project).text
        assert "Late." in _rendering(views.chat(project))

    def test_a_record_rolled_back_never_shows_once_another_takes_its_place(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Finish it.")
        close_chat(session, run, _at(9, 30), CloseCause.FINISHED)
        views = _views(session, container)
        nested = session.begin_nested()
        chat.text("Rolled back.")
        assert "Rolled back." in views.chat(project).text
        nested.rollback()

        chat.text("Kept.")

        text = _rendering(views.chat(project))
        assert "Kept." in text
        assert "Rolled back." not in text

    def test_another_projects_chats_are_not_in_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _writer(session, container, open_chat(session, other)).message(person, "Hi.")

        assert _rendering(container.view_service().chat(project)) == f"{_COMMENT}\n"

    def test_a_record_it_shows_moves_its_hash_after_the_commit(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project)
        chat = _writer(session, container, run)
        path = f"draft-{project.number}/chat.md"
        views = container.view_service()

        with scoped_session(container):
            chat.message(person, "What next?")
            assert engine_events == []
        sent = views.chat(project).hash
        with scoped_session(container):
            chat.text("Two things.")
        said = views.chat(project).hash
        with scoped_session(container):
            chat.call("toolu_1")
        with scoped_session(container):
            chat.effect("toolu_1", "Answered", "D1 · Which stock?")

        assert engine_events == [
            TreeHashMoved(path, sent),
            TreeHashMoved(path, said),
            TreeHashMoved(path, said),
            TreeHashMoved(path, views.chat(project).hash),
        ]

    def test_a_record_it_does_not_show_moves_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        person: User,
    ) -> None:
        chat = _writer(session, container, open_chat(session, project))
        chat.message(person, "What next?")
        records = container.session_record_service()
        clear_after_commit_callbacks()

        with scoped_session(container):
            chat.line({"type": "system", "subtype": "init"})
            chat.assistant([{"type": "thinking", "thinking": "Hm."}])
            chat.text("A sub-agent's words.", parent="toolu_2")
            records.append(chat.run.id, RecordKind.SERVER, payload={"type": "closed"})
            assert chat.turn is not None
            records.append(
                chat.run.id,
                RecordKind.RESULT,
                payload={"turn": 1, "isError": False},
                turn_id=chat.turn.id,
                raw_offset=900,
                controller_session="session-1",
            )

        assert engine_events == []

    def test_a_work_sessions_record_moves_no_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project_session: models.Session,
    ) -> None:
        chat = _writer(session, container, project_session)
        chat.server_turn("Build it.")

        with scoped_session(container):
            chat.text("Built.")

        assert engine_events == []

    def test_chats_moved_tells_the_bus_of_the_file_and_the_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        views = container.view_service()
        with scoped_session(container):
            views.chats_moved(project)
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/chat.md", views.chat(project).hash),
            ProjectChanged(project.id),
        ]


@pytest.fixture
def caller(session: DbSession) -> Environment:
    """The environment a conversation is opened from."""
    row = Environment(id="example-recipebox-1a2b3c", name="RecipeBox-2", exempt=False)
    session.add(row)
    session.flush()
    return row


_HEADING = (
    "## Conversation with a session in RecipeBox-2"
    " (example-recipebox-1a2b3c, session ui-sweep-triage)"
)


class TestConversationsInChatView:
    """A conversation's transcript in `chat.md`, beside the chats' (F150.12)."""

    def test_a_conversation_stands_under_a_heading_naming_its_caller(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        service_user: User,
        caller: Environment,
    ) -> None:
        run = open_conversation(
            session,
            project,
            caller,
            caller_session="ui-sweep-triage",
            opened_at=_at(9),
        )
        conversation = _writer(session, container, run)
        asked = conversation.message(service_user, "How is the stock going?\n")
        conversation.call("toolu_1")
        conversation.effect("toolu_1", "Added", "Action · Taste the stock")
        said = conversation.text("Simmering.")
        # The server's follow-up, sent after the caller's turn ended: no `send`.
        conversation.server_turn("Your save of `soup-club/plan.json` is held.")
        conversation.text("Saved now.")
        again = conversation.message(service_user, "And the bread?")

        text = _rendering(container.view_service().chat(project))

        assert (
            text
            == "\n\n".join(
                [
                    _COMMENT,
                    f"{_HEADING} · opened 2026-10-12T09:00:00Z",
                    f"**fleet** · {utc_time(asked.at)}",
                    "How is the stock going?",
                    f"**agent** · {utc_time(asked.at)}",
                    "Added · Action · Taste the stock",
                    "Simmering.",
                    "Saved now.",
                    f"**fleet** · {utc_time(again.at)}",
                    "And the bread?",
                    "Open",
                ]
            )
            + "\n"
        )
        assert said.at >= asked.at

    def test_its_heading_names_the_caller_as_its_brief_does(
        self, caller: Environment
    ) -> None:
        assert CONVERSATION_HEADING == "Conversation with a session in"
        assert (
            f"## {CONVERSATION_HEADING} {caller_named(caller, 'ui-sweep-triage')}"
            == (_HEADING)
        )

    def test_one_whose_call_named_no_session_is_headed_by_its_environment_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        caller: Environment,
    ) -> None:
        open_conversation(session, project, caller, opened_at=_at(9))

        text = _rendering(container.view_service().chat(project))

        assert text == (
            f"{_COMMENT}\n\n"
            "## Conversation with a session in RecipeBox-2 (example-recipebox-1a2b3c)"
            " · opened 2026-10-12T09:00:00Z\n\n"
            "Open\n"
        )

    def test_the_chats_and_the_conversations_are_in_the_order_they_opened(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        caller: Environment,
    ) -> None:
        """The definition chat first, as among the chats alone; each closed
        one ends with its close's stamp."""
        first = open_conversation(
            session, project, caller, caller_session="one", opened_at=_at(9)
        )
        close_conversation(session, first, _at(9, 30), CloseCause.ENDED)
        chat = open_chat(session, project, opened_at=_at(10))
        close_chat(session, chat, _at(10, 30), CloseCause.TIMEOUT)
        open_conversation(
            session, project, caller, caller_session="two", opened_at=_at(11)
        )
        definition = open_chat(
            session, project, kind=ChatKind.DEFINITION, opened_at=_at(12)
        )
        close_chat(session, definition, _at(12, 5), CloseCause.CREATED)
        open_chat(session, project, opened_at=_at(13))
        open_conversation(session, project, caller, opened_at=_at(14))
        named = (
            "## Conversation with a session in RecipeBox-2 (example-recipebox-1a2b3c"
        )

        text = _rendering(container.view_service().chat(project))

        assert [
            paragraph
            for paragraph in text.rstrip("\n").split("\n\n")
            if paragraph.startswith(("## ", "Closed", "Open"))
        ] == [
            "## Chat · opened 2026-10-12T12:00:00Z",
            "Closed 2026-10-12T12:05:00Z",
            f"{named}, session one) · opened 2026-10-12T09:00:00Z",
            "Closed 2026-10-12T09:30:00Z",
            "## Chat · opened 2026-10-12T10:00:00Z",
            "Closed 2026-10-12T10:30:00Z",
            f"{named}, session two) · opened 2026-10-12T11:00:00Z",
            "Open",
            "## Chat · opened 2026-10-12T13:00:00Z",
            "Open",
            f"{named}) · opened 2026-10-12T14:00:00Z",
            "Open",
        ]
        # The chats a person reads are the chats alone.
        assert len(project_chats(session, project.id)) == 3

    def test_a_closed_conversation_is_read_once_until_it_takes_a_record(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        service_user: User,
        caller: Environment,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A stopped turn of an ended conversation ends after its close."""
        run = open_conversation(session, project, caller, opened_at=_at(9))
        conversation = _writer(session, container, run)
        conversation.message(service_user, "Earlier.")
        close_conversation(session, run, _at(9, 30), CloseCause.ENDED)
        views = _views(session, container)
        read = _reads(monkeypatch)

        first = views.chat(project)
        again = views.chat(project)

        assert again == first
        assert "Earlier." in first.text
        assert read == [run.id]

        conversation.text("One more line.")

        assert "One more line." in views.chat(project).text

    def test_another_projects_conversations_are_not_in_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        service_user: User,
        caller: Environment,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        run = open_conversation(session, other, caller)
        _writer(session, container, run).message(service_user, "Hi.")

        assert _rendering(container.view_service().chat(project)) == f"{_COMMENT}\n"

    def test_a_record_of_it_the_file_shows_moves_its_hash_after_the_commit(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        service_user: User,
        caller: Environment,
    ) -> None:
        run = open_conversation(session, project, caller)
        conversation = _writer(session, container, run)
        path = f"draft-{project.number}/chat.md"
        views = container.view_service()

        with scoped_session(container):
            conversation.message(service_user, "How is the stock going?")
            assert engine_events == []
        sent = views.chat(project).hash
        with scoped_session(container):
            conversation.text("Simmering.")
        with scoped_session(container):
            conversation.line({"type": "system", "subtype": "init"})

        assert engine_events == [
            TreeHashMoved(path, sent),
            TreeHashMoved(path, views.chat(project).hash),
        ]
        assert sent != views.chat(project).hash
