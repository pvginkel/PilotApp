"""/api/projects/ui/projects: what a person changes of a project's standing, its
transitions (F4.1, F5, F6, F127, F128)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import (
    Block,
    Chat,
    Document,
    Environment,
    Item,
    Project,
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
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.job_service import SETUP_TITLE
from app.services.session_scope import STORE_REPO
from tests.api.projects.support import PROJECTS, _adopted, _make, _run, _sign_in
from tests.support.fake_sidecar import FakeSidecar

ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)


"""The person `_sign_in` signs in, as a service reads them."""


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
        assert body["creator"]["handle"] == "ada"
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
