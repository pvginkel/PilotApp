"""/api/projects: the project list, the archived projects and a project's
head, as the signed-in person reads them (F1, F2, F3, D012); a draft made
with its first message (F46.1, F47.1), or by a call with its brief (F150.9),
and their answers to its asks in place (F47.4); and what they change of a
project's standing, its transitions and their membership (F4.1, F5, F6, F127,
F128)."""

import base64
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.engine.views import utc_time
from app.models import (
    Block,
    Chat,
    Document,
    Environment,
    Item,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
)
from app.models.reference import (
    AnswerChannel,
    ChatKind,
    DocumentRole,
    SessionState,
    TransitionKind,
    TurnCause,
)
from app.schemas.testing_record import InventedFileSchema, InventedProjectCreateSchema
from app.schemas.timeline import TimelineSchema
from app.services.auth_service import AuthContext
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CallerEnvironmentService,
)
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.job_service import SETUP_TITLE
from app.services.session_scope import STORE_REPO
from tests.support.adoption import FIRST_MENUS
from tests.support.chats import open_conversation
from tests.support.estimates import listed, timed
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, FakeSidecar
from tests.support.starts import configured_starts
from tests.support.store_updates import hold
from tests.support.supervisor import Supervise
from tests.support.turns import turn_in_flight

PROJECTS = "/api/projects"

BASE_URL = "http://localhost:3500"
"""The app's public address in the suite's settings (`baseurl`)."""

ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)
"""The person `_sign_in` signs in, as a service reads them."""


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> Iterator[None]:
    """The routes' session start with a controller and the store configured,
    its loops never run: Create starts the setup through it."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    try:
        yield
    finally:
        container.session_start_service.reset_last_overriding()


def _sign_in(
    client: FlaskClient,
    subject: str = "subject-ada",
    roles: tuple[str, ...] = ("editor",),
) -> None:
    response = client.post(
        "/api/testing/auth/session",
        json={"subject": subject, "name": "Ada Example", "roles": list(roles)},
    )
    assert response.status_code == 201


def _run(
    session: Session, project: Project, environment: Environment
) -> models.Session:
    """An idle work session of `project`, which adds its items."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    session.add(run)
    session.flush()
    return run


def _adopted(container: ServiceContainer) -> uuid.UUID:
    """The adopted Project of an invented group, as a publication that first
    names the group makes it; a `service_user` is its creator."""
    return container.adoption_service().adopt(
        FIRST_MENUS, "The first menus", "The menus Ada wrote by hand."
    )


def _make(container: ServiceContainer, **spec: Any) -> uuid.UUID:
    spec.setdefault("members", ["ada"])
    return (
        container.test_data_service()
        .project(InventedProjectCreateSchema.model_validate(spec))
        .id
    )


@pytest.mark.usefixtures("person")
class TestListProjects:
    def test_the_tabs_of_every_unarchived_project(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        draft = _make(container, state="draft")
        recipes = _make(
            container,
            name="Recipe box",
            ticket="RB-12",
            members=["ben"],
            tasks=[
                {"id": "scope", "title": "Agree the scope", "status": "done"},
                {
                    "id": "build",
                    "title": "Build the card page",
                    "status": "in_progress",
                },
                {"id": "ship", "title": "Ship it", "status": "pending"},
            ],
        )
        finished = _make(container, name="Bike log", state="finished")
        _make(container, name="Photo album", archived=True)
        finished_at = session.scalars(
            select(ProjectTransition.at).where(
                ProjectTransition.project_id == finished,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
        ).one()
        _sign_in(client)

        response = client.get(PROJECTS)

        assert response.status_code == 200
        body = response.get_json()
        assert [tab["address"] for tab in body["projects"]] == [
            f"draft-{session.get_one(Project, draft).number}",
            session.get_one(Project, recipes).slug,
            session.get_one(Project, finished).slug,
        ]
        for tab in body["projects"]:
            tab["address"] = "<its address>"
        assert datetime.fromisoformat(body["projects"][2]["finished_at"]) == finished_at
        body["projects"][2]["finished_at"] = "<the finish>"
        assert body == {
            "projects": [
                {
                    "id": str(draft),
                    "address": "<its address>",
                    "name": None,
                    "ticket": None,
                    "state": "draft",
                    "finished_at": None,
                    "status": None,
                    "member": True,
                    "progress": {"done": 0, "total": 0, "in_progress": []},
                    "badge": {"count": 0, "urgent": False},
                },
                {
                    "id": str(recipes),
                    "address": "<its address>",
                    "name": "Recipe box",
                    "ticket": "RB-12",
                    "state": "open",
                    "finished_at": None,
                    "status": "idle",
                    "member": False,
                    "progress": {
                        "done": 1,
                        "total": 3,
                        "in_progress": ["Build the card page"],
                    },
                    "badge": {"count": 0, "urgent": False},
                },
                {
                    "id": str(finished),
                    "address": "<its address>",
                    "name": "Bike log",
                    "ticket": None,
                    "state": "finished",
                    "finished_at": "<the finish>",
                    "status": None,
                    "member": True,
                    "progress": {"done": 0, "total": 0, "in_progress": []},
                    "badge": {"count": 0, "urgent": False},
                },
            ]
        }

    def test_a_tab_counts_the_items_waiting_on_the_caller(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        camp = session.get_one(Project, _make(container, name="Camp"))
        run = _run(session, camp, environment)
        for title, front_matter in (
            ("Where?", ""),
            ("Storm", "urgent: true\n"),
            ("Opens in May", ""),
            ("Boots?", "for: ben\n"),
        ):
            container.document_service().bear_item(
                camp,
                "notice" if title in ("Storm", "Opens in May") else "question",
                title,
                run,
                f"---\ntitle: {title}\n{front_matter}---\n",
            )
        _sign_in(client)

        (tab,) = client.get(PROJECTS).get_json()["projects"]

        assert tab["badge"] == {"count": 2, "urgent": True}

    def test_archived_reads_the_archived_projects(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        _make(container, name="Kept")
        album = _make(container, name="Photo album", archived=True)
        _sign_in(client)

        response = client.get(PROJECTS, query_string={"archived": "true"})

        assert response.status_code == 200
        assert [tab["id"] for tab in response.get_json()["projects"]] == [str(album)]

    def test_an_adopted_project_is_among_the_archived_ones_in_its_own_state(
        self, client: FlaskClient, container: ServiceContainer, service_user: User
    ) -> None:
        """F128.2: listed there, marked as adopted."""
        _make(container, name="Kept")
        adopted = _adopted(container)
        _sign_in(client)

        (tab,) = client.get(PROJECTS, query_string={"archived": "true"}).get_json()[
            "projects"
        ]

        assert (tab["id"], tab["name"], tab["state"]) == (
            str(adopted),
            "The first menus",
            "adopted",
        )
        assert (tab["status"], tab["finished_at"], tab["member"]) == (None, None, False)
        assert [
            listed["name"] for listed in client.get(PROJECTS).get_json()["projects"]
        ] == ["Kept"]

    def test_no_project_is_an_empty_list(self, client: FlaskClient) -> None:
        _sign_in(client)

        assert client.get(PROJECTS).get_json() == {"projects": []}

    def test_a_person_at_their_first_sign_in_is_a_member_of_none(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        _make(container, name="Theirs")
        _sign_in(client, subject="subject-newcomer")

        (tab,) = client.get(PROJECTS).get_json()["projects"]

        assert tab["member"] is False

    def test_an_archived_that_is_no_boolean_is_refused(
        self, client: FlaskClient
    ) -> None:
        _sign_in(client)

        response = client.get(PROJECTS, query_string={"archived": "sometimes"})

        assert response.status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, roles=())

        assert client.get(PROJECTS).status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(PROJECTS).status_code == 401


LOOKUP = f"{PROJECTS}/lookup"


@pytest.mark.usefixtures("person")
class TestLookupProject:
    def test_a_slug_finds_its_project(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _make(container, name="Bike log")
        _sign_in(client)

        response = client.get(LOOKUP, query_string={"address": recipes.slug})

        assert response.status_code == 200
        assert response.get_json() == {"id": str(recipes.id), "address": recipes.slug}

    def test_a_drafts_name_finds_it(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        draft = session.get_one(Project, _make(container, state="draft"))
        _sign_in(client)

        response = client.get(LOOKUP, query_string={"address": f"draft-{draft.number}"})

        assert response.status_code == 200
        assert response.get_json() == {
            "id": str(draft.id),
            "address": f"draft-{draft.number}",
        }

    def test_a_drafts_name_after_create_answers_the_slug(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """A project's number is its draft's name for good: it is never
        handed out again."""
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)

        response = client.get(
            LOOKUP, query_string={"address": f"draft-{recipes.number}"}
        )

        assert response.status_code == 200
        assert response.get_json() == {"id": str(recipes.id), "address": recipes.slug}

    @pytest.mark.parametrize("state", ["open", "draft"])
    def test_an_id_finds_its_project_and_answers_its_address(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        state: str,
    ) -> None:
        project = session.get_one(Project, _make(container, state=state))
        _sign_in(client)

        response = client.get(LOOKUP, query_string={"address": str(project.id)})

        assert response.status_code == 200
        assert response.get_json() == {
            "id": str(project.id),
            "address": project.slug or f"draft-{project.number}",
        }

    def test_an_archived_project_is_found(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        album = session.get_one(
            Project, _make(container, name="Photo album", archived=True)
        )
        _sign_in(client)

        response = client.get(LOOKUP, query_string={"address": album.slug})

        assert response.status_code == 200
        assert response.get_json()["id"] == str(album.id)

    @pytest.mark.parametrize(
        "address",
        [
            pytest.param("recipe-box", id="slug"),
            pytest.param("draft-999999", id="draft"),
            pytest.param("draft-3000000000", id="draft-past-every-number"),
            pytest.param("draft-" + "9" * 5000, id="draft-past-int"),
            pytest.param("draft-07", id="draft-not-its-name"),
            pytest.param(str(uuid.UUID(int=7)), id="id"),
        ],
    )
    def test_an_address_no_project_is_at_is_not_found(
        self, client: FlaskClient, container: ServiceContainer, address: str
    ) -> None:
        _make(container, name="Bike log")
        _sign_in(client)

        response = client.get(LOOKUP, query_string={"address": address})

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {address} was not found"

    def test_a_link_finds_the_project_of_its_folder_and_answers_its_address(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """F185.5: a draft's folder in it naming its project after Create."""
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)
        link = f"{BASE_URL}/projects/draft-{recipes.number}/items/2-the-palette"

        response = client.get(LOOKUP, query_string={"address": link})

        assert response.status_code == 200
        assert response.get_json() == {"id": str(recipes.id), "address": recipes.slug}

    def test_a_link_of_another_stage_is_not_found(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)
        link = f"https://pilot.example.com/projects/{recipes.slug}"

        response = client.get(LOOKUP, query_string={"address": link})

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {link} was not found"

    @pytest.mark.parametrize("query", [{}, {"address": ""}])
    def test_no_address_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        _sign_in(client)

        assert client.get(LOOKUP, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client, roles=())

        response = client.get(LOOKUP, query_string={"address": recipes.slug})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(LOOKUP, query_string={"address": "recipe-box"})

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestGetProject:
    def test_the_head_of_a_project(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        container.test_data_service().person("ben", "ben")
        recipes = _make(
            container,
            name="Recipe box",
            ticket="RB-12",
            repo="pvginkel/RecipeBox",
            autopilot=True,
            members=["ben", "ada"],
            tasks=[
                {"id": "scope", "title": "Agree the scope", "status": "done"},
                {
                    "id": "build",
                    "title": "Build the card page",
                    "status": "in_progress",
                    "notes": [
                        {
                            "id": "card-layout",
                            "summary": "Cards are one column",
                            "content": "Ben chose one column.",
                        }
                    ],
                },
                {"id": "ship", "title": "Ship it", "status": "pending"},
            ],
            notes=[
                {
                    "id": "print-view",
                    "summary": "A print view is the plan's question",
                    "content": "No task covers printing yet.",
                }
            ],
            open_items=2,
            environment_id=environment.id,
        )
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{recipes}")

        url = f"{BASE_URL}/projects/{session.get_one(Project, recipes).slug}"
        assert response.status_code == 200
        assert response.get_json() == {
            "id": str(recipes),
            "address": session.get_one(Project, recipes).slug,
            "name": "Recipe box",
            "ticket": "RB-12",
            "repo": "pvginkel/RecipeBox",
            "state": "open",
            "archived": False,
            "autopilot": True,
            "unattended": False,
            "finished_with": None,
            "status": "idle",
            "member": True,
            "members": [
                {"handle": "ben", "name": "ben", "initials": "B", "avatar_slot": 2},
                {
                    "handle": "ada",
                    "name": "Ada Example",
                    "initials": "AE",
                    "avatar_slot": 1,
                },
            ],
            "progress": {"done": 1, "total": 3, "in_progress": ["Build the card page"]},
            "tasks": [
                {
                    "id": "scope",
                    "link": f"{url}/plan/scope-agree-the-scope",
                    "title": "Agree the scope",
                    "status": "done",
                    "notes": [],
                },
                {
                    "id": "build",
                    "link": f"{url}/plan/build-build-the-card-page",
                    "title": "Build the card page",
                    "status": "in_progress",
                    "notes": [
                        {
                            "id": "card-layout",
                            "link": f"{url}/plan/notes/card-layout-cards-are-one-column",
                            "summary": "Cards are one column",
                            "content": "Ben chose one column.",
                        }
                    ],
                },
                {
                    "id": "ship",
                    "link": f"{url}/plan/ship-ship-it",
                    "title": "Ship it",
                    "status": "pending",
                    "notes": [],
                },
            ],
            "notes": [
                {
                    "id": "print-view",
                    "link": (
                        f"{url}/plan/notes/print-view-a-print-view-is-the-plan-s-question"
                    ),
                    "summary": "A print view is the plan's question",
                    "content": "No task covers printing yet.",
                }
            ],
            "running_work": [],
            "estimate": None,
            "open_items": 2,
            "autopilot_may_take": 0,
            "create_refusal": "it is no draft",
            "url": url,
        }

    @pytest.mark.parametrize("state", ["draft", "open", "finished"])
    def test_the_head_says_whether_the_project_is_unattended(
        self, client: FlaskClient, container: ServiceContainer, state: str
    ) -> None:
        """F151.1: the flag beside auto pilot, in any state."""
        unattended = _make(
            container, name="Sort the inbox", state=state, unattended=True
        )
        attended = _make(container, name="Recipe box", state=state)
        _sign_in(client)

        heads = [client.get(f"{PROJECTS}/{made}") for made in (unattended, attended)]

        assert [head.status_code for head in heads] == [200, 200]
        assert [
            (head.get_json()["unattended"], head.get_json()["autopilot"])
            for head in heads
        ] == [(True, False), (False, False)]

    def test_the_head_says_what_a_finished_project_ran_with_as_at_its_finish(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        """F150.7: the Finish switches auto pilot off, and a person's the
        unattended flag; `finished_with` has them as they stood."""
        camp = _make(container, name="Camp", autopilot=True, unattended=True)
        _sign_in(client)
        finished = client.post(
            f"{PROJECTS}/{camp}/transitions", json={"kind": "finished"}
        )
        assert finished.status_code == 201

        body = client.get(f"{PROJECTS}/{camp}").get_json()

        assert (body["state"], body["autopilot"], body["unattended"]) == (
            "finished",
            False,
            False,
        )
        assert body["finished_with"] == {"autopilot": True, "unattended": True}

    def test_the_running_work_is_named_for_the_finish_dialog(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=1, environment_id=environment.id
        )
        project = session.get_one(Project, recipes)
        run = _run(session, project, environment)
        run.state_code = SessionState.RUNNING
        container.record_service().place_work(project, run, "Building the card page")
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{recipes}").get_json()

        work = session.get_one(Item, run.id)
        assert body["running_work"] == [
            {
                "id": str(run.id),
                "seq": work.seq,
                "title": "Building the card page",
                "environment": environment.name,
                "in_progress": [],
                "eta": None,
            }
        ]
        assert body["open_items"] == 1

    def test_each_running_work_item_has_its_steps_in_progress_and_its_badge(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        """F150.7, F150.23: the badge in the app's words and the running
        step's kind, which the projects surface hands back, none of its
        figures."""
        camp = _make(container, name="Camp", environment_id=environment.id)
        tents = _running(container, session, camp, environment, "Pitching the tents")
        fire = _running(container, session, camp, environment, "Laying the fire")
        water = _running(container, session, camp, environment, "Fetching water")
        timed(session, water.id, "code-writer", 20)
        turn_in_flight(session, tents)
        listed(session, tents.id, "code-writer", pending=3)
        listed(session, fire.id, "code-writer", running=30, marked=True)
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp}").get_json()

        assert [
            (work["title"], work["in_progress"], work["eta"])
            for work in body["running_work"]
        ] == [
            ("Pitching the tents", [], {"line": "1 h left", "kind": None}),
            (
                "Laying the fire",
                ["The step that runs"],
                {
                    "line": "Its run marks this step as in trouble: it may be stuck.",
                    "kind": "code-writer",
                },
            ),
            ("Fetching water", [], None),
        ]

    def test_a_work_item_held_at_the_gate_has_no_environment(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = _make(container, name="Recipe box", environment_id=environment.id)
        project = session.get_one(Project, recipes)
        run = _run(session, project, environment)
        run.state_code = SessionState.HELD
        run.environment_id = None
        container.record_service().place_work(project, run, "Building the card page")
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{recipes}").get_json()

        [work] = body["running_work"]
        assert (work["title"], work["environment"]) == ("Building the card page", None)

    def test_an_archived_project_reads_as_it_was_left(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        album = _make(container, name="Photo album", state="finished", archived=True)
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{album}").get_json()

        assert (body["state"], body["archived"], body["autopilot"]) == (
            "finished",
            True,
            False,
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/recipe-box").status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{recipes}").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}").status_code == 401


HEAD = f"{PROJECTS}/head"


@pytest.mark.usefixtures("person")
class TestGetProjectAtAddress:
    def test_a_slug_reads_its_projects_head(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _make(container, name="Bike log")
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": recipes.slug})

        assert response.status_code == 200
        assert response.get_json() == client.get(f"{PROJECTS}/{recipes.id}").get_json()
        assert response.get_json()["url"] == f"{BASE_URL}/projects/{recipes.slug}"

    def test_an_id_reads_its_projects_head(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": str(recipes)})

        assert response.status_code == 200
        assert response.get_json()["id"] == str(recipes)

    def test_a_drafts_folder_reads_its_head(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        draft = session.get_one(Project, _make(container, state="draft"))
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": f"draft-{draft.number}"})

        assert response.status_code == 200
        body = response.get_json()
        assert (body["id"], body["address"], body["state"]) == (
            str(draft.id),
            f"draft-{draft.number}",
            "draft",
        )
        assert body["url"] == f"{BASE_URL}/projects/draft-{draft.number}"

    def test_a_link_reads_the_head_of_the_project_of_its_folder(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """F185.5."""
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)

        response = client.get(
            HEAD, query_string={"address": f"{BASE_URL}/projects/{recipes.slug}/plan"}
        )

        assert response.status_code == 200
        assert response.get_json() == client.get(f"{PROJECTS}/{recipes.id}").get_json()

    def test_a_drafts_folder_goes_on_reading_its_project_once_created(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": f"draft-{recipes.number}"})

        assert response.status_code == 200
        body = response.get_json()
        assert (body["id"], body["address"]) == (str(recipes.id), recipes.slug)

    def test_an_adopted_projects_head_is_read(
        self, client: FlaskClient, container: ServiceContainer, service_user: User
    ) -> None:
        adopted = _adopted(container)
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": str(adopted)})

        assert response.status_code == 200
        body = response.get_json()
        assert (body["state"], body["archived"], body["name"]) == (
            "adopted",
            True,
            "The first menus",
        )
        assert (body["status"], body["members"], body["member"]) == (None, [], False)

    def test_an_archived_projects_head_is_read(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        album = session.get_one(
            Project, _make(container, name="Photo album", archived=True)
        )
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": album.slug})

        assert response.status_code == 200
        assert response.get_json()["archived"] is True

    @pytest.mark.parametrize(
        "address",
        [
            pytest.param("recipe-box", id="slug"),
            pytest.param("draft-999999", id="draft"),
            pytest.param(str(uuid.UUID(int=7)), id="id"),
        ],
    )
    def test_an_address_no_project_is_at_is_not_found(
        self, client: FlaskClient, container: ServiceContainer, address: str
    ) -> None:
        _make(container, name="Bike log")
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": address})

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {address} was not found"

    @pytest.mark.parametrize("query", [{}, {"address": ""}])
    def test_no_address_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        _sign_in(client)

        assert client.get(HEAD, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client, roles=())

        response = client.get(HEAD, query_string={"address": recipes.slug})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(HEAD, query_string={"address": "recipe-box"})

        assert response.status_code == 401


_DECISION = """---
title: Which tent?
step: build
---

# Which tent?

The dome stands up in five minutes.

```decision id=D1
options:
  - Dome: up in five minutes
  - Tunnel
recommend: Dome
```
"""


ITEMS = f"{PROJECTS}/items"


@pytest.mark.usefixtures("person")
class TestListItemsAtAddress:
    def test_the_open_items_are_indexed_in_seq_order(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = session.get_one(
            Project,
            _make(
                container,
                name="Recipe box",
                open_items=2,
                environment_id=environment.id,
            ),
        )
        opening, first, second = session.scalars(
            select(Item).where(Item.project_id == recipes.id).order_by(Item.seq)
        )
        first.urgent = True
        first.for_user_id = recipes.created_by_user_id
        second.done_at = datetime.now(UTC)
        second.done_cause_code = "marked"
        session.flush()
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": recipes.slug})

        assert response.status_code == 200
        assert response.get_json() == {
            "items": [
                {
                    "seq": 1,
                    "kind": "opening",
                    "title": "Recipe box",
                    "path": f"{recipes.slug}/items/1-recipe-box.md",
                    "created_at": utc_time(opening.created_at),
                    "done_cause": None,
                    "for_handle": None,
                    "urgent": False,
                },
                {
                    "seq": 2,
                    "kind": "notice",
                    "title": "Notice 1",
                    "path": f"{recipes.slug}/items/2-notice-1.md",
                    "created_at": utc_time(first.created_at),
                    "done_cause": None,
                    "for_handle": "ada",
                    "urgent": True,
                },
            ]
        }

    def test_open_false_indexes_every_item(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=1, environment_id=environment.id
        )
        notice = session.scalars(
            select(Item).where(Item.project_id == recipes, Item.seq == 2)
        ).one()
        notice.done_at = datetime.now(UTC)
        notice.done_cause_code = "marked"
        session.flush()
        _sign_in(client)

        opened = client.get(ITEMS, query_string={"address": str(recipes)})
        every = client.get(
            ITEMS, query_string={"address": str(recipes), "open": "false"}
        )

        assert [item["seq"] for item in opened.get_json()["items"]] == [1]
        assert [
            (item["seq"], item["done_cause"]) for item in every.get_json()["items"]
        ] == [(1, None), (2, "marked")]

    def test_a_kind_indexes_its_items_alone(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=2, environment_id=environment.id
        )
        _sign_in(client)

        notices = client.get(
            ITEMS, query_string={"address": str(recipes), "kind": "notice"}
        )
        waits = client.get(
            ITEMS, query_string={"address": str(recipes), "kind": "card_wait"}
        )

        assert [item["seq"] for item in notices.get_json()["items"]] == [2, 3]
        assert (waits.status_code, waits.get_json()) == (200, {"items": []})

    def test_a_drafts_folder_names_it_and_starts_its_paths(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        draft = session.get_one(Project, _make(container, state="draft"))
        run = _run(session, draft, environment)
        container.document_service().bear_item(draft, "notice", "The palette", run)
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": f"draft-{draft.number}"})

        assert response.status_code == 200
        assert [item["path"] for item in response.get_json()["items"]] == [
            f"draft-{draft.number}/items/1-the-palette.md"
        ]

    def test_a_link_names_the_project_of_its_folder(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """F185.5: its paths start from the project's folder as it is now."""
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)
        link = f"{BASE_URL}/projects/draft-{recipes.number}/items/1"

        response = client.get(ITEMS, query_string={"address": link})

        assert response.status_code == 200
        assert response.get_json() == (
            client.get(ITEMS, query_string={"address": recipes.slug}).get_json()
        )
        assert [item["kind"] for item in response.get_json()["items"]] == ["opening"]

    def test_an_archived_projects_items_are_indexed(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        album = session.get_one(
            Project,
            _make(container, name="Photo album", state="finished", archived=True),
        )
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": album.slug})

        assert response.status_code == 200
        assert [item["kind"] for item in response.get_json()["items"]] == ["opening"]

    def test_an_address_no_project_is_at_is_not_found(
        self, client: FlaskClient
    ) -> None:
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": "bike-log"})

        assert response.status_code == 404
        assert response.get_json()["error"] == "Project bike-log was not found"

    @pytest.mark.parametrize(
        "query",
        [
            {},
            {"address": ""},
            {"address": "recipe-box", "open": "maybe"},
            {"address": "recipe-box", "kind": "memo"},
        ],
    )
    def test_no_address_or_a_value_that_is_none_of_its_own_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        _sign_in(client)

        assert client.get(ITEMS, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, roles=())

        response = client.get(ITEMS, query_string={"address": "recipe-box"})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(ITEMS, query_string={"address": "recipe-box"})

        assert response.status_code == 401


def _stamped(body: dict[str, Any], path: tuple[str | int, ...]) -> datetime:
    """The time at `path` in `body`, replaced by a placeholder."""
    *parents, key = path
    holder: Any = body
    for parent in parents:
        holder = holder[parent]
    moment = datetime.fromisoformat(holder[key])
    holder[key] = "<time>"
    return moment


@pytest.mark.usefixtures("person")
class TestGetTimeline:
    def test_the_timeline_of_a_project(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        camp = session.get_one(
            Project,
            _make(
                container,
                name="Camp",
                tasks=[{"id": "build", "title": "Build the camp", "status": "pending"}],
                opening="Let's camp.\n",
            ),
        )
        run = _run(session, camp, environment)
        documents = container.document_service()
        opening = session.scalars(select(Item).where(Item.project_id == camp.id)).one()
        decision = documents.bear_item(camp, "decision", "Which tent?", run, _DECISION)
        container.record_service().answer(
            session.get_one(Document, decision.id),
            "D1",
            person,
            "Tunnel",
            note="More room.",
        )
        notice = documents.bear_item(
            camp,
            "notice",
            "Storm",
            run,
            "---\ntitle: Storm\nurgent: true\nfor: ben\n---\n\nA storm comes.\n",
        )
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp.id}/timeline")

        assert response.status_code == 200
        body = response.get_json()
        assert [
            _stamped(body, ("items", index, "created_at")) for index in range(3)
        ] == [opening.created_at, decision.created_at, notice.created_at]
        assert _stamped(body, ("items", 1, "done", "at")) == decision.done_at
        assert (
            _stamped(body, ("items", 1, "body", 1, "block", "at")) == decision.done_at
        )
        ada = {
            "kind": "person",
            "handle": "ada",
            "name": "Ada Example",
            "initials": "AE",
            "avatar_slot": 1,
        }
        url = f"{BASE_URL}/projects/{camp.slug}"
        assert body == {
            "finished_at": None,
            "archive_question": None,
            "items": [
                {
                    "id": str(opening.id),
                    "seq": 1,
                    "link": f"{url}/items/1-camp",
                    "kind": "opening",
                    "form": "prose",
                    "title": "Camp",
                    "file_name": None,
                    "created_at": "<time>",
                    "step": None,
                    "urgent": False,
                    "for_user": None,
                    "done": None,
                    "folded": False,
                    "close_starts_work": False,
                    "concept": False,
                    "author": ada,
                    "words": "Let's camp.\n",
                    "body": None,
                    "summary": None,
                    "word_count": None,
                    "read_minutes": None,
                    "writing": False,
                    "awaiting_read": False,
                    "edited_at": None,
                    "attachments": [],
                    "clarifications": [],
                    "work": None,
                    "wait": None,
                    "debriefs": None,
                    "pilots_work": None,
                    "cancel": None,
                    "job": None,
                    "after_turn": None,
                    "pilots_note": None,
                    "send_alert": None,
                },
                {
                    "id": str(decision.id),
                    "seq": 2,
                    "link": f"{url}/items/2-which-tent",
                    "kind": "decision",
                    "form": "prose",
                    "title": "Which tent?",
                    "file_name": None,
                    "created_at": "<time>",
                    "step": {"id": "build", "title": "Build the camp"},
                    "urgent": False,
                    "for_user": None,
                    "done": {
                        "at": "<time>",
                        "cause": "answered",
                        "by": ada,
                        "undo": True,
                    },
                    "folded": False,
                    "close_starts_work": False,
                    "concept": False,
                    "author": None,
                    "words": None,
                    "body": [
                        {
                            "type": "prose",
                            "markdown": "The dome stands up in five minutes.",
                            "section": None,
                        },
                        {
                            "type": "block",
                            "block": {
                                "id": "D1",
                                "link": f"{url}/items/2-which-tent/blocks/D1-which-tent",
                                "kind": "decision",
                                "confirmation": False,
                                "because": None,
                                "proposal": None,
                                "default": None,
                                "check": None,
                                "options": [
                                    {
                                        "label": "Dome",
                                        "text": "up in five minutes",
                                        "recommended": True,
                                    },
                                    {
                                        "label": "Tunnel",
                                        "text": None,
                                        "recommended": False,
                                    },
                                ],
                                "answer": "Tunnel",
                                "by": ada,
                                "at": "<time>",
                                "note": "More room.",
                                "via": "app",
                                "in_chat": None,
                                "done": None,
                                "claim": None,
                                "held": None,
                                "deferral": None,
                                "writer_asked": False,
                                "pilots_note": None,
                                "section": None,
                            },
                        },
                    ],
                    "summary": None,
                    "word_count": 24,
                    "read_minutes": 1,
                    "writing": False,
                    "awaiting_read": False,
                    "edited_at": None,
                    "attachments": [],
                    "clarifications": [],
                    "work": None,
                    "wait": None,
                    "debriefs": None,
                    "pilots_work": None,
                    "cancel": None,
                    "job": None,
                    "after_turn": None,
                    "pilots_note": None,
                    "send_alert": None,
                },
                {
                    "id": str(notice.id),
                    "seq": 3,
                    "link": f"{url}/items/3-storm",
                    "kind": "notice",
                    "form": "prose",
                    "title": "Storm",
                    "file_name": None,
                    "created_at": "<time>",
                    "step": None,
                    "urgent": True,
                    "for_user": {
                        "kind": "person",
                        "handle": "ben",
                        "name": "Ben Example",
                        "initials": "BE",
                        "avatar_slot": 2,
                    },
                    "done": None,
                    "folded": False,
                    "close_starts_work": False,
                    "concept": False,
                    "author": None,
                    "words": None,
                    "body": [
                        {"type": "prose", "markdown": "A storm comes.", "section": None}
                    ],
                    "summary": None,
                    "word_count": 3,
                    "read_minutes": 1,
                    "writing": False,
                    "awaiting_read": False,
                    "edited_at": None,
                    "attachments": [],
                    "clarifications": [],
                    "work": None,
                    "wait": None,
                    "debriefs": None,
                    "pilots_work": None,
                    "cancel": None,
                    "job": None,
                    "after_turn": None,
                    "pilots_note": None,
                    "send_alert": None,
                },
            ],
            "conversations": [],
            "ready_after": None,
            "unhung_attachments": [],
        }

    def test_its_conversations_stand_beside_its_items_never_among_them(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        service_user: User,
    ) -> None:
        camp = session.get_one(Project, _make(container, name="Camp"))
        caller = Environment(
            id="example-recipebox-1a2b3c", name="RecipeBox-2", exempt=False
        )
        session.add(caller)
        session.flush()
        (opening,) = session.scalars(select(Item).where(Item.project_id == camp.id))
        run = open_conversation(
            session,
            camp,
            caller,
            caller_session="monday",
            opened_at=datetime(2020, 1, 1, tzinfo=UTC),
            state=SessionState.RUNNING,
            opener=service_user,
        )
        run.turn_started_at = datetime(2020, 1, 1, 0, 1, tzinfo=UTC)
        session.flush()
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp.id}/timeline").get_json()

        assert [item["id"] for item in body["items"]] == [str(opening.id)]
        assert body["conversations"] == [
            {
                "id": str(run.id),
                "before": str(opening.id),
                "opened_at": "2020-01-01T00:00:00Z",
                "title": "Hello.",
                "environment": {
                    "id": "example-recipebox-1a2b3c",
                    "name": "RecipeBox-2",
                },
                "session": "monday",
                "answering": True,
                "answering_since": "2020-01-01T00:01:00Z",
                "closed_at": None,
                "close_cause": None,
            }
        ]

    def test_a_work_items_entry_carries_its_session(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        camp = session.get_one(Project, _make(container, name="Camp"))
        run = _run(session, camp, environment)
        container.record_service().place_work(camp, run, "Build the camp")
        run.state_code = SessionState.RUNNING
        run.started_at = datetime.fromisoformat("2026-10-24T09:00:00+00:00")
        run.current_line = {
            "state": "working",
            "since": "2026-10-24T09:01:00+00:00",
            "step": {"tool": "Read", "input": {"file_path": "/work/Camp/plan.json"}},
        }
        session.flush()
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp.id}/timeline").get_json()

        _opening, work = body["items"]
        assert (
            _stamped(work, ("work", "started_at")),
            _stamped(work, ("work", "current_line", "since")),
        ) == (run.started_at, datetime.fromisoformat("2026-10-24T09:01:00+00:00"))
        assert work["work"] == {
            "state": "running",
            "current_line": {
                "state": "working",
                "since": "<time>",
                "step": {
                    "tool": "Read",
                    "input": {"file_path": "/work/Camp/plan.json"},
                },
                "agent": None,
                "task": None,
                "text": None,
            },
            "environment": {"id": environment.id, "name": "Example-1"},
            "started_at": "<time>",
            "error": None,
            "autopilot": False,
            "pilots_own": False,
            "setup": False,
            "held_reason": None,
            "held_running": None,
            "note": None,
            "waiting_on_documents": False,
            "stopped_at": None,
            "stopped_by": None,
            "stopped_cause": None,
            "nudge_owed": False,
            "retried": None,
            "progress": [],
            "debriefed": False,
            "estimate": None,
        }

    def test_a_block_s_own_section_rides_with_its_text(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        camp = session.get_one(Project, _make(container, name="Camp"))
        container.document_service().bear_item(
            camp,
            "document",
            "Camp kit",
            _run(session, camp, environment),
            "# Camp kit\n\nWhat we bring.\n\n## Which tent?\n\n"
            "```question id=Q1\n```\n",
        )
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp.id}/timeline").get_json()

        parts = body["items"][1]["body"]
        assert [
            (part["type"], part.get("markdown"), part.get("section")) for part in parts
        ] == [
            ("prose", "What we bring.", None),
            ("prose", "## Which tent?", "Q1"),
            ("block", None, None),
        ]
        assert parts[2]["block"]["section"] == {"heading": "Which tent?"}

    def test_a_documents_summary_writing_and_attachments_ride_with_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        camp = _make(container, name="Camp", environment_id=environment.id)
        data = container.test_data_service()
        item = data.item(
            camp,
            "review",
            "Camp kit",
            "---\ntitle: Camp kit\nsummary: What we bring.\n---\n\nBoots.\n",
        )
        data.save(
            item.id,
            "---\ntitle: Camp kit\nsummary: What we bring.\n---\n\nBoots, a tent.\n",
        )
        (sketch,) = data.attach(
            item.id,
            [
                InventedFileSchema.model_validate(
                    {
                        "title": "Sketch",
                        "filename": "sketch.md",
                        "content_type": "text/markdown",
                        "content": base64.b64encode(b"# Sketch\n").decode(),
                    }
                )
            ],
        )
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp}/timeline").get_json()

        line = body["items"][1]
        assert _stamped(line, ("attachments", 0, "copied_at")) == sketch.copied_at
        assert {
            key: line[key]
            for key in (
                "summary",
                "word_count",
                "read_minutes",
                "writing",
                "edited_at",
                "attachments",
            )
        } == {
            "summary": "What we bring.",
            "word_count": 3,
            "read_minutes": 1,
            "writing": True,
            "edited_at": None,
            "attachments": [
                {
                    "id": str(sketch.id),
                    "link": (
                        f"{BASE_URL}/projects/{session.get_one(Project, camp).slug}"
                        "/attachments/1/sketch.md"
                    ),
                    "title": "Sketch",
                    "filename": "sketch.md",
                    "content_type": "text/markdown",
                    "size": 9,
                    "batch": 1,
                    "copied_at": "<time>",
                    "source": f"{environment.id}:/work/Invented/sketch.md",
                }
            ],
        }

    def test_a_finished_project_has_its_finish(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        bikes = _make(container, name="Bike log", state="finished")
        finished_at = session.scalars(
            select(ProjectTransition.at).where(
                ProjectTransition.project_id == bikes,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
        ).one()
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{bikes}/timeline").get_json()

        assert datetime.fromisoformat(body["finished_at"]) == finished_at
        assert body["archive_question"] is None
        assert [item["kind"] for item in body["items"]] == ["opening"]

    def test_a_project_finished_by_finish_has_its_archive_question(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)
        client.post(f"{PROJECTS}/{camp}/transitions", json={"kind": "finished"})

        body = client.get(f"{PROJECTS}/{camp}/timeline").get_json()

        assert body["items"][-1]["kind"] == "archive_question"
        assert body["archive_question"] == body["items"][-1]["id"]

    def test_the_timeline_is_answered_as_read_and_never_validated_again(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)
        expected = container.timeline_service().timeline(camp).model_dump(mode="json")

        def validated_again(*_: object, **__: object) -> None:
            raise AssertionError("the timeline was validated again")

        monkeypatch.setattr(TimelineSchema, "model_validate", validated_again)
        monkeypatch.setattr(TimelineSchema, "model_validate_json", validated_again)
        response = client.get(f"{PROJECTS}/{camp}/timeline")

        assert response.status_code == 200
        assert response.get_json() == expected

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}/timeline")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/camp/timeline").status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{camp}/timeline").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}/timeline").status_code == 401


def _running(
    container: ServiceContainer,
    session: Session,
    project_id: uuid.UUID,
    environment: Environment,
    title: str,
) -> models.Session:
    """A running work session of the project, with its work item."""
    project = session.get_one(Project, project_id)
    run = _run(session, project, environment)
    run.state_code = SessionState.RUNNING
    container.record_service().place_work(project, run, title)
    return run


@pytest.mark.usefixtures("person")
class TestGetEstimates:
    def test_the_projects_estimate_and_its_running_work_items(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        """F156.8, F156.12, F156.13: what the page reads each minute is what
        its head and its timeline's work items carry, computed again, the
        running step's figures with it."""
        camp = _make(container, name="Camp", environment_id=environment.id)
        tents = _running(container, session, camp, environment, "Pitching the tents")
        fire = _running(container, session, camp, environment, "Laying the fire")
        water = _running(container, session, camp, environment, "Fetching water")
        timed(session, water.id, "code-writer", 20)
        turn_in_flight(session, tents)
        listed(session, tents.id, "code-writer", pending=3)
        listed(session, fire.id, "code-writer", running=30, marked=True)
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp}/estimates")

        assert response.status_code == 200
        body = response.get_json()
        # Its running step's seconds move from one read to the next.
        ran = body["estimate"].pop("ran_seconds")
        assert 30 * 60 <= ran < 31 * 60
        assert body["work_items"][1]["estimate"].pop("ran_seconds") == ran
        outrun = {
            "minutes": None,
            "longer_than_usual": "outrun",
            "marked": True,
            "kind": "code-writer",
            "step_figures": [
                {
                    "kind": "code-writer",
                    "so_far_minutes": 30,
                    "normal_minutes": 20,
                    "slow_minutes": 20,
                    "longest_minutes": 20,
                    "timings": 10,
                }
            ],
            "run_figures": None,
        }
        assert body == {
            "estimate": {**outrun, "item_id": str(fire.id)},
            "work_items": [
                {
                    "id": str(tents.id),
                    "estimate": {
                        "minutes": 60,
                        "longer_than_usual": None,
                        "marked": False,
                        "kind": None,
                        "ran_seconds": 0,
                        "step_figures": [],
                        "run_figures": {
                            "so_far_minutes": 0,
                            "normal_minutes": 60,
                            "slow_minutes": 95,
                        },
                    },
                },
                {"id": str(fire.id), "estimate": outrun},
            ],
        }
        head = client.get(f"{PROJECTS}/{camp}").get_json()["estimate"]
        assert 30 * 60 <= head.pop("ran_seconds") < 31 * 60
        assert head == body["estimate"]
        works = {
            item["id"]: item["work"]["estimate"]
            for item in client.get(f"{PROJECTS}/{camp}/timeline").get_json()["items"]
            if item["work"] is not None
        }
        assert 30 * 60 <= works[str(fire.id)].pop("ran_seconds") < 31 * 60
        assert [works[each["id"]] for each in body["work_items"]] == [
            each["estimate"] for each in body["work_items"]
        ]

    def test_a_project_with_no_badge_to_show(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp}/estimates")

        assert (response.status_code, response.get_json()) == (
            200,
            {"estimate": None, "work_items": []},
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}/estimates")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/camp/estimates").status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{camp}/estimates").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}/estimates")

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestGetProjectDocuments:
    """The project's draft, `project.md`, its handbook and its journal, read
    only."""

    def test_the_handbook_and_the_journal_born_at_create_read_empty_the_draft_its_name(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        camp = _make(container, name="Camp")
        url = f"{BASE_URL}/projects/{session.get_one(Project, camp).slug}"
        _sign_in(client)

        handbook = client.get(f"{PROJECTS}/{camp}/handbook")
        journal = client.get(f"{PROJECTS}/{camp}/journal")
        draft = client.get(f"{PROJECTS}/{camp}/draft")

        assert (handbook.status_code, handbook.get_json()) == (
            200,
            {"link": f"{url}/handbook", "title": None, "body": [], "writing": False},
        )
        assert (journal.status_code, journal.get_json()) == (
            200,
            {"link": f"{url}/journal", "title": None, "body": [], "writing": False},
        )
        assert (draft.status_code, draft.get_json()) == (
            200,
            {"link": f"{url}/project", "title": "Camp", "body": [], "writing": False},
        )

    @pytest.mark.parametrize(
        ("document", "path"),
        [("draft", "project"), ("handbook", "handbook"), ("journal", "journal")],
    )
    def test_a_save_reads_as_drawn_while_pilot_writes_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        document: str,
        path: str,
    ) -> None:
        camp = _make(container, name="Camp", environment_id=environment.id)
        container.test_data_service().save_project_document(
            camp, DocumentRole(document), "# Camp\n\nTwo tents.\n"
        )
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp}/{document}")

        assert response.status_code == 200
        assert response.get_json() == {
            "link": f"{BASE_URL}/projects/{session.get_one(Project, camp).slug}/{path}",
            "title": "Camp",
            "body": [{"type": "prose", "markdown": "Two tents.", "section": None}],
            "writing": True,
        }

    @pytest.mark.parametrize("document", ["handbook", "journal"])
    def test_a_drafts_handbook_and_journal_are_not_found(
        self, client: FlaskClient, container: ServiceContainer, document: str
    ) -> None:
        draft = _make(container, state="draft")
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{draft}/{document}")

        assert response.status_code == 404
        assert response.get_json()["error"] == (
            f"{document.capitalize()} of project {draft} was not found"
        )

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_an_unknown_project_is_not_found(
        self, client: FlaskClient, document: str
    ) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}/{document}")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, document: str
    ) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/camp/{document}").status_code == 404

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, document: str
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{camp}/{document}").status_code == 403

    @pytest.mark.parametrize("document", ["draft", "handbook", "journal"])
    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient, document: str
    ) -> None:
        response = oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}/{document}")

        assert response.status_code == 401


DRAFT_ASKS = """---
title: Camp
---

```question id=Q1
default: The lake
```

```action id=A1
```
"""


def _drafted(container: ServiceContainer, environment: Environment) -> uuid.UUID:
    """A draft whose `project.md` Pilot wrote with two asks."""
    draft = _make(container, state="draft", environment_id=environment.id)
    container.test_data_service().save_project_document(
        draft, DocumentRole.DRAFT, DRAFT_ASKS
    )
    return draft


def _draft_block(client: FlaskClient, project_id: uuid.UUID, local_id: str) -> Any:
    body = client.get(f"{PROJECTS}/{project_id}/draft").get_json()["body"]
    return next(
        part["block"]
        for part in body
        if part["type"] == "block" and part["block"]["id"] == local_id
    )


@pytest.mark.usefixtures("person")
class TestAnswerDraftBlock:
    """A person's answer to the draft's ask, in place (F47.4)."""

    def test_the_answer_is_written_into_the_draft(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/Q1/answer",
            json={"answer": "The forest", "note": "Shade."},
        )

        assert response.status_code == 204
        block = _draft_block(client, draft, "Q1")
        assert (
            block["answer"],
            block["by"]["handle"],
            block["via"],
            block["note"],
        ) == (
            "The forest",
            "ada",
            "app",
            "Shade.",
        )

    def test_past_create_project_md_takes_no_answer(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{camp}/draft/blocks/Q1/answer", json={"answer": "The lake"}
        )

        assert response.status_code == 409
        assert response.get_json()["error"].endswith(
            "because the project is no draft: its `project.md` takes no answer"
        )

    def test_an_unknown_project_or_ask_is_not_found(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        unknown = client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/Q1/answer",
            json={"answer": "The lake"},
        )
        no_ask = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/Q9/answer", json={"answer": "The lake"}
        )

        assert (unknown.status_code, no_ask.status_code) == (404, 404)

    def test_a_body_that_is_no_answer_is_refused(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{draft}/draft/blocks/Q1/answer", json={})

        assert response.status_code == 400

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client, roles=())

        response = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/Q1/answer", json={"answer": "The lake"}
        )

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/Q1/answer",
            json={"answer": "The lake"},
        )

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestMarkDraftActionDone:
    """Done on the draft's action without options, in place (F47.4)."""

    def test_the_done_is_written_into_the_draft_with_the_paste_back(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{draft}/draft/blocks/A1/done", json={"note": "Pitched."}
        )

        assert response.status_code == 204
        block = _draft_block(client, draft, "A1")
        assert (block["done"] is not None, block["by"]["handle"], block["note"]) == (
            True,
            "ada",
            "Pitched.",
        )

    def test_a_question_takes_no_done(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{draft}/draft/blocks/Q1/done", json={})

        assert response.status_code == 409
        assert response.get_json()["error"].endswith(
            "because block Q1 is a question, not an action"
        )

    def test_past_create_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{camp}/draft/blocks/A1/done", json={})

        assert response.status_code == 409

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/A1/done", json={}
        )

        assert response.status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, environment: Environment
    ) -> None:
        draft = _drafted(container, environment)
        _sign_in(client, roles=())

        response = client.post(f"{PROJECTS}/{draft}/draft/blocks/A1/done", json={})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{PROJECTS}/{uuid.uuid4()}/draft/blocks/A1/done", json={}
        )

        assert response.status_code == 401


CAMP_DRAFT = "---\ntitle: Camp site\nslug: camp-site\n---\n\nNear a lake.\n"


def _definition_chat(
    session: Session, draft: Project, author: User, words: str
) -> None:
    """The draft's definition chat, idle after `author`'s first message."""
    run = models.Session(
        project_id=draft.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    session.add(run)
    session.flush()
    session.add(
        Chat(
            id=run.id,
            project_id=draft.id,
            session_kind_code="chat",
            kind_code=ChatKind.DEFINITION,
        )
    )
    now = datetime.now(UTC)
    session.add(
        Turn(
            session_id=run.id,
            seq=1,
            author_user_id=author.id,
            message=words,
            words=words,
            started_at=now,
            ended_at=now,
            cause_code=TurnCause.PERSON,
        )
    )
    session.flush()


_PUSH = """---
title: Push the release
---

```decision id=C1
type: confirmation
because: rider
proposal: Push with the map fix riding along.
```
"""


@pytest.mark.usefixtures("person")
class TestAddTransition:
    def test_finish_answers_the_head_with_its_new_standing(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        environment: Environment,
        session: Session,
        person: User,
    ) -> None:
        recipes = _make(
            container,
            name="Recipe box",
            autopilot=True,
            open_items=2,
            environment_id=environment.id,
        )
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "finished"}
        )

        assert response.status_code == 201
        body = response.get_json()
        assert body["id"] == str(recipes)
        assert (
            body["state"],
            body["archived"],
            body["autopilot"],
            body["member"],
            body["open_items"],
        ) == ("finished", False, False, True, 1)
        assert [
            (transition.kind_code, transition.by_user_id)
            for transition in session.scalars(
                select(ProjectTransition)
                .where(ProjectTransition.project_id == recipes)
                .order_by(ProjectTransition.at, ProjectTransition.id)
            )
        ][-2:] == [
            (TransitionKind.FINISHED, person.id),
            (TransitionKind.AUTOPILOT_OFF, person.id),
        ]
        assert {
            item.done_cause_code
            for item in session.scalars(
                select(Item).where(
                    Item.project_id == recipes,
                    Item.kind_code.not_in(["opening", "archive_question"]),
                )
            )
        } == {"finished"}

    @pytest.mark.parametrize(
        ("spec", "kind", "standing"),
        [
            ({"state": "finished"}, "reopened", ("open", False, False)),
            ({"state": "finished"}, "archived", ("finished", True, False)),
            (
                {"autopilot": True, "archived": True},
                "brought_back",
                ("open", False, True),
            ),
            ({}, "autopilot_on", ("open", False, True)),
            ({"autopilot": True}, "autopilot_off", ("open", False, False)),
        ],
    )
    def test_every_kind_a_person_makes(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        spec: dict[str, Any],
        kind: str,
        standing: tuple[str, bool, bool],
    ) -> None:
        recipes = _make(container, name="Recipe box", **spec)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{recipes}/transitions", json={"kind": kind})

        assert response.status_code == 201
        body = response.get_json()
        assert (body["state"], body["archived"], body["autopilot"]) == standing

    def test_the_take_over_switches_the_unattended_flag_off_and_nothing_else(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        """F151.1; DB 340."""
        recipes = _make(container, name="Recipe box", autopilot=True, unattended=True)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "unattended_off"}
        )

        assert response.status_code == 201
        body = response.get_json()
        assert (
            body["state"],
            body["archived"],
            body["autopilot"],
            body["unattended"],
        ) == ("open", False, True, False)

    @pytest.mark.parametrize(
        ("spec", "cause"),
        [
            ({}, "it is not unattended"),
            (
                {"unattended": True, "archived": True},
                "it is archived, and an archived project takes Bring back alone",
            ),
        ],
        ids=["attended", "archived"],
    )
    def test_a_take_over_its_standing_does_not_allow_is_a_conflict(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        spec: dict[str, Any],
        cause: str,
    ) -> None:
        recipes = _make(container, name="Recipe box", **spec)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "unattended_off"}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot take over Recipe box because {cause}"
        )
        head = client.get(f"{PROJECTS}/{recipes}").get_json()
        assert head["unattended"] is spec.get("unattended", False)

    @pytest.mark.parametrize(
        "kind", ["brought_back", "archived", "finished", "reopened", "autopilot_on"]
    )
    def test_a_transition_of_an_adopted_project_is_a_conflict(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        service_user: User,
        kind: str,
    ) -> None:
        """DB 170."""
        adopted = _adopted(container)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{adopted}/transitions", json={"kind": kind})

        assert response.status_code == 409
        assert response.get_json()["error"].endswith(
            "because it is adopted, and an adopted project stays as it was born"
        )
        body = client.get(f"{PROJECTS}/{adopted}").get_json()
        assert (body["state"], body["archived"]) == ("adopted", True)

    def test_adopted_is_no_transition_a_caller_makes(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "adopted"}
        )

        assert response.status_code == 400

    def test_auto_pilot_on_with_the_yes_answers_the_confirmations_it_takes(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        recipes = _make(container, name="Recipe box")
        project = session.get_one(Project, recipes)
        item = container.document_service().bear_item(
            project,
            "decision",
            "Push the release",
            _run(session, project, environment),
            _PUSH,
        )
        _sign_in(client)
        assert client.get(f"{PROJECTS}/{recipes}").get_json()["autopilot_may_take"] == 1

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions",
            json={"kind": "autopilot_on", "answer_confirmations": True},
        )

        assert response.status_code == 201
        body = response.get_json()
        assert (body["autopilot"], body["autopilot_may_take"]) == (True, 0)
        block = session.scalars(select(Block).where(Block.document_id == item.id)).one()
        assert (block.answer, block.answered_by_user_id, block.via_code) == (
            "Yes",
            person.id,
            AnswerChannel.AUTOPILOT,
        )

    def test_auto_pilot_on_without_the_yes_leaves_them_open(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = _make(container, name="Recipe box")
        project = session.get_one(Project, recipes)
        container.document_service().bear_item(
            project,
            "decision",
            "Push the release",
            _run(session, project, environment),
            _PUSH,
        )
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions",
            json={"kind": "autopilot_on", "answer_confirmations": False},
        )

        assert response.status_code == 201
        body = response.get_json()
        assert (body["autopilot"], body["autopilot_may_take"]) == (True, 1)

    @pytest.mark.parametrize("kind", ["finished", "autopilot_off", "paused"])
    def test_the_yes_with_another_kind_is_refused(
        self, client: FlaskClient, container: ServiceContainer, kind: str
    ) -> None:
        recipes = _make(container, name="Recipe box", autopilot=True)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions",
            json={"kind": kind, "answer_confirmations": True},
        )

        assert response.status_code == 400

    def test_a_pause_and_a_resume_answer_the_head_with_its_status(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = _make(container, name="Recipe box", autopilot=True)
        _sign_in(client)

        paused = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "paused"}
        )
        again = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "paused"}
        )
        resumed = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "resumed"}
        )

        assert (paused.status_code, again.status_code, resumed.status_code) == (
            201,
            409,
            201,
        )
        assert [
            (body["status"], body["autopilot"])
            for body in (paused.get_json(), resumed.get_json())
        ] == [("paused", True), ("idle", True)]
        assert again.get_json()["error"] == (
            "Cannot pause Recipe box because it is paused already"
        )
        assert [
            transition.kind_code
            for transition in session.scalars(
                select(ProjectTransition)
                .where(ProjectTransition.project_id == recipes)
                .order_by(ProjectTransition.at, ProjectTransition.id)
            )
        ][-2:] == [TransitionKind.PAUSED, TransitionKind.RESUMED]

    def test_archive_and_bring_back_move_the_folder_out_of_the_stores_tree_and_back(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
    ) -> None:
        recipes = _make(container, name="Recipe box")
        fake_sidecar.connect()
        fake_sidecar.drain()
        synced = set(fake_sidecar.tree)
        _sign_in(client)

        archived = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "archived"}
        )
        fake_sidecar.drain()

        assert archived.status_code == 201
        assert set(fake_sidecar.tree) == {"reference.json"} != synced

        brought_back = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "brought_back"}
        )
        fake_sidecar.drain()

        assert brought_back.status_code == 201
        tree = container.tree_service()
        assert fake_sidecar.tree == {
            entry.path: tree.read(entry.path).content for entry in tree.manifest()
        }
        assert set(fake_sidecar.tree) == synced

    @pytest.mark.usefixtures("starts")
    def test_create_project_opens_the_draft_and_moves_its_folder(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        person: User,
    ) -> None:
        fake_sidecar.connect()
        _sign_in(client)
        draft = container.project_service().create(ADA)
        _definition_chat(session, draft, person, "Find us a camp site.")
        container.document_service().publish(
            session.scalars(
                select(Document).where(
                    Document.project_id == draft.id,
                    Document.role_code == DocumentRole.DRAFT,
                )
            ).one(),
            CAMP_DRAFT,
        )
        fake_sidecar.drain()

        response = client.post(
            f"{PROJECTS}/{draft.id}/transitions", json={"kind": "opened"}
        )
        fake_sidecar.drain()

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert (
            body["name"],
            body["address"],
            body["state"],
            body["create_refusal"],
        ) == ("Camp site", "camp-site", "open", "it is no draft")
        assert client.get(
            f"{PROJECTS}/lookup", query_string={"address": f"draft-{draft.number}"}
        ).get_json() == {"id": str(draft.id), "address": "camp-site"}
        assert sorted(fake_sidecar.tree) == [
            "camp-site/attachments/1/project.md",
            "camp-site/chat.md",
            "camp-site/handbook.md",
            "camp-site/items/1-ada-example-started-this-project.md",
            "camp-site/journal.md",
            "camp-site/plan.json",
            "camp-site/project.md",
            "camp-site/timeline.json",
            "reference.json",
        ]
        tree = container.tree_service()
        assert fake_sidecar.tree == {
            entry.path: tree.read(entry.path).content for entry in tree.manifest()
        }
        (opening, setup) = client.get(f"{PROJECTS}/{draft.id}/timeline").get_json()[
            "items"
        ]
        assert (opening["kind"], opening["words"]) == (
            "opening",
            "Find us a camp site.",
        )
        assert (setup["kind"], setup["title"]) == ("work", SETUP_TITLE)
        assert (
            setup["work"]["state"],
            setup["work"]["pilots_own"],
            setup["work"]["environment"],
        ) == ("starting", True, None)

    def test_create_project_is_refused_with_its_reason(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        draft = container.project_service().create(ADA).id
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{draft}/transitions", json={"kind": "opened"}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot create the untitled project because nothing is drafted"
        )
        assert client.get(f"{PROJECTS}/{draft}").get_json()["state"] == "draft"

    @pytest.mark.parametrize(
        "body",
        [{"kind": "pausing"}, {"kind": None}, {}],
    )
    def test_a_kind_no_person_makes_is_refused(
        self, client: FlaskClient, container: ServiceContainer, body: dict[str, Any]
    ) -> None:
        recipes = _make(container, name="Recipe box", state="draft")
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{recipes}/transitions", json=body)

        assert response.status_code == 400

    def test_a_kind_the_standing_does_not_allow_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box", archived=True)
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "finished"}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot finish Recipe box because it is archived, and an archived "
            "project takes Bring back alone"
        )

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, subject="subject-newcomer")

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "autopilot_on"}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot turn auto pilot on for Recipe box because you have not chosen "
            "your handle yet"
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.post(
            f"{PROJECTS}/{unknown}/transitions", json={"kind": "finished"}
        )

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, roles=())

        response = client.post(
            f"{PROJECTS}/{recipes}/transitions", json={"kind": "finished"}
        )

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(
            f"{PROJECTS}/{uuid.uuid4()}/transitions", json={"kind": "finished"}
        )

        assert response.status_code == 401


def _open_memberships(session: Session, project_id: uuid.UUID, person: User) -> int:
    return len(
        session.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        ).all()
    )


@pytest.mark.usefixtures("person")
class TestCreateProject:
    def test_the_first_message_makes_the_draft_answers_its_head_and_starts_its_chat(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        starts: None,
    ) -> None:
        fake_sidecar.connect()
        fake_sidecar.drain()
        _sign_in(client)

        response = client.post(PROJECTS, json={"words": "Plan the summer trip."})
        fake_sidecar.drain()

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        draft = session.get_one(Project, uuid.UUID(body["id"]))
        assert body == {
            "id": body["id"],
            "address": f"draft-{draft.number}",
            "name": None,
            "ticket": None,
            "repo": None,
            "state": "draft",
            "archived": False,
            "autopilot": False,
            "unattended": False,
            "finished_with": None,
            "status": None,
            "member": True,
            "members": [
                {
                    "handle": "ada",
                    "name": "Ada Example",
                    "initials": "AE",
                    "avatar_slot": 1,
                }
            ],
            "progress": {"done": 0, "total": 0, "in_progress": []},
            "tasks": [],
            "notes": [],
            "running_work": [],
            "estimate": None,
            "open_items": 0,
            "autopilot_may_take": 0,
            "create_refusal": "Pilot is writing",
            "url": f"{BASE_URL}/projects/draft-{draft.number}",
        }
        (chat,) = session.scalars(select(Chat)).all()
        assert (chat.project_id, chat.kind_code) == (draft.id, ChatKind.DEFINITION)
        turn = session.scalars(select(Turn)).one()
        assert (turn.session_id, turn.words) == (chat.id, "Plan the summer trip.")
        assert turn.message.endswith("\n\nThe message:\nPlan the summer trip.")
        assert session.get_one(models.Session, chat.id).state_code is (
            SessionState.STARTING
        )
        assert fake_sidecar.tree[f"draft-{draft.number}/project.md"] == b""
        tree = container.tree_service()
        assert fake_sidecar.tree == {
            entry.path: tree.read(entry.path).content for entry in tree.manifest()
        }
        listed = client.get(PROJECTS).get_json()["projects"]
        assert [
            (tab["id"], tab["name"], tab["state"], tab["member"]) for tab in listed
        ] == [(body["id"], None, "draft", True)]

    @pytest.mark.parametrize("payload", [{"words": "  \n"}, {"words": ""}, {}])
    def test_a_message_without_words_is_400_and_makes_no_draft(
        self,
        client: FlaskClient,
        session: Session,
        starts: None,
        payload: dict[str, str],
    ) -> None:
        _sign_in(client)

        response = client.post(PROJECTS, json=payload)

        assert response.status_code == 400
        assert session.scalars(select(Project)).all() == []

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, session: Session, starts: None
    ) -> None:
        _sign_in(client, subject="subject-newcomer")

        response = client.post(PROJECTS, json={"words": "Hi"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot start a new project because you have not chosen your handle yet"
        )
        assert session.scalars(select(Project)).all() == []

    def test_a_message_while_pilot_updates_its_store_is_a_conflict_and_leaves_no_draft(
        self, client: FlaskClient, session: Session, starts: None
    ) -> None:
        _sign_in(client)
        hold(session)

        response = client.post(PROJECTS, json={"words": "Hi"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message to Pilot in the untitled project because Pilot"
            " is updating"
        )
        assert session.scalars(select(Project)).all() == []
        assert session.scalars(select(Chat)).all() == []

    def test_a_message_with_no_controller_configured_is_a_conflict_and_leaves_no_draft(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        supervise: Supervise,
    ) -> None:
        container.session_start_service.override(
            providers.Object(
                configured_starts(container, supervise, controller_configured=False)
            )
        )
        try:
            _sign_in(client)

            response = client.post(PROJECTS, json={"words": "Hi"})
        finally:
            container.session_start_service.reset_last_overriding()

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message to Pilot in the untitled project because no"
            " controller is configured"
        )
        assert session.scalars(select(Project)).all() == []
        assert session.scalars(select(ProjectMember)).all() == []
        assert session.scalars(select(Document)).all() == []
        assert session.scalars(select(Chat)).all() == []

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, roles=())

        response = client.post(PROJECTS, json={"words": "Hi"})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(PROJECTS, json={"words": "Hi"})

        assert response.status_code == 401


BRIEF = "Sort the inbox.\n\nStart with the oldest card."

CALLER = "example-recipebox-1a2b3c"
"""The id of the environment a call comes from, which Pilot has no row of."""


def _call(
    client: FlaskClient, payload: dict[str, Any], environment: str | None = CALLER
) -> Any:
    """A call's create as Pilot's MCP process makes it: the plus's route, with
    the calling environment's id in its header where the caller sent one."""
    headers = {} if environment is None else {CALLER_ENVIRONMENT_HEADER: environment}
    return client.post(PROJECTS, json=payload, headers=headers)


def _members(session: Session, project_id: uuid.UUID) -> list[str]:
    return list(
        session.scalars(
            select(User.handle)
            .join(ProjectMember, ProjectMember.user_id == User.id)
            .where(ProjectMember.project_id == project_id)
            .order_by(ProjectMember.id)
        )
    )


def _started(session: Session) -> str:
    """Who started the one draft there is, as its definition chat's brief
    says it: the sentence after the draft's own."""
    message = session.scalars(select(Turn.message)).one()
    (line,) = [line for line in message.splitlines() if line.startswith("The draft: ")]
    return line.removeprefix("The draft: project.md, empty. ")


@pytest.mark.usefixtures("person", "starts", "store")
class TestCreateProjectByCall:
    """`POST /api/projects` as a service user: a call's draft (F150.9, F150.13;
    DB 339; V18 to V20). The successor of the refusal `test_service_user.py`
    pinned for this route until slice 045's P5."""

    @pytest.fixture(autouse=True)
    def _as_the_service_user(self, client: FlaskClient, service_user: User) -> None:
        _sign_in(client, subject=service_user.subject)

    def test_the_call_makes_the_service_users_draft_and_starts_its_chat_with_the_brief(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        service_user: User,
    ) -> None:
        fake_sidecar.connect()
        fake_sidecar.drain()

        response = _call(
            client, {"words": BRIEF, "title": "Sort the inbox", "for": "ada"}
        )
        fake_sidecar.drain()

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        draft = session.get_one(Project, uuid.UUID(body["id"]))
        assert body == {
            "id": body["id"],
            "address": f"draft-{draft.number}",
            "name": "Sort the inbox",
            "ticket": None,
            "repo": None,
            "state": "draft",
            "archived": False,
            "autopilot": False,
            "unattended": False,
            "finished_with": None,
            "status": None,
            "member": False,
            "members": [
                {
                    "handle": "ada",
                    "name": "Ada Example",
                    "initials": "AE",
                    "avatar_slot": 1,
                }
            ],
            "progress": {"done": 0, "total": 0, "in_progress": []},
            "tasks": [],
            "notes": [],
            "running_work": [],
            "estimate": None,
            "open_items": 0,
            "autopilot_may_take": 0,
            "create_refusal": "Pilot is writing",
            "url": f"{BASE_URL}/projects/draft-{draft.number}",
        }
        assert draft.created_by_user_id == service_user.id
        assert session.scalars(select(ProjectTransition)).all() == []
        (chat,) = session.scalars(select(Chat)).all()
        assert (chat.project_id, chat.kind_code) == (draft.id, ChatKind.DEFINITION)
        turn = session.scalars(select(Turn)).one()
        assert (turn.session_id, turn.seq, turn.author_user_id, turn.words) == (
            chat.id,
            1,
            service_user.id,
            BRIEF,
        )
        assert turn.message == (
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Sort the inbox" ·'
            f" /work/Projects/draft-{draft.number} · {utc_time(turn.started_at)}\n"
            "The project's link:"
            f" http://localhost:3500/projects/draft-{draft.number}/\n\n"
            f"The draft: project.md. Started by a call from {CALLER}, for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}"
        )
        assert session.get_one(models.Session, chat.id).state_code is (
            SessionState.STARTING
        )
        assert fake_sidecar.tree[f"draft-{draft.number}/project.md"] == (
            b"---\ntitle: Sort the inbox\n---\n"
        )
        tree = container.tree_service()
        assert fake_sidecar.tree == {
            entry.path: tree.read(entry.path).content for entry in tree.manifest()
        }

    def test_a_member_reads_the_calls_draft_and_its_chat_the_service_user_its_author(
        self, client: FlaskClient
    ) -> None:
        draft = _call(client, {"words": BRIEF, "for": "ada"}).get_json()["id"]
        _sign_in(client)

        head = client.get(f"{PROJECTS}/{draft}")
        timeline = client.get(f"{PROJECTS}/{draft}/timeline")
        chats = client.get(f"{PROJECTS}/{draft}/chats")

        assert (head.status_code, timeline.status_code, chats.status_code) == (
            200,
            200,
            200,
        )
        assert head.get_json()["member"] is True
        (chat,) = chats.get_json()["chats"]
        assert chat["kind"] == "definition"

    def test_a_members_message_after_its_chats_start_failed_is_briefed_with_the_call(
        self, client: FlaskClient, session: Session
    ) -> None:
        """P-286: no Turn of the draft reached Pilot, so the chat the
        member's message starts again is briefed with the call, its
        environment and `for`, and its brief before their words."""
        draft = _call(client, {"words": BRIEF, "for": "ada"}).get_json()["id"]
        run = session.scalars(select(models.Session)).one()
        run.state_code, run.error = SessionState.FAILED, "the create was refused"
        session.flush()
        _sign_in(client)

        response = client.post(
            f"{PROJECTS}/{draft}/chat/messages", json={"words": "Go on."}
        )

        assert response.status_code == 201, response.get_json()
        assert response.get_json()["seq"] == 2
        turn = session.scalars(select(Turn).where(Turn.seq == 2)).one()
        assert turn.words == "Go on."
        assert turn.message.endswith(
            f"The draft: project.md, empty. Started by a call from {CALLER},"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    @pytest.mark.parametrize(
        ("switches", "kinds"),
        [
            ({"autopilot": True}, [TransitionKind.AUTOPILOT_ON]),
            ({"unattended": True}, [TransitionKind.UNATTENDED_ON]),
            (
                {"autopilot": True, "unattended": True},
                [TransitionKind.AUTOPILOT_ON, TransitionKind.UNATTENDED_ON],
            ),
            ({"autopilot": False, "unattended": False}, []),
        ],
        ids=["autopilot", "unattended", "both", "both-off"],
    )
    def test_its_switches_are_written_at_its_birth_by_the_service_user(
        self,
        client: FlaskClient,
        session: Session,
        service_user: User,
        switches: dict[str, bool],
        kinds: list[TransitionKind],
    ) -> None:
        """F4, F151, F150.9; DB 340: a call's `autopilot` is today's
        `autopilot_on` and its `unattended` an `unattended_on`, each at the
        draft's `created_at` by the service user."""
        response = _call(client, {"words": BRIEF, "for": "ada"} | switches)

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        draft = session.get_one(Project, uuid.UUID(body["id"]))
        assert (body["state"], body["autopilot"], body["unattended"]) == (
            "draft",
            TransitionKind.AUTOPILOT_ON in kinds,
            TransitionKind.UNATTENDED_ON in kinds,
        )
        assert [
            (transition.kind_code, transition.at, transition.by_user_id)
            for transition in session.scalars(
                select(ProjectTransition).order_by(ProjectTransition.id)
            )
        ] == [(kind, draft.created_at, service_user.id) for kind in kinds]
        assert session.scalars(select(Turn.words)).one() == BRIEF

    def test_unattended_with_nobody_to_reach_is_a_conflict_and_writes_nothing(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
    ) -> None:
        """F151.6; DB 341: no `for`, and no person's switch on."""
        container.people_service().switch_join_calls(person, False)

        response = _call(
            client, {"words": BRIEF, "autopilot": True, "unattended": True}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot start an unattended project because it has nobody to reach:"
            " name a person for it, or start it attended"
        )
        assert session.scalars(select(Project)).all() == []
        assert session.scalars(select(ProjectTransition)).all() == []
        assert session.scalars(select(Chat)).all() == []
        assert session.scalars(select(Turn)).all() == []

    @pytest.mark.parametrize(
        ("join_calls", "payload", "members"),
        [
            (False, {"for": "ada", "unattended": True}, ["ada"]),
            (True, {"unattended": True}, ["ada"]),
            (False, {}, []),
        ],
        ids=["for", "switch-on", "attended"],
    )
    def test_a_call_with_someone_to_reach_or_attended_starts_its_draft(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
        join_calls: bool,
        payload: dict[str, Any],
        members: list[str],
    ) -> None:
        container.people_service().switch_join_calls(person, join_calls)

        response = _call(client, {"words": BRIEF} | payload)

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert [member["handle"] for member in body["members"]] == members
        assert body["unattended"] is payload.get("unattended", False)

    def test_its_members_are_the_person_for_names_and_everyone_whose_switch_is_on(
        self, client: FlaskClient, session: Session, container: ServiceContainer
    ) -> None:
        people = container.people_service()
        ben = container.test_data_service().person("ben", "Ben Example")
        people.switch_join_calls(ben, False)
        cy = container.test_data_service().person("cy", "Cy Example")
        people.switch_join_calls(cy, False)

        response = _call(client, {"words": BRIEF, "for": "cy"})

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert [member["handle"] for member in body["members"]] == ["ada", "cy"]
        assert _members(session, uuid.UUID(body["id"])) == ["ada", "cy"]

    def test_a_call_with_nobody_to_join_still_makes_its_draft(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        person: User,
    ) -> None:
        container.people_service().switch_join_calls(person, False)

        response = _call(client, {"words": BRIEF})

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert (body["name"], body["member"], body["members"]) == (None, False, [])
        assert _members(session, uuid.UUID(body["id"])) == []
        assert session.scalars(select(Turn.words)).one() == BRIEF

    def test_an_environment_neither_pilot_nor_the_controller_knows_is_named_by_its_id(
        self, client: FlaskClient, session: Session
    ) -> None:
        response = _call(client, {"words": BRIEF})

        assert response.status_code == 201, response.get_json()
        assert _started(session) == f"Started by a call from {CALLER}."

    def test_pilots_own_row_names_the_environment(
        self, client: FlaskClient, session: Session, environment: Environment
    ) -> None:
        response = _call(client, {"words": BRIEF, "for": "ada"}, STORE_ENVIRONMENT_ID)

        assert response.status_code == 201, response.get_json()
        assert _started(session) == "Started by a call from Example-1, for ada."

    def test_the_controllers_report_names_an_environment_pilot_has_no_row_of(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(CALLER, name="RecipeBox-2")
        container.caller_environment_service.override(
            providers.Factory(
                CallerEnvironmentService,
                db=container.db_session,
                controller_client=container.controller_client.provider,
                controller_configured=True,
            )
        )
        try:
            response = _call(client, {"words": BRIEF})
        finally:
            container.caller_environment_service.reset_last_overriding()

        assert response.status_code == 201, response.get_json()
        assert _started(session) == "Started by a call from RecipeBox-2."
        assert session.scalars(select(Environment.id)).all() == [STORE_ENVIRONMENT_ID]

    @pytest.mark.parametrize("environment", [None, ""])
    def test_a_call_that_names_no_environment_names_none_in_its_brief(
        self, client: FlaskClient, session: Session, environment: str | None
    ) -> None:
        response = _call(client, {"words": BRIEF, "for": "ada"}, environment)

        assert response.status_code == 201, response.get_json()
        assert _started(session) == "Started by a call, for ada."

    @pytest.mark.parametrize("handle", ["nobody", "fleet", "agent"])
    def test_a_for_that_names_no_person_is_not_found_and_makes_no_draft(
        self, client: FlaskClient, session: Session, handle: str
    ) -> None:
        response = _call(client, {"words": BRIEF, "for": handle})

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Person {handle} was not found"
        assert session.scalars(select(Project)).all() == []

    @pytest.mark.parametrize(
        "payload",
        [
            {"words": "  \n"},
            {},
            {"words": BRIEF, "title": "  "},
            {"words": BRIEF, "title": "Sort\nthe inbox"},
            {"words": BRIEF, "for": ""},
            {"words": BRIEF, "autopilot": "sometimes"},
            {"words": BRIEF, "unattended": None},
        ],
    )
    def test_a_call_without_a_brief_or_with_a_title_or_for_that_is_none_is_400(
        self, client: FlaskClient, session: Session, payload: dict[str, str]
    ) -> None:
        response = _call(client, payload)

        assert response.status_code == 400
        assert session.scalars(select(Project)).all() == []

    def test_a_call_while_pilot_updates_its_store_is_a_conflict_and_leaves_no_draft(
        self, client: FlaskClient, session: Session
    ) -> None:
        hold(session)

        response = _call(client, {"words": BRIEF, "title": "Sort the inbox"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message to Pilot in Sort the inbox because Pilot is updating"
        )
        assert session.scalars(select(Project)).all() == []
        assert session.scalars(select(Chat)).all() == []

    @pytest.mark.parametrize(
        "named",
        [
            {"title": "Sort the inbox"},
            {"for": "ada"},
            {"autopilot": True},
            {"unattended": True},
        ],
        ids=["title", "for", "autopilot", "unattended"],
    )
    def test_a_person_names_no_title_no_for_and_no_switch(
        self, client: FlaskClient, session: Session, named: dict[str, Any]
    ) -> None:
        """F151.1: nothing in the app sets either switch."""
        _sign_in(client)

        response = client.post(PROJECTS, json={"words": "Hi"} | named)

        assert response.status_code == 400
        assert response.get_json()["error"] == (
            "Cannot start a new project with a title, for a person, with auto"
            " pilot or unattended because a call alone names them"
        )
        assert session.scalars(select(Project)).all() == []
        assert session.scalars(select(ProjectTransition)).all() == []

    def test_a_persons_switches_off_are_as_none_named(
        self, client: FlaskClient, session: Session
    ) -> None:
        _sign_in(client)

        response = client.post(
            PROJECTS,
            json={"words": "Hi", "autopilot": False, "unattended": False},
        )

        assert response.status_code == 201, response.get_json()
        assert (
            response.get_json()["autopilot"],
            response.get_json()["unattended"],
        ) == (
            False,
            False,
        )
        assert session.scalars(select(ProjectTransition)).all() == []

    @pytest.mark.parametrize(
        "named", [{"title": "Sort the inbox"}, {"for": "ada"}], ids=["title", "for"]
    )
    def test_a_caller_with_no_row_naming_a_title_or_for_is_told_of_the_row(
        self, client: FlaskClient, session: Session, named: dict[str, str]
    ) -> None:
        _sign_in(client, subject="subject-newcomer")

        response = client.post(PROJECTS, json={"words": "Hi"} | named)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot start a new project because you have not chosen your handle yet"
        )
        assert session.scalars(select(Project)).all() == []

    def test_a_persons_create_reads_no_calling_environment(
        self, client: FlaskClient, session: Session
    ) -> None:
        _sign_in(client)

        response = _call(client, {"words": "Plan the summer trip."})

        assert response.status_code == 201, response.get_json()
        assert _started(session) == "The person who started it: ada (member)."


@pytest.mark.usefixtures("person")
class TestJoinProject:
    def test_joining_answers_the_head_with_the_caller_a_member(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        person: User,
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben"])
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 201
        body = response.get_json()
        assert body["member"] is True
        assert [member["handle"] for member in body["members"]] == ["ben", "ada"]
        assert _open_memberships(session, recipes, person) == 1

    def test_a_member_joining_again_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot join Recipe box because you are a member already"
        )

    def test_an_archived_project_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben"], archived=True)
        _sign_in(client)

        assert client.post(f"{PROJECTS}/{recipes}/membership").status_code == 409

    def test_an_adopted_project_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer, service_user: User
    ) -> None:
        """DB 584: it has no member."""
        adopted = _adopted(container)
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{adopted}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot join The first menus because it is adopted, and an adopted"
            " project stays as it was born"
        )

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, subject="subject-newcomer")

        response = client.post(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot join Recipe box because you have not chosen your handle yet"
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.post(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, roles=())

        assert client.post(f"{PROJECTS}/{recipes}/membership").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 401


@pytest.mark.usefixtures("person")
class TestLeaveProject:
    def test_leaving_answers_the_head_with_the_caller_no_member(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        person: User,
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben", "ada"])
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 200
        body = response.get_json()
        assert body["member"] is False
        assert [member["handle"] for member in body["members"]] == ["ben"]
        assert _open_memberships(session, recipes, person) == 0

    def test_a_person_who_is_no_member_leaving_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.test_data_service().person("ben", "Ben Example")
        recipes = _make(container, name="Recipe box", members=["ben"])
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot leave Recipe box because you are no member"
        )

    def test_an_archived_project_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box", archived=True)
        _sign_in(client)

        assert client.delete(f"{PROJECTS}/{recipes}/membership").status_code == 409

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, subject="subject-newcomer")

        response = client.delete(f"{PROJECTS}/{recipes}/membership")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot leave Recipe box because you have not chosen your handle yet"
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.delete(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 404

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client, roles=())

        assert client.delete(f"{PROJECTS}/{recipes}/membership").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.delete(f"{PROJECTS}/{uuid.uuid4()}/membership")

        assert response.status_code == 401
