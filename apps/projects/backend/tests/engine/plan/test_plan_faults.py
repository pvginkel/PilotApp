"""`plan.json`: a save parsed back into the plan's rows, every fault holding the whole save (design 1 §6.2, DB 173, 205-213); and the deferrals no note gives a home (DB 214)."""

import json
from typing import Any

import pilot_dsl as dsl
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.plan import HomelessDeferral
from app.models import Document, Environment, Item, PlanNote, Project, User
from app.models.reference import ProjectState, TaskStatus
from app.services.container import ServiceContainer
from tests.engine.plan.support import (
    MOST_NUMBER,
    TENT,
    _global,
    _plan,
    _rows,
    _save,
    _step,
    _task,
    _tent,
)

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


NOT_TEXT = "the plan is not text: a string holds `\\u0000` or an unpaired surrogate"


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
