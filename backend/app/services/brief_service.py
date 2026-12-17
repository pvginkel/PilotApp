"""The brief a brain session's first Turn carries (design 3 §5): one frame,
the server's, Markdown, in one order (§5.2), and a renderer per kind (§5.3);
the server's trailer on the brief the brain writes a worker (§5.4); the
follow-up turn of a brain session whose turn ended with a save of its own
still held (§5.1; F79); and the turn that carries a work item on after its
environment's restart cut its turn (§9.6; F71).

A line that does not hold is left out, never written as "none", so that a
brief reads as the facts of its session. Every brief's frame and a worker's
trailer carry the project's link, which the brain writes a thing's link from
(F185.4). A brief on no project, a Pilot chat's, names no project and carries
no project's state, the stage's address in place of the project's link
(`BriefService.no_project`, `BriefService.pilot_chat`). Every other brain
brief but the definition chat's carries the
project's state as the record holds it when the brief is composed, every open plan note whole among it, and the handbook whole
(`BriefService._state`). The brief of the job after a worker's turn that gave
a debrief carries the stage's full debrief and the project's journal whole,
which no other brief carries (`BriefService._debriefed`; F52.4, F169.3). A
project chat's message that quotes an item or a
block carries the item as it then stands (`BriefService.quoted`), and its
opening brief what changed in the record since the project's previous chat
closed (`BriefService._changed`). A worker's carries the grants text its
project's switch selects, as the store's grants file holds it at the add
(`switch_grants`), and the handbook verbatim, the worker having no tree
(F129.5).
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import pilot_dsl as dsl
from sqlalchemy import func, literal, select
from sqlalchemy.orm import aliased

from app.engine.paths import folder
from app.engine.views import caller_named, utc_time
from app.models import (
    Attachment,
    Block,
    Chat,
    ClarificationRun,
    Document,
    Environment,
    Item,
    PlanNote,
    PlanTask,
    Project,
    ProjectMember,
    ProjectTransition,
    SaveError,
    Turn,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import (
    DocumentRole,
    ErrorKind,
    ProjectState,
    TransitionKind,
    UserKind,
)
from app.services.brief_frame import (
    CHAT_SKILL,
    CREATE_SKILL,
    PROJECT_LINK,
    Group,
    _answer_line,
    _switch,
    _unattended,
)
from app.services.brief_jobs import JobsLayer
from app.services.brief_worker_turn import _files
from app.services.working_on import run_of

CHANGED_HEADING = "What changed in the record since it closed, oldest first:"
QUOTED_HEADING = "The item the message quotes, as it stands now:"
QUOTED_BLOCK_HEADING = (
    "The item whose block {block} the message quotes, as it stands now:"
)

TRAILER_HEADING = "From Pilot:"

GRANTS_SECTION = "## In a worker's brief"
"""The section of the store's grants file that holds a worker's grants text:
one fenced block per position of the switch, each under its label of
`SWITCH_LABELS`."""
SWITCH_LABELS = {True: "Auto pilot on:", False: "Auto pilot off:"}
TOPIC_BRANCH = "pilot/<project>/<task>"
"""The work's topic branch as the grants text names it, in whose place the
trailer writes the work's own."""

_GRANTS_SECTION = re.compile(
    rf"^{re.escape(GRANTS_SECTION)}[ \t]*$(.*?)(?=^##? |\Z)", re.MULTILINE | re.DOTALL
)
_GRANTS_BLOCK = re.compile(
    rf"^({'|'.join(re.escape(label) for label in SWITCH_LABELS.values())})[ \t]*\n"
    r"(?:[ \t]*\n)*```[^\n]*\n((?:(?!```)[^\n]*\n)*)```[ \t]*$",
    re.MULTILINE,
)

FOLLOW_UP_END = "Fix it and end your turn."
"""The last line of the server's follow-up turn, which marks it as one."""

UNATTENDED_DRAFT = (
    "Unattended: the draft is created when your turn ends, and nobody will"
    " answer an ask in it."
)
"""The line of an unattended draft's definition chat's brief, in its draft's
group (§5.3, under the unattended flag; F151.2)."""

CREATE_REFUSED = (
    "The server tried to create the project at your turn's end, and Create was refused:"
)
"""How the server's turn carrying Create's refusal to an unattended draft's
definition chat begins (`create_refused`)."""

CREATE_REFUSED_END = (
    "Mend the draft and end your turn: the server tries to create it again then."
)
"""The last line of the server's turn carrying Create's refusal."""

RESTARTED = (
    "Your environment restarted under your last turn, and this conversation"
    " goes on in a new session."
)
"""How the server's turn after a work item's restart begins, which marks it
as one (`BriefService.restarted`)."""


@dataclass(frozen=True)
class Call:
    """What a call of `start_project` says of itself (F150.9), which its
    draft's brief alone holds (DB decision 77), the first and one that
    carries the call's brief again (`BriefService.definition_chat`): the name
    of the environment it came from and the handle of the person it starts
    the project for, each none where the call gave none."""

    environment: str | None
    for_handle: str | None


class BriefService(JobsLayer):
    """Composes the briefs of the brain's sessions from the record."""

    def project_chat(
        self,
        project: Project,
        person: User,
        words: str,
        at: datetime,
        *,
        quote_item_id: uuid.UUID | None = None,
        quote_block_id: int | None = None,
    ) -> str:
        """The first Turn of a project's chat (§5.3), sent at `at`: `/chat`,
        the switch, the pause while the project is paused, the project's
        state and the handbook (`_state`), the latest closed chat and what
        changed in the record since it closed (`_changed`), the item the
        words quote by `quote_item_id` or `quote_block_id` as it stands
        (`quoted`), then `person`'s `words` verbatim, which it ends with (DB
        assertion 251). A finished project's has the finish line in place of
        the switch (F5.5)."""
        closed = self.db.scalar(
            select(func.max(Chat.closed_at)).where(Chat.project_id == project.id)
        )
        standing: Group
        if project.state_code is ProjectState.FINISHED:
            kind, standing = "a finished project's chat", [self._finish(project)]
        else:
            kind, standing = (
                "the project's chat",
                [_switch(project), _unattended(project), self._pause(project)],
            )
        return self._frame(
            CHAT_SKILL,
            kind,
            project,
            at,
            standing,
            *self._state(project),
            [_earlier_chats(closed)],
            self._changed(project, closed),
            self.quoted(quote_item_id, quote_block_id),
            [self.message_from(project, person), words],
        )

    def conversation(
        self,
        project: Project,
        environment: Environment,
        caller_session: str | None,
        words: str,
        at: datetime,
    ) -> str:
        """The first Turn of a Conversation (§5.3; F150.12; DB 336), sent at
        `at`: `/chat`, under a kind line of its own naming the Environment
        its caller called from, by its name and its id, and that caller's
        session where the call named one; the switch, the pause while the
        project is paused, the project's state and the handbook (`_state`);
        then the caller's `words` verbatim, headed as the session's, which it
        ends with (DB assertion 251). A finished project's has the finish line
        in place of the switch, as its chat's (DB 334). It names no earlier
        chat: a caller reads its own conversations alone."""
        kind = conversation_kind(environment, caller_session)
        message = [f"The message, from the session in {environment.name}:", words]
        if project.state_code is ProjectState.FINISHED:
            return self._frame(
                CHAT_SKILL,
                kind,
                project,
                at,
                [self._finish(project)],
                *self._state(project),
                message,
            )
        return self._frame(
            CHAT_SKILL,
            kind,
            project,
            at,
            [_switch(project), _unattended(project), self._pause(project)],
            *self._state(project),
            message,
        )

    def definition_chat(
        self,
        project: Project,
        person: User,
        words: str,
        at: datetime,
        call: Call | None = None,
    ) -> str:
        """The first Turn of a draft's definition chat (§5.3), sent at `at`:
        `/create`; no switch, no state and no handbook, a draft having none
        (F141.2, F129.2); the draft, who started it and the attachments so
        far; then `person`'s `words` verbatim, which it ends with, after the
        line naming them when another started the draft (DB decision 61).

        From the plus, who started it is the person who did. By a call
        (F150.9), `person` its service user and `words` its brief, it is
        `call`: the environment it came from and the person it is for.

        A later definition chat of a call's draft has a person's message and
        no `call`. While no Turn of the draft has reached Pilot
        (`_unheard`), it names the call as the first brief did, and the
        call's brief goes before the person's message as the call's own.
        Once one has, it says that a call started the draft, and carries the
        person's message alone.

        An unattended draft's, the first and every later one, says in the
        draft's group that the draft is created when the turn ends and that
        nobody will answer an ask in it (`UNATTENDED_DRAFT`; §5.3; F151.2)."""
        creator = self.db.get_one(User, project.created_by_user_id)
        messages: list[Group] = []
        if creator.kind_code is UserKind.SERVICE:
            unheard = None if call is not None else self._unheard(project, creator)
            if unheard is None:
                started = _by_a_call(call)
            else:
                started = _started_by_a_call(unheard.message)
                messages.append(["The message:", unheard.words])
        else:
            started = (
                f"The person who started it: {creator.handle}"
                f" ({self._standing(project, creator)})."
            )
        messages.append(
            [
                "The message:"
                if person.id == creator.id
                else self.message_from(project, person),
                words,
            ]
        )
        draft = self.db.scalar(
            select(Document.published_text).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        )
        attached = self.db.scalar(
            select(func.count())
            .select_from(Attachment)
            .where(Attachment.project_id == project.id)
        )
        return self._frame(
            CREATE_SKILL,
            "the definition chat",
            project,
            at,
            [
                f"The draft: project.md{'' if (draft or '').strip() else ', empty'}."
                f" {started}",
                f"Attachments so far: {_files(attached or 0)}.",
                UNATTENDED_DRAFT if project.unattended else None,
            ],
            *messages,
        )

    def _unheard(self, project: Project, creator: User) -> Turn | None:
        """The Turn that carried the brief of the call that started the draft
        `project`, the service user `creator`'s, while no Turn of the draft
        has reached Pilot: no Session of its chats has a conversation, which
        the first line a turn prints gives it (`RelayService`), so a start
        that failed and one stopped before its brief went out left none.
        None once one has."""
        chats = select(Chat.id).where(Chat.project_id == project.id)
        heard = self.db.scalar(
            select(func.count())
            .select_from(AgentSession)
            .where(
                AgentSession.id.in_(chats),
                AgentSession.conversation_id.is_not(None),
            )
        )
        if heard:
            return None
        # A call's draft is made with the Turn of its brief, the one Turn its
        # service user writes in it (F150.9; DB 339).
        return self.db.scalars(
            select(Turn).where(
                Turn.session_id.in_(chats), Turn.author_user_id == creator.id
            )
        ).one()

    def message_from(self, project: Project, person: User) -> str:
        """The line before `person`'s words naming them and whether they are
        a member of the project: the brief's, and a later Turn's whose
        chat's previous Turn with an author has another author (§5.3; DB
        decision 61, assertion 251)."""
        return f"The message, from {person.handle} ({self._standing(project, person)}):"

    def follow_up(self, held: Sequence[str]) -> str:
        """The server's turn after a brain session's turn that ended with its
        saves of `held` still held, paths from the tree's root as the engine's
        turn end returns them (§5.1; F79): each path with its faults as the
        hook's check prints them, then what to do."""
        lines = []
        for path in held:
            faults = ", ".join(
                f"`{_printed(path, line, message)}`"
                for line, message in self.db.execute(
                    select(SaveError.line, SaveError.message)
                    .where(
                        SaveError.path == path, SaveError.kind_code == ErrorKind.PARSE
                    )
                    .order_by(SaveError.id)
                )
            )
            lines.append(f"Your save of `{path}` is held: {faults}.")
        lines.append(FOLLOW_UP_END)
        return "\n".join(lines)

    def restarted(self, session: AgentSession) -> str:
        """The server's turn that carries on the work item `session`, its turn
        cut by its environment's restart (§9.6; F71): one line saying so and
        naming each document its run registered (`working_on.run_of`), in the
        order registered, with where it stands, then its brief again, whole: a
        clarification run's own first Turn, the questions it was placed with
        (DB 254), else its run's first work item's first Turn as sent, a
        continuation's own first Turn being no brief."""
        run = run_of(literal(session.id))
        documents = [
            f"{path} ({item_id}) — "
            + _where_it_stands(done=done, failed=failed, read=read, written_back=back)
            for item_id, path, done, failed, read, back in self.db.execute(
                select(
                    Item.id,
                    Document.path,
                    Item.done_at.is_not(None),
                    Document.read_failed_at.is_not(None),
                    Document.published_hash.is_not(None),
                    Document.written_back_at.is_not(None),
                )
                .join(Document, Document.id == Item.id)
                .where(
                    Item.created_by_session_id.in_(run),
                    Document.source_path.is_not(None),
                )
                .order_by(Item.seq)
            )
        ]
        registered = (
            f"The documents you registered: {'; '.join(documents)}."
            if documents
            else "You registered no documents."
        )
        first = (
            select(Turn.message)
            .join(Item, Item.id == Turn.session_id)
            .where(Turn.seq == 1)
        )
        brief = self.db.scalars(
            first.where(Item.id == session.id)
            if self.db.get(ClarificationRun, session.id) is not None
            else first.where(Item.id.in_(run)).order_by(Item.seq).limit(1)
        ).one()
        return f"{RESTARTED} {registered} Your brief again, whole:\n\n{brief}"

    def work_item(
        self,
        project: Project,
        brief: str,
        task: PlanTask | None,
        grants: str,
        branch: str,
    ) -> str:
        """A work item's first Turn (§5.4): `brief`, the brain's own text, then
        the server's trailer under one heading — the plan's task `task` it
        serves, the switch it is briefed under (F54.7) with `grants`, the
        text the store's grants file holds for that position, the work's
        topic branch `branch` written into it, the project's link (F185.4),
        and the project's handbook verbatim (F129.5), each line that holds."""
        lines = [TRAILER_HEADING]
        if task is not None:
            lines.append(
                f'- This work item serves plan task {task.task_id} "{task.title}":'
                f" write `step: {task.task_id}` into the front matter of every"
                " document you register."
            )
        lines.extend(
            [
                f"- Auto pilot is {'on' if project.autopilot else 'off'}, and these"
                " grants hold for this session:",
                grants.replace(TOPIC_BRANCH, branch),
                f"- {PROJECT_LINK} {self._project_link(project)}",
            ]
        )
        handbook = self._handbook(project)
        if handbook is not None:
            lines.extend(["- The project's handbook:", handbook])
        return f"{brief.rstrip()}\n\n" + "\n".join(lines)

    def no_project(self, skill: str, kind: str, at: datetime, *groups: Group) -> str:
        """The brief of a brain session on no project, sent at `at` (F181.3,
        F167.6): §5.2's frame with its skill and its kind, naming no project,
        the stage's address in place of its link, then `groups`; a base any
        use on no project takes, a Pilot chat's the first."""
        return self._frame(skill, kind, None, at, *groups)

    def pilot_chat(self, message: str, at: datetime) -> str:
        """The first Turn of a Pilot chat's run that starts its conversation,
        sent at `at` (F181.3; DB 677): `/chat`, its kind line, the stage's
        address, the line that it reads only, then the person's `message`,
        which it ends with. A resume sends none (F181.4)."""
        return self.no_project(CHAT_SKILL, PILOT_CHAT_KIND, at, [READS_ONLY], [message])

    def quoted(self, item_id: uuid.UUID | None, block_id: int | None) -> list[str]:
        """The item a project chat's message quotes, a Turn's quote by
        `item_id` or by its block `block_id`, as it stands when the message
        is sent: its line as `pilot.py items list` prints it, open or closed
        (`_item_lines`), then each of its blocks with its section's heading
        and its answer as it stands, who gave it among it (`_answer_line`).
        Nothing where the message quotes nothing, or a block of no item, a
        draft's."""
        heading = QUOTED_HEADING
        if block_id is not None:
            block = self.db.get_one(Block, block_id)
            item_id = self.db.scalar(
                select(Item.id).where(Item.id == block.document_id)
            )
            heading = QUOTED_BLOCK_HEADING.format(block=block.local_id)
        if item_id is None:
            return []
        (line,) = self._item_lines(Item.id == item_id)
        text = self.db.scalar(
            select(Document.published_text).where(Document.id == item_id)
        )
        blocks = [] if text is None else dsl.parse(text).blocks
        return [
            heading,
            line,
            *(
                " · ".join(
                    [
                        block.local_id,
                        block.kind,
                        *([] if block.section is None else [block.section.heading]),
                        _answer_line(block),
                    ]
                )
                for block in blocks
            ),
        ]

    def _changed(self, project: Project, closed: datetime | None) -> list[str]:
        """What changed in the record since the project's chat that closed at
        `closed`, oldest first, each by the time the record keeps for it, as
        no log of it is kept: an item added and one closed, a block of an
        item answered or done, a plan note added and one struck, and the
        project paused or resumed. A task's status move is none of them: no
        time dates one. Nothing with no chat closed before, or nothing
        changed since."""
        if closed is None:
            return []
        changes: list[tuple[datetime, int, str]] = []
        closer = aliased(User)
        for item, done_by in self.db.execute(
            select(Item, closer.handle)
            .outerjoin(closer, closer.id == Item.done_by_user_id)
            .where(
                Item.project_id == project.id,
                (Item.created_at > closed) | (Item.done_at > closed),
            )
            .order_by(Item.seq)
        ):
            named = f"{item.kind_code} · {item.title or '(no title)'}"
            if item.created_at > closed:
                changes.append((item.created_at, 0, f"item {item.seq} added · {named}"))
            if item.done_at is not None and item.done_at > closed:
                by = "" if done_by is None else f" by {done_by}"
                changes.append(
                    (
                        item.done_at,
                        2,
                        f"item {item.seq} closed ({item.done_cause_code}{by})"
                        f" · {named}",
                    )
                )
        for block, seq, kind, title, by in self.db.execute(
            select(Block, Item.seq, Item.kind_code, Item.title, User.handle)
            .join(Item, Item.id == Block.document_id)
            .outerjoin(User, User.id == Block.answered_by_user_id)
            .where(
                Item.project_id == project.id,
                (Block.answered_at > closed) | (Block.done_at > closed),
            )
            .order_by(Item.seq, Block.position)
        ):
            named = f"{kind} · {title or '(no title)'}"
            given = "" if by is None else f" by {by}"
            if block.answered_at is not None and block.answered_at > closed:
                changes.append(
                    (
                        block.answered_at,
                        1,
                        f"item {seq}'s {block.local_id} answered{given} · {named}",
                    )
                )
            if block.done_at is not None and block.done_at > closed:
                changes.append(
                    (
                        block.done_at,
                        1,
                        f"item {seq}'s {block.local_id} done{given} · {named}",
                    )
                )
        for note in self.db.scalars(
            select(PlanNote)
            .where(
                PlanNote.project_id == project.id,
                (PlanNote.created_at > closed) | (PlanNote.deleted_at > closed),
            )
            .order_by(PlanNote.id)
        ):
            on = (
                "the plan" if note.plan_task_id is None else f"task {note.plan_task_id}"
            )
            if note.created_at > closed:
                changes.append(
                    (
                        note.created_at,
                        3,
                        f"note {note.note_id} added on {on} · {note.summary}",
                    )
                )
            if note.deleted_at is not None and note.deleted_at > closed:
                changes.append(
                    (
                        note.deleted_at,
                        4,
                        f"note {note.note_id} struck on {on} · {note.summary}",
                    )
                )
        for transition, at, by in self.db.execute(
            select(ProjectTransition.kind_code, ProjectTransition.at, User.handle)
            .join(User, User.id == ProjectTransition.by_user_id)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code.in_(
                    [TransitionKind.PAUSED, TransitionKind.RESUMED]
                ),
                ProjectTransition.at > closed,
            )
            .order_by(ProjectTransition.id)
        ):
            changes.append((at, 5, f"the project {transition} by {by}"))
        if not changes:
            return []
        changes.sort(key=lambda change: change[:2])
        return [
            CHANGED_HEADING,
            *(f"{utc_time(at)} · {what}" for at, _, what in changes),
        ]

    def _standing(self, project: Project, person: User) -> str:
        member = self.db.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        )
        return "not a member" if member is None else "member"


def _earlier_chats(closed: datetime | None) -> str | None:
    """The line naming `chat.md` and the project's latest chat to close, at
    `closed`; None while none has."""
    if closed is None:
        return None
    return (
        "Earlier chats of this project are in chat.md; the latest closed"
        f" {utc_time(closed)}."
    )


PILOT_CHAT_KIND = "a chat with Pilot"
"""The kind of a Pilot chat's brief, which the store's map reads its frame
from (F181.3)."""

READS_ONLY = (
    "You read only — no `pilot-store`, nothing under `/work` you can write."
    " Answer from the tree, the records and the fleet tools; what you would"
    " change, say so and name where it is done, the project's chat or the"
    " person."
)
"""The line that a Pilot chat reads only (F181.2), as the chat skill's frame
reads it."""


CONVERSATION_KIND_LINE = "a conversation with a session in"
"""How the kind of a Conversation's brief opens, which the store's map reads
its skill and its frame from (§5.3)."""


def conversation_kind(environment: Environment, caller_session: str | None) -> str:
    """The kind of a Conversation's brief (§5.3): its caller, as `chat.md`
    names it too."""
    return f"{CONVERSATION_KIND_LINE} {caller_named(environment, caller_session)}"


BY_A_CALL = "Started by a call"

_DRAFT_BY_A_CALL = re.compile(
    rf"^The draft: project\.md(?:, empty)?\. ({BY_A_CALL}.*)$", re.MULTILINE
)
"""The draft's line of a definition chat's brief by a call, the sentence
naming the call its group."""


def _by_a_call(call: Call | None) -> str:
    """Who started a call's draft, in place of the person who started one
    from the plus (§5.3): the call, from its environment and for its person,
    each as far as `call` names it."""
    said = BY_A_CALL
    if call is not None and call.environment is not None:
        said += f" from {call.environment}"
    if call is not None and call.for_handle is not None:
        said += f", for {call.for_handle}"
    return f"{said}."


def _started_by_a_call(brief: str) -> str:
    """The sentence naming the call in `brief`, the first brief of a call's
    draft (`_by_a_call`), its environment and its person as that brief named
    them, which its words alone hold (DB decision 77). The frame's line
    comes before the call's words, so the first match is the frame's."""
    named = _DRAFT_BY_A_CALL.search(brief)
    # The call's Turn is the definition chat's brief by a call.
    assert named is not None
    return named[1]


def create_refused(refusal: str) -> str:
    """The server's turn after a turn of an unattended draft's definition
    chat at whose end Create project was refused (F151.2; DB 342): the
    refusal in Create's words, "Cannot create <name> because <cause>",
    between the line saying the server tried it and what to do."""
    return "\n".join((CREATE_REFUSED, refusal, CREATE_REFUSED_END))


def is_follow_up(turn: Turn) -> bool:
    """Whether the Turn is the server's follow-up (`BriefService.follow_up`)."""
    return turn.author_user_id is None and turn.message.endswith(FOLLOW_UP_END)


def is_restarted(turn: Turn) -> bool:
    """Whether the Turn is the server's after a work item's restart
    (`BriefService.restarted`)."""
    return turn.author_user_id is None and turn.message.startswith(RESTARTED)


def _where_it_stands(
    *, done: bool, failed: bool, read: bool, written_back: bool
) -> str:
    """Where a registered document stands, as the restart's line names it."""
    if done:
        return "closed and written back in place" if written_back else "closed"
    if failed:
        return "open, its read failed"
    return "published, open" if read else "registered, not read yet"


def _printed(path: str, line: int | None, message: str) -> str:
    """A fault as the hook's check prints it (`pilot-sync`'s `render`)."""
    return f"{path}: {message}" if line is None else f"{path}:{line}: {message}"


def switch_grants(source: str) -> Mapping[bool, str] | None:
    """A worker's grants text by the position of the switch, auto pilot on or
    off, as `source`, the store's grants file, holds it: under
    `GRANTS_SECTION`, the fenced block right under each label of
    `SWITCH_LABELS`, a position with no block or an empty one left out. None
    where the file has no such section."""
    section = _GRANTS_SECTION.search(source)
    if section is None:
        return None
    grants: dict[bool, str] = {}
    for label, text in _GRANTS_BLOCK.findall(section.group(1)):
        if text.strip():
            grants.setdefault(label == SWITCH_LABELS[True], text.rstrip("\n"))
    return grants


def topic_branch(project: Project, task: PlanTask | None, title: str) -> str | None:
    """The topic branch of a work item titled `title`, `TOPIC_BRANCH`: the
    project's folder, its slug, then the id of the plan's task `task` it
    serves, or its title in kebab case where it serves none. None where such
    a title holds no letter or digit."""
    name = (
        task.task_id
        if task is not None
        else "-".join(re.findall(r"[^\W_]+", title.lower()))
    )
    return f"pilot/{folder(project)}/{name}" if name else None
