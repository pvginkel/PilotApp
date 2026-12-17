"""A transcript's labels as the stub labeller gives them (F122.5): its
lines read whole or on from the checkpoint its last answer handed back,
its Calls and their segments, each Tool Call's labels, and its line of
the `label` answer, an error line where it cannot label it."""

import io
import json
import re
import traceback
from collections.abc import Mapping
from pathlib import Path
from typing import IO, Any

from pilot_scenario.labeller_records import (
    CONTRACT,
    VERSION,
    _group,
    _packed,
    _runs,
    _stamp,
    _units,
    _unpacked,
)

_OPEN = 1 << 62
"""Where a Call an open stretch holds is settled: past every byte of a file."""

_BOUND = 3
"""The counted Calls after a background command's own that close its stretch
where no notification names it."""

_SYNTHETIC = "<synthetic>"
"""The model of an assistant line Claude Code wrote itself: no counted Call."""

_SEND = frozenset({"Agent", "Task"})
_STIR = frozenset({"Edit", "Write", "NotebookEdit", "MultiEdit"})
_LOOK = frozenset({"Read", "Grep", "Glob", "LS"})

_PROGRAMS = {
    "python": "script",
    "python3": "script",
    "curl": "fetch",
    "wget": "fetch",
    "grep": "search",
    "rg": "search",
    "watch_oven": "oven",
}
"""A Bash command's Command Class, by its program."""

_SEGMENTS = {"look": "prep", "run": "simmer"}
"""A counted Call's Segment Kind, by its class; every other class's `cook`."""

_TOKEN = ".pantry/token"
"""What a command names that breaks the rule `no_pantry_token`."""

_BAKED = re.compile(r"^(\S+) #(\d+) (\S+)$", re.MULTILINE)
"""A build row of a `watch_oven` command's result: its job, number and result."""

_CARD = "# Recipe card"
"""The heading of a prompt's block whose `## ` sections are its Context Parts."""


class _Unlabelled(Exception):
    """A transcript it cannot label: its error line's code and detail."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class _Whole(Exception):
    """An appended request it cannot go on with: the answer `whole`'s `why`."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


# ---------------------------------------------------------------------------
# A transcript's labels


def _text(content: Any) -> str:
    """A tool result's text, its text blocks joined."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


def _card(prompt: str) -> list[dict[str, Any]]:
    """The sections of a prompt's recipe card, each its heading up to its
    first ` (` and its length with its heading."""
    start = prompt.find(_CARD)
    if start < 0 or (start > 0 and prompt[start - 1] != "\n"):
        return []
    block = prompt[start:]
    ends = [match.start() for match in re.finditer(r"^# ", block, re.MULTILINE)]
    block = block[: ends[1]] if len(ends) > 1 else block
    heads = [match.start() for match in re.finditer(r"^## ", block, re.MULTILINE)]
    sections = []
    for place, head in enumerate(heads):
        section = block[head : heads[place + 1] if place + 1 < len(heads) else None]
        title = section[3:].split("\n", 1)[0].split(" (", 1)[0].strip()
        sections.append({"name": title, "characters": len(section)})
    return sections


def _words(command: str) -> list[str]:
    """The words of a command's last part, past what sets its environment and
    a `timeout`."""
    parts = [part for part in re.split(r"&&|\|\||;", command) if part.strip()]
    words = parts[-1].split() if parts else []
    while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=\S*", words[0]):
        words.pop(0)
    if words[:1] == ["timeout"]:
        words = words[2:]
    return words


class _Call:
    """A Call as its lines are read: its first line's byte, whether it is
    counted, its Launch, its tools and their results, the byte by which every
    line touching it was read, and the stretches it holds open."""

    def __init__(self, message_id: str, first: int, counted: bool, launch: Any) -> None:
        self.id = message_id
        self.first = first
        self.counted = counted
        self.launch = launch
        self.tools: list[dict[str, Any]] = []
        self.results: dict[str, dict[str, Any]] = {}
        self.touched = first
        self.open = 0
        self.closed = 0
        self.wake: str | None = None
        self.card: list[dict[str, Any]] = []

    def settled(self) -> int:
        return _OPEN if self.open else max(self.touched, self.closed)

    def kind(self) -> str:
        names = [tool["name"] for tool in self.tools]
        if any(result["error"] for result in self.results.values()):
            return "spill"
        for tools, kind in ((_SEND, "send"), (_STIR, "stir"), ({"Bash"}, "run")):
            if any(name in tools for name in names):
                return kind
        if any(name in _LOOK for name in names):
            return "look"
        return "other" if names else "muse"


def _woken() -> dict[str, Any]:
    return {"person": False, "notified": False, "card": None}


class _Part:
    """A transcript's lines from a byte, read on from a checkpoint's state or
    from none."""

    def __init__(
        self, transcript: Mapping[str, Any], checkpoint: Mapping[str, Any] | None
    ) -> None:
        held = checkpoint or {}
        self.main = transcript.get("agent_id") is None
        self.launch_of = {
            call["id"]: call.get("launch") for call in transcript["calls"]
        }
        self.calls: list[_Call] = []
        self.by_id: dict[str, _Call] = {}
        self.tool_of: dict[str, _Call] = {}
        self.pending: set[str] = set()
        self.owed: set[str] = set(held.get("owed", []))
        self.counted: int = held.get("counted", 0)
        self.wake: dict[str, Any] = dict(held.get("wake") or _woken())
        self.prev: dict[str, Any] = dict(
            held.get("prev") or {"tools": [], "launch": None}
        )
        self.segment: list[Any] | None = held.get("segment")
        self.resumed = checkpoint is not None
        self.last: _Call | None = None
        self.stretches: list[dict[str, Any]] = []
        self.snaps: dict[str, dict[str, Any]] = {}

    def read(self, lines: IO[bytes], start: int) -> None:
        lines.seek(start)
        byte = start
        for raw in lines:
            at = byte
            byte += len(raw)
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(line, dict):
                continue
            message = line.get("message")
            if not isinstance(message, dict):
                continue
            if line.get("type") == "assistant":
                self._assistant(message, at)
            elif line.get("type") == "user":
                self._user(line, message, at)

    def _previous(self) -> tuple[list[str], Any]:
        if self.last is not None:
            return [tool["name"] for tool in self.last.tools], self.last.launch
        return list(self.prev["tools"]), self.prev["launch"]

    def _assistant(self, message: Mapping[str, Any], at: int) -> None:
        message_id = message.get("id")
        if not isinstance(message_id, str) or not message_id:
            return
        call = self.by_id.get(message_id)
        if call is None:
            call = self._began(message_id, at, message.get("model") != _SYNTHETIC)
        elif call is not self.calls[-1]:
            call.touched = max(call.touched, at + 1)
        content = message.get("content")
        for block in content if isinstance(content, list) else ():
            if (
                isinstance(block, dict)
                and block.get("type") == "tool_use"
                and isinstance(block.get("id"), str)
            ):
                self._asked(call, block)

    def _began(self, message_id: str, at: int, counted: bool) -> _Call:
        call = _Call(message_id, at, counted, self.launch_of.get(message_id))
        if counted:
            tools, launch = self._previous()
            self.snaps[message_id] = {
                "counted": self.counted,
                "wake": dict(self.wake),
                "prev": {"tools": tools, "launch": launch},
                "owed": sorted(self.owed | self.pending),
            }
            first = self.counted == 0
            later = (
                self.main
                and not first
                and call.launch is not None
                and launch is not None
                and call.launch != launch
            )
            call.wake = self._cause(first, later, tools)
            if self.main and (first or later) and self.wake["card"]:
                call.card = self.wake["card"]
            for stretch in self.stretches:
                if stretch["open"]:
                    stretch["count"] += 1
                    if later or stretch["count"] >= _BOUND:
                        self._close(stretch, at)
            self.counted += 1
            self.wake = _woken()
            self.last = call
        self.by_id[message_id] = call
        self.calls.append(call)
        return call

    def _cause(self, first: bool, later: bool, tools: list[str]) -> str | None:
        """What woke the transcript before a counted Call."""
        if first:
            return "lighting"
        if later:
            return "return"
        if self.wake["person"]:
            return "guest"
        if self.wake["notified"]:
            return "timer"
        if tools:
            return "helper" if any(name in _SEND for name in tools) else "stove"
        return None

    def _asked(self, call: _Call, block: Mapping[str, Any]) -> None:
        given = block.get("input")
        tool = {
            "id": block["id"],
            "name": block.get("name"),
            "input": given if isinstance(given, dict) else {},
        }
        call.tools.append(tool)
        self.tool_of[tool["id"]] = call
        self.pending.add(tool["id"])
        if tool["name"] == "Bash" and tool["input"].get("run_in_background") is True:
            self.stretches.append(
                {"call": call, "tool": tool["id"], "count": 0, "open": True}
            )
            call.open += 1

    def _close(self, stretch: dict[str, Any], at: int) -> None:
        stretch["open"] = False
        call: _Call = stretch["call"]
        call.open -= 1
        call.closed = max(call.closed, at)

    def _user(
        self, line: Mapping[str, Any], message: Mapping[str, Any], at: int
    ) -> None:
        content = message.get("content")
        if isinstance(content, str):
            if line.get("isMeta") or line.get("isCompactSummary"):
                return
            if content.lstrip().startswith("<task-notification>"):
                self.wake["notified"] = True
                for stretch in self.stretches:
                    if stretch["open"] and stretch["tool"] in content:
                        self._close(stretch, at + 1)
            else:
                self.wake["person"] = True
                if self.wake["card"] is None:
                    self.wake["card"] = _card(content)
            return
        for block in content if isinstance(content, list) else ():
            if isinstance(block, dict) and block.get("type") == "tool_result":
                self._returned(block, line, at)

    def _returned(
        self, block: Mapping[str, Any], line: Mapping[str, Any], at: int
    ) -> None:
        tool_use_id = block.get("tool_use_id")
        if not isinstance(tool_use_id, str):
            return
        call = self.tool_of.get(tool_use_id)
        if call is None:
            if tool_use_id in self.owed:
                raise _Whole("behind")
            return
        call.touched = max(call.touched, at + 1)
        self.pending.discard(tool_use_id)
        call.results[tool_use_id] = {
            "error": block.get("is_error") is True,
            "at": line.get("timestamp"),
            "text": _text(block.get("content")),
        }

    def boundary(self) -> _Call | None:
        """The latest counted Call before whose first line every earlier Call
        was settled."""
        found = None
        settled = 0
        for call in self.calls:
            if call.counted and settled <= call.first:
                found = call
            settled = max(settled, call.settled())
        return found

    def segments(
        self, kinds: Mapping[str, str], boundary: str | None
    ) -> tuple[list[dict[str, Any]], dict[str, int], list[Any] | None]:
        """Every Segment from the part's first, each Call's, and the Segment
        the Call before the boundary fell in: a run of counted Calls of one
        kind is one; a Call not counted takes the one before it, or after it
        where it leads."""
        place, kind = self.segment or (0, None)
        segments: list[dict[str, Any]] = []
        of: dict[str, int] = {}
        leading: list[str] = []
        before: list[Any] | None = None
        for call in self.calls:
            if call.id == boundary:
                before = [place, kind] if place else None
            if not call.counted:
                if place:
                    of[call.id] = place
                else:
                    leading.append(call.id)
                continue
            now = _SEGMENTS.get(kinds[call.id], "cook")
            if now != kind:
                place, kind = place + 1, now
                segments.append({"position": place, "kind": now})
            elif self.resumed and not segments:
                segments.append({"position": place, "kind": now})
            of[call.id] = place
            for each in leading:
                of[each] = place
            leading = []
        if leading:
            place += 1
            segments.append({"position": place, "kind": "cook"})
            for each in leading:
                of[each] = place
        return segments, of, before


def _tool_labels(
    tool: Mapping[str, Any], result: Mapping[str, Any] | None, call: str
) -> dict[str, Any]:
    """One Tool Call's labels, the Events it marks and the CI Builds it
    waited on."""
    name, given = tool["name"], tool["input"]
    labels: dict[str, Any] = {
        "command_class": None,
        "effect_kind": None,
        "effect_subject": None,
        "rules": [],
    }
    events: list[dict[str, Any]] = []
    builds: list[dict[str, Any]] = []
    failed = result is not None and result["error"]
    if name == "Bash" and isinstance(given.get("command"), str):
        command: str = given["command"]
        words = _words(command)
        labels["command_class"] = _PROGRAMS.get(words[0]) if words else None
        if _TOKEN in command:
            labels["rules"].append("no_pantry_token")
        if labels["command_class"] == "script" and failed and result is not None:
            if isinstance(result["at"], str):
                events.append(
                    {
                        "call": call,
                        "kind": "burnt",
                        "at": result["at"],
                        "detail": words[1] if len(words) > 1 else None,
                    }
                )
        if labels["command_class"] == "oven" and result is not None and not failed:
            job = words[1] if len(words) > 1 else None
            commit = (
                words[words.index("--hash") + 1] if "--hash" in words[:-1] else None
            )
            for row in _BAKED.finditer(result["text"]):
                builds.append(
                    {
                        "job": row[1],
                        "number": int(row[2]),
                        "result": row[3],
                        "queued_at": None,
                        "started_at": None,
                        "ended_at": None,
                        "commit": commit if row[1] == job else None,
                        "deployed_at": None,
                    }
                )
    elif (
        isinstance(name, str)
        and name.startswith("mcp__")
        and name.rsplit("__", 1)[-1] == "place_order"
        and result is not None
        and not failed
    ):
        labels["effect_kind"] = "order_placed"
        order = given.get("order")
        labels["effect_subject"] = order if isinstance(order, str) else None
    return {"labels": labels, "events": events, "builds": builds}


def _line_call(lines: IO[bytes], byte: int) -> str | None:
    """The message id of the counted Call whose assistant line starts at
    `byte`, if one does."""
    if byte > 0:
        lines.seek(byte - 1)
        if lines.read(1) != b"\n":
            return None
    lines.seek(byte)
    try:
        line = json.loads(lines.readline())
    except ValueError:
        return None
    message = line.get("message") if isinstance(line, dict) else None
    if (
        not isinstance(message, dict)
        or line.get("type") != "assistant"
        or message.get("model") == _SYNTHETIC
    ):
        return None
    message_id = message.get("id")
    return message_id if isinstance(message_id, str) else None


def _checkpoint(
    lines: IO[bytes],
    transcript: Mapping[str, Any],
    ids: tuple[str, Any],
    stamp: str,
    version: str,
) -> dict[str, Any]:
    """The handed checkpoint, checked against the request and the file."""
    held = _unpacked(transcript.get("checkpoint"), version)
    given = transcript.get("from") or {}
    if (
        not isinstance(held, dict)
        or held.get("contract") != CONTRACT
        or [held.get("session_id"), held.get("agent_id")] != list(ids)
        or held.get("boundary")
        != {"call": given.get("call"), "byte": given.get("byte")}
    ):
        raise _Whole("checkpoint")
    if held.get("stamp") != stamp:
        raise _Whole("stamp")
    byte = held["boundary"]["byte"]
    if (
        not isinstance(byte, int)
        or byte < 0
        or _line_call(lines, byte) != held["boundary"]["call"]
    ):
        raise _Whole("boundary")
    calls = transcript["calls"]
    if not calls or calls[0].get("id") != held["boundary"]["call"]:
        raise _Whole("calls")
    return held


def _mismatch(read: list[str], handed: list[str]) -> _Unlabelled:
    """The error of a transcript whose file's Calls, `read`, are not those
    handed: the first Call where they part."""
    at = next(
        (
            k
            for k, pair in enumerate(zip(read, handed, strict=False))
            if pair[0] != pair[1]
        ),
        min(len(read), len(handed)),
    )
    return _Unlabelled(
        "calls_mismatch",
        f"Call {at + 1}: handed {handed[at] if at < len(handed) else None!r},"
        f" the file has {read[at] if at < len(read) else None!r}",
    )


def _call_labels(
    calls: list[_Call], kinds: Mapping[str, str], segment_of: Mapping[str, int]
) -> dict[str, Any]:
    """The labels of a transcript's Calls, by the answer's keys: each Call's
    row, and a counted Call's recipe card's Context Parts, its Tool Calls'
    labels, the Events they mark, the CI waits and the builds waited on, by
    their job and number."""
    rows: list[dict[str, Any]] = []
    tool_rows: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []
    waits: list[dict[str, Any]] = []
    builds: dict[tuple[str, int], dict[str, Any]] = {}
    for call in calls:
        row: dict[str, Any] = {
            "id": call.id,
            "segment": segment_of.get(call.id),
            "call_class": None,
            "avoidable_kind": None,
            "batchable_condition": None,
            "wait_cause": None,
        }
        if call.counted:
            kind = kinds[call.id]
            row |= {
                "call_class": kind,
                "avoidable_kind": "spilt" if kind == "spill" else None,
                "batchable_condition": (
                    ("lone" if len(call.tools) == 1 else "several")
                    if kind == "look"
                    else None
                ),
                "wait_cause": call.wake,
            }
            parts += [
                {"call": call.id, "kind": "recipe_card", **section}
                for section in call.card
            ]
            for tool in call.tools:
                found = _tool_labels(tool, call.results.get(tool["id"]), call.id)
                labels = found["labels"]
                if labels["command_class"] or labels["effect_kind"] or labels["rules"]:
                    tool_rows.append({"tool_use_id": tool["id"], **labels})
                events += found["events"]
                for build in found["builds"]:
                    waits.append(
                        {
                            "tool_use_id": tool["id"],
                            "job": build["job"],
                            "number": build["number"],
                        }
                    )
                    builds[build["job"], build["number"]] = build
        rows.append(row)
    return {
        "calls": rows,
        "tool_calls": tool_rows,
        "events": events,
        "context_parts": parts,
        "ci_waits": waits,
        "ci_builds": builds,
    }


def _labelled(
    lines: IO[bytes],
    transcript: Mapping[str, Any],
    conversation: Mapping[str, Any],
    pilot: frozenset[str],
    records: Mapping[str, Any],
    version: str,
) -> dict[str, Any]:
    """A transcript's answer line, its labels or the answer `whole`."""
    session_id = conversation["session_id"]
    agent_id = transcript.get("agent_id")
    main = agent_id is None
    stamp = _stamp(records, conversation, transcript, pilot)
    whole = {"session_id": session_id, "agent_id": agent_id, "answer": "whole"}
    held = None
    try:
        if transcript["mode"] == "appended":
            held = _checkpoint(
                lines, transcript, (session_id, agent_id), stamp, version
            )
        part = _Part(transcript, held)
        part.read(lines, 0 if held is None else held["boundary"]["byte"])
    except _Whole as answer:
        return whole | {"why": answer.why}
    read = [call.id for call in part.calls]
    handed = [call["id"] for call in transcript["calls"]]
    if read != handed:
        if held is not None:
            return whole | {"why": "calls"}
        raise _mismatch(read, handed)

    kinds = {call.id: call.kind() for call in part.calls if call.counted}
    boundary = part.boundary()
    segments, segment_of, before = part.segments(
        kinds, None if boundary is None else boundary.id
    )
    labelled = _call_labels(part.calls, kinds, segment_of)

    units = _units(records, session_id) if main else []
    runs, suites = _runs(records, units)
    work_unit = records.get("ran", {}).get(session_id) if main else None
    documents = conversation.get("documents", []) if main else []
    checkpoint = None
    if boundary is not None:
        checkpoint = _packed(
            version,
            {
                "contract": CONTRACT,
                "session_id": session_id,
                "agent_id": agent_id,
                "stamp": stamp,
                "boundary": {"call": boundary.id, "byte": boundary.first},
                "segment": before,
                **part.snaps[boundary.id],
            },
        )
    group = _group(records, session_id, pilot) if main else None
    return {
        "session_id": session_id,
        "agent_id": agent_id,
        "answer": "labels",
        "stamp": stamp,
        "boundary": None
        if boundary is None
        else {"call": boundary.id, "byte": boundary.first},
        "checkpoint": checkpoint,
        "labels": {
            "transcript": (
                [{"adopted_group": None if group is None else group["key"]}]
                if main
                else []
            ),
            "launches": [
                {"n": launch["n"], "work_unit": work_unit}
                for launch in transcript.get("launches", [])
            ]
            if main
            else [],
            "calls": labelled["calls"],
            "segments": segments,
            "tool_calls": labelled["tool_calls"],
            "events": labelled["events"],
            "context_parts": labelled["context_parts"],
            "test_runs": runs,
            "ci_waits": labelled["ci_waits"],
            "documents": [
                {
                    "id": document["id"],
                    "ask_category": "menu_question"
                    if document.get("source_path")
                    else "house_note",
                }
                for document in documents
            ],
        },
        "units": units,
        "test_suites": suites,
        "ci_builds": list(labelled["ci_builds"].values()),
    }


def label(
    content: bytes,
    transcript: Mapping[str, Any],
    conversation: Mapping[str, Any],
    pilot: frozenset[str],
    records: Mapping[str, Any],
    version: str = VERSION,
) -> dict[str, Any]:
    """The answer line of a transcript whose file holds `content`, handed as
    a `label` request hands it, in its conversation, as the `label` verb
    gives it."""
    return _labelled(
        io.BytesIO(content), transcript, conversation, pilot, records, version
    )


def _error(session_id: str, agent_id: Any, code: str, detail: str) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "agent_id": agent_id,
        "answer": "error",
        "error": {"code": code, "detail": detail},
    }


def _label_one(
    projects: Path,
    transcript: Mapping[str, Any],
    conversation: Mapping[str, Any],
    pilot: frozenset[str],
    records: Mapping[str, Any],
    version: str,
) -> dict[str, Any]:
    """One transcript's line of the `label` answer, or its error line."""
    session_id, agent_id = conversation["session_id"], transcript.get("agent_id")
    path = Path(transcript["path"])
    if path.is_absolute() or ".." in path.parts:
        return _error(
            session_id, agent_id, "unreadable", f"{path} is not under home.projects"
        )
    try:
        with (projects / path).open("rb") as lines:
            return _labelled(lines, transcript, conversation, pilot, records, version)
    except _Unlabelled as error:
        return _error(session_id, agent_id, error.code, error.detail)
    except OSError as error:
        return _error(session_id, agent_id, "unreadable", f"{path}: {error}")
    except Exception as error:  # one transcript it cannot label fails only itself
        frame = traceback.extract_tb(error.__traceback__)[-1]
        return _error(
            session_id,
            agent_id,
            "internal",
            f"{type(error).__name__}: {error} at {Path(frame.filename).name}:"
            f"{frame.lineno} in {frame.name}",
        )
