"""What changed in a project's record since the message before in its chats:
which message is the previous one, a change that reaches the record late, what
a message brought already, and the newest 30 (design 3 §5.3; F38.5; P-414)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Item, Project, Turn, User
from app.models.reference import ChatKind, CloseCause, ProjectState, RecordKind
from app.services.container import ServiceContainer
from app.services.relay_send import SEND_FAILED
from app.services.relay_service import STOPPED_UNSENT
from app.services.session_record_service import SessionRecordService
from app.services.session_start_held import START_FAILED
from app.services.what_changed import CHANGED_HEADING, what_changed
from tests.support.chats import (
    ChatWriter,
    close_chat,
    open_chat,
    open_conversation,
)

NINE = datetime(2026, 10, 26, 9, tzinfo=UTC)
"""When the project's first message was sent."""


def _at(minutes: float) -> datetime:
    """A moment `minutes` after `NINE`."""
    return NINE + timedelta(minutes=minutes)


def _z(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class _Talk:
    """A project's chats, each message carrying the list it has when it is
    sent, as the chat's opening brief and its later messages carry it."""

    def __init__(
        self,
        db: DbSession,
        records: SessionRecordService,
        project: Project,
        person: User,
        worker: models.Session,
    ) -> None:
        self.db = db
        self.records = records
        self.project = project
        self.person = person
        self.worker = worker
        self.seq = 0
        self.chat: ChatWriter

    def open(self, kind: ChatKind = ChatKind.PROJECT) -> None:
        """A new chat, no message of it sent yet."""
        run = open_chat(self.db, self.project, kind=kind)
        self.chat = ChatWriter(self.db, self.records, run)

    def close(self, at: datetime) -> None:
        close_chat(self.db, self.chat.run, at, CloseCause.TIMEOUT)

    def changed(self) -> list[str]:
        """What the next message brings."""
        return what_changed(self.db, self.project)

    def told(self, words: str) -> str:
        """`words` as they are sent, after what changed."""
        return "\n".join([*self.changed(), "", words])

    def say(self, at: datetime, words: str = "How far?") -> list[str]:
        """A message sent at `at` that reaches the brain; the list it
        brought."""
        brought = self.changed()
        self.chat.reached(self.person, words, at, self.told(words))
        return brought

    def unsaid(self, at: datetime) -> Turn:
        """A message sent at `at`, its list composed, its turn ended with no
        line printed."""
        message = self.told("How far?")
        self.chat.message(self.person, "How far?").at = at
        turn = self.chat.turn
        assert turn is not None
        turn.started_at = turn.ended_at = at
        turn.message = message
        self.db.flush()
        return turn

    def sent_again(self, at: datetime) -> list[str]:
        """A message sent at `at` whose headless session is lost before the
        brain prints a line: the relay sends it again, as a Turn of the
        server's, which the brain answers; the list it brought."""
        brought = self.changed()
        message = self.unsaid(at).message
        self.chat.server_turn(message)
        conversation = f"conversation-{self.chat.run.id}"
        self.chat.line(
            {"type": "system", "subtype": "init", "session_id": conversation}
        )
        self.chat.run.conversation_id = conversation
        self.chat.result("Done.")
        return brought

    def start_fails(self, at: datetime) -> None:
        """A message whose chat's start failed: its record names no Turn, and
        its Turn has no error."""
        self.unsaid(at)
        self.records.append(
            self.chat.run.id,
            RecordKind.SERVER,
            payload={"type": START_FAILED, "reason": "the create was refused"},
        )

    def add(self, at: datetime, title: str = "Stir the pot") -> Item:
        """An item added to the record now, dated `at`."""
        self.seq += 1
        item = Item(
            project_id=self.project.id,
            seq=self.seq,
            kind_code="action",
            title=title,
            created_by_session_id=self.worker.id,
            created_at=at,
        )
        self.db.add(item)
        self.db.flush()
        return item


def _added(*items: Item) -> list[str]:
    """The list of `items` added."""
    return [
        CHANGED_HEADING,
        *(
            f"{_z(item.created_at)} · item {item.seq} added · action · {item.title}"
            for item in items
        ),
    ]


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def talk(
    session: DbSession,
    container: ServiceContainer,
    opened: Project,
    person: User,
    project_session: models.Session,
) -> _Talk:
    """The project's first chat, open, with no message yet."""
    talk = _Talk(
        session, container.session_record_service(), opened, person, project_session
    )
    talk.open()
    return talk


class TestPreviousMessage:
    """The list counts from the latest message with an author in the project's
    chats that reached the brain (V04)."""

    def test_a_change_after_the_previous_message_is_in_the_next_ones_list(
        self, talk: _Talk
    ) -> None:
        talk.say(NINE)
        before = talk.add(_at(5))
        assert talk.say(_at(10)) == _added(before)
        after = talk.add(_at(15))

        assert talk.changed() == _added(after)

    def test_before_the_first_message_nothing_is_owed(self, talk: _Talk) -> None:
        """The project's opening brief carries its state."""
        talk.add(_at(-5))

        assert talk.changed() == []

        talk.say(NINE)
        assert talk.changed() == []

    def test_a_server_turn_between_is_no_previous_message(self, talk: _Talk) -> None:
        """It carries no list, so counting from it would lose the change."""
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.chat.server_turn("continue")
        talk.chat.text("Going on.")
        talk.chat.result("Done.")

        assert talk.changed() == _added(change)

    @pytest.mark.parametrize("ended", [SEND_FAILED, STOPPED_UNSENT])
    def test_a_message_that_never_went_out_is_passed_over(
        self, talk: _Talk, ended: str
    ) -> None:
        talk.say(NINE)
        change = talk.add(_at(5))
        turn = talk.unsaid(_at(10))
        if ended == SEND_FAILED:
            turn.error = "the controller did not answer"
        talk.records.append(
            talk.chat.run.id,
            RecordKind.SERVER,
            payload={"type": ended},
            turn_id=turn.id,
        )

        assert talk.changed() == _added(change)

    def test_a_message_whose_turn_failed_in_the_brain_reached_it(
        self, talk: _Talk
    ) -> None:
        talk.say(NINE)
        talk.add(_at(5))
        talk.say(_at(10))
        assert talk.chat.turn is not None
        talk.chat.turn.error = "Claude could not finish this turn."

        assert talk.changed() == []

    def test_a_failed_start_is_passed_over_when_the_same_chat_starts_afresh(
        self, talk: _Talk
    ) -> None:
        """The failure names no Turn, and the Session has a conversation once
        the chat's next message reached the brain."""
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.close(_at(60))
        talk.open()
        talk.start_fails(_at(90))

        assert talk.say(_at(95)) == _added(change)
        assert talk.changed() == []

    def test_a_failed_start_is_passed_over_by_the_next_chat(self, talk: _Talk) -> None:
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.close(_at(60))
        talk.open()
        talk.start_fails(_at(90))
        talk.close(_at(150))
        talk.open()

        assert talk.changed() == _added(change)

    def test_a_failed_start_is_no_projects_first_message(self, talk: _Talk) -> None:
        """The brief that reached the brain carried the state, the change
        since the failed one in it."""
        talk.start_fails(NINE)
        assert talk.changed() == []
        talk.add(_at(5))
        talk.say(_at(10))

        assert talk.changed() == []

    def test_a_message_stopped_before_the_brain_printed_a_line_is_passed_over(
        self, talk: _Talk
    ) -> None:
        """Sent, so no record says it was not, and its chat starts afresh."""
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.close(_at(60))
        talk.open()
        talk.unsaid(_at(90))

        assert talk.say(_at(95)) == _added(change)

    def test_a_projects_first_message_that_was_sent_again_reached_the_brain(
        self, talk: _Talk
    ) -> None:
        """Its first line is in the relay's Turn, which has no author."""
        talk.sent_again(NINE)
        change = talk.add(_at(5))

        assert talk.say(_at(10)) == _added(change)
        assert talk.changed() == []

    def test_a_later_chats_opening_that_was_sent_again_brought_its_list(
        self, talk: _Talk
    ) -> None:
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.close(_at(60))
        talk.open()

        assert talk.sent_again(_at(90)) == _added(change)
        assert talk.changed() == []

    def test_a_conversations_message_is_none_of_the_projects_chats(
        self,
        session: DbSession,
        talk: _Talk,
        environment: Environment,
        service_user: User,
    ) -> None:
        talk.say(NINE)
        change = talk.add(_at(5))
        run = open_conversation(session, talk.project, environment)
        ChatWriter(session, talk.records, run).reached(
            service_user, "Where does it stand?", _at(10)
        )

        assert talk.changed() == _added(change)

    def test_the_brief_of_the_call_that_started_the_draft_is_a_message(
        self, talk: _Talk, service_user: User
    ) -> None:
        """Its author is the service user (F150.9)."""
        talk.close(NINE)
        talk.open(ChatKind.DEFINITION)
        talk.chat.reached(service_user, "Action the batch.", NINE)
        change = talk.add(_at(5))
        talk.close(_at(6))
        talk.open()

        assert talk.changed() == _added(change)

    def test_a_chats_own_change_is_in_the_list(self, talk: _Talk) -> None:
        """Nothing is left out by who made it."""
        talk.say(NINE)
        talk.worker = talk.chat.run
        change = talk.add(_at(5))

        assert talk.changed() == _added(change)


ASKED = """# Which stock?

```decision id=D1
options:
  - Leek
  - Onion
```

```action id=A1
```
"""


ANSWERED = """# Which stock?

```decision id=D1
options:
  - Leek
  - Onion
answer: Leek
by: agent
at: {at}
```

```action id=A1
```
"""


CARRIED_OUT = """# Which stock?

```decision id=D1
options:
  - Leek
  - Onion
```

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-25T09:00:00Z
done: {at}
```
"""


class TestLate:
    """A change can reach the record later than the time it carries, and a
    `send` is not cut to the second as an answer is (V05, V20)."""

    @pytest.fixture
    def asked(
        self, session: DbSession, container: ServiceContainer, talk: _Talk
    ) -> Item:
        """An item with a decision and an action, from the day before."""
        item = container.document_service().bear_item(
            talk.project, "decision", "Which stock?", talk.worker, ASKED
        )
        item.created_at = _at(-24 * 60)
        talk.seq = item.seq
        session.flush()
        return item

    def _save(
        self,
        db: DbSession,
        container: ServiceContainer,
        item: Item,
        text: str,
        at: datetime,
    ) -> None:
        """Pilot's save of the document, its answer's time `at` in the
        text."""
        container.document_service().publish(
            db.get_one(models.Document, item.id), text.format(at=_z(at))
        )

    @pytest.mark.parametrize("minutes", [0, 10])
    def test_an_answer_in_the_second_of_the_send_is_in_the_next_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        talk: _Talk,
        asked: Item,
        minutes: int,
    ) -> None:
        """Given after the send, the project's first message or a later one,
        it reads earlier than it."""
        for sent in range(0, minutes + 1, 10):
            talk.say(_at(sent) + timedelta(milliseconds=400))
        self._save(session, container, asked, ANSWERED, _at(minutes))

        assert talk.changed() == [
            CHANGED_HEADING,
            f"{_z(_at(minutes))} · item {asked.seq}'s D1 answered by agent"
            " · document · Which stock?",
        ]

    @pytest.mark.parametrize(
        ("text", "what"), [(ANSWERED, "D1 answered"), (CARRIED_OUT, "A1 done")]
    )
    def test_an_answer_and_a_done_saved_late_are_in_the_next_list_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        talk: _Talk,
        asked: Item,
        text: str,
        what: str,
    ) -> None:
        """Stamped as Pilot's script wrote it, its save landed after a message
        that was sent in between."""
        talk.say(NINE)
        talk.say(_at(70))
        self._save(session, container, asked, text, _at(11))
        listed = [
            CHANGED_HEADING,
            f"2026-10-26T09:11:00Z · item {asked.seq}'s {what} by agent"
            " · document · Which stock?",
        ]

        assert talk.say(_at(71)) == listed
        assert talk.changed() == []

    def test_a_registration_begun_before_the_send_is_in_the_next_list(
        self, talk: _Talk
    ) -> None:
        """An item's time is the start of the transaction that adds it."""
        talk.say(NINE)
        talk.say(_at(10))
        late = talk.add(_at(10) - timedelta(seconds=3))

        assert talk.say(_at(20)) == _added(late)
        assert talk.changed() == []

    def test_a_change_an_hour_late_is_in_the_next_list_and_a_later_one_in_none(
        self, talk: _Talk
    ) -> None:
        talk.say(NINE)
        talk.say(_at(120))
        talk.add(_at(60) - timedelta(seconds=1), "Too late")
        late = talk.add(_at(60), "An hour late")

        assert talk.changed() == _added(late)

    def test_nothing_before_the_projects_first_message_is_late(
        self, talk: _Talk
    ) -> None:
        talk.say(NINE)
        talk.add(NINE - timedelta(seconds=1))

        assert talk.changed() == []


class TestBrought:
    """What a message brought is not listed again (V20)."""

    def test_a_change_two_messages_ago_is_listed_once(self, talk: _Talk) -> None:
        talk.say(NINE)
        change = talk.add(_at(5))
        assert talk.say(_at(6)) == _added(change)
        assert talk.say(_at(7)) == []

        assert talk.changed() == []

    def test_a_title_a_later_save_gave_lists_it_no_second_time(
        self, session: DbSession, talk: _Talk
    ) -> None:
        """A change is known by what changed and when."""
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.say(_at(6))
        change.title = "Stir the big pot"
        session.flush()

        assert talk.changed() == []

    def test_the_close_of_an_item_brought_as_added_is_a_change_of_its_own(
        self, session: DbSession, talk: _Talk, person: User
    ) -> None:
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.say(_at(6))
        change.done_at, change.done_cause_code = _at(5), "marked"
        change.done_by_user_id = person.id
        session.flush()

        assert talk.changed() == [
            CHANGED_HEADING,
            f"2026-10-26T09:05:00Z · item {change.seq} closed (marked by ada)"
            " · action · Stir the pot",
        ]

    def test_a_list_in_the_persons_words_brought_nothing(self, talk: _Talk) -> None:
        """A person can paste one: the brain's list is what the server wrote
        before their words."""
        talk.say(NINE)
        change = talk.add(_at(5))
        listed = talk.changed()
        talk.chat.reached(talk.person, "\n".join(listed), _at(6))

        assert talk.changed() == listed == _added(change)

    def test_a_change_only_an_unsent_message_listed_is_listed_again(
        self, talk: _Talk
    ) -> None:
        """The list of the start that failed reached no brain."""
        talk.say(NINE)
        change = talk.add(_at(5))
        talk.close(_at(60))
        talk.open()
        talk.start_fails(_at(61))

        assert talk.changed() == _added(change)

    def test_after_a_list_of_more_than_30_changes_nothing_is_listed(
        self, talk: _Talk
    ) -> None:
        """Those its line for the rest counts were brought too, the ones of
        the oldest named one's second among them."""
        talk.say(NINE)
        for _ in range(45):
            talk.add(_at(5))
        assert talk.say(_at(6))[1] == "15 earlier changes not listed"

        assert talk.changed() == []

    def test_after_two_such_lists_in_a_row_nothing_is_listed(self, talk: _Talk) -> None:
        """Each line for the rest counts from the message before its own."""
        talk.say(NINE)
        for minutes in range(1, 41):
            talk.add(_at(minutes / 10))
        assert talk.say(_at(5))[1] == "10 earlier changes not listed"
        for minutes in range(1, 36):
            talk.add(_at(5 + minutes / 10))
        assert talk.say(_at(10))[1] == "5 earlier changes not listed"

        assert talk.say(_at(11)) == []
        assert talk.changed() == []

    def test_a_late_change_older_than_those_named_is_not_taken_for_a_counted_one(
        self, talk: _Talk
    ) -> None:
        """The line for the rest counted one, and two are on record: which came
        late nothing says, and one listed twice is better than one lost."""
        talk.say(NINE)
        changes = [talk.add(_at(minutes)) for minutes in range(1, 32)]
        assert talk.say(_at(40)) == [
            CHANGED_HEADING,
            "1 earlier change not listed",
            *_added(*changes[1:])[1:],
        ]
        late = talk.add(_at(1.5))

        assert talk.say(_at(41)) == _added(changes[0], late)
        assert talk.changed() == []

    def test_a_late_change_is_not_taken_for_one_counted_from_hours_before(
        self, talk: _Talk
    ) -> None:
        """What the line for the rest counted is out of the next list's reach,
        and still told apart from what came late."""
        talk.say(NINE)
        talk.add(_at(5))
        for _ in range(30):
            talk.add(_at(170))
        assert talk.say(_at(180))[1] == "1 earlier change not listed"
        late = talk.add(_at(150))

        assert talk.say(_at(181)) == _added(late)
        assert talk.changed() == []

    def test_a_line_for_the_rest_still_tells_once_what_it_named_is_undone(
        self, session: DbSession, talk: _Talk, person: User
    ) -> None:
        """Closes undone since are no changes of the record any more."""
        talk.say(NINE)
        added = [talk.add(_at(minutes / 10)) for minutes in range(1, 6)]
        for item in [*added, *(talk.add(_at(-60)) for _ in range(27))]:
            item.done_at, item.done_cause_code = _at(5), "marked"
            item.done_by_user_id = person.id
        session.flush()
        assert talk.say(_at(6))[1] == "7 earlier changes not listed"
        for item in session.scalars(select(Item).where(Item.done_at.is_not(None))):
            item.done_at = item.done_cause_code = item.done_by_user_id = None
        session.flush()

        assert talk.changed() == []


class TestCap:
    """The newest 30, oldest first, after a line for the rest (V07)."""

    @pytest.mark.parametrize(
        ("count", "rest"),
        [
            (30, []),
            (31, ["1 earlier change not listed"]),
            (32, ["2 earlier changes not listed"]),
        ],
    )
    def test_the_newest_30_stand_after_a_line_for_the_rest(
        self, talk: _Talk, count: int, rest: list[str]
    ) -> None:
        talk.say(NINE)
        changes = [talk.add(_at(minutes)) for minutes in range(1, count + 1)]

        assert talk.changed() == [CHANGED_HEADING, *rest, *_added(*changes[-30:])[1:]]
