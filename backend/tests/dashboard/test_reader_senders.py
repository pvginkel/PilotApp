"""Who sent a message of a conversation in the reader (F165.4): one a person
sent in one of Pilot's chats stands as that person's, in their own words
alone, read from Pilot's Turn; any other keeps the writer its reading names,
`unknown` where that names none.

The conversation is the thread of `tests.support.dashboard.record` that no
Session ran, one Call long, given to the record's chat, whose one Turn is
Ada's, sent two hours after `STARTED`.
"""

from datetime import datetime, timedelta
from typing import Any

import pytest
from pilot_collection.reading import ReadingSchema
from pilot_scenario import TALLY
from pilot_scenario.transcript import written
from sqlalchemy.orm import Session as DbSession

from app.dashboard.reader import CUT, Batch, ReaderService
from app.dashboard.readings import ReadingsService
from app.models import Project, Transcript, Turn, User
from app.models import Session as WorkSession
from app.models.reference import SessionState, TurnCause, UserKind
from app.schemas.dashboard_items import MessageBlockSchema
from app.schemas.projects import MemberSchema
from app.services.container import ServiceContainer
from tests.support.dashboard import Record, record
from tests.support.fake_collector import ServedFakeCollector
from tests.support.transcripts import OTHER, STARTED, SUB_AGENT

SENT = STARTED + timedelta(hours=2)
"""When the chat's first Turn was sent."""

WORDS = "How is the scaling going?"
"""Ada's own words in it."""

AHEAD = "The project's handbook: taste before the salt goes in. " * 40
"""What Pilot sends ahead of a person's words: longer than a batch's cut."""

BRIEFED = (
    f"/chat\n\nPilot's brief\n\n{AHEAD}\n\nThe message, from ada (a member):\n{WORDS}"
)
"""A chat's first message, its skill and its brief ahead of the words."""

ADA = MemberSchema(handle="ada", name="Ada Example", initials="AE", avatar_slot=1)
BEN = MemberSchema(handle="ben", name="Ben Example", initials="BE", avatar_slot=2)
"""Who `person` and `ben` are, as an avatar draws them."""


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: WorkSession
) -> Record:
    held = record(session, person, project, project_session)
    held.chat.conversation_id = OTHER
    session.flush()
    return held


@pytest.fixture
def ben(session: DbSession) -> User:
    user = User(
        kind_code=UserKind.PERSON,
        subject="subject-ben",
        handle="ben",
        name="Ben Example",
        avatar_slot=2,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def service(
    container: ServiceContainer, readings_service: ReadingsService
) -> ReaderService:
    return container.reader_service()


def _turn(
    db: DbSession,
    worked: Record,
    seq: int,
    at: datetime,
    message: str,
    author: User | None = None,
    words: str | None = None,
    cause: TurnCause = TurnCause.CARRY_ON,
) -> Turn:
    """A Turn of the chat after its first, a person's where it has an
    author."""
    turn = Turn(
        session_id=worked.chat.id,
        seq=seq,
        author_user_id=None if author is None else author.id,
        message=message,
        words=None if author is None else (words or message),
        started_at=at,
        cause_code=cause if author is None else TurnCause.PERSON,
    )
    db.add(turn)
    db.flush()
    return turn


def _said(text: str, at: datetime, writer: str | None = "brief") -> dict[str, Any]:
    return {"kind": "user", "at": at, "writer": writer, "text": text}


def _read(
    service: ReaderService,
    collector: ServedFakeCollector,
    thread: Transcript,
    *received: dict[str, Any],
    after: tuple[dict[str, Any], ...] = (),
) -> Batch:
    """The thread's batch, its one Call's reading holding `received`."""
    collector.serve(
        ReadingSchema.model_validate(
            {
                "session_id": thread.session_id,
                "agent_id": thread.agent_id,
                "file_size": 48_112,
                "file_modified_at": STARTED + timedelta(days=1),
                "calls": [{"message_id": "msg_0001", "received": received, "sent": []}],
                "after": after,
            }
        )
    )
    return service.batch("t=all", thread.id)


def _senders(found: Batch) -> list[tuple[str, str | None, str]]:
    """Each message of the batch's one call: its writer, the person's handle
    and its text, what follows the call last."""
    (call,) = found.calls
    blocks = [shown.block for shown in (*call.received, *call.after)]
    return [
        (block.writer, block.person and block.person.handle, block.text)
        for block in blocks
        if isinstance(block, MessageBlockSchema)
    ]


class TestAPersonsMessage:
    def test_one_as_it_was_sent_is_the_persons_in_their_words_alone(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        ben: User,
        fake_collector: ServedFakeCollector,
    ) -> None:
        message = "The message, from ben (a member):\nAnd the bread?"
        _turn(
            session,
            worked,
            2,
            SENT + timedelta(hours=1),
            message,
            ben,
            "And the bread?",
        )

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(WORDS, SENT + timedelta(seconds=3)),
            after=(_said(message, SENT + timedelta(hours=1, seconds=3)),),
        )

        assert _senders(found) == [
            ("person", "ada", WORDS),
            ("person", "ben", "And the bread?"),
        ]

    def test_one_written_as_a_command_whose_brief_puts_the_words_past_the_cut(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        worked.chat_turn.message = BRIEFED
        session.flush()
        line = written(BRIEFED)
        assert line.startswith("<command-message>chat</command-message>")
        assert line.index(WORDS) > CUT

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(line, SENT + timedelta(seconds=3)),
        )

        assert _senders(found) == [("person", "ada", WORDS)]
        assert found.calls[0].received[0].length is None
        assert found.head.characters == len(WORDS)
        assert service.texts("t=all", worked.loose.id).texts == ()

    def test_long_words_are_cut_and_open_whole_with_nothing_ahead_of_them(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        long = "a" * (CUT + 1)
        worked.chat_turn.message = f"{AHEAD}\n{long}"
        worked.chat_turn.words = long
        session.flush()

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(worked.chat_turn.message, SENT + timedelta(seconds=3)),
        )
        opened = service.block(
            "t=all", worked.loose.id, worked.calls[4].id, "received", 0
        )

        (shown,) = found.calls[0].received
        assert (_senders(found), shown.length) == (
            [("person", "ada", "a" * CUT)],
            CUT + 1,
        )
        assert opened.block is not None
        assert opened.block.block == MessageBlockSchema(
            kind="user",
            at=SENT + timedelta(seconds=3),
            writer="person",
            person=ADA,
            text=long,
        )

    def test_one_whose_file_names_no_writer(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(WORDS, SENT + timedelta(seconds=3), writer=None),
        )

        assert _senders(found) == [("person", "ada", WORDS)]

    def test_one_of_an_earlier_session_of_the_conversation(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        ben: User,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """A chat on no project runs a Session a time it starts, all on one
        conversation."""
        later = WorkSession(
            project_id=worked.project.id,
            kind_code="chat",
            cwd="/work/Store",
            token_hash="3" * 64,
            state_code=SessionState.IDLE,
            conversation_id=OTHER,
        )
        session.add(later)
        session.flush()
        session.add(
            Turn(
                session_id=later.id,
                seq=1,
                author_user_id=ben.id,
                message="And the bread?",
                words="And the bread?",
                started_at=SENT + timedelta(hours=1),
                cause_code=TurnCause.PERSON,
            )
        )
        session.flush()

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(WORDS, SENT + timedelta(seconds=3)),
            _said("And the bread?", SENT + timedelta(hours=1, seconds=3)),
        )

        assert _senders(found) == [
            ("person", "ada", WORDS),
            ("person", "ben", "And the bread?"),
        ]

    def test_one_sent_again_after_its_session_was_lost(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """A Turn with no author whose message is the one before's: the
        conversation holds that one alone, and its words are Ada's."""
        worked.chat_turn.message = BRIEFED
        _turn(session, worked, 2, SENT + timedelta(minutes=5), BRIEFED)

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(written(BRIEFED), SENT + timedelta(minutes=5, seconds=3)),
        )

        assert _senders(found) == [("person", "ada", WORDS)]


class TestAnyOtherMessage:
    def test_the_same_words_a_second_time_are_not_the_persons(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """Ada asks to continue, her session is lost under it, and Pilot
        carries it on with the same word."""
        worked.chat_turn.message = worked.chat_turn.words = "continue"
        _turn(session, worked, 2, SENT + timedelta(minutes=5), "continue")

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said("continue", SENT + timedelta(seconds=3)),
            _said("continue", SENT + timedelta(minutes=5, seconds=3)),
        )

        assert _senders(found) == [
            ("person", "ada", "continue"),
            ("brief", None, "continue"),
        ]

    def test_the_same_text_outside_the_turns_time(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """Before the Turn was sent, and from the next Turn's start on."""
        _turn(session, worked, 2, SENT + timedelta(hours=1), "Your save is held.")

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(WORDS, SENT - timedelta(seconds=1)),
            _said(WORDS, SENT + timedelta(hours=1)),
        )

        assert _senders(found) == [("brief", None, WORDS)] * 2

    def test_another_text_in_the_turns_time(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """A nudge of KubeCoder's before the message, which is found all the
        same."""
        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said("Your environment restarted.", SENT + timedelta(seconds=1)),
            _said(WORDS, SENT + timedelta(seconds=3)),
        )

        assert _senders(found) == [
            ("brief", None, "Your environment restarted."),
            ("person", "ada", WORDS),
        ]

    def test_one_a_session_outside_pilot_sent_as_its_service_user(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        service_user: User,
        fake_collector: ServedFakeCollector,
    ) -> None:
        worked.chat_turn.author_user_id = service_user.id
        session.flush()

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(WORDS, SENT + timedelta(seconds=3)),
        )

        assert _senders(found) == [("brief", None, WORDS)]

    def test_pilots_brief_of_a_work_item(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        message = worked.work_turn.message

        found = _read(service, fake_collector, worked.thread, _said(message, STARTED))

        (first, *_) = found.calls
        (shown,) = first.received
        assert isinstance(shown.block, MessageBlockSchema)
        assert (shown.block.writer, shown.block.person) == ("brief", None)

    def test_a_writer_the_reading_names_stands_and_one_it_does_not_is_unknown(
        self,
        service: ReaderService,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        """Ada's words among them, typed in a terminal, which is no message
        of Pilot's."""
        at = SENT + timedelta(seconds=3)

        found = _read(
            service,
            fake_collector,
            worked.loose,
            _said(WORDS, at, writer="person"),
            _said("Taste it.", at, writer="parent"),
            _said("A task ended.", at, writer="notice"),
            _said("Halve it.", at, writer=None),
        )

        assert _senders(found) == [
            ("person", None, WORDS),
            ("parent", None, "Taste it."),
            ("notice", None, "A task ended."),
            ("unknown", None, "Halve it."),
        ]

    def test_a_sub_agents_messages_are_no_turns_of_its_main_threads(
        self,
        service: ReaderService,
        session: DbSession,
        worked: Record,
        fake_collector: ServedFakeCollector,
    ) -> None:
        worked.sub_agent.session_id = OTHER
        worked.sub_agent.main_id = worked.loose.id
        session.flush()
        assert worked.sub_agent.agent_id == SUB_AGENT

        found = _read(
            service,
            fake_collector,
            worked.sub_agent,
            _said(WORDS, SENT + timedelta(seconds=3)),
        )

        assert _senders(found) == [("brief", None, WORDS)]


class TestTheTallysChat:
    def test_its_messages_stand_as_its_peoples(
        self,
        container: ServiceContainer,
        service: ReaderService,
        session: DbSession,
        project: Project,
        person: User,
        ben: User,
    ) -> None:
        """The scenario the page's specs load, read by the collector's own
        code: Ada's words past the cut of a command's line, Ben's after the
        line that names him."""
        bikes = Project(created_by_user_id=person.id)
        session.add(bikes)
        session.flush()
        loaded = container.scenario_service().load(
            TALLY, {"recipe-box": project.id, "bike-log": bikes.id}
        )

        found = service.batch("t=all", loaded[2].id)

        assert [
            (shown.block.writer, shown.block.person, shown.block.text, shown.length)
            for call in found.calls
            for shown in call.received
            if isinstance(shown.block, MessageBlockSchema)
        ] == [
            ("person", ADA, "Which spices run out first?", None),
            ("person", BEN, "And which do we buy most?", None),
        ]
