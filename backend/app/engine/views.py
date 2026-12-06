"""The read-only views rendered from the rows: `reference.json` at the tree's
root, and `timeline.json` and `chat.md` in every project's folder (DB
decisions 34 and 49, TD §7.1.1, design 1 §8, design 3 §10)."""

import json
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.bus import EngineBus, ProjectChanged, TreeHashMoved
from app.engine.closed_chats import ClosedChats
from app.engine.paths import (
    CHAT,
    TIMELINE,
    attachment_path,
    brief_path,
    folder,
    sha256_hex,
    tree_path,
)
from app.engine.pilot_notes import (
    StandingAlert,
    StandingNote,
    standing_alerts,
    standing_notes,
)
from app.models import (
    Attachment,
    CardTransition,
    Chat,
    ConfirmationReason,
    Conversation,
    Document,
    Environment,
    Item,
    ItemAttachment,
    ItemKind,
    Project,
    User,
    Wait,
    WaitFiring,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import ChatKind, RecordKind, SessionState, TaskStatus
from app.services.current_line import TOOL_BLOCKS
from app.services.effect_service import EFFECT
from app.services.people_service import AGENT_HANDLE
from app.services.session_record_service import (
    StoredRecord,
    each_record,
    last_record,
)
from app.services.start_gate import CHAT_KIND, CONVERSATION_KIND, JOB_KIND, WORK_KIND

_TRANSCRIPT_KINDS = (CHAT_KIND, CONVERSATION_KIND)
"""The Session Kinds whose records `chat.md` shows."""

READONLY = (
    "a projection of the record; an edit is reverted"
    " — the timeline is edited through the tools"
)
"""Each view's top-level `readonly` line (design 1 §8); `chat.md` opens with
it as an HTML comment."""

CHAT_HEADING = "Chat"

CONVERSATION_HEADING = "Conversation with a session in"
"""How a Conversation's heading in `chat.md` opens, its caller after it
(`caller_named`)."""


@dataclass(frozen=True)
class Rendering:
    """A view's text, and the hash of its bytes computed on render."""

    text: str
    hash: str


@dataclass(frozen=True)
class ListedChat:
    """A chat of a project, when it opened, its Session's creation, and its
    Session's state."""

    chat: Chat
    opened_at: datetime
    state: SessionState


@dataclass(frozen=True)
class _Transcript:
    """A chat or a conversation in `chat.md`: its Session, what its heading
    names it, and when it opened and closed."""

    session_id: uuid.UUID
    named: str
    opened_at: datetime
    closed_at: datetime | None


@dataclass(frozen=True)
class _Said:
    """One paragraph of a chat in `chat.md`: a person's message, by their
    handle, or Pilot's, by none: a text block or an effect's line."""

    place: tuple[int, int, int]
    author: str | None
    at: datetime
    text: str


class ViewService:
    def __init__(
        self, db: Session, engine_bus: EngineBus, closed_chats: ClosedChats
    ) -> None:
        self.db = db
        self.engine_bus = engine_bus
        self.closed_chats = closed_chats

    def confirmation_reasons(self) -> list[ConfirmationReason]:
        """The reasons in `reference.json`'s order, which a fault naming them
        prints."""
        return list(
            self.db.scalars(
                select(ConfirmationReason).order_by(ConfirmationReason.code)
            )
        )

    def reference(self) -> Rendering:
        """The reference values the agent writes from a closed list."""
        kinds = self.db.scalars(select(ItemKind).order_by(ItemKind.code))
        return render_json(
            {
                "readonly": READONLY,
                "confirmation_reasons": [
                    {
                        "code": reason.code,
                        "name": reason.name,
                        "description": reason.description,
                        "asks_under_autopilot": reason.asks_under_autopilot,
                    }
                    for reason in self.confirmation_reasons()
                ],
                "item_kinds": [
                    {"code": kind.code, "name": kind.name, "form": kind.form}
                    for kind in kinds
                ],
                "task_statuses": [status.value for status in TaskStatus],
            }
        )

    def timeline(self, project: Project) -> Rendering:
        """The project's timeline: the project's state, its items in order,
        and its attachments, in the files' vocabulary; a wait in `add_item`'s
        shape, with its firings in order and, once marked, its note (TD
        §7.1); a done work item with its note, Pilot's reason for closing it
        for good, none after any other close (DB 350); a debrief's notice its
        Item's row with Pilot's lines on the debrief of each Work it carries,
        in the Works' order, as `notable`, and no debrief (DB 611, 328); a prose
        item with Pilot's notes and alert standing on it (F74.2); a work item,
        a job's among them, with its run's facts and its Session's state as
        the record holds them (`_run`) and its brief's path (`_briefs`)."""
        rows = self.db.execute(
            select(
                Item,
                Document.id.is_not(None).label("prose"),
                Document.path,
                Document.summary,
                Document.published_hash,
            )
            .outerjoin(Document, Document.id == Item.id)
            .where(Item.project_id == project.id)
            .order_by(Item.seq)
        ).all()
        prose_ids = [item.id for item, prose, _, _, _ in rows if prose]
        notes = standing_notes(self.db, prose_ids)
        alerts = standing_alerts(self.db, prose_ids)
        attachments = list(
            self.db.scalars(
                select(Attachment)
                .where(Attachment.project_id == project.id)
                .order_by(Attachment.batch, Attachment.filename)
            )
        )
        hung: dict[uuid.UUID, list[dict[str, str]]] = {}
        for item_id, attachment in self.db.execute(
            select(ItemAttachment.item_id, Attachment)
            .join(Attachment, Attachment.id == ItemAttachment.attachment_id)
            .where(Attachment.project_id == project.id)
            .order_by(ItemAttachment.position)
        ):
            hung.setdefault(item_id, []).append(_attachment_ref(attachment))
        waits = {
            wait.id: wait
            for wait in self.db.scalars(
                select(Wait)
                .join(Item, Item.id == Wait.id)
                .where(Item.project_id == project.id)
            )
        }
        works = {
            work.id: (work, run)
            for work, run in self.db.execute(
                select(Work, AgentSession)
                .join(AgentSession, AgentSession.id == Work.id)
                .where(Work.project_id == project.id)
            )
        }
        briefs = _briefs([item for item, _, _, _, _ in rows], works)
        notable: dict[uuid.UUID, list[str]] = {}
        for item, _, _, _, _ in rows:
            if item.id not in works:
                continue
            carried, _ = works[item.id]
            if carried.debrief_notice_id is None:
                continue
            lines = notable.setdefault(carried.debrief_notice_id, [])
            if carried.debrief_notable is not None:
                lines.append(carried.debrief_notable)
        firings: dict[uuid.UUID, list[tuple[WaitFiring, CardTransition | None]]] = {}
        for firing, transition in self.db.execute(
            select(WaitFiring, CardTransition)
            .outerjoin(CardTransition, CardTransition.id == WaitFiring.transition_id)
            .join(Item, Item.id == WaitFiring.wait_id)
            .where(Item.project_id == project.id)
            .order_by(WaitFiring.wait_id, WaitFiring.seq)
        ):
            firings.setdefault(firing.wait_id, []).append((firing, transition))
        handles = self._handles(
            {
                user_id
                for item, _, _, _, _ in rows
                for user_id in (item.for_user_id, item.done_by_user_id)
                if user_id is not None
            }
            | {
                firing.requested_by_user_id
                for taken in firings.values()
                for firing, _ in taken
                if firing.requested_by_user_id is not None
            }
        )
        return render_json(
            {
                "readonly": READONLY,
                "project": {
                    "id": str(project.id),
                    "folder": folder(project),
                    "name": project.name,
                    "state": project.state_code.value,
                    "archived": project.archived,
                    "autopilot": project.autopilot,
                },
                "items": [
                    _item(
                        item,
                        # A registered document before its text has no file.
                        None if published_hash is None else path,
                        summary,
                        handles,
                        hung.get(item.id, []),
                        waits.get(item.id),
                        firings.get(item.id, []),
                        works.get(item.id),
                        briefs.get(item.id),
                    )
                    | (
                        _notes(notes.get(item.id, []), alerts.get(item.id))
                        if prose
                        else {}
                    )
                    | ({"notable": notable[item.id]} if item.id in notable else {})
                    for item, prose, path, summary, published_hash in rows
                ],
                "attachments": [
                    {
                        **_attachment_ref(attachment),
                        "title": attachment.title,
                        "source": _source(attachment),
                    }
                    for attachment in attachments
                ],
            }
        )

    def timeline_moved(self, project: Project) -> None:
        """Tell the bus the project's timeline has a new hash, and that what
        its screens show moved, once the transaction commits."""
        self._timeline_hash_moved(project)
        self.engine_bus.emit(ProjectChanged(project.id))

    def run_moved(self, session: AgentSession) -> None:
        """The Session's state moved, or its environment or controller
        session was set or cleared: when it is a work item's or a job's, tell
        the bus its project's timeline, whose row names all three, has a new
        hash, once the transaction commits. Called after the write: the hash
        is the timeline's as the transaction has it at the call. What the
        screens show of the run moves through `work_moved`, so no
        `ProjectChanged` goes with it."""
        if session.kind_code in (WORK_KIND, JOB_KIND):
            self._timeline_hash_moved(self.db.get_one(Project, session.project_id))

    def _timeline_hash_moved(self, project: Project) -> None:
        self.engine_bus.emit(
            TreeHashMoved(tree_path(project, TIMELINE), self.timeline(project).hash)
        )

    def chat(self, project: Project) -> Rendering:
        """The project's chats and its conversations as `chat.md` gives them
        (design 3 §10; F150.12): in their order (`_transcripts`), each under
        a heading that names it, a conversation's with its caller, and its
        opening stamp, and ending with its close's, or "Open"; in each, the
        messages from the `send` records, each under its author's handle, a
        conversation's the service user's, their words verbatim, and Pilot's
        text, the main thread's `assistant` text blocks alone, with each
        effect's line where its call ran, every record read through the one
        read function; a closed one's kept (`_closed_conversation`)."""
        paragraphs = [f"<!-- {READONLY} -->"]
        for listed in self._transcripts(project.id):
            paragraphs.append(
                f"## {listed.named} · opened {utc_time(listed.opened_at)}"
            )
            closed = listed.closed_at
            paragraphs.extend(
                self._conversation(listed.session_id)
                if closed is None
                else self._closed_conversation(listed.session_id)
            )
            paragraphs.append(
                "Open" if closed is None else f"Closed {utc_time(closed)}"
            )
        text = "\n\n".join(paragraphs) + "\n"
        return Rendering(text, sha256_hex(text))

    def recorded(self, session: AgentSession, kind: RecordKind, payload: Any) -> None:
        """A record of `kind` carrying `payload` was written for `session`:
        tell the bus once the transaction commits that its project's
        `chat.md` has a new hash, when the Session is a chat's or a
        conversation's and the file shows the record."""
        if session.kind_code in _TRANSCRIPT_KINDS and shows_in_chat(kind, payload):
            self.chat_moved(self.db.get_one(Project, session.project_id))

    def chat_moved(self, project: Project) -> None:
        """Tell the bus the project's `chat.md` has a new hash, once the
        transaction commits."""
        self.engine_bus.emit(
            TreeHashMoved(tree_path(project, CHAT), self.chat(project).hash)
        )

    def chats_moved(self, project: Project) -> None:
        """A chat of the project opened, or a chat or a conversation of it
        closed: tell the bus `chat.md` has a new hash and that what the
        project's screens show moved, once the transaction commits (F80.2's
        chat)."""
        self.chat_moved(project)
        self.engine_bus.emit(ProjectChanged(project.id))

    def _transcripts(self, project_id: uuid.UUID) -> list[_Transcript]:
        """The project's chats and conversations in `chat.md`'s order: the
        definition chat first, where one exists, then every other chat and
        every conversation in the order they opened."""
        listed = [
            (
                chat.chat.kind_code is not ChatKind.DEFINITION,
                _Transcript(
                    chat.chat.id, CHAT_HEADING, chat.opened_at, chat.chat.closed_at
                ),
            )
            for chat in project_chats(self.db, project_id)
        ]
        listed.extend(
            (
                True,
                _Transcript(
                    conversation.id,
                    f"{CONVERSATION_HEADING}"
                    f" {caller_named(environment, conversation.caller_session)}",
                    opened_at,
                    conversation.closed_at,
                ),
            )
            for conversation, opened_at, environment in self.db.execute(
                select(Conversation, AgentSession.created_at, Environment)
                .join(AgentSession, AgentSession.id == Conversation.id)
                .join(Environment, Environment.id == Conversation.caller_environment_id)
                .where(Conversation.project_id == project_id)
            )
        )
        return [
            transcript
            for _, transcript in sorted(
                listed,
                key=lambda entry: (entry[0], entry[1].opened_at, entry[1].session_id),
            )
        ]

    def _closed_conversation(self, chat_id: uuid.UUID) -> Sequence[str]:
        """A closed chat's or conversation's paragraphs, kept with the id of
        its last record, read before them.

        A Session's records are written one per transaction under its row's
        lock, so committed in the order of their ids, and never changed; and
        an id is never handed out again, a rolled-back record's included. So
        the paragraphs read after the last id hold every record up to it, and
        any record they hold past it gives every later read a last id of its
        own."""
        last = _last_id(self.db, chat_id)
        kept = self.closed_chats.get(chat_id, last)
        if kept is None:
            kept = tuple(self._conversation(chat_id))
            self.closed_chats.keep(chat_id, last, kept)
        return kept

    def _conversation(self, session_id: uuid.UUID) -> list[str]:
        """The chat's or the conversation's paragraphs in their order, each
        run of Pilot's and each message under its author's handle and its
        first stamp. An
        effect stands after the `assistant` record that made its call, else
        in its own record's place."""
        said: list[_Said] = []
        calls: dict[str, int] = {}
        for stored in self._every(session_id, RecordKind.CLAUDE, "assistant"):
            record = stored.record
            calls.update(dict.fromkeys(_calls(record.payload), record.seq))
            said.extend(
                _Said((record.seq, 0, record.seq), None, record.at, text)
                for text in pilot_text(record.payload)
            )
        for stored in self._every(session_id, RecordKind.SEND):
            record = stored.record
            # A `send`'s Turn has its author and their words (`ck_turns_words`).
            assert stored.author is not None and stored.words is not None
            said.append(
                _Said(
                    (record.seq, 0, record.seq),
                    stored.author,
                    record.at,
                    stored.words.rstrip("\n"),
                )
            )
        for stored in self._every(session_id, RecordKind.SERVER, EFFECT):
            record = stored.record
            call = record.payload.get("toolUseId")
            effect = record.payload["effect"]
            said.append(
                _Said(
                    (
                        calls.get(call, record.seq) if call else record.seq,
                        1,
                        record.seq,
                    ),
                    None,
                    record.at,
                    f"{effect['verb']} · {effect['label']}",
                )
            )
        paragraphs: list[str] = []
        speaking: str | None = None
        for line in sorted(said, key=lambda line: line.place):
            author = AGENT_HANDLE if line.author is None else line.author
            if line.author is not None or speaking != AGENT_HANDLE:
                paragraphs.append(f"**{author}** · {utc_time(line.at)}")
            speaking = author
            paragraphs.append(line.text)
        return paragraphs

    def _every(
        self, session_id: uuid.UUID, kind: RecordKind, payload_type: str | None = None
    ) -> Iterator[StoredRecord]:
        """Every record of the Session of `kind`, whose payload's `type` is
        `payload_type` when given, in order."""
        return each_record(self.db, session_id, kind, payload_type)

    def _handles(self, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        return dict(
            self.db.execute(
                select(User.id, User.handle).where(User.id.in_(user_ids))
            ).all()
        )


def project_chats(db: Session, project_id: uuid.UUID) -> list[ListedChat]:
    """The project's chats in their order (F40.3): the definition chat first,
    where one exists, then the project's chats in the order they opened."""
    return [
        ListedChat(chat, opened_at, state)
        for chat, opened_at, state in db.execute(
            select(Chat, AgentSession.created_at, AgentSession.state_code)
            .join(AgentSession, AgentSession.id == Chat.id)
            .where(Chat.project_id == project_id)
            .order_by(
                (Chat.kind_code == ChatKind.DEFINITION).desc(),
                AgentSession.created_at,
                Chat.id,
            )
        )
    ]


def caller_named(environment: Environment, caller_session: str | None) -> str:
    """A Conversation's caller as its brief and `chat.md` name it: the
    Environment it was opened from, by its name and its id, and the session
    that opened it, left out where the call named none."""
    named = environment.id
    if caller_session is not None:
        named += f", session {caller_session}"
    return f"{environment.name} ({named})"


def pilot_text(payload: Any) -> list[str]:
    """Pilot's words in a `claude` record's line: a main-thread `assistant`
    line's text blocks, a blank one left out; none in any other line, a
    sub-agent's included."""
    return [
        block["text"].strip("\n")
        for block in _main_thread_blocks(payload)
        if block.get("type") == "text"
        and isinstance(block.get("text"), str)
        and block["text"].strip()
    ]


def _last_id(db: Session, session_id: uuid.UUID) -> int | None:
    last = last_record(db, session_id)
    return None if last is None else last.record.id


def shows_in_chat(kind: RecordKind, payload: Any) -> bool:
    """Whether `chat.md` shows a record of `kind` carrying `payload`, or
    places an effect by it: a person's message, an effect, Pilot's text and
    a main-thread tool call."""
    match kind:
        case RecordKind.SEND:
            return True
        case RecordKind.SERVER:
            return isinstance(payload, dict) and payload.get("type") == EFFECT
        case RecordKind.CLAUDE:
            return bool(pilot_text(payload) or _calls(payload))
        case RecordKind.RESULT:
            return False


def _main_thread_blocks(payload: Any) -> list[dict[str, Any]]:
    """The content blocks of a main-thread `assistant` line; none for any
    other line."""
    if (
        not isinstance(payload, dict)
        or payload.get("type") != "assistant"
        or payload.get("parent_tool_use_id")
    ):
        return []
    message = payload.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def _calls(payload: Any) -> list[str]:
    """The tool-use ids of a main-thread `assistant` line's tool calls."""
    return [
        block["id"]
        for block in _main_thread_blocks(payload)
        if block.get("type") in TOOL_BLOCKS and isinstance(block.get("id"), str)
    ]


def render_json(data: dict[str, Any]) -> Rendering:
    """A file of the tree rendered from the rows: two-space indent, and a
    newline."""
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    return Rendering(text, sha256_hex(text))


def _item(
    item: Item,
    path: str | None,
    summary: str | None,
    handles: dict[uuid.UUID, str],
    attachments: list[dict[str, str]],
    wait: Wait | None,
    firings: list[tuple[WaitFiring, CardTransition | None]],
    work: tuple[Work, AgentSession] | None,
    brief: str | None,
) -> dict[str, Any]:
    done: dict[str, Any] | None = None
    if item.done_at is not None:
        done = {
            "at": utc_time(item.done_at),
            "cause": item.done_cause_code,
            "by": None
            if item.done_by_user_id is None
            else handles[item.done_by_user_id],
        }
        if wait is not None:
            done["note"] = wait.done_note
        elif work is not None:
            done["note"] = work[0].done_note
    entry = {
        "id": str(item.id),
        "seq": item.seq,
        "kind": item.kind_code,
        "title": item.title,
        "path": path,
        "step": item.plan_task_id,
        "urgent": item.urgent,
        "for": None if item.for_user_id is None else handles[item.for_user_id],
        "summary": summary,
        "created_at": utc_time(item.created_at),
        "done": done,
        "attachments": attachments,
    }
    if wait is not None:
        entry |= _wait(wait, firings, handles)
    if work is not None:
        entry |= _run(*work) | {"brief": brief}
    return entry


def _run(work: Work, run: AgentSession) -> dict[str, Any]:
    """A work item's run as the record holds it, none where it holds none:
    the repository it was placed by, the environment's id, its working
    directory, the model and the effort its placement named, under
    `add_item`'s names, its controller session's name, its Session's state, a
    done run's too, and its Session Kind, `job` for a job of Pilot's and
    `work` for a worker's run (F74.1). Nothing is derived from them."""
    return {
        "repo": work.repo,
        "environment": run.environment_id,
        "cwd": run.cwd,
        "model": run.model,
        "reasoning_effort": run.reasoning_effort,
        "session": run.controller_session,
        "state": run.state_code.value,
        "session_kind": run.kind_code,
    }


def _briefs(
    items: Sequence[Item], works: dict[uuid.UUID, tuple[Work, AgentSession]]
) -> dict[uuid.UUID, str]:
    """The path of the brief file each worker's run among `items`, in `seq`
    order, shows (DB 652): its own brief's, and on a later run its
    conversation's first run's, the lowest `seq` sharing its
    `conversation_id`; none where that run keeps no brief, and none for a
    job."""
    firsts: dict[str, Item] = {}
    shown: dict[uuid.UUID, str] = {}
    for item in items:
        if item.id not in works:
            continue
        work, run = works[item.id]
        if work.session_kind_code != WORK_KIND:
            continue
        first = item
        if run.conversation_id is not None:
            first = firsts.setdefault(run.conversation_id, item)
        if works[first.id][0].brief is not None:
            shown[item.id] = brief_path(first)
    return shown


def _notes(notes: list[StandingNote], alert: StandingAlert | None) -> dict[str, Any]:
    """A prose item's standing Pilot Notes, each with its block's local id
    or none for the item as a whole, and its standing Send Alert with the
    block it awaits (F74.2)."""
    return {
        "notes": [
            {
                "block": standing.block,
                "text": standing.note.text,
                "suggested_answer": standing.note.suggested_answer,
                "suggested_note": standing.note.suggested_note,
                "offer": standing.note.offer,
                "offer_taken": standing.note.offer_taken_at is not None,
                "at": utc_time(standing.note.created_at),
            }
            for standing in notes
        ],
        "alert": None
        if alert is None
        else {
            "text": alert.alert.text,
            "awaits": f"{alert.item_id}/{alert.block}",
            "at": utc_time(alert.alert.created_at),
        },
    }


def _wait(
    wait: Wait,
    firings: list[tuple[WaitFiring, CardTransition | None]],
    handles: dict[uuid.UUID, str],
) -> dict[str, Any]:
    """A wait's own fields, as `add_item` takes them, and its firings in
    order."""
    fields: dict[str, Any] = (
        {"due_at": utc_time(wait.due_at)}
        if wait.due_at is not None
        else {"cards": wait.cards, "states": wait.states}
    )
    fields["firings"] = [
        {
            "seq": firing.seq,
            "cause": firing.cause_code.value,
            "fired_at": utc_time(firing.fired_at),
            "transition": None
            if transition is None
            else {
                "card": transition.card,
                "from": transition.from_state,
                "to": transition.to_state,
                "at": utc_time(transition.at),
                "by": transition.by,
            },
            "requested_by": None
            if firing.requested_by_user_id is None
            else handles[firing.requested_by_user_id],
            "job": None if firing.job_id is None else str(firing.job_id),
        }
        for firing, transition in firings
    ]
    return fields


def _attachment_ref(attachment: Attachment) -> dict[str, str]:
    return {"id": str(attachment.id), "path": attachment_path(attachment)}


def _source(attachment: Attachment) -> str | None:
    """`<environment>:<path>` (DB decision 37); none for the draft's copy."""
    if attachment.source_path is None:
        return None
    return f"{attachment.source_environment_id}:{attachment.source_path}"


def utc_time(moment: datetime) -> str:
    """A time as the files write it: UTC, to the second."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
