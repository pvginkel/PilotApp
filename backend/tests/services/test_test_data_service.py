"""The dev stack's seed: an invented record, written through the engine's own
operations where the engine writes it (slice 002 P9)."""

import base64
import hashlib
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pilot_dsl as dsl
import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.app import App
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WorkMoved
from app.engine.tree import TreeDocument, TreeFile, TreePlan
from app.engine.views import utc_time
from app.exceptions import (
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
    ResourceConflictException,
    ValidationException,
)
from app.models import (
    Attachment,
    Block,
    ClarificationRun,
    Document,
    DocumentVersion,
    Effect,
    Environment,
    Item,
    ItemAttachment,
    ItemKind,
    PlanTask,
    ProgressStep,
    Project,
    ProjectMember,
    ProjectTransition,
    Turn,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    AnswerChannel,
    AttachmentSource,
    DocumentRole,
    EnvironmentUse,
    ProgressState,
    ProjectState,
    SessionState,
    TaskStatus,
    TransitionKind,
    TurnCause,
    UserKind,
    VersionCause,
    WorkTrigger,
)
from app.schemas.pilot_work import (
    DebriefEntryRequestSchema,
    ProgressStepRequestSchema,
)
from app.schemas.testing_record import (
    OPENING_WORDS,
    InventedFileSchema,
    InventedProjectCreateSchema,
    InventedWaitCreateSchema,
    InventedWriterQuestionSchema,
)
from app.services import test_data_service
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_store import STORE_REPOSITORY, recorded_store
from app.services.project_service import project_name
from app.services.scenario_service import HISTORY, HISTORY_DAYS
from app.services.session_record_service import read_records
from app.services.wait_service import ReportedTransition
from app.startup import load_test_data_hook
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.chats import ChatWriter, open_chat
from tests.support.debriefs import DEBRIEF, FIGURES
from tests.support.fake_controller import ServedFakeController
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def counts(container: ServiceContainer) -> dict[str, int]:
    """The seed, loaded into the test's database."""
    return container.test_data_service().load_all()


def _project(session: DbSession, slug: str | None) -> Project:
    return session.scalars(
        select(Project).where(
            Project.slug.is_(None) if slug is None else Project.slug == slug
        )
    ).one()


def _user(session: DbSession, handle: str) -> User:
    return session.scalars(select(User).where(User.handle == handle)).one()


def _items(session: DbSession, project: Project) -> list[Item]:
    return list(
        session.scalars(
            select(Item).where(Item.project_id == project.id).order_by(Item.seq)
        )
    )


def _item(session: DbSession, title: str) -> Item:
    return session.scalars(select(Item).where(Item.title == title)).one()


def _block(session: DbSession, item: Item, local_id: str) -> Block:
    return session.scalars(
        select(Block).where(Block.document_id == item.id, Block.local_id == local_id)
    ).one()


def _transitions(
    session: DbSession, project: Project
) -> list[tuple[TransitionKind, uuid.UUID]]:
    return [
        (transition.kind_code, transition.by_user_id)
        for transition in session.scalars(
            select(ProjectTransition)
            .where(ProjectTransition.project_id == project.id)
            .order_by(ProjectTransition.at, ProjectTransition.id)
        )
    ]


def _members(session: DbSession, project: Project) -> list[uuid.UUID]:
    """The open memberships' people, in the order they joined."""
    return list(
        session.scalars(
            select(ProjectMember.user_id)
            .where(
                ProjectMember.project_id == project.id, ProjectMember.left_at.is_(None)
            )
            .order_by(ProjectMember.joined_at, ProjectMember.id)
        )
    )


def _plan(container: ServiceContainer, project: Project) -> dict[str, Any]:
    plan: dict[str, Any] = json.loads(container.plan_service().render(project).text)
    return plan


class TestTestDataService:
    def test_load_all_counts_the_rows_it_seeded(self, counts: dict[str, int]) -> None:
        assert counts == {
            "users": 2,
            "projects": 4,
            "items": 15,
            "documents": 22,
            "blocks": 14,
            "plan tasks": 10,
            "plan notes": 3,
            "attachments": 1,
        }

    def test_two_people_who_sign_in(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        people = session.scalars(
            select(User).where(User.kind_code == UserKind.PERSON).order_by(User.handle)
        ).all()

        assert [(user.handle, user.subject, user.avatar_slot) for user in people] == [
            ("ada", "example-ada", 1),
            ("ben", "example-ben", 2),
        ]

    def test_a_draft_project_with_its_draft(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        garden = _project(session, None)
        ada = _user(session, "ada")
        draft = session.scalars(
            select(Document).where(Document.project_id == garden.id)
        ).one()

        assert garden.state_code is ProjectState.DRAFT
        assert garden.name == "Garden planner"
        assert garden.created_by_user_id == ada.id
        assert draft.role_code is DocumentRole.DRAFT
        assert dsl.parse(draft.published_text or "").blocks[0].local_id == "Q1"
        assert _items(session, garden) == []
        assert (
            session.scalars(
                select(ProjectTransition.id).where(
                    ProjectTransition.project_id == garden.id
                )
            ).all()
            == []
        )
        assert [
            (member.user_id, member.joined_at)
            for member in session.scalars(
                select(ProjectMember).where(ProjectMember.project_id == garden.id)
            )
        ] == [(ada.id, garden.created_at)]

    def test_an_open_project_with_its_draft_handbook_journal_and_members(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        recipes = _project(session, test_data_service.SLUG)
        ada, ben = _user(session, "ada"), _user(session, "ben")

        assert recipes.state_code is ProjectState.OPEN
        assert recipes.name == "Recipe box"
        assert (recipes.ticket, recipes.repo) == ("RB-12", "recipe-box")
        assert {
            document.role_code: document.path
            for document in session.scalars(
                select(Document).where(Document.project_id == recipes.id)
            )
        } == {
            DocumentRole.DRAFT: "project.md",
            DocumentRole.HANDBOOK: "handbook.md",
            DocumentRole.JOURNAL: "journal.md",
        }
        assert [
            (transition.kind_code, transition.by_user_id)
            for transition in session.scalars(
                select(ProjectTransition).where(
                    ProjectTransition.project_id == recipes.id
                )
            )
        ] == [(TransitionKind.OPENED, ada.id)]
        members = {
            member.user_id: member.joined_at
            for member in session.scalars(
                select(ProjectMember).where(ProjectMember.project_id == recipes.id)
            )
        }
        assert members.keys() == {ada.id, ben.id}
        assert members[ada.id] == recipes.created_at

    def test_a_finished_project_with_its_history(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        bikes = _project(session, test_data_service.FINISHED_SLUG)
        ada, ben = _user(session, "ada"), _user(session, "ben")

        assert (bikes.name, bikes.state_code, bikes.archived, bikes.autopilot) == (
            "Bike repair log",
            ProjectState.FINISHED,
            False,
            False,
        )
        assert (bikes.ticket, bikes.repo) == ("BL-3", "bike-log")
        assert _transitions(session, bikes) == [
            (TransitionKind.OPENED, ben.id),
            (TransitionKind.AUTOPILOT_ON, ben.id),
            (TransitionKind.FINISHED, ben.id),
            (TransitionKind.AUTOPILOT_OFF, ben.id),
        ]
        assert _members(session, bikes) == [ben.id, ada.id]
        assert {task["status"] for task in _plan(container, bikes)["tasks"]} == {"done"}
        assert [item.kind_code for item in _items(session, bikes)] == [
            "opening",
            "archive_question",
        ]
        (question,) = _items(session, bikes)[1:]
        assert (question.done_at, question.created_by_user_id) == (
            None,
            _user(session, "agent").id,
        )

    def test_an_archived_project_as_it_was_left(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        album = _project(session, test_data_service.ARCHIVED_SLUG)
        ada = _user(session, "ada")

        assert (album.name, album.state_code, album.archived) == (
            "Photo album",
            ProjectState.OPEN,
            True,
        )
        assert _transitions(session, album) == [
            (TransitionKind.OPENED, ada.id),
            (TransitionKind.ARCHIVED, ada.id),
        ]
        assert _members(session, album) == [ada.id]
        assert [
            (task["id"], task["status"]) for task in _plan(container, album)["tasks"]
        ] == [("sort", "in_progress"), ("caption", "pending")]

    def test_prose_items_of_every_kind(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        recipes = _project(session, test_data_service.SLUG)
        *items, _, _, _ = _items(session, recipes)
        run = session.scalars(
            select(models.Session).where(
                ~select(Work.id).where(Work.id == models.Session.id).exists()
            )
        ).one()

        assert [item.kind_code for item in items] == [
            "opening",
            "decision",
            "confirmation",
            "question",
            "action",
            "notice",
            "document",
            "document",
            "review",
        ]
        # A finish puts the one prose kind the recipes lack: the bike log's.
        bikes = _items(session, _project(session, test_data_service.FINISHED_SLUG))
        assert {item.kind_code for item in items} | {
            item.kind_code for item in bikes
        } == set(session.scalars(select(ItemKind.code).where(ItemKind.form == "prose")))
        assert items[0].created_by_user_id == _user(session, "ada").id
        assert {item.created_by_session_id for item in items[1:]} == {run.id}
        assert run.environment_id == test_data_service.ENVIRONMENT_ID
        assert session.get_one(Environment, run.environment_id).exempt is False
        assert [session.get_one(Document, item.id).path for item in items[1:3]] == [
            "items/2-which-layout-for-a-recipe-card.md",
            "items/3-delete-the-scanned-duplicates.md",
        ]
        confirmation = items[2]
        assert confirmation.urgent
        assert confirmation.for_user_id == _user(session, "ada").id
        assert confirmation.plan_task_id == "import"

    def test_a_planning_and_a_run_with_their_debriefs_notice(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        """DB 609 to 611: the run's debrief completes the planning's subject,
        so the one notice, placed as the end of the run's pass places it,
        carries both, each with the time its one turn took (DB 637), the run
        with Pilot's lines (DB 636)."""
        recipes = _project(session, test_data_service.SLUG)
        planning, run, notice = _items(session, recipes)[-3:]

        assert [(item.kind_code, item.title) for item in (planning, run, notice)] == [
            ("work", "Planning the recipe card page"),
            ("work", "Building the recipe card page"),
            ("debrief_notice", "Debrief · Slice 3 · The recipe card page"),
        ]
        assert (planning.done_cause_code, run.done_cause_code) == (
            "turn_ended",
            "turn_ended",
        )
        assert (notice.done_at, notice.plan_task_id) == (None, "build")
        assert {
            each.id
            for each in session.scalars(
                select(Work).where(Work.debrief_notice_id == notice.id)
            )
        } == {planning.id, run.id}
        timeline = container.timeline_service().timeline(recipes.id)
        assert [
            (debrief.title, debrief.stage_time, debrief.notable)
            for debrief in timeline.items[-1].debriefs or []
        ] == [
            ("Planning the recipe card page", 1380, None),
            ("Building the recipe card page", 6000, test_data_service.NOTABLE),
        ]
        for run_id in (planning.id, run.id):
            cached = session.get_one(models.Session, run_id)
            turn = session.scalars(select(Turn).where(Turn.session_id == run_id)).one()
            assert (cached.turns, cached.turn_started_at, cached.turn_ended_at) == (
                1,
                turn.started_at,
                turn.ended_at,
            )
            assert cached.started_at is None

    def test_a_save_on_the_recipes_is_the_session_that_added_their_items(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        """The runs' sessions have no start, so the testing routes act through
        the session started last, the one that added the items."""
        review = _item(session, "Review the recipe card page")

        container.test_data_service().save(
            review.id, "---\nstep: build\n---\n\n# Review the recipe card page\n"
        )

        assert (
            session.get_one(Document, review.id).writing_session_id
            == review.created_by_session_id
        )

    def test_blocks_unanswered_answered_deferred_and_done(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        agent, ada, ben = (_user(session, h) for h in ("agent", "ada", "ben"))
        import_plan = _item(session, "How to import the remaining cards")

        def state(item: Item, local_id: str) -> tuple[Any, ...]:
            block = _block(session, item, local_id)
            return (
                block.answer,
                block.answered_by_user_id,
                block.via_code,
                block.deferred_to_task_id,
                block.done_at is not None,
            )

        assert state(_item(session, "Delete the scanned duplicates?"), "C1") == (
            None,
            None,
            None,
            None,
            False,
        )
        assert state(import_plan, "D1") == (None, None, None, None, False)
        assert state(import_plan, "A1") == (None, None, None, None, False)
        # Pilot's answer and Pilot's deferral are written in the born text.
        assert state(_item(session, "Which units do the recipes use?"), "Q1") == (
            "Both, as written",
            agent.id,
            None,
            None,
            False,
        )
        assert state(import_plan, "Q2") == ("deferred", agent.id, None, None, False)
        assert "to: plan" in (
            session.get_one(Document, import_plan.id).published_text or ""
        )
        assert state(_item(session, "Which layout for a recipe card?"), "D1") == (
            "One column",
            ben.id,
            AnswerChannel.APP,
            None,
            False,
        )
        assert state(import_plan, "Q1") == (
            "Photograph it; Ben reads most of them",
            ada.id,
            AnswerChannel.CHAT,
            None,
            False,
        )
        assert state(import_plan, "D2") == (
            "deferred",
            ben.id,
            AnswerChannel.APP,
            "launch",
            False,
        )
        action = _block(
            session, _item(session, "Put the card scanner on the kitchen desk"), "A1"
        )
        assert (
            action.done_at is not None,
            action.answered_by_user_id,
            action.note,
        ) == (
            True,
            ada.id,
            "It is on the desk, plugged in.",
        )

    def test_items_done_through_the_records_writes(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        recipes = _project(session, test_data_service.SLUG)
        ada, ben = _user(session, "ada"), _user(session, "ben")
        photo_storage = _item(session, "Storing recipe photos")

        assert {
            item.title: (item.done_cause_code, item.done_by_user_id)
            for item in _items(session, recipes)
            if item.done_at is not None
        } == {
            "Which layout for a recipe card?": ("answered", ben.id),
            "Put the card scanner on the kitchen desk": ("answered", ada.id),
            "Twenty cards typed up": ("marked", ada.id),
            "Storing recipe photos": ("marked", ada.id),
            "Planning the recipe card page": ("turn_ended", None),
            "Building the recipe card page": ("turn_ended", None),
        }
        assert [
            (block.local_id, block.answer, block.via_code)
            for block in session.scalars(
                select(Block)
                .where(Block.document_id == photo_storage.id)
                .order_by(Block.position)
            )
        ] == [
            ("D1", "In object storage", AnswerChannel.RECOMMENDED),
            ("Q1", "2 MB", AnswerChannel.RECOMMENDED),
            ("A1", None, AnswerChannel.APP),
        ]
        assert session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == photo_storage.id)
            .order_by(DocumentVersion.number)
        ).all() == [VersionCause.BORN, VersionCause.DONE]

    def test_its_times_are_the_runs(
        self, counts: dict[str, int], session: DbSession
    ) -> None:
        # No invented date: an answer's `at` and an action's `done` are the
        # clock's when the seed ran.
        moments = [
            moment
            for row in session.execute(select(Block.answered_at, Block.done_at))
            for moment in row
            if moment is not None
        ]

        assert len(moments) == 9
        assert all(
            abs(datetime.now(UTC) - moment) < timedelta(minutes=1) for moment in moments
        )

    def test_the_plan_has_tasks_in_every_status_and_one_removed(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        recipes = _project(session, test_data_service.SLUG)
        plan = _plan(container, recipes)
        spike = session.get_one(PlanTask, (recipes.id, "spike"))

        assert [(task["id"], task["status"]) for task in plan["tasks"]] == [
            ("scope", "done"),
            ("model", "done"),
            ("build", "in_progress"),
            ("import", "pending"),
            ("launch", "pending"),
        ]
        assert {task["status"] for task in plan["tasks"]} == set(TaskStatus)
        assert spike.removed_at is not None

    def test_the_plans_notes_name_items_blocks_a_deferred_one_among_them(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        recipes = _project(session, test_data_service.SLUG)
        plan = _plan(container, recipes)
        decision = _item(session, "Which layout for a recipe card?")
        import_plan = _item(session, "How to import the remaining cards")
        notes = {
            note["id"]: (task["id"], note["refs"])
            for task in plan["tasks"]
            for note in task["notes"]
        } | {note["id"]: (None, note["refs"]) for note in plan["notes"]}

        assert notes == {
            "card-layout": ("build", [f"{decision.id}/D1"]),
            "card-photos": ("launch", [f"{import_plan.id}/D2"]),
            "print-view": (None, [f"{import_plan.id}/Q2"]),
        }
        assert _block(session, import_plan, "D2").deferred_to_task_id == "launch"
        assert _block(session, import_plan, "Q2").answer == dsl.DEFERRED

    def test_an_attachment_hangs_on_an_item(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        recipes = _project(session, test_data_service.SLUG)
        attachment = session.scalars(select(Attachment)).one()
        hung = session.scalars(select(ItemAttachment)).one()
        timeline = json.loads(container.view_service().timeline(recipes).text)
        decision = next(
            item
            for item in timeline["items"]
            if item["title"] == "Which layout for a recipe card?"
        )

        assert hung.attachment_id == attachment.id
        assert attachment.source_code is AttachmentSource.FILE
        assert attachment.size == len(container.attachment_store().get(attachment))
        assert decision["attachments"] == [
            {"id": str(attachment.id), "path": "attachments/1/layout-sketches.md"}
        ]
        assert timeline["attachments"][0]["source"] == (
            "example-recipes-1:/work/RecipeBox/notes/layout-sketches.md"
        )

    def test_every_seeded_file_saves_back_clean(
        self, counts: dict[str, int], container: ServiceContainer, session: DbSession
    ) -> None:
        # A record the engine could have produced: the agent saving back each
        # file it reads raises no fault and changes nothing.
        environment = session.get_one(Environment, test_data_service.ENVIRONMENT_ID)
        tree = container.tree_service()
        saved: list[str] = []
        # An archived project's folder is out of the tree.
        for project in session.scalars(
            select(Project).where(Project.archived.is_(False))
        ):
            for path, tree_hash in tree.hashes(project).items():
                if not isinstance(tree.resolve(path), TreeDocument | TreePlan):
                    continue
                answer = container.ingest_service().ingest(
                    path, tree.read(path).content, tree_hash, environment, None
                )
                assert (answer.held, answer.faults, answer.stale, answer.content) == (
                    False,
                    (),
                    False,
                    None,
                ), path
                saved.append(path)

        assert len(saved) == 21

    def test_a_plan_with_a_fault_seeds_nothing(
        self,
        app: Flask,
        session: DbSession,
        container: ServiceContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        assert isinstance(app, App)
        monkeypatch.setattr(
            test_data_service, "TASKS", [("scope", "Agree the scope", "finished")]
        )

        # `cli load-test-data`'s hook: the people, the projects and their
        # documents are written before the plan faults.
        with pytest.raises(InvalidOperationException) as raised:
            load_test_data_hook(app)

        assert raised.value.operation == "seed the plan of project recipe-box"
        assert "`status: finished` is not pending, in_progress or done" in (
            raised.value.cause
        )
        assert (
            session.scalars(select(User).where(User.kind_code == UserKind.PERSON)).all()
            == []
        )
        assert session.scalars(select(Project)).all() == []


class TestLoadHistory:
    @pytest.fixture
    def calls(self, container: ServiceContainer, counts: dict[str, int]) -> int:
        """The seed, then its history."""
        return container.test_data_service().load_history()

    def test_its_places_are_open_projects_of_adas_and_the_seeds_are_left_as_they_were(
        self, session: DbSession, counts: dict[str, int], calls: int
    ) -> None:
        places = []
        for place in HISTORY.places:
            project = _project(session, place.slug)
            members = session.scalars(
                select(User.handle)
                .join(ProjectMember, ProjectMember.user_id == User.id)
                .where(ProjectMember.project_id == project.id)
                .order_by(ProjectMember.id)
            ).all()
            assert (project.state_code, project_name(project)) == (
                ProjectState.OPEN,
                place.name,
            )
            assert members == ["ada", "ben"]
            places.append(project.id)
        seeds = (
            select(func.count()).select_from(Item).where(Item.project_id.not_in(places))
        )

        assert session.scalar(seeds) == counts["items"]

    def test_it_holds_each_kind_of_pilots_session_over_its_weeks_up_to_its_load(
        self, session: DbSession, calls: int
    ) -> None:
        now = session.scalar(select(func.now()))
        assert now is not None
        places = [_project(session, place.slug).id for place in HISTORY.places]
        sessions = session.scalars(
            select(models.Session).where(models.Session.conversation_id.is_not(None))
        ).all()
        named = session.scalars(
            select(Item.title).where(
                Item.kind_code == "work", Item.project_id.in_(places)
            )
        ).all()
        held = session.scalars(select(models.Call.completed_at)).all()

        assert len(held) == calls
        assert {run.kind_code for run in sessions} == {
            "work",
            "job",
            "chat",
            "conversation",
        }
        assert {run.project_id for run in sessions} == set(places)
        assert len(named) == sum(run.kind_code in ("work", "job") for run in sessions)
        assert max(held) < now
        for week in range(1, HISTORY_DAYS // 7 + 1):
            assert any(
                now - timedelta(days=7 * week)
                <= at
                < now - timedelta(days=7 * (week - 1))
                for at in held
            ), week


DECISION_TEXT = """```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


def _spec(**spec: Any) -> InventedProjectCreateSchema:
    spec.setdefault("members", ["ada"])
    return InventedProjectCreateSchema.model_validate(spec)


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


@pytest.fixture
def camp(
    container: ServiceContainer, person: User, environment: Environment
) -> Project:
    """An open project with its session in `environment`."""
    return container.test_data_service().project(
        _spec(name="Camp", environment_id=environment.id)
    )


def _session_of(session: DbSession, project: Project) -> models.Session:
    return session.scalars(
        select(models.Session).where(models.Session.project_id == project.id)
    ).one()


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


class TestSave:
    @pytest.fixture
    def notice(self, container: ServiceContainer, camp: Project) -> Item:
        return container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue and green.\n"
        )

    def test_a_save_with_a_fault_is_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        document = session.get_one(Document, notice.id)
        published = document.published_text

        ingested = container.test_data_service().save(notice.id, "Red.\n")

        assert (ingested.held, [fault.message for fault in ingested.faults]) == (
            True,
            [
                "the item has no title: give it `title` in the front matter"
                " or a first heading"
            ],
        )
        assert container.tree_service().held(camp, document)
        assert (document.published_text, document.ingested_text) == (
            published,
            "Red.\n",
        )

    def test_a_clean_save_is_published_by_the_session(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        text = "---\ntitle: Palette\n---\nRed.\n"

        ingested = container.test_data_service().save(notice.id, text)

        assert (ingested.held, ingested.faults, ingested.stale) == (False, (), False)
        document = session.get_one(Document, notice.id)
        assert document.published_text == text
        version = session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        ).one()
        assert version.session_id == _session_of(session, camp).id

    def test_saves_are_the_sessions_turns_one_turn_until_its_end(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        """A save is its session's in its turn (design 1 §7): the first opens
        a Turn in flight, the next lands in it."""
        service = container.test_data_service()
        run = _session_of(session, camp)
        before = run.turns

        service.save(notice.id, "Red.\n")
        service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")

        turns = session.scalars(
            select(Turn).where(Turn.session_id == run.id).order_by(Turn.seq)
        ).all()
        assert [turn.ended_at for turn in turns][-1:] == [None]
        assert turns[-1].cause_code is TurnCause.BRIEF
        assert sum(turn.ended_at is None for turn in turns) == 1
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            before + 1,
            turns[-1].started_at,
            None,
        )
        assert session.get_one(Document, notice.id).writing_session_id == run.id

    def test_a_save_after_a_held_one_is_on_its_hash(
        self, container: ServiceContainer, notice: Item
    ) -> None:
        service = container.test_data_service()
        service.save(notice.id, "Red.\n")

        ingested = service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")

        assert (ingested.held, ingested.stale) == (False, False)

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().save(item_id, "Red.")

        assert raised.value.message == f"Item {item_id} was not found"

    def test_an_archived_projects_item_is_not_found(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        project = container.test_data_service().project(
            _spec(archived=True, environment_id=environment.id)
        )
        [opening] = _items(session, project)

        with pytest.raises(RecordNotFoundException):
            container.test_data_service().save(opening.id, "Red.")

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())
        [opening] = _items(session, project)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().save(opening.id, "Red.")

        assert raised.value.message == (
            f"Cannot save item {opening.id} because the project has no session: "
            "make it with an environment_id"
        )


class TestEndTurn:
    @pytest.fixture
    def notice(self, container: ServiceContainer, camp: Project) -> Item:
        return container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue and green.\n"
        )

    def test_the_sessions_documents_are_written_no_longer_and_versioned(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        service = container.test_data_service()
        service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")
        document = session.get_one(Document, notice.id)
        assert document.writing_session_id == _session_of(session, camp).id

        service.end_turn(camp.id)

        assert (document.writing_session_id, document.writing_since) == (None, None)
        assert session.execute(
            select(DocumentVersion.cause_code, DocumentVersion.session_id)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        ).all() == [
            (VersionCause.BORN, _session_of(session, camp).id),
            (VersionCause.TURN, _session_of(session, camp).id),
        ]

    def test_its_turn_ends_and_the_next_save_opens_another(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        service = container.test_data_service()
        run = _session_of(session, camp)
        service.save(notice.id, "---\ntitle: Palette\n---\nRed.\n")

        service.end_turn(camp.id)
        ended = session.scalars(
            select(Turn).where(Turn.session_id == run.id, Turn.ended_at.is_(None))
        ).all()
        service.save(notice.id, "---\ntitle: Palette\n---\nGreen.\n")

        assert ended == []
        assert run.turn_ended_at is None
        assert session.get_one(Document, notice.id).writing_session_id == run.id

    def test_a_turn_that_saved_nothing_cuts_no_version(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        container.test_data_service().end_turn(camp.id)

        assert session.scalars(
            select(DocumentVersion.cause_code).where(
                DocumentVersion.document_id == notice.id
            )
        ).all() == [VersionCause.BORN]

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().end_turn(project_id)

        assert raised.value.message == f"Project {project_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().end_turn(project.id)

        assert raised.value.message == (
            f"Cannot end a turn of project {project.id} because the project has no "
            "session: make it with an environment_id"
        )


@pytest.mark.parametrize("role", list(DocumentRole))
class TestSaveProjectDocument:
    def _document(
        self, session: DbSession, project: Project, role: DocumentRole
    ) -> Document:
        return session.scalars(
            select(Document).where(
                Document.project_id == project.id, Document.role_code == role
            )
        ).one()

    def test_a_clean_save_is_published_by_the_session(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        role: DocumentRole,
    ) -> None:
        ingested = container.test_data_service().save_project_document(
            camp.id, role, "# Camp\n\nTwo tents.\n"
        )

        assert (ingested.held, ingested.faults, ingested.stale) == (False, (), False)
        document = self._document(session, camp, role)
        assert document.published_text == "# Camp\n\nTwo tents.\n"
        assert document.writing_session_id == _session_of(session, camp).id

    def test_a_save_with_a_fault_is_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        role: DocumentRole,
    ) -> None:
        document = self._document(session, camp, role)
        published = document.published_text

        ingested = container.test_data_service().save_project_document(
            camp.id, role, "# Camp\n\n```decision id=D1\nnope: 1\n```\n"
        )

        assert ingested.held
        assert container.tree_service().held(camp, document)
        assert document.published_text == published

    def test_an_unknown_project_is_not_found(
        self, container: ServiceContainer, role: DocumentRole
    ) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().save_project_document(
                project_id, role, "# Camp\n"
            )

        assert raised.value.message == f"Project {project_id} was not found"

    def test_an_archived_projects_document_is_not_found(
        self,
        container: ServiceContainer,
        person: User,
        environment: Environment,
        role: DocumentRole,
    ) -> None:
        project = container.test_data_service().project(
            _spec(archived=True, environment_id=environment.id)
        )

        with pytest.raises(RecordNotFoundException):
            container.test_data_service().save_project_document(
                project.id, role, "# Camp\n"
            )

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, person: User, role: DocumentRole
    ) -> None:
        project = container.test_data_service().project(_spec())

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().save_project_document(
                project.id, role, "# Camp\n"
            )

        assert raised.value.message == (
            f"Cannot save the {role.value} of project {project.id} because the "
            "project has no session: make it with an environment_id"
        )


@pytest.mark.parametrize("role", [DocumentRole.HANDBOOK, DocumentRole.JOURNAL])
def test_a_drafts_handbook_and_journal_are_not_found(
    container: ServiceContainer,
    person: User,
    environment: Environment,
    role: DocumentRole,
) -> None:
    project = container.test_data_service().project(
        _spec(state="draft", environment_id=environment.id)
    )

    with pytest.raises(RecordNotFoundException) as raised:
        container.test_data_service().save_project_document(
            project.id, role, "# Camp\n"
        )

    assert raised.value.message == (
        f"{role.value.capitalize()} of project {project.id} was not found"
    )


SETTLED_WHOLE = """```decision id=D1
proposal: Cook on the fire.
answer: Agree
by: agent
at: 2026-10-20T09:00:00Z
```

```question id=Q1
default: Two nights
answer: deferred
by: agent
at: 2026-10-20T09:01:00Z
to: plan
```
"""


class TestMarkDone:
    def test_pilot_marks_a_document_it_settled_whole_done(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.item(camp.id, "document", "Camp plan", SETTLED_WHOLE)

        service.mark_done(item.id)

        assert (item.done_cause_code, item.done_by_user_id) == (
            "settled",
            _user(session, "agent").id,
        )
        assert session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == item.id)
            .order_by(DocumentVersion.number)
        ).all() == [VersionCause.BORN, VersionCause.DONE]

    def test_a_document_with_a_block_unanswered_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.item(
            camp.id,
            "document",
            "Camp plan",
            SETTLED_WHOLE.replace("answer: Agree\nby: agent\n", "").replace(
                "at: 2026-10-20T09:00:00Z\n", ""
            ),
        )

        with pytest.raises(InvalidOperationException) as raised:
            service.mark_done(item.id)

        assert raised.value.cause == (
            "Pilot marks done only a document it settled whole, and these blocks "
            "are unanswered: D1"
        )
        assert item.done_at is None

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().mark_done(item_id)

        assert raised.value.message == f"Item {item_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())
        [opening] = _items(session, project)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().mark_done(opening.id)

        assert raised.value.message == (
            f"Cannot mark item {opening.id} done because the project has no "
            "session: make it with an environment_id"
        )


def _file(filename: str, content: bytes, content_type: str = "text/markdown") -> Any:
    return InventedFileSchema.model_validate(
        {
            "title": "Sketch",
            "filename": filename,
            "content_type": content_type,
            "content": base64.b64encode(content).decode(),
        }
    )


def _hung(session: DbSession, item: Item) -> list[tuple[int, int, str]]:
    """The item's attachments in order: position, batch and filename."""
    return [
        (position, batch, filename)
        for position, batch, filename in session.execute(
            select(ItemAttachment.position, Attachment.batch, Attachment.filename)
            .join(Attachment, Attachment.id == ItemAttachment.attachment_id)
            .where(ItemAttachment.item_id == item.id)
            .order_by(ItemAttachment.position)
        )
    ]


class TestAttach:
    @pytest.fixture
    def notice(self, container: ServiceContainer, camp: Project) -> Item:
        return container.test_data_service().item(
            camp.id, "notice", "Palette", "Blue and green.\n"
        )

    def test_the_projects_session_copies_them_through_the_store(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
        environment: Environment,
    ) -> None:
        [attachment] = container.test_data_service().attach(
            notice.id, [_file("sketch.png", b"\x89PNG", "image/png")]
        )

        project_session = _session_of(session, camp)
        assert (
            attachment.title,
            attachment.filename,
            attachment.content_type,
            attachment.size,
            attachment.sha256,
            attachment.source_code,
            attachment.source_environment_id,
            attachment.source_path,
            attachment.created_by_session_id,
        ) == (
            "Sketch",
            "sketch.png",
            "image/png",
            4,
            hashlib.sha256(b"\x89PNG").hexdigest(),
            AttachmentSource.FILE,
            environment.id,
            f"{project_session.cwd}/sketch.png",
            project_session.id,
        )
        assert container.attachment_store().get(attachment) == b"\x89PNG"

    def test_one_call_is_one_batch_the_projects_next_after_the_items_own(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        notice: Item,
    ) -> None:
        service = container.test_data_service()
        other = service.item(camp.id, "notice", "Tents", "Dome.\n")

        service.attach(notice.id, [_file("a.md", b"A"), _file("b.md", b"B")])
        service.attach(notice.id, [_file("a.md", b"C")])
        service.attach(other.id, [_file("c.md", b"D")])

        assert _hung(session, notice) == [
            (1, 1, "a.md"),
            (2, 1, "b.md"),
            (3, 2, "a.md"),
        ]
        assert _hung(session, other) == [(1, 3, "c.md")]

    def test_the_stores_tree_holds_them_and_the_timeline_lists_them(
        self, container: ServiceContainer, camp: Project, notice: Item
    ) -> None:
        [attachment] = container.test_data_service().attach(
            notice.id, [_file("sketch.md", b"# Sketch\n")]
        )

        path = f"{camp.slug}/attachments/1/sketch.md"
        assert container.tree_service().read(path) == TreeFile(
            b"# Sketch\n", hashlib.sha256(b"# Sketch\n").hexdigest()
        )
        timeline = json.loads(container.view_service().timeline(camp).text)
        [item] = [entry for entry in timeline["items"] if entry["title"] == "Palette"]
        assert item["attachments"] == [
            {"id": str(attachment.id), "path": "attachments/1/sketch.md"}
        ]

    def test_their_paths_and_the_timeline_move_after_the_commit(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        person: User,
        environment: Environment,
    ) -> None:
        with scoped_session(container):
            service = container.test_data_service()
            project = service.project(_spec(name="Camp", environment_id=environment.id))
            notice = service.item(project.id, "notice", "Palette", "Blue.\n")
            attachments = service.attach(
                notice.id, [_file("a.md", b"A"), _file("b.md", b"B")]
            )
            moved = [
                TreeHashMoved(
                    f"{project.slug}/attachments/1/{attachment.filename}",
                    attachment.sha256,
                )
                for attachment in attachments
            ] + [
                TreeHashMoved(
                    f"{project.slug}/timeline.json",
                    container.view_service().timeline(project).hash,
                ),
                ProjectChanged(project.id),
            ]
            assert engine_events == []

        assert [event for event in moved if event not in engine_events] == []

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        item_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().attach(item_id, [_file("a.md", b"A")])

        assert raised.value.message == f"Item {item_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())
        [opening] = _items(session, project)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach(opening.id, [_file("a.md", b"A")])

        assert raised.value.message == (
            f"Cannot attach files to item {opening.id} because the project has no "
            "session: make it with an environment_id"
        )
        assert session.scalars(select(Attachment)).all() == []

    def test_a_file_over_16_mib_is_refused_and_none_kept(
        self, container: ServiceContainer, session: DbSession, notice: Item
    ) -> None:
        over = 16 * 1024 * 1024 + 1

        with pytest.raises(ValidationException) as raised:
            container.test_data_service().attach(
                notice.id, [_file("a.md", b"A"), _file("big.bin", bytes(over))]
            )

        assert raised.value.message == (
            f"big.bin is {over} bytes, over the 16777216-byte cap"
        )
        assert session.scalars(select(Attachment)).all() == []


class TestAttachToDraft:
    def test_the_drafts_session_copies_them_in_one_batch_hung_on_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        service = container.test_data_service()
        draft = service.project(_spec(state="draft", environment_id=environment.id))

        first = service.attach_to_draft(
            draft.id, [_file("a.md", b"A"), _file("b.png", b"B", "image/png")]
        )
        [second] = service.attach_to_draft(draft.id, [_file("a.md", b"C")])

        project_session = _session_of(session, draft)
        assert [
            (attachment.batch, attachment.filename, attachment.source_path)
            for attachment in [*first, second]
        ] == [
            (1, "a.md", f"{project_session.cwd}/a.md"),
            (1, "b.png", f"{project_session.cwd}/b.png"),
            (2, "a.md", f"{project_session.cwd}/a.md"),
        ]
        assert session.scalars(select(ItemAttachment)).all() == []
        assert container.tree_service().read(
            f"draft-{draft.number}/attachments/2/a.md"
        ) == TreeFile(b"C", hashlib.sha256(b"C").hexdigest())

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().attach_to_draft(
                project_id, [_file("a.md", b"A")]
            )

        assert raised.value.message == f"Project {project_id} was not found"

    def test_a_project_past_its_draft_is_refused(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach_to_draft(
                camp.id, [_file("a.md", b"A")]
            )

        assert raised.value.message == (
            f"Cannot attach files to the draft of project {camp.id} because the"
            " project is no draft: a file hangs on nothing in one"
        )
        assert session.scalars(select(Attachment)).all() == []

    def test_a_draft_without_a_session_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = container.test_data_service().project(_spec(state="draft"))

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach_to_draft(
                draft.id, [_file("a.md", b"A")]
            )

        assert raised.value.message.endswith(
            "because the project has no session: make it with an environment_id"
        )


REGISTERED = "/work/Camp/docs/refinement.md"


class TestRegisterDocument:
    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session running in an environment the fake holds,
        where its worker wrote the document's file."""
        fake_controller.add_environment(environment.id, status="running")
        fake_controller.put_file(environment.id, REGISTERED, b"# Two sites\n")
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        return run

    def test_the_work_items_session_registers_it_as_its_worker_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        service = container.test_data_service()

        registration = service.register_document(work_item.id, REGISTERED, None)

        assert registration.minted
        item = registration.item
        assert (item.kind_code, item.created_by_session_id) == ("review", work_item.id)
        document = session.get_one(Document, item.id)
        assert (document.source_environment_id, document.source_path) == (
            work_item.environment_id,
            REGISTERED,
        )
        again = service.register_document(work_item.id, REGISTERED, None)
        assert (again.item.id, again.minted) == (item.id, False)

    def test_an_item_that_is_no_work_item_is_not_found(
        self, container: ServiceContainer, item: Item
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().register_document(item.id, REGISTERED, None)

    def test_a_work_item_with_no_environment_yet_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.environment_id = None
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().register_document(
                work_item.id, REGISTERED, None
            )

        assert raised.value.cause == f"work item {work_item.id} has no environment yet"

    def test_a_file_that_cannot_be_registered_is_refused(
        self, container: ServiceContainer, work_item: models.Session
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().register_document(
                work_item.id, "/work/Camp/missing.md", None
            )

        assert raised.value.cause.startswith("the controller answered 404")

    def test_a_tool_use_id_names_the_effect_in_the_turn_in_flight(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        session.add(
            Turn(
                session_id=work_item.id,
                seq=1,
                message="Build the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()

        container.test_data_service().register_document(
            work_item.id, REGISTERED, "toolu_01"
        )

        [record] = read_records(session, work_item.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01"


SURVEY = "/work/Camp/docs/survey.md"


class TestAttachAsWorker:
    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session running in an environment the fake holds,
        its brief in flight, where its worker wrote a file."""
        fake_controller.add_environment(environment.id, status="running")
        fake_controller.put_file(environment.id, SURVEY, b"# Sites\n")
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Build the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()
        return run

    def test_the_file_is_attached_as_the_worker_attaches_it_with_its_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        [attachment] = container.test_data_service().attach_as_worker(
            work_item.id, SURVEY, None, "toolu_01"
        )

        assert (attachment.source_path, attachment.title) == (SURVEY, "Sites")
        assert session.scalars(
            select(ItemAttachment.item_id).where(
                ItemAttachment.attachment_id == attachment.id
            )
        ).all() == [work_item.id]
        [record] = read_records(session, work_item.id, limit=10)
        assert record.record.payload == {
            "type": "effect",
            "toolUseId": "toolu_01",
            "effect": {
                "verb": "Attached",
                "label": "Sites",
                "itemId": str(work_item.id),
            },
        }

    def test_an_item_that_is_no_work_item_is_not_found(
        self, container: ServiceContainer, item: Item
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().attach_as_worker(item.id, SURVEY, None, None)

    def test_a_work_item_with_no_environment_yet_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.environment_id = None
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().attach_as_worker(
                work_item.id, SURVEY, None, None
            )

        assert raised.value.cause == f"work item {work_item.id} has no environment yet"


class TestSetProgress:
    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        return run

    def test_the_list_is_replaced_as_the_worker_replaces_it_and_moves_its_work(
        self,
        container: ServiceContainer,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        steps = [
            ProgressStepRequestSchema(code="P1.code", label="P1 · code", state=None),
            ProgressStepRequestSchema(
                code="test", label="Test", state=ProgressState.ACTIVE
            ),
        ]

        with scoped_session(container):
            listed = container.test_data_service().set_progress(work_item.id, steps)

        assert [(step.code, step.position, step.state_code) for step in listed] == [
            ("P1.code", 1, ProgressState.PENDING),
            ("test", 2, ProgressState.ACTIVE),
        ]
        assert engine_events == [WorkMoved(project.id, work_item.id)]

    def test_an_item_that_is_no_work_item_is_not_found(
        self, container: ServiceContainer, item: Item
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().set_progress(item.id, [])

    def test_a_work_item_with_no_environment_yet_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.environment_id = None
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().set_progress(work_item.id, [])

        assert raised.value.cause == f"work item {work_item.id} has no environment yet"

    def test_a_session_with_no_turn_running_is_refused_and_lists_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        work_item.state_code = SessionState.IDLE
        session.flush()
        step = ProgressStepRequestSchema(code="test", label="Test", state=None)

        with pytest.raises(AuthorizationException):
            container.test_data_service().set_progress(work_item.id, [step])

        assert session.scalars(select(ProgressStep)).all() == []


QUESTIONED = "```question id=Q1\n```\n\n```question id=Q2\n```\n"


class TestRegisterDebriefAndWriteNotable:
    """A work item's debrief with the loop's figures, and Pilot's lines on
    it, each as its call stores it (DB 635, 636)."""

    ENTRY = DebriefEntryRequestSchema(
        section="P1 · The client", round=1, role="code-writer", duration=540
    )

    @pytest.fixture
    def work_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo="example/Camp"
        )
        return run

    def test_the_debrief_is_stored_with_its_figures_as_the_worker_stores_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        stored = container.test_data_service().register_debrief(
            work_item.id,
            DEBRIEF,
            [self.ENTRY],
            subject="Slice 4",
            completes=False,
            figures=FIGURES,
        )

        assert [(entry.position, entry.role) for entry in stored] == [
            (1, "code-writer")
        ]
        work = session.get_one(Work, work_item.id)
        assert (
            work.debrief,
            work.debrief_subject,
            work.debrief_completes,
            work.debrief_figures,
        ) == (DEBRIEF, "Slice 4", False, FIGURES)

    def test_pilots_lines_are_written_and_replaced_with_no_pass(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        service = container.test_data_service()
        service.register_debrief(work_item.id, DEBRIEF, [self.ENTRY])
        sessions = session.scalars(select(models.Session.id)).all()

        first = service.write_notable(work_item.id, "Its first stop.")
        second = service.write_notable(work_item.id, "A second stop.")

        assert (first, second) == ("written", "replaced")
        assert session.get_one(Work, work_item.id).debrief_notable == "A second stop."
        assert session.scalars(select(models.Session.id)).all() == sessions

    def test_lines_on_a_work_item_with_no_debrief_or_on_no_work_item_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        work_item: models.Session,
    ) -> None:
        service = container.test_data_service()

        with pytest.raises(InvalidOperationException) as refused:
            service.write_notable(work_item.id, "Its first stop.")
        with pytest.raises(RecordNotFoundException):
            service.write_notable(uuid.uuid4(), "Its first stop.")

        assert refused.value.cause == "it gave no debrief"
        assert session.get_one(Work, work_item.id).debrief_notable is None


class TestAskWriter:
    @pytest.fixture
    def document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> Item:
        """A document a worker registered, read at its run's end."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        documents = container.document_service()
        item = documents.register(project, run, REGISTERED).item
        documents.publish_read(session.get_one(Document, item.id), QUESTIONED, run.id)
        return item

    def test_the_questions_are_asked_in_one_ended_turn_of_a_job_placed_for_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        document: Item,
    ) -> None:
        asked = container.test_data_service().ask_writer(
            document.id,
            [
                InventedWriterQuestionSchema(block="Q2", question="Which lake?"),
                InventedWriterQuestionSchema(block="Q1", question="Which site?"),
            ],
        )

        assert asked == ["Q1", "Q2"]
        [job] = session.scalars(
            select(models.Session).where(models.Session.kind_code == "job")
        )
        assert (job.project_id, job.state_code, job.environment_id) == (
            project.id,
            SessionState.IDLE,
            None,
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == job.id))
        assert (turn.author_user_id, turn.ended_at) == (None, turn.started_at)
        assert turn.cause_code is TurnCause.BRIEF
        assert [
            (question.turn_id, question.question)
            for question in session.scalars(
                select(WriterQuestion).order_by(WriterQuestion.id)
            )
        ] == [(turn.id, "Which lake?"), (turn.id, "Which site?")]

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().ask_writer(
                uuid.uuid4(),
                [InventedWriterQuestionSchema(block="Q1", question="Which?")],
            )

    def test_a_block_the_pass_may_not_ask_about_is_refused(
        self,
        container: ServiceContainer,
        person: User,
        document: Item,
    ) -> None:
        container.record_service().answer(
            container.db_session().get_one(Document, document.id), "Q1", person, "Here"
        )

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().ask_writer(
                document.id,
                [InventedWriterQuestionSchema(block="Q1", question="Which?")],
            )

        assert raised.value.cause == "block Q1 is answered"


class TestClarify:
    @pytest.fixture(autouse=True)
    def _no_callbacks(self) -> Iterator[None]:
        clear_after_commit_callbacks()
        yield
        clear_after_commit_callbacks()

    @pytest.fixture
    def starts(
        self, container: ServiceContainer, supervise: Supervise
    ) -> Iterator[None]:
        """The start a run with no reply is placed through, its loops never
        run."""
        container.session_start_service.override(
            providers.Object(configured_starts(container, supervise))
        )
        try:
            yield
        finally:
            container.session_start_service.reset_override()

    @pytest.fixture
    def document(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> Item:
        """A document a worker's run registered, read at its run's end."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            conversation_id="conv-camp",
            cwd="/work/Camp",
            agent="writer",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Writing the refinement", repo="example/Camp"
        )
        documents = container.document_service()
        item = documents.register(project, run, REGISTERED).item
        documents.publish_read(session.get_one(Document, item.id), QUESTIONED, run.id)
        return item

    def test_the_passs_run_is_placed_on_the_writers_conversation_with_the_reply(
        self,
        session: DbSession,
        container: ServiceContainer,
        environment: Environment,
        document: Item,
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q2", question="Which lake?")],
        )

        run = service.clarify(document.id, "## Q2\nLake Ilm.")

        [clarification] = session.scalars(select(ClarificationRun))
        assert (clarification.id, clarification.reply) == (run.id, "## Q2\nLake Ilm.")
        assert clarification.replied_at is not None
        asking = session.get_one(Work, clarification.pass_id)
        assert (asking.trigger_code, asking.trigger_item_id) == (
            WorkTrigger.WORKER_TURN_ENDED,
            document.created_by_session_id,
        )
        assert session.get_one(Item, asking.id).done_at is not None
        assert (
            run.kind_code,
            run.environment_id,
            run.conversation_id,
            run.agent,
            run.state_code,
        ) == ("work", environment.id, "conv-camp", "writer", SessionState.IDLE)
        item = session.get_one(Item, run.id)
        assert (item.title, item.done_at) == (
            "Clarify refinement.md",
            clarification.replied_at,
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == run.id))
        assert turn.message.startswith(f"Pilot asks about {REGISTERED}:\n- Q2: Which")
        assert turn.cause_code is TurnCause.CLARIFICATION
        assert session.get_one(Work, run.id).repo == "example/Camp"

    def test_an_unknown_item_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().clarify(uuid.uuid4(), "Lake Ilm.")

    def test_a_document_whose_writer_was_asked_nothing_is_refused(
        self, container: ServiceContainer, document: Item
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().clarify(document.id, "Lake Ilm.")

        assert raised.value.cause == "its writer was asked nothing"

    def test_a_pass_with_its_run_already_is_refused(
        self, container: ServiceContainer, document: Item
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q1", question="Which site?")],
        )
        service.clarify(document.id, "The north shore.")

        with pytest.raises(InvalidOperationException) as raised:
            service.clarify(document.id, "The south shore.")

        assert raised.value.cause == (
            "the pass that asked has its clarification run already"
        )

    @pytest.mark.usefixtures("starts")
    def test_with_no_reply_the_passs_run_is_placed_to_start_through_the_gate(
        self,
        session: DbSession,
        container: ServiceContainer,
        environment: Environment,
        document: Item,
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q2", question="Which lake?")],
        )

        run = service.clarify(document.id, None)

        [clarification] = session.scalars(select(ClarificationRun))
        assert (clarification.id, clarification.reply, clarification.replied_at) == (
            run.id,
            None,
            None,
        )
        assert session.get_one(Item, clarification.pass_id).done_at is not None
        assert (run.environment_id, run.conversation_id, run.state_code) == (
            environment.id,
            "conv-camp",
            SessionState.STARTING,
        )
        item = session.get_one(Item, run.id)
        assert (item.title, item.done_at) == ("Clarify refinement.md", None)
        [turn] = session.scalars(select(Turn).where(Turn.session_id == run.id))
        assert turn.cause_code is TurnCause.CLARIFICATION
        assert (
            turn.message.startswith(f"Pilot asks about {REGISTERED}:"),
            turn.ended_at,
        ) == (
            True,
            None,
        )

    @pytest.mark.usefixtures("starts")
    def test_with_no_reply_an_archived_project_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        document: Item,
    ) -> None:
        service = container.test_data_service()
        service.ask_writer(
            document.id,
            [InventedWriterQuestionSchema(block="Q2", question="Which lake?")],
        )
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            service.clarify(document.id, None)

        assert raised.value.cause == "its project is archived"


def _chat_in_flight(
    container: ServiceContainer, camp: Project, person: User
) -> tuple[models.Session, ChatWriter]:
    """The project's chat open, a message of `person`'s in flight."""
    session = container.db_session()
    chat = open_chat(session, camp)
    writer = ChatWriter(session, container.session_record_service(), chat)
    writer.message(person, "The dome.")
    chat.state_code = SessionState.RUNNING
    session.flush()
    return chat, writer


class TestAnswerInChat:
    def test_the_answer_is_recorded_through_the_chat_its_effect_in_the_turn_in_flight(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        item = container.test_data_service().item(
            camp.id, "decision", "Which tent?", DECISION_TEXT
        )
        chat, writer = _chat_in_flight(container, camp, person)

        line = container.test_data_service().answer_in_chat(
            camp.id,
            f"{item.id}/D1",
            "Dome",
            "ada",
            note="It stands up in five minutes.",
            to=None,
            tool_use_id="toolu_01",
        )

        assert (line.verb, line.label, line.block_id) == (
            "Answered",
            "D1 · Which tent?",
            f"{item.id}/D1",
        )
        block = _block(session, item, "D1")
        assert block.via_code == AnswerChannel.CHAT
        [effect] = session.scalars(select(Effect).where(Effect.block_id == block.id))
        assert writer.turn is not None
        assert effect.turn_id == writer.turn.id
        [record] = [
            stored.record
            for stored in read_records(session, chat.id, limit=10)
            if stored.record.kind_code == "server"
        ]
        assert (effect.record_id, record.payload["toolUseId"]) == (
            record.id,
            "toolu_01",
        )

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().answer_in_chat(
                uuid.uuid4(),
                "x/D1",
                "Dome",
                "ada",
                note=None,
                to=None,
                tool_use_id=None,
            )

    def test_a_project_with_no_chat_open_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().answer_in_chat(
                camp.id, "x/D1", "Dome", "ada", note=None, to=None, tool_use_id=None
            )

        assert raised.value.cause == "the project has no chat open"

    def test_a_chat_with_no_turn_in_flight_is_refused(
        self, container: ServiceContainer, camp: Project, person: User
    ) -> None:
        chat, _ = _chat_in_flight(container, camp, person)
        chat.state_code = SessionState.IDLE

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().answer_in_chat(
                camp.id, "x/D1", "Dome", "ada", note=None, to=None, tool_use_id=None
            )

        assert raised.value.cause == "its chat has no turn in flight"


class TestCancelInChat:
    def test_the_ask_is_called_off_through_the_chat_its_effect_in_the_turn_in_flight(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        item = container.test_data_service().item(
            camp.id, "decision", "Which tent?", DECISION_TEXT, by_pilot=True
        )
        chat, writer = _chat_in_flight(container, camp, person)

        line = container.test_data_service().cancel_in_chat(
            camp.id, item.id, "ada", tool_use_id="toolu_01"
        )

        assert (line.verb, line.label, line.item_id) == (
            "Cancelled",
            "Which tent?",
            item.id,
        )
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        [effect] = session.scalars(select(Effect).where(Effect.item_id == item.id))
        assert writer.turn is not None
        assert effect.turn_id == writer.turn.id

    def test_a_project_with_no_chat_open_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().cancel_in_chat(
                camp.id, uuid.uuid4(), "ada", tool_use_id=None
            )

        assert raised.value.cause == "the project has no chat open"


class TestStopInChat:
    def _stopped_work(
        self, session: DbSession, container: ServiceContainer, camp: Project
    ) -> models.Session:
        now = datetime.now(UTC)
        run = models.Session(
            project_id=camp.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.STOPPED,
            turns=1,
            turn_started_at=now,
            turn_ended_at=now,
        )
        session.add(run)
        session.flush()
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Go.",
                started_at=now,
                ended_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        container.record_service().place_work(camp, run, "Pitching the tent")
        return run

    def test_with_a_reason_the_work_item_is_closed_through_the_chat_its_effect_in_the_turn_in_flight(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        run = self._stopped_work(session, container, camp)
        chat, writer = _chat_in_flight(container, camp, person)

        line = container.test_data_service().stop_in_chat(
            camp.id, run.id, reason="Replaced by another", tool_use_id="toolu_01"
        )

        assert (line.verb, line.label, line.item_id) == (
            "Closed",
            "Pitching the tent",
            run.id,
        )
        assert session.get_one(Item, run.id).done_cause_code == "cancelled"
        assert session.get_one(Work, run.id).done_note == "Replaced by another"
        [effect] = session.scalars(select(Effect).where(Effect.item_id == run.id))
        assert writer.turn is not None
        assert effect.turn_id == writer.turn.id

    def test_without_one_a_stop_the_record_refuses_is_refused(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        run = self._stopped_work(session, container, camp)
        _chat_in_flight(container, camp, person)

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().stop_in_chat(
                camp.id, run.id, reason=None, tool_use_id=None
            )

        assert raised.value.cause == "it is stopped already"

    def test_a_project_with_no_chat_open_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().stop_in_chat(
                camp.id, uuid.uuid4(), reason="Replaced", tool_use_id=None
            )

        assert raised.value.cause == "the project has no chat open"


class TestFinishInChat:
    def test_with_archive_the_chats_brain_finishes_and_the_turns_author_archives(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        chat, _ = _chat_in_flight(container, camp, person)
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()

        line = container.test_data_service().finish_in_chat(
            camp.id, archive=True, tool_use_id="toolu_01"
        )
        clear_after_commit_callbacks()

        assert (line.verb, line.label) == ("Finished and archived", "Camp")
        assert (camp.state_code, camp.archived) == (ProjectState.FINISHED, True)
        assert _transitions(session, camp)[-2:] == [
            (TransitionKind.FINISHED, pilot.id),
            (TransitionKind.ARCHIVED, person.id),
        ]
        [record] = [
            stored.record
            for stored in read_records(session, chat.id, limit=10)
            if stored.record.kind_code == "server"
        ]
        assert record.payload["toolUseId"] == "toolu_01"

    def test_without_it_the_project_is_finished_and_not_archived(
        self,
        container: ServiceContainer,
        session: DbSession,
        camp: Project,
        person: User,
    ) -> None:
        _chat_in_flight(container, camp, person)

        line = container.test_data_service().finish_in_chat(
            camp.id, archive=False, tool_use_id=None
        )
        clear_after_commit_callbacks()

        assert (line.verb, line.label) == ("Finished", "Camp")
        assert (camp.state_code, camp.archived) == (ProjectState.FINISHED, False)
        assert _transitions(session, camp)[-1][0] == TransitionKind.FINISHED

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        with pytest.raises(RecordNotFoundException):
            container.test_data_service().finish_in_chat(
                uuid.uuid4(), archive=True, tool_use_id=None
            )

    def test_a_project_with_no_chat_open_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().finish_in_chat(
                camp.id, archive=True, tool_use_id=None
            )

        assert raised.value.cause == "the project has no chat open"
        assert camp.state_code == ProjectState.OPEN

    def test_a_chat_with_no_turn_in_flight_is_refused(
        self, container: ServiceContainer, camp: Project, person: User
    ) -> None:
        chat, _ = _chat_in_flight(container, camp, person)
        chat.state_code = SessionState.IDLE

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().finish_in_chat(
                camp.id, archive=True, tool_use_id=None
            )

        assert raised.value.cause == "its chat has no turn in flight"
        assert camp.state_code == ProjectState.OPEN

    def test_a_project_whose_standing_refuses_finish_is_refused(
        self, container: ServiceContainer, camp: Project, person: User
    ) -> None:
        _chat_in_flight(container, camp, person)
        camp.archived = True

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().finish_in_chat(
                camp.id, archive=True, tool_use_id=None
            )

        assert raised.value.cause == (
            "it is archived, and an archived project takes Bring back alone"
        )
        assert camp.state_code == ProjectState.OPEN


def _wait_spec(**spec: Any) -> InventedWaitCreateSchema:
    return InventedWaitCreateSchema.model_validate(
        {
            "kind": "card_wait",
            "title": "SR-4 is done",
            "cards": ["SR-4"],
            "states": ["Done"],
            **spec,
        }
    )


def _timed_spec(due_at: datetime, **spec: Any) -> InventedWaitCreateSchema:
    return InventedWaitCreateSchema.model_validate(
        {"kind": "timed_wait", "title": "ESO refreshes", "due_at": due_at, **spec}
    )


SR_4_DONE = ReportedTransition(
    card="SR-4",
    from_state="In Progress",
    to_state="Done",
    at=datetime(2026, 10, 12, 1, 12, tzinfo=UTC),
    by="pieter",
)


def _wait_run_of(
    container: ServiceContainer,
    session: DbSession,
    camp: Project,
    wait: Item,
    turns: int,
) -> Work:
    """A run of `wait`, briefed once `turns` is past none."""
    job = models.Session(
        project_id=camp.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.RUNNING if turns else SessionState.HELD,
        turns=turns,
    )
    session.add(job)
    session.flush()
    return container.record_service().place_work(
        camp,
        job,
        "Checking the wait",
        trigger=WorkTrigger.WAIT_FIRED,
        trigger_item_id=wait.id,
    )


class TestWait:
    """A wait the project's session adds, as `add_item` adds one."""

    def test_a_card_wait_is_added_by_the_project_s_session_now(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        before = datetime.now(UTC)

        item = container.test_data_service().wait(camp.id, _wait_spec())

        wait = session.get_one(Wait, item.id)
        assert (
            item.kind_code,
            item.title,
            item.seq,
            item.created_by_session_id,
        ) == ("card_wait", "SR-4 is done", 2, _session_of(session, camp).id)
        assert (wait.cards, wait.states, wait.due_at) == (["SR-4"], ["Done"], None)
        session.refresh(item)
        assert item.created_at >= before - timedelta(seconds=5)

    def test_a_timed_wait_placed_before_now_is_due_as_one_added_then(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        now = datetime.now(UTC).replace(microsecond=0)
        placed, due = now - timedelta(minutes=10), now - timedelta(minutes=5)

        item = container.test_data_service().wait(
            camp.id, _timed_spec(due, placed_at=placed)
        )

        assert (item.created_at, session.get_one(Wait, item.id).due_at) == (
            placed,
            due,
        )
        [shown] = [
            entry
            for entry in json.loads(container.view_service().timeline(camp).text)[
                "items"
            ]
            if entry["id"] == str(item.id)
        ]
        assert shown["due_at"] == utc_time(due)
        assert container.wait_service().fire_due() == 1

    def test_a_card_wait_placed_before_now_waits_since_then(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        placed = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=2)

        item = container.test_data_service().wait(camp.id, _wait_spec(placed_at=placed))

        assert item.created_at == placed

    def test_a_placed_at_ahead_or_not_before_the_due_time_is_refused(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        now = datetime.now(UTC).replace(microsecond=0)
        service = container.test_data_service()

        with pytest.raises(InvalidOperationException) as ahead:
            service.wait(camp.id, _wait_spec(placed_at=now + timedelta(minutes=1)))
        with pytest.raises(InvalidOperationException) as after_due:
            service.wait(
                camp.id,
                _timed_spec(
                    now - timedelta(minutes=5), placed_at=now - timedelta(minutes=5)
                ),
            )

        assert ahead.value.cause == "its `placed_at` is ahead"
        assert after_due.value.cause == (
            f"its due time, {utc_time(now - timedelta(minutes=5))}, is not after its"
            f" `placed_at`, {utc_time(now - timedelta(minutes=5))}"
        )
        assert session.scalars(select(Wait)).all() == []

    def test_the_add_s_refusal_reaches_the_caller(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().wait(camp.id, _wait_spec(cards=["sr-4"]))

        assert raised.value.cause.startswith("`sr-4` is no ticket id")

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        project_id = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().wait(project_id, _wait_spec())

        assert raised.value.message == f"Project {project_id} was not found"

    def test_a_project_without_a_session_is_refused(
        self, container: ServiceContainer, person: User
    ) -> None:
        project = container.test_data_service().project(_spec())

        with pytest.raises(InvalidOperationException) as raised:
            container.test_data_service().wait(project.id, _wait_spec())

        assert raised.value.cause == (
            "the project has no session: make it with an environment_id"
        )


class TestWaitRun:
    """A wait's run placed as the batcher places it, past its quiet window."""

    @pytest.fixture(autouse=True)
    def _no_callbacks(self) -> Iterator[None]:
        clear_after_commit_callbacks()
        yield
        clear_after_commit_callbacks()

    @pytest.fixture(autouse=True)
    def starts(
        self, container: ServiceContainer, supervise: Supervise
    ) -> Iterator[None]:
        """The start the run is placed through, its loops never run."""
        container.session_start_service.override(
            providers.Object(configured_starts(container, supervise))
        )
        try:
            yield
        finally:
            container.session_start_service.reset_override()

    def test_a_fired_wait_s_run_is_placed_now(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.wait(camp.id, _wait_spec())
        assert container.wait_service().fire_transition(SR_4_DONE) == 1

        work = service.wait_run(item.id)

        assert (work.trigger_code, work.trigger_item_id) == (
            WorkTrigger.WAIT_FIRED,
            item.id,
        )
        # Through the gate, which nothing holds.
        assert session.get_one(models.Session, work.id).state_code is (
            SessionState.STARTING
        )
        assert session.get_one(Item, work.id).title == 'Checking "SR-4 is done"'

    def test_a_wait_with_no_run_due_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.wait(camp.id, _wait_spec())
        assert container.wait_service().fire_transition(SR_4_DONE) == 1
        service.wait_run(item.id)

        with pytest.raises(InvalidOperationException) as raised:
            service.wait_run(item.id)

        assert raised.value.message == (
            f"Cannot place the run of wait {item.id} because no run of it is due:"
            " it is done, its project is not open, no firing of it is pending, or"
            " a run of it is in flight"
        )

    def test_an_item_that_is_no_wait_is_not_found(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        [opening] = _items(session, camp)

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().wait_run(opening.id)

        assert raised.value.message == f"Wait {opening.id} was not found"


class TestCloseWait:
    """Pilot's `done` on an open wait, as its `mark` closes one."""

    NOTE = "SR-4 read Done at 09:40; the rollout goes on"

    def test_the_wait_s_latest_run_briefed_closes_it_with_its_note(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.wait(camp.id, _wait_spec())
        assert container.wait_service().fire_transition(SR_4_DONE) == 1
        _wait_run_of(container, session, camp, item, 1)
        latest = _wait_run_of(container, session, camp, item, 2)
        _wait_run_of(container, session, camp, item, 0)

        service.close_wait(item.id, self.NOTE)

        assert (
            item.done_cause_code,
            item.done_by_user_id,
            item.consumed_session_id,
            session.get_one(Wait, item.id).done_note,
        ) == ("marked", _user(session, "agent").id, latest.id, self.NOTE)

    def test_with_no_run_briefed_the_project_s_session_closes_it(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.wait(camp.id, _wait_spec())

        service.close_wait(item.id, self.NOTE)

        assert item.consumed_session_id == _session_of(session, camp).id

    def test_a_done_wait_is_refused(
        self, container: ServiceContainer, camp: Project
    ) -> None:
        service = container.test_data_service()
        item = service.wait(camp.id, _wait_spec())
        service.close_wait(item.id, self.NOTE)

        with pytest.raises(InvalidOperationException) as raised:
            service.close_wait(item.id, "Again")

        assert raised.value.cause == "the item is done"

    def test_an_item_that_is_no_wait_is_not_found(
        self, container: ServiceContainer, session: DbSession, camp: Project
    ) -> None:
        [opening] = _items(session, camp)

        with pytest.raises(RecordNotFoundException) as raised:
            container.test_data_service().close_wait(opening.id, self.NOTE)

        assert raised.value.message == f"Wait {opening.id} was not found"
