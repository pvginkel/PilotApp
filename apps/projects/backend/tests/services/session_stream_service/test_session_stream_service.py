"""The hub: a Session's live frames on its channel at Core (design 2 §11.1, §11.3),
heard as they are sent. What a page gets of them from a real Core is in
`test_session_channel.py`."""

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from queue import Queue
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import event, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import Environment, Project, Turn
from app.models.reference import RecordKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.session_record_service import (
    SessionRecordService,
    read_records,
    to_record_schema,
)
from app.services.session_stream_service import SessionStreamService, session_channel
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_stream_service.support import frames, write
from tests.support.dashboard import commit_record
from tests.support.heard import Heard, hearing, hearing_sessions
from tests.support.session_lines import block_start
from tests.support.statements import sent
from tests.support.supervisor import WAIT_SECONDS


def seqs(payloads: list[dict[str, Any]]) -> list[int]:
    return [p["data"]["seq"] for p in payloads if p["frame"] == "record"]


def frames_data(
    container: ServiceContainer, run: models.Session, seq: int
) -> dict[str, Any]:
    """The record's `data`, as the records route's page has it."""
    [stored] = read_records(container.db_session(), run.id, after=seq - 1, limit=1)
    return to_record_schema(stored).model_dump(mode="json")


class TestARecord:
    def test_goes_out_in_its_wire_shape(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        write(container, project_session, "Starting Example-1…")

        [payload] = frames(heard)
        assert payload["session"] == str(project_session.id)
        assert payload["frame"] == "record"
        data = payload["data"]
        assert data["seq"] == 1
        assert data["kind"] == "server"
        assert data["turn"] is None
        assert data["payload"] == {"text": "Starting Example-1…"}
        assert datetime.fromisoformat(data["at"]).tzinfo is not None

    def test_goes_on_no_other_sessions_channel(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        other = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="chat",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(other)
        session.flush()
        write(container, other, "Elsewhere")

        assert frames(heard) == []


class TestTheCommit:
    """A page never hears of a record before its transaction commits (§10)."""

    def test_no_frame_before_the_commit(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Pending"}
            )
            assert frames(heard) == []

        assert seqs(frames(heard)) == [1]

    def test_no_frame_for_a_rollback(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        with pytest.raises(RuntimeError), scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Lost"}
            )
            raise RuntimeError("the transaction fails")

        assert frames(heard) == []

    def test_a_transactions_records_go_out_in_order_on_its_one_wake(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container):
            records: SessionRecordService = container.session_record_service()
            for n in range(3):
                records.append(project_session.id, RecordKind.SERVER, payload={"n": n})

        assert seqs(frames(heard)) == [1, 2, 3]


def _committed(committed_app: Flask) -> tuple[ServiceContainer, uuid.UUID]:
    """The app's container and its one Session, on a database that commits."""
    container: ServiceContainer = committed_app.container  # type: ignore[attr-defined]
    commit_record(committed_app)
    with scoped_session(container) as db:
        run_id = db.scalars(
            select(models.Session.id).where(models.Session.kind_code == "work")
        ).one()
    return container, run_id


class TestWhileACommitIsUnderWay:
    """No text passes a record that was written before it, whoever wrote it, and
    a record keeps nobody waiting whose commit fails."""

    LINE = block_start()

    @pytest.fixture
    def kept(self, session: DbSession, project_session: models.Session) -> None:
        """A commit of the test's that fails takes back what it wrote, and not the
        Session."""
        session.commit()

    def _written(
        self,
        container: ServiceContainer,
        run: models.Session,
        meanwhile: Callable[[], None],
    ) -> None:
        """A record, and `meanwhile` during its transaction's commit."""
        with scoped_session(container) as db:
            container.session_record_service().append(
                run.id, RecordKind.SERVER, payload={"text": "One"}
            )
            # Written by the commit itself.
            run.error = "Nobody at the tower"
            event.listen(db, "after_flush", lambda *_: meanwhile(), once=True)

    def test_a_text_waits_and_goes_out_behind_the_record(
        self,
        kept: None,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        during: list[Any] = []

        def meanwhile() -> None:
            streams.forward_partial(project_session.id, self.LINE)
            during.extend(frames(heard))

        self._written(container, project_session, meanwhile)

        assert during == []
        record, partial = frames(heard)
        assert seqs([record]) == [1]
        assert (partial["frame"], partial["data"]) == ("partial", self.LINE)

    def test_a_commit_that_fails_lets_the_text_go_and_the_next_record_has_its_number(
        self,
        kept: None,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        def meanwhile() -> None:
            streams.forward_partial(project_session.id, self.LINE)
            raise RuntimeError("the commit fails")

        with pytest.raises(RuntimeError):
            self._written(container, project_session, meanwhile)

        assert [p["frame"] for p in frames(heard)] == ["partial"]
        write(container, project_session, "Another one")
        [record] = frames(heard)
        assert (record["data"]["seq"], record["data"]["payload"]) == (
            1,
            {"text": "Another one"},
        )

    def test_a_wake_that_waits_behind_the_last_record_brings_no_second_end(
        self,
        kept: None,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container) as db:
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Done"}
            )
            project_session.state_code = SessionState.ENDED
            event.listen(
                db,
                "after_flush",
                lambda *_: streams.wake(project_session.id),
                once=True,
            )

        assert [p["frame"] for p in frames(heard)] == ["record", "end"]

    def test_a_record_whose_commit_went_through_goes_out_though_the_block_fails(
        self, committed_app: Flask
    ) -> None:
        """As one of many that a timer closes, each in a commit of its own. The next
        one's transaction has begun, and once it was rolled back the first one's row
        can't be read."""
        container, run_id = _committed(committed_app)

        with (
            hearing_sessions(container, run_id) as heard,
            pytest.raises(RuntimeError),
            scoped_session(container) as db,
        ):
            container.session_record_service().append(
                run_id, RecordKind.SERVER, payload={"text": "Closed"}
            )
            db.commit()
            db.scalar(select(1))
            raise RuntimeError("the next one fails")

        [record] = frames(heard)
        assert (record["data"]["seq"], record["data"]["payload"]) == (
            1,
            {"text": "Closed"},
        )

    def test_a_record_of_a_savepoint_that_was_rolled_back_is_none(
        self,
        kept: None,
        container: ServiceContainer,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container) as db:
            records = container.session_record_service()
            savepoint = db.begin_nested()
            records.append(project_session.id, RecordKind.SERVER, payload={"n": 0})
            savepoint.rollback()
            records.append(project_session.id, RecordKind.SERVER, payload={"n": 1})

        [record] = frames(heard)
        assert (record["data"]["seq"], record["data"]["payload"]) == (1, {"n": 1})

    def test_no_text_passes_a_record_that_another_thread_committed_before_it(
        self, committed_app: Flask
    ) -> None:
        container, run_id = _committed(committed_app)
        streams = container.session_stream_service()
        committed: Queue[int] = Queue()
        texted: Queue[None] = Queue()

        def write_them() -> None:
            for number in (1, 2, 3):
                with scoped_session(container) as db:
                    container.session_record_service().append(
                        run_id, RecordKind.SERVER, payload={"n": number}
                    )

                    # The record is there, and its wake comes behind this.
                    def there(_: Any, number: int = number) -> None:
                        committed.put(number)
                        texted.get(timeout=WAIT_SECONDS)

                    event.listen(db, "after_commit", there)

        writer = threading.Thread(target=write_them)
        with hearing_sessions(container, run_id) as heard:
            writer.start()
            for _ in range(3):
                number = committed.get(timeout=WAIT_SECONDS)
                streams.forward_partial(run_id, block_start(number))
                texted.put(None)
            writer.join(WAIT_SECONDS)

        assert [
            payload["data"]["seq"]
            if payload["frame"] == "record"
            else payload["data"]["uuid"]
            for payload in frames(heard)
        ] == [1, "start-1", 2, "start-2", 3, "start-3"]


class TestWake:
    def test_a_wake_pushes_what_another_writer_committed_and_nothing_twice(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        write(container, project_session, "Here")
        # Another process's writer: committed, and no wake here.
        records: SessionRecordService = container.session_record_service()
        records.append(project_session.id, RecordKind.SERVER, payload={"n": 2})
        records.append(project_session.id, RecordKind.SERVER, payload={"n": 3})
        session.flush()
        clear_after_commit_callbacks()

        streams.wake(project_session.id)
        streams.wake(project_session.id)

        assert seqs(frames(heard)) == [1, 2, 3]

    def test_without_a_core_nothing_is_read_and_nothing_kept(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        project_session: models.Session,
    ) -> None:
        with hearing(container, session_channel(project_session.id)) as heard:
            write(container, project_session, "Unheard")
            with sent(session) as statements:
                streams.wake(project_session.id)
                streams.forward_partial(project_session.id, block_start())

        assert statements.texts == []
        assert heard.events() == []
        assert streams._hubs == {}

    def test_a_record_that_another_process_wrote_is_read_at_the_next(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
    ) -> None:
        write(container, project_session, "Before")
        container.session_record_service().append(
            project_session.id, RecordKind.SERVER, payload={"text": "Elsewhere"}
        )
        session.flush()
        clear_after_commit_callbacks()

        write(container, project_session, "Here")

        assert [p["data"]["payload"]["text"] for p in frames(heard)] == [
            "Before",
            "Elsewhere",
            "Here",
        ]

    @pytest.mark.parametrize("state", [SessionState.ENDED, SessionState.FAILED])
    def test_end_follows_the_last_record_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        with scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Done"}
            )
            project_session.state_code = state
        streams.wake(project_session.id)

        assert frames(heard) == [
            {
                "session": str(project_session.id),
                "frame": "record",
                "data": frames_data(container, project_session, 1),
            },
            {"session": str(project_session.id), "frame": "end"},
        ]

    @pytest.mark.parametrize(
        "state",
        [SessionState.RUNNING, SessionState.IDLE, SessionState.STOPPED],
    )
    def test_a_stream_that_continues_has_no_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        project_session.state_code = state
        session.flush()

        write(container, project_session, "More to come")

        assert [p["frame"] for p in frames(heard)] == ["record"]


class TestSendRecords:
    def test_a_send_goes_out_with_its_turns_author_and_words(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        heard: Heard,
        person: models.User,
        project_session: models.Session,
    ) -> None:
        turn = Turn(
            session_id=project_session.id,
            seq=1,
            author_user_id=person.id,
            message="The chat's brief.\n\nPlease look at the badge.",
            words="Please look at the badge.",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.PERSON,
        )
        session.add(turn)
        session.flush()
        with scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SEND, turn_id=turn.id
            )

        [payload] = frames(heard)
        data = payload["data"]
        assert (data["kind"], data["turn"], data["author"], data["message"]) == (
            "send",
            1,
            "ada",
            "Please look at the badge.",
        )
        assert "payload" not in data
