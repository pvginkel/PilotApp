"""/api/projects/testing/{people,environments,projects}: the record's states the UI
cannot make (TEST-6): people, service users, environments and projects, among them every
project the list shows archived at once by its flag alone and brought back so, and the
handbook an open project is born with."""

import uuid
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import (
    FOLLOWED_APPS,
    Document,
    Environment,
    Item,
    PlanNote,
    PlanTask,
    Project,
    ProjectTransition,
    User,
)
from app.models.reference import UserKind
from app.schemas.testing_record import OPENING_WORDS
from app.services.environment_store import recorded_store
from tests.api.testing_record.support import (
    ARCHIVE,
    BRING_BACK,
    ENVIRONMENTS,
    FLEET,
    NO_ROW,
    PEOPLE,
    PROJECTS,
    SERVICE_USERS,
    TASKS,
    _count,
    _make,
)


class TestCreateServiceUser:
    def test_it_makes_the_row_the_command_makes(
        self, client: FlaskClient, session: Session
    ) -> None:
        response = client.post(SERVICE_USERS, json=FLEET)

        assert response.status_code == 201
        assert response.get_json() == FLEET
        made = session.scalars(select(User).where(User.handle == "fleet")).one()
        assert (made.kind_code, made.name, made.subject, made.avatar_slot) == (
            UserKind.SERVICE,
            "KubeCoder fleet",
            "subject-fleet",
            None,
        )

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(FLEET | {"handle": "Fleet"}, id="a handle out of the pattern"),
            pytest.param(FLEET | {"name": " "}, id="a blank name"),
            pytest.param(FLEET | {"subject": ""}, id="a blank subject"),
            pytest.param(
                {"handle": "fleet", "name": "KubeCoder fleet"}, id="no subject"
            ),
        ],
    )
    def test_what_names_no_service_user_is_refused(
        self, client: FlaskClient, session: Session, body: dict[str, str]
    ) -> None:
        before = _count(session, User)

        assert client.post(SERVICE_USERS, json=body).status_code == 400
        assert _count(session, User) == before

    @pytest.mark.parametrize(
        ("body", "cause"),
        [
            pytest.param(
                FLEET | {"handle": "agent"}, "the handle is Pilot's", id="agent"
            ),
            pytest.param(
                FLEET | {"handle": "ada"}, "the handle is taken", id="a handle taken"
            ),
            pytest.param(
                FLEET | {"subject": "subject-ada"},
                "'ada' holds the subject 'subject-ada' already",
                id="a subject that is a User's",
            ),
        ],
    )
    def test_what_the_command_refuses_conflicts(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        body: dict[str, str],
        cause: str,
    ) -> None:
        response = client.post(SERVICE_USERS, json=body)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot make the service user {body['handle']!r} because {cause}"
        )
        assert (
            session.scalars(
                select(User.handle).where(User.kind_code == UserKind.SERVICE)
            ).all()
            == []
        )


class TestCreatePerson:
    def test_a_person_with_the_next_slot(
        self, client: FlaskClient, person: User
    ) -> None:
        response = client.post(PEOPLE, json={"handle": "ben", "name": "Ben Example"})

        assert response.status_code == 201
        assert response.get_json() == {
            "handle": "ben",
            "name": "Ben Example",
            "avatar_slot": 2,
        }

    def test_without_a_name_the_handle_is_the_name(self, client: FlaskClient) -> None:
        response = client.post(PEOPLE, json={"handle": "ben"})

        assert response.get_json()["name"] == "ben"

    def test_a_handle_out_of_the_pattern_is_refused(self, client: FlaskClient) -> None:
        response = client.post(PEOPLE, json={"handle": "Ben"})

        assert response.status_code == 400
        assert response.get_json()["error"] == (
            "Cannot choose the handle 'Ben' because a handle holds only lower-case "
            "letters, digits and hyphens"
        )

    def test_a_request_without_a_handle_is_refused(self, client: FlaskClient) -> None:
        assert client.post(PEOPLE, json={"name": "Ben"}).status_code == 400

    def test_a_handle_taken_is_refused(self, client: FlaskClient, person: User) -> None:
        response = client.post(PEOPLE, json={"handle": "ada"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot choose the handle 'ada' because another person has it"
        )


class TestReadPeople:
    def test_whom_the_copy_has_before_it_took_core_as_a_whole(
        self, client: FlaskClient, person: User
    ) -> None:
        response = client.get(PEOPLE)

        assert (response.status_code, response.get_json()) == (
            200,
            {"up_to_event": None, "handles": ["ada", "agent"]},
        )

    def test_the_last_event_of_cores_that_was_handled(
        self, client: FlaskClient, session: Session, service_user: User
    ) -> None:
        followed = FOLLOWED_APPS.table
        session.execute(insert(followed).values(name="another", last_event=7))
        session.execute(insert(followed).values(name="core", last_event=41))

        assert client.get(PEOPLE).get_json() == {
            "up_to_event": 41,
            "handles": ["agent", "fleet"],
        }


class TestCreateEnvironment:
    def test_an_environment(self, client: FlaskClient, session: Session) -> None:
        response = client.post(
            ENVIRONMENTS, json={"id": "example-env-2", "name": "Example-2"}
        )

        assert response.status_code == 201
        assert response.get_json() == {
            "id": "example-env-2",
            "name": "Example-2",
            "store": False,
        }
        environment = session.get_one(Environment, "example-env-2")
        assert (environment.name, environment.use_code) == ("Example-2", None)

    def test_the_store_the_record_names(
        self, client: FlaskClient, session: Session
    ) -> None:
        response = client.post(
            ENVIRONMENTS,
            json={"id": "example-store-1", "name": "PilotProjects", "store": True},
        )

        assert response.status_code == 201
        assert response.get_json()["store"] is True
        assert recorded_store(session) == "example-store-1"

    def test_a_second_store_is_409(
        self, client: FlaskClient, store: Environment
    ) -> None:
        response = client.post(
            ENVIRONMENTS,
            json={"id": "example-store-2", "name": "PilotProjects", "store": True},
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot record example-store-2 as the store because the record names"
            f" the store {store.id} already"
        )

    def test_a_request_without_a_name_is_refused(self, client: FlaskClient) -> None:
        assert (
            client.post(ENVIRONMENTS, json={"id": "example-env-2"}).status_code == 400
        )

    def test_an_id_taken_is_refused(
        self, client: FlaskClient, environment: Environment
    ) -> None:
        response = client.post(
            ENVIRONMENTS, json={"id": environment.id, "name": "Again"}
        )

        assert response.status_code == 409


@pytest.mark.usefixtures("person")
class TestCreateProject:
    def test_a_project_in_the_standing_given(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        response = client.post(
            PROJECTS,
            json={
                "name": "Recipe box",
                "state": "finished",
                "archived": True,
                "members": ["ada"],
                "ticket": "RB-12",
                "repo": "pvginkel/RecipeBox",
                "tasks": [
                    {"id": "scope", "title": "Agree the scope", "status": "done"}
                ],
                "open_items": 1,
                "environment_id": environment.id,
            },
        )

        assert response.status_code == 201
        project = session.get_one(Project, uuid.UUID(response.get_json()["id"]))
        assert (
            project.name,
            project.state_code.value,
            project.archived,
            project.ticket,
            project.repo,
        ) == ("Recipe box", "finished", True, "RB-12", "pvginkel/RecipeBox")
        assert sorted(item.kind_code for item in session.scalars(select(Item))) == [
            "notice",
            "opening",
        ]

    def test_the_defaults_make_an_open_project(
        self, client: FlaskClient, session: Session
    ) -> None:
        response = client.post(PROJECTS, json={"members": ["ada"]})

        project = session.get_one(Project, uuid.UUID(response.get_json()["id"]))
        assert (
            project.name,
            project.state_code.value,
            project.autopilot,
            project.unattended,
        ) == (None, "open", False, False)

    @pytest.mark.parametrize("state", ["draft", "open", "finished"])
    def test_an_unattended_project_in_any_state_its_flag_written_first(
        self, client: FlaskClient, session: Session, state: str
    ) -> None:
        """F151.1, for the specs of a state the UI cannot make (TEST-6)."""
        project_id = _make(client, state=state, archived=True, unattended=True)

        project = session.get_one(Project, uuid.UUID(project_id))
        kinds = [
            transition.kind_code.value
            for transition in session.scalars(
                select(ProjectTransition)
                .where(ProjectTransition.project_id == project.id)
                .order_by(ProjectTransition.id)
            )
        ]
        assert (project.unattended, project.state_code.value, kinds[0]) == (
            True,
            state,
            "unattended_on",
        )
        assert kinds.count("unattended_on") == 1

    @pytest.mark.parametrize(
        "spec",
        [
            {},
            {"members": []},
            {"members": ["ada"], "state": "closed"},
            {"members": ["ada"], "open_items": -1},
            {
                "members": ["ada"],
                "tasks": [{"id": "x", "title": "X", "status": "late"}],
            },
            {"members": ["ada"], "state": "finished", "autopilot": True},
            {"members": ["ada"], "ticket": "not a ticket"},
            {"members": ["ada"], "open_items": 1},
        ],
    )
    def test_a_spec_out_of_the_record_is_refused(
        self, client: FlaskClient, session: Session, spec: dict[str, Any]
    ) -> None:
        response = client.post(PROJECTS, json=spec)

        assert response.status_code == 400

    @pytest.mark.parametrize(
        "spec",
        [
            {"members": ["nobody"]},
            {"members": ["ada"], "environment_id": "nowhere"},
        ],
    )
    def test_what_is_not_on_the_record_is_not_found(
        self, client: FlaskClient, spec: dict[str, Any]
    ) -> None:
        assert client.post(PROJECTS, json=spec).status_code == 404

    def test_past_the_draft_it_is_born_with_its_opening_verbatim(
        self, client: FlaskClient, session: Session, ben: User
    ) -> None:
        words = "Let's camp.\n\n```decision id=D1\nnope: 1\n```\n\n~~~ never closed\n"

        project_id = _make(client, name="Camp", members=["ben", "ada"], opening=words)

        opening = session.scalars(
            select(Item).where(Item.project_id == uuid.UUID(project_id))
        ).one()
        assert (
            opening.kind_code,
            opening.title,
            opening.seq,
            opening.created_by_user_id,
            session.get_one(Document, opening.id).published_text,
        ) == ("opening", "Camp", 1, ben.id, words)

    def test_without_words_or_a_name_the_opening_is_the_invented_one(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(client)

        opening = session.scalars(
            select(Item).where(Item.project_id == uuid.UUID(project_id))
        ).one()
        assert (
            opening.title,
            session.get_one(Document, opening.id).published_text,
        ) == ("New project", OPENING_WORDS)

    @pytest.mark.parametrize("state", ["draft", "open"])
    def test_it_answers_its_folder_in_the_stores_tree(
        self, client: FlaskClient, session: Session, state: str
    ) -> None:
        response = client.post(PROJECTS, json={"members": ["ada"], "state": state})

        body = response.get_json()
        project = session.get_one(Project, uuid.UUID(body["id"]))
        assert body["folder"] == (
            f"draft-{project.number}" if state == "draft" else project.slug
        )

    def test_a_draft_has_no_opening(
        self, client: FlaskClient, session: Session
    ) -> None:
        _make(client, name="Camp", state="draft", opening="Let's camp.")

        assert _count(session, Item) == 0

    @pytest.mark.parametrize("state", ["open", "finished"])
    @pytest.mark.parametrize("document", ["handbook", "journal"])
    def test_past_the_draft_it_is_born_with_its_handbook_and_its_journal_empty(
        self, client: FlaskClient, session: Session, state: str, document: str
    ) -> None:
        project_id = _make(client, name="Camp", state=state)
        slug = session.get_one(Project, uuid.UUID(project_id)).slug

        response = client.get(f"/api/projects/ui/projects/{project_id}/{document}")

        assert (response.status_code, response.get_json()) == (
            200,
            {
                "link": f"http://localhost:3500/projects/{slug}/{document}",
                "title": None,
                "body": [],
                "writing": False,
            },
        )

    @pytest.mark.parametrize("document", ["handbook", "journal"])
    def test_a_draft_has_no_handbook_and_no_journal(
        self, client: FlaskClient, document: str
    ) -> None:
        project_id = _make(client, name="Camp", state="draft")

        assert (
            client.get(f"/api/projects/ui/projects/{project_id}/{document}").status_code
            == 404
        )

    def test_a_name_whose_draft_has_a_fault_is_refused(
        self, client: FlaskClient
    ) -> None:
        response = client.post(
            PROJECTS,
            json={"members": ["ada"], "name": "Box\n\n```question id=Q1\nnope: 1\n```"},
        )

        assert response.status_code == 409


@pytest.mark.usefixtures("person")
class TestCreatePlanSave:
    def test_a_step_left_out_is_removed_and_a_note_left_out_struck(
        self, client: FlaskClient, session: Session
    ) -> None:
        note = {"id": "n1", "summary": "Pegs", "content": "Bring spares."}
        project_id = _make(
            client,
            tasks=[
                {"id": "t1", "title": "Pitch", "status": "done"},
                {"id": "t2", "title": "Cook", "status": "pending", "notes": [note]},
            ],
        )

        response = client.post(
            f"{PROJECTS}/{project_id}/plan/saves",
            json={"tasks": [{"id": "t2", "title": "Cook", "status": "in_progress"}]},
        )

        assert response.status_code == 204
        tasks = {
            task.task_id: task.removed_at is None
            for task in session.scalars(
                select(PlanTask).where(PlanTask.project_id == uuid.UUID(project_id))
            )
        }
        assert tasks == {"t1": False, "t2": True}
        struck = session.scalars(
            select(PlanNote.deleted_at).where(
                PlanNote.project_id == uuid.UUID(project_id)
            )
        ).all()
        assert len(struck) == 1 and struck[0] is not None

    def test_a_save_with_a_fault_is_refused_and_changes_nothing(
        self, client: FlaskClient, session: Session
    ) -> None:
        project_id = _make(
            client, tasks=[{"id": "t1", "title": "Pitch", "status": "done"}]
        )
        task = {"id": "t2", "title": "Cook", "status": "pending"}

        response = client.post(
            f"{PROJECTS}/{project_id}/plan/saves", json={"tasks": [task, task]}
        )

        assert response.status_code == 400
        assert session.scalars(
            select(PlanTask.task_id).where(PlanTask.project_id == uuid.UUID(project_id))
        ).all() == ["t1"]

    def test_no_project_with_the_id_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(f"{PROJECTS}/{uuid.uuid4()}/plan/saves", json={})

        assert response.status_code == 404

    def test_a_step_of_no_status_is_invalid(self, client: FlaskClient) -> None:
        project_id = _make(client)

        response = client.post(
            f"{PROJECTS}/{project_id}/plan/saves",
            json={"tasks": [{"id": "t1", "title": "Pitch"}]},
        )

        assert response.status_code == 400


def _listed(client: FlaskClient) -> list[dict[str, Any]]:
    response = client.get("/api/projects/ui/projects?archived=false")
    assert response.status_code == 200, response.get_json()
    projects: list[dict[str, Any]] = response.get_json()["projects"]
    return projects


def _transition_count(session: Session) -> int:
    return len(session.scalars(select(ProjectTransition.id)).all())


@pytest.mark.usefixtures("person")
class TestArchiveListed:
    def test_every_listed_project_by_its_flag_alone(
        self, client: FlaskClient, session: Session
    ) -> None:
        listed = [_make(client, state=state) for state in ("draft", "open", "finished")]
        archived = _make(client, archived=True)
        transitions = _transition_count(session)

        response = client.post(ARCHIVE)

        assert response.status_code == 200
        assert sorted(response.get_json()["projects"]) == sorted(listed)
        assert _listed(client) == []
        assert dict(session.execute(select(Project.id, Project.archived)).all()) == (
            dict.fromkeys(map(uuid.UUID, [*listed, archived]), True)
        )
        assert _transition_count(session) == transitions

    def test_with_nothing_listed_it_answers_none(self, client: FlaskClient) -> None:
        _make(client)
        assert client.post(ARCHIVE).status_code == 200

        response = client.post(ARCHIVE)

        assert response.status_code == 200
        assert response.get_json() == {"projects": []}


@pytest.mark.usefixtures("person")
class TestBringBack:
    def test_the_projects_archived_are_listed_as_they_were(
        self, client: FlaskClient, session: Session
    ) -> None:
        _make(client, name="Camp", ticket="RB-12", tasks=TASKS)
        _make(client, state="finished")
        archived = _make(client, archived=True)
        before = _listed(client)
        transitions = _transition_count(session)

        response = client.post(
            BRING_BACK, json={"projects": client.post(ARCHIVE).get_json()["projects"]}
        )

        assert response.status_code == 204
        assert _listed(client) == before
        assert session.get_one(Project, uuid.UUID(archived)).archived is True
        assert _transition_count(session) == transitions

    def test_an_id_that_names_no_project_is_not_found_and_brings_back_none(
        self, client: FlaskClient
    ) -> None:
        listed = _make(client)
        client.post(ARCHIVE)

        response = client.post(BRING_BACK, json={"projects": [listed, str(NO_ROW)]})

        assert response.status_code == 404
        assert _listed(client) == []

    @pytest.mark.parametrize(
        "body", [{}, {"projects": "all"}, {"projects": ["not an id"]}]
    )
    def test_a_body_that_is_no_list_of_ids_is_refused(
        self, client: FlaskClient, body: dict[str, Any]
    ) -> None:
        assert client.post(BRING_BACK, json=body).status_code == 400
