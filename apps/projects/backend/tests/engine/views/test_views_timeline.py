"""The read-only views: `reference.json` and `timeline.json`, their shapes pinned, each with its hash computed on render."""

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.views import READONLY, utc_time
from app.models import (
    Attachment,
    Document,
    Environment,
    Item,
    ItemAttachment,
    PlanTask,
    Project,
    User,
    Work,
)
from app.models.reference import (
    AttachmentSource,
    ProjectState,
    SessionState,
    TaskStatus,
)
from app.services.container import ServiceContainer
from tests.engine.views.support import _at, _json
from tests.support.debriefs import (
    DEBRIEF,
    FIGURES,
    give_debrief,
    pass_ended,
    placed_notice,
)

_CONTENT = b"# Palette\n\nThe two colours compared.\n"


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
