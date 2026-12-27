"""One thread's facts as a reading takes its lines, in the file's order
(F152.3), from the line it stands before, its boundary's where it continues
a carry (F152.15); and the error a reading from the boundary on stops with
where the file does not continue the carry."""

from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from pilot_collector import changes
from pilot_collector.carry import (
    ROOT,
    Fork,
    Lead,
    Left,
    Occurred,
    Open,
    Opening,
    Part,
    Requested,
    Shape,
    Standing,
    Unhashed,
)
from pilot_collector.reader_lines import (
    _API_ERROR,
    _BASH,
    _CHANGING,
    _COMPACTED,
    _COST,
    _EXIT,
    _FALLBACK,
    _FELL_BACK,
    _HOOK_ERROR,
    _HOOKED,
    _INTERRUPTED,
    _INVOKED,
    _MANAGED,
    _MID_RUN,
    _REQUEST,
    _SHAPE,
    _SNAPSHOT,
    _STOP,
    _STOPPED,
    _TAKEN,
    SYNTHETIC,
    _argument,
    _based,
    _Call,
    _changed,
    _denial,
    _expands,
    _interrupts,
    _kept,
    _Launch,
    _named,
    _opened,
    _plugins,
    _prompt,
    _prompted,
    _repository,
    _saved,
    _shape,
    _shown,
    _skill,
    _snapshot,
    _status,
    _Stop,
    _taken_out,
    _tokens,
    _ToolCall,
    _words,
    is_a_tools_result,
    source_of,
    text_of,
    written_at,
)
from pilot_collector.settings import Settings


class NotContinuedError(Exception):
    """A transcript's file that does not continue what a carry was built on,
    or whose lines reach behind the carry's boundary, with the reason: it is
    read whole."""


class _Thread:
    """One thread's facts as its lines are taken, in the file's order, from
    the line a reading stands before."""

    def __init__(
        self,
        main: bool,
        projects: Path,
        settings: Settings,
        before: Standing,
        fork: Fork | None = None,
    ) -> None:
        self.directory = before.directory
        self.environment = before.environment
        self.launches: list[_Launch] = []
        """The Launches that wrote a line taken, the one open before the
        first among them."""
        self.calls: dict[str, _Call] = {}
        self.compactions: list[dict[str, Any]] = []
        """The Compactions whose boundary was taken."""
        self.stands = replace(before, fork=fork)
        """Where the reading stood before the last Call's first line."""
        self.stood: dict[str, Standing] = {}
        """Where it stood before each Call's first line, by its
        `message.id`."""
        self._fork = fork
        """On a fork's thread, the call that started it: which lines are
        its parent's copies."""
        self._main = main
        self._projects = projects
        self._settings = settings
        self._before = before
        self._exited = before.launch is None
        if before.launch is not None:
            opened = before.launch
            self.launches.append(
                _Launch(
                    opened.started_at,
                    opened.ended_at,
                    opened.version,
                    kept=opened.received,
                    unnamed=opened.unnamed,
                    plugins=dict(opened.plugins),
                )
            )
        self._published = before.launches
        """The Launches that exited and are published."""
        self._prompts = before.prompts
        self._queue = before.queue
        """The prompts waiting in the process's queue, in the order they
        arrived: a digest of each one's text and the time of its `enqueue`
        line."""
        self._removed = before.removed
        """The prompts a `remove` took out of the queue that no message
        taken in the middle of a run has claimed, in the order they were
        taken out, as the queue holds them."""
        self._requested: dict[str, _ToolCall] = {}
        """The tool calls requested, by Claude's id of the request."""
        self._link = before.link
        """The `uuid` of the last line taken that carries one."""
        self._requests = before.requests
        """The request lines taken since the last one a Call named, in the
        file's order."""
        self._latest: _Call | None = None
        """The Call whose first line was taken last."""
        self._early = list(before.events)
        """The Events taken where no Call is, which the transcript's first
        Call marks."""
        self._answering: dict[str, _Call] = {}
        """The Calls taken, by the API's id of the request each answered,
        `requestId`."""
        self._prompt = None if before.prompt is None else _prompt(before.prompt)
        """The latest Prompt taken, else the carry's: the one a Stop hook's
        summary lies on."""
        self._carried = self._prompt
        """The Prompt the carry holds, received before the boundary."""
        self.reopened = False
        """Whether the Prompt the carry holds is published again: a Stop
        hook's summary from the boundary on lies on it."""
        self._failing: dict[str, set[str]] = {}
        """The commands that reported an error at the Stop event, by the
        `toolUseID` of the run of the Stop hooks they are of."""
        self._shapes: dict[str, Shape] = {}
        """What each request shape's line taken records, by its
        `shapeHash`."""
        self.unhashed: list[tuple[Unhashed, dict[str, Any] | None]] = [
            (made, None) for made in before.unhashed
        ]
        """The commits made whose hash no line showed, in the order they
        were made, each with its publication, none for one made before the
        reading's first line."""
        self._shas = before.hashes
        """The Repository and the hash of each commit held, those made
        before the reading's first line among them."""
        self.hashed: list[tuple[Unhashed, str]] = []
        """Each commit made with no hash that a later line showed the hash
        of, with that hash."""
        self._agents: dict[str, list[tuple[str, str]]] = {}
        """The plugins and versions each request shape's system prompt
        names under the cache, by its `shapeHash`: a plugin's agent's, where
        the session was started as one."""
        self._opening = before.opening if before.byte or main else Opening()
        """What the lines taken record of the Context Parts of the open
        Launch's first Call, none once it began: on a sub-agent's thread, of
        its first Call."""
        self._injected = before.injected
        """The Context Parts the lines taken injected since the last Call's
        first line, or the open Launch's start, which the next Call
        carries."""
        self._leads: dict[str, _Stop | None] = {}
        """The nearest stop at or up the chain from each line taken, by its
        `uuid`, and from the line the reading stands after."""
        self._awaited: dict[str, _Stop] = {}
        """The lines named that no line taken is yet, in the order they were
        named: the stop each stands for."""
        if before.link is not None:
            led = before.leads
            above = None if led.call is None else _Stop(led.call)
            if led.compaction is not None:
                above = _Stop(compaction=led.compaction, above=above)
            self._leads[before.link] = above

    def take(self, line: dict[str, Any], byte: int) -> None:
        """Take the line that starts at `byte` of the file."""
        kind = line["type"]
        at = written_at(line)
        named = line.get("uuid")
        if named in self._before.awaited:
            raise NotContinuedError(
                "a line before its boundary follows one written from it on"
            )
        if self.directory is None and "cwd" in line:
            self.directory = line["cwd"]
        if self._copied(line, kind, at):
            if named is not None:
                self._leads[named] = None
                self._awaited.pop(named, None)
            return
        chain = self._above(
            line.get("parentUuid"),
            "a line follows one before its boundary that is not the last there",
        )
        answers = (
            kind == "assistant"
            and at is not None
            and line["message"]["model"] != SYNTHETIC
        )
        if answers and line["message"]["id"] not in self.calls:
            self.stands = self.stood[line["message"]["id"]] = self._standing(byte)
        stop = chain
        if answers:
            answered = line["message"]["id"]
            stop = _Stop(answered, self._placed(answered), above=chain)
        elif at is not None and kind == "system" and line.get("subtype") == _COMPACTED:
            stop = self._compacted(line, at)
        if named is not None:
            self._link = named
            self._leads[named] = stop
            awaited = self._awaited.pop(named, None)
            if awaited is not None:
                awaited.above = stop
        if kind == _COST:
            if not self._exited and self.launches[-1].version is not None:
                self._published += 1
            self._exited = True
            self._queue = ()
            self._removed = ()
        elif kind == _SHAPE:
            shape = line["shape"]
            self._shapes[line["shapeHash"]] = _shape(shape)
            self._agents[line["shapeHash"]] = _plugins(text_of(shape["system"]))
        if at is None:
            return
        if self._main:
            self._timed(line.get("version"), at)
        if kind == "assistant":
            if line.get("isApiErrorMessage"):
                self._occurred("api_error", at, _status(line.get("apiErrorStatus")))
            self._answered(line, at, chain)
        elif kind == _REQUEST:
            self._requests += (self._request(line, at),)
        elif kind == "system" and line.get("subtype") == _FELL_BACK:
            self._fell_back(line)
        elif kind == "system" and line.get("subtype") == _API_ERROR:
            self._occurred("api_retry", at, _status(line["error"].get("status")))
        elif kind == "user":
            self._user_line(line, at)
        elif kind == "attachment":
            self._attached(line, at)
        elif not self._main:
            return
        elif kind == "queue-operation":
            self._queued(line, at)
        elif kind == "system" and line.get("subtype") == _HOOKED:
            self._hooked(line)

    def _user_line(self, line: dict[str, Any], at: datetime) -> None:
        """A `user` line written `at`: a tool's result, the person's
        interruption, a compaction's summary, a skill's body, a Prompt on a
        main thread, else what a sub-agent's first Call carries."""
        content = line["message"]["content"]
        if is_a_tools_result(content):
            self._returned(
                content, line.get("toolUseResult"), line.get("toolDenialKind"), at
            )
        elif _interrupts(content):
            self._occurred("interrupt", at)
        elif line.get("isCompactSummary"):
            self._injected += (Part("compact_summary", len(text_of(content))),)
        elif line.get("isMeta") and _expands(line, content):
            said = text_of(content)
            self._expanded(line.get("sourceToolUseID"), len(said))
            self._loaded(_based(said))
        elif self._main:
            self._prompted(line, content, at)
        elif not line.get("isMeta"):
            self._carries(len(text_of(content)))

    def _copied(self, line: dict[str, Any], kind: str, at: datetime | None) -> bool:
        """Whether the line, of that kind and written `at`, is a copy of its
        parent's on a fork's thread: a line of the message that holds the
        call that started it, or one timed at or before that call's line."""
        fork = self._fork
        if fork is None or fork.message is None:
            return False
        if kind == "assistant" and line["message"]["id"] == fork.message:
            return True
        return at is not None and fork.at is not None and at <= fork.at

    def _timed(self, version: str | None, at: datetime) -> None:
        """A main thread's line written `at`, naming that version of Claude
        Code where it names one: of the Launch open, else the first of one
        it starts. A line that names another version than the open Launch's
        starts one, which opens with the lines since the last that named the
        earlier version, where there are any."""
        launch = None if self._exited else self.launches[-1]
        started = at
        if launch is not None and _changed(launch.version, version):
            if launch.unnamed is not None:
                launch.ended_at, started = launch.unnamed
            self._published += 1
            launch = None
        if launch is None:
            launch = _Launch(started, started)
            self.launches.append(launch)
            self._exited = False
            self._opening = Opening()
            self._injected = ()
        if version is not None:
            launch.unnamed = None
            launch.version = launch.version or version
        elif launch.version is not None and launch.unnamed is None:
            launch.unnamed = (launch.ended_at, at)
        launch.ended_at = at

    def _loaded(self, plugins: list[tuple[str, str]]) -> None:
        """The plugins the open Launch's process loaded, at those versions:
        each its Launch's at the first version named."""
        if self._main:
            named = self.launches[-1].plugins
            for plugin, version in plugins:
                named.setdefault(plugin, version)

    def _standing(self, byte: int) -> Standing:
        """Where the reading stands before the line that starts at `byte`,
        none of it taken."""
        opened = None if self._exited else self.launches[-1]
        received = 0 if opened is None else opened.kept + len(opened.prompts)
        calls = self._before.calls + len(self.calls)
        return Standing(
            byte=byte,
            calls=calls,
            launches=self._published,
            prompts=self._prompts,
            compactions=self._before.compactions + len(self.compactions),
            link=self._link,
            leads=ROOT
            if self._link is None
            else self._reached(self._leads[self._link], calls),
            awaited=(self._before.awaited if self._before.byte else ())
            + tuple(self._awaited),
            requests=self._requests,
            events=tuple(self._early),
            directory=self.directory,
            environment=self.environment,
            launch=None
            if opened is None
            else Open(
                opened.started_at,
                opened.version,
                received,
                opened.ended_at,
                opened.unnamed,
                tuple(opened.plugins.items()),
            ),
            prompt=None
            if not received or self._prompt is None
            else _prompted(self._prompt),
            opening=self._opening,
            injected=self._injected,
            queue=self._queue,
            removed=self._removed,
            fork=self._fork,
            unhashed=tuple(made for made, _ in self.unhashed),
            hashes=self._shas,
        )

    def _placed(self, message_id: str) -> int:
        """The place among the transcript's Calls of the one of that id,
        from 0: the next where no line of it was taken."""
        began = self.calls.get(message_id)
        return self._before.calls + len(self.calls) if began is None else began.place

    def _above(self, follows: str | None, behind: str) -> _Stop | None:
        """The nearest stop at or up the chain from the line `follows`
        names: none from no line, and from a line not taken the stop that
        stands for it until it is. A reading from a boundary on stops at
        such a line, which lies `behind` it or is written later."""
        if follows is None:
            return None
        if follows in self._leads:
            return self._leads[follows]
        if self._before.byte:
            raise NotContinuedError(behind)
        return self._awaited.setdefault(follows, _Stop())

    def _reached(self, stop: _Stop | None, place: int) -> Lead:
        """Where the chain leads from `stop` up, for a Call at `place`
        among the transcript's, as the lines taken stand: the nearest Call
        that began before it, and the nearest compaction crossed on the way
        there, or to where the chain ends or turns back on itself."""
        compaction = None
        passed: set[int] = set()
        while stop is not None and id(stop) not in passed:
            if stop.call is not None and stop.place < place:
                return Lead(stop.call, compaction, self._left(stop.call))
            passed.add(id(stop))
            compaction = compaction or stop.compaction
            stop = stop.above
        return Lead(None, compaction)

    def _left(self, message_id: str) -> Left | None:
        """What the Call of that id left the next: a Call taken, or the one
        the chain leads to from the line the reading stands after."""
        call = self.calls.get(message_id)
        return self._before.leads.left if call is None else call.left

    def chain(self, call: _Call) -> Lead:
        """The Call's predecessor, what it left, and the compaction the
        Call's chain crossed."""
        return self._reached(call.chain, call.place)

    def _compacted(self, line: dict[str, Any], at: datetime) -> _Stop:
        """A Compaction, its boundary written `at`: the boundary's stop,
        from which the chain goes on to the line its `logicalParentUuid`
        names."""
        continues = self._above(
            line.get("logicalParentUuid"),
            "a compaction continues a line before its boundary that is not the"
            " last there",
        )
        made = line["compactMetadata"]
        self.compactions.append(
            {
                "at": at,
                "trigger": made["trigger"],
                "tokens_before": made["preTokens"],
                "tokens_after": made.get("postTokens"),
                "duration_ms": made.get("durationMs"),
            }
        )
        place = self._before.compactions + len(self.compactions)
        return _Stop(compaction=place, above=continues)

    def _queued(self, line: dict[str, Any], at: datetime) -> None:
        """A prompt's text is words: content that is none is no prompt's."""
        operation, content = line["operation"], line.get("content")
        if operation == "popAll":
            self._queue = ()
        elif not isinstance(content, str):
            return
        elif operation == "enqueue":
            self._queue += ((_words(content), at),)
        elif operation == "remove":
            words = _words(content)
            self._queue, queued = _taken_out(self._queue, words)
            if queued is not None:
                self._removed += ((words, queued),)

    def _waited(self, text: str) -> datetime | None:
        """Take the first prompt of that text out of the queue: the time
        it arrived, none where the queue holds none."""
        self._queue, queued = _taken_out(self._queue, _words(text))
        return queued

    def _attached(self, line: dict[str, Any], at: datetime) -> None:
        attachment = line["attachment"]
        if attachment["type"] == _SNAPSHOT:
            for said in attachment["systemPrompt"]:
                self._loaded(_plugins(said))
            if self._opening is not None and self._opening.snapshot is None:
                self._opening = replace(self._opening, snapshot=_snapshot(attachment))
        elif attachment["type"] == "instructions":
            loaded = tuple(
                (instructions["path"], len(instructions["content"]))
                for instructions in attachment["files"]
            )
            if self._opening is None:
                self._injected += tuple(
                    Part("instruction_file", characters, path)
                    for path, characters in loaded
                )
            else:
                files = self._opening.files + loaded
                self._opening = replace(self._opening, files=files)
        elif line.get("rendered") and not (
            self._main and attachment["type"] == _MID_RUN
        ):
            self._injected += _shown(attachment, line["rendered"])
        if attachment["type"] == _INVOKED:
            for skill in attachment["skills"]:
                self._loaded(_based(skill["content"]))
        if not self._main:
            return
        if attachment["type"] == _MID_RUN:
            self._taken(attachment, at)
            return
        if attachment["type"] == _HOOK_ERROR:
            if attachment["hookEvent"] == _STOP:
                failing = self._failing.setdefault(attachment["toolUseID"], set())
                failing.add(attachment["command"])
            return
        if self.environment is not None or attachment["type"] != "instructions":
            return
        pattern = self._settings.COLLECTOR_ENVIRONMENT_PATTERN
        for loaded in attachment["files"]:
            if loaded["type"] != _MANAGED:
                continue
            named = pattern.match(loaded["content"])
            if named is not None:
                self.environment = named.group(1)
                return

    def _prompted(self, line: dict[str, Any], content: Any, at: datetime) -> None:
        source = source_of(line)
        if source is None:
            return
        text = text_of(content)
        self._received(source, text, self._waited(text) or at)

    def _taken(self, attachment: dict[str, Any], at: datetime) -> None:
        """A message Claude took in the middle of a run, a Prompt where its
        `commandMode` says which: queued where the queue holds its text, or
        a `remove` took that out before the attachment was written."""
        source = _TAKEN.get(attachment.get("commandMode") or "")
        if source is None:
            return
        text = text_of(attachment["prompt"])
        words = _words(text)
        self._queue, queued = _taken_out(self._queue, words)
        if queued is None:
            self._removed, queued = _taken_out(self._removed, words)
        self._received(source, text, queued or at)

    def _received(self, source: str, text: str, at: datetime) -> None:
        """A Prompt of the Launch open, `text` from `source`, received `at`."""
        self._prompts += 1
        self._prompt = {
            "received_at": at,
            "source": source,
            "characters": len(text),
            "hook_runs": [],
        }
        self.launches[-1].prompts.append(self._prompt)
        self._carries(len(text))

    def _carries(self, characters: int) -> None:
        """A Prompt of that length, or a sub-agent's task, which the open
        Launch's first Call carries where it has not begun."""
        if self._opening is not None:
            prompts = self._opening.prompts + (characters,)
            self._opening = replace(self._opening, prompts=prompts)

    def _expanded(self, source: str | None, characters: int) -> None:
        """A skill's body of that length, expanded for the `Skill` call
        `source` names. A reading from a boundary on stops at one that
        names a call it took no line of, which may lie behind it."""
        asked = None if source is None else self._requested.get(source)
        if source is not None and asked is None and self._before.byte:
            raise NotContinuedError(
                "a skill's body names a request no line from its boundary on makes"
            )
        skill = None if asked is None else asked.skill
        self._injected += (Part("skill_body", characters, skill),)

    def _hooked(self, line: dict[str, Any]) -> None:
        """A Stop hook's summary: a Hook Run of each command it names, on
        the latest Prompt. A reading from a boundary on stops at one that
        lies on a Prompt received before the Launch open there."""
        failing = self._failing.pop(line["toolUseID"], set())
        prompt = self._prompt
        if prompt is None:
            if self._prompts:
                raise NotContinuedError(
                    "a Stop hook's summary lies on a prompt received before its"
                    " boundary's launch"
                )
            return
        if prompt is self._carried and not self.reopened:
            opened = self.launches[0]
            opened.prompts.insert(0, prompt)
            opened.kept -= 1
            self.reopened = True
        hooks = line["hookInfos"]
        errors = bool(line.get("hookErrors"))
        failed = line.get("failedHookErrorIndexes") or []
        for place, hook in enumerate(hooks):
            prompt["hook_runs"].append(
                {
                    "command": hook["command"],
                    "duration_ms": hook["durationMs"],
                    "failed": hook["command"] in failing
                    or place in failed
                    or (errors and len(hooks) == 1),
                    "prevented_end": line.get("preventedContinuation") is True,
                }
            )

    def _answered(
        self, line: dict[str, Any], at: datetime, chain: _Stop | None
    ) -> None:
        """A line of a response, which follows a line `chain` is the
        nearest stop from."""
        message = line["message"]
        if message["model"] == SYNTHETIC:
            return
        usage = message["usage"]
        model, tokens = message["model"], _tokens(usage)
        call = self.calls.get(message["id"])
        if call is None:
            call = _Call(
                self._placed(message["id"]),
                self._prompts or None,
                self._sent(line.get("requestRef")),
                line.get("version"),
                chain,
                at,
                model,
                tokens,
                events=self._early,
            )
            self._early = []
            if self._opening is None:
                call.parts = [asdict(part) for part in self._injected]
            else:
                call.parts = _opened(self._opening, call.request, self._injected)
                self._opening = None
            self._injected = ()
            self._latest = self.calls[message["id"]] = call
            answered = line.get("requestId")
            if answered is not None:
                self._answering.setdefault(answered, call)
        else:
            call.completed_at, call.model, call.tokens = at, model, tokens
        call.thinking_tokens = (usage.get("output_tokens_details") or {}).get(
            "thinking_tokens"
        )
        call.ended = message.get("stop_reason")
        call.requested = _named(line, "requestedModel", call.requested)
        call.effort = _named(line, "effort", call.effort)
        call.skill = _named(line, "attributionSkill", call.skill)
        call.plugin = _named(line, "attributionPlugin", call.plugin)
        for block in message["content"]:
            if block["type"] == _FALLBACK:
                call.fell_back = call.fell_back or block["from"]["model"]
            elif block["type"] == "tool_use" and block["id"] not in self._requested:
                argument = _argument(block["name"], block["input"])
                skill = _skill(block["name"], block["input"])
                asked = _ToolCall(
                    block["name"],
                    argument,
                    at,
                    skill=skill,
                    directory=line.get("cwd"),
                    given=block["input"] if block["name"] in _CHANGING else None,
                )
                self._requested[block["id"]] = call.tool_calls[block["id"]] = asked

    def _fell_back(self, line: dict[str, Any]) -> None:
        """A fallback's record: the model asked for, of the Call that
        answered the request it names. A reading from a boundary on stops
        at one that names no Call it took, which may lie behind it."""
        call = self._answering.get(line["requestId"])
        if call is not None:
            call.fell_back = call.fell_back or line["originalModel"]
        elif self._before.byte:
            raise NotContinuedError(
                "a fallback names a request no Call from its boundary on answered"
            )

    def _request(self, line: dict[str, Any], at: datetime) -> Requested:
        """A request line, written `at`, as the Call that names it reads it:
        on a request of a Launch's first Call, with what its shape's line
        records it sent. A reading from a boundary on stops at one whose
        shape no line it took records, which may lie behind it."""
        shape = line.get("shapeHash")
        sends = None
        if self._opening is not None and shape is not None:
            sends = self._shapes.get(shape)
            if sends is None and self._before.byte:
                raise NotContinuedError(
                    "a launch's first request names a shape no line from its"
                    " boundary on records"
                )
            self._loaded(self._agents.get(shape, []))
        kept = line.get("keep")
        return Requested(
            line["id"],
            at,
            shape,
            kept,
            None if kept is None else kept + len(line.get("tail") or []),
            sends,
        )

    def _sent(self, request: str | None) -> Requested | None:
        """The request line of that `id` among those taken since the last
        one a Call named, which it and those before it are no longer; none
        where none is."""
        for place, asked in enumerate(self._requests):
            if asked.id == request:
                self._requests = self._requests[place + 1 :]
                return asked
        return None

    def _occurred(self, kind: str, at: datetime, detail: str | None = None) -> None:
        """An Event of that kind, on the Call whose first line was taken
        last, else held for the first."""
        event = Occurred(kind, at, detail)
        if self._latest is None:
            self._early.append(event)
        else:
            self._latest.events.append(event)

    def _returned(
        self,
        content: list[dict[str, Any]],
        record: Any,
        denied: str | None,
        at: datetime,
    ) -> None:
        """The results a line carries, each its tool call's where the thread
        requested one of its id that no result has reached; `record` is the
        tool's own record of the result, and `denied` the `toolDenialKind`
        the line names."""
        for block in content:
            if block["type"] != "tool_result":
                continue
            asked = self._requested.get(block["tool_use_id"])
            if asked is None and self._before.byte:
                raise NotContinuedError(
                    "a tool's result names a request no line from its boundary on makes"
                )
            if asked is None or asked.returned_at is not None:
                continue
            said = text_of(block["content"])
            asked.returned_at = at
            asked.failed = block.get("is_error") is True
            asked.result_characters = len(said)
            asked.saved_characters = _saved(said, self._projects)
            if asked.tool == _BASH:
                exited = _EXIT.match(said) if asked.failed else None
                if exited is not None:
                    asked.exit_code = int(exited.group(1))
                elif not asked.failed:
                    asked.exit_code = 0
            asked.interrupted = (
                isinstance(record, dict) and record.get("interrupted") is True
            ) or (
                asked.failed
                and (_INTERRUPTED.match(said) is not None or denied == _STOPPED)
            )
            if asked.failed:
                asked.denial_kind = _denial(asked.tool, said, denied)
            elif asked.given is not None:
                self._changed(block["tool_use_id"], asked, asked.given, record, said)

    def _changed(
        self,
        made_by: str,
        asked: _ToolCall,
        given: dict[str, Any],
        record: Any,
        said: str,
    ) -> None:
        """What a successful call of that id, `given` its input, changed of a
        Repository, its result saying `said` and `record` the tool's own
        record of it."""
        if asked.tool != _BASH:
            kept = _kept(asked.directory, given["file_path"], self._settings)
            if kept is not None:
                added, removed = changes.edited(asked.tool, given, record)
                asked.edits.append(
                    {
                        "repository": kept[0],
                        "path": kept[1],
                        "lines_added": added,
                        "lines_removed": removed,
                    }
                )
        elif "git" in given["command"]:
            command = changes.command(given["command"], asked.directory)
            self._committed(made_by, asked, command, said, record)

    def _committed(
        self,
        made_by: str,
        asked: _ToolCall,
        command: changes.Command,
        said: str,
        record: Any,
    ) -> None:
        """The commits the Bash call of that id made, and the hashes its
        `git log`s show of commits earlier calls made."""
        logs = [
            (place, _repository(directory, self._settings))
            for place, directory in command.logs
            if directory is not None
        ]
        logged = changes.logged(said) if logs else []
        for made in changes.made(command, said, record):
            repository = _repository(made.directory, self._settings)
            if repository is None:
                continue
            sha = made.sha
            if sha is None and any(
                place > made.place and logged_in == repository
                for place, logged_in in logs
            ):
                sha = next(
                    (
                        hashed
                        for hashed, line in logged
                        if changes.names(line, made.subject)
                        and (repository, hashed) not in self._shas
                    ),
                    None,
                )
            if sha is not None and (repository, sha) in self._shas:
                continue
            commit = {"repository": repository, "subject": made.subject, "sha": sha}
            asked.commits.append(commit)
            if sha is None:
                self.unhashed.append(
                    (Unhashed(made_by, repository, made.subject), commit)
                )
            else:
                self._shas |= {(repository, sha)}
        repositories = {repository for _, repository in logs if repository is not None}
        for hashed, line in logged:
            self._shown(made_by, repositories, hashed, line)

    def _shown(self, made_by: str, repositories: set[str], sha: str, line: str) -> None:
        """A line of a `git log` the call of that id ran in `repositories`:
        the hash of the latest commit another call made in one of them under
        the line's subject that showed none. A reading from a boundary on
        stops at one made before it, which it holds no publication of."""
        for place in range(len(self.unhashed) - 1, -1, -1):
            made, commit = self.unhashed[place]
            if (
                made.made_by == made_by
                or made.repository not in repositories
                or not changes.names(line, made.subject)
            ):
                continue
            if (made.repository, sha) in self._shas:
                return
            if commit is None:
                raise NotContinuedError(
                    "a call shows the hash of a commit made before its boundary"
                )
            commit["sha"] = sha
            self._shas |= {(made.repository, sha)}
            self.hashed.append((made, sha))
            del self.unhashed[place]
            return
