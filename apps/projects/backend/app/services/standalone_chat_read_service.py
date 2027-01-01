"""Chat's chats as a person reads them (F178.1, F178.2, F178.5, F182.1 to
F182.10; DB decisions 93 and 94, assertions 672, 677, 680, 682).

The list is read from Chat's own records alone, so it holds only the chats
Chat's first Send made (F182.2): every chat, everyone's (F182.1), by its last
message, newest first, a page at a time. Its find is case-blind and runs over
every chat: the title, the environment's repository and name, and "Pilot"
for a chat with Pilot (F178.1, F182.7).

A chat runs while it has an open run, and Claude is answering in it while
that run's Session is `held`, `starting` or `running` (DB 672). Its people
are the distinct authors of its runs' Turns, in the order of their first
(DB 677), read and never stored. It is unread for a person only while they
are among its people and a Turn of it ended after their read mark, or, with
none, after their first message to it (DB 680). One query has that rule, for one
person and for everybody (`_unread`).

A person's read mark is one per person and chat, moved to the moment they saw
the chat to its end (F182.9); their own connections alone hear of it, so
that their other devices drop the dot at once. Whether any chat is unread for
a person is read over every chat by the same rule, whatever page of the list
a browser holds, for Chat's tab (F175.4). For whom one is, everybody, is read
for the dot as Core has it (`core_badges.py`).

A chat's transcript chains its runs in order, a position being a run and a
`seq` (F182.8, F182.10; design 7 §3): Chat's own read, over the one read of
a Session's records (`read_records`).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, Subquery, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.exceptions import RecordNotFoundException
from app.models import (
    Environment,
    StandaloneChat,
    StandaloneChatRead,
    StandaloneChatRun,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import StandaloneChatKind, UserKind
from app.schemas.standalone_chats import StandaloneChatChangedSchema
from app.services.session_record_service import StoredRecord, read_records
from app.services.sse_connection_manager import Target
from app.services.standalone_chat_service import ChatEnvironment, chat_environment
from app.services.standalone_chat_use import ANSWERING, CHANNEL, EVENT_NAME
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

PILOT = "pilot"
"""What a chat with Pilot is found by, case-blind, in place of an
environment."""


@dataclass(frozen=True)
class ListedChat:
    """A chat as its row and its head read it, for one reader."""

    chat: StandaloneChat
    environment: ChatEnvironment | None
    running: bool
    answering: bool
    unread: bool
    people: list[User]


@dataclass(frozen=True)
class ChatPage:
    """A page of the list, and how many chats it holds after the page."""

    chats: list[ListedChat]
    more: int


@dataclass(frozen=True)
class ReadMark:
    """A person's read mark in a chat, and whether the chat is unread for
    them."""

    read_at: datetime
    unread: bool


@dataclass(frozen=True)
class TranscriptRun:
    """A run of a chat, as its transcript stands it."""

    id: uuid.UUID
    opened_at: datetime
    closed_at: datetime | None
    resumes: bool
    """Whether it resumes the chat's conversation, one an earlier run of the
    chat started; not once it closed before its session came up (F180.1,
    F180.4)."""


@dataclass(frozen=True)
class TranscriptPage:
    """A page of a chat's records across its runs, each with its run."""

    runs: list[TranscriptRun]
    records: list[tuple[uuid.UUID, StoredRecord]]
    more: bool


def read_marks_channel(handle: str) -> str:
    """The channel of Core's that the moves of a person's read marks go on."""
    return f"{CHANNEL}/{handle}"


class StandaloneChatReadService:
    """Reads Chat's chats and writes a person's read mark, in the caller's
    transaction."""

    def __init__(self, db: Session, container: "ServiceContainer") -> None:
        """Read the chats, a read mark's move told through `container`."""
        self.db = db
        self.container = container

    def chats(
        self, reader: User | None, find: str | None, offset: int, limit: int
    ) -> ChatPage:
        """The chats matching `find`, every one where it is None or blank, by
        last message, newest first, at most `limit` after the first
        `offset`, each as `reader` reads it; none of them unread for a caller
        who is no person yet."""
        text = (find or "").strip()
        where = [_matches(text)] if text else []
        total = self.db.scalar(
            select(func.count(StandaloneChat.id))
            .outerjoin(Environment, Environment.id == StandaloneChat.environment_id)
            .where(*where)
        )
        # Its rows put each chat's environment in the session for
        # `chat_environment`.
        rows = self.db.execute(
            select(StandaloneChat, Environment)
            .outerjoin(Environment, Environment.id == StandaloneChat.environment_id)
            .where(*where)
            .order_by(StandaloneChat.last_message_at.desc(), StandaloneChat.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        listed = self._listed([row[0] for row in rows], reader)
        return ChatPage(listed, max(0, (total or 0) - offset - len(listed)))

    def chat(self, chat_id: uuid.UUID, reader: User | None) -> ListedChat:
        """The chat, as `reader` reads it.

        Raises:
            RecordNotFoundException: No chat has the id
        """
        (listed,) = self._listed([self.require(chat_id)], reader)
        return listed

    def any_unread(self, reader: User | None) -> bool:
        """Whether any chat is unread for `reader`, by the rule of a row's
        (DB 680); none for a caller who is no person yet."""
        if reader is None:
            return False
        return bool(self.db.scalar(select(select(_unread(reader.id)).exists())))

    def unread_since(
        self, reader_id: uuid.UUID | None = None
    ) -> dict[uuid.UUID, datetime]:
        """Each person for whom a chat is unread, by the rule of a row's (DB
        680), with the end of the first Turn that makes one so; with
        `reader_id`, that person alone, where one is unread for them."""
        unread = _unread(reader_id)
        return dict(
            self.db.execute(
                select(unread.c.reader_id, func.min(unread.c.ended_at))
                .join(User, User.id == unread.c.reader_id)
                .where(User.kind_code == UserKind.PERSON)
                .group_by(unread.c.reader_id)
            ).all()
        )

    def require(self, chat_id: uuid.UUID) -> StandaloneChat:
        """The chat.

        Raises:
            RecordNotFoundException: No chat has the id
        """
        chat = self.db.get(StandaloneChat, chat_id)
        if chat is None:
            raise RecordNotFoundException("Standalone chat", str(chat_id))
        return chat

    def read(self, chat_id: uuid.UUID, person: User) -> ReadMark:
        """`person` saw the chat to its end now: their read mark in it
        written, overwritten where they had one (DB 680), and their own
        connections told once this commits.

        Raises:
            RecordNotFoundException: No chat has the id
        """
        chat = self.require(chat_id)
        read_at = self.db.scalars(
            insert(StandaloneChatRead)
            .values(user_id=person.id, standalone_chat_id=chat.id, read_at=func.now())
            .on_conflict_do_update(
                index_elements=[
                    StandaloneChatRead.user_id,
                    StandaloneChatRead.standalone_chat_id,
                ],
                set_={"read_at": func.now()},
            )
            .returning(StandaloneChatRead.read_at)
        ).one()
        # A person's row has a subject (`ck_users_person`).
        assert person.subject is not None
        after_commit(
            _ReadMoved(
                self.container, person.id, person.subject, person.handle, chat.id
            )
        )
        (listed,) = self._listed([chat], person)
        return ReadMark(read_at, listed.unread)

    def transcript(
        self, chat_id: uuid.UUID, run_id: uuid.UUID | None, after: int, limit: int
    ) -> TranscriptPage:
        """The chat's records after the position `run_id` and `after`, the
        run's record number, or after `after` in its first run where
        `run_id` is None, across its runs in order, at most `limit`; and
        every run of it.

        Raises:
            RecordNotFoundException: No chat has the id, or no run of it has
                `run_id`
        """
        self.require(chat_id)
        runs = self._runs(chat_id)
        ids = [run.id for run in runs]
        start = 0
        if run_id is not None:
            if run_id not in ids:
                raise RecordNotFoundException("Standalone chat run", str(run_id))
            start = ids.index(run_id)
        records: list[tuple[uuid.UUID, StoredRecord]] = []
        for index in range(start, len(ids)):
            left = limit + 1 - len(records)
            if left == 0:
                break
            page = read_records(
                self.db, ids[index], after=after if index == start else 0, limit=left
            )
            records.extend((ids[index], stored) for stored in page)
        return TranscriptPage(runs, records[:limit], len(records) > limit)

    def _runs(self, chat_id: uuid.UUID) -> list[TranscriptRun]:
        """The chat's runs in order, by their Sessions' creation."""
        rows = self.db.execute(
            select(
                StandaloneChatRun.id,
                AgentSession.created_at,
                StandaloneChatRun.closed_at,
                AgentSession.conversation_id,
                AgentSession.started_at,
            )
            .join(AgentSession, AgentSession.id == StandaloneChatRun.id)
            .where(StandaloneChatRun.standalone_chat_id == chat_id)
            .order_by(AgentSession.created_at, AgentSession.id)
        ).all()
        runs = []
        started: set[str] = set()
        for run_id, opened_at, closed_at, conversation_id, came_up in rows:
            resumes = conversation_id in started and (
                closed_at is None or came_up is not None
            )
            runs.append(TranscriptRun(run_id, opened_at, closed_at, resumes))
            if conversation_id is not None:
                started.add(conversation_id)
        return runs

    def _listed(
        self, chats: Sequence[StandaloneChat], reader: User | None
    ) -> list[ListedChat]:
        """The chats as `reader` reads them, in their order."""
        ids = [chat.id for chat in chats]
        people = self._people(ids)
        open_runs = dict(
            self.db.execute(
                select(StandaloneChatRun.standalone_chat_id, AgentSession.state_code)
                .join(AgentSession, AgentSession.id == StandaloneChatRun.id)
                .where(
                    StandaloneChatRun.standalone_chat_id.in_(ids),
                    StandaloneChatRun.closed_at.is_(None),
                )
            ).all()
        )
        unread: set[uuid.UUID] = set()
        if reader is not None:
            turns = _unread(reader.id)
            unread = set(
                self.db.scalars(
                    select(turns.c.chat_id).distinct().where(turns.c.chat_id.in_(ids))
                )
            )
        listed = []
        for chat in chats:
            state = open_runs.get(chat.id)
            listed.append(
                ListedChat(
                    chat=chat,
                    environment=chat_environment(self.db, chat),
                    running=chat.id in open_runs,
                    answering=state in ANSWERING,
                    unread=chat.id in unread,
                    people=people.get(chat.id, []),
                )
            )
        return listed

    def _people(self, chat_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[User]]:
        """Each chat's people: the distinct authors of its runs' Turns, in
        the order of their first (DB 677)."""
        first = func.min(Turn.id)
        rows = self.db.execute(
            select(StandaloneChatRun.standalone_chat_id, User)
            .join(Turn, Turn.session_id == StandaloneChatRun.id)
            .join(User, User.id == Turn.author_user_id)
            .where(StandaloneChatRun.standalone_chat_id.in_(chat_ids))
            .group_by(StandaloneChatRun.standalone_chat_id, User.id)
            .order_by(StandaloneChatRun.standalone_chat_id, first)
        )
        people: dict[uuid.UUID, list[User]] = {}
        for chat_id, person in rows:
            people.setdefault(chat_id, []).append(person)
        return people


def _unread(reader_id: uuid.UUID | None) -> Subquery:
    """The Turns that make a chat unread for somebody (DB 680): `reader_id`,
    who has not seen it, its `chat_id` and when it `ended_at`. They are among
    the chat's people, and it ended after their read mark, or, with none,
    after their first message to it. With `reader_id` given it is about that
    one alone, with None about everybody."""
    first = (
        select(
            StandaloneChatRun.standalone_chat_id.label("chat_id"),
            Turn.author_user_id.label("reader_id"),
            func.min(Turn.started_at).label("at"),
        )
        .join(Turn, Turn.session_id == StandaloneChatRun.id)
        .where(
            Turn.author_user_id.is_not(None)
            if reader_id is None
            else Turn.author_user_id == reader_id
        )
        .group_by(StandaloneChatRun.standalone_chat_id, Turn.author_user_id)
        .subquery()
    )
    return (
        select(first.c.reader_id, first.c.chat_id, Turn.ended_at)
        .select_from(StandaloneChatRun)
        .join(Turn, Turn.session_id == StandaloneChatRun.id)
        .join(first, first.c.chat_id == StandaloneChatRun.standalone_chat_id)
        .outerjoin(
            StandaloneChatRead,
            and_(
                StandaloneChatRead.standalone_chat_id == first.c.chat_id,
                StandaloneChatRead.user_id == first.c.reader_id,
            ),
        )
        .where(Turn.ended_at > func.coalesce(StandaloneChatRead.read_at, first.c.at))
        .subquery()
    )


def _matches(text: str) -> ColumnElement[bool]:
    """Whether a chat matches the find `text`, case-blind: its title, its
    environment's repository or name, or, for a chat with Pilot, `PILOT`."""
    matches = [
        StandaloneChat.title.icontains(text, autoescape=True),
        Environment.repo.icontains(text, autoescape=True),
        Environment.name.icontains(text, autoescape=True),
    ]
    if text.casefold() in PILOT:
        matches.append(StandaloneChat.kind_code == StandaloneChatKind.PILOT)
    return or_(*matches)


@dataclass(frozen=True)
class _ReadMoved:
    # `after_commit()` runs a callback equal to one it holds once.
    container: "ServiceContainer"
    person_id: uuid.UUID
    subject: str
    handle: str
    chat_id: uuid.UUID

    def __call__(self) -> None:
        self.container.core_badges().changed(self.person_id)
        payload = StandaloneChatChangedSchema(
            chat_id=self.chat_id, change="read", run_id=None
        )
        self.container.page_events().send(
            [Target.subject(self.subject)],
            payload.model_dump(mode="json"),
            EVENT_NAME,
            "chat",
            channel=read_marks_channel(self.handle),
        )
