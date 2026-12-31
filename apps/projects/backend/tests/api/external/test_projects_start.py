"""The start of a project by a service, which the record names as who started it."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.test import TestResponse

from app.database import scoped_session
from app.models import (
    Chat,
    Environment,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
)
from app.models.reference import ChatKind, TransitionKind, UserKind
from app.services.caller_environment_service import CALLER_ENVIRONMENT_HEADER
from tests.api.projects.support import BASE_URL
from tests.conftest_infrastructure import wait_for_the_sign_in_check
from tests.support.core import OwnCore, RunningCore
from tests.support.people import put_person
from tests.support.starts import configured_starts
from tests.support.store_updates import hold
from tests.support.supervisor import Supervise

START = "/api/projects/start"
OLD_START = "/api/projects/projects"

BRIEF = "Sort the inbox.\n\nStart with the oldest card."

CALLER = "example-recipebox-1a2b3c"
"""The id of the environment a call comes from, which Pilot has no row of."""

Start = Callable[..., TestResponse]


@pytest.fixture
def start(
    oidc_app: Flask,
    oidc_client: FlaskClient,
    core: RunningCore,
    supervise: Supervise,
    person: User,
    service_user: User,
    store: Environment,
) -> Start:
    """A service's call that starts a project, the start's loops never run."""
    oidc_app.container.session_start_service.override(
        providers.Object(configured_starts(oidc_app.container, supervise))
    )

    def call(
        body: dict[str, Any],
        *,
        service: str = "subject-fleet",
        environment: str | None = CALLER,
        address: str = START,
    ) -> TestResponse:
        headers = {"Authorization": f"Bearer {core.service_token(service)}"}
        if environment is not None:
            headers[CALLER_ENVIRONMENT_HEADER] = environment
        return oidc_client.post(address, json=body, headers=headers)

    return call


def _members(session: Session, project_id: uuid.UUID) -> list[str]:
    return list(
        session.scalars(
            select(User.handle)
            .join(ProjectMember, ProjectMember.user_id == User.id)
            .where(ProjectMember.project_id == project_id)
            .order_by(ProjectMember.id)
        )
    )


def _made(session: Session, answer: TestResponse) -> dict[str, Any]:
    """All that the record has of the project that a start answered with."""
    assert answer.status_code == 201, answer.get_json()
    project = session.get_one(Project, uuid.UUID(answer.get_json()["id"]))
    chat = session.scalars(select(Chat).where(Chat.project_id == project.id)).one()
    turn = session.scalars(select(Turn).where(Turn.session_id == chat.id)).one()
    transitions = session.scalars(
        select(ProjectTransition)
        .where(ProjectTransition.project_id == project.id)
        .order_by(ProjectTransition.id)
    )
    # What Pilot is told of the start, after when and in which folder.
    head, _, told = turn.message.partition("\n\n")
    assert head == "/create"
    return {
        "name": project.name,
        "state": project.state_code,
        "by": project.created_by_user_id,
        "members": _members(session, project.id),
        "chat": chat.kind_code,
        "author": turn.author_user_id,
        "words": turn.words,
        "told": told.partition("\n\n")[2],
        "transitions": [
            (each.kind_code, each.by_user_id, each.at == project.created_at)
            for each in transitions
        ],
    }


def _expect_nothing_made(session: Session) -> None:
    for row in (Project, ProjectMember, Chat, Turn):
        assert session.scalars(select(row)).all() == []


class TestStartProject:
    def test_the_record_has_the_service_and_the_brief_where_it_called_from(
        self, start: Start, session: Session, service_user: User
    ) -> None:
        answer = start({"brief": BRIEF, "title": " Sort the inbox ", "person": "ada"})

        (draft,) = session.scalars(select(Project)).all()
        assert answer.get_json() == {
            "id": str(draft.id),
            "link": f"{BASE_URL}/projects/draft-{draft.number}",
            "folder": f"draft-{draft.number}",
        }
        assert _made(session, answer) == {
            "name": "Sort the inbox",
            "state": "draft",
            "by": service_user.id,
            "members": ["ada"],
            "chat": ChatKind.DEFINITION,
            "author": service_user.id,
            "words": BRIEF,
            "told": (
                f"The draft: project.md. Started by a call from {CALLER}, for ada.\n"
                "Attachments so far: none.\n\n"
                "The message:\n"
                f"{BRIEF}"
            ),
            "transitions": [],
        }

    @pytest.mark.parametrize(
        "given",
        [
            {},
            {"title": "Sort the inbox", "person": "cy"},
            {"person": "cy", "autopilot": True, "unattended": True},
        ],
    )
    def test_what_is_made_is_what_the_old_route_makes(
        self, start: Start, oidc_app: Flask, session: Session, given: dict[str, Any]
    ) -> None:
        """Ben joins what is started on his behalf, and Cy what is for him alone."""
        people = oidc_app.container.people_service()
        put_person(oidc_app.container, "ben", "Ben Example")
        cy = put_person(oidc_app.container, "cy", "Cy Example")
        people.switch_join_calls(cy, False)
        session.commit()
        old = {("for" if name == "person" else name): on for name, on in given.items()}

        todays = start({"words": BRIEF, **old}, address=OLD_START)
        new = start({"brief": BRIEF, **given})

        made = _made(session, new)
        assert made == _made(session, todays)
        assert made["members"] == ["ada", "ben", "cy"][: 3 if "person" in given else 2]
        assert [kind for kind, _, _ in made["transitions"]] == (
            [TransitionKind.AUTOPILOT_ON, TransitionKind.UNATTENDED_ON]
            if "autopilot" in given
            else []
        )

    def test_the_environment_goes_by_its_name_where_pilot_has_one(
        self, start: Start, session: Session, environment: Environment
    ) -> None:
        named = start({"brief": BRIEF}, environment=environment.id)
        unnamed = start({"brief": BRIEF}, environment=None)

        assert "Started by a call from Example-1.\n" in _made(session, named)["told"]
        assert "Started by a call.\n" in _made(session, unnamed)["told"]

    def test_two_services_are_two_on_the_record(
        self, start: Start, session: Session, service_user: User
    ) -> None:
        ferry = User(
            kind_code=UserKind.SERVICE,
            subject="the-ferry",
            handle="ferry",
            name="The ferry",
        )
        session.add(ferry)
        session.commit()

        fleets, ferrys = (
            start({"brief": BRIEF}, service=service)
            for service in ("subject-fleet", "the-ferry")
        )

        assert _made(session, fleets)["by"] == service_user.id
        assert _made(session, ferrys)["by"] == ferry.id

    def test_what_it_gives_names_the_project_to_the_next_call(
        self, start: Start, oidc_client: FlaskClient, core: RunningCore
    ) -> None:
        started = start({"brief": BRIEF, "title": "Sort the inbox"}).get_json()

        for name in (started["id"], started["link"], started["folder"]):
            project = oidc_client.get(
                "/api/projects/project",
                query_string={"project": name},
                headers={"Authorization": f"Bearer {core.service_token('the-ferry')}"},
            ).get_json()
            assert (project["id"], project["name"], project["state"]) == (
                started["id"],
                "Sort the inbox",
                "draft",
            )

    def test_the_drafts_own_file_is_there_to_read_in_its_folder(
        self, start: Start, oidc_client: FlaskClient, core: RunningCore
    ) -> None:
        folder = start({"brief": BRIEF, "title": "Sort the inbox"}).get_json()["folder"]

        file = oidc_client.get(
            "/api/projects/files/text",
            query_string={"path": f"{folder}/project.md"},
            headers={"Authorization": f"Bearer {core.service_token('subject-fleet')}"},
        )

        assert file.status_code == 200, file.get_json()
        assert file.get_json()["lines"] == ["---", "title: Sort the inbox", "---"]


class TestWhatStartsNothing:
    @staticmethod
    def _refusal(answer: TestResponse) -> tuple[int, str, str]:
        body = answer.get_json()
        return answer.status_code, body["code"], body["error"]

    def test_a_service_that_no_user_stands_for(
        self, start: Start, session: Session
    ) -> None:
        answer = start({"brief": BRIEF, "person": "ada"}, service="the-ferry")

        assert self._refusal(answer) == (
            409,
            "INVALID_OPERATION",
            "Cannot start a project because Pilot has no User for the service"
            " 'the-ferry', by which the record could name it",
        )
        _expect_nothing_made(session)

    def test_a_service_of_whom_core_does_not_say_who_it_is(
        self, own_core: OwnCore, app_of_own_core: Flask
    ) -> None:
        """It is a call to make again, and never a word that no User stands for it."""
        core = own_core.start(own_core.database())
        app = app_of_own_core
        app.container.auth_service().startup()
        wait_for_the_sign_in_check(app.container.auth_service())
        token = core.service_token("the-ferry")
        own_core.stop()

        answer = app.test_client().post(
            START, json={"brief": BRIEF}, headers={"Authorization": f"Bearer {token}"}
        )

        assert self._refusal(answer) == (
            503,
            "SIGN_IN_UNAVAILABLE",
            "Cannot say who is signed in because Core has no answer of use on them",
        )
        with scoped_session(app.container) as session:
            _expect_nothing_made(session)

    def test_whoever_calls_while_nobody_signs_in(
        self, client: FlaskClient, session: Session, person: User
    ) -> None:
        answer = client.post(START, json={"brief": BRIEF, "person": "ada"})

        assert self._refusal(answer) == (
            409,
            "INVALID_OPERATION",
            "Cannot start a project because you do not call as a service",
        )
        _expect_nothing_made(session)

    @pytest.mark.parametrize("handle", ["nobody", "fleet", "agent"])
    def test_one_for_a_handle_of_no_persons(
        self, start: Start, session: Session, handle: str
    ) -> None:
        answer = start({"brief": BRIEF, "person": handle})

        assert self._refusal(answer) == (
            404,
            "RECORD_NOT_FOUND",
            f"Person {handle} was not found",
        )
        _expect_nothing_made(session)

    def test_one_unattended_with_nobody_to_reach(
        self, start: Start, oidc_app: Flask, session: Session, person: User
    ) -> None:
        oidc_app.container.people_service().switch_join_calls(person, False)
        session.commit()

        answer = start({"brief": BRIEF, "unattended": True})

        assert self._refusal(answer) == (
            409,
            "INVALID_OPERATION",
            "Cannot start an unattended project because it has nobody to reach: name a"
            " person for it, or start it attended",
        )
        _expect_nothing_made(session)

    def test_one_while_pilot_updates_its_store(
        self, start: Start, session: Session
    ) -> None:
        hold(session)
        session.commit()

        answer = start({"brief": BRIEF, "title": "Sort the inbox"})

        assert self._refusal(answer) == (
            409,
            "INVALID_OPERATION",
            "Cannot send a message to Pilot in Sort the inbox because Pilot is updating",
        )
        _expect_nothing_made(session)

    @pytest.mark.parametrize(
        ("body", "words"),
        [
            ({}, "brief: Field required"),
            ({"brief": " \n"}, "brief: It has no words"),
            ({"brief": BRIEF, "title": " "}, "title: It isn't one line of words"),
            (
                {"brief": BRIEF, "title": "Sort\nthe inbox"},
                "title: It isn't one line of words",
            ),
            (
                {"brief": BRIEF, "person": ""},
                "person: String should have at least 1 character",
            ),
            (
                {"brief": BRIEF, "autopilot": "sometimes"},
                "autopilot: Input should be a valid boolean, unable to interpret input",
            ),
        ],
    )
    def test_a_value_that_it_does_not_take(
        self, start: Start, session: Session, body: dict[str, Any], words: str
    ) -> None:
        assert self._refusal(start(body)) == (400, "VALIDATION_FAILED", words)
        _expect_nothing_made(session)
