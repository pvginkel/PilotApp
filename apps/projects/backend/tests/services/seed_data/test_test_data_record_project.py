"""The dev seed's first layer, the record a spec makes through `/api/projects/testing/`
as people and a project's session make it (TEST-6, D027): people, environments, projects
in every standing with their plan, and the items a project's session adds."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ResourceConflictException,
    ValidationException,
)
from app.models import Block, Document, Environment, Project, ProjectTransition, User
from app.models.reference import DocumentRole, EnvironmentUse, TransitionKind, UserKind
from app.schemas.testing_record import OPENING_WORDS
from app.services.container import ServiceContainer
from app.services.environment_store import STORE_REPOSITORY, recorded_store
from tests.services.seed_data.support import (
    DECISION_TEXT,
    _block,
    _items,
    _members,
    _plan,
    _session_of,
    _spec,
    _transitions,
    _user,
)


class TestPerson:
    def test_a_person_takes_the_lowest_free_slot(
        self, container: ServiceContainer, person: User
    ) -> None:
        ben = container.test_data_service().person("ben", "Ben Example")

        assert (ben.kind_code, ben.handle, ben.name, ben.avatar_slot) == (
            UserKind.PERSON,
            "ben",
            "Ben Example",
            2,
        )
        assert ben.subject is not None and ben.subject.startswith("invented-")

    def test_without_a_name_the_handle_is_the_name(
        self, container: ServiceContainer
    ) -> None:
        assert container.test_data_service().person("ben", None).name == "ben"

    def test_the_handle_steps_refusals_hold(
        self, container: ServiceContainer, person: User
    ) -> None:
        service = container.test_data_service()

        with pytest.raises(ValidationException):
            service.person("Ben", None)
        with pytest.raises(InvalidOperationException) as taken:
            service.person("ada", None)
        with pytest.raises(InvalidOperationException) as pilots:
            service.person("agent", None)

        assert taken.value.cause == "another person has it"
        assert pilots.value.cause == "it is Pilot's"


class TestEnvironment:
    def test_an_environment_pilot_has_touched(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        container.test_data_service().environment("example-env-2", "Example-2")

        environment = session.get_one(Environment, "example-env-2")
        assert (environment.name, environment.exempt) == ("Example-2", False)

    def test_the_store_is_pilots_own_from_the_stores_repository_and_exempt(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        container.test_data_service().environment(
            "example-store-1", "PilotProjects", store=True
        )

        environment = session.get_one(Environment, "example-store-1")
        assert (
            environment.use_code,
            environment.repo,
            environment.exempt,
            environment.server_created_at is not None,
        ) == (EnvironmentUse.STORE, STORE_REPOSITORY, True, True)
        assert recorded_store(session) == "example-store-1"

    def test_a_second_store_is_refused(
        self, container: ServiceContainer, store: Environment
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().environment(
                "example-store-2", "PilotProjects", store=True
            )

        assert raised.value.cause == f"the record names the store {store.id} already"

    def test_an_id_taken_is_refused(
        self, container: ServiceContainer, environment: Environment
    ) -> None:
        with pytest.raises(ResourceConflictException):
            container.test_data_service().environment(environment.id, "Again")


@pytest.mark.usefixtures("person")
class TestProject:
    @pytest.mark.parametrize(
        ("standing", "kinds"),
        [
            ({"state": "draft"}, []),
            ({"state": "open"}, [TransitionKind.OPENED]),
            (
                {"state": "finished"},
                [TransitionKind.OPENED, TransitionKind.FINISHED],
            ),
            (
                {"state": "open", "autopilot": True},
                [TransitionKind.OPENED, TransitionKind.AUTOPILOT_ON],
            ),
            (
                {"state": "open", "paused": True},
                [TransitionKind.OPENED, TransitionKind.PAUSED],
            ),
            (
                {"state": "open", "paused": True, "archived": True},
                [TransitionKind.OPENED, TransitionKind.PAUSED, TransitionKind.ARCHIVED],
            ),
            ({"state": "draft", "archived": True}, [TransitionKind.ARCHIVED]),
            (
                {"state": "finished", "archived": True},
                [
                    TransitionKind.OPENED,
                    TransitionKind.FINISHED,
                    TransitionKind.ARCHIVED,
                ],
            ),
        ],
    )
    def test_the_transitions_lead_to_the_standing(
        self,
        container: ServiceContainer,
        session: DbSession,
        standing: dict[str, Any],
        kinds: list[TransitionKind],
    ) -> None:
        ada = _user(session, "ada")

        project = container.test_data_service().project(_spec(name="Made", **standing))

        assert _transitions(session, project) == [(kind, ada.id) for kind in kinds]
        assert (
            project.state_code.value,
            project.archived,
            project.autopilot,
            project.paused,
        ) == (
            standing["state"],
            standing.get("archived", False),
            standing.get("autopilot", False),
            standing.get("paused", False),
        )
        assert (project.slug is None) == (standing["state"] == "draft")

    def test_the_members_in_order_the_first_its_creator(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        service = container.test_data_service()
        ben = service.person("ben", "Ben Example")
        ada = _user(session, "ada")

        project = service.project(_spec(members=["ben", "ada"]))

        assert _members(session, project) == [ben.id, ada.id]
        assert project.created_by_user_id == ben.id

    def test_the_draft_is_titled_by_the_name(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        service = container.test_data_service()

        named = service.project(_spec(name="Recipe box", state="draft"))
        unnamed = service.project(_spec(state="draft"))

        assert (named.name, unnamed.name) == ("Recipe box", None)
        assert (
            session.scalars(
                select(Document.published_text).where(Document.project_id == named.id)
            ).one()
            == "# Recipe box\n"
        )

    def test_the_plan_with_its_steps_and_notes(
        self, container: ServiceContainer
    ) -> None:
        project = container.test_data_service().project(
            _spec(
                ticket="RB-12",
                repo="pvginkel/RecipeBox",
                tasks=[
                    {"id": "scope", "title": "Agree the scope", "status": "done"},
                    {
                        "id": "build",
                        "title": "Build it",
                        "status": "in_progress",
                        "notes": [{"id": "n1", "summary": "S", "content": "C"}],
                    },
                ],
                notes=[{"id": "print", "summary": "Print", "content": "Later"}],
            )
        )
        plan = _plan(container, project)

        assert (plan["ticket"], plan["repo"]) == ("RB-12", "pvginkel/RecipeBox")
        assert [
            (task["id"], task["status"], [note["id"] for note in task["notes"]])
            for task in plan["tasks"]
        ] == [("scope", "done", []), ("build", "in_progress", ["n1"])]
        assert [note["id"] for note in plan["notes"]] == ["print"]

    def test_open_items_are_notices_a_session_added(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = container.test_data_service().project(
            _spec(open_items=2, environment_id=environment.id)
        )
        run = session.scalars(
            select(models.Session).where(models.Session.project_id == project.id)
        ).one()

        assert [
            (item.kind_code, item.title, item.done_at, item.created_by_session_id)
            for item in _items(session, project)
        ] == [
            ("opening", "New project", None, None),
            ("notice", "Notice 1", None, run.id),
            ("notice", "Notice 2", None, run.id),
        ]
        assert run.environment_id == environment.id

    def test_past_the_draft_the_first_member_wrote_its_opening(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        service = container.test_data_service()
        ben = service.person("ben", "Ben Example")
        words = "Let's camp.\n\n```decision id=D1\nnope: 1\n```\n\n```question id=Q1\n"

        project = service.project(
            _spec(name="Camp", members=["ben", "ada"], opening=words)
        )

        [opening] = _items(session, project)
        assert (
            opening.kind_code,
            opening.title,
            opening.created_by_user_id,
            opening.created_by_session_id,
            session.get_one(Document, opening.id).published_text,
        ) == ("opening", "Camp", ben.id, None, words)
        assert session.scalars(select(Block)).all() == []

    @pytest.mark.parametrize(
        ("spec", "title"),
        [({"name": "Camp"}, "Camp"), ({}, "New project")],
    )
    def test_the_opening_is_titled_by_the_name(
        self,
        container: ServiceContainer,
        session: DbSession,
        spec: dict[str, Any],
        title: str,
    ) -> None:
        project = container.test_data_service().project(_spec(**spec))

        [opening] = _items(session, project)
        assert (
            opening.title,
            session.get_one(Document, opening.id).published_text,
        ) == (title, OPENING_WORDS)

    @pytest.mark.parametrize(
        ("state", "roles"),
        [
            ("draft", [DocumentRole.DRAFT]),
            (
                "open",
                [DocumentRole.DRAFT, DocumentRole.HANDBOOK, DocumentRole.JOURNAL],
            ),
            (
                "finished",
                [DocumentRole.DRAFT, DocumentRole.HANDBOOK, DocumentRole.JOURNAL],
            ),
        ],
    )
    def test_past_the_draft_its_handbook_and_its_journal_are_born_empty(
        self,
        container: ServiceContainer,
        session: DbSession,
        state: str,
        roles: list[DocumentRole],
    ) -> None:
        project = container.test_data_service().project(_spec(name="Camp", state=state))

        documents = session.scalars(
            select(Document)
            .where(Document.project_id == project.id)
            .order_by(Document.role_code)
        ).all()
        assert [document.role_code for document in documents] == roles
        assert [
            (document.path, document.published_text)
            for document in documents
            if document.role_code is not DocumentRole.DRAFT
        ] == ([("handbook.md", ""), ("journal.md", "")] if state != "draft" else [])

    def test_a_draft_has_no_opening(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        project = container.test_data_service().project(
            _spec(name="Camp", state="draft", opening="Let's camp.")
        )

        assert _items(session, project) == []

    @pytest.mark.parametrize(
        ("spec", "message"),
        [
            (
                {"state": "finished", "autopilot": True},
                "Cannot make the project because a finished project has auto pilot off",
            ),
            (
                {"state": "draft", "paused": True},
                "Cannot make the project because only an open project is paused",
            ),
            (
                {"state": "finished", "paused": True},
                "Cannot make the project because only an open project is paused",
            ),
            (
                {"members": ["ada", "ada"]},
                "Cannot make the project because a member is named twice",
            ),
            (
                {"open_items": 1},
                "Cannot make the project because its open items need a session's"
                " environment, and no environment_id is given",
            ),
            (
                {"ticket": "not a ticket"},
                "Cannot make the project because its plan has a fault:"
                " `ticket: not a ticket` is not a ticket id",
            ),
        ],
    )
    def test_a_spec_out_of_the_record_is_refused(
        self,
        container: ServiceContainer,
        session: DbSession,
        spec: dict[str, Any],
        message: str,
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            container.test_data_service().project(_spec(**spec))

        assert raised.value.message == message

    @pytest.mark.parametrize(
        ("spec", "message"),
        [
            ({"members": ["nobody"]}, "Person nobody was not found"),
            ({"members": ["agent"]}, "Person agent was not found"),
            ({"environment_id": "nowhere"}, "Environment nowhere was not found"),
        ],
    )
    def test_what_is_not_on_the_record_is_not_found(
        self, container: ServiceContainer, spec: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().project(_spec(**spec))

        assert raised.value.message == message


def _archived(session: DbSession) -> dict[uuid.UUID, bool]:
    return dict(session.execute(select(Project.id, Project.archived)).all())


def _transition_count(session: DbSession) -> int:
    return len(session.scalars(select(ProjectTransition.id)).all())


@pytest.mark.usefixtures("person")
class TestArchiveListed:
    def test_every_listed_project_by_its_flag_alone(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        service = container.test_data_service()
        listed = [
            service.project(_spec(state=state)).id
            for state in ("draft", "open", "finished")
        ]
        archived = service.project(_spec(archived=True)).id
        transitions = _transition_count(session)

        answered = service.archive_listed()

        assert sorted(answered) == sorted(listed)
        assert _archived(session) == dict.fromkeys([*listed, archived], True)
        assert _transition_count(session) == transitions

    def test_with_nothing_listed_it_archives_nothing(
        self, container: ServiceContainer
    ) -> None:
        service = container.test_data_service()
        service.project(_spec())
        service.archive_listed()

        assert service.archive_listed() == []


@pytest.mark.usefixtures("person")
class TestBringBack:
    def test_the_projects_named_by_their_flag_alone(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        service = container.test_data_service()
        listed = service.project(_spec()).id
        archived = service.project(_spec(archived=True)).id
        transitions = _transition_count(session)

        service.bring_back(service.archive_listed())

        assert _archived(session) == {listed: False, archived: True}
        assert _transition_count(session) == transitions

    def test_an_id_that_names_no_project_brings_back_none(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        service = container.test_data_service()
        listed = service.project(_spec()).id
        service.archive_listed()

        with pytest.raises(RecordNotFoundException):
            service.bring_back([listed, uuid.uuid4()])

        assert _archived(session) == {listed: True}


class TestItem:
    def test_the_projects_session_adds_it_with_its_title(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        item = container.test_data_service().item(
            camp.id, "decision", "Which tent?", DECISION_TEXT
        )

        assert (
            item.project_id,
            item.kind_code,
            item.title,
            item.seq,
            item.created_by_session_id,
        ) == (camp.id, "decision", "Which tent?", 2, _session_of(session, camp).id)
        assert session.get_one(Document, item.id).published_text == (
            "---\ntitle: Which tent?\n---\n" + DECISION_TEXT
        )
        assert _block(session, item, "D1").kind_code == "decision"

    def test_the_session_started_last_adds_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        environment: Environment,
    ) -> None:
        first = _session_of(session, camp)
        later = models.Session(
            project_id=camp.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash=uuid.uuid4().hex * 2,
            state_code=first.state_code,
            started_at=first.started_at + timedelta(minutes=5),
        )
        session.add(later)
        session.flush()

        item = container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue.\n"
        )

        assert item.created_by_session_id == later.id

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().item(project_id, "notice", "N", "Hi")

        assert raised.value.message == f"Project {project_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().item(project.id, "notice", "N", "Hi")

        assert raised.value.message == (
            f"Cannot add an item to project {project.id} because the project has "
            "no session: make it with an environment_id"
        )

    @pytest.mark.parametrize("kind", ["opening", "work"])
    def test_a_kind_pilot_does_not_add_is_refused(
        self, container: ServiceContainer, camp: Project, kind: str
    ) -> None:
        with pytest.raises(InvalidOperationException):
            container.test_data_service().item(camp.id, kind, "N", "Hi")

    def test_a_text_with_a_fault_is_refused(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException):
            container.test_data_service().item(
                camp.id, "decision", "N", "```decision id=D1\nnope: 1\n```\n"
            )

        assert len(_items(session, camp)) == 1
