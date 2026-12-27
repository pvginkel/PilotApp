"""One thread of a conversation as the builder reads its steps (F122.2):
its Calls and Compactions, each named and placed as a collector names
and places them, what is injected before a Call's request and a
compaction's summary, and its file's lines as they are written."""

import posixpath
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

from pilot_scenario.script import Call, Carried, Compaction, Session, ToolUse
from pilot_scenario.transcript import Lines
from pilot_scenario.transcript_tool_calls import Spawned, request, text

if TYPE_CHECKING:
    from pilot_scenario.builder import Builder

_TASK = text(220)
"""The task an Agent call gives the sub-agent it starts."""

_ERROR = "api_error"
"""The Event Kind of an occurrence that is an error: an interruption is
none."""

type Step = Call | Compaction


@dataclass(frozen=True)
class _Spawning:
    """The tool call that started a sub-agent: as it is published, the
    moment it was requested at, Claude Code's version and the plugins' its
    process ran, and the thread it is of, by its sub-agent's id, none for
    the main thread, at its depth, the main thread's 0."""

    tool_call: dict[str, Any]
    at: int
    version: str
    plugins: dict[str, str]
    agent: str | None
    depth: int


def _given(**facts: Any) -> dict[str, Any]:
    """The facts that are given: a call leaves out what its file does not
    have."""
    return {name: fact for name, fact in facts.items() if fact not in (None, [])}


_SHAPED = ("system_prompt", "tool_schemas")
"""The Context Part Kinds a request's shape holds."""

_SUMMARY = "compact_summary"
"""The Context Part Kind of a compaction's summary."""


def _summary(later: Sequence[Step], made: int) -> int:
    """The characters of the summary of a compaction, the `made`th since
    the last Call from 0, `later` the steps after it in its Launch: the
    `made`th summary the next Call carries."""
    call = next((step for step in later if isinstance(step, Call)), None)
    summaries = (
        []
        if call is None
        else [part.characters for part in call.carried if part.kind == _SUMMARY]
    )
    if len(summaries) <= made:
        raise ValueError(
            "A compaction's summary is a part of the next Call of its Launch: it"
            " carries a `compact_summary`"
        )
    return summaries[made]


def _injected(call: Call, first: bool) -> list[Carried]:
    """The parts of `call` whose lines are written just before its request:
    all but those of its request's shape, a compaction's summary and, on a
    Launch's first Call, its instruction files. The Call lists its parts as
    their lines are written: on a Launch's first Call the system prompt, the
    tools and the instruction files first, then a compaction's summary, then
    what else was injected."""
    ranks = (
        {"system_prompt": 0, "tool_schemas": 1, "instruction_file": 2, _SUMMARY: 3}
        if first
        else {"system_prompt": 0, "tool_schemas": 0, _SUMMARY: 1}
    )
    order = [ranks.get(part.kind, len(ranks)) for part in call.carried]
    if order != sorted(order):
        raise ValueError(
            "A Call's parts are listed as its lines are written: a Launch's first"
            " Call's system prompt, tools and instruction files first, then a"
            " compaction's summary, then what else was injected"
        )
    held = (*_SHAPED, _SUMMARY, *(("instruction_file",) if first else ()))
    return [part for part in call.carried if part.kind not in held]


@dataclass
class _Ids:
    """How many messages and tool calls a conversation's threads have
    named, counted through all of them, as Claude's own ids never repeat
    across a conversation's threads."""

    messages: int = 0
    tool_calls: int = 0


class _Thread:
    """One thread's Calls and Compactions as its steps are read, in the
    file's order, each named and placed as a collector names and places
    them, and its file's lines as they are written; its ids counted on with
    `ids`, the conversation's. `agents` are the session's sub-agents as a
    tool call names the one it started, by name; `agent` is the thread's own
    sub-agent's id, none for the main thread, at its `depth`. Its `session`'s
    directory is its checkout's own, where a checkout holds it."""

    def __init__(
        self,
        builder: "Builder",
        session: Session,
        ids: _Ids,
        lines: Lines,
        agents: Mapping[str, Spawned],
        agent: str | None = None,
        depth: int = 0,
    ) -> None:
        self.calls: list[dict[str, Any]] = []
        self.compactions: list[dict[str, Any]] = []
        self.spawned: dict[str, _Spawning] = {}
        """The tool call that started each sub-agent, by the sub-agent's
        name."""
        self.lines = lines
        self._builder = builder
        self._session = session
        self.ids = ids
        self._agents = agents
        self._agent = agent
        self._depth = depth
        self._named: dict[str, str] = {}
        self._leaves: dict[str, str | None] = {}
        """The chain's last line once each named Call was written, with its
        tools' results."""
        self._crossed: int | None = None
        self._summaries = 0
        """The compactions since the last Call, whose summaries the next
        carries."""
        self._skills: dict[str, str] = {}
        """The latest `Skill` call that asked for each skill: its id, by the
        skill."""
        self.opening: list[int] | None = None
        """The characters of each Prompt received since the Launch began,
        or of a sub-agent's task, none once its first Call carried them."""

    def back(self, step: Step) -> None:
        """Where the step is a rewind, the chain goes on from the Call it
        went back to."""
        if isinstance(step, Call) and step.back_to is not None:
            self.lines.leaf = self._leaves[step.back_to]

    def read(self, step: Step, prompt: int | None, later: Sequence[Step]) -> None:
        """Take the thread's next step, under the Prompt at that place,
        `later` the steps after it in its Launch."""
        at = self._builder.time
        if isinstance(step, Compaction):
            self.compactions.append(
                _given(
                    at=at(step.at),
                    trigger=step.trigger,
                    tokens_before=step.before,
                    tokens_after=step.after,
                    duration_ms=step.took_ms,
                )
            )
            self._crossed = len(self.compactions)
            summary = _summary(later, self._summaries)
            self._summaries += 1
            self.lines.compacted(step, self._builder.when(step.at), summary)
            return
        if sum(part.kind == _SUMMARY for part in step.carried) != self._summaries:
            raise ValueError(
                "A Call carries the summary of each compaction since the Call"
                " before it, and no other"
            )
        self._summaries = 0
        injected = [
            (
                part,
                self._skills.get(part.name or "")
                if part.kind == "skill_body"
                else None,
            )
            for part in _injected(step, self.opening is not None)
        ]
        self.ids.messages += 1
        message_id = f"msg_{self.ids.messages:04}"
        if step.back_to is not None:
            predecessor: str | None = self._named[step.back_to]
        else:
            predecessor = self.calls[-1]["message_id"] if self.calls else None
        if step.name is not None:
            self._named[step.name] = message_id
        tool_calls = [self._tool_call(step, use) for use in step.tools]
        retried = [
            _given(
                kind="api_retry",
                is_error=True,
                at=at(retry.failed),
                detail=None if retry.status is None else str(retry.status),
            )
            for retry in step.retried
        ]
        if retried and self.calls:
            self.calls[-1].setdefault("events", []).extend(retried)
            retried = []
        self.calls.append(
            _given(
                message_id=message_id,
                prompt=prompt,
                predecessor=predecessor,
                compaction=self._crossed,
                sent_at=None if step.sent is None else at(step.sent),
                completed_at=at(step.at),
                model=step.model,
                requested_model=step.requested,
                effort=step.effort,
                stop_reason=step.stop,
                thinking_tokens=step.thinking,
                attributed_skill=step.skill,
                attributed_plugin=step.plugin,
                miss_cause=step.miss,
                tokens={
                    kind: tokens
                    for kind, tokens in asdict(step.tokens).items()
                    if tokens
                },
                tool_calls=tool_calls,
                events=retried
                + [
                    _given(
                        kind=occurrence.kind,
                        is_error=occurrence.kind == _ERROR,
                        at=at(occurrence.at),
                        detail=occurrence.detail,
                    )
                    for occurrence in step.occurred
                ],
                context_parts=[
                    _given(kind=part.kind, name=part.name, characters=part.characters)
                    for part in step.carried
                ]
                + [
                    {"kind": "prompt", "characters": characters}
                    for characters in self.opening or []
                ],
            )
        )
        self.opening = None
        self._crossed = None
        self._write(
            step, message_id, [call["tool_use_id"] for call in tool_calls], injected
        )
        if step.name is not None:
            self._leaves[step.name] = self.lines.leaf
        for occurrence in step.occurred:
            self.lines.occurred(occurrence, self._builder.when(occurrence.at))

    def _tool_call(self, call: Call, use: ToolUse) -> dict[str, Any]:
        at = self._builder.time
        self.ids.tool_calls += 1
        tool_call = _given(
            tool_use_id=f"toolu_{self.ids.tool_calls:04}",
            tool=use.tool,
            mcp_server=use.server,
            first_argument=use.argument,
            requested_at=at(call.at),
            returned_at=None if use.took is None else at(call.at + use.took),
            failed=use.failed,
            exit_code=use.exit_code,
            interrupted=use.interrupted,
            denial_kind=use.denied,
            result_characters=use.characters,
            saved_characters=use.saved,
            **self._changed(use),
        )
        if use.spawns is not None:
            self.spawned[use.spawns] = _Spawning(
                tool_call,
                call.at,
                self.lines.version,
                dict(self.lines.plugins),
                self._agent,
                self._depth,
            )
        if use.tool == "Skill" and use.argument is not None:
            self._skills[use.argument] = tool_call["tool_use_id"]
        return tool_call

    def _changed(self, use: ToolUse) -> dict[str, Any]:
        """What a call changed of its session's Repository, as a collector
        publishes it: a successful Bash call's commits, and a successful
        Edit's or Write's lines of the file its argument names from the
        session's directory; none where no checkout holds that directory."""
        repository = self._session.repository
        if repository is None or use.took is None or use.failed:
            return {}
        commits = [
            {"repository": repository, "subject": made.subject, "sha": made.sha}
            for made in use.commits
        ]
        if use.tool not in ("Edit", "Write") or use.argument is None:
            return _given(commits=commits)
        directory = self._session.directory
        path = posixpath.relpath(posixpath.join(directory, use.argument), directory)
        edited = {
            "repository": repository,
            "path": path,
            "lines_added": use.added,
            "lines_removed": use.removed,
        }
        return {"file_edits": [edited]}

    def _write(
        self,
        call: Call,
        message_id: str,
        tool_use_ids: list[str],
        injected: list[tuple[Carried, str | None]],
    ) -> None:
        """The Call's lines: what was `injected` before its request, each
        part with the id of the `Skill` call a skill's body expands, written
        as its first request was sent; each attempt at its request that
        failed, its response's, then each result that arrived, in the order
        the tools were requested."""
        when = self._builder.when
        sent = call.retried[0].sent if call.retried else call.sent
        for part, skill in injected:
            self.lines.injected(part, when(call.at if sent is None else sent), skill)
        for attempt, retry in enumerate(call.retried, start=1):
            self.lines.retried(
                call, retry, attempt, when(retry.sent), when(retry.failed)
            )
        asked = []
        for use, tool_use_id in zip(call.tools, tool_use_ids, strict=True):
            spawned = None if use.spawns is None else self._agents[use.spawns]
            task = _TASK if use.tool == "Agent" else None
            asked.append((use, tool_use_id, spawned, task))
        requests = self.lines.called(
            call,
            message_id,
            [request(*one) for one in asked],
            when(call.at),
            None if call.sent is None else when(call.sent),
        )
        for (use, tool_use_id, spawned, task), line in zip(
            asked, requests, strict=True
        ):
            if use.took is not None:
                self.lines.returned(
                    use, tool_use_id, line, when(call.at + use.took), spawned, task
                )
