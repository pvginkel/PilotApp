"""A project's conversations as its timeline draws them (F150.24; DB decision
87, assertion 641): each placed among the Items where it opened, titled from
its caller's messages, with whether Pilot answers in it. Both the place and
the title are derived at each read and never stored, and no conversation is
an Item: it stays out of `items`, `timeline.json` and `list_items`.

The title is Claude Code's session-title rule as KubeCoder copies it
(`pvginkel/KubeCoder` `worker/internal/session/title.go`,
`normalizeCandidates`), each message read as that function reads one
candidate, over the Turns' `words` alone, which Pilot's brief is never in
(DB 336). Its order is the record's own: the newest message that resolves,
where title.go takes Claude's last prompt raw and normalizes the first.
title.go's `<bash-input>` branch, which the record's rule does not list, is
not taken.
"""

import re
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Conversation, Environment, Item, Turn
from app.models import Session as AgentSession
from app.schemas.links import EnvironmentNameSchema
from app.schemas.timeline import TimelineConversationSchema
from app.services.session_start_service import STOPPABLE

TITLE_MAX = 200
"""The longest a title runs, in UTF-16 code units, before it is cut."""

_COMMAND_NAME = re.compile(r"<command-name>(.*?)</command-name>")
"""A slash command, which Claude Code writes into the prompt as its name's
tag; the message is passed over and its name kept for the fallback."""

_PASSED_OVER = re.compile(
    r"^(?:\s*<[a-z][\w-]*[\s>]|\[Request interrupted by user[^\]]*\])", re.ASCII
)
"""A message opening with an XML-like tag or an interrupt marker. ASCII as
title.go's RE2 classes are."""


@dataclass(frozen=True)
class _Reading:
    """One message as the title reads it: the title it resolves to, or the
    slash command it names."""

    title: str | None
    command: str | None


def title(words: Sequence[str], environment: str, caller_session: str | None) -> str:
    """The conversation's title from its caller's messages `words`, in the
    order they were sent: the newest that resolves; where none does, the
    first slash command one names, else the `environment`'s name and the
    caller's session."""
    readings = [_read(message) for message in words]
    for reading in reversed(readings):
        if reading.title is not None:
            return reading.title
    for reading in readings:
        if reading.command:
            return reading.command
    if caller_session is None:
        return environment
    return f"{environment} · {caller_session}"


def on_timeline(
    db: Session, project_id: uuid.UUID, items: Sequence[Item]
) -> list[TimelineConversationSchema]:
    """The project's Conversations, open and closed, in the order they
    opened, each placed among `items`, the project's every Item in `seq`
    order: before the first born after its Session's creation, else after
    the last (DB 641)."""
    rows = db.execute(
        select(Conversation, Environment, AgentSession)
        .join(AgentSession, AgentSession.id == Conversation.id)
        .join(Environment, Environment.id == Conversation.caller_environment_id)
        .where(Conversation.project_id == project_id)
        .order_by(AgentSession.created_at, Conversation.id)
    ).all()
    if not rows:
        return []
    # The server's own Turns, and so Pilot's brief, carry no words (DB 336).
    words: dict[uuid.UUID, list[str]] = defaultdict(list)
    for session_id, each in db.execute(
        select(Turn.session_id, Turn.words)
        .where(Turn.session_id.in_([conversation.id for conversation, _, _ in rows]))
        .order_by(Turn.session_id, Turn.seq)
    ):
        if each is not None:
            words[session_id].append(each)
    placed: list[TimelineConversationSchema] = []
    # The first Item born after an opening comes no earlier for a later
    # opening, so the scan for each conversation goes on from the last's.
    at = 0
    for conversation, environment, session in rows:
        while at < len(items) and items[at].created_at <= session.created_at:
            at += 1
        answering = session.state_code in STOPPABLE
        placed.append(
            TimelineConversationSchema(
                id=conversation.id,
                before=items[at].id if at < len(items) else None,
                opened_at=session.created_at,
                title=title(
                    words[conversation.id],
                    environment.name,
                    conversation.caller_session,
                ),
                environment=EnvironmentNameSchema(
                    id=environment.id, name=environment.name
                ),
                session=conversation.caller_session,
                answering=answering,
                answering_since=session.turn_started_at if answering else None,
                closed_at=conversation.closed_at,
                close_cause=conversation.close_cause_code,
            )
        )
    return placed


def _read(message: str) -> _Reading:
    """A message as title.go's `normalizeCandidates` reads one candidate:
    line breaks to spaces and trimmed; one naming a slash command passed over
    with its name, and one opening with an XML-like tag or an interrupt marker
    passed over; any other its title, cut at `TITLE_MAX`."""
    text = message.replace("\n", " ").strip()
    if not text:
        return _Reading(None, None)
    if named := _COMMAND_NAME.search(text):
        return _Reading(None, named.group(1))
    if _PASSED_OVER.match(text):
        return _Reading(None, None)
    return _Reading(_cut(text), None)


def _cut(text: str) -> str:
    """`text` cut at `TITLE_MAX` UTF-16 code units, trimmed and ended in "…",
    where it runs longer; a character that would straddle the bound, one
    outside the Basic Multilingual Plane, dropped whole."""
    units = 0
    for at, character in enumerate(text):
        width = 2 if ord(character) > 0xFFFF else 1
        if units + width > TITLE_MAX:
            return text[:at].strip() + "…"
        units += width
    return text
