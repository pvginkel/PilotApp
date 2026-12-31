"""/api/projects/testing: a work item placed by repository, started in an environment of
Pilot's own the stage's own controller creates, or by name in an environment of that
controller's (TEST-6)."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import Document, Environment, Item, Project, ResearchAssignment, Work
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_controller_records import CLIENT_NAME
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.testing_record.support import (
    TASKS,
    WORK,
    WORK_REPO,
    _make,
    _starts,
    _timeline_item,
    _within,
    _work_path,
)
from tests.support.environments import environment_rows
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

CUT_OVER = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-20T09:00:00Z
```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


NAMED = "example-other-1a2b3c"


WORK_BY_NAME = {
    "environment": NAMED,
    "title": "Building the camp",
    "brief": "Build the camp.",
    "cwd": "/work/Other",
}


@pytest.mark.usefixtures("person")
class TestCreateWork:
    @pytest.fixture(autouse=True)
    def _no_callbacks(self) -> Iterator[None]:
        clear_after_commit_callbacks()
        yield
        clear_after_commit_callbacks()

    @pytest.fixture
    def served(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> Iterator[None]:
        """The route on the fake, which has no environment: the start creates
        its own."""
        container.session_start_service.override(
            providers.Object(_starts(container, supervise, controller_configured=True))
        )
        try:
            yield
        finally:
            container.session_start_service.reset_last_overriding()

    @staticmethod
    def _work_items(session: Session) -> list[Item]:
        return list(session.scalars(select(Item).where(Item.kind_code == "work")))

    def test_it_places_a_work_item_by_repository_and_starts_it(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
    ) -> None:
        project_id = _make(client, name="Camp", tasks=TASKS)

        response = client.post(_work_path(project_id), json={**WORK, "step": "build"})

        assert response.status_code == 201, response.get_json()
        work_id = response.get_json()["id"]
        item = _timeline_item(client, project_id, work_id)
        assert _within(
            item,
            {
                "kind": "work",
                "form": "work",
                "title": "Building the camp",
                "step": {"id": "build", "title": "Build the camp"},
                "done": None,
            },
        ), item
        run = session.get_one(models.Session, uuid.UUID(work_id))
        # Its environment is the start's to provide, once the request commits.
        assert (run.state_code, run.environment_id, run.kind_code, run.cwd) == (
            SessionState.STARTING,
            None,
            "work",
            "/work/Camp",
        )
        work = session.get_one(Work, run.id)
        assert (work.repo, work.autopilot) == (WORK_REPO, False)
        assert item["work"]["environment"] is None
        assert fake_controller.calls == []

    def test_its_start_creates_an_environment_of_the_repository(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
    ) -> None:
        project_id = _make(client, name="Camp")
        response = client.post(_work_path(project_id), json=WORK)
        assert response.status_code == 201, response.get_json()
        work_id = uuid.UUID(response.get_json()["id"])
        clear_after_commit_callbacks()

        container.session_start_service().run(work_id, LoopHandle(f"start:{work_id}"))

        run = session.get_one(models.Session, work_id, populate_existing=True)
        assert run.state_code == SessionState.RUNNING
        assert run.environment_id is not None
        created = fake_controller.environment(run.environment_id)
        slug = session.get_one(Project, uuid.UUID(project_id)).slug
        assert (created.repo, created.managed_by, created.name) == (
            WORK_REPO,
            CLIENT_NAME,
            slug,
        )
        work = _timeline_item(client, project_id, str(work_id))["work"]
        assert work["environment"] == {"id": run.environment_id, "name": slug}

    def test_it_places_a_work_item_in_an_environment_by_name_and_its_start_runs_there(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
    ) -> None:
        # F86.9: nothing made, taken, named or reset; the stopped one started.
        fake_controller.add_environment(NAMED, name="Other-1", repo="example/Other")
        project_id = _make(client, name="Camp")

        response = client.post(_work_path(project_id), json=WORK_BY_NAME)

        assert response.status_code == 201, response.get_json()
        work_id = uuid.UUID(response.get_json()["id"])
        run = session.get_one(models.Session, work_id)
        assert (run.state_code, run.environment_id, run.kind_code, run.cwd) == (
            SessionState.STARTING,
            NAMED,
            "work",
            "/work/Other",
        )
        assert session.get_one(Work, work_id).repo is None
        assert fake_controller.calls == [f"GET /environments/{NAMED}"]
        clear_after_commit_callbacks()

        container.session_start_service().run(work_id, LoopHandle(f"start:{work_id}"))

        run = session.get_one(models.Session, work_id, populate_existing=True)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, NAMED)
        named = fake_controller.environment(NAMED)
        assert (named.name, named.resets, named.status) == ("Other-1", 0, "running")
        assert "POST /environments" not in fake_controller.calls
        assert [
            call
            for call in fake_controller.calls
            if call.endswith(("/rename", "/stop", "/reset", "/start"))
        ] == [f"POST /environments/{NAMED}/start"]
        work = _timeline_item(client, project_id, str(work_id))["work"]
        assert work["environment"] == {"id": NAMED, "name": "Other-1"}

    @pytest.mark.parametrize(
        "body",
        [
            {**WORK, "environment": "example-other-1a2b3c"},
            {"title": "Building the camp", "brief": "Build it.", "cwd": "/work/Camp"},
            {**WORK, "repo": None, "environment": ""},
        ],
        ids=["two-placements", "no-placement", "an-empty-environment"],
    )
    def test_a_body_that_names_not_exactly_one_placement_is_invalid(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
        body: dict[str, Any],
    ) -> None:
        project_id = _make(client)

        response = client.post(_work_path(project_id), json=body)

        assert response.status_code == 400
        assert self._work_items(session) == []
        assert fake_controller.calls == []

    def test_an_environment_the_controller_does_not_have_is_404(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
    ) -> None:
        project_id = _make(client)

        response = client.post(_work_path(project_id), json=WORK_BY_NAME)

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Environment {NAMED} was not found"
        assert self._work_items(session) == []
        assert session.get(Environment, NAMED) is None

    @pytest.mark.usefixtures("store")
    def test_the_stores_environment_is_409(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.add_environment(STORE_ENVIRONMENT_ID, name="PilotProjects")
        project_id = _make(client)

        response = client.post(
            _work_path(project_id),
            json={**WORK_BY_NAME, "environment": STORE_ENVIRONMENT_ID},
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because it is the"
            " store's environment, where no work item runs"
        )
        assert self._work_items(session) == []

    def test_a_controller_that_does_not_answer_the_read_of_the_environment_is_502(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
    ) -> None:
        project_id = _make(client)
        fake_controller.close()

        response = client.post(_work_path(project_id), json=WORK_BY_NAME)

        assert response.status_code == 502
        assert self._work_items(session) == []

    def test_with_the_controller_unreachable_it_places_the_work_item_held(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        controller_outage: ControllerOutage,
        fake_controller: ServedFakeController,
    ) -> None:
        project_id = _make(client)
        controller_outage.call_unanswered()

        response = client.post(_work_path(project_id), json=WORK)

        assert response.status_code == 201, response.get_json()
        work_id = response.get_json()["id"]
        run = session.get_one(models.Session, uuid.UUID(work_id))
        assert (run.state_code, run.environment_id) == (SessionState.HELD, None)
        work = _timeline_item(client, project_id, work_id)["work"]
        assert (work["state"], work["held_reason"], work["environment"]) == (
            "held",
            "controller_unreachable",
            None,
        )
        assert fake_controller.calls == []

    def test_in_a_paused_project_it_places_the_work_item_held(
        self, client: FlaskClient, served: None, session: Session
    ) -> None:
        project_id = _make(client)
        session.get_one(Project, uuid.UUID(project_id)).paused = True
        session.flush()

        response = client.post(_work_path(project_id), json=WORK)

        assert response.status_code == 201, response.get_json()
        work = _timeline_item(client, project_id, response.get_json()["id"])["work"]
        assert (work["state"], work["held_reason"]) == ("held", "paused")

    def test_with_no_slot_free_it_places_the_work_item_held(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        fake_controller: ServedFakeController,
    ) -> None:
        project_id = _make(client)
        session.add_all(
            models.Session(
                project_id=uuid.UUID(project_id),
                kind_code="work",
                cwd="/work/Example",
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.RUNNING,
            )
            for _ in range(3)
        )
        session.flush()

        response = client.post(_work_path(project_id), json=WORK)

        assert response.status_code == 201, response.get_json()
        work = _timeline_item(client, project_id, response.get_json()["id"])["work"]
        assert (work["state"], work["held_reason"], work["held_running"]) == (
            "held",
            "slot",
            3,
        )
        assert fake_controller.calls == []

    def test_without_a_step_it_works_on_none(
        self, client: FlaskClient, served: None, session: Session
    ) -> None:
        project_id = _make(client)

        response = client.post(_work_path(project_id), json=WORK)

        assert response.status_code == 201, response.get_json()
        (item,) = self._work_items(session)
        assert item.plan_task_id is None

    @pytest.mark.parametrize(
        "changes",
        [{"title": ""}, {"brief": ""}, {"cwd": ""}, {"repo": ""}],
        ids=["no-title", "no-brief", "no-cwd", "no-repository"],
    )
    def test_a_body_out_of_the_record_is_invalid(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        changes: dict[str, str],
    ) -> None:
        project_id = _make(client)

        response = client.post(_work_path(project_id), json={**WORK, **changes})

        assert response.status_code == 400
        assert self._work_items(session) == []

    @staticmethod
    def _cut_over(
        session: Session, container: ServiceContainer, project_id: str
    ) -> uuid.UUID:
        """A document a worker of the project registered, read at its run's
        end: an action Pilot claimed, and a decision."""
        project = session.get_one(Project, uuid.UUID(project_id))
        session.add_all(environment_rows("example-camp-1", "Camp-1"))
        worker = models.Session(
            project_id=project.id,
            environment_id="example-camp-1",
            kind_code="work",
            cwd="/work/Camp",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(worker)
        session.flush()
        documents = container.document_service()
        item = documents.register(project, worker, "/work/Camp/cut-over.md").item
        documents.publish_read(session.get_one(Document, item.id), CUT_OVER, worker.id)
        return item.id

    def test_it_names_the_claimed_actions_the_work_item_does(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        served: None,
        session: Session,
    ) -> None:
        project_id = _make(client)
        document_id = self._cut_over(session, container, project_id)

        response = client.post(
            _work_path(project_id), json={**WORK, "claims": [f"{document_id}/A1"]}
        )

        assert response.status_code == 201, response.get_json()
        blocks = [
            part["block"]
            for part in _timeline_item(client, project_id, str(document_id))["body"]
            if part["type"] == "block"
        ]
        assert [block["claim"] for block in blocks] == [
            {
                "work": {"id": response.get_json()["id"], "title": WORK["title"]},
                "undone": False,
            },
            None,
        ]

    @pytest.mark.parametrize(
        ("claim", "status"),
        [("D1", 409), ("A9", 404), ("A1 A2", 400)],
        ids=["no-action", "no-block", "no-block-id"],
    )
    def test_a_claim_the_record_refuses_places_nothing(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        served: None,
        session: Session,
        claim: str,
        status: int,
    ) -> None:
        project_id = _make(client)
        document_id = self._cut_over(session, container, project_id)

        response = client.post(
            _work_path(project_id),
            json={**WORK, "claims": [f"{document_id}/{claim}"]},
        )

        assert response.status_code == status
        assert self._work_items(session) == []

    def test_it_names_the_blocks_the_work_item_researches(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        served: None,
        session: Session,
    ) -> None:
        project_id = _make(client)
        document_id = self._cut_over(session, container, project_id)

        response = client.post(
            _work_path(project_id), json={**WORK, "researches": [f"{document_id}/D1"]}
        )

        assert response.status_code == 201, response.get_json()
        [research] = session.scalars(select(ResearchAssignment)).all()
        assert str(research.work_id) == response.get_json()["id"]
        assert session.get_one(models.Block, research.block_id).local_id == "D1"

    @pytest.mark.parametrize(
        ("research", "status"),
        [("A1", 409), ("D9", 404), ("D1 Q1", 400)],
        ids=["answered", "no-block", "no-block-id"],
    )
    def test_a_research_the_record_refuses_places_nothing(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        served: None,
        session: Session,
        research: str,
        status: int,
    ) -> None:
        project_id = _make(client)
        document_id = self._cut_over(session, container, project_id)

        response = client.post(
            _work_path(project_id),
            json={**WORK, "researches": [f"{document_id}/{research}"]},
        )

        assert response.status_code == status
        assert self._work_items(session) == []

    def test_an_unknown_project_is_not_found(
        self, client: FlaskClient, served: None, session: Session
    ) -> None:
        response = client.post(_work_path(uuid.uuid4()), json=WORK)

        assert response.status_code == 404
        assert session.scalars(select(models.Session)).all() == []

    def test_a_step_not_in_the_plan_is_not_found(
        self, client: FlaskClient, served: None, session: Session
    ) -> None:
        project_id = _make(client, tasks=TASKS)

        response = client.post(_work_path(project_id), json={**WORK, "step": "cook"})

        assert response.status_code == 404
        assert response.get_json()["error"] == (
            f"Plan task {project_id}/cook was not found"
        )
        assert self._work_items(session) == []
        assert session.scalars(select(models.Session)).all() == []

    def test_an_environment_id_is_no_placement(
        self, client: FlaskClient, served: None, session: Session
    ) -> None:
        project_id = _make(client)
        body = {key: value for key, value in WORK.items() if key != "repo"}

        response = client.post(
            _work_path(project_id), json={**body, "environment_id": "example-env-1"}
        )

        assert response.status_code == 400
        assert self._work_items(session) == []

    @pytest.mark.parametrize(
        ("standing", "refusal"),
        [({"state": "finished"}, "finished"), ({"archived": True}, "archived")],
    )
    def test_a_finished_or_archived_project_is_409(
        self,
        client: FlaskClient,
        served: None,
        session: Session,
        standing: dict[str, Any],
        refusal: str,
    ) -> None:
        project_id = _make(client, **standing)

        response = client.post(_work_path(project_id), json=WORK)

        assert response.status_code == 409
        assert f"its project is {refusal}" in response.get_json()["error"]
        assert self._work_items(session) == []

    def test_no_controller_configured_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        supervise: Supervise,
        session: Session,
    ) -> None:
        project_id = _make(client)
        container.session_start_service.override(
            providers.Object(_starts(container, supervise, controller_configured=False))
        )
        try:
            response = client.post(_work_path(project_id), json=WORK)
        finally:
            container.session_start_service.reset_last_overriding()

        assert response.status_code == 409
        assert self._work_items(session) == []
