"""`pilot-store`'s routes (TD §4.5, F86): the REST calls Pilot's MCP server makes for the brain's items and attached files."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    ClaimAssignment,
    Environment,
    Item,
    Project,
    ResearchAssignment,
    Wait,
    Work,
)
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.session_record_service import read_records
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_service import SessionStartService
from tests.api.pilot_store.support import (
    ATTACHMENTS,
    CLAIM,
    ITEMS,
    _bearer,
    _brain,
    _decision,
    _error,
    _registered,
    _work,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import grants_file, put_grants

CUT_OVER = f"""```action id=A1
{CLAIM}```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


DUE = "2099-10-25T18:30:00Z"


CARD_WAIT = {
    "kind": "card_wait",
    "title": "SR-4 lands",
    "cards": ["SR-4"],
    "states": ["Done", "Won't fix"],
}


TIMED_WAIT = {"kind": "timed_wait", "title": "ESO refreshes", "due_at": DUE}


ELSEWHERE = "example-elsewhere"


DESIGN = "/work/Elsewhere/design"


WORK = {
    "kind": "work",
    "title": "Renaming the badge",
    "repo": "example/Example",
    "cwd": "/work/Example",
    "brief": "Rename the badge.",
}


WORK_BY_NAME = {
    "kind": "work",
    "title": "Renaming the badge",
    "environment": ELSEWHERE,
    "cwd": "/work/Elsewhere",
    "brief": "Rename the badge.",
}


class TestAddItem:
    def test_a_prose_item_is_201_with_its_path_and_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        response = client.post(
            ITEMS,
            json={"kind": "notice", "title": "The lake", "for": "ada"},
            headers={**_bearer(), "Tool-Use-Id": "toolu_01"},
        )

        assert response.status_code == 201
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": f"/work/Projects/draft-{project.number}/items/1-the-lake.md",
            "state": None,
            "held": None,
            "effect": "Added · Notice · The lake",
        }
        [record] = read_records(session, run.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01"

    def test_a_work_item_is_201_with_its_state_as_the_gate_left_it(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        project.paused = True
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK, headers=_bearer())

        assert response.status_code == 201
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": None,
            "state": "held",
            "held": "paused",
            "effect": "Added · Work · Renaming the badge",
        }

    def test_a_work_item_placed_in_an_environment_by_name_is_201(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK_BY_NAME, headers=_bearer())

        assert response.status_code == 201, response.get_json()
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": None,
            "state": "starting",
            "held": None,
            "effect": "Added · Work · Renaming the badge",
        }
        assert session.get_one(Work, item.id).repo is None
        assert session.get_one(models.Session, item.id).environment_id == ELSEWHERE

    def test_a_work_item_in_an_environment_the_controller_does_not_have_is_404(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK_BY_NAME, headers=_bearer())

        assert response.status_code == 404
        assert _error(response) == f"Environment {ELSEWHERE} was not found"
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        "body",
        [
            {**WORK, "environment": ELSEWHERE},
            {key: value for key, value in WORK.items() if key != "repo"},
        ],
        ids=["two-placements", "no-placement"],
    )
    def test_a_work_item_that_names_not_exactly_one_placement_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot add a work item because a work item names exactly one of"
            " `repo` and `environment`"
        )
        assert session.scalars(select(Item)).all() == []

    def test_a_work_item_placed_in_the_stores_environment_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(
            ITEMS,
            json={**WORK_BY_NAME, "environment": STORE_ENVIRONMENT_ID},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because it is the"
            " store's environment, where no work item runs"
        )
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        "body",
        [
            {"kind": "opening", "title": "Camp"},
            {"kind": "notice", "title": ""},
            {"kind": "notice", "title": "Camp", "attachments": ["camp.md"]},
            {"kind": "notice", "title": "Camp", "attachments": ["e:/a", "e:/a"]},
            {"kind": "work", "repo": "Example"},
            {**WORK_BY_NAME, "environment": "example elsewhere"},
            {**WORK_BY_NAME, "environment": "example/elsewhere"},
            {**WORK, "claims": ["A1"]},
            {**CARD_WAIT, "states": ["Done", ""]},
            {**TIMED_WAIT, "due_at": "2099-10-25T18:30:00"},
            {**TIMED_WAIT, "due_at": "tomorrow"},
            {**WORK, "researches": ["D1"]},
        ],
    )
    def test_a_body_that_is_not_an_item_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 400
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        ("body", "effect"),
        [
            (CARD_WAIT, "Added · Card wait · SR-4 lands"),
            (TIMED_WAIT, "Added · Timed wait · ESO refreshes"),
        ],
    )
    def test_a_wait_is_201_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
        effect: str,
    ) -> None:
        _brain(session, project, environment, "job")

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 201
        [item] = session.scalars(select(Item)).all()
        assert response.get_json() == {
            "id": str(item.id),
            "path": None,
            "state": None,
            "held": None,
            "effect": effect,
        }
        wait = session.get_one(Wait, item.id)
        assert (wait.cards, wait.states, wait.due_at) == (
            body.get("cards"),
            body.get("states"),
            None
            if "due_at" not in body
            else datetime(2099, 10, 25, 18, 30, tzinfo=UTC),
        )

    @pytest.mark.parametrize(
        ("body", "cause"),
        [
            (
                {"kind": "notice", "title": "Camp", "cards": ["MD-8"]},
                "a notice item takes no `cards`",
            ),
            ({**CARD_WAIT, "due_at": DUE}, "a card_wait item takes no `due_at`"),
            ({**CARD_WAIT, "cards": []}, "its `cards` list is empty"),
            (
                {**CARD_WAIT, "cards": ["SR-4", "SR-4"]},
                "its `cards` list names `SR-4` twice",
            ),
            (
                {**CARD_WAIT, "cards": ["md-8"]},
                "`md-8` is no ticket id, `[A-Z][A-Z0-9_]*-[1-9][0-9]*`",
            ),
            (
                {**TIMED_WAIT, "due_at": "2026-10-25T18:30:00Z"},
                "its due time, 2026-10-25T18:30:00+00:00, is not ahead",
            ),
        ],
    )
    def test_a_wait_refused_or_a_field_of_another_kind_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
        cause: str,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=body, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == f"Cannot add a {body['kind']} item because {cause}"
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(("claim", "status"), [("A1", 201), ("D1", 409)])
    def test_a_work_item_names_the_claimed_actions_it_does(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        claim: str,
        status: int,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        session.commit()

        response = client.post(
            ITEMS,
            json={**WORK, "claims": [f"{document.id}/{claim}"]},
            headers=_bearer(),
        )

        assert response.status_code == status
        named = session.scalars(select(ClaimAssignment)).all()
        if status == 201:
            [assignment] = named
            assert str(assignment.work_id) == response.get_json()["id"]
        else:
            assert _error(response).endswith("is a decision, not an action")
            assert named == []

    @pytest.mark.parametrize(("research", "status"), [("D1", 201), ("A1", 409)])
    def test_a_work_item_names_the_blocks_it_researches(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        research: str,
        status: int,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        session.commit()

        response = client.post(
            ITEMS,
            json={**WORK, "researches": [f"{document.id}/{research}"]},
            headers=_bearer(),
        )

        assert response.status_code == status
        named = session.scalars(select(ResearchAssignment)).all()
        if status == 201:
            [assignment] = named
            assert str(assignment.work_id) == response.get_json()["id"]
        else:
            assert _error(response).endswith(" is answered")
            assert named == []

    def test_a_text_with_a_fault_is_409_and_a_task_not_in_the_plan_404(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        # Committed, so that the first refusal's rollback keeps the session.
        session.commit()

        faulty = client.post(
            ITEMS, json={"kind": "notice", "markdown": "Prose.\n"}, headers=_bearer()
        )
        stray = client.post(ITEMS, json={**WORK, "step": "nowhere"}, headers=_bearer())

        assert faulty.status_code == 409
        assert _error(faulty).startswith(
            "Cannot add a notice item because its text holds faults: the item has no"
            " title"
        )
        assert stray.status_code == 404
        assert _error(stray) == f"Plan task {project.id}/nowhere was not found"

    def test_without_a_controller_a_work_item_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)

        response = client.post(ITEMS, json=WORK, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot place a work item because no controller is configured"
        )

    def test_a_work_item_whose_grants_text_is_not_read_is_502_and_one_not_held_409(
        self,
        client: FlaskClient,
        session: DbSession,
        started: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        # Committed, so that the first refusal's rollback keeps the session.
        session.commit()
        fake_controller.remove_file(STORE_ENVIRONMENT_ID, GRANTS_FILE)

        unread = client.post(ITEMS, json=WORK, headers=_bearer())
        put_grants(fake_controller, grants_file(off=None))
        not_held = client.post(ITEMS, json=WORK, headers=_bearer())

        assert unread.status_code == 502
        assert _error(unread).startswith(
            f"Cannot read {GRANTS_FILE} in environment {STORE_ENVIRONMENT_ID} because"
            " external service failed: the controller answered 404 not-found:"
        )
        assert not_held.status_code == 409
        assert _error(not_held) == (
            "Cannot add a work item because the section `## In a worker's brief` of"
            f" the store's {GRANTS_FILE} holds no text block under `Auto pilot off:`,"
            " the grants text the project's switch selects"
        )
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(("claim", "status"), [("A1", 201), ("D1", 409)])
    def test_a_work_item_that_replaces_another_closes_it_in_the_call_it_starts_in(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
        claim: str,
        status: int,
    ) -> None:
        """DB 650: the item replaced is closed for good by Pilot with the call's
        reason; a call refused after that close closes nothing."""
        _brain(session, project, environment, "job")
        replaced = _work(session, container, project)
        document = _registered(session, container, project, environment, CUT_OVER)
        # Committed, so that the refused call's rollback keeps them.
        session.commit()
        reason = "Replaced by the pitching that takes the groundsheet in"

        response = client.post(
            ITEMS,
            json={
                **WORK,
                "replaces": str(replaced.id),
                "reason": reason,
                "claims": [f"{document.id}/{claim}"],
            },
            headers=_bearer(),
        )

        assert response.status_code == status, response.get_json()
        item = session.get_one(Item, replaced.id, populate_existing=True)
        work = session.get_one(Work, replaced.id, populate_existing=True)
        session.refresh(replaced)
        if status == 201:
            assert response.get_json()["effect"] == "Added · Work · Renaming the badge"
            assert (item.done_cause_code, work.done_note) == ("cancelled", reason)
            assert replaced.state_code == SessionState.STOPPED
        else:
            assert _error(response).endswith("is a decision, not an action")
            assert (item.done_at, work.done_note) == (None, None)
            assert replaced.state_code == SessionState.HELD
            assert session.scalars(select(Work.id)).all() == [replaced.id]

    def test_one_that_replaces_another_takes_what_it_leaves_out_from_it(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """P-543: its `cwd`, its repository, its model and its effort."""
        _brain(session, project, environment)
        replaced = _work(session, container, project)
        replaced.cwd = "/work/Camp"
        replaced.model = "opus"
        replaced.reasoning_effort = "xhigh"
        session.get_one(Work, replaced.id).repo = "example/Camp"
        session.commit()

        response = client.post(
            ITEMS,
            json={
                "kind": "work",
                "title": "Renaming the badge",
                "brief": "Rename the badge.",
                "replaces": str(replaced.id),
                "reason": "Replaced",
            },
            headers=_bearer(),
        )

        assert response.status_code == 201, response.get_json()
        run = session.get_one(models.Session, uuid.UUID(response.get_json()["id"]))
        assert (
            session.get_one(Work, run.id).repo,
            run.environment_id,
            run.cwd,
            run.model,
            run.reasoning_effort,
        ) == ("example/Camp", None, "/work/Camp", "opus", "xhigh")

    def test_a_close_the_record_refuses_is_409_with_its_reason(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        started: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        replaced = _work(session, container, project)
        replaced.state_code = SessionState.ENDED
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(
            ITEMS,
            json={**WORK, "replaces": str(replaced.id), "reason": "Replaced"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot close Pitching the tent because its session has ended"
        )
        assert session.scalars(select(Item.id)).all() == [replaced.id]


class TestAttachFile:
    def test_the_material_is_201_with_its_ids_and_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        fake_controller.put_file(ELSEWHERE, f"{DESIGN}/README.md", b"# The design\n")
        run = _brain(session, project, environment)
        item = _decision(container, project, run)

        response = client.post(
            ATTACHMENTS,
            json={"source": f"{ELSEWHERE}:{DESIGN}", "to": str(item.id)},
            headers=_bearer(),
        )

        assert response.status_code == 201
        [attachment] = session.scalars(select(Attachment)).all()
        assert response.get_json() == {
            "ids": [str(attachment.id)],
            "effect": "Attached · The design",
        }
        assert attachment.source_environment_id == ELSEWHERE

    @pytest.mark.parametrize(
        "body",
        [
            {"source": "/work/Elsewhere/design"},
            {"source": "example-elsewhere:design"},
            {"source": f"{ELSEWHERE}:{DESIGN}", "to": "camp"},
        ],
    )
    def test_a_body_that_is_not_a_source_and_an_item_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        _brain(session, project, environment)

        assert client.post(ATTACHMENTS, json=body, headers=_bearer()).status_code == 400

    def test_without_to_is_409_and_an_unknown_environment_404(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)
        # Committed, so that the first refusal's rollback keeps the session.
        session.commit()

        untargeted = client.post(
            ATTACHMENTS, json={"source": f"{ELSEWHERE}:{DESIGN}"}, headers=_bearer()
        )
        unknown = client.post(
            ATTACHMENTS,
            json={"source": f"{ELSEWHERE}:{DESIGN}", "to": str(item.id)},
            headers=_bearer(),
        )

        assert untargeted.status_code == 409
        assert unknown.status_code == 404
        assert _error(unknown) == f"Environment {ELSEWHERE} was not found"
