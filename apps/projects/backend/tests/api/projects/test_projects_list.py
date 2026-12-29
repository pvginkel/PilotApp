"""/api/projects/ui/projects: the project list, the archived projects and a project's
head, as the signed-in person reads them (F1, F2, F3, D012)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import (
    Environment,
    Item,
    ProgressStep,
    Project,
    ProjectTransition,
    User,
)
from app.models.reference import (
    ProgressState,
    SessionState,
    TransitionKind,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from tests.api.projects.support import (
    BASE_URL,
    PROJECTS,
    _adopted,
    _make,
    _run,
    _running,
    _sign_in,
)
from tests.support.estimates import listed, timed
from tests.support.turns import turn_in_flight
from tests.support.unrouted_requests import UnroutedRequests


def _job(
    container: ServiceContainer,
    session: Session,
    project: Project,
    environment: Environment,
    state: SessionState,
) -> models.Session:
    """A job of Pilot's in `state`, with its work item."""
    run = _run(session, project, environment)
    run.kind_code, run.state_code = "job", state
    container.record_service().place_work(
        project, run, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
    )
    return run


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
                    "badge": {"count": 0, "urgent": False, "folded": 0},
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
                    "badge": {"count": 0, "urgent": False, "folded": 0},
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
                    "badge": {"count": 0, "urgent": False, "folded": 0},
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

        assert tab["badge"] == {"count": 2, "urgent": True, "folded": 0}

    def test_a_tabs_badge_has_how_many_of_its_items_are_folded(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        """F1.4, F12.3: the ring's, read again after each fold and unfold; a
        folded item the badge does not count is none of them."""
        camp = session.get_one(Project, _make(container, name="Camp"))
        run = _run(session, camp, environment)
        where, boots, news = (
            container.document_service().bear_item(
                camp, kind, title, run, f"---\ntitle: {title}\n---\n"
            )
            for kind, title in (
                ("question", "Where?"),
                ("question", "Boots?"),
                ("notice", "Opens in May"),
            )
        )
        _sign_in(client)

        def badge() -> dict[str, Any]:
            (tab,) = client.get(PROJECTS).get_json()["projects"]
            return tab["badge"]

        for item in (where, news):
            assert (
                client.post(f"/api/projects/ui/items/{item.id}/fold").status_code == 204
            )
        assert badge() == {"count": 2, "urgent": False, "folded": 1}

        assert client.post(f"/api/projects/ui/items/{boots.id}/fold").status_code == 204
        assert badge() == {"count": 2, "urgent": False, "folded": 2}

        assert (
            client.post(f"/api/projects/ui/items/{where.id}/unfold").status_code == 204
        )
        assert badge() == {"count": 2, "urgent": False, "folded": 1}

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
            "creator": {
                "handle": "ben",
                "name": "ben",
                "initials": "B",
                "avatar_slot": 2,
            },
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
            "stopped_work": [],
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
                "state": "running",
                "pilots_own": False,
                "in_progress": [],
                "steps_done": 0,
                "steps_total": 0,
                "eta": None,
            }
        ]
        assert body["stopped_work"] == []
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

    def test_the_stopped_and_failed_work_items_wait_in_a_list_of_their_own(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        """An entry of either list carries its session's state, whether it is
        one of Pilot's jobs and its run's steps done and in total."""
        camp = _make(container, name="Camp", environment_id=environment.id)
        project = session.get_one(Project, camp)
        tents = _running(container, session, camp, environment, "Pitching the tents")
        held = _job(container, session, project, environment, SessionState.HELD)
        fire = _running(container, session, camp, environment, "Laying the fire")
        fire.state_code = SessionState.STOPPED
        listed(session, fire.id, "code-writer", running=5, pending=2)
        session.add(
            ProgressStep(
                work_id=fire.id,
                code="done",
                label="A step done",
                position=4,
                state_code=ProgressState.DONE,
                started_at=datetime.now(UTC),
                ended_at=datetime.now(UTC),
            )
        )
        failed = _job(container, session, project, environment, SessionState.FAILED)
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp}").get_json()

        def entry(
            run: models.Session, title: str, state: str, **fields: Any
        ) -> dict[str, Any]:
            return {
                "id": str(run.id),
                "seq": session.get_one(Item, run.id).seq,
                "title": title,
                "environment": environment.name,
                "state": state,
                "pilots_own": False,
                "in_progress": [],
                "steps_done": 0,
                "steps_total": 0,
                "eta": None,
            } | fields

        assert body["running_work"] == [
            entry(tents, "Pitching the tents", "running"),
            entry(held, "Deciding what is next", "held", pilots_own=True),
        ]
        assert body["stopped_work"] == [
            entry(
                fire,
                "Laying the fire",
                "stopped",
                in_progress=["The step that runs"],
                steps_done=1,
                steps_total=4,
            ),
            entry(failed, "Deciding what is next", "failed", pilots_own=True),
        ]
        assert (body["status"], body["estimate"], body["open_items"]) == (
            "running",
            None,
            2,
        )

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

    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, unrouted_requests: UnroutedRequests
    ) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/recipe-box").status_code == 404
        unrouted_requests.expect_no_id("recipe-box")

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
