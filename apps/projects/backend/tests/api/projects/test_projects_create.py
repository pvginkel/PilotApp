"""/api/projects/ui/projects: a draft made with its first message (F46.1, F47.1), or by
a call with its brief (F150.9)."""

import uuid
from typing import Any

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.engine.views import utc_time
from app.models import (
    Chat,
    Document,
    Environment,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
)
from app.models.reference import ChatKind, SessionState, TransitionKind
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CallerEnvironmentService,
)
from app.services.container import ServiceContainer
from tests.api.projects.support import (
    BASE_URL,
    EXTERNAL_PROJECTS,
    PROJECTS,
    _sign_in,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, FakeSidecar
from tests.support.people import put_person
from tests.support.starts import configured_starts
from tests.support.store_updates import hold
from tests.support.supervisor import Supervise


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
            "creator": {
                "handle": "ada",
                "name": "Ada Example",
                "initials": "AE",
                "avatar_slot": 1,
            },
            "progress": {"done": 0, "total": 0, "in_progress": []},
            "tasks": [],
            "notes": [],
            "running_work": [],
            "stopped_work": [],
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
    """A call's create as Pilot's MCP process makes it: the plus's route at
    another program's address, with the calling environment's id in its header where the caller sent one."""
    headers = {} if environment is None else {CALLER_ENVIRONMENT_HEADER: environment}
    return client.post(EXTERNAL_PROJECTS, json=payload, headers=headers)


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
    """`POST /api/projects/projects` as a service user: a call's draft (F150.9,
    F150.13; DB 339; V18 to V20). The successor of the refusal `test_service_user.py`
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
            "creator": None,
            "progress": {"done": 0, "total": 0, "in_progress": []},
            "tasks": [],
            "notes": [],
            "running_work": [],
            "stopped_work": [],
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
        assert (head.get_json()["member"], head.get_json()["creator"]) == (True, None)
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
        ben = put_person(container, "ben", "Ben Example")
        people.switch_join_calls(ben, False)
        cy = put_person(container, "cy", "Cy Example")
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
                controller_environments=container.controller_environments.provider,
                controller_configured=True,
                environment_copies=container.environment_copies,
                first_reported=container.environment_service.provided.first_reported,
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
