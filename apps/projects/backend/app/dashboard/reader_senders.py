"""Which messages of a conversation a person sent in one of Pilot's chats
(F165.4), read from Pilot's Turns: a reading names every message Pilot sends
alike, a chat's among them.

- **A Turn's message in the reading** is the first that holds its text from
  the Turn's `started_at` on and before the next Turn's, among the Turns of
  every Session that names the conversation. The Turn a Launch names is not
  asked: it started the process, which a later Turn can join.
- **The text** stands as it was sent or, where it opens on a skill, as the
  command Claude Code writes of it, `<command-message>`, `<command-name>`
  and the rest in `<command-args>`: the same words but for white space.
- **The words are the Turn's own**, never cut out of the message, which can
  hold a brief ahead of them.
- **A message sent again**, after its session was lost before it was
  answered, is a Turn with no author right after the first, its message the
  same: the person's message still, wherever of the two it is found.
- **The author is a person**: a Turn a session outside Pilot sent has a
  service user as its author.
"""

from __future__ import annotations

import re
import uuid
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from pilot_collection.reading import UserBlockSchema
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import Turn, User
from app.models.reference import UserKind
from app.schemas.projects import MemberSchema
from app.services.people_service import initials

_COMMAND = re.compile(
    r"<command-message>.*?</command-message>\n"
    r"<command-name>(.*?)</command-name>"
    r"(?:\n<command-args>(.*)</command-args>)?",
    re.DOTALL,
)
"""A message that opens on a skill, as Claude Code writes it."""

_THROUGH_PILOT = ("brief", None)
"""The writers a reading gives a message Pilot may have sent: a caller of
Claude Code's SDK, and none where the file does not say."""


@dataclass(frozen=True)
class Person:
    """The person who sent a message, as an avatar draws them, and their own
    words."""

    who: MemberSchema
    words: str


@dataclass(frozen=True)
class Sending:
    """A message Pilot sent into a conversation, from its Turn's start: of
    the Session `session`, and the person's who sent it, none where none
    did."""

    session: uuid.UUID
    at: datetime
    message: str
    person: Person | None


def sendings(db: Session, conversation: str) -> tuple[Sending, ...]:
    """What Pilot sent into the conversation of that id of Claude Code's, in
    the order it was sent, a message sent again taken with the first."""
    turns = db.execute(
        select(
            Turn.session_id,
            Turn.started_at,
            Turn.message,
            Turn.author_user_id,
            Turn.words,
            User.handle,
            User.name,
            User.avatar_slot,
        )
        .join(AgentSession, AgentSession.id == Turn.session_id)
        .outerjoin(
            User,
            and_(User.id == Turn.author_user_id, User.kind_code == UserKind.PERSON),
        )
        .where(AgentSession.conversation_id == conversation)
        .order_by(Turn.started_at, Turn.id)
    ).all()
    found: list[Sending] = []
    for turn in turns:
        if (
            found
            and turn.author_user_id is None
            and turn.session_id == found[-1].session
            and turn.message == found[-1].message
        ):
            continue
        person = (
            None
            if turn.handle is None
            else Person(
                MemberSchema(
                    handle=turn.handle,
                    name=turn.name,
                    initials=initials(turn.name),
                    avatar_slot=turn.avatar_slot,
                ),
                turn.words,
            )
        )
        found.append(Sending(turn.session_id, turn.started_at, turn.message, person))
    return tuple(found)


class Senders:
    """The people who sent the messages of one reading, which are asked of
    in the reading's order."""

    def __init__(self, sent: Sequence[Sending]) -> None:
        self._sent = sent
        self._found: set[int] = set()
        """The places in `sent` whose message the reading has shown."""

    def of(self, message: UserBlockSchema) -> Person | None:
        """The person who sent `message`; none where no Turn of a person's
        did."""
        if message.writer not in _THROUGH_PILOT:
            return None
        place = bisect_right(self._sent, message.at, key=lambda one: one.at) - 1
        if place < 0 or place in self._found:
            return None
        sending = self._sent[place]
        if sending.person is None or _words(message.text) != _words(sending.message):
            return None
        self._found.add(place)
        return sending.person


def _words(text: str) -> list[str]:
    """The words of a message, one Claude Code wrote as a command as it was
    sent."""
    command = _COMMAND.fullmatch(text)
    if command is None:
        return text.split()
    name, given = command.groups(default="")
    return [name, *given.split()]
