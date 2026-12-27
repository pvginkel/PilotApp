"""The badge through the turn-end read and the pass after it (F1.4, F94.5;
DB 225, 296): an urgent document a run registered neither counts in its
project's badge nor tints it while its read is awaited or the pass over it
is in flight, the pass placed in the transaction that settles the run's
last read, and counts and tints it once the pass has ended."""

import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Item, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.timeline_status import Badge
from app.services.turn_end_read_service import TurnEndReadService
from app.services.working_on_reading import Reading
from tests.services.turn_end_read_service.support import (
    ENV,
    OTHER,
    PATH,
    SURVEY,
    _end,
    _job_after,
    _pass_ends,
    _read,
    _register,
)
from tests.support.fake_controller import ServedFakeController

pytestmark = pytest.mark.usefixtures("store")


URGENT = (
    "---\nurgent: true\n---\n\n# Storm on the ridge\n\nMove the camp down?\n\n"
    "```question id=Q1\n```\n"
)


def _badges(
    container: ServiceContainer, person: User, project: Project
) -> dict[uuid.UUID, Badge]:
    return container.timeline_service().badges(
        person, [project.id], Reading(container.db_session())
    )


class TestTheBadgeThroughThePass:
    def test_an_urgent_document_counts_and_tints_it_only_once_its_pass_has_ended(
        self,
        session: DbSession,
        container: ServiceContainer,
        reads: TurnEndReadService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        """A calm question of a chat's waits throughout, so that the badge
        stands, untinted, while the document is Pilot's."""
        fake_controller.put_file(ENV, PATH, URGENT.encode())
        fake_controller.put_file(ENV, OTHER, SURVEY.encode())
        chat = models.Session(
            project_id=project.id,
            environment_id=ENV,
            kind_code="chat",
            cwd="/work/PilotProjects",
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.IDLE,
        )
        session.add(chat)
        session.flush()
        container.document_service().bear_item(
            project, "question", "Which lake?", chat, "```question id=Q1\n```\n"
        )
        storm = _register(container, project, run)
        _register(container, project, run, OTHER)
        calm = {project.id: Badge(1, False, 0)}

        assert _badges(container, person, project) == calm

        _end(session, container, run)
        reads.run_ended(session, run)

        assert _badges(container, person, project) == calm

        _read(reads, run.id)

        assert session.get_one(Item, storm.id).urgent
        job = _job_after(session, run)
        assert _badges(container, person, project) == calm

        _pass_ends(session, container, job)

        assert _badges(container, person, project) == {project.id: Badge(3, True, 0)}
