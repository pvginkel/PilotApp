"""The hub: a Session's live frames on the browsers' SSE connections (design 2
§11.1, §11.3), read off test connections' queues."""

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
from app.exceptions import AuthorizationException, StreamNotConnectedException
from app.models import Environment, Project, Turn
from app.models.reference import RecordKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.session_record_service import (
    SessionRecordService,
    read_records,
    to_record_schema,
)
from app.services.session_stream_service import STREAM_VIEWS, SessionStreamService
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_stream_service.support import (
    SUBJECT,
    Connect,
    frames,
    write,
)
from tests.support.dashboard import commit_record
from tests.support.session_lines import block_start
from tests.support.statements import sent
from tests.support.supervisor import WAIT_SECONDS, metric_value


def seqs(payloads: list[dict[str, Any]]) -> list[int]:
    return [p["data"]["seq"] for p in payloads if p["frame"] == "record"]


def frames_data(
    container: ServiceContainer, run: models.Session, seq: int
) -> dict[str, Any]:
    """The record's `data`, as the records route's page has it."""
    [stored] = read_records(container.db_session(), run.id, after=seq - 1, limit=1)
    return to_record_schema(stored).model_dump(mode="json")


class TestSubscribe:
    def test_a_view_receives_each_record_committed_after_it(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        write(container, project_session, "Starting Example-1…")

        [payload] = frames(connection)
        assert payload["session"] == str(project_session.id)
        assert payload["frame"] == "record"
        data = payload["data"]
        assert data["seq"] == 1
        assert data["kind"] == "server"
        assert data["turn"] is None
        assert data["payload"] == {"text": "Starting Example-1…"}
        assert datetime.fromisoformat(data["at"]).tzinfo is not None

    def test_a_record_committed_before_the_subscribe_is_the_pages(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        write(container, project_session, "Before")
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        write(container, project_session, "After")

        assert seqs(frames(connection)) == [2]

    def test_it_refuses_a_request_id_with_no_connection_on_this_process(
        self, streams: SessionStreamService, project_session: models.Session
    ) -> None:
        with pytest.raises(StreamNotConnectedException) as refused:
            streams.subscribe(project_session.id, "req-elsewhere", "chat", SUBJECT)

        assert refused.value.error_code == "NOT_CONNECTED"
        assert metric_value(STREAM_VIEWS) == 0

    def test_it_refuses_another_users_connection(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-theirs", "subject-grace")

        with pytest.raises(AuthorizationException):
            streams.subscribe(project_session.id, "req-theirs", "chat", SUBJECT)

        write(container, project_session, "Not for Ada")
        assert frames(connection) == []
        assert metric_value(STREAM_VIEWS) == 0

    def test_it_refuses_a_connection_bound_to_no_subject(
        self,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connect("req-unbound", None)

        with pytest.raises(AuthorizationException):
            streams.subscribe(project_session.id, "req-unbound", "chat", None)

    def test_the_local_admins_connection_is_anyones(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-admin", "local-user", local_admin=True)
        streams.subscribe(project_session.id, "req-admin", "chat", "local-user")

        write(container, project_session, "Hello")

        assert seqs(frames(connection)) == [1]

    def test_two_connections_each_receive_every_record_once(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        first, second = connect("req-1"), connect("req-2")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.subscribe(project_session.id, "req-2", "overlay", SUBJECT)

        write(container, project_session, "One")
        write(container, project_session, "Two")

        assert seqs(frames(first)) == [1, 2]
        assert seqs(frames(second)) == [1, 2]

    def test_another_sessions_records_do_not_reach_the_view(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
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
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        write(container, other, "Elsewhere")

        assert frames(connection) == []


class TestTheCommit:
    """A subscriber never sees a record before its transaction commits (§10)."""

    def test_no_frame_before_the_commit(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        with scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Pending"}
            )
            assert frames(connection) == []

        assert seqs(frames(connection)) == [1]

    def test_no_frame_for_a_rollback(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        with pytest.raises(RuntimeError), scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Lost"}
            )
            raise RuntimeError("the transaction fails")

        assert frames(connection) == []

    def test_a_transactions_records_go_out_in_order_on_its_one_wake(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        with scoped_session(container):
            records: SessionRecordService = container.session_record_service()
            for n in range(3):
                records.append(project_session.id, RecordKind.SERVER, payload={"n": n})

        assert seqs(frames(connection)) == [1, 2, 3]


def _shown(
    committed_app: Flask,
) -> tuple[ServiceContainer, uuid.UUID, SSEConnection]:
    """The app's container and its one Session, on a database that commits, and a
    connection with a view of it."""
    container: ServiceContainer = committed_app.container  # type: ignore[attr-defined]
    commit_record(committed_app)
    with scoped_session(container) as db:
        run_id = db.scalars(
            select(models.Session.id).where(models.Session.kind_code == "work")
        ).one()
    connection = container.sse_connection_manager().on_connect("req-1", SUBJECT)
    with scoped_session(container):
        container.session_stream_service().subscribe(run_id, "req-1", "chat", SUBJECT)
    return container, run_id, connection


class TestWhileACommitIsUnderWay:
    """No text passes a record that was written before it, whoever wrote it, and
    a record keeps nobody waiting whose commit fails."""

    LINE = block_start()

    @pytest.fixture
    def connection(
        self,
        session: DbSession,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> SSEConnection:
        # A commit of the test's that fails takes back what it wrote, and not
        # the Session.
        session.commit()
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        return connection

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
        container: ServiceContainer,
        streams: SessionStreamService,
        connection: SSEConnection,
        project_session: models.Session,
    ) -> None:
        during: list[Any] = []

        def meanwhile() -> None:
            streams.forward_partial(project_session.id, self.LINE)
            during.extend(frames(connection))

        self._written(container, project_session, meanwhile)

        assert during == []
        record, partial = frames(connection)
        assert seqs([record]) == [1]
        assert (partial["frame"], partial["data"]) == ("partial", self.LINE)

    def test_a_commit_that_fails_lets_the_text_go_and_the_next_record_has_its_number(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connection: SSEConnection,
        project_session: models.Session,
    ) -> None:
        def meanwhile() -> None:
            streams.forward_partial(project_session.id, self.LINE)
            raise RuntimeError("the commit fails")

        with pytest.raises(RuntimeError):
            self._written(container, project_session, meanwhile)

        assert [p["frame"] for p in frames(connection)] == ["partial"]
        write(container, project_session, "Another one")
        [record] = frames(connection)
        assert (record["data"]["seq"], record["data"]["payload"]) == (
            1,
            {"text": "Another one"},
        )

    def test_a_record_whose_commit_went_through_goes_out_though_the_block_fails(
        self, committed_app: Flask
    ) -> None:
        """As one of many that a timer closes, each in a commit of its own. The next
        one's transaction has begun, and once it was rolled back the first one's row
        can't be read."""
        container, run_id, connection = _shown(committed_app)

        with pytest.raises(RuntimeError), scoped_session(container) as db:
            container.session_record_service().append(
                run_id, RecordKind.SERVER, payload={"text": "Closed"}
            )
            db.commit()
            db.scalar(select(1))
            raise RuntimeError("the next one fails")

        [record] = frames(connection)
        assert (record["data"]["seq"], record["data"]["payload"]) == (
            1,
            {"text": "Closed"},
        )

    def test_a_record_of_a_savepoint_that_was_rolled_back_is_none(
        self,
        container: ServiceContainer,
        connection: SSEConnection,
        project_session: models.Session,
    ) -> None:
        with scoped_session(container) as db:
            records = container.session_record_service()
            savepoint = db.begin_nested()
            records.append(project_session.id, RecordKind.SERVER, payload={"n": 0})
            savepoint.rollback()
            records.append(project_session.id, RecordKind.SERVER, payload={"n": 1})

        [record] = frames(connection)
        assert (record["data"]["seq"], record["data"]["payload"]) == (1, {"n": 1})

    def test_no_text_passes_a_record_that_another_thread_committed_before_it(
        self, committed_app: Flask
    ) -> None:
        container, run_id, connection = _shown(committed_app)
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
            for payload in frames(connection)
        ] == [1, "start-1", 2, "start-2", 3, "start-3"]


class TestWake:
    def test_a_wake_pushes_what_another_writer_committed_and_nothing_twice(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        # Another process's writer: committed, and no wake here.
        records: SessionRecordService = container.session_record_service()
        records.append(project_session.id, RecordKind.SERVER, payload={"n": 1})
        records.append(project_session.id, RecordKind.SERVER, payload={"n": 2})
        session.flush()
        clear_after_commit_callbacks()

        streams.wake(project_session.id)
        streams.wake(project_session.id)

        assert seqs(frames(connection)) == [1, 2]

    def test_without_a_core_and_a_view_nothing_is_read_and_nothing_kept(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")

        write(container, project_session, "Unseen")
        with sent(session) as statements:
            streams.wake(project_session.id)
            streams.forward_partial(project_session.id, block_start())

        assert statements.texts == []
        assert frames(connection) == []
        assert streams._hubs == {}

    def test_a_record_that_another_process_wrote_is_read_at_the_next(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        container.session_record_service().append(
            project_session.id, RecordKind.SERVER, payload={"text": "Elsewhere"}
        )
        session.flush()
        clear_after_commit_callbacks()

        write(container, project_session, "Here")

        assert [p["data"]["payload"]["text"] for p in frames(connection)] == [
            "Elsewhere",
            "Here",
        ]

    @pytest.mark.parametrize("state", [SessionState.ENDED, SessionState.FAILED])
    def test_end_follows_the_last_record_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        with scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SERVER, payload={"text": "Done"}
            )
            project_session.state_code = state
        streams.wake(project_session.id)

        assert frames(connection) == [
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
        connect: Connect,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        project_session.state_code = state
        session.flush()

        write(container, project_session, "More to come")

        assert [p["frame"] for p in frames(connection)] == ["record"]


class TestViews:
    def test_two_views_on_one_connection_one_delete_leaves_the_other(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.subscribe(project_session.id, "req-1", "overlay", SUBJECT)
        assert metric_value(STREAM_VIEWS) == 2

        streams.unsubscribe(project_session.id, "req-1", "chat", SUBJECT)
        write(container, project_session, "Still open")

        assert seqs(frames(connection)) == [1]
        assert metric_value(STREAM_VIEWS) == 1

        streams.unsubscribe(project_session.id, "req-1", "overlay", SUBJECT)
        write(container, project_session, "Nobody looks")

        assert frames(connection) == []
        assert metric_value(STREAM_VIEWS) == 0

    def test_a_view_subscribed_twice_is_one_view(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        write(container, project_session, "Once")

        assert seqs(frames(connection)) == [1]
        assert metric_value(STREAM_VIEWS) == 1

    def test_unsubscribe_is_idempotent(
        self,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        streams.unsubscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.unsubscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.unsubscribe(project_session.id, "req-gone", "chat", SUBJECT)

        assert metric_value(STREAM_VIEWS) == 0

    def test_unsubscribe_refuses_another_users_connection(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-theirs", "subject-grace")
        streams.subscribe(project_session.id, "req-theirs", "chat", "subject-grace")

        with pytest.raises(AuthorizationException):
            streams.unsubscribe(project_session.id, "req-theirs", "chat", SUBJECT)

        write(container, project_session, "Still Grace's")
        assert seqs(frames(connection)) == [1]

    def test_a_connection_that_goes_takes_its_views(
        self,
        manager: SSEConnectionManager,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.subscribe(project_session.id, "req-1", "overlay", SUBJECT)

        manager.on_disconnect(connection)

        assert metric_value(STREAM_VIEWS) == 0
        assert (
            streams.forward_partial(project_session.id, {"type": "stream_event"})
            is False
        )

    def test_a_replaced_connection_starts_with_no_view(
        self,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        replacement = connect("req-1")
        write(container, project_session, "After the reconnect")

        assert frames(replacement) == []
        assert metric_value(STREAM_VIEWS) == 0

    def test_a_connection_that_goes_leaves_the_other_connections_views(
        self,
        manager: SSEConnectionManager,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
        project_session: models.Session,
    ) -> None:
        leaving, staying = connect("req-1"), connect("req-2")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)
        streams.subscribe(project_session.id, "req-2", "chat", SUBJECT)

        manager.on_disconnect(leaving)
        write(container, project_session, "Still here")

        assert seqs(frames(staying)) == [1]
        assert metric_value(STREAM_VIEWS) == 1


class TestSendRecords:
    def test_a_send_goes_out_with_its_turns_author_and_words(
        self,
        session: DbSession,
        container: ServiceContainer,
        streams: SessionStreamService,
        connect: Connect,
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
        connection = connect("req-1")
        streams.subscribe(project_session.id, "req-1", "chat", SUBJECT)

        with scoped_session(container):
            container.session_record_service().append(
                project_session.id, RecordKind.SEND, turn_id=turn.id
            )

        [payload] = frames(connection)
        data = payload["data"]
        assert (data["kind"], data["turn"], data["author"], data["message"]) == (
            "send",
            1,
            "ada",
            "Please look at the badge.",
        )
        assert "payload" not in data
