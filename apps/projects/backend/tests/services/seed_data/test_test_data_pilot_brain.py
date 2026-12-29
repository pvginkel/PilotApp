"""Pilot's acts a spec makes through `/api/projects/testing/` (TEST-6, D027): the
brain's acts in a project's chat, and the brain's waits, their runs and their close."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.views import utc_time
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Effect, Item, Project, Turn, User, Wait, Work
from app.models.reference import (
    AnswerChannel,
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.testing_record import InventedWaitCreateSchema
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from app.services.wait_service import ReportedTransition
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.seed_data.support import (
    DECISION_TEXT,
    _block,
    _items,
    _session_of,
    _spec,
    _transitions,
    _user,
)
from tests.support.chats import ChatWriter, open_chat
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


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
