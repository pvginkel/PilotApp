"""A transcript's file read into its publication (F152.3): whole, or from
its boundary on where the file grew (F152.15).

A transcript's file is JSON Lines, a line an object, and a line is read once
its newline is written. The facts are read off the lines in the file's order:

- **The collection record.** The file's size and time are the open file's
  own, the time cut to the microsecond Pilot holds one at, and the bytes read
  are those the size counts.
- **The place.** The working directory is the first line's that carries one,
  and a tool call's the one its line names. The repository is the checkout
  that holds it: the first folder under a checkout root, the roots' `scratch`
  folder aside. The environment is a main
  thread's alone: the id the managed instruction file opens with, in the
  `instructions` attachment that lists the files a process loaded, the first
  where the file names two.
- **A sub-agent's record**, the file beside its own: its type, the
  description its spawning call gave its task and that call's id, the
  record's `agentType`, `description` and `toolUseId`, each none where the
  record or the key is missing. A workflow's agent's names no call, nor
  does one older than Claude Code 2.1.144.
- **A fork's copies.** A fork, a sub-agent whose record's type is `fork`,
  opens its file with copies of its parent's lines, the message that holds
  the call that started it among them. The lines of that message, and every
  line timed at or before the one of them that holds the call, are its
  parent's: no line follows them, and of them the place alone is read, the
  directory the fork runs in as its parent does. A fork whose file holds no
  line of that call copies none.
- **A Launch**, on a main thread, starts at the file's first line with a time
  and at the first such line after a cost line, the line a process writes as
  it exits (DB 586). It ran the version of Claude Code its lines name, the
  first that names one; a Launch none of whose lines names a version is not
  published. A line that names another version is a later process's, one
  that follows a killed one: it starts a Launch, which opens with the lines
  with a time since the last that named the earlier version, where there
  are any, since they name none, as the queue's lines a process writes
  before its first prompt do. A process picked up under the same version
  joins the Launch before it.
- **A Launch's end** is the time of its last line that carries one, the
  open Launch's the last so far, whatever the times of the lines before.
  The cost line's start and totals are not read.
- **A Launch's components**: Claude Code at its version, and each plugin
  its process loaded, `plugin:<name>`, at the version the first of these
  lines names, a plugin's files lying under its cache's
  `plugins/cache/<marketplace>/<name>/<version>/`: a skill's body, or the
  body an `invoked_skills` attachment shows again, by its base directory;
  the system prompt a snapshot records, or the shape the requests of a
  Launch's first Call name, which a session started as a plugin's agent
  has. A path a tool's result, the model or a prompt quotes is not read.
  No line says when a version was released.
- **A Prompt** is a main thread's `user` line whose source Claude Code names:
  `promptSource`, or on a line with none that is no `isMeta` one, the older
  `turnOrigin` or `origin.kind`, read in the newer word where it means the
  same. An older prompt that names none, its line carrying the permission
  mode a prompt's line does, is read by its session's entry point: `sdk` in
  a headless one, `typed` in an interactive one. It was received when its
  `enqueue` line was written, where the queue holds one with its text, else
  at its own time.
- **A message Claude takes in the middle of a run** is a Prompt too: a main
  thread's `queued_command` attachment, a task notification
  (`commandMode` `task-notification`) read as `system` and a person's
  message (`prompt`) as `queued`. It was received when it was queued: its
  text's `enqueue` line, the queue's first of that text, or where a
  `remove` took that one out before the attachment was written, the first
  of that text the removes took out; else at its own time.
- **A Call** is the `assistant` lines under one `message.id`, placed by the
  first of them; its usage, model and completion time are the last one's.
- **A Call's own choices**, what Claude Code records of them, each from the
  version that writes it and none on older lines:
  - the model asked for, where it is not the one that answered: the model a
    fallback left, by a `fallback` block among the Call's or a
    `model_refusal_fallback` line that names the request the Call answered,
    else the lines' `requestedModel`;
  - the effort, and the skill and plugin it acted under: the lines'
    `effort`, `attributionSkill` and `attributionPlugin`;
  - its thinking tokens and how the response ended: the last line's
    `usage.output_tokens_details.thinking_tokens` and `stop_reason`, the
    end published where it was none of the ordinary ones, `end_turn` and
    `tool_use`.
- **A Call's sending time** is the time of the `api-request` line its first
  line names by `requestRef`, among the request lines written since the one
  the Call before it named: a retry writes a request line again, and the
  Call names the last. A Call names none where the version writes none, and
  is sent at none where no such line stands before its first line.
- **A cache miss** (DB 546): a Call missed the cache its predecessor left
  where more than half of the lesser of what that one left, the tokens it
  read from the cache and wrote to it, and the Call's own context was not
  read from the cache, and that context is at least nine tenths of what was
  left. Its cause is the first that holds, in Miss Cause's order:
  - `compaction`, its chain crossed one;
  - `model`, the model that answered or the effort is another than its
    predecessor's;
  - `ttl`, it was sent, or where it names no request it completed, longer
    after its predecessor completed than what that one left lasts: an hour
    where it wrote to the cache that lasts an hour, else five minutes;
  - `rewind`, its predecessor is not the Call before it;
  - `version`, its first line names another version of Claude Code than
    its predecessor's;
  - `system`, its request's `shapeHash`, a digest of the system prompt and
    the tools, is another than its predecessor's request's;
  - `history`, its request kept fewer messages, `keep`, than its
    predecessor's sent, those it kept and its `tail`;
  - else `unknown`.
- **An Event** is on the last Call whose first line stands before its line,
  else on the transcript's first Call:
  - `api_retry`, a `system` line of subtype `api_error`, an error Claude
    Code sends the request again after, its `error.status` the detail;
  - `api_error`, an `isApiErrorMessage` line, the response Claude Code
    wrote itself for a request that failed, its `apiErrorStatus` the
    detail;
  - `interrupt`, a `user` line holding a text block of exactly Claude
    Code's words for a response the person interrupted. A tool call the
    person interrupted is its Tool Call's, below.
- **A Compaction** is a `system` line of subtype `compact_boundary`, made
  when the line was written: `compactMetadata` gives its trigger and the
  tokens before it, and where the version records them the tokens after it
  and how long it took.
- **A Call's chain.** A line follows the one its `parentUuid` names, and a
  compaction's boundary the one its `logicalParentUuid` names. A Call's
  predecessor is the nearest Call up the chain from its first line, and its
  compaction the boundary crossed on the way, the nearest where the chain
  crosses several, by its place among the transcript's. Claude Code writes
  some lines before the line they follow, so a chain goes on through a line
  wherever the file holds it, and passes the lines of its own Call and of
  one that began later in the file: a predecessor is an earlier Call. A
  chain that ends at a line that follows none, names a line the file does
  not hold, or turns back on itself reaches no predecessor, and keeps a
  compaction it crossed.
- **A Tool Call** is a `tool_use` block of a Call's lines, requested at its
  line's time, and its result the first `tool_result` block that names its
  id, in a `user` line of the thread. Its argument is an Agent call's
  description, any other's first of its input that is text, which is its
  command, path or query, cut to its first line that is not blank, and its
  MCP server the one its name is under, `mcp__<server>__<tool>`. The result gives when
  it returned, whether it was an error, and the characters of its text.
  - An exit code is Bash's alone: the `Exit code N` its error opens with,
    and 0 where its result is no error, which is not published: Pilot
    holds an exit code where it was not zero, and refuses a 0.
  - It was interrupted where Bash's own record of the result says so, and
    where an error opens in Claude Code's words for a person's interruption.
  - Its output was saved to disk where the result opens in Claude Code's
    words for that, never where it quotes them. The full size is the saved
    file's characters, the file found under `projects` by the path the
    result names; else the characters the result states; else none.
  - It was denied where its result is an error and Claude Code says by
    what: by a hook, `hook`, where the result opens in Claude Code's words
    for a `PreToolUse` hook's block of that tool, whatever its line names;
    else by the `toolDenialKind` its result's line names, from 2.1.201: a
    permission rule, `rule`, for `permission-rule`, the person, `person`,
    for `user-rejected`, and any other in Claude Code's own word. A
    `toolDenialKind` of `interrupted` is no denial: the person interrupted
    the call.
  - A successful Edit or Write edited the file its input names, from its
    working directory, where a checkout holds it: a File Edit of the
    checkout's Repository and the path within it, a worktree under the
    checkout's `.claude/worktrees` the checkout's own, its lines by
    `changes.py`'s rule.
  - A successful Bash call made the commits its command makes
    (`changes.py`) in a directory a checkout holds, each with its subject
    and the hash its output shows, or a `git log` that follows it in that
    Repository, none where none does; a commit whose hash the reading holds
    as another's is not held again. A later call's `git log` in a Repository
    shows the hash of the latest commit made there under its line's subject
    that showed none. A failed call made none.
- **A Hook Run** is a hook command a Stop hook's summary names, a main
  thread's `system` line of subtype `stop_hook_summary` (2.1.250 on), on
  the latest Prompt before it, with the command's duration. It failed where
  an error the hook reported for the Stop event names its command and the
  summary's `toolUseID`, the summary's `failedHookErrorIndexes` name its
  place, or the summary names one hook and an error. It prevented the end
  where the summary says it prevented the run from going on. A tool's hooks
  log no summary.
- **The Context Parts of a Launch's first Call**, what it carried, each
  where Claude Code records what the model saw; on a sub-agent's thread,
  of its first Call:
  - the system prompt and the tools' schemas, `system_prompt` and
    `tool_schemas`, from the line of the shape its request's `shapeHash`
    names (2.1.300 on), else from the `prompt_snapshot` the Launch wrote
    before it (2.1.261 on, at a file's first Launch), each where the line
    records one: the characters of the system prompt's text, but for a
    snapshot's marker of where Claude Code splits it, and of the tools as
    JSON;
  - each instruction file the `instructions` attachment before it lists,
    an `instruction_file` named by its path, of its content's characters;
  - the parts injected before it, below;
  - each Prompt the Launch received before it, `prompt`, of the Prompt's
    characters: on a sub-agent's thread, its task, the `user` lines before
    its first Call that are no `isMeta` one.
- **The Context Parts injected before a Call**, all of a later Call's, in
  the file's order, from the last Call's first line, or the Launch's start,
  to the Call's own:
  - an attachment shown to the model, the line's `rendered` text (2.1.261
    on): an instruction file loaded once the Launch was under way,
    `nested_memory` or a later `instructions`, an `instruction_file` named
    by its path, of its content's characters; each skill's body an
    `invoked_skills` shows again, a `skill_body` named by its skill, of its
    content's characters; else a `reminder` named by its type, of the
    shown text's characters. A message taken in the middle of a run is no
    part on a main thread, where it is a Prompt, and an attachment never
    shown none;
  - a skill's body, the `isMeta` line whose `sourceToolUseID` names the
    `Skill` call it expanded, or that opens with Claude Code's words for one,
    a `skill_body` of its text's characters, named by the skill that call
    asked for: one expanded for a typed command names no call, and no skill;
  - a compaction's summary, the `isCompactSummary` line, a
    `compact_summary` of its text's characters.

**From the boundary on.** A reading leaves a carry (`carry.py`): where it
stood before the file's last Call, or, where the labeller labelled what it
took, before the first line of the labeller's boundary's Call, which is no
later (F152.15). It keeps where it stood before each Call's first line for
that. Given that carry, a file that grew is read
from the boundary's byte on, and its publication is an appended one: the
Calls from the boundary's on, the Launches that wrote a line from there on,
the first with its Prompts from there on and with the components it named
before the boundary too, the Compactions made from there on, and the four
places the boundary names. A Stop hook's summary follows
its run's last Call, so its Prompt was received before the boundary: where
one from there on lies on that Prompt, the first Launch's Prompts open with
it, published again with its Hook Runs, and the boundary names its place.
Such a reading holds no line before the boundary's byte but the one the
carry names, with where the chain leads from it as the lines before that
byte stand and what the Call it leads to left the next, the request lines
before it written since the last one a Call named, the commits made before
it that showed no hash and the hashes of the others, the Events before it
where no Call is, the latest Prompt before it where the Launch open there
received it, with its Hook Runs, what the lines before it record of the
Context Parts of the boundary's Call where it is its Launch's first, the
Context Parts injected before that Call, and on a fork's thread the call
that started it, with the message that holds it and that line's time where
a line before the boundary does, so it stops, and the file is read whole,
where:

- the file is no larger than the one the carry was built on, or its bytes
  from the boundary's to its old end are other than those read then
  (F152.17);
- a line's `parentUuid`, or a compaction's `logicalParentUuid`, names a
  line that is neither the carry's nor one from the boundary's byte on, a
  tool's result or a skill's body names a request no line from that byte
  on makes, or a fallback's line one no Call from that byte on answered:
  each reaches behind the boundary, or names a line written later;
- a request of a Launch's first Call names a shape no line from the
  boundary's byte on records: a resumed process names the shapes an earlier
  one's lines record;
- a line is one the carry awaits, named by a line before the boundary that
  the file held no line of there: a chain before the boundary goes on
  through it;
- a Stop hook's summary lies on a Prompt received before the Launch open at
  the boundary;
- the record names another fork's call than the one the carry was read
  with, or the thread is no fork's where the carry was read as one, or one
  where it was not;
- a fork's line from the boundary's byte on holds the call that started it,
  where the carry was read with no line of it;
- a `git log` from the boundary's byte on gives a commit made before it,
  whose hash no line before it showed, a hash no commit the reading holds
  has.
"""

import json
import os
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from pilot_collection.publication import PublicationSchema
from pydantic import ValidationError

from pilot_collector import VERSION
from pilot_collector.carry import (
    Carry,
    Checkpoint,
    Fork,
    Lead,
    Left,
    Standing,
    Unhashed,
    digest,
)
from pilot_collector.home import Transcript, modified_at, record_of
from pilot_collector.reader_lines import (
    _CACHED,
    _Call,
    _changed,
    _repository,
    written_at,
)
from pilot_collector.reader_thread import NotContinuedError, _Thread
from pilot_collector.settings import Settings

CLAUDE_CODE = "claude-code"
"""The Component whose version a Launch's lines carry."""

_PLUGIN = "plugin:"
"""What a plugin's Component's code opens with, before the plugin's name."""

_ERRORS = {"api_retry": True, "api_error": True, "interrupt": False}
"""Whether an Event of each kind the collector reads counts as an error."""

_FORK = "fork"
"""The type a sub-agent's record names a fork by: a sub-agent started with
a copy of its parent's context."""

_HOUR = timedelta(hours=1)
"""How long what a Call wrote to the cache that lasts an hour lasts."""

_FIVE_MINUTES = timedelta(minutes=5)
"""How long what a Call left in the cache lasts where it wrote nothing to
the cache that lasts an hour."""

_ORDINARY = (None, "end_turn", "tool_use")
"""How a response ends that is no Stop Reason's: a line written before the
end names none."""

_MCP = "mcp"
"""What the name of an MCP server's tool opens with, before the server."""

_MALFORMED = (ValueError, KeyError, TypeError, AttributeError)
"""What reading a line the collector does not read raises."""


class UnreadableError(Exception):
    """A transcript's file the collector cannot read, with the reason."""


@dataclass(frozen=True)
class Read:
    """A transcript's file as one reading took it."""

    publication: PublicationSchema
    carry: Carry
    """What a reading of the file, grown, continues: where the reading
    stood before its last Call's first line."""
    calls: tuple[str, ...]
    """The Calls the labeller reads in what the reading took (`labeller.md`
    § Names both sides compute): the `message.id` of every assistant line,
    in the order of its first, a line Claude Code wrote itself and a fork's
    copy of its parent's among them, and of the file's last line where it
    parses with no newline yet."""
    stood: dict[str, Standing] = field(default_factory=dict)
    """Where the reading stood before the first line of each Call it took,
    by its `message.id`."""
    content: bytes = field(default=b"", repr=False)
    """The file's bytes the reading took, from the first on."""
    start: int = 0
    """Where in the file the first of them stands."""
    checkpoint: Checkpoint | None = None
    """The labeller's checkpoint the carry the reading continues holds, from
    whose boundary on the labeller labels what it took; none for a whole
    reading, and for one continuing a carry that holds none."""

    def carried(self, checkpoint: Checkpoint | None) -> Carry:
        """What a reading of the file, grown, continues, where the labeller
        labelled what this one took and handed back `checkpoint`: the carry
        stands before the first line of the checkpoint's boundary's Call,
        and holds it. The reading's own carry, with no checkpoint, where
        `checkpoint` is none or names a Call the reading took none of."""
        stands = None if checkpoint is None else self.stood.get(checkpoint.call)
        if stands is None:
            return self.carry
        return replace(
            self.carry,
            stands=stands,
            end=digest(self.content[stands.byte - self.start :]),
            checkpoint=checkpoint,
        )


def _server(tool: str) -> str | None:
    """The MCP server a tool is of, by its name; none for another tool."""
    parts = tool.split("__")
    return parts[1] if len(parts) >= 3 and parts[0] == _MCP else None


def _resolved(
    standing: Standing, unhashed: set[Unhashed], hashed: list[tuple[Unhashed, str]]
) -> Standing:
    """Where a reading stood, each commit made before it whose hash a line
    the reading took later showed, as `hashed` gives it, held at that
    hash."""
    if all(made in unhashed for made in standing.unhashed):
        return standing
    kept = tuple(made for made in standing.unhashed if made in unhashed)
    shown = {
        (made.repository, sha)
        for made, sha in hashed
        if made in standing.unhashed and made not in unhashed
    }
    return replace(standing, unhashed=kept, hashes=standing.hashes | shown)


def _missed(left: Left, tokens: dict[str, int]) -> bool:
    """Whether a Call of these tokens missed the cache its predecessor left
    (DB 546)."""
    context = tokens.get("input", 0) + sum(tokens.get(kind, 0) for kind in _CACHED)
    compared = min(left.cached, context)
    unread = compared - tokens.get("cache_read", 0)
    return 2 * unread > compared and 10 * context >= 9 * left.cached


def _cause(call: _Call, chain: Lead) -> str | None:
    """Why the Call missed the cache its predecessor left, the first cause
    that holds in Miss Cause's order; none where it did not miss."""
    left = chain.left
    if left is None or not _missed(left, call.tokens):
        return None
    request = call.request
    if chain.compaction is not None:
        return "compaction"
    if _changed(left.model, call.model) or _changed(left.effort, call.effort):
        return "model"
    if (call.sent_at or call.completed_at) - left.completed_at > (
        _HOUR if left.hour else _FIVE_MINUTES
    ):
        return "ttl"
    if left.place != call.place - 1:
        return "rewind"
    if _changed(left.version, call.version):
        return "version"
    if _changed(left.shape, None if request is None else request.shape):
        return "system"
    kept = None if request is None else request.kept
    if kept and left.sent and kept < left.sent:
        return "history"
    return "unknown"


def _launches(thread: _Thread) -> list[dict[str, Any]]:
    launches: list[dict[str, Any]] = []
    for launch in thread.launches:
        if launch.version is None:
            if launch.prompts or launch.kept:
                raise UnreadableError(
                    "a launch received a prompt and none of its lines names"
                    " Claude Code's version"
                )
            continue
        launches.append(
            {
                "started_at": launch.started_at,
                "ended_at": launch.ended_at,
                "components": [
                    {"component": CLAUDE_CODE, "version": launch.version},
                    *(
                        {"component": f"{_PLUGIN}{plugin}", "version": version}
                        for plugin, version in launch.plugins.items()
                    ),
                ],
                "prompts": launch.prompts,
            }
        )
    return launches


def _calls(thread: _Thread) -> list[dict[str, Any]]:
    return [
        {
            "message_id": message_id,
            "prompt": call.prompt,
            "predecessor": (chain := thread.chain(call)).call,
            "compaction": chain.compaction,
            "sent_at": call.sent_at,
            "completed_at": call.completed_at,
            "model": call.model,
            "requested_model": call.requested_model,
            "effort": call.effort,
            "stop_reason": None if call.ended in _ORDINARY else call.ended,
            "thinking_tokens": call.thinking_tokens,
            "attributed_skill": call.skill,
            "attributed_plugin": call.plugin,
            "miss_cause": _cause(call, chain),
            "tokens": call.tokens,
            "tool_calls": [
                {
                    "tool_use_id": tool_use_id,
                    "tool": asked.tool,
                    "mcp_server": _server(asked.tool),
                    "first_argument": asked.argument,
                    "requested_at": asked.requested_at,
                    "returned_at": asked.returned_at,
                    "failed": asked.failed,
                    "exit_code": asked.exit_code or None,
                    "interrupted": asked.interrupted,
                    "denial_kind": asked.denial_kind,
                    "result_characters": asked.result_characters,
                    "saved_characters": asked.saved_characters,
                    "commits": asked.commits,
                    "file_edits": asked.edits,
                }
                for tool_use_id, asked in call.tool_calls.items()
            ],
            "events": [
                {
                    "kind": event.kind,
                    "is_error": _ERRORS[event.kind],
                    "at": event.at,
                    "detail": event.detail,
                }
                for event in call.events
            ],
            "context_parts": call.parts,
        }
        for message_id, call in thread.calls.items()
    ]


def _called(line: Any) -> str | None:
    """The `message.id` of an assistant line, the Call the labeller reads it
    as; none for another line."""
    if not isinstance(line, dict) or line.get("type") != "assistant":
        return None
    message = line.get("message")
    named = message.get("id") if isinstance(message, dict) else None
    return named if isinstance(named, str) and named else None


def _lines(content: bytes) -> list[bytes]:
    """The file's lines, each without its newline; what follows the last
    newline is a line still being written."""
    return content.split(b"\n")[:-1]


def _unreadable(number: int, error: Exception) -> UnreadableError:
    return UnreadableError(
        f"line {number} is not a line the collector reads:"
        f" {type(error).__name__}: {error}"
    )


def _recorded(transcript: Transcript) -> dict[str, Any]:
    """What a sub-agent's record says of how it was started: nothing on a
    main thread, nor where the record is missing.

    Raises:
        UnreadableError: The record is no JSON object.
    """
    path = record_of(transcript)
    if path is None:
        return {}
    try:
        recorded = json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}
    except ValueError as error:
        raise UnreadableError(f"its record is no JSON: {error}") from error
    if not isinstance(recorded, dict):
        raise UnreadableError("its record is no JSON object")
    return recorded


def _spawning(content: bytes, spawned_by: str) -> tuple[str, datetime | None] | None:
    """The message whose line among the file's holds the call of that id,
    and that line's time: the first such line's; none where no line holds
    it."""
    named = spawned_by.encode()
    for number, raw in enumerate(_lines(content), start=1):
        if named not in raw:
            continue
        try:
            line = json.loads(raw)
            if line["type"] == "assistant" and any(
                block["type"] == "tool_use" and block["id"] == spawned_by
                for block in line["message"]["content"]
            ):
                return line["message"]["id"], written_at(line)
        except _MALFORMED as error:
            raise _unreadable(number, error) from error
    return None


def read(
    transcript: Transcript, settings: Settings, carry: Carry | None = None
) -> Read:
    """The transcript's publication as its file stands, and the carry the
    reading leaves: whole, or with `carry`, what an earlier reading of the
    file left, appended, read from the carry's boundary on.

    Raises:
        UnreadableError: The file is no transcript the collector reads; the
            message says why.
        NotContinuedError: The file does not continue what `carry` was built
            on, or a line read reaches behind its boundary; the message says
            which.
    """
    before = Standing() if carry is None else carry.stands
    with transcript.path.open("rb") as file:
        status = os.fstat(file.fileno())
        if carry is not None and status.st_size <= carry.file_size:
            raise NotContinuedError("its file is no larger than the one last read")
        file.seek(before.byte)
        content = file.read(status.st_size - before.byte)
    if (
        carry is not None
        and digest(content[: carry.file_size - before.byte]) != carry.end
    ):
        raise NotContinuedError("its file has other bytes before its old end")
    recorded = _recorded(transcript)
    spawned_by = recorded.get("toolUseId")
    forked = (
        spawned_by
        if recorded.get("agentType") == _FORK and isinstance(spawned_by, str)
        else None
    )
    fork = before.fork
    if carry is not None and (None if fork is None else fork.spawned_by) != forked:
        raise NotContinuedError(
            "its record names another fork's call than the one it was read with"
        )
    if forked is not None and (fork is None or fork.message is None):
        spawning = _spawning(content, forked)
        if spawning is not None and before.byte:
            raise NotContinuedError(
                "a fork's line from its boundary on holds the call that started it"
            )
        fork = Fork(forked, *(spawning or (None, None)))
    thread = _Thread(
        transcript.agent_id is None, transcript.projects, settings, before, fork
    )
    byte = before.byte
    called: dict[str, None] = {}
    for number, raw in enumerate(_lines(content), start=1):
        try:
            line = json.loads(raw)
            if not isinstance(line, dict):
                raise TypeError("the line is no object")
            thread.take(line, byte)
        except _MALFORMED as error:
            raise _unreadable(number, error) from error
        named = _called(line)
        if named is not None:
            called.setdefault(named, None)
        byte += len(raw) + 1
    try:
        named = _called(json.loads(content[byte - before.byte :]))
    except ValueError:
        named = None
    if named is not None:
        called.setdefault(named, None)
    if thread.directory is None:
        raise UnreadableError("no line names a working directory")
    facts: dict[str, Any] = {
        "session_id": transcript.session_id,
        "agent_id": transcript.agent_id,
        "file_size": status.st_size,
        "file_modified_at": modified_at(status),
        "collector": {"version": VERSION},
        "working_directory": thread.directory,
        "repository": _repository(thread.directory, settings),
        "environment": thread.environment,
        "agent_type": recorded.get("agentType"),
        "description": recorded.get("description"),
        "spawned_by": spawned_by,
        "launches": _launches(thread),
        "compactions": thread.compactions,
        "calls": _calls(thread),
    }
    if carry is not None:
        facts["appended"] = {
            "builds_on": {
                "file_size": carry.file_size,
                "file_modified_at": carry.file_modified_at,
                "collector": carry.collector,
            },
            "boundary": {
                "call": before.calls + 1,
                "launch": before.launches + 1,
                "prompt": before.prompts + (0 if thread.reopened else 1),
                "compaction": before.compactions + 1,
            },
        }
    try:
        publication = PublicationSchema.model_validate(facts)
    except ValidationError as error:
        raise UnreadableError(f"its facts are no publication: {error}") from error
    unhashed = {made for made, _ in thread.unhashed}
    stands = _resolved(thread.stands, unhashed, thread.hashed)
    return Read(
        publication,
        Carry(
            file_size=publication.file_size,
            file_modified_at=publication.file_modified_at,
            collector=VERSION,
            stands=stands,
            end=digest(content[stands.byte - before.byte :]),
        ),
        tuple(called),
        {
            message_id: _resolved(standing, unhashed, thread.hashed)
            for message_id, standing in thread.stood.items()
        },
        content,
        before.byte,
        None if carry is None else carry.checkpoint,
    )
