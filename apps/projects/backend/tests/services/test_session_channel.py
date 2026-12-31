"""A Session's lines on its channel at Core, a real one of the test's own, whose page gets
them though no page has a view of the Session on today's stream."""

import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

import pytest
from flask import Flask
from pilot_core_client.channels import MAX_MESSAGE_BYTES
from sqlalchemy import Engine, event, select

from app import models
from app.database import scoped_session
from app.models import Chat, Project, SessionRecord, Turn, User
from app.models.reference import ChatKind, RecordKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import ControllerUnreachable
from app.services.relay_service import RelayService
from app.services.session_record_service import read_records, to_record_schema
from app.services.session_stream_service import STREAM_VIEWS, SessionStreamService
from app.services.sse_connection_manager import SSEConnection
from app.utils.after_commit import after_commit
from tests.services.relay.support import (
    _committed_session,
    _headless,
    _read,
    _relay,
    _relay_service,
    _running_committed,
    _send_committed,
    _turn_of,
)
from tests.support.core import OwnCore
from tests.support.core_pages import CorePage, SendingApp, page_of_core
from tests.support.dashboard import engine_of
from tests.support.fake_controller import ServedFakeController, client_of, raw_turn
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.session_lines import (
    HeldTime,
    block_start,
    on_held_time,
    text_delta,
    text_of,
)
from tests.support.supervisor import Supervise, metric_value

SUBJECT = "subject-ada"

BEFORE = 3
"""How many records the Session `run_id` has from before the app started."""


@pytest.fixture
def sending(ample_checks: None, app_of_own_core: Flask) -> Iterator[SendingApp]:
    """The app with its web socket open once its Core is there."""
    sending = SendingApp(app_of_own_core)
    sending.runs.fire_startup()
    yield sending
    sending.runs.shutdown()


@pytest.fixture
def container(sending: SendingApp) -> ServiceContainer:
    return sending.container


@pytest.fixture
def streams(container: ServiceContainer) -> SessionStreamService:
    return container.session_stream_service()


@pytest.fixture
def client(
    container: ServiceContainer, fake_controller: ServedFakeController
) -> ControllerClient:
    return client_of(container, fake_controller)


@pytest.fixture
def controller_session(
    fake_controller: ServedFakeController, client: ControllerClient
) -> str:
    return _headless(fake_controller, client)


@pytest.fixture
def relays(container: ServiceContainer, supervise: Supervise) -> RelayService:
    """The relays; no loop of theirs ever runs."""
    return _relay_service(container, supervise)[0]


@pytest.fixture
def ids(
    container: ServiceContainer, controller_session: str
) -> tuple[uuid.UUID, uuid.UUID]:
    """An idle Session and its person."""
    return _committed_session(container, controller_session)


@pytest.fixture
def run_id(container: ServiceContainer, ids: tuple[uuid.UUID, uuid.UUID]) -> uuid.UUID:
    """The Session, under its first Turn, with `BEFORE` records that another process of
    the backend wrote: the app has just started, and knows none of them."""
    run_id, _ = ids
    _running_committed(container, run_id)
    with scoped_session(container) as db:
        turn_id = db.scalars(select(Turn.id)).one()
        db.add_all(
            SessionRecord(
                session_id=run_id,
                seq=seq,
                kind_code=RecordKind.CLAUDE,
                payload={"type": "system", "n": seq},
                turn_id=turn_id,
                raw_offset=seq,
                controller_session="before",
            )
            for seq in range(1, BEFORE + 1)
        )
    return run_id


def channel(run_id: uuid.UUID) -> str:
    return f"projects/session-{run_id}"


@contextmanager
def _page(
    sending: SendingApp, own_core: OwnCore, run_id: uuid.UUID
) -> Iterator[CorePage]:
    """A page on the Session's channel, of somebody who has no view of it."""
    core = own_core.start(own_core.database())
    sending.wait_until_open()
    with page_of_core(core, channel(run_id)) as page:
        yield page


def _frames(page: CorePage, run_id: uuid.UUID, count: int) -> list[dict[str, Any]]:
    """The next frames of the Session on its channel."""
    events = page.events(count)
    assert {(each["type"], each["channel"]) for each in events} == {
        ("session", channel(run_id))
    }
    assert {each["payload"].pop("session") for each in events} == {str(run_id)}
    return [each["payload"] for each in events]


def _no_more(sending: SendingApp, page: CorePage, run_id: uuid.UUID) -> bool:
    """Whether nothing went out behind what the page has read."""
    sending.channels.send(channel(run_id), "mark", {})
    return page.event()["type"] == "mark"


def _on_todays(connection: SSEConnection) -> list[dict[str, Any]]:
    """The frames queued on a connection of today's stream."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: "))["payload"])


def _write(
    container: ServiceContainer,
    run_id: uuid.UUID,
    payload: dict[str, Any],
    state: SessionState | None = None,
) -> None:
    """One `server` record, in a transaction of its own, which leaves the Session in
    `state`."""
    with scoped_session(container) as db:
        container.session_record_service().append(
            run_id, RecordKind.SERVER, payload=payload
        )
        if state is not None:
            db.get_one(models.Session, run_id).state_code = state


def _as_read(container: ServiceContainer, run_id: uuid.UUID) -> list[str]:
    """The Session's records as a page reads them, each as text."""
    with scoped_session(container) as db:
        return [
            json.dumps(to_record_schema(stored).model_dump(mode="json"))
            for stored in read_records(db, run_id, limit=1000)
        ]


def _brief(frames: list[dict[str, Any]]) -> list[Any]:
    """Each record by its number, each text by its words, a block's start by its kind, and
    the rest by the frame's name."""

    def one(frame: dict[str, Any]) -> Any:
        if frame["frame"] == "record":
            return frame["data"]["seq"]
        if frame["frame"] != "partial":
            return frame["frame"]
        line = frame["data"]
        return text_of(line) if "delta" in line["event"] else line["event"]["type"]

    return [one(frame) for frame in frames]


class TestASessionThatNobodyShows:
    def test_all_of_it_comes_in_its_order_from_the_first_record_to_the_end(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        streams: SessionStreamService,
        fake_controller: ServedFakeController,
        controller_session: str,
        relays: RelayService,
        ids: tuple[uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A person's message and the turn that it starts, which fails."""
        run_id, person_id = ids
        on_held_time(streams, monkeypatch)
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            container.record_service().place_work(
                db.get_one(Project, run.project_id), run, "Renaming the badge"
            )
        with _page(sending, own_core, run_id) as page:
            _send_committed(container, relays, run_id, person_id)
            _turn_of(
                fake_controller,
                controller_session,
                raw_turn("turn_text"),
                "error",
                "The tests failed.",
            )
            _relay(relays, _read(container, run_id))

            frames = _frames(page, run_id, 11)
            assert _no_more(sending, page, run_id)

        assert _brief(frames) == [
            # The message, and two of `claude`'s lines
            1,
            2,
            3,
            "content_block_start",
            "The badge on the overview ",
            # Held in the first one's window, until the record after them
            "reads green: every check passed.",
            4,
            5,
            # `claude`'s last line, and the worker's `result`
            6,
            7,
            "end",
        ]
        records = [each["data"] for each in frames if each["frame"] == "record"]
        # To the order of the keys, by which a page draws a tool's input.
        assert [json.dumps(record) for record in records] == _as_read(container, run_id)
        assert (records[0]["kind"], records[0]["author"]) == ("send", "ada")
        assert records[-1]["kind"] == "result"
        assert _read(container, run_id).state_code is SessionState.FAILED
        assert metric_value(STREAM_VIEWS) == 0
        # What was kept for it went with its end.
        assert streams._hubs == {}

    def test_a_text_that_is_held_goes_out_at_its_windows_end(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        streams: SessionStreamService,
        run_id: uuid.UUID,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        time: HeldTime = on_held_time(streams, monkeypatch)
        with _page(sending, own_core, run_id) as page:
            for text in ("The dome ", "is ", "lighter."):
                streams.forward_partial(run_id, text_delta(text))
            assert _brief(_frames(page, run_id, 1)) == ["The dome "]
            assert _no_more(sending, page, run_id)

            (timer,) = time.timers
            timer.run()

            assert _brief(_frames(page, run_id, 1)) == ["is lighter."]

    def test_a_payload_has_the_order_of_one_that_is_read(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        run_id: uuid.UUID,
    ) -> None:
        payload = {
            "type": "example",
            "zz": 1,
            "é": [{"yyy": 1.0, "xx": -2, "w": None}, "plain"],
            "aa": {"z": 1, "\U0001f600": 2, "ab": 3, "ññ": 4, "abc": True},
            "b": "",
        }
        with _page(sending, own_core, run_id) as page:
            _write(container, run_id, payload)
            (frame,) = _frames(page, run_id, 1)

        assert json.dumps(frame["data"]) == _as_read(container, run_id)[-1]
        assert list(frame["data"]["payload"]) != list(payload)

    def test_a_record_that_is_too_large_comes_as_its_number_and_whole_on_todays_stream(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        streams: SessionStreamService,
        run_id: uuid.UUID,
    ) -> None:
        large = {"type": "user", "content": "x" * MAX_MESSAGE_BYTES}
        connection = container.sse_connection_manager().on_connect("tab", SUBJECT)
        with scoped_session(container):
            streams.subscribe(run_id, "tab", "chat", SUBJECT)
        with _page(sending, own_core, run_id) as page:
            _write(container, run_id, large)
            _write(container, run_id, {"type": "user", "content": "small"})

            too_large, small = _frames(page, run_id, 2)
            assert _no_more(sending, page, run_id)

        assert too_large == {"frame": "too_large", "data": {"seq": BEFORE + 1}}
        assert small["data"]["seq"] == BEFORE + 2
        whole, behind = _on_todays(connection)
        assert (whole["frame"], whole["data"]["payload"]) == ("record", large)
        assert behind["data"] == small["data"]


def _due_chat(
    container: ServiceContainer,
    person_id: uuid.UUID,
    ended_ago: timedelta,
    state: SessionState,
    controller_session: str | None = None,
) -> uuid.UUID:
    """The open chat of a project of its own, whose last turn ended so long ago that the
    timer closes it."""
    with scoped_session(container) as db:
        project = Project(created_by_user_id=person_id)
        db.add(project)
        db.flush()
        run = models.Session(
            project_id=project.id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="chat",
            cwd="/work/PilotProjects",
            controller_session=controller_session,
            token_hash=uuid.uuid4().hex,
            state_code=state,
            turn_ended_at=datetime.now(UTC) - ended_ago,
        )
        db.add(run)
        db.flush()
        db.add(
            Chat(
                id=run.id,
                project_id=project.id,
                session_kind_code="chat",
                kind_code=ChatKind.PROJECT,
            )
        )
        return run.id


class TestAChatThatTheTimerCloses:
    def test_is_told_of_though_the_next_ones_close_fails(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        streams: SessionStreamService,
        fake_controller: ServedFakeController,
        controller_session: str,
        ids: tuple[uuid.UUID, uuid.UUID],
    ) -> None:
        """Each closes in a commit of its own, all in one block, and only the second has
        something that the controller has to end."""
        _, person_id = ids
        closed_id = _due_chat(
            container, person_id, timedelta(hours=3), SessionState.FAILED
        )
        open_id = _due_chat(
            container,
            person_id,
            timedelta(hours=2),
            SessionState.IDLE,
            controller_session,
        )
        with _page(sending, own_core, closed_id) as page:
            fake_controller.outage()
            with pytest.raises(ControllerUnreachable), scoped_session(container) as db:
                container.chat_close_service().run_close_timer(db)

            frames = _frames(page, closed_id, 2)
            assert _no_more(sending, page, closed_id)

        assert _brief(frames) == [1, "end"]
        assert [json.dumps(frames[0]["data"])] == _as_read(container, closed_id)
        assert _as_read(container, open_id) == []
        assert streams._hubs == {}


def _by_the_relay(sending: SendingApp, run_id: uuid.UUID) -> None:
    """A relay that is taken up again in the middle of a text."""
    container = sending.container
    container.session_stream_service().forward_partial(run_id, block_start())
    with scoped_session(container) as db:
        turn = db.scalars(select(Turn)).one()
        container.session_record_service().append(
            run_id,
            RecordKind.CLAUDE,
            payload={"type": "assistant"},
            turn_id=turn.id,
            turn=turn.seq,
            raw_offset=10,
            controller_session="after",
        )


def _by_a_person(sending: SendingApp, run_id: uuid.UUID) -> None:
    """A message in a chat that was idle, whose words are the Turn's."""
    container = sending.container
    with scoped_session(container) as db:
        turn = Turn(
            session_id=run_id,
            seq=2,
            author_user_id=db.scalars(
                select(User.id).where(User.handle == "ada")
            ).one(),
            message="Brief.\n\nIs it done?",
            words="Is it done?",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.PERSON,
        )
        db.add(turn)
        db.flush()
        container.session_record_service().append(
            run_id, RecordKind.SEND, turn_id=turn.id
        )


def _by_a_stop(sending: SendingApp, run_id: uuid.UUID) -> None:
    _write(sending.container, run_id, {"type": "stopped-unsent"}, SessionState.STOPPED)


class TestASessionFromBefore:
    @pytest.mark.parametrize("comes", [_by_the_relay, _by_a_person, _by_a_stop])
    def test_goes_on_with_its_next_record_and_none_of_the_earlier_ones(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        run_id: uuid.UUID,
        comes: Callable[[SendingApp, uuid.UUID], None],
    ) -> None:
        """Whoever writes the first one that the app writes."""
        with _page(sending, own_core, run_id) as page:
            comes(sending, run_id)
            _write(container, run_id, {"type": "server"})

            text = ["content_block_start"] if comes is _by_the_relay else []
            frames = _frames(page, run_id, len(text) + 2)
            assert _no_more(sending, page, run_id)

        assert _brief(frames) == [*text, BEFORE + 1, BEFORE + 2]
        assert [
            json.dumps(each["data"]) for each in frames if each["frame"] == "record"
        ] == _as_read(container, run_id)[BEFORE:]

    def test_goes_on_after_each_resume(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        streams: SessionStreamService,
        run_id: uuid.UUID,
    ) -> None:
        with _page(sending, own_core, run_id) as page:
            _write(container, run_id, {"type": "x"}, SessionState.FAILED)
            assert _brief(_frames(page, run_id, 2)) == [BEFORE + 1, "end"]
            assert streams._hubs == {}

            _write(container, run_id, {"type": "starting"}, SessionState.STARTING)
            assert _brief(_frames(page, run_id, 1)) == [BEFORE + 2]
            _write(container, run_id, {"type": "x"}, SessionState.FAILED)
            assert _brief(_frames(page, run_id, 2)) == [BEFORE + 3, "end"]
            assert _no_more(sending, page, run_id)

        assert streams._hubs == {}

    def test_a_view_that_a_page_opens_before_the_wake_takes_no_record_from_it(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        streams: SessionStreamService,
        run_id: uuid.UUID,
    ) -> None:
        """The view's opening has the Session's last record read, which is this one."""
        manager = container.sse_connection_manager()

        def opened() -> None:
            manager.on_connect("tab", SUBJECT)
            streams.subscribe(run_id, "tab", "chat", SUBJECT)

        with _page(sending, own_core, run_id) as page:
            with scoped_session(container):
                # Registered before the record, so it runs before its wake.
                after_commit(opened)
                container.session_record_service().append(
                    run_id, RecordKind.SERVER, payload={"type": "server"}
                )

            assert _brief(_frames(page, run_id, 1)) == [BEFORE + 1]
            assert _no_more(sending, page, run_id)

        assert metric_value(STREAM_VIEWS) == 1

    def test_a_view_that_stays_open_over_a_resume_has_the_frames_that_it_had(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        container: ServiceContainer,
        streams: SessionStreamService,
        run_id: uuid.UUID,
    ) -> None:
        """One `end` for as long as there is a view, and on the channel each."""
        manager = container.sse_connection_manager()
        connection = manager.on_connect("tab", SUBJECT)
        with scoped_session(container):
            streams.subscribe(run_id, "tab", "chat", SUBJECT)

        with _page(sending, own_core, run_id) as page:
            for state in (
                SessionState.FAILED,
                SessionState.STARTING,
                SessionState.FAILED,
            ):
                _write(container, run_id, {"type": "server"}, state)
            frames = _brief(_frames(page, run_id, 5))

        first, second, third = range(BEFORE + 1, BEFORE + 4)
        assert frames == [first, "end", second, third, "end"]
        assert _brief(_on_todays(connection)) == [first, "end", second, third]
        manager.on_disconnect(connection)
        assert streams._hubs == {}


@contextmanager
def _statements(engine: Engine) -> Iterator[list[str]]:
    """The text of each statement that the app sends inside the block."""
    texts: list[str] = []

    def executed(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        texts.append(statement)

    event.listen(engine, "before_cursor_execute", executed)
    try:
        yield texts
    finally:
        event.remove(engine, "before_cursor_execute", executed)


class TestWhatItCosts:
    def test_a_text_reads_nothing(
        self,
        sending: SendingApp,
        streams: SessionStreamService,
        run_id: uuid.UUID,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        time = on_held_time(streams, monkeypatch)
        with _statements(engine_of(sending.app)) as sent:
            for line in (block_start(), text_delta("One "), text_delta("two.")):
                assert streams.forward_partial(run_id, line) is True
            time.timers[0].run()

        assert sent == []

    def test_a_relayed_turn_sends_the_database_what_it_does_without_a_core(
        self,
        sending: SendingApp,
        container: ServiceContainer,
        streams: SessionStreamService,
        fake_controller: ServedFakeController,
        controller_session: str,
        relays: RelayService,
        ids: tuple[uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Nothing of what it wrote is read back, statement for statement."""
        run_id, person_id = ids

        def a_turn() -> list[str]:
            _send_committed(container, relays, run_id, person_id)
            _turn_of(fake_controller, controller_session, raw_turn("turn_tool"))
            run = _read(container, run_id)
            with _statements(engine_of(sending.app)) as sent:
                _relay(relays, run)
            return sent

        # The first turn names the conversation, which costs statements of its own.
        a_turn()
        with monkeypatch.context() as patched:
            patched.setattr(streams, "_hubs", {})
            patched.setattr(streams, "_for_core", False)
            without = a_turn()
            assert streams._hubs == {}

        assert a_turn() == without
        assert len(without) > 20
        assert streams._hubs[run_id].cursor == len(_as_read(container, run_id))
