"""The tools on the conversations with Pilot, each of them that of the environment which
opened it."""

import uuid
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pilot_projects_client.conversations import ConversationSchema, ReplySchema
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.clock import Clock
from pilot_tools.tools.shared import ProjectRef

_WAIT_MS = 900_000
_MOST_WAIT_MS = 3_600_000

ASK_EVERY_SECONDS = 2.0
"""How long a wait for Pilot leaves between two asks of whether its turn is over."""

ASK_SECONDS = 20.0
"""How long one such ask has for its answer. Meanwhile the caller isn't told that the wait
goes on."""

TELL_EVERY_SECONDS = 30.0
"""After how long a wait tells its caller again that it goes on. Claude Code ends a call that
said nothing for 300 seconds."""

STILL_RUNNING = "Pilot's turn is still running"

ConversationRef = Annotated[
    uuid.UUID,
    Field(
        description=(
            "The conversation's id, as `start_conversation` and"
            " `list_conversations` answer it"
        )
    ),
]

MessageText = Annotated[
    str,
    Field(
        pattern=r"\S",
        description="Your message, in your own words. Pilot reads it verbatim",
    ),
]


class Conversation(BaseModel):
    """A conversation with Pilot about a project, as it stands."""

    id: uuid.UUID = Field(
        description="Its id, which the other conversation tools take as `conversation`"
    )
    project: uuid.UUID = Field(
        description="The id of the project it is about, which `get_project` takes"
    )
    environment: str = Field(
        description="The id of the environment whose session opened it"
    )
    session: str | None = Field(
        description="The name of the session that opened it; none where it gave none"
    )
    opened_at: str = Field(description="When it was opened, in UTC")
    closed_at: str | None = Field(
        description="When it was closed, in UTC; none while it is open"
    )
    close_cause: (
        Literal["ended", "timeout", "finished", "reopened", "archived"] | None
    ) = Field(
        description=(
            "Why it was closed: `ended` by `end_conversation`, `timeout` by"
            " Pilot once it stood quiet for some time after its last turn,"
            " `finished`, `reopened` or `archived` when its project was;"
            " none while it is open"
        )
    )
    turns: int = Field(description="The count of its turns so far")
    running: bool = Field(
        description=(
            "Whether a turn of it is in flight, a stopped one that has not"
            " ended yet included: `send` is refused while one is"
        )
    )


class Conversations(BaseModel):
    """The conversations with Pilot a caller's environment opened."""

    conversations: list[Conversation] = Field(
        description="A row per conversation, in the order they were opened"
    )


class SentMessage(BaseModel):
    """The turn a message started."""

    turn: int = Field(description="The turn's number in the conversation")


class TurnResponse(BaseModel):
    """Pilot's reply to your latest message in a conversation, as it stands."""

    turn: int | None = Field(
        description=(
            "The number of the turn your message started, as `send` answered"
            " it, 1 for the conversation's first; none while `state` is"
            " `running`"
        )
    )
    state: Literal["running", "done", "error", "interrupted"] = Field(
        description=(
            "`running` while the turn is in flight: the wait ran out first, so"
            " call again. `done` once it has ended, `error` when it failed,"
            " `interrupted` when it was stopped: by `interrupt`, by a person,"
            " or by Pilot while it updated"
        )
    )
    text: str | None = Field(
        description=(
            "Every message Pilot wrote in the turn, in order, separated by"
            " `\\n\\n---\\n\\n`: the ones so far while `running`. A turn that"
            " failed ends it with why, as a section of its own. None when"
            " there is none"
        )
    )


def _said_of(conversation: ConversationSchema) -> Conversation:
    said = conversation.model_dump(mode="json")
    return Conversation.model_validate(said | {"project": said["project_id"]})


async def _reply_within(
    seconds: float, apps: Apps, clock: Clock, ctx: ToolCall, conversation: uuid.UUID
) -> ReplySchema:
    """Pilot's reply once no turn of the conversation is under way, or as far as it is once
    the `seconds` are over. The wait is this server's: Projects answers each ask at once,
    and between two of them no thread is taken."""

    async def is_under_way() -> bool:
        stands = await apps.answer(
            ctx,
            lambda call: apps.projects.conversation(call, conversation),
            seconds=ASK_SECONDS,
        )
        return stands.running

    started = told = clock.now()
    while True:
        over = clock.now() - started >= seconds
        if over or not await is_under_way():
            reply = await apps.answer(
                ctx, lambda call: apps.projects.reply(call, conversation)
            )
            # Another turn may have started since the ask.
            if over or reply.state != "running":
                return reply
        now = clock.now()
        if now - told >= TELL_EVERY_SECONDS:
            await ctx.report_progress(now - started, seconds, STILL_RUNNING)
            told = now
        left = started + seconds - clock.now()
        await clock.sleep(max(0.0, min(ASK_EVERY_SECONDS, left)))


def register_conversations(server: FastMCP, apps: Apps, clock: Clock) -> None:
    @server.tool()
    async def start_conversation(
        ctx: ToolCall, project: ProjectRef, text: MessageText
    ) -> Conversation:
        """Open a conversation with Pilot about a project Pilot manages, by
        its id, its folder or a link, with your first message: Pilot reads `text`
        verbatim and answers it in a turn of its own, which runs on after the
        call returns: read its reply with `get_response`. On a finished project Pilot answers from what it reads
        and changes nothing. Answers the conversation as `get_conversation`
        does, `{id, project, environment, session, opened_at, closed_at,
        close_cause, turns, running}`, its first turn running: hold it by its
        `id`, which the other conversation tools take as `conversation`. It
        is your environment's: a later session there finds it with
        `list_conversations`, and no other environment's session reaches it.
        Several may be open on one project at once. Refused, with nothing
        opened: a project no id, folder or link names, a draft, an archived
        project, a call whose entry for these tools sends no environment, and
        every call while Pilot is updating."""
        return _said_of(
            await apps.answer(
                ctx, lambda call: apps.projects.start_conversation(call, project, text)
            )
        )

    @server.tool()
    async def send(
        ctx: ToolCall, conversation: ConversationRef, text: MessageText
    ) -> SentMessage:
        """Send your next message in a conversation with Pilot about a
        project Pilot manages, by the conversation's id: Pilot reads `text`
        verbatim, in a new turn. It answers at once with `{turn}`, the
        turn's number in the conversation, and the turn runs on: read its
        reply with `get_response`. One message
        is in flight at a time and nothing is queued: while a turn of the
        conversation is in flight, a stopped one that has not ended yet
        included, the call is refused and nothing is sent. Refused the same
        way: a closed conversation, an archived project's, and every call
        while Pilot is updating. A message that could not be delivered is an
        error saying why. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        sent = await apps.answer(
            ctx, lambda call: apps.projects.send(call, conversation, text)
        )
        if sent.error is not None:
            raise ToolError(sent.error)
        return SentMessage(turn=sent.turn)

    @server.tool()
    async def get_response(
        ctx: ToolCall,
        conversation: ConversationRef,
        wait_ms: Annotated[
            int,
            Field(
                ge=0,
                description=(
                    "How long to hold for the turn's end, in ms. Defaults to"
                    f" {_WAIT_MS} (15 min), so one call usually returns the whole"
                    f" turn, and is capped at {_MOST_WAIT_MS} (60 min): a larger ask is"
                    " clamped down to the cap, never refused. 0 answers at once."
                ),
            ),
        ] = _WAIT_MS,
    ) -> TurnResponse:
        """Wait for Pilot's reply to your latest message in a conversation
        with Pilot about a project Pilot manages, by the conversation's id:
        the one way a reply comes back. It holds until the turn in flight
        ends or `wait_ms` runs out, whichever comes first, and answers at
        once when no turn is in flight. Returns `{turn, state, text}`:
        `state` is `done` when the turn ended, `error` when it failed,
        `interrupted` when it was stopped, and `running` when the wait ran
        out first: call again; `turn` is the number `send` answered for your
        message, 1 for the conversation's first, and none on `running`;
        `text` is every message Pilot wrote in the turn, in
        order, separated by `\\n\\n---\\n\\n`, and none when there is none.
        Several sections mean several messages; only `state` says the turn
        is over. On `running` it holds the messages so far, and a later call
        returns them all again. A turn that failed ends `text` with why, as
        a section of its own. Called again after the turn has ended, it
        answers the same reply, until your next `send`; a closed
        conversation answers its last. While it holds it reports progress
        twice a minute, which keeps a client that ends a silent call from
        ending it. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        reply = await _reply_within(
            min(wait_ms, _MOST_WAIT_MS) / 1000, apps, clock, ctx, conversation
        )
        return TurnResponse(
            turn=None if reply.state == "running" else reply.turn,
            state=reply.state,
            text=reply.text,
        )

    @server.tool()
    async def get_conversation(
        ctx: ToolCall, conversation: ConversationRef
    ) -> Conversation:
        """Read where a conversation with Pilot about a project Pilot manages
        stands, by the conversation's id. Returns `{id, project, environment,
        session, opened_at, closed_at, close_cause, turns, running}`:
        `project` is the project's id, `environment` and `session` the
        environment's id and the session's name that opened it; `closed_at`
        and `close_cause` are none while it is open; `turns` counts its turns
        so far, and `running` says whether one is in flight, when `send` is
        refused. It answers no message of the conversation: `get_response`
        does. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return _said_of(
            await apps.answer(
                ctx, lambda call: apps.projects.conversation(call, conversation)
            )
        )

    @server.tool()
    async def list_conversations(
        ctx: ToolCall,
        project: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "The one project whose conversations to list, by its id, its"
                    " folder or a link, as `start_conversation` takes it. Omit"
                    " for every project's."
                ),
            ),
        ] = None,
    ) -> Conversations:
        """List the conversations with Pilot about the projects Pilot manages
        that your environment opened, open and closed, in the order they were
        opened: this session's and every earlier session's there, so that a
        later session finds its predecessor's. With `project`, those about
        that project alone. Returns `{conversations}`, each as
        `get_conversation` answers it. No other environment's conversation is
        listed, and a call whose entry for these tools sends no environment
        lists none. A `project` no id, folder or link names is refused."""
        listed = await apps.answer(
            ctx, lambda call: apps.projects.conversations(call, project=project)
        )
        return Conversations(
            conversations=[_said_of(each) for each in listed.conversations]
        )

    @server.tool()
    async def interrupt(ctx: ToolCall, conversation: ConversationRef) -> Conversation:
        """Stop the turn in flight of a conversation with Pilot about a
        project Pilot manages, by the conversation's id: the turn ends where
        it is, and the conversation is kept for your next `send`. Answers
        the conversation as `get_conversation` does; its `running` stays true
        until the stopped turn has ended, and `send` is refused until then:
        `get_response` waits for that end, and answers the turn
        `interrupted`.
        With no turn in flight it changes nothing, on a closed conversation
        too. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return _said_of(
            await apps.answer(
                ctx, lambda call: apps.projects.interrupt(call, conversation)
            )
        )

    @server.tool()
    async def end_conversation(
        ctx: ToolCall, conversation: ConversationRef
    ) -> Conversation:
        """Close a conversation with Pilot about a project Pilot manages, by
        the conversation's id: a turn in flight is stopped first, and the
        conversation takes no further message. Answers the conversation as
        `get_conversation` does, its `close_cause` `ended`. Ending one that
        is closed already succeeds and changes nothing: it stays closed as it
        was. A conversation no id names is refused, and one
        that another environment opened is refused in the same words."""
        return _said_of(
            await apps.answer(
                ctx, lambda call: apps.projects.end_conversation(call, conversation)
            )
        )
