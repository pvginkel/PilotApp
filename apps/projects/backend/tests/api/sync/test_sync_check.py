"""The sync routes (design 1 §5.1): the hook's check."""

import json
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from flask.testing import FlaskClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import Document, Environment, PlanNote, Project, SaveError, User
from app.models.reference import ErrorKind, ProjectState
from app.services.container import ServiceContainer
from app.services.start_gate import CHAT_KIND
from app.services.sync_service import HOOK_WAIT_SECONDS
from tests.api.sync.support import (
    ANSWERED,
    BROKEN,
    MISSPELT_PLAN,
    _bear_item,
    _brain,
    _configure,
    _sample,
    _told,
)
from tests.support.fake_sidecar import (
    HOMELESS,
    STORE_ENVIRONMENT_ID,
    STRAY,
    FakeSidecar,
    sync_headers,
)
from tests.support.turns import turn_in_flight

pytestmark = pytest.mark.usefixtures("store")


FIX_PLAN = json.dumps(
    {"tasks": [{"id": "fix", "title": "Fix the client for v4", "status": "pending"}]}
)


DEFERRED = """---
title: Camp chores
---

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


def _done_deferrals(
    container: ServiceContainer,
    project: Project,
    session: models.Session,
    person: User,
) -> tuple[str, str]:
    """The plan of `project` with the task `fix`, and a done item whose D1 is
    deferred to `fix` and Q1 to the plan. Returns the item's id and path."""
    with scoped_session(container) as db:
        container.plan_service().save(project, FIX_PLAN.encode())
        item = container.document_service().bear_item(
            project, "decision", "Camp chores", session, DEFERRED
        )
        container.record_service().done(item, person)
        path = f"draft-{project.number}/{db.get_one(Document, item.id).path}"
        return str(item.id), path


def _done_items(
    container: ServiceContainer,
    project: Project,
    session: models.Session,
    person: User,
    count: int,
) -> None:
    """The plan of `project` with the task `fix`, and `count` more done items,
    each with D1 deferred to `fix` and Q1 to the plan."""
    with scoped_session(container):
        container.plan_service().save(project, FIX_PLAN.encode())
        for _ in range(count):
            item = container.document_service().bear_item(
                project, "decision", "Camp chores", session, DEFERRED
            )
            container.record_service().done(item, person)


@contextmanager
def _statements(session: DbSession) -> Iterator[list[str]]:
    """Every SQL statement run on the test's connection meanwhile, in
    order."""
    connection = session.get_bind()
    statements: list[str] = []

    def executed(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(connection, "before_cursor_execute", executed)
    try:
        yield statements
    finally:
        event.remove(connection, "before_cursor_execute", executed)


class TestCheck:
    """`POST /api/projects/sync/check` (design 1 §5.1, §5.6)."""

    def test_the_answer_is_the_folders_errors_and_its_projects_deferrals(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        block, done = _done_deferrals(container, project, project_session, person)
        plan = f"draft-{project.number}/plan.json"
        fake_sidecar.save(item, ANSWERED.replace("by: ada", "by: agent"))
        fake_sidecar.save(plan, MISSPELT_PLAN)
        reverted, held = (
            session.scalars(
                select(SaveError.message).where(SaveError.kind_code == kind)
            ).one()
            for kind in (ErrorKind.REVERTED, ErrorKind.PARSE)
        )

        response = fake_sidecar.post_check(f"draft-{project.number}", 0.1)

        assert response.status_code == 200
        assert response.json == {
            "errors": [
                {"path": item, "kind": "reverted", "line": 5, "message": reverted},
                {"path": plan, "kind": "parse", "line": None, "message": held},
            ],
            "homeless_deferrals": [
                {
                    "block": f"{block}/D1",
                    "document": done,
                    "title": "Camp chores",
                    "to": "fix",
                },
                {
                    "block": f"{block}/Q1",
                    "document": done,
                    "title": "Camp chores",
                    "to": "plan",
                },
            ],
        }

    def test_the_answer_is_its_folders_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        mine = _bear_item(container, project, project_session, ANSWERED)
        _bear_item(container, other, project_session, ANSWERED)
        my_block, my_done = _done_deferrals(container, project, project_session, person)
        their_block, their_draft = _done_deferrals(
            container, other, project_session, person
        )
        with scoped_session(container):
            other.slug = "camp"
            other.state_code = ProjectState.OPEN
        theirs = "camp/items/1-which-tent.md"
        their_done = their_draft.replace(f"draft-{other.number}/", "camp/")
        reverting = ANSWERED.replace("by: ada", "by: agent")
        fake_sidecar.save(mine, reverting)
        fake_sidecar.save(theirs, reverting)
        my_folder = f"draft-{project.number}"

        answers = [
            fake_sidecar.post_check(folder, 0.0).json
            for folder in (my_folder, my_folder, "camp", "camp")
        ]

        assert [
            [(error["path"], error["kind"]) for error in answer["errors"]]
            for answer in answers
        ] == [[(mine, "reverted")], [], [(theirs, "reverted")], []]
        assert [
            [
                (deferral["block"], deferral["document"])
                for deferral in answer["homeless_deferrals"]
            ]
            for answer in answers
        ] == [
            [(f"{my_block}/D1", my_done), (f"{my_block}/Q1", my_done)],
            [(f"{my_block}/D1", my_done), (f"{my_block}/Q1", my_done)],
            [(f"{their_block}/D1", their_done), (f"{their_block}/Q1", their_done)],
            [(f"{their_block}/D1", their_done), (f"{their_block}/Q1", their_done)],
        ]

    @pytest.mark.parametrize("folder", ["example", "{archived}"])
    def test_a_folder_of_no_syncing_project_is_answered_its_errors_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
        folder: str,
    ) -> None:
        archived = Project(created_by_user_id=person.id)
        session.add(archived)
        session.flush()
        mine = _bear_item(container, project, project_session, ANSWERED)
        _done_deferrals(container, project, project_session, person)
        fake_sidecar.save(mine, ANSWERED.replace("by: ada", "by: agent"))
        with scoped_session(container):
            archived.archived = True
        folder = folder.format(archived=f"draft-{archived.number}")
        path = f"{folder}/items/1-which-tent.md"
        session.add_all(
            SaveError(
                environment_id=STORE_ENVIRONMENT_ID,
                path=at,
                kind_code=kind,
                line=1,
                message="a fault",
            )
            for at, kind in (
                (path, ErrorKind.REVERTED),
                (path, ErrorKind.PARSE),
                (f"{folder}-2/notes.md", ErrorKind.REVERTED),
                ("reference.json", ErrorKind.REVERTED),
            )
        )
        session.flush()

        answers = [fake_sidecar.post_check(folder, 0.0).json for _ in range(2)]

        assert [
            [(error["path"], error["kind"]) for error in answer["errors"]]
            for answer in answers
        ] == [[(path, "reverted"), (path, "parse")], [(path, "parse")]]
        assert [answer["homeless_deferrals"] for answer in answers] == [[], []]
        assert sorted(
            (at, kind)
            for at, kind in session.execute(select(SaveError.path, SaveError.kind_code))
        ) == sorted(
            [
                (mine, ErrorKind.REVERTED),
                (path, ErrorKind.PARSE),
                (f"{folder}-2/notes.md", ErrorKind.REVERTED),
                ("reference.json", ErrorKind.REVERTED),
            ]
        )

    def test_a_deferral_in_a_registered_document_with_no_title_has_none(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        environment: Environment,
        project_session: models.Session,
        person: User,
    ) -> None:
        untitled = DEFERRED.replace("---\ntitle: Camp chores\n---\n", "")
        with scoped_session(container) as db:
            container.plan_service().save(project, FIX_PLAN.encode())
            documents = container.document_service()
            item = documents.bear_item(
                project, "decision", "Camp chores", project_session, DEFERRED
            )
            document = db.get_one(Document, item.id)
            document.source_environment_id = environment.id
            document.source_path = "/work/Example/chores.md"
            documents.publish(document, untitled)
            container.record_service().done(item, person)
            block = str(item.id)
            path = f"draft-{project.number}/{document.path}"

        response = fake_sidecar.post_check(f"draft-{project.number}", 0.1)

        assert response.status_code == 200
        assert response.json["homeless_deferrals"] == [
            {"block": f"{block}/D1", "document": path, "title": None, "to": "fix"},
            {"block": f"{block}/Q1", "document": path, "title": None, "to": "plan"},
        ]

    def test_the_reverted_errors_answered_are_deleted_and_the_parse_errors_stand(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        plan = f"draft-{project.number}/plan.json"
        fake_sidecar.save(item, ANSWERED.replace("by: ada", "by: agent"))
        fake_sidecar.save(plan, MISSPELT_PLAN)

        answers = [
            fake_sidecar.post_check(f"draft-{project.number}", 0.0).json
            for _ in range(2)
        ]

        assert [
            [(error["path"], error["kind"]) for error in answer["errors"]]
            for answer in answers
        ] == [[(item, "reverted"), (plan, "parse")], [(plan, "parse")]]
        assert session.scalars(select(SaveError.kind_code)).all() == [ErrorKind.PARSE]

    def test_fifty_done_items_cost_the_check_no_more_statements_than_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        # The hook asks the check after every writing tool call of a brain
        # session, so its cost stays the same however large the project grows.
        folder = f"draft-{project.number}"
        _done_items(container, project, project_session, person, 1)
        fake_sidecar.post_check(folder, 0.0)
        with _statements(session) as one:
            first = fake_sidecar.post_check(folder, 0.0).json
        _done_items(container, project, project_session, person, 49)

        with _statements(session) as fifty:
            then = fake_sidecar.post_check(folder, 0.0).json

        assert len(first["homeless_deferrals"]) == 2
        assert len(then["homeless_deferrals"]) == 100
        assert one
        assert len(fifty) == len(one)

    def test_the_hooks_wait_is_observed(self, fake_sidecar: FakeSidecar) -> None:
        count = _sample(HOOK_WAIT_SECONDS, "pilot_sync_hook_wait_seconds_count")

        fake_sidecar.post_check("example", 0.125)

        assert (
            _sample(HOOK_WAIT_SECONDS, "pilot_sync_hook_wait_seconds_count")
            == count + 1
        )

    @pytest.mark.parametrize(
        "body",
        [
            {"wait_seconds": 0.0},
            {"folder": "example"},
            {"folder": "", "wait_seconds": 0.0},
            {"folder": "example/notes.md", "wait_seconds": 0.0},
            {"folder": "..", "wait_seconds": 0.0},
            {"folder": "Example", "wait_seconds": 0.0},
            {"folder": "example", "wait_seconds": -0.1},
            {"folder": "example", "wait_seconds": "soon"},
        ],
    )
    def test_a_body_that_is_not_a_check_is_400(
        self, client: FlaskClient, body: dict[str, object]
    ) -> None:
        response = client.post(
            "/api/projects/sync/check", json=body, headers=sync_headers()
        )

        assert response.status_code == 400

    def test_a_refused_check_deletes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        fake_sidecar.save(item, ANSWERED.replace("by: ada", "by: agent"))
        _configure(container, sync_token="")

        response = fake_sidecar.post_check(f"draft-{project.number}", 0.0)

        assert response.status_code == 401
        assert session.scalars(select(SaveError.kind_code)).all() == [
            ErrorKind.REVERTED
        ]


class TestCheckSequences:
    """Design 1 §5.6, the hook's release through the fake sidecar: what the
    agent is told after a tool call that can write its project's folder."""

    def test_a_reverted_line_is_told_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        folder = f"draft-{project.number}"
        fake_sidecar.connect()
        fake_sidecar.save(item, ANSWERED.replace("by: ada", "by: agent"))
        told = _told(session, item)

        releases = [fake_sidecar.release(folder), fake_sidecar.release(folder)]

        assert told.startswith(f"{item}:5: ")
        assert releases == [told, ""]

    def test_a_parse_error_is_told_until_a_clean_save(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        folder = f"draft-{project.number}"
        fake_sidecar.connect()
        fake_sidecar.save(item, BROKEN)
        told = _told(session, item)

        held = [fake_sidecar.release(folder), fake_sidecar.release(folder)]
        fake_sidecar.save(item, ANSWERED.replace("# Which tent?", "# Which tent now?"))

        assert told
        assert held == [told, told]
        assert fake_sidecar.release(folder) == ""

    def test_the_folders_local_notes_are_told_after_the_errors(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        folder = f"draft-{project.number}"
        stray = f"{folder}/notes.md"
        fake_sidecar.write(stray, "# Notes\n")
        fake_sidecar.write("example/notes.md", "# Another folder's\n")
        fake_sidecar.connect()
        fake_sidecar.save(item, ANSWERED.replace("by: ada", "by: agent"))
        told = _told(session, item)

        releases = [fake_sidecar.release(folder), fake_sidecar.release(folder)]

        assert releases == [f"{told}{stray}: {STRAY}\n", f"{stray}: {STRAY}\n"]

    def test_a_deferral_without_a_home_is_told_until_a_note_names_it(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        block, document = _done_deferrals(container, project, project_session, person)
        folder = f"draft-{project.number}"
        plan = f"{folder}/plan.json"
        fake_sidecar.connect()
        noted = json.loads(FIX_PLAN)
        noted["tasks"][0]["notes"] = [
            {
                "id": "n1",
                "summary": "Pick the tent",
                "content": "Once the client runs.",
                "refs": [f"{block}/D1"],
            }
        ]

        told = fake_sidecar.release(folder)
        fake_sidecar.save(plan, json.dumps(noted))
        homed_one = fake_sidecar.release(folder)
        # Striking the note leaves the block its home: the note was dealt with.
        fake_sidecar.save(plan, FIX_PLAN)
        struck = fake_sidecar.release(folder)
        # Struck n1 stays out: its id names no second note.
        swept = json.loads(FIX_PLAN)
        swept["notes"] = [
            {
                "id": "n2",
                "summary": "Sweep before the finish",
                "content": "Settle what waited.",
                "refs": [f"{block}/Q1"],
            }
        ]
        fake_sidecar.save(plan, json.dumps(swept))

        assert told == (
            f"{HOMELESS}\n"
            f"- {block}/D1 in {document} (Camp chores), to: fix\n"
            f"- {block}/Q1 in {document} (Camp chores), to: plan\n"
        )
        assert (
            homed_one
            == struck
            == (f"{HOMELESS}\n- {block}/Q1 in {document} (Camp chores), to: plan\n")
        )
        assert fake_sidecar.release(folder) == ""

    def test_a_struck_notes_id_brought_back_is_told_and_changes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        folder = f"draft-{project.number}"
        plan = f"{folder}/plan.json"
        fake_sidecar.connect()
        noted = json.loads(FIX_PLAN)
        noted["notes"] = [{"id": "n1", "summary": "Sweep", "content": "The fallback."}]
        fake_sidecar.save(plan, json.dumps(noted))
        fake_sidecar.save(plan, FIX_PLAN)
        fake_sidecar.release(folder)
        struck = session.scalars(
            select(PlanNote).where(PlanNote.project_id == project.id)
        ).one()

        held = fake_sidecar.save(plan, json.dumps(noted))

        assert held.faults == 1
        assert fake_sidecar.release(folder) == (
            f"{plan}: note `n1` has the id of a struck note: a note's id never names"
            " a second note, so give it a new one\n"
        )
        assert session.scalars(
            select(PlanNote).where(PlanNote.project_id == project.id)
        ).all() == [struck]
        assert struck.deleted_at is not None

    def test_a_save_inside_the_lock_is_its_holders_to_its_turns_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """Slice 025's ruling D1: what a brain session writes while it holds
        its project folder's lock is its own, so its turn's end finds the
        save it left held (F79) and the document it was writing (F35)."""
        item = _bear_item(container, project, project_session, ANSWERED)
        folder = f"draft-{project.number}"
        chat = _brain(session, project, CHAT_KIND)
        turn_in_flight(session, chat)
        fake_sidecar.connect()

        fake_sidecar.lock(folder, str(chat.id))
        fake_sidecar.write(item, BROKEN)
        told = fake_sidecar.release(folder)
        errors = _told(session, item)
        document = session.scalars(select(Document)).one()
        session.refresh(document)
        writing = (document.ingested_session_id, document.writing_session_id)
        with scoped_session(container) as db:
            held = container.document_service().turn_ended(
                db.get_one(models.Session, chat.id)
            )
        fake_sidecar.save(item, ANSWERED.replace("# Which tent?", "# Which tent now?"))
        session.refresh(document)

        assert told == errors
        assert errors
        assert writing == (chat.id, chat.id)
        assert held == [item]
        assert (document.ingested_session_id, document.writing_session_id) == (
            None,
            None,
        )
