"""What the reader knows a transcript's line by (F152.3): Claude Code's
words, types and subtypes; the records a thread's Launches, Calls, Tool
Calls and chain are taken into; and the reads of a line's parts: its time,
a prompt's source, a tool's argument, its denial and its saved output, the
Context Parts shown, and the checkout that holds a path."""

import json
import posixpath
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from pilot_collection.publication import CallTokenKind

from pilot_collector import changes
from pilot_collector.carry import (
    Left,
    Occurred,
    Opening,
    Part,
    Prompted,
    Ran,
    Requested,
    Shape,
    digest,
)
from pilot_collector.home import saved_output
from pilot_collector.settings import Settings

_COST = "cost-state"
"""The type of the line a process writes as it exits."""

_PLUGIN_FOLDER = re.compile(
    r"/plugins/cache/[^/\s]+/(?P<plugin>[^/\s]+)/(?P<version>[^/\s]+)/"
)
"""Where a plugin's files lie at a version: under its marketplace's folder
of the home's cache, a folder per version."""

_COMPACTED = "compact_boundary"
"""The subtype of the `system` line a compaction's boundary is."""

_REQUEST = "api-request"
"""The type of the line a request to the model is."""

_SHAPE = "api-request-shape"
"""The type of the line that records the system prompt and the tools a
request sent, by the `shapeHash` the request names: Claude Code writes it
once in a file, before the first request that names it."""

_SNAPSHOT = "prompt_snapshot"
"""The type of the attachment that records the system prompt and the tools
a process started with, never shown to the model."""

_SPLIT = "__SYSTEM_PROMPT_DYNAMIC_BOUNDARY__"
"""The marker a snapshot's system prompt holds where Claude Code splits it,
which no request sends."""

_NESTED = "nested_memory"
"""The type of the attachment that loads an instruction file once a Launch
is under way."""

_INVOKED = "invoked_skills"
"""The type of the attachment that shows again the bodies of the skills
invoked before a compaction."""

_SKILL = "Skill"
"""The tool that loads a skill: Claude Code expands the skill its input
names into the skill's body, a line of its own."""

_SKILL_BODY = "Base directory for this skill:"
"""What a skill's body opens with where its skill has a folder: a typed
command's names no call."""

_FELL_BACK = "model_refusal_fallback"
"""The subtype of the `system` line that records a fallback: the model the
request asked for, and the one that answered it."""

_FALLBACK = "fallback"
"""The type of the block of a response that records the fallback it was
answered by."""

_API_ERROR = "api_error"
"""The subtype of the `system` line that records an API error Claude Code
sends the request again after."""

_INTERRUPTION = "[Request interrupted by user]"
"""The text of the block a `user` line records the person's interruption of
a response with."""

_HOOKED = "stop_hook_summary"
"""The subtype of the `system` line that sums up the Stop hooks run at the
end of a Prompt's run."""

_HOOK_ERROR = "hook_non_blocking_error"
"""The type of the attachment that records an error a hook command
reported."""

_STOP = "Stop"
"""The event a Stop hook runs at."""

_DENIALS = {"permission-rule": "rule", "user-rejected": "person"}
"""The Denial Kind of a tool call by the `toolDenialKind` its result's line
names, where the collector has a word of its own for it."""

_HOOK = "hook"
"""The Denial Kind of a tool call a hook blocked."""

_STOPPED = "interrupted"
"""The `toolDenialKind` of a tool call the person interrupted."""

SYNTHETIC = "<synthetic>"
"""The model of an `assistant` line Claude Code wrote itself: no response."""

_MANAGED = "Managed"
"""The type of the managed instruction file among those a process loaded."""

_SCRATCH = "scratch"
"""The folder of a checkout root that holds clones that are no repository of
the environment's."""

_WORKTREES = (".claude", "worktrees")
"""Where a checkout holds the worktrees Claude Code makes of it, a folder
each."""

_BASH = "Bash"
"""The tool whose result says how its command exited."""

_CHANGING = frozenset({changes.EDIT, changes.WRITE, _BASH})
"""The tools whose successful call can change a Repository."""

_AGENT = "Agent"
"""The tool that starts a sub-agent: what it was given is its task's
description, which the model writes among its input in any order."""

_EXIT = re.compile(r"Exit code (-?\d+)(?:\n|\Z)")
"""How a failed command's result opens."""

_INTERRUPTED = re.compile(
    r"(?:Exit code -?\d+\n)?"
    r"(?:\[Request interrupted by user for tool use\]|Interrupted by user)"
    r"(?:\n|\Z)"
)
"""How the error opens that stands for the result of a tool call the person
interrupted, past a command's exit code."""

_SAVED = re.compile(
    r"<persisted-output>\nOutput too large \([^)\n]*\)\."
    r" Full output saved to: (?P<path>.+)\n"
)
"""How a result opens whose output was saved to disk: the size it gives is
rounded, in bytes."""

_SAVED_STATED = re.compile(
    r"Error: result \((?P<characters>[\d,]+) characters"
    r"(?: across [\d,]+ lines?)?\) exceeds maximum allowed tokens\."
    r" Output has been saved to (?P<path>.+)\.\n"
)
"""How a result opens whose output was saved to disk for its tokens, with
the output's characters."""

_NEWER = {
    "human": "typed",
    "task_notification": "system",
    "task-notification": "system",
}
"""An older field's word for a prompt's source, by the word `promptSource`
has for the same."""

_MID_RUN = "queued_command"
"""The type of the attachment a message Claude takes in the middle of a run
is written as."""

_TAKEN = {"task-notification": "system", "prompt": "queued"}
"""The source of a message taken in the middle of a run, by its
`commandMode`: the word Claude Code has for the same taken at a turn's
start."""

_INTERACTIVE = "cli"
"""The entry point of a session a person types in."""

_HEADLESS = "sdk"
"""What the entry point of a headless session opens with: `sdk-cli`, Claude
Code run with `--print`, and an SDK's."""

_BEFORE = -1
"""The place of a Call before a reading's first line: every Call the
reading takes began later."""

_CACHED = ("cache_write_5m", "cache_write_1h", "cache_read")
"""The Token Kinds of what a Call wrote to the cache and read from it."""

_USAGE: dict[CallTokenKind, tuple[str, ...]] = {
    "input": ("input_tokens",),
    "cache_write_5m": ("cache_creation", "ephemeral_5m_input_tokens"),
    "cache_write_1h": ("cache_creation", "ephemeral_1h_input_tokens"),
    "cache_read": ("cache_read_input_tokens",),
    "output": ("output_tokens",),
}
"""Where a response's `usage` counts each Token Kind."""


@dataclass
class _Launch:
    started_at: datetime
    ended_at: datetime
    """The time of its last line taken that carries one."""
    version: str | None = None
    prompts: list[dict[str, Any]] = field(default_factory=list)
    kept: int = 0
    """The Prompts it received before the reading's first line."""
    unnamed: tuple[datetime, datetime] | None = None
    """Where its lines with a time since its last that named a version
    began: its end before them and the first one's time; none where its
    last such line names one, or none of its lines does."""
    plugins: dict[str, str] = field(default_factory=dict)
    """The version of each plugin its process loaded, by the plugin's
    name, in the order its lines first named them."""


@dataclass
class _ToolCall:
    tool: str
    argument: str | None
    requested_at: datetime
    returned_at: datetime | None = None
    failed: bool = False
    exit_code: int | None = None
    interrupted: bool = False
    result_characters: int | None = None
    saved_characters: int | None = None
    denial_kind: str | None = None
    skill: str | None = None
    """The skill a `Skill` call asked for."""
    directory: str | None = None
    """The working directory its line names."""
    given: dict[str, Any] | None = None
    """Its input, where it can change a Repository: an Edit's, a Write's, a
    Bash command's."""
    commits: list[dict[str, Any]] = field(default_factory=list)
    edits: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class _Stop:
    """A line the chain up from another line passes: a line of a Call, a
    compaction's boundary, or one named before it was taken, which leads
    nowhere until it is."""

    call: str | None = None
    """The Call the line is of."""
    place: int = _BEFORE
    """That Call's place among the transcript's, from 0."""
    compaction: int | None = None
    """The boundary's place among the transcript's Compactions."""
    above: "_Stop | None" = None
    """The nearest such line up the chain from this one; none where the
    chain ends."""


@dataclass
class _Call:
    place: int
    """Its place among the transcript's Calls, from 0."""
    prompt: int | None
    request: Requested | None
    """The request line its first line names."""
    version: str | None
    """Claude Code's version its first line names."""
    chain: _Stop | None
    """The nearest stop up the chain from the line its first line
    follows."""
    completed_at: datetime
    model: str
    tokens: dict[str, int]
    thinking_tokens: int | None = None
    ended: str | None = None
    """How its last line says the response ended."""
    requested: str | None = None
    """The model its lines say the request asked for."""
    fell_back: str | None = None
    """The model asked for that a fallback left."""
    effort: str | None = None
    skill: str | None = None
    plugin: str | None = None
    tool_calls: dict[str, _ToolCall] = field(default_factory=dict)
    """The tool calls it requested, by Claude's id of the request."""
    events: list[Occurred] = field(default_factory=list)
    """The Events it marks, in the file's order."""
    parts: list[dict[str, Any]] = field(default_factory=list)
    """Its Context Parts."""

    @property
    def requested_model(self) -> str | None:
        """The model asked for, none where it is the one that answered."""
        asked = self.fell_back or self.requested
        return None if asked == self.model else asked

    @property
    def sent_at(self) -> datetime | None:
        return None if self.request is None else self.request.at

    @property
    def left(self) -> Left:
        """What it left the next Call on its chain, as its lines so far
        stand."""
        request = self.request
        return Left(
            place=self.place,
            completed_at=self.completed_at,
            model=self.model,
            effort=self.effort,
            version=self.version,
            cached=sum(self.tokens.get(kind, 0) for kind in _CACHED),
            hour=bool(self.tokens.get("cache_write_1h")),
            shape=None if request is None else request.shape,
            sent=None if request is None else request.sent,
        )


def written_at(line: dict[str, Any]) -> datetime | None:
    """A line's time, none on a line that carries none."""
    stamp = line.get("timestamp")
    return None if stamp is None else datetime.fromisoformat(stamp)


def is_a_tools_result(content: Any) -> bool:
    return isinstance(content, list) and any(
        block["type"] == "tool_result" for block in content
    )


def text_of(content: Any) -> str:
    """The words of a prompt or a result: a string, or the text blocks of a
    list."""
    if isinstance(content, str):
        return content
    return "".join(block["text"] for block in content if block["type"] == "text")


def _interrupts(content: Any) -> bool:
    """Whether a `user` line's content records the person's interruption of
    a response."""
    return isinstance(content, list) and any(
        block["type"] == "text" and block["text"] == _INTERRUPTION for block in content
    )


def _status(status: Any) -> str | None:
    """An API error's status as an Event's detail, none where its line gives
    none."""
    return None if status is None else str(status)


def _denial(tool: str, said: str, denied: str | None) -> str | None:
    """The Denial Kind of a call of `tool` whose result is an error saying
    `said`, its line naming `denied` as its `toolDenialKind`: a hook's where
    the result opens in Claude Code's words for a hook's block of the tool,
    whatever its line names; else the kind its line names, in Claude Code's
    own word where the collector has none; none where the line names no kind
    of denial, or the person's interruption."""
    if said.startswith(f"PreToolUse:{tool} hook error:"):
        return _HOOK
    if denied is None or denied == _STOPPED:
        return None
    return _DENIALS.get(denied, denied)


def _prompt(prompt: Prompted) -> dict[str, Any]:
    """A Prompt a carry holds, as a reading takes one."""
    return {
        "received_at": prompt.received_at,
        "source": prompt.source,
        "characters": prompt.characters,
        "hook_runs": [asdict(run) for run in prompt.runs],
    }


def _prompted(prompt: dict[str, Any]) -> Prompted:
    """A Prompt a reading took, as a carry holds one."""
    return Prompted(
        prompt["received_at"],
        prompt["source"],
        prompt["characters"],
        tuple(Ran(**run) for run in prompt["hook_runs"]),
    )


def _plugins(said: str) -> list[tuple[str, str]]:
    """Each plugin and version the text names a folder of under the cache,
    in its order."""
    return [
        (named["plugin"], named["version"]) for named in _PLUGIN_FOLDER.finditer(said)
    ]


def _based(body: str) -> list[tuple[str, str]]:
    """The plugin and version a skill's body names as its base directory,
    where its skill lies under a plugin's cache: none for a body that opens
    otherwise."""
    if not body.startswith(_SKILL_BODY):
        return []
    return _plugins(body.removeprefix(_SKILL_BODY).split("\n", 1)[0] + "/")[:1]


def _schemas(tools: list[Any]) -> int | None:
    """The characters of the tools' schemas as JSON, none where there are
    none."""
    if not tools:
        return None
    return len(json.dumps(tools, ensure_ascii=False, separators=(",", ":")))


def _shape(shape: dict[str, Any]) -> Shape:
    """What a request shape's line records the request sent."""
    return Shape(len(text_of(shape["system"])) or None, _schemas(shape["tools"]))


def _snapshot(attachment: dict[str, Any]) -> Shape:
    """What a snapshot records of the system prompt and the tools a process
    started with: a newer version's records no tools."""
    system = sum(len(part) for part in attachment["systemPrompt"] if part != _SPLIT)
    return Shape(system or None, _schemas(attachment.get("tools") or []))


def _opened(
    opening: Opening, request: Requested | None, injected: tuple[Part, ...]
) -> list[dict[str, Any]]:
    """The Context Parts of a Launch's first Call, the lines before it
    recording `opening` and injecting `injected`, its first line naming
    `request`: the system prompt and the tools its request's shape sent,
    else those a snapshot records."""
    shown = None if request is None else request.sends
    if shown is None:
        shown = opening.snapshot
    parts: list[dict[str, Any]] = []
    if shown is not None and shown.system is not None:
        parts.append({"kind": "system_prompt", "characters": shown.system})
    if shown is not None and shown.tools is not None:
        parts.append({"kind": "tool_schemas", "characters": shown.tools})
    parts += [
        {"kind": "instruction_file", "name": path, "characters": characters}
        for path, characters in opening.files
    ]
    parts += [asdict(part) for part in injected]
    parts += [
        {"kind": "prompt", "characters": characters} for characters in opening.prompts
    ]
    return parts


def _shown(attachment: dict[str, Any], rendered: list[Any]) -> tuple[Part, ...]:
    """The Context Parts of an attachment shown to the model as `rendered`,
    but for a Launch's instruction files and a main thread's message."""
    kind = attachment["type"]
    if kind == _NESTED:
        loaded = attachment["content"]
        return (Part("instruction_file", len(loaded["content"]), attachment["path"]),)
    if kind == _INVOKED:
        return tuple(
            Part("skill_body", len(skill["content"]), skill["name"])
            for skill in attachment["skills"]
        )
    characters = sum(len(shown["content"]) for shown in rendered)
    return (Part("reminder", characters, kind),)


def _expands(line: dict[str, Any], content: Any) -> bool:
    """Whether an `isMeta` user line is a skill's body: it names the call
    it expanded, or opens as one that names none."""
    return line.get("sourceToolUseID") is not None or text_of(content).startswith(
        _SKILL_BODY
    )


def _skill(tool: str, given: dict[str, Any]) -> str | None:
    """The skill a `Skill` call asked for; none for another tool."""
    asked = given.get("skill") if tool == _SKILL else None
    return asked if isinstance(asked, str) else None


def _words(text: str) -> bytes:
    """A digest of a prompt's text, a lone surrogate among its characters
    included."""
    return digest(text.encode("utf-8", "surrogatepass"))


def source_of(line: dict[str, Any]) -> str | None:
    """A `user` line's source in Claude Code's word, none where it names
    none and is no older prompt."""
    named: str | None = line.get("promptSource")
    if named is not None:
        return named
    if line.get("isMeta"):
        return None
    older: str | None = line.get("turnOrigin")
    if older is None:
        older = (line.get("origin") or {}).get("kind")
    if older is None:
        return _entered(line)
    return _NEWER.get(older, older)


def _entered(line: dict[str, Any]) -> str | None:
    """The source of an older prompt that names none, by its session's entry
    point: `sdk` in a headless session, `typed` in an interactive one. Before
    Claude Code 2.1.161 a prompt a person typed or a caller sent names no
    source, and its line alone among a `user` line's that name none carries
    the permission mode; none for any other line, and for an entry point
    that is neither."""
    entered = line.get("entrypoint")
    if line.get("permissionMode") is None or not isinstance(entered, str):
        return None
    if entered == _INTERACTIVE:
        return "typed"
    return "sdk" if entered.startswith(_HEADLESS) else None


def _taken_out(
    waiting: tuple[tuple[bytes, datetime], ...], words: bytes
) -> tuple[tuple[tuple[bytes, datetime], ...], datetime | None]:
    """`waiting` with the first prompt of those words taken out, and the
    time that one was queued; `waiting` itself and none where it holds
    none."""
    for place, (queued, at) in enumerate(waiting):
        if queued == words:
            return waiting[:place] + waiting[place + 1 :], at
    return waiting, None


def _argument(tool: str, given: dict[str, Any]) -> str | None:
    """A tool's argument, cut to its first line that is not blank: an Agent
    call's description, none where it has none, and any other tool's first
    of its input that is text."""
    said = (
        given.get("description")
        if tool == _AGENT
        else next((value for value in given.values() if isinstance(value, str)), None)
    )
    if not isinstance(said, str):
        return None
    return next((line for line in said.splitlines() if line.strip()), None)


def _saved(said: str, projects: Path) -> int | None:
    """The full size of the output a result says was saved to disk: the
    saved file's characters, its bytes read as UTF-8 and one that is none
    counted as a character; the characters the result states where the file
    is gone; none where the result says no such thing, or states none."""
    named = _SAVED.match(said) or _SAVED_STATED.match(said)
    if named is None:
        return None
    on_home = saved_output(projects, named["path"])
    if on_home is not None:
        try:
            return len(on_home.read_bytes().decode(errors="replace"))
        except FileNotFoundError:
            pass
    stated: str | None = named.groupdict().get("characters")
    return None if stated is None else int(stated.replace(",", ""))


def _checkout(
    path: PurePosixPath, settings: Settings
) -> tuple[str, tuple[str, ...]] | None:
    """The checkout that holds a path, by its name, and the path's parts
    within it; none for a path under no checkout."""
    for root in settings.COLLECTOR_CHECKOUT_ROOTS:
        if path.is_relative_to(root):
            under = path.relative_to(root).parts
            if under and under[0] != _SCRATCH:
                return under[0], under[1:]
            return None
    return None


def _repository(directory: str, settings: Settings) -> str | None:
    """The checkout that holds the working directory, by its name; none for
    a directory under no checkout."""
    held = _checkout(PurePosixPath(directory), settings)
    return None if held is None else held[0]


def _kept(
    directory: str | None, path: str, settings: Settings
) -> tuple[str, str] | None:
    """The checkout that holds the file a call names by `path`, from its
    working directory `directory`, by its name, and the file's path within
    it, a worktree's of the checkout as the checkout's own; none for a file
    under no checkout."""
    if not posixpath.isabs(path):
        if directory is None:
            return None
        path = posixpath.join(directory, path)
    held = _checkout(PurePosixPath(posixpath.normpath(path)), settings)
    if held is None:
        return None
    name, within = held
    if within[:2] == _WORKTREES:
        within = within[3:]
    return (name, "/".join(within)) if within else None


def _changed(was: str | None, now: str | None) -> bool:
    """Whether a fact two Calls name is another on the later one."""
    return bool(was) and bool(now) and was != now


def _named(line: dict[str, Any], key: str, held: str | None) -> str | None:
    """What the line names under `key`, `held` where it names nothing."""
    named: str | None = line.get(key)
    return held if named is None else named


def _tokens(usage: dict[str, Any]) -> dict[str, int]:
    """A response's tokens by Token Kind, a kind that counts none left
    out."""
    counted: dict[str, int] = {}
    for kind, where in _USAGE.items():
        tokens: Any = usage
        for key in where:
            tokens = tokens[key]
        if tokens:
            counted[kind] = tokens
    return counted
