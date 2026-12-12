"""`plan.json`: rendered canonical from the plan's rows, and a save parsed back
into them with its notes, every fault holding the whole save (design 1 §6.2,
DB 173, 205-213); a note's id never given to a second note (DB 691); the
plan's highest note number (DB 614, 615) and highest task number (DB 692,
693); and the deferrals no note gives a home (DB 214)."""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

import pilot_dsl as dsl
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.plan import HomelessDeferral, PlanService
from app.models import (
    Document,
    Environment,
    Item,
    PlanNote,
    PlanNoteReference,
    PlanTask,
    Project,
    User,
)
from app.models.reference import ProjectState, TaskStatus
from app.services.container import ServiceContainer

TENT = """# Which tent?

```decision id=D1
options:
  - Dome
  - Tunnel
```

```decision id=D2
options:
  - North
  - South
```
"""

DEFERRED = """# Camp chores

```decision id=D1
options:
  - Dome
  - Tunnel
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: fix
```

```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""

CREATED = datetime(2026, 10, 12, 12, 34, tzinfo=UTC)

NOT_TEXT = "the plan is not text: a string holds `\\u0000` or an unpaired surrogate"

MOST_NUMBER = "9223372036854775807"
"""PostgreSQL's highest `bigint`."""


def _over_most(note_id: str) -> str:
    return (
        f"note `{note_id}`: its number is over {MOST_NUMBER},"
        " the highest a note's number can be"
    )


def _task_over_most(task_id: str) -> str:
    return (
        f"task `{task_id}`: its number is over {MOST_NUMBER},"
        " the highest a task's number can be"
    )


def _struck(note_id: str) -> str:
    return (
        f"note `{note_id}` has the id of a struck note: a note's id never names a"
        " second note, so give it a new one"
    )


# A task's title and what it waits on and the actions after it, in one: 26 words.
LONG_TITLE = (
    "Plan slice 067 once t1 is done, then ask the operator to restore the backup"
    " and re-run the import before the store's update runs on production"
)


def _long_title(subject: str, words: int) -> str:
    return (
        f"{subject}: its title is {words} words, over 25: a task's title names the task"
        " alone; what it waits on, what follows it and the actions related to it go"
        " into a note on the task"
    )


def _save(container: ServiceContainer, project: Project, data: Any) -> list[str]:
    """The messages of a save's faults; `data` is JSON's, or the bytes."""
    content = data if isinstance(data, bytes) else json.dumps(data).encode()
    faults = container.plan_service().save(project, content)
    assert all(
        fault.line is None for fault in faults if "not JSON" not in fault.message
    )
    return [fault.message for fault in faults]


def _tent(
    container: ServiceContainer, project: Project, project_session: models.Session
) -> Item:
    """An item of `project` with the blocks D1 and D2."""
    return container.document_service().bear_item(
        project, "decision", "Which tent?", project_session, TENT
    )


def _rows(session: DbSession, project: Project) -> dict[str, Any]:
    """The plan's rows as a value, to compare before and after."""
    session.flush()
    session.expire_all()
    return {
        "project": (project.ticket, project.repo),
        "tasks": [
            (
                task.task_id,
                task.task_number,
                task.position,
                task.title,
                task.status_code,
                task.removed_at,
            )
            for task in session.scalars(
                select(PlanTask)
                .where(PlanTask.project_id == project.id)
                .order_by(PlanTask.task_id)
            )
        ],
        "notes": [
            (
                note.id,
                note.note_id,
                note.note_number,
                note.plan_task_id,
                note.summary,
                note.content,
                note.deleted_at,
            )
            for note in session.scalars(
                select(PlanNote)
                .where(PlanNote.project_id == project.id)
                .order_by(PlanNote.id)
            )
        ],
        "references": _references(session),
    }


def _references(session: DbSession) -> list[tuple[int, int]]:
    return [
        (reference.plan_note_id, reference.block_id)
        for reference in session.scalars(
            select(PlanNoteReference).order_by(
                PlanNoteReference.plan_note_id, PlanNoteReference.block_id
            )
        )
    ]


def _note(session: DbSession, project: Project, note_id: str) -> PlanNote:
    """The open note of `note_id`."""
    return session.scalars(
        select(PlanNote).where(
            PlanNote.project_id == project.id,
            PlanNote.note_id == note_id,
            PlanNote.deleted_at.is_(None),
        )
    ).one()


def _task(session: DbSession, project: Project, task_id: str) -> PlanTask:
    return session.get_one(PlanTask, (project.id, task_id))


def _block_id(session: DbSession, item: Item, local_id: str) -> int:
    return session.scalars(
        select(models.Block.id).where(
            models.Block.document_id == item.id, models.Block.local_id == local_id
        )
    ).one()


def _deferrals(
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
    person: User,
    *,
    done: bool = True,
) -> Item:
    """An item of `project` whose D1 is deferred to the task `fix` and Q1 to
    the plan, done by `person` unless `done` is false."""
    item = container.document_service().bear_item(
        project, "decision", "Camp chores", project_session, DEFERRED
    )
    if done:
        container.record_service().done(item, person)
    return item


def _homeless(
    session: DbSession, project: Project, item: Item, *local_ids_to: str
) -> list[HomelessDeferral]:
    """The deferrals without a home of `item`, each `<local id>:<to>`."""
    document = f"draft-{project.number}/{session.get_one(Document, item.id).path}"
    return [
        HomelessDeferral(f"{item.id}/{local_id}", document, item.title, to)
        for local_id, _, to in (entry.partition(":") for entry in local_ids_to)
    ]


def _plan(**values: Any) -> dict[str, Any]:
    """A save with two tasks, `fix` carrying the note `n1`."""
    return {
        "ticket": "MD-8",
        "repo": "pvginkel/MyDownloads",
        "tasks": [
            {
                "id": "fix",
                "title": "Fix the client for v4",
                "status": "in_progress",
                "notes": [
                    {"id": "n1", "summary": "Ask about the key", "content": "Drop it."}
                ],
            },
            {"id": "verify", "title": "Verify in the app", "status": "pending"},
        ],
        **values,
    }


def _global(note_id: str) -> dict[str, str]:
    """A note of the plan's own, of id `note_id`."""
    return {"id": note_id, "summary": "Sweep", "content": "The fallback."}


def _step(task_id: str) -> dict[str, str]:
    """A task of id `task_id`."""
    return {"id": task_id, "title": "Verify in the app", "status": "pending"}


def _highest(container: ServiceContainer, project: Project, key: str) -> int:
    """The plan's highest note or task number, as `plan.json` carries it."""
    number: int = json.loads(container.plan_service().render(project).text)[key]
    return number


class TestPlanServiceRender:
    def test_an_empty_plan_renders_every_key(
        self, container: ServiceContainer, project: Project
    ) -> None:
        rendering = container.plan_service().render(project)

        assert rendering.text == (
            '{\n  "ticket": null,\n  "repo": null,\n  "tasks": [],\n  "notes": [],\n'
            '  "highest_note_number": 0,\n  "highest_task_number": 0\n}\n'
        )
        assert rendering.hash == hashlib.sha256(rendering.text.encode()).hexdigest()

    def test_the_plan_renders_its_open_rows_in_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _tent(container, project, project_session)
        project.ticket, project.repo = "MD-8", "pvginkel/MyDownloads"
        session.add_all(
            [
                PlanTask(
                    project_id=project.id,
                    task_id="verify",
                    position=2,
                    title="Verify in the app",
                    status_code=TaskStatus.PENDING,
                ),
                PlanTask(
                    project_id=project.id,
                    task_id="fix",
                    position=1,
                    title="Fix the client for v4",
                    status_code=TaskStatus.IN_PROGRESS,
                ),
                PlanTask(
                    project_id=project.id,
                    task_id="t3",
                    task_number=3,
                    title="Try TVmaze",
                    status_code=TaskStatus.PENDING,
                    removed_at=CREATED,
                ),
            ]
        )
        session.flush()
        sweep = PlanNote(
            project_id=project.id,
            note_id="n3",
            note_number=3,
            summary="Sweep before the finish",
            content="The v3 fallback.",
            created_at=CREATED,
        )
        ask = PlanNote(
            project_id=project.id,
            plan_task_id="fix",
            note_id="n2",
            note_number=2,
            summary="Ask at the next turn",
            content="Drop the v3 key.",
            created_at=CREATED,
        )
        struck = PlanNote(
            project_id=project.id,
            plan_task_id="fix",
            note_id="n4",
            note_number=4,
            summary="Check the second account",
            content="Done.",
            created_at=CREATED,
            deleted_at=CREATED,
        )
        session.add_all([sweep, ask, struck])
        session.flush()
        session.add_all(
            [
                PlanNoteReference(
                    plan_note_id=ask.id, block_id=_block_id(session, item, "D2")
                ),
                PlanNoteReference(
                    plan_note_id=ask.id, block_id=_block_id(session, item, "D1")
                ),
                PlanNoteReference(
                    plan_note_id=struck.id, block_id=_block_id(session, item, "D1")
                ),
            ]
        )
        session.flush()

        rendering = container.plan_service().render(project)

        data = json.loads(rendering.text)
        assert rendering.text == json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        assert rendering.hash == hashlib.sha256(rendering.text.encode()).hexdigest()
        assert list(data) == [
            "ticket",
            "repo",
            "tasks",
            "notes",
            "highest_note_number",
            "highest_task_number",
        ]
        assert data == {
            "ticket": "MD-8",
            "repo": "pvginkel/MyDownloads",
            "tasks": [
                {
                    "id": "fix",
                    "title": "Fix the client for v4",
                    "status": "in_progress",
                    "notes": [
                        {
                            "id": "n2",
                            "summary": "Ask at the next turn",
                            "content": "Drop the v3 key.",
                            "refs": [f"{item.id}/D1", f"{item.id}/D2"],
                            "created": "2026-10-12T12:34:00Z",
                        }
                    ],
                },
                {
                    "id": "verify",
                    "title": "Verify in the app",
                    "status": "pending",
                    "notes": [],
                },
            ],
            "notes": [
                {
                    "id": "n3",
                    "summary": "Sweep before the finish",
                    "content": "The v3 fallback.",
                    "refs": [],
                    "created": "2026-10-12T12:34:00Z",
                }
            ],
            # The struck note's number counts (DB 615), and the removed
            # task's (DB 693).
            "highest_note_number": 4,
            "highest_task_number": 3,
        }

    def test_the_highest_note_number_is_the_projects_n_k_ids_ever_held(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        other = Project(created_by_user_id=project.created_by_user_id)
        session.add(other)
        session.flush()
        _save(container, other, _plan(notes=[_global("n40")]))

        def highest() -> int:
            return _highest(container, project, "highest_note_number")

        assert _save(container, project, _plan(notes=[_global("v3-key")])) == []
        assert highest() == 1
        assert _save(container, project, _plan(notes=[_global("n07")])) == []
        assert highest() == 7

        # Struck, n07 still counts.
        assert _save(container, project, _plan()) == []
        assert highest() == 7

        # A note saved under n9 before the rule, struck, and again, open
        # (DB 691): the pair counts once.
        session.add_all(
            PlanNote(
                project_id=project.id,
                note_id="n9",
                note_number=9,
                summary="Sweep",
                content="The fallback.",
                deleted_at=deleted_at,
            )
            for deleted_at in (CREATED, None)
        )
        session.flush()
        assert highest() == 9

    def test_the_highest_task_number_is_the_projects_t_k_ids_ever_held(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        other = Project(created_by_user_id=project.created_by_user_id)
        session.add(other)
        session.flush()
        _save(container, other, {"tasks": [_step("t40")]})

        def highest() -> int:
            return _highest(container, project, "highest_task_number")

        assert _save(container, project, _plan()) == []
        assert highest() == 0
        assert _save(container, project, {"tasks": [_step("fix"), _step("t1")]}) == []
        assert highest() == 1
        assert _save(container, project, {"tasks": [_step("t1"), _step("t07")]}) == []
        assert highest() == 7

        # Removed, t07 still counts: `pilot.py` numbers the next task t8.
        assert _save(container, project, {"tasks": [_step("t1")]}) == []
        assert highest() == 7
        assert "t07" not in container.plan_service().render(project).text

    def test_a_task_row_with_no_number_counts_by_its_id(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        # Rows the release before the number wrote while a deploy's two pods
        # overlapped: neither carries a `task_number`, the removed one counts.
        _save(container, project, {"tasks": [_step("t2")]})
        session.add_all(
            [
                PlanTask(
                    project_id=project.id,
                    task_id="t12",
                    title="Try TVmaze",
                    status_code=TaskStatus.PENDING,
                    removed_at=CREATED,
                ),
                PlanTask(
                    project_id=project.id,
                    task_id="t5",
                    position=2,
                    title="Verify in the app",
                    status_code=TaskStatus.PENDING,
                ),
                PlanTask(
                    project_id=project.id,
                    task_id="t3a",
                    title="Not numbered",
                    status_code=TaskStatus.PENDING,
                    removed_at=CREATED,
                ),
            ]
        )
        session.flush()

        assert _highest(container, project, "highest_task_number") == 12

    def test_another_projects_plan_is_not_rendered(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        other = Project(created_by_user_id=project.created_by_user_id)
        session.add(other)
        session.flush()
        _save(container, other, _plan())

        assert json.loads(container.plan_service().render(project).text)["tasks"] == []


class TestPlanServiceSave:
    def test_a_save_writes_the_rows(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _tent(container, project, project_session)
        plan = _plan(
            notes=[
                {
                    "id": "n2",
                    "summary": "Sweep before the finish",
                    "content": "The v3 fallback.",
                    "refs": [f"{item.id}/D2"],
                }
            ]
        )

        assert _save(container, project, plan) == []

        assert (project.ticket, project.repo) == ("MD-8", "pvginkel/MyDownloads")
        fix, verify = _task(session, project, "fix"), _task(session, project, "verify")
        assert (fix.position, fix.title, fix.status_code, fix.removed_at) == (
            1,
            "Fix the client for v4",
            TaskStatus.IN_PROGRESS,
            None,
        )
        assert (verify.position, verify.status_code) == (2, TaskStatus.PENDING)
        n1, n2 = _note(session, project, "n1"), _note(session, project, "n2")
        assert (n1.plan_task_id, n1.summary, n1.content) == (
            "fix",
            "Ask about the key",
            "Drop it.",
        )
        assert n2.plan_task_id is None
        assert _references(session) == [(n2.id, _block_id(session, item, "D2"))]
        rendered = json.loads(container.plan_service().render(project).text)
        assert rendered["tasks"][0]["notes"][0]["id"] == "n1"
        assert rendered["notes"][0]["refs"] == [f"{item.id}/D2"]

    def test_a_task_absent_is_removed_and_returns_when_saved_again(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, _plan())
        tasks = _plan()["tasks"]

        assert _save(container, project, _plan(tasks=[tasks[0]])) == []
        verify = _task(session, project, "verify")
        assert verify.position is None
        assert verify.removed_at is not None
        assert (verify.title, verify.status_code) == (
            "Verify in the app",
            TaskStatus.PENDING,
        )
        assert [
            task["id"]
            for task in json.loads(container.plan_service().render(project).text)[
                "tasks"
            ]
        ] == ["fix"]

        returned = {"id": "verify", "title": "Verify it", "status": "done"}
        assert _save(container, project, _plan(tasks=[returned, tasks[0]])) == []
        verify = _task(session, project, "verify")
        assert (verify.position, verify.removed_at) == (1, None)
        assert (verify.title, verify.status_code) == ("Verify it", TaskStatus.DONE)
        assert _task(session, project, "fix").position == 2

    def test_a_task_already_removed_stays_removed(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, {"tasks": _plan()["tasks"][1:]})
        _save(container, project, {"tasks": []})
        removed_at = _task(session, project, "verify").removed_at

        assert _save(container, project, {"tasks": []}) == []
        assert _task(session, project, "verify").removed_at == removed_at

    def test_a_note_absent_is_struck_and_its_id_saved_again_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _tent(container, project, project_session)
        plan = _plan()
        plan["tasks"][0]["notes"][0]["refs"] = [f"{item.id}/D1"]
        _save(container, project, plan)
        first = _note(session, project, "n1")

        unnoted = _plan()
        unnoted["tasks"][0]["notes"] = []
        assert _save(container, project, unnoted) == []
        session.refresh(first)
        assert first.deleted_at is not None
        # A struck note keeps what it named (DB 214).
        assert _references(session) == [(first.id, _block_id(session, item, "D1"))]
        assert (
            json.loads(container.plan_service().render(project).text)["tasks"][0][
                "notes"
            ]
            == []
        )

        # Under its task or another, or on the plan: the id is the struck
        # note's, and names no second note (DB 691).
        rows = _rows(session, project)
        elsewhere = _plan()
        elsewhere["notes"] = elsewhere["tasks"][0].pop("notes")
        for save in (_plan(), elsewhere):
            assert _save(container, project, save) == [_struck("n1")]
            assert _rows(session, project) == rows

    def test_a_free_form_struck_id_is_refused_and_a_struck_number_is_no_id(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, _plan(notes=[_global("v3-key"), _global("n4")]))
        _save(container, project, _plan())
        rows = _rows(session, project)

        assert _save(container, project, _plan(notes=[_global("v3-key")])) == [
            _struck("v3-key")
        ]
        assert _rows(session, project) == rows
        # `n04` carries struck n4's number, under an id of its own.
        assert _save(container, project, _plan(notes=[_global("n04")])) == []
        assert _note(session, project, "n04").note_number == 4

    def test_a_pair_saved_before_the_rule_keeps_its_open_note(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        # n3 saved, struck, and saved again before the rule (DB 691).
        _save(container, project, _plan(notes=[_global("n3")]))
        _save(container, project, _plan())
        session.add(
            PlanNote(
                project_id=project.id,
                note_id="n3",
                note_number=3,
                summary="Sweep",
                content="The fallback.",
            )
        )
        session.flush()
        held = _note(session, project, "n3")

        moved = _plan(notes=[dict(_global("n3"), content="Both users.")])
        assert _save(container, project, moved) == []
        session.refresh(held)
        assert (held.deleted_at, held.content) == (None, "Both users.")

        # Struck, the pair's id is refused as any struck note's.
        assert _save(container, project, _plan()) == []
        assert _save(container, project, moved) == [_struck("n3")]

    def test_a_note_moves_to_another_task_or_to_the_plan(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, _plan())
        note = _note(session, project, "n1")
        moved = _plan()
        moved["tasks"][1]["notes"] = moved["tasks"][0].pop("notes")

        assert _save(container, project, moved) == []
        assert _note(session, project, "n1").id == note.id
        assert note.plan_task_id == "verify"

        lifted = _plan(notes=moved["tasks"][1].pop("notes"))
        lifted["tasks"][0]["notes"] = []
        assert _save(container, project, lifted) == []
        assert _note(session, project, "n1").id == note.id
        assert note.plan_task_id is None

    def test_a_notes_refs_are_the_set_last_saved(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _tent(container, project, project_session)
        plan = _plan()
        plan["tasks"][0]["notes"][0]["refs"] = [f"{item.id}/D1"]
        _save(container, project, plan)
        note = _note(session, project, "n1")

        plan["tasks"][0]["notes"][0]["refs"] = [
            f"{item.id}/D2",
            f"{str(item.id).upper()}/D2",
        ]
        assert _save(container, project, plan) == []
        assert _references(session) == [(note.id, _block_id(session, item, "D2"))]

        plan["tasks"][0]["notes"][0]["refs"] = []
        assert _save(container, project, plan) == []
        assert _references(session) == []

    def test_ticket_and_repo_are_optional(
        self, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, _plan())

        assert _save(container, project, {"tasks": _plan()["tasks"]}) == []
        assert (project.ticket, project.repo) == (None, None)
        assert _save(container, project, _plan(ticket=None, repo="  ")) == []
        assert (project.ticket, project.repo) == (None, None)

    def test_any_key_order_and_formatting_is_read_and_created_ignored(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        content = (
            b'{"notes":[],"tasks":[{"status":"  done ","notes":[{"created":'
            b'"2020-01-01T00:00:00Z","content":" Drop it. ","summary":"Ask",'
            b'"id":" n1 "}],"title":" Fix ","id":" fix "}],"repo":null,'
            b'"ticket":" MD-8 "}'
        )

        assert _save(container, project, content) == []
        fix = _task(session, project, "fix")
        assert (fix.title, fix.status_code) == ("Fix", TaskStatus.DONE)
        note = _note(session, project, "n1")
        assert (note.summary, note.content) == ("Ask", "Drop it.")
        assert note.created_at.year != 2020
        assert project.ticket == "MD-8"

    @pytest.mark.parametrize("highest", [99, 0, None, "many", [1]])
    def test_highest_note_number_is_read_and_ignored(
        self, container: ServiceContainer, project: Project, highest: Any
    ) -> None:
        assert _save(container, project, _plan(highest_note_number=highest)) == []

        rendered = json.loads(container.plan_service().render(project).text)
        assert rendered["highest_note_number"] == 1

    @pytest.mark.parametrize("highest", [99, 0, None, "many", [1]])
    def test_highest_task_number_is_read_and_ignored(
        self, container: ServiceContainer, project: Project, highest: Any
    ) -> None:
        plan = _plan(highest_task_number=highest)
        plan["tasks"].append(_step("t2"))

        assert _save(container, project, plan) == []

        assert _highest(container, project, "highest_task_number") == 2

    def test_a_new_tasks_number_is_its_t_k_ids_digits_read_in_decimal(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        numbers = {
            "t12": 12,
            "t07": 7,
            "t0": 0,
            f"t{'0' * 30}5": 5,
            f"t{MOST_NUMBER}": int(MOST_NUMBER),
            "fix": None,
            "T4": None,
            "t": None,
            "t1a": None,
            "t-1": None,
            "t 1": None,
            # A digit of another script is no decimal digit of the form.
            "t\u0661": None,
        }

        assert _save(container, project, {"tasks": [_step(i) for i in numbers]}) == []

        assert {
            task_id: _task(session, project, task_id).task_number for task_id in numbers
        } == numbers
        assert _highest(container, project, "highest_task_number") == int(MOST_NUMBER)

    def test_a_returning_tasks_number_stays_as_it_was_written(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        # A task re-added on purpose under its old id is that task (decision
        # 23): its row returns, its number as it was.
        _save(container, project, {"tasks": [_step("t5")]})
        task = _task(session, project, "t5")
        task.task_number = 9
        session.flush()
        _save(container, project, {"tasks": []})

        assert _save(container, project, {"tasks": [_step("t5")]}) == []

        session.refresh(task)
        assert (task.removed_at, task.position, task.task_number) == (None, 1, 9)

    def test_a_new_notes_number_is_its_n_k_ids_digits_read_in_decimal(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        numbers = {
            "n12": 12,
            "n07": 7,
            "n0": 0,
            f"n{'0' * 30}5": 5,
            f"n{MOST_NUMBER}": int(MOST_NUMBER),
            "v3-key": None,
            "N4": None,
            "n": None,
            "n1a": None,
            "n-1": None,
            "n 1": None,
            # A digit of another script is no decimal digit of the form.
            "n\u0661": None,
        }
        plan = _plan(notes=[_global(note_id) for note_id in numbers])

        assert _save(container, project, plan) == []

        assert {
            note_id: _note(session, project, note_id).note_number for note_id in numbers
        } == numbers
        assert _note(session, project, "n1").note_number == 1

    def test_an_open_notes_number_stays_as_it_was_written(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, _plan())
        note = _note(session, project, "n1")
        note.note_number = 9
        session.flush()

        moved = _plan()
        moved["notes"] = moved["tasks"][0].pop("notes")
        assert _save(container, project, moved) == []

        session.refresh(note)
        assert (note.plan_task_id, note.note_number) == (None, 9)

    def test_a_surrogate_pair_escape_is_read_as_its_character(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        save = (
            b'{"tasks": [{"id": "fix", "title": "Tent \\ud83c\\udfd5",'
            b' "status": "done"}]}'
        )

        assert _save(container, project, save) == []
        assert _task(session, project, "fix").title == "Tent \N{CAMPING}"

    def test_removing_a_task_whose_notes_are_struck_is_no_fault(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        _save(container, project, _plan())
        unnoted = _plan()
        unnoted["tasks"][0]["notes"] = []
        _save(container, project, unnoted)

        assert _save(container, project, _plan(tasks=[unnoted["tasks"][1]])) == []
        assert _task(session, project, "fix").removed_at is not None

    def test_ticket_is_checked_against_the_configured_pattern(
        self, session: DbSession, project: Project
    ) -> None:
        plans = PlanService(session, re.compile(r"#[1-9][0-9]*"))

        assert plans.save(project, json.dumps({"ticket": "#12"}).encode()) == []
        assert project.ticket == "#12"
        assert plans.save(project, json.dumps({"ticket": "MD-8"}).encode()) == [
            dsl.Fault(None, "`ticket: MD-8` is not a ticket id")
        ]

    def test_the_default_pattern_takes_the_trackers_ids(
        self, container: ServiceContainer, project: Project
    ) -> None:
        for ticket in ("MD-8", "KC-153", "P-1"):
            assert _save(container, project, {"ticket": ticket}) == []
            assert project.ticket == ticket


class TestPlanServiceFaults:
    """Each fault holds the whole save: every row stays as it was (DB 173,
    213)."""

    @pytest.mark.parametrize(
        ("save", "messages"),
        [
            (b"\xff{}", ["the plan is not UTF-8 text"]),
            # Text no row and no Save Error can hold, in a value or a key.
            (
                b'{"tasks": [{"id": "fix", "title": "Fi\\u0000x",'
                b' "status": "pending"}]}',
                [NOT_TEXT],
            ),
            (
                b'{"tasks": [{"id": "fix", "title": "Fi\\ud800x",'
                b' "status": "pending"}]}',
                [NOT_TEXT],
            ),
            (b'{"\\u0000": 1}', [NOT_TEXT]),
            # A repeated key no row holds is not quoted as twice in one object.
            (b'{"\\u0000": 1, "\\u0000": 2}', [NOT_TEXT]),
            (b'{"tasks": [{"\\ud800": 1, "\\ud800": 2}]}', [NOT_TEXT]),
            (
                b'{"notes": [{"id": "n1", "summary": "s", "content": "c",'
                b' "refs": ["\\udfff"]}]}',
                [NOT_TEXT],
            ),
            pytest.param(
                b'{"ticket": ' + b"1" * 5000 + b"}",
                ["the plan holds a number of 5000 digits, too long to read"],
                id="a-number-too-long",
            ),
            pytest.param(
                b"[" * 100000 + b"]" * 100000,
                ["the plan is nested too deep to read"],
                id="nested-too-deep",
            ),
            (b'{"tasks": [', ["the plan is not JSON: Expecting value"]),
            (b'{"tasks": NaN}', ["the plan is not JSON: `NaN` is no JSON value"]),
            (
                b'{"ticket": "MD-8", "ticket": "MD-9"}',
                ["the plan has `ticket` twice in one object"],
            ),
            (b"[]", ["the plan is not a JSON object"]),
            (
                {"tickets": "MD-8", "tasks": []},
                ["`tickets` is not a key of the plan"],
            ),
            ({"ticket": "md-8"}, ["`ticket: md-8` is not a ticket id"]),
            ({"ticket": 8}, ["the plan: `ticket` is not a string"]),
            ({"repo": ["a", "b"]}, ["the plan: `repo` is not a string"]),
            ({"tasks": {"id": "fix"}}, ["the plan: `tasks` is not a list"]),
            ({"tasks": ["fix"]}, ["task 1 is not a JSON object"]),
            (
                {"tasks": [{"title": "Fix", "status": "pending"}]},
                ["task 1 has no `id`"],
            ),
            (
                {"tasks": [{"id": " ", "title": "Fix", "status": "pending"}]},
                ["task 1 has no `id`"],
            ),
            (
                {"tasks": [{"id": "fix", "status": "pending"}]},
                ["task `fix` has no `title`"],
            ),
            (
                {"tasks": [{"id": "fix", "title": 4, "status": "pending"}]},
                ["task `fix`: `title` is not a string"],
            ),
            (
                {"tasks": [{"id": "fix", "title": LONG_TITLE, "status": "pending"}]},
                [_long_title("task `fix`", 26)],
            ),
            (
                {"tasks": [{"title": LONG_TITLE, "status": "done"}]},
                ["task 1 has no `id`", _long_title("task 1", 26)],
            ),
            (
                {"tasks": [{"id": "fix", "title": "Fix"}]},
                ["task `fix` has no `status`"],
            ),
            (
                {"tasks": [{"id": "fix", "title": "Fix", "status": "blocked"}]},
                ["task `fix`: `status: blocked` is not pending, in_progress or done"],
            ),
            (
                {"tasks": [{"id": "fix", "title": "Fix", "status": True}]},
                ["task `fix`: `status: true` is not pending, in_progress or done"],
            ),
            (
                {
                    "tasks": [
                        {"id": "fix", "title": "Fix", "status": "pending", "state": 1}
                    ]
                },
                ["task `fix`: `state` is not a key of a task"],
            ),
            (
                {
                    "tasks": [
                        {"id": "fix", "title": "Fix", "status": "done"},
                        {"id": "fix", "title": "Fix again", "status": "pending"},
                    ]
                },
                ["two tasks have the id `fix`"],
            ),
            (
                {
                    "tasks": [
                        {"id": "fix", "title": "Fix", "status": "pending", "notes": 1}
                    ]
                },
                ["task `fix`: `notes` is not a list"],
            ),
            ({"notes": ["n1"]}, ["note 1 of the plan is not a JSON object"]),
            (
                {"notes": [{"summary": "Ask", "content": "Drop it."}]},
                ["note 1 of the plan has no `id`"],
            ),
            (
                {"notes": [{"id": "n1", "content": "Drop it."}]},
                ["note `n1` has no `summary`"],
            ),
            (
                {"notes": [{"id": "n1", "summary": "Ask"}]},
                ["note `n1` has no `content`"],
            ),
            (
                {"notes": [{"id": "n1", "summary": "Ask", "content": "", "due": 1}]},
                [
                    "note `n1`: `due` is not a key of a note",
                    "note `n1` has no `content`",
                ],
            ),
            (
                {
                    "notes": [
                        {"id": "n1", "summary": "Ask", "content": "x", "refs": "D1"}
                    ]
                },
                ["note `n1`: `refs` is not a list"],
            ),
            (
                {
                    "notes": [
                        {"id": "n1", "summary": "Ask", "content": "x", "refs": [1]}
                    ]
                },
                ["note `n1`: `refs` holds 1, not a block id"],
            ),
            (
                {
                    "tasks": [
                        {
                            "id": "fix",
                            "title": "Fix",
                            "status": "pending",
                            "notes": [{"id": "n1", "summary": "Ask", "content": "x"}],
                        }
                    ],
                    "notes": [{"id": "n1", "summary": "Sweep", "content": "y"}],
                },
                ["two open notes have the id `n1`"],
            ),
            pytest.param(
                {"notes": [_global("n9223372036854775808")]},
                [_over_most("n9223372036854775808")],
                id="a-note-number-over-a-bigint",
            ),
            pytest.param(
                {"notes": [_global(f"n{'1' * 5000}")]},
                [_over_most(f"n{'1' * 5000}")],
                id="a-note-number-of-5000-digits",
            ),
            pytest.param(
                {"tasks": [_step("t9223372036854775808")]},
                [_task_over_most("t9223372036854775808")],
                id="a-task-number-over-a-bigint",
            ),
            pytest.param(
                {"tasks": [_step(f"t{'1' * 5000}")]},
                [_task_over_most(f"t{'1' * 5000}")],
                id="a-task-number-of-5000-digits",
            ),
            (
                {
                    "tasks": [
                        {"title": "Fix", "status": "later", "notes": [{"id": "n1"}]}
                    ],
                    "ticket": "md8",
                },
                [
                    "`ticket: md8` is not a ticket id",
                    "task 1 has no `id`",
                    "task 1: `status: later` is not pending, in_progress or done",
                    "note `n1` has no `summary`",
                    "note `n1` has no `content`",
                ],
            ),
        ],
    )
    def test_a_fault_holds_the_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        save: Any,
        messages: list[str],
    ) -> None:
        # The note is the plan's own: a save without the tasks trips no guard.
        plan = _plan()
        plan["notes"] = plan["tasks"][0].pop("notes")
        _save(container, project, plan)
        rows = _rows(session, project)

        assert _save(container, project, save) == messages
        assert _rows(session, project) == rows

    def test_a_title_of_25_words_counted_by_whitespace_is_saved(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        # Any run of whitespace parts two words; a dash or a comma standing
        # alone is a word.
        title = "Fix  the\tclient\nfor v4 — " + " ".join(["word"] * 18) + " ,"
        assert len(title.split()) == 25
        plan = _plan()
        plan["tasks"][1]["title"] = title

        assert _save(container, project, plan) == []
        assert _task(session, project, "verify").title == title

        plan["tasks"][1]["title"] = f"{title} more"
        assert _save(container, project, plan) == [_long_title("task `verify`", 26)]
        assert _task(session, project, "verify").title == title

    def test_a_long_title_saved_before_holds_every_save_until_it_is_shortened(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        # A title the rows took before the rule: every title of a save is read,
        # not only one it changes, so the next save of the plan is held.
        _save(container, project, _plan())
        _task(session, project, "verify").title = LONG_TITLE
        session.flush()
        rows = _rows(session, project)
        rendered = json.loads(container.plan_service().render(project).text)
        rendered["tasks"][0]["status"] = "done"

        assert _save(container, project, rendered) == [_long_title("task `verify`", 26)]
        assert _rows(session, project) == rows

        rendered["tasks"][1]["title"] = "Restore the backup"
        rendered["tasks"][1]["notes"] = [
            {
                "id": "n2",
                "summary": "Waits on t1",
                "content": "Ask the operator to restore the backup once t1 is done.",
            }
        ]
        assert _save(container, project, rendered) == []
        assert _task(session, project, "fix").status_code == TaskStatus.DONE
        assert _task(session, project, "verify").title == "Restore the backup"

    def test_a_json_fault_names_its_line(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert container.plan_service().save(
            project, b'{\n  "tasks": [\n    oops\n  ]\n}\n'
        ) == [dsl.Fault(3, "the plan is not JSON: Expecting value")]

    def test_a_ref_naming_no_block_of_the_projects_items_holds_the_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _tent(container, project, project_session)
        draft = container.document_service().bear_draft(project, TENT)
        other = Project(created_by_user_id=project.created_by_user_id)
        session.add(other)
        session.flush()
        elsewhere = _tent(container, other, project_session)
        _save(container, project, _plan())
        rows = _rows(session, project)
        refs = [
            f"{item.id}/D9",
            f"{draft.id}/D1",
            f"{elsewhere.id}/D1",
            "D1",
            f"{item.id}/",
            f"{item.id}/D1",
        ]
        plan = _plan()
        plan["tasks"][0]["notes"][0]["refs"] = refs

        assert _save(container, project, plan) == [
            f"note `n1`: `refs` names `{ref}`, which is no block of this project's"
            " items"
            for ref in refs[:-1]
        ]
        assert _rows(session, project) == rows

    def test_removing_a_task_with_open_notes_holds_the_save(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        plan = _plan()
        plan["tasks"][0]["notes"].append(
            {"id": "n0", "summary": "Check the account", "content": "Both users."}
        )
        _save(container, project, plan)
        rows = _rows(session, project)
        verify = _plan()["tasks"][1]
        moved = dict(verify, notes=plan["tasks"][0]["notes"])

        # The guard reads the notes open before the save: striking them, or
        # moving them, in the save that removes the task is held all the same.
        for save in (_plan(tasks=[verify]), _plan(tasks=[moved])):
            assert _save(container, project, save) == [
                "task `fix` is removed while its notes `n0`, `n1` are open: strike"
                " or move them first, in a save of their own"
            ]
            assert _rows(session, project) == rows


class TestPlanServiceHomelessDeferrals:
    def test_a_done_items_deferrals_no_note_names_are_homeless(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _save(container, project, _plan())
        item = _deferrals(container, project, project_session, person)

        document = f"draft-{project.number}/items/1-camp-chores.md"
        assert container.plan_service().homeless_deferrals(project) == [
            HomelessDeferral(f"{item.id}/D1", document, "Camp chores", "fix"),
            HomelessDeferral(f"{item.id}/Q1", document, "Camp chores", "plan"),
        ]

    def test_a_registered_documents_deferrals_with_no_title_have_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        _save(container, project, _plan())
        documents = container.document_service()
        item = documents.bear_item(
            project, "decision", "Camp chores", project_session, DEFERRED
        )
        document = session.get_one(Document, item.id)
        document.source_environment_id = environment.id
        document.source_path = "/work/Example/chores.md"
        documents.publish(document, DEFERRED.replace("# Camp chores\n\n", ""))
        container.record_service().done(item, person)

        path = f"draft-{project.number}/items/1-camp-chores.md"
        assert container.plan_service().homeless_deferrals(project) == [
            HomelessDeferral(f"{item.id}/D1", path, None, "fix"),
            HomelessDeferral(f"{item.id}/Q1", path, None, "plan"),
        ]

    def test_an_open_items_deferrals_are_not_homeless(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _save(container, project, _plan())
        _deferrals(container, project, project_session, person, done=False)

        assert container.plan_service().homeless_deferrals(project) == []

    def test_a_deferral_in_the_draft_is_no_items_and_not_homeless(
        self, container: ServiceContainer, project: Project
    ) -> None:
        container.document_service().bear_draft(
            project, DEFERRED.replace("to: fix", "to: plan")
        )

        assert container.plan_service().homeless_deferrals(project) == []

    def test_a_note_naming_the_block_is_its_home_open_or_struck(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _save(container, project, _plan())
        item = _deferrals(container, project, project_session, person)
        plan = _plan()
        plan["tasks"][0]["notes"][0]["refs"] = [f"{item.id}/D1"]
        assert _save(container, project, plan) == []
        homed = _homeless(session, project, item, "Q1:plan")

        assert container.plan_service().homeless_deferrals(project) == homed

        # The note is struck: it was dealt with, and the block keeps its home.
        plan["tasks"][0]["notes"] = []
        assert _save(container, project, plan) == []
        assert session.scalars(select(PlanNote.deleted_at)).one() is not None
        assert container.plan_service().homeless_deferrals(project) == homed

        plan["notes"] = [
            {
                "id": "n2",
                "summary": "Sweep before the finish",
                "content": "Settle what waited.",
                "refs": [f"{item.id}/Q1"],
            }
        ]
        assert _save(container, project, plan) == []
        assert container.plan_service().homeless_deferrals(project) == []

    def test_a_deferral_to_a_done_task_or_a_finished_project_is_not_homeless(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        _save(container, project, _plan())
        item = _deferrals(container, project, project_session, person)
        plan = _plan()
        plan["tasks"][0]["status"] = "done"
        assert _save(container, project, plan) == []

        assert container.plan_service().homeless_deferrals(project) == _homeless(
            session, project, item, "Q1:plan"
        )

        project.slug = "camp"
        project.state_code = ProjectState.FINISHED
        session.flush()
        assert container.plan_service().homeless_deferrals(project) == []

    def test_the_deferrals_are_the_projects_alone_in_item_and_block_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        for owner in (other, project):
            _save(container, owner, _plan())
        others = _deferrals(container, other, project_session, person)
        first = _deferrals(container, project, project_session, person)
        second = _deferrals(container, project, project_session, person)
        plans = container.plan_service()

        assert plans.homeless_deferrals(project) == [
            *_homeless(session, project, first, "D1:fix", "Q1:plan"),
            *_homeless(session, project, second, "D1:fix", "Q1:plan"),
        ]
        assert plans.homeless_deferrals(other) == _homeless(
            session, other, others, "D1:fix", "Q1:plan"
        )
