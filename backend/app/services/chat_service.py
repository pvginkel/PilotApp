"""A person's message to a project's brain (design 3 §5.1, §5.3; F38.3,
F46.1, F130, F5.5, F128.5; DB Chat, Turn, assertions 159, 229, 243, 244, 245,
251; DB decision 60).

A message is a Turn of the project's open chat, the person's words verbatim
with their links, its `send` record in its place, and the Item or the Block
the first link in them to one names its quote; words sent from a page loaded
before links carry quote tags instead, and their first tag names it (DB
698). With a chat open whose session is up, it goes through the relay's send
(`RelayService.send`), which resumes a controller session that is gone. With
none open it starts one: a draft's definition chat, Chat `definition`, else a
Chat `project`, its Session a `chat` one in the store, its first Turn its
kind's brief
(`BriefService.definition_chat`, `BriefService.project_chat`) followed by the
words, through the gate (`SessionStartService.start_brain`). A draft
brought back after Archive, which closed its definition chat, starts a fresh
one with its next message. A chat whose start failed, or was
stopped before its brief went out, starts afresh, briefed, in the same chat: a
project has one chat open at a time, and no Close Cause is a failure or a stop.
A call's draft none of whose Turns reached Pilot is briefed with the call
again, its brief before the person's message
(`BriefService.definition_chat`).
While its start is under way or held, a message is refused, as one is while a
turn runs, which the controller refuses.

Pilot's answer in the open chat is stopped as a work item's is, by any person,
whoever sent its message (F44).

A message to the open chat holds its Session's lock from before its send to
the commit, so no close or stop interleaves with it (`ChatCloseService`,
`SessionStartService.stop_project`): one that finds the chat closed meanwhile
starts the project's next chat, and one that finds its project archived is
refused. Its words are
sent as they are, unless the chat's previous Turn with an author has another
author: then the line naming the person goes before them, as the brief names
the first (DB decision 61); unless, in a project's chat, they quote an item
or a block: then the item as it stands goes before both, as the brief carries
the first's (`BriefService.quoted`); unless, in a project's chat, the
project's record changed since the message before: then what changed goes
before these, as the brief carries it (`what_changed`); and unless the
project's handbook changed since the chat's previous Turn: then the server's
`<store_notification>` saying so goes before all, counted (D052).

A finished project's chat reads only: a message starts it as in an open
project, its create boxed with nothing to write and no surface
(`scoped_create`), its brief the finished project's. An archived project, whose
open chat Archive closed (`ChatCloseService`), takes no message: the refusal
guards a send racing the archive.
"""

import re
import uuid
from datetime import UTC, datetime

from prometheus_client import Counter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.paths import DRAFT
from app.engine.permalinks import links_in
from app.engine.views import ListedChat, ViewService
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Block,
    Chat,
    Document,
    DocumentVersion,
    Item,
    Project,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import (
    ChatKind,
    DocumentRole,
    ProjectState,
    RecordKind,
    SessionState,
    TurnCause,
)
from app.schemas.permalinks import ThingKind
from app.services.brief_service import BriefService, Call
from app.services.permalink_service import PermalinkService, Thing
from app.services.pilot_server import unheld_token_hash
from app.services.project_draft import project_name
from app.services.relay_send import SEND_FAILED, Words
from app.services.relay_service import STOPPED_UNSENT, RelayService
from app.services.session_record_service import SessionRecordService, read_records
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.start_gate import CHAT_KIND
from app.services.store_update_service import unlifted
from app.services.what_changed import what_changed

QUOTE_TAG = re.compile(
    r'<quoted_(item|block) id="([^"]+)">[\s\S]*?</quoted_\1 id="\2">'
    r'|<quoted_path path="(handbook\.md|project\.md|journal\.md'
    r'|attachments/[1-9][0-9]*(?:/(?!\.{1,2}(?:/|"))[^"/]+)+)'
    r'">[\s\S]*?</quoted_path path="\3">'
)
"""A quote tag (F38.3; DB decisions 29, 62), the closing tag repeating the
attribute: an item's or a block's by id, or a file's by its path in the
project's folder, the handbook's, the project document's, the journal's or an
attachment's, whose filename keeps the slashes of a folder it came in, no segment empty,
`.` or `..` (the frontend's `quotes.ts` reads it alike); a path tag naming any
other path is no quote."""

STORE_NOTIFICATION = (
    "<store_notification>\n"
    "The handbook (handbook.md) changed since your last turn.\n"
    "</store_notification>"
)
"""The server's notice before a person's words when the handbook changed since
the chat's previous Turn (design 3 §5.3)."""

_IN_FLIGHT = "a turn of its chat is in flight"

HANDBOOK_CHANGED_TOTAL = Counter(
    "pilot_chat_handbook_changed_total",
    "Chat and conversation turns sent with the server's notice that the project's"
    " handbook changed since the chat's or the conversation's previous turn, by project",
    ["project"],
)


class ChatService:
    """Takes a person's message to a project's brain."""

    def __init__(
        self,
        db: Session,
        relay_service: RelayService,
        session_start_service: SessionStartService,
        brief_service: BriefService,
        session_record_service: SessionRecordService,
        view_service: ViewService,
        permalink_service: PermalinkService,
        brain_model: str,
        brain_reasoning_effort: str,
    ) -> None:
        """Take messages, a chat's start made on `brain_model` at
        `brain_reasoning_effort` (F139; design 3 §12)."""
        self.db = db
        self.relay_service = relay_service
        self.session_start_service = session_start_service
        self.brief_service = brief_service
        self.permalink_service = permalink_service
        self.records = session_record_service
        self.view_service = view_service
        self.brain_model = brain_model
        self.brain_reasoning_effort = brain_reasoning_effort

    def send(
        self,
        project_id: uuid.UUID,
        person: User,
        words: str,
        call: Call | None = None,
    ) -> Turn:
        """`person`'s message to the project's brain, `words` verbatim, in the
        caller's transaction: sent to the project's open chat, or a chat
        started with it. With `call`, it is the brief of a call's draft,
        `person` the service user that made the draft (F150.9; DB 339), and
        the draft's definition chat starts with it.

        With the chat's session up, the controller's send goes first, as
        `RelayService.send` makes it, under the chat's Session's lock. A start
        makes no controller call: it is written under the project's row,
        locked as a change of its standing locks it, so two starts of the
        project's chat, or a start and a Finish, never interleave, and runs
        once this commits.

        Under a Store Update unlifted, the hold on the store's work, no
        message is taken, no Turn written (F144.2; DB 282): one whose send
        began before the update was made lands its chat's start held at the
        gate.

        Returns:
            The Turn; one whose send failed has its `error`

        Raises:
            RecordNotFoundException: No project has the id
            InvalidOperationException: The project is archived; Pilot is
                updating its store; its chat's start is under way, or a turn
                of it is in flight; no controller or no store environment is
                configured
        """
        project = self.db.get(Project, project_id, populate_existing=True)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        operation = f"send a message to Pilot in {project_name(project)}"
        _refuse_message(project, operation)
        if unlifted(self.db) is not None:
            raise InvalidOperationException(operation, "Pilot is updating")
        quoted = self._quote(project, person, words)
        session = self._open_chat(project.id)
        if session is not None and not unbriefed(session):
            locked = self._still_open(project, session.id)
            if locked is not None:
                return self._send(project, locked, person, quoted)
        return self._start(project_id, person, quoted, operation, call)

    def stop(self, project_id: uuid.UUID, person: User) -> ListedChat:
        """`person`'s Stop of Pilot's answer in the project's open chat,
        whoever sent its message, in the caller's transaction (F44), as a work
        item's Stop (`SessionStartService.stop_chat`): a turn in flight is
        interrupted once this commits, the conversation kept for the next
        message; a start held or under way ends its Turn unsent, and the next
        message starts the chat afresh, briefed. The chat closes on its
        timeout as after any turn.

        Returns:
            The chat, its Session `stopped`

        Raises:
            RecordNotFoundException: No project has the id
            InvalidOperationException: No chat of the project is open, or
                Pilot is not answering in it
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        operation = f"stop Pilot in {project_name(project)}"
        chat = self._open_chat(project.id)
        if chat is None:
            raise InvalidOperationException(operation, "no chat is open")
        session = self.session_start_service.stop_chat(
            self.db, chat.id, person, operation
        )
        return ListedChat(
            self.db.get_one(Chat, session.id), session.created_at, session.state_code
        )

    def _send(
        self, project: Project, session: AgentSession, person: User, words: Words
    ) -> Turn:
        """`person`'s `words` sent to the chat's Session as a turn of it,
        after the line naming them when the chat's previous Turn with an
        author that reached the brain has another author (DB decision 61);
        in a project's chat, the item the words quote as it stands before
        that (`BriefService.quoted`), and before it what changed in the
        project's record since the message before (`what_changed`); and first
        the server's notice when the handbook changed since its previous Turn
        (D052; DB assertion 251), the notice counted once it went out."""
        handbook = handbook_changed(self.db, project, session)
        message = words.text
        if self._previous_author(session) != person.id:
            message = f"{self.brief_service.message_from(project, person)}\n{message}"
        if self.db.get_one(Chat, session.id).kind_code is ChatKind.PROJECT:
            quoted = self.brief_service.quoted(
                words.quote_item_id, words.quote_block_id
            )
            for before in (quoted, what_changed(self.db, project)):
                if before:
                    message = "\n".join([*before, "", message])
        if handbook:
            message = f"{STORE_NOTIFICATION}\n\n{message}"
        turn = self.relay_service.send(
            self.db, session.id, message, TurnCause.PERSON, words=words
        )
        if handbook and turn.error is None:
            HANDBOOK_CHANGED_TOTAL.labels(project=str(project.id)).inc()
        return turn

    def _still_open(
        self, project: Project, session_id: uuid.UUID
    ) -> AgentSession | None:
        """The open chat's Session, locked until the transaction ends after
        its project's row, held shared (the start's lock order), while its
        chat is still open, its start went out and its project is not
        archived, so that no close or stop interleaves with its send. None
        when it closed, its start fell through or its project was archived
        meanwhile: the locks let go with the savepoint that took them, since
        a start locks the project's row as a change of its standing does
        (`lock_standing`). A transition that stops the project's sessions holds the
        Session's lock to its commit (`SessionStartService.stop_project`), so
        `project` is read under it."""
        savepoint = self.db.begin_nested()
        self.records.lock_ahead(session_id)
        session = self.records.lock_session(session_id)
        chat = self.db.get_one(Chat, session_id, populate_existing=True)
        self.db.get_one(Project, project.id, populate_existing=True)
        if chat.closed_at is None and not project.archived and not unbriefed(session):
            savepoint.commit()
            return session
        savepoint.rollback()
        return None

    def _previous_author(self, session: AgentSession) -> uuid.UUID | None:
        """The author of the chat's latest Turn with one that reached the
        brain: a server Turn has none, and one whose send failed (F125) never
        went out, nor one a Stop ended before it was sent (F67.1)."""
        authored = self.db.execute(
            select(Turn.id, Turn.author_user_id, Turn.error)
            .where(Turn.session_id == session.id, Turn.author_user_id.is_not(None))
            .order_by(Turn.seq.desc())
        ).all()
        for turn_id, author, error in authored:
            if not read_records(
                self.db,
                session.id,
                turn_id=turn_id,
                kind=RecordKind.SERVER,
                payload_type=STOPPED_UNSENT if error is None else SEND_FAILED,
                limit=1,
            ):
                return author
        return None

    def _start(
        self,
        project_id: uuid.UUID,
        person: User,
        words: Words,
        operation: str,
        call: Call | None,
    ) -> Turn:
        """The project's chat started with `words`: a new one, or the open
        one whose start failed or was stopped before its brief went out,
        afresh in a headless session of its own, a definition chat's brief
        naming `call`. The open chat's Session is locked after the project's
        row (the start's lock order)."""
        project = lock_standing(self.db, project_id)
        _refuse_message(project, operation)
        session = self._open_chat(project.id)
        if session is None:
            session = self._new_chat(project)
        else:
            session = self.records.lock_session(session.id)
            match session.state_code:
                case SessionState.HELD | SessionState.STARTING:
                    raise InvalidOperationException(operation, "its chat is starting")
                case SessionState.STOPPED if session.turn_ended_at is None:
                    raise InvalidOperationException(operation, _IN_FLIGHT)
                case _ if unbriefed(session):
                    session.controller_session = None
                    session.error = None
                case _:
                    raise InvalidOperationException(operation, _IN_FLIGHT)
        now = datetime.now(UTC)
        last = self.db.scalar(
            select(func.max(Turn.seq)).where(Turn.session_id == session.id)
        )
        if self.db.get_one(Chat, session.id).kind_code is ChatKind.DEFINITION:
            brief = self.brief_service.definition_chat(
                project, person, words.text, now, call
            )
        else:
            brief = self.brief_service.project_chat(
                project,
                person,
                words.text,
                now,
                quote_item_id=words.quote_item_id,
                quote_block_id=words.quote_block_id,
            )
        turn = Turn(
            session_id=session.id,
            seq=(last or 0) + 1,
            author_user_id=person.id,
            message=brief,
            words=words.text,
            quote_item_id=words.quote_item_id,
            quote_block_id=words.quote_block_id,
            started_at=now,
            cause_code=TurnCause.PERSON,
        )
        self.db.add(turn)
        self.db.flush()
        self.records.append(session.id, RecordKind.SEND, turn_id=turn.id)
        session.turns = turn.seq
        session.turn_started_at = now
        session.turn_ended_at = None
        session.current_line = None
        self.session_start_service.start_brain(self.db, session, operation)
        return turn

    def _new_chat(self, project: Project) -> AgentSession:
        """A Chat and its Session, in no environment until its start takes
        the store, in the store repo's root, on the brain's model and effort,
        its token none holds until its create mints one; its opening told to
        the browsers and to `chat.md`. A draft's is its definition chat, any
        other project's a Chat `project`."""
        session = AgentSession(
            project_id=project.id,
            kind_code=CHAT_KIND,
            cwd=STORE_REPO,
            model=self.brain_model,
            reasoning_effort=self.brain_reasoning_effort,
            token_hash=unheld_token_hash(),
            state_code=SessionState.STARTING,
        )
        self.db.add(session)
        self.db.flush()
        self.db.add(
            Chat(
                id=session.id,
                project_id=project.id,
                session_kind_code=CHAT_KIND,
                kind_code=(
                    ChatKind.DEFINITION
                    if project.state_code is ProjectState.DRAFT
                    else ChatKind.PROJECT
                ),
            )
        )
        self.db.flush()
        self.view_service.chats_moved(project)
        return session

    def _open_chat(self, project_id: uuid.UUID) -> AgentSession | None:
        """The Session of the project's open chat, read afresh; None while
        none is open."""
        return self.db.scalars(
            select(AgentSession)
            .join(Chat, Chat.id == AgentSession.id)
            .where(Chat.project_id == project_id, Chat.closed_at.is_(None))
            .execution_options(populate_existing=True)
        ).one_or_none()

    def _quote(self, project: Project, person: User, words: str) -> Words:
        """`person`'s `words`, quoting the Item or the Block of the project
        the first link in them to one names (DB 159, 698), a block of the
        draft's among them (`_linked`). Words that carry a quote tag, sent
        from a page loaded before links, quote what their first tag names, a
        block of the draft by `project.md/<local id>`, as `answer` names it;
        none when it names neither, a file's by its path among them (DB
        decision 62)."""
        tag = QUOTE_TAG.search(words)
        if tag is None:
            item_id, block_id = self._linked(project, words)
            return Words(
                person.id, words, quote_item_id=item_id, quote_block_id=block_id
            )
        item_id = block_id = None
        if tag[1] is not None:
            kind, ref = tag[1], tag[2]
            if kind == "item":
                quoted = _uuid(ref)
                if quoted is not None:
                    item_id = self.db.scalar(
                        select(Item.id).where(
                            Item.id == quoted, Item.project_id == project.id
                        )
                    )
            else:
                item, _, local_id = ref.partition("/")
                if item == DRAFT:
                    block_id = self.db.scalar(
                        select(Block.id)
                        .join(Document, Document.id == Block.document_id)
                        .where(
                            Document.project_id == project.id,
                            Document.role_code == DocumentRole.DRAFT,
                            Block.local_id == local_id,
                        )
                    )
                elif (quoted := _uuid(item)) is not None:
                    block_id = self.db.scalar(
                        select(Block.id)
                        .join(Item, Item.id == Block.document_id)
                        .where(
                            Block.document_id == quoted,
                            Block.local_id == local_id,
                            Item.project_id == project.id,
                        )
                    )
        return Words(person.id, words, quote_item_id=item_id, quote_block_id=block_id)

    def _linked(
        self, project: Project, words: str
    ) -> tuple[uuid.UUID | None, int | None]:
        """The Item or the Block of the project, as an Item's id or a Block's,
        that the first link in `words` to one names (DB 698): a link to
        anything else, a plan task, a plan note, a project document, an
        attachment, another project's thing, what is gone or nothing, quotes
        nothing, and the next link is read."""
        links = [link for _, link in links_in(words)]
        for named in self.permalink_service.named(links):
            thing = named.thing
            if (
                named.project is None
                or named.project.id != project.id
                or thing is None
                or thing.gone
            ):
                continue
            if thing.kind is ThingKind.ITEM:
                assert thing.item is not None
                return thing.item.id, None
            if thing.kind is ThingKind.BLOCK:
                block_id = self._block_of(project, thing)
                if block_id is not None:
                    return None, block_id
        return None, None

    def _block_of(self, project: Project, thing: Thing) -> int | None:
        """The Block a link names: of its item's document, else of the
        project's draft; none while its document's blocks are not read."""
        assert thing.block is not None
        held = select(Block.id).where(Block.local_id == thing.block.local_id)
        if thing.item is not None:
            return self.db.scalar(held.where(Block.document_id == thing.item.id))
        return self.db.scalar(
            held.join(Document, Document.id == Block.document_id).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        )


def lock_standing(db: Session, project_id: uuid.UUID) -> Project:
    """The project, its row held as a change of its standing holds it
    (`ProjectService`), read as the lock found it."""
    return db.scalars(
        select(Project)
        .where(Project.id == project_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).one()


def handbook_changed(db: Session, project: Project, session: AgentSession) -> bool:
    """Whether the project's handbook was published after the previous Turn
    of `session`, a Chat's or a Conversation's, that reached the brain was
    sent, by anyone but that Session itself: one whose send failed (F125)
    never went out, nor the notice it carried, so its retry carries it again.
    A publication since then is the Session's own when every Version cut of
    the handbook since is of it and its published text is the latest
    Version's, every Document being born with one; a Version of no Session is
    a change."""
    handbook = db.execute(
        select(Document.id, Document.published_at, Document.published_hash).where(
            Document.project_id == project.id,
            Document.role_code == DocumentRole.HANDBOOK,
        )
    ).one_or_none()
    if handbook is None or handbook.published_at is None:
        return False
    sent = _previous_sent(db, session)
    if sent is None or handbook.published_at <= sent:
        return False
    versions = db.execute(
        select(
            DocumentVersion.session_id,
            DocumentVersion.hash,
            DocumentVersion.created_at,
        )
        .where(DocumentVersion.document_id == handbook.id)
        .order_by(DocumentVersion.number.desc())
    ).all()
    since = [version for version in versions if version.created_at > sent]
    return versions[0].hash != handbook.published_hash or any(
        version.session_id != session.id for version in since
    )


def _previous_sent(db: Session, session: AgentSession) -> datetime | None:
    """When the Session's previous Turn that reached the brain was sent; none
    while none did. One whose send failed (F125) never went out, nor one a
    Stop ended before it was sent (F67.1)."""
    turns = db.execute(
        select(Turn.id, Turn.started_at, Turn.error)
        .where(Turn.session_id == session.id)
        .order_by(Turn.seq.desc())
    ).all()
    for turn_id, started_at, error in turns:
        if not read_records(
            db,
            session.id,
            turn_id=turn_id,
            kind=RecordKind.SERVER,
            payload_type=STOPPED_UNSENT if error is None else SEND_FAILED,
            limit=1,
        ):
            return started_at
    return None


def unbriefed(session: AgentSession) -> bool:
    """A Chat's or a Conversation's Session a message is not sent to, which
    starts afresh instead: its start held or under way, failed, or stopped
    with no conversation for a turn to continue."""
    match session.state_code:
        case SessionState.HELD | SessionState.STARTING | SessionState.FAILED:
            return True
        case SessionState.STOPPED:
            return session.conversation_id is None
        case _:
            return False


def _uuid(text: str) -> uuid.UUID | None:
    """`text` as an id; None for text no id is, which quotes nothing."""
    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def _refuse_message(project: Project, operation: str) -> None:
    """Refuse a message to an archived project, a send racing the archive
    among them, a draft's included (F128.5; DB 245).

    Raises:
        InvalidOperationException: The project is archived
    """
    if project.archived:
        raise InvalidOperationException(operation, "its project is archived")
