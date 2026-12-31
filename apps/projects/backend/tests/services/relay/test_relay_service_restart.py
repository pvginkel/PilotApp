"""The relay over a restart: a new supervisor over the rows a restart left (§8.2), a work item its environment's restart cut (§9.6; F71), and two supervisors on one database, as two processes at once run them (§8.1). The loop's tests run it on a database of its own, from the send's commit, as the supervisor does."""

import json
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Literal

import pytest
from flask import Flask
from sqlalchemy import select
from werkzeug.wrappers import Request, Response

from app import models
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.models import Document, Item, Project
from app.models.reference import RecordKind, SessionState, TurnCause, WorkTrigger
from app.services.brief_service import RESTARTED
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller_records import FakeControllerProblem
from app.services.project_uses import project_folder
from app.services.relay_send import Words
from app.services.relay_service import CONTINUE, RELAYS_RUNNING
from tests.services.relay.support import (
    ENV,
    NOTES,
    RELAY_LOGGER,
    RESTART_BRIEF,
    SEND_LOGGER,
    SUPERVISOR_LOGGER,
    TURN_CAME_BACK_EMPTY,
    _claude_committed,
    _committed_records,
    _committed_session,
    _committed_turns,
    _headless,
    _idle,
    _item_done,
    _jobs_after,
    _read,
    _recorded,
    _relay_service,
    _running_committed,
    _send_committed,
    _sends,
    _stopped,
    _turn_of,
    _turn_saying,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
    raw_turn,
)
from tests.support.supervisor import (
    LogWaiter,
    Supervise,
    listening,
    metric_value,
    wait_until,
)

pytestmark = pytest.mark.usefixtures("store")


class _GoneOnce(ServedFakeController):
    """The fake, running `after_404` once, as it refuses the read of a session
    it does not have, which a send makes first: another process's action
    then."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.after_404: Callable[[], None] | None = None

    def _get_session(self, request: Request, env_id: str, name: str) -> Response:
        try:
            return super()._get_session(request, env_id, name)
        except FakeControllerProblem as problem:
            hook, self.after_404 = self.after_404, None
            if problem.status == 404 and hook is not None:
                hook()
            raise


def _streams(fake: ServedFakeController, name: str, since: int = 0) -> int:
    """How many response streams of the headless session `name` were opened
    after the fake's first `since` calls."""
    path = f"GET /environments/{ENV}/sessions/headless/{name}/response?"
    return sum(1 for call in fake.calls[since:] if call.startswith(path))


class TestRestartRecovery:
    """A new supervisor over the rows a restart left (§8.2; V07, V18)."""

    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, RELAY_LOGGER) as waiter:
            yield waiter

    @pytest.fixture
    def rows(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> tuple[str, uuid.UUID, uuid.UUID]:
        """An idle Session on the fake's headless session, committed: the
        session's name, the Session's id and its person's."""
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(committed_app.container, name)
        return name, run_id, person_id

    def test_startup_relays_a_turn_that_ended_while_nothing_ran(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = rows
        _running_committed(container, run_id)
        committed_controller_client.sessions.send_message(ENV, name, "Rename the badge")
        lines = raw_turn("turn_text")
        offsets = _turn_of(fake_controller, name, lines)
        _, coordinator = _relay_service(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Resuming the relay of session {run_id}")
        _idle(container, run_id)
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        [result] = [
            stored
            for stored in _committed_records(container, run_id)
            if stored.record.kind_code == RecordKind.RESULT
        ]
        assert (result.turn, result.record.payload["turn"]) == (1, 1)
        assert _sends(fake_controller, name) == 1

    def test_startup_sends_a_turn_the_controller_never_got_then_relays_it(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = rows
        _running_committed(container, run_id, CONTINUE)
        _, coordinator = _relay_service(container, supervise)

        coordinator.fire_startup()

        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the turn sent",
        )
        lines = raw_turn("turn_text")
        offsets = _turn_of(fake_controller, name, lines)
        _idle(container, run_id)
        assert _sends(fake_controller, name) == 1
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)

    def test_a_drain_mid_turn_leaves_the_rest_to_the_next_supervisor(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, person_id = rows
        lines = raw_turn("turn_tool")
        relays, first = _relay_service(container, supervise)
        first.fire_startup()
        _send_committed(container, relays, run_id, person_id)
        offsets = fake_controller.play(ENV, name, lines[:11])
        recorded = _recorded(lines[:11], offsets)
        wait_until(
            lambda: _claude_committed(container, run_id) == recorded,
            "the first half recorded",
        )

        began = time.perf_counter()
        first.shutdown()

        assert time.perf_counter() - began < 20
        loop_log.wait_for(rf"Loop relay:{run_id} ended")
        assert _read(container, run_id).state_code == SessionState.RUNNING

        rest = _turn_of(fake_controller, name, lines[11:])
        _, second = _relay_service(container, supervise)
        second.fire_startup()

        _idle(container, run_id)
        assert _claude_committed(container, run_id) == _recorded(lines, offsets + rest)
        path = f"GET /environments/{ENV}/sessions/headless/{name}/response"
        assert [call for call in fake_controller.calls if call.startswith(path)] == [
            f"{path}?format=raw&offset=0",
            f"{path}?format=raw&offset={recorded[-1][0]}",
        ]

    def test_a_send_refused_as_busy_starts_the_missing_relay(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, person_id = rows
        relays, coordinator = _relay_service(container, supervise)
        coordinator.fire_startup()
        # A turn in flight whose relay this process does not run.
        _running_committed(container, run_id)
        committed_controller_client.sessions.send_message(ENV, name, "Rename the badge")

        with scoped_session(container) as db:
            with pytest.raises(InvalidOperationException):
                relays.send(
                    db,
                    run_id,
                    "And the logo",
                    TurnCause.PERSON,
                    words=Words(person_id, "And the logo"),
                )

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        lines = raw_turn("turn_text")
        offsets = _turn_of(fake_controller, name, lines)
        _idle(container, run_id)
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        assert len(_committed_turns(container, run_id)) == 1

    def test_startup_interrupts_and_relays_the_turn_of_a_session_stopped_under_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
    ) -> None:
        container = committed_app.container
        name, run_id, _ = rows
        # A Stop committed, and the process gone before its interrupt.
        _running_committed(container, run_id)
        committed_controller_client.sessions.send_message(ENV, name, "Rename the badge")
        lines = raw_turn("turn_text")
        offsets = fake_controller.play(ENV, name, lines)
        with scoped_session(container) as db:
            _stopped(db.get_one(models.Session, run_id))
        _, coordinator = _relay_service(container, supervise)

        coordinator.fire_startup()

        wait_until(
            lambda: _committed_turns(container, run_id)[0].ended_at is not None,
            "the stopped turn ended",
        )
        result = fake_controller.session(ENV, name).result
        assert result is not None and result["interrupted"]
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        assert _read(container, run_id).state_code == SessionState.STOPPED
        assert _sends(fake_controller, name) == 1


class TestEnvironmentRestartUnderAWorkItem:
    """A work item its environment's restart cut is carried on by one line
    naming each document its run registered and where it stands, then its
    brief again, whole; that turn, come back with no text and no tool call,
    fails it (§9.6; F71; decision 44). A job keeps "continue"."""

    @pytest.fixture
    def relay_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, RELAY_LOGGER, SEND_LOGGER) as waiter:
            yield waiter

    def _cut(
        self,
        container: ServiceContainer,
        fake: ServedFakeController,
        client: ControllerClient,
        supervise: Supervise,
        relay_log: LogWaiter,
        kind: Literal["work", "job"],
    ) -> tuple[str, uuid.UUID, str | None]:
        """A work item or a job, its brief's first lines recorded by its relay,
        a work item's document registered in that turn, then its environment
        restarted under the turn and running again, and its resumed turn
        sent: the controller session's name, the Session's id, and the
        document's path and id as a line names them."""
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake, client)
        run_id, _ = _committed_session(container, name)
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            run.kind_code = kind
            db.flush()
            project = db.get_one(Project, run.project_id)
            container.record_service().place_work(
                project,
                run,
                "Renaming the badge",
                trigger=WorkTrigger.SETUP if kind == "job" else None,
            )
            # A job's create is boxed to its cwd and its project's folder.
            for folder in (run.cwd, project_folder(project)):
                fake.put_file(ENV, f"{folder}/README.md", b"An invented file.\n")
        coordinator.fire_startup()
        with scoped_session(container) as db:
            relays.send(db, run_id, RESTART_BRIEF, TurnCause.BRIEF)
        lines = raw_turn("turn_tool")
        offsets = fake.play(ENV, name, lines[:11])
        wait_until(
            lambda: (
                _claude_committed(container, run_id) == _recorded(lines[:11], offsets)
            ),
            "the first lines recorded",
        )
        named = None
        if kind == "work":
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                registered = (
                    container.document_service()
                    .register(db.get_one(Project, run.project_id), run, NOTES)
                    .item.id
                )
                named = f"{db.get_one(Document, registered).path} ({registered})"

        fake.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        fake.set_status(ENV, "running")
        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake.session(ENV, name).status == "busy",
            "the resumed turn sent",
        )
        return name, run_id, named

    def test_its_resumed_turn_carries_the_line_and_its_brief_again(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, named = self._cut(
            container,
            fake_controller,
            committed_controller_client,
            supervise,
            relay_log,
            "work",
        )

        [brief, resumed] = _committed_turns(container, run_id)
        assert (brief.message, brief.ended_at is not None) == (RESTART_BRIEF, True)
        assert (resumed.message, resumed.author_user_id) == (
            f"{RESTARTED} The documents you registered: {named} — registered,"
            f" not read yet. Your brief again, whole:\n\n{RESTART_BRIEF}",
            None,
        )
        assert resumed.cause_code is TurnCause.CARRY_ON
        _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)
        with scoped_session(container) as db:
            assert _item_done(db, db.get_one(models.Session, run_id))[1] == (
                "turn_ended"
            )

    def test_an_empty_resumed_turn_fails_it_and_keeps_its_hand_back(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = self._cut(
            container,
            fake_controller,
            committed_controller_client,
            supervise,
            relay_log,
            "work",
        )

        _turn_of(fake_controller, name, _turn_saying(), result="")

        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.FAILED,
            "the item failed",
        )
        [_, resumed] = _committed_turns(container, run_id)
        assert resumed.error == TURN_CAME_BACK_EMPTY
        # Its lines were read: the new controller session's own, from its start.
        assert [
            s.record.payload["type"]
            for s in _committed_records(container, run_id)
            if s.turn == 2 and s.record.kind_code == RecordKind.CLAUDE
        ] == [json.loads(line)["type"] for line in _turn_saying()]
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            assert _item_done(db, run) == (None, None, None)
            assert _jobs_after(db, run_id) == []
            # Its document awaits its read until its Resume's run ends.
            [document] = db.scalars(
                select(Document)
                .join(Item, Item.id == Document.id)
                .where(Item.created_by_session_id == run_id)
            )
            assert (document.published_text, document.read_failed_at) == (None, None)

    def test_a_jobs_resumed_turn_is_continue(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = self._cut(
            container,
            fake_controller,
            committed_controller_client,
            supervise,
            relay_log,
            "job",
        )

        [_, resumed] = _committed_turns(container, run_id)
        assert (resumed.message, resumed.author_user_id) == (CONTINUE, None)
        _turn_of(fake_controller, name, _turn_saying(), result="")
        _idle(container, run_id)


class TestTwoProcesses:
    """Two supervisors on one database, as two processes at once run them (§8.1;
    V14)."""

    def test_two_relays_of_one_turn_record_every_line_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        name = _headless(fake_controller, committed_controller_client)
        run_id, _ = _committed_session(container, name)
        _running_committed(container, run_id)
        committed_controller_client.sessions.send_message(ENV, name, "Rename the badge")
        _, one = _relay_service(container, supervise)
        _, other = _relay_service(container, supervise)

        with listening(SUPERVISOR_LOGGER) as log:
            one.fire_startup()
            other.fire_startup()
            wait_until(lambda: metric_value(RELAYS_RUNNING) == 2, "both relaying")
            lines = raw_turn("turn_subagent")
            offsets = _turn_of(fake_controller, name, lines)
            _idle(container, run_id)
            log.wait_for(rf"Loop relay:{run_id} ended", count=2)

        records = _committed_records(container, run_id)
        assert [s.record.seq for s in records] == list(range(1, len(records) + 1))
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        assert [s.record.kind_code for s in records].count(RecordKind.RESULT) == 1

    def test_two_relays_resume_a_gone_session_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        name = _headless(fake_controller, committed_controller_client)
        run_id, _ = _committed_session(container, name)
        _running_committed(container, run_id)
        committed_controller_client.sessions.send_message(ENV, name, "Rename the badge")
        _, one = _relay_service(container, supervise)
        _, other = _relay_service(container, supervise)
        one.fire_startup()
        other.fire_startup()
        wait_until(lambda: metric_value(RELAYS_RUNNING) == 2, "both relaying")

        with listening(SEND_LOGGER) as log:
            ended = len(fake_controller.calls)
            committed_controller_client.sessions.end_session(ENV, name)
            # A relay opens the stream only once its send was made or refused,
            # and a send after the turn's end starts a turn of its own.
            wait_until(
                lambda: _streams(fake_controller, name, ended) >= 2,
                "both relays past their send",
            )
            _turn_of(fake_controller, name, raw_turn("turn_text"))
            _idle(container, run_id)

        # The other relay tells the session created anew under the freed name
        # by its token.
        assert len(log.matching(r"Session .* lost controller session .*")) == 1
        assert [s.name for s in fake_controller.sessions(ENV)] == [name]
        # No line was recorded, so the Session has no conversation: the resume
        # sends the ended Turn's message again.
        assert [turn.message for turn in _committed_turns(container, run_id)] == [
            "Rename the badge",
            "Rename the badge",
        ]
        assert _sends(fake_controller, name) >= 2
        servers = [
            s
            for s in _committed_records(container, run_id)
            if s.record.kind_code == RecordKind.SERVER
        ]
        assert len(servers) == 1

    def test_a_send_after_another_process_resumed_the_session_sends_to_its_one(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        fake = _GoneOnce(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, _ = _relay_service(container, supervise)
            name = _headless(fake, client)
            run_id, _ = _committed_session(container, name)
            client.sessions.end_session(ENV, name)

            def another_process_resumes() -> None:
                # Its resume committed between this send's 404 and its lock,
                # its create given the freed name and minting a token.
                created = client.sessions.create_headless_session(
                    ENV, HeadlessCreateRequest()
                )
                with scoped_session(container) as db:
                    run = db.get_one(models.Session, run_id)
                    run.controller_session = created.name
                    run.token_hash = uuid.uuid4().hex

            fake.after_404 = another_process_resumes
            create = f"POST /environments/{ENV}/sessions/headless"
            creates = fake.calls.count(create)

            with scoped_session(container) as db:
                turn = relays.send(db, run_id, "Rename the badge", TurnCause.BRIEF)
                assert turn.error is None
        finally:
            fake.close()

        assert [(s.name, s.status) for s in fake.sessions(ENV)] == [(name, "busy")]
        assert fake.calls.count(create) == creates + 1
        assert _read(container, run_id).controller_session == name
        assert _committed_records(container, run_id) == []
