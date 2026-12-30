"""The start of a project by a call, whichever address it came to. What a draft of a call
is, and what its chat is told, are `test_project_draft.py`'s and the brief's tests'."""

from collections.abc import Iterator
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Chat, Environment, Project, Turn, User
from app.services.container import ServiceContainer
from app.services.project_call_service import ProjectCallService
from tests.support.starts import configured_starts
from tests.support.store_updates import hold
from tests.support.supervisor import Supervise

BRIEF = "Sort the inbox.\n\nStart with the oldest card."


@pytest.fixture
def calls(
    container: ServiceContainer, supervise: Supervise, store: Environment
) -> Iterator[ProjectCallService]:
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    try:
        yield container.project_call_service()
    finally:
        container.session_start_service.reset_last_overriding()


def _start(calls: ProjectCallService, service_user: User, **given: Any) -> Project:
    asked = {
        "environment_id": None,
        "title": None,
        "for_handle": None,
        "autopilot": False,
        "unattended": False,
    }
    return calls.start(service_user, BRIEF, **(asked | given))


class TestStart:
    @pytest.mark.parametrize(
        ("given", "started"),
        [
            ({}, "Started by a call."),
            ({"environment_id": ""}, "Started by a call."),
            (
                {"environment_id": "example-env-7", "for_handle": "ada"},
                "Started by a call from example-env-7, for ada.",
            ),
        ],
    )
    def test_the_service_users_draft_whose_brief_says_where_the_call_came_from(
        self,
        calls: ProjectCallService,
        session: Session,
        person: User,
        service_user: User,
        given: dict[str, Any],
        started: str,
    ) -> None:
        draft = _start(calls, service_user, title="Sort the inbox", **given)

        assert (draft.name, draft.created_by_user_id) == (
            "Sort the inbox",
            service_user.id,
        )
        turn = session.scalars(select(Turn)).one()
        assert session.get_one(Chat, turn.session_id).project_id == draft.id
        assert (turn.author_user_id, turn.words) == (service_user.id, BRIEF)
        assert f"The draft: project.md. {started}\n" in turn.message

    def test_a_person_who_is_none(
        self, calls: ProjectCallService, session: Session, service_user: User
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Person nobody"):
            _start(calls, service_user, for_handle="nobody")

        assert session.scalars(select(Project)).all() == []

    def test_what_pilot_takes_no_message_for(
        self, calls: ProjectCallService, session: Session, service_user: User
    ) -> None:
        hold(session)

        with pytest.raises(InvalidOperationException, match="Pilot is updating"):
            _start(calls, service_user)
