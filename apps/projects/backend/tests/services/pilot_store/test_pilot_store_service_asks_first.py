"""What `add_item` and `attach_file` ask of Agents, they ask between two transactions,
before anything is written: on commits that are real, where a call within one would take a
second connection beside it, which fails a test here."""

import uuid

import pytest
from flask import Flask
from sqlalchemy import select

from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Attachment, Environment, Item, Project
from app.models import Session as AgentSession
from app.schemas.pilot_store import AddItemRequestSchema
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable
from app.services.pilot_store_brain import Brain
from app.services.pilot_store_service import Added, Attached
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    BRIEF,
    ELSEWHERE,
    NOTICE,
    TOOL_USE_ID,
    _added,
    _admitted,
    _bear,
    _brain,
    _opened,
    _starting,
)
from tests.support.agents import no_answer, unanswered
from tests.support.environments import invented_project, store_environment
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.grants import store_grants
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

PLACED = "example-placed"
"""The environment of the fleet that a work item is placed in by name."""

FILE = "/work/Elsewhere/README.md"


@pytest.fixture
def container(
    committed_app: Flask,
    committed_controller_client: ControllerClient,
    fake_controller: ServedFakeController,
) -> ServiceContainer:
    """The committed app's, its KubeCoder with the store's grants, and two environments
    that Pilot has not touched, one with a file."""
    store_grants(fake_controller)
    fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
    fake_controller.put_file(ELSEWHERE, FILE, b"# The design\n")
    fake_controller.add_environment(PLACED, name="Placed-1")
    container: ServiceContainer = committed_app.container
    return container


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> SessionStartService:
    return configured_starts(container, supervise)


@pytest.fixture
def brain(container: ServiceContainer) -> Brain:
    """Of a paused project, whose work items' starts are held, so that a placement does
    nothing yet to the environment."""
    with scoped_session(container) as db:
        project = _opened(db, invented_project(db))
        project.paused = True
        return _admitted(_brain(db, project, store_environment(db)))


@pytest.fixture
def notice(container: ServiceContainer, brain: Brain) -> uuid.UUID:
    """An item to attach on."""
    with scoped_session(container) as db:
        project = db.get_one(Project, brain.project_id)
        run = db.get_one(AgentSession, brain.session_id)
        item = _bear(container, project, run, "notice", "The lake", NOTICE)
        clear_after_commit_callbacks()
        return item.id


def _work(**fields: str) -> AddItemRequestSchema:
    """A work item placed by name, with outside material."""
    given = {"title": "Renaming the badge", "cwd": "/work/Placed", "brief": BRIEF}
    return _added(
        kind="work",
        environment=PLACED,
        attachments=[f"{ELSEWHERE}:{FILE}"],
        **(given | fields),
    )


def _add(
    container: ServiceContainer,
    starts: SessionStartService,
    brain: Brain,
    item: AddItemRequestSchema,
) -> Added:
    with scoped_session(container):
        added = _starting(container, starts).add_item(brain, item, TOOL_USE_ID)
        clear_after_commit_callbacks()
        return added


def _attach(
    container: ServiceContainer, brain: Brain, source: str, to: uuid.UUID
) -> Attached:
    with scoped_session(container):
        attached = container.pilot_store_service().attach_file(
            brain, source, to, TOOL_USE_ID
        )
        clear_after_commit_callbacks()
        return attached


def _copies(container: ServiceContainer) -> set[str]:
    """The names of the copies, the store's aside."""
    with scoped_session(container) as db:
        names = set(db.scalars(select(Environment.name)))
    return names - {"PilotProjects"}


class TestAddItem:
    def test_the_copies_are_made_with_the_item_that_names_them(
        self, container: ServiceContainer, starts: SessionStartService, brain: Brain
    ) -> None:
        added = _add(container, starts, brain, _work())

        assert _copies(container) == {"Placed-1", "Elsewhere-1"}
        with scoped_session(container) as db:
            assert db.get_one(AgentSession, added.item.id).environment_id == PLACED
            assert db.scalars(select(Attachment.source_environment_id)).all() == [
                ELSEWHERE
            ]

    def test_an_item_refused_behind_the_asks_leaves_none(
        self, container: ServiceContainer, starts: SessionStartService, brain: Brain
    ) -> None:
        """Its title names no branch."""
        with pytest.raises(InvalidOperationException, match="topic branch"):
            _add(container, starts, brain, _work(title="…"))

        assert _copies(container) == set()

    def test_one_placed_where_kubecoder_has_no_environment_is_not_found(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        brain: Brain,
        fake_controller: ServedFakeController,
    ) -> None:
        fake_controller.remove_environment(PLACED)

        with pytest.raises(RecordNotFoundException, match=PLACED):
            _add(container, starts, brain, _work())

        assert _copies(container) == set()

    @no_answer
    @pytest.mark.parametrize("answered", [0, 1], ids=["the-placement", "the-source"])
    def test_one_that_agents_does_not_answer_adds_nothing_and_can_be_made_again(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        brain: Brain,
        answered: int,
        arrived: bool,
    ) -> None:
        """At the first ask or at the second."""
        with (
            unanswered(container, "environment", arrived=arrived, after=answered),
            pytest.raises(ControllerUnreachable),
        ):
            _add(container, starts, brain, _work())
        with scoped_session(container) as db:
            assert db.scalars(select(Item.id)).all() == []
        assert _copies(container) == set()

        container.controller_outage().probe_answered()
        _add(container, starts, brain, _work())

        assert _copies(container) == {"Placed-1", "Elsewhere-1"}


class TestAttachFile:
    def test_the_copy_is_made_with_the_attachment(
        self, container: ServiceContainer, brain: Brain, notice: uuid.UUID
    ) -> None:
        attached = _attach(container, brain, f"{ELSEWHERE}:{FILE}", notice)

        assert len(attached.attachments) == 1
        assert _copies(container) == {"Elsewhere-1"}

    def test_a_file_that_is_not_there_leaves_none(
        self, container: ServiceContainer, brain: Brain, notice: uuid.UUID
    ) -> None:
        with pytest.raises(InvalidOperationException):
            _attach(container, brain, f"{ELSEWHERE}:/work/Elsewhere/gone.md", notice)

        assert _copies(container) == set()

    @no_answer
    def test_one_that_agents_does_not_answer_attaches_nothing(
        self,
        container: ServiceContainer,
        brain: Brain,
        notice: uuid.UUID,
        arrived: bool,
    ) -> None:
        with (
            unanswered(container, "environment", arrived=arrived),
            pytest.raises(ControllerUnreachable),
        ):
            _attach(container, brain, f"{ELSEWHERE}:{FILE}", notice)

        assert _copies(container) == set()
