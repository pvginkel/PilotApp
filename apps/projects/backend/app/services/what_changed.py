"""What changed in a project's record since the message before in its chats
(design 3 §5.3; F38.5): the list that the opening brief of a project's chat
and every later message of it carry before the person's words
(`what_changed`).

Both count from the previous message by one rule: the latest with an author,
in any chat of the project, its definition chat among them, that reached the
brain (`_reached`). The server's own turns have no author and carry no list.

A change is dated by the time the record keeps for it, and can reach the
record after that time: an answer of Pilot's has the time its script wrote in
the file, an item that of the start of the transaction adding it. So the list
takes in the changes dated up to `LATE` before the previous message too, and
leaves out those a message brought already, which the lists in the Turns'
`message` say (`_owed`).
"""

import re
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import chain, pairwise

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.engine.views import utc_time
from app.models import (
    Block,
    Chat,
    Item,
    PlanNote,
    Project,
    ProjectTransition,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import RecordKind, TransitionKind
from app.services.relay_send import SEND_FAILED
from app.services.relay_service import STOPPED_UNSENT
from app.services.session_record_service import each_record, read_records

CHANGED_HEADING = (
    "What changed in the record since the chat message before this one, oldest first:"
)

LISTED_MAX = 30
"""The most changes a list names, the newest."""

LATE = timedelta(hours=1)
"""How long after its own time a change may reach the record and still be in
the next message's list."""

_REST = re.compile(r"(\d+) earlier changes? not listed")


@dataclass(frozen=True)
class _Change:
    """One change to the record, as a line of a list."""

    at: datetime
    rank: int
    """Its place among the changes of one moment."""
    what: str
    more: str
    """The rest of its line: who made it and the title of what it is on,
    which a later save may give it."""

    @property
    def named(self) -> str:
        """How every list that has the change names it: when, and what."""
        return f"{utc_time(self.at)} · {self.what}"

    @property
    def line(self) -> str:
        return f"{self.named} {self.more}"


@dataclass(frozen=True)
class _Message:
    """A person's message that reached the brain, and the list it brought."""

    sent: datetime
    """The second it was sent in, whole: the record cuts the time of an
    answer and of a close to the second, so one made after the send can read
    earlier than it."""
    gone: datetime
    """When it went out, its list composed before."""
    lines: Sequence[str]
    """Its list's lines, the oldest first, with what follows them in the
    message; none where it brought no list."""
    rest: int
    """The older changes its list counts and does not name."""

    def brought(
        self, changes: Sequence[_Change], since: datetime, told: Collection[_Change]
    ) -> set[_Change]:
        """The changes of `changes`, the record's now, that its list brought,
        having counted from `since` and left out `told`: those it names, and
        those its line for the rest counts, the others up to the oldest it
        names. Where the record now has more of these than it counted, some
        came after it; nothing says which, so it brought none of them."""
        named = {
            change
            for change in changes
            if any(line.startswith(f"{change.named} ") for line in self.lines)
        }
        if not self.rest:
            return named
        oldest = self.lines[0].partition(" · ")[0]
        rest = {
            change
            for change in changes
            if change.at >= since and utc_time(change.at) <= oldest
        }.difference(named, told)
        return named | rest if len(rest) <= self.rest else named


def what_changed(db: Session, project: Project) -> list[str]:
    """The lines of the list the project's next message carries, under
    `CHANGED_HEADING`, oldest first: an item added and one closed, a block of
    an item answered or done, a plan note added and one struck, and the
    project paused or resumed, whoever did it. A task's status move is none of
    them: no time dates one. The newest `LISTED_MAX` are named, after a line
    counting the others. No line where nothing changed, nor while no message
    of the project's chats has reached the brain: a project's first brief
    carries its state."""
    owed = _owed(db, project)
    if not owed:
        return []
    lines = [change.line for change in owed[-LISTED_MAX:]]
    rest = len(owed) - len(lines)
    if rest:
        lines.insert(0, f"{rest} earlier change{'' if rest == 1 else 's'} not listed")
    return [CHANGED_HEADING, *lines]


def _owed(db: Session, project: Project) -> list[_Change]:
    """The changes that no message of the project's chats brought, dated since
    `LATE` before the previous one, and never before the first of all, oldest
    first."""
    chats = db.scalars(
        select(AgentSession.id)
        .join(Chat, Chat.id == AgentSession.id)
        .join(Turn, Turn.session_id == AgentSession.id)
        .where(
            Chat.project_id == project.id,
            # Every line a turn prints names its conversation, so a Session
            # with none reached no brain.
            AgentSession.conversation_id.is_not(None),
        )
        .group_by(AgentSession.id)
        # A project has one chat open at a time.
        .order_by(func.min(Turn.id))
    ).all()
    first = next(chain.from_iterable(_reached(db, chat) for chat in chats), None)
    if first is None:
        return []

    def counted_from(previous: _Message) -> datetime:
        return max(previous.sent - LATE, first.sent)

    latest = chain.from_iterable(reversed(_reached(db, chat)) for chat in chats[::-1])
    previous = next(latest)
    since = reach = counted_from(previous)
    # The messages whose lists may have a change in reach, the latest first,
    # each with what its list counted from. A line for the rest has its count
    # alone, which is held against all its list counted, so one takes the
    # reach back to there.
    lists: list[tuple[_Message, datetime]] = []
    for message, before in pairwise(chain([previous], latest)):
        if message.gone < reach:
            break
        lists.append((message, counted_from(before)))
        if message.rest:
            reach = min(reach, counted_from(before))
    changes = _changes(db, project, reach)
    told: set[_Change] = set()
    for message, counted in reversed(lists):
        told |= message.brought(changes, counted, told)
    return [change for change in changes if change.at >= since and change not in told]


def _reached(db: Session, session_id: uuid.UUID) -> list[_Message]:
    """The messages of the chat `session_id` that reached the brain, in order:
    of its Turns with an author, none before the message its brain printed its
    first line for, whose chat's start failed or was stopped before the brain
    spoke, nor one whose send failed (F125) or that a Stop ended before it was
    sent (F67.1). That first line can be in a later Turn, the server's own,
    where the relay sent the message again to a new controller session
    (`RelayService._carrying_on`)."""
    printed = read_records(db, session_id, kind=RecordKind.CLAUDE, limit=1)
    if not printed:
        return []
    unsent = {
        stored.record.turn_id
        for ended in (SEND_FAILED, STOPPED_UNSENT)
        for stored in each_record(db, session_id, RecordKind.SERVER, ended)
    }
    sent = {
        stored.record.turn_id: stored.record.at
        for stored in each_record(db, session_id, RecordKind.SEND)
    }
    first = (
        select(func.max(Turn.seq))
        .where(
            Turn.session_id == session_id,
            Turn.author_user_id.is_not(None),
            Turn.seq <= printed[0].turn,
        )
        .scalar_subquery()
    )
    messages = []
    for turn_id, gone, message, words in db.execute(
        select(Turn.id, Turn.started_at, Turn.message, Turn.words)
        .where(
            Turn.session_id == session_id,
            Turn.author_user_id.is_not(None),
            Turn.seq >= first,
        )
        .order_by(Turn.seq)
    ):
        if turn_id not in unsent:
            # A Turn with an author has their words.
            assert words is not None
            lines, rest = _list_in(message.removesuffix(words))
            messages.append(
                _Message(sent[turn_id].replace(microsecond=0), gone, lines, rest)
            )
    return messages


def _list_in(before_words: str) -> tuple[list[str], int]:
    """The lines of the list in what a message carries before the person's
    words (`_Message.lines`), and the count of its line for the rest. A
    brief's state comes before its list, so the last heading is the list's."""
    _, heading, listed = before_words.rpartition(f"{CHANGED_HEADING}\n")
    if not heading:
        return [], 0
    lines = listed.split("\n")
    rest = _REST.fullmatch(lines[0])
    return (lines, 0) if rest is None else (lines[1:], int(rest[1]))


def _changes(db: Session, project: Project, since: datetime) -> list[_Change]:
    """The project's changes dated `since` or later, oldest first."""
    changes: list[_Change] = []
    closer = aliased(User)
    for item, done_by in db.execute(
        select(Item, closer.handle)
        .outerjoin(closer, closer.id == Item.done_by_user_id)
        .where(
            Item.project_id == project.id,
            (Item.created_at >= since) | (Item.done_at >= since),
        )
        .order_by(Item.seq)
    ):
        named = f"· {item.kind_code} · {item.title or '(no title)'}"
        if item.created_at >= since:
            changes.append(_Change(item.created_at, 0, f"item {item.seq} added", named))
        if item.done_at is not None and item.done_at >= since:
            by = "" if done_by is None else f" by {done_by}"
            changes.append(
                _Change(
                    item.done_at,
                    2,
                    f"item {item.seq} closed",
                    f"({item.done_cause_code}{by}) {named}",
                )
            )
    for block, seq, kind, title, by in db.execute(
        select(Block, Item.seq, Item.kind_code, Item.title, User.handle)
        .join(Item, Item.id == Block.document_id)
        .outerjoin(User, User.id == Block.answered_by_user_id)
        .where(
            Item.project_id == project.id,
            (Block.answered_at >= since) | (Block.done_at >= since),
        )
        .order_by(Item.seq, Block.position)
    ):
        given = "" if by is None else f"by {by} "
        for at, what in ((block.answered_at, "answered"), (block.done_at, "done")):
            if at is not None and at >= since:
                changes.append(
                    _Change(
                        at,
                        1,
                        f"item {seq}'s {block.local_id} {what}",
                        f"{given}· {kind} · {title or '(no title)'}",
                    )
                )
    for note in db.scalars(
        select(PlanNote)
        .where(
            PlanNote.project_id == project.id,
            (PlanNote.created_at >= since) | (PlanNote.deleted_at >= since),
        )
        .order_by(PlanNote.id)
    ):
        on = "the plan" if note.plan_task_id is None else f"task {note.plan_task_id}"
        more = f"on {on} · {note.summary}"
        if note.created_at >= since:
            changes.append(
                _Change(note.created_at, 3, f"note {note.note_id} added", more)
            )
        if note.deleted_at is not None and note.deleted_at >= since:
            changes.append(
                _Change(note.deleted_at, 4, f"note {note.note_id} struck", more)
            )
    for transition, at, by in db.execute(
        select(ProjectTransition.kind_code, ProjectTransition.at, User.handle)
        .join(User, User.id == ProjectTransition.by_user_id)
        .where(
            ProjectTransition.project_id == project.id,
            ProjectTransition.kind_code.in_(
                [TransitionKind.PAUSED, TransitionKind.RESUMED]
            ),
            ProjectTransition.at >= since,
        )
        .order_by(ProjectTransition.id)
    ):
        changes.append(_Change(at, 5, f"the project {transition}", f"by {by}"))
    return sorted(changes, key=lambda change: (change.at, change.rank))
