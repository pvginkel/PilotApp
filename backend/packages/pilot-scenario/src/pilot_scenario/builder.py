"""The builder: one scenario turned into what a layer reads.

For a collector that is each thread of the scenario's conversations as a
file in Claude Code's line shapes, in a home laid out as the fleet's is, with
the run records the stub labeller reads (`pilot_scenario.labeller`); for the
backend's ingest, those conversations as a collector publishes them under the
stub, one whole publication a thread, in the shape of the collector's call,
the stub's vocabularies as a collector declares them, and what Pilot holds
of the sessions it ran, their Turns among it, before a collector reads the
transcript.

A publication is what its thread's file says: the file's size and time, and
each fact as the lines carry it. The files hold the lines these facts are
read off: a thread's ids and where it ran, its Launches, each to its last
line with a time and with the plugins whose skills it loaded, its Prompts,
Calls and Tool Calls, a denied call's denial among them, the commits a
command made and a file's lines an edit changed, its Compactions, each Call's
place on the chain, the request it answered and those that failed before
it, what Claude Code records of its choices, the Events, the Stop hooks
run at a Prompt's end, and each Call's context parts: on a Launch's first
Call the system prompt and the tools its request's shape sent, the
instruction files and the Prompts received before it, a sub-agent's task,
and on any Call what was injected before it, a compaction's summary among
it. Beside a sub-agent's file lies its record: its type, its description and
the call that started it, a main thread's or another sub-agent's.

A publication's labelling and group are the stub's answer for its thread's
file, labelled whole, with Pilot handing nothing for its conversation: what a
collector publishes under the stub where Pilot holds no Session of it.

A conversation's ids are the scenario's own, the same in every build, so
that a scenario published again is the same conversations again. A build's
last moment falls at `until`, cut to the millisecond a line's time is
written to, the scenario's times laid back from there.
"""

import json
import os
import uuid
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any

from pilot_scenario import labeller_labels, labeller_records
from pilot_scenario.builder_thread import _TASK, Step, _given, _Ids, _Spawning, _Thread
from pilot_scenario.script import (
    Call,
    Launch,
    Prompt,
    Scenario,
    Session,
    SubAgent,
    Turn,
    Unit,
)
from pilot_scenario.transcript import MANAGED, HomeFile, Lines
from pilot_scenario.transcript_tool_calls import Spawned, text

COLLECTOR = "1.5.0"
"""The version of the collector the publications say read the files."""

_UNKEPT = ("batchable_condition",)
"""The lists the stub declares that the record keeps no place for, which a
collector's declaration leaves out."""

CLAUDE_CODE = "claude-code"
"""The component whose version a Launch's lines carry."""

_PLUGIN = "plugin:"
"""What a plugin's component's code opens with, before the plugin's name."""

_IDS = uuid.UUID("6c1f0e9a-3b5d-4c7e-8f2a-9d4b1e6a7c30")
"""The namespace the conversations' ids are drawn in."""

_EPOCH = datetime.fromtimestamp(0, UTC)


@dataclass(frozen=True)
class SentTurn:
    """A Turn of Pilot's a session of the scenario ran under: the message
    sent, why, by whom and in which words of their own where a person sent
    it, from `sent_at` to `ended_at`."""

    message: str
    cause: str
    author: str | None
    words: str | None
    sent_at: datetime
    ended_at: datetime


@dataclass(frozen=True)
class SentRun:
    """What Pilot holds of a session of the scenario it ran: on one of the
    scenario's projects, the conversation of that id of Claude Code's, in
    the session's directory and environment, its Session Kind, the Work or
    the chat it ran under (`script.Ran`) and its Turns, in order."""

    project: str
    conversation: str
    directory: str
    environment: str | None
    kind: str
    title: str | None
    trigger: str | None
    chat: str | None
    turns: tuple[SentTurn, ...]


@dataclass(frozen=True)
class _Built:
    """A thread as it is built: its publication, its files, the transcript's
    first, and the transcript as a collector hands it to the labeller to
    label whole, but for its Calls."""

    publication: dict[str, Any]
    files: list[HomeFile]
    handed: dict[str, Any]
    launch_of: dict[str, int]
    """A main thread's Launch of each Call, by its `message_id`."""


def _assistants(content: bytes) -> list[str]:
    """The `message.id` of each assistant line of a file, in the order of its
    first: the Calls a collector hands the labeller, a line Claude Code wrote
    itself among them."""
    ids: dict[str, None] = {}
    for raw in content.splitlines():
        line = json.loads(raw)
        if line.get("type") == "assistant":
            ids.setdefault(line["message"]["id"], None)
    return list(ids)


def _moments(steps: Sequence[Step]) -> Iterator[int]:
    """Each moment something of the steps was written at."""
    for step in steps:
        yield step.at
        if isinstance(step, Call):
            yield from (
                step.at + use.took for use in step.tools if use.took is not None
            )
            yield from (occurrence.at for occurrence in step.occurred)
            for retry in step.retried:
                yield from (retry.sent, retry.failed)


def _own_words(turn: Turn) -> str | None:
    """A person's own words of a Turn they sent, none of the server's own."""
    if turn.author is None:
        return None
    return turn.message if turn.words is None else turn.words


def _instruction_files(steps: Iterator[Step]) -> list[tuple[str, int]]:
    """The instruction files the first Call of the steps carries, each its
    path and its characters."""
    first = next((step for step in steps if isinstance(step, Call)), None)
    if first is None:
        return []
    files = []
    for part in first.carried:
        if part.kind != "instruction_file":
            continue
        if part.name is None:
            raise ValueError("An instruction file is named by its path")
        files.append((part.name, part.characters))
    return files


def _components(versions: Mapping[str, str], lines: Lines) -> list[dict[str, str]]:
    """The components of a Launch as its lines name them, `versions` what its
    script says it ran: Claude Code, and each plugin a skill of which it
    loaded."""
    unread = [
        code
        for code in versions
        if code != CLAUDE_CODE and code.removeprefix(_PLUGIN) not in lines.loaded
    ]
    if unread:
        raise ValueError(
            "A Launch's components are read off its lines: Claude Code's"
            " version, and each plugin's a skill of it loaded names; no line"
            f" names `{unread[0]}`"
        )
    return [
        {"component": CLAUDE_CODE, "version": versions[CLAUDE_CODE]},
        *(
            {"component": f"{_PLUGIN}{plugin}", "version": lines.plugins[plugin]}
            for plugin in lines.loaded
        ),
    ]


def _launch_moments(launch: Launch) -> Iterator[int]:
    for prompt in launch.prompts:
        yield prompt.at
        yield from _moments(prompt.steps)


def _main_moments(session: Session) -> Iterator[int]:
    for launch in session.launches:
        yield from _launch_moments(launch)


def _session_moments(session: Session) -> Iterator[int]:
    if session.ran is not None:
        for turn in session.ran.turns:
            yield from (turn.at, turn.ended)
    yield from _main_moments(session)
    for agent in session.sub_agents:
        yield from _moments(agent.steps)


def last_moment(session: Session) -> int:
    """The session's last moment, its Turns of Pilot's ends among them."""
    return max(_session_moments(session))


def _last(scenario: Scenario) -> int:
    return max(last_moment(session) for session in scenario.sessions)


class Builder:
    """A scenario as it stands at one moment, built for each layer that
    reads it."""

    def __init__(self, scenario: Scenario, until: datetime) -> None:
        self.scenario = scenario
        until = until.replace(microsecond=until.microsecond // 1000 * 1000)
        self._start = until - timedelta(seconds=_last(scenario))

    @classmethod
    def starting(cls, scenario: Scenario, start: datetime) -> "Builder":
        """A build of the scenario whose moment 0 falls at `start`, cut to
        the millisecond, each other moment counted on the clock of `start`'s
        time zone."""
        return cls(scenario, start + timedelta(seconds=_last(scenario)))

    def when(self, moment: int) -> datetime:
        """The time of a moment of the scenario in this build."""
        return self._start + timedelta(seconds=moment)

    def time(self, moment: int) -> str:
        """That time as a call writes one."""
        return self.when(moment).isoformat()

    def conversation(self, session: Session) -> str:
        """Claude Code's id of the session's main thread."""
        return str(uuid.uuid5(_IDS, f"{self.scenario.name}/{session.name}"))

    def agent(self, session: Session, agent: SubAgent) -> str:
        """Claude Code's id of the session's sub-agent."""
        named = f"{self.scenario.name}/{session.name}/{agent.name}"
        return uuid.uuid5(_IDS, named).hex[:17]

    def runs(self) -> list[SentRun]:
        """What Pilot holds of each session of the scenario it ran, in the
        sessions' order."""
        return [
            SentRun(
                project=session.ran.project,
                conversation=self.conversation(session),
                directory=session.directory,
                environment=session.environment,
                kind=session.ran.kind,
                title=session.ran.title,
                trigger=session.ran.trigger,
                chat=session.ran.chat,
                turns=tuple(
                    SentTurn(
                        message=turn.message,
                        cause=turn.cause,
                        author=turn.author,
                        words=_own_words(turn),
                        sent_at=self.when(turn.at),
                        ended_at=self.when(turn.ended),
                    )
                    for turn in session.ran.turns
                ),
            )
            for session in self.scenario.sessions
            if session.ran is not None
        ]

    def publications(self) -> list[dict[str, Any]]:
        """Each thread of the scenario as a collector publishes its file
        whole: a session's main thread, then its sub-agents'."""
        return [thread.publication for thread in self._threads]

    def files(self) -> list[HomeFile]:
        """The scenario as files of a home: each thread's transcript, in
        the publications' order, each followed by the outputs its results
        say were saved to disk."""
        return [file for thread in self._threads for file in thread.files]

    def write(self, home: Path) -> None:
        """Write the scenario's files under `home`, the folder that holds
        `projects`, each at the time its publication gives, and the stub
        labeller's run records where it reads them under `plugins`."""
        for file in self.files():
            target = home / file.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(file.content)
            at = (file.modified_at - _EPOCH) // timedelta(microseconds=1) * 1000
            os.utime(target, ns=(at, at))
        records = (
            home / "plugins" / "data" / labeller_records.DATA / labeller_records.RECORDS
        )
        records.parent.mkdir(parents=True, exist_ok=True)
        records.write_text(json.dumps(self.records(), indent=2) + "\n")

    def records(self) -> dict[str, Any]:
        """The stub labeller's run records of the scenario: its kinds of work
        and their nesting where it pairs them; its units, each named by its
        key with its role, round and rework kind where it has them, a unit
        its session ran with that session's times and served, one cut into
        parts with their count; the unit each session ran, by its
        conversation; and each group with the conversations it adopts."""
        units = {unit.name: unit for unit in self.scenario.units}

        def key(unit: Unit) -> str:
            if unit.within is None:
                return f"{unit.project}|{unit.name}"
            return f"{key(units[unit.within])}|{unit.name}"

        ran = {
            session.unit: session
            for session in self.scenario.sessions
            if session.unit is not None
        }
        parts = Counter(unit.within for unit in self.scenario.units)
        rows = []
        for unit in self.scenario.units:
            row: dict[str, Any] = {
                "key": key(unit),
                "kind": unit.kind,
                "title": unit.name,
                "part_of": None if unit.within is None else key(units[unit.within]),
            }
            for fact in ("role", "round", "rework_kind"):
                if getattr(unit, fact) is not None:
                    row[fact] = getattr(unit, fact)
            session = ran.get(unit.name)
            if session is not None:
                moments = list(_session_moments(session))
                row |= {
                    "started_at": self.time(min(moments)),
                    "ended_at": self.time(max(moments)),
                    "outcome": labeller_records.SERVED,
                }
            if parts[unit.name]:
                row["measures"] = [{"measure": "parts", "amount": parts[unit.name]}]
            rows.append(row)
        groups: dict[str, dict[str, Any]] = {}
        for session in self.scenario.sessions:
            if session.group is None:
                continue
            group = groups.setdefault(
                session.group.key,
                asdict(session.group)
                | {"repository": session.repository, "conversations": []},
            )
            group["conversations"].append(self.conversation(session))
        records: dict[str, Any] = {
            "kinds": list(self.scenario.kinds),
            "units": rows,
            "ran": {
                self.conversation(session): key(units[name])
                for name, session in ran.items()
            },
            "groups": list(groups.values()),
        }
        if self.scenario.nesting:
            records["nesting"] = [
                {"inner": inner, "outer": outer}
                for inner, outer in self.scenario.nesting
            ]
        return records

    def vocabularies(self) -> dict[str, Any]:
        """The stub labeller's vocabularies of the scenario as a collector
        declares them to Pilot: its version, every list the record keeps and
        the nestings, its groups left out."""
        declared = labeller_records.vocabularies(self.records())
        return {
            "version": declared["version"],
            "lists": {
                name: values
                for name, values in declared["lists"].items()
                if name not in _UNKEPT
            },
            "nesting": declared["nesting"],
        }

    @cached_property
    def _threads(self) -> list[_Built]:
        built: list[_Built] = []
        for session in self.scenario.sessions:
            main, thread = self._main(session)
            built.append(main)
            spawned = dict(thread.spawned)
            for agent in session.sub_agents:
                if agent.name not in spawned:
                    raise ValueError(
                        "A sub-agent is started by a call of its main thread or of a"
                        f" sub-agent before it: none starts `{agent.name}`"
                    )
                sub_agent, started = self._sub_agent(
                    session, agent, spawned[agent.name], thread.ids
                )
                built.append(sub_agent)
                spawned |= started.spawned
        records = self.records()
        groups = {
            group["key"]: {name: group[name] for name in ("key", "name", "summary")}
            for group in labeller_records.vocabularies(records)["groups"]
        }
        for each in built:
            self._labelled(each, records, groups)
        return built

    def _labelled(
        self,
        thread: _Built,
        records: Mapping[str, Any],
        groups: Mapping[str, dict[str, Any]],
    ) -> None:
        """Give the thread's publication the stub's labelling of its file,
        labelled whole with nothing handed for its conversation, as a
        collector publishes it. The labeller is handed every Call it reads,
        a line Claude Code wrote itself among them, each in its Launch, the
        one of the Call before it where the publication holds none of its
        own; the labelling holds the labels of the publication's Calls and
        the Segments they fall in, a main thread's adopted group as its
        `group`, and the batchable condition, which the record keeps no
        place for, left out."""
        publication = thread.publication
        content = thread.files[0].content
        held = {call["message_id"] for call in publication["calls"]}
        calls = []
        launch: int | None = None
        for position, message_id in enumerate(_assistants(content), start=1):
            call: dict[str, Any] = {"id": message_id, "position": position}
            if thread.launch_of:
                launch = thread.launch_of.get(message_id, launch or 1)
                call["launch"] = launch
            calls.append(call)
        answer = labeller_labels.label(
            content,
            thread.handed | {"calls": calls},
            {"session_id": publication["session_id"], "sessions": [], "documents": []},
            frozenset(),
            records,
        )
        labels = {
            name: rows
            for name, rows in answer["labels"].items()
            if name != "transcript"
        }
        labels["calls"] = [
            {name: label for name, label in call.items() if name not in _UNKEPT}
            for call in labels["calls"]
            if call["id"] in held
        ]
        named = {call["segment"] for call in labels["calls"]}
        labels["segments"] = [
            segment for segment in labels["segments"] if segment["position"] in named
        ]
        publication["labelling"] = {
            "version": labeller_records.VERSION,
            "stamp": answer["stamp"],
            "labels": labels,
            "units": answer["units"],
            "test_suites": answer["test_suites"],
            "ci_builds": answer["ci_builds"],
        }
        for transcript in answer["labels"]["transcript"]:
            if transcript["adopted_group"] is not None:
                publication["group"] = groups[transcript["adopted_group"]]

    def _lines(self, session: Session, agent: SubAgent | None = None) -> Lines:
        entrypoint = "sdk-cli" if session.person is None else "cli"
        if agent is None:
            return Lines(self.conversation(session), session.directory, entrypoint)
        named = self.agent(session, agent)
        return Lines(
            self.conversation(session), session.directory, entrypoint, named, agent.type
        )

    def _agents(self, session: Session) -> dict[str, Spawned]:
        return {
            agent.name: Spawned(self.agent(session, agent), agent.type)
            for agent in session.sub_agents
        }

    def _thread(
        self, session: Session, lines: Lines, moments: Iterator[int]
    ) -> tuple[dict[str, Any], list[HomeFile]]:
        """What every thread of the session's says of its file and of where
        it ran, and the thread's files."""
        content = lines.content()
        modified = max(moments)
        publication = _given(
            session_id=self.conversation(session),
            file_size=len(content),
            file_modified_at=self.time(modified),
            collector={"version": COLLECTOR},
            working_directory=session.directory,
            repository=session.repository,
        )
        transcript = HomeFile(lines.path, content, self.when(modified))
        return publication, [transcript, *lines.saved]

    def _main(self, session: Session) -> tuple[_Built, _Thread]:
        lines = self._lines(session)
        thread = _Thread(self, session, _Ids(), lines, self._agents(session))
        launches: list[dict[str, Any]] = []
        ends: list[int] = []
        """The count of the thread's Calls by each Launch's end."""
        place = 0
        killed: str | None = None
        for launch in session.launches:
            version = dict(launch.versions)[CLAUDE_CODE]
            if version == killed:
                raise ValueError(
                    "A process picked up under the version of Claude Code a killed"
                    " one ran joins its Launch: it runs another version"
                )
            launches.append(self._launch(session, launch, thread, place))
            place += len(launch.prompts)
            killed = version if launch.killed else None
            ends.append(len(thread.calls))
        publication, files = self._thread(session, lines, _main_moments(session))
        publication |= _given(
            environment=session.environment,
            launches=launches,
            compactions=thread.compactions,
            calls=thread.calls,
        )
        handed = {
            "agent_id": None,
            "mode": "whole",
            "launches": [
                {"n": n, "started_at": launch["started_at"]}
                for n, launch in enumerate(launches, start=1)
            ],
        }
        launch_of = {
            call["message_id"]: next(
                n for n, end in enumerate(ends, start=1) if position <= end
            )
            for position, call in enumerate(thread.calls, start=1)
        }
        return _Built(publication, files, handed, launch_of), thread

    def _launch(
        self, session: Session, launch: Launch, thread: _Thread, before: int
    ) -> dict[str, Any]:
        """The main thread's next Launch as it is published, its lines
        written, `before` the count of the thread's Prompts before it."""
        lines = thread.lines
        versions = dict(launch.versions)
        lines.launched(
            versions[CLAUDE_CODE],
            {
                code.removeprefix(_PLUGIN): version
                for code, version in launch.versions
                if code.startswith(_PLUGIN)
            },
        )
        prompts = self._prompts(session, launch, thread, before)
        components = _components(versions, lines)
        started, ended = launch.prompts[0].at, lines.ended
        assert ended is not None
        if not launch.killed:
            lines.exited(
                self.when(started),
                self.when(max(_launch_moments(launch))),
                [
                    step
                    for prompt in launch.prompts
                    for step in prompt.steps
                    if isinstance(step, Call)
                ],
            )
        return _given(
            started_at=self.time(started),
            ended_at=ended.isoformat(),
            components=components,
            prompts=prompts,
        )

    def _prompts(
        self, session: Session, launch: Launch, thread: _Thread, before: int
    ) -> list[dict[str, Any]]:
        """The Launch's Prompts as they are published, each one's lines
        written and the steps after it read, `before` the count of the
        thread's Prompts before the Launch."""
        lines = thread.lines
        steps = [step for prompt in launch.prompts for step in prompt.steps]
        taken = 0
        thread.opening = []
        loaded = _instruction_files(iter(steps))
        if session.environment is not None and MANAGED not in dict(loaded):
            raise ValueError(
                "A process an environment hosts loads the managed instruction"
                " file: its Launch's first Call carries it"
            )
        for received, prompt in enumerate(launch.prompts):
            if prompt.steps:
                thread.back(prompt.steps[0])
            lines.prompted(
                prompt.source,
                text(prompt.characters) if prompt.message is None else prompt.message,
                self.when(prompt.at),
            )
            if thread.opening is not None:
                thread.opening.append(prompt.characters)
            if received == 0:
                lines.instructed(loaded, session.environment, self.when(prompt.at))
            for followed, step in enumerate(prompt.steps):
                if followed:
                    thread.back(step)
                taken += 1
                thread.read(step, before + received + 1, steps[taken:])
            if prompt.hooks:
                last = max((prompt.at, *_moments(prompt.steps)))
                lines.hooked(prompt.hooks, self.when(last))
        return [self._prompt(prompt) for prompt in launch.prompts]

    def _prompt(self, prompt: Prompt) -> dict[str, Any]:
        """A Prompt as it is published."""
        return _given(
            received_at=self.time(prompt.at),
            source=prompt.source,
            characters=prompt.characters,
            hook_runs=[
                {
                    "command": hook.command,
                    "duration_ms": hook.took_ms,
                    "failed": hook.failed,
                    "prevented_end": hook.held,
                }
                for hook in prompt.hooks
            ],
        )

    def _sub_agent(
        self, session: Session, agent: SubAgent, spawning: _Spawning, ids: _Ids
    ) -> tuple[_Built, _Thread]:
        """The sub-agent's thread, named for the tool call that started it,
        and its record; its ids counted on with `ids`, the conversation's."""
        lines = self._lines(session, agent)
        lines.version = spawning.version
        lines.plugins = spawning.plugins
        lines.tasked(_TASK, self.when(spawning.at))
        lines.instructed(
            _instruction_files(iter(agent.steps)),
            session.environment,
            self.when(spawning.at),
        )
        named = self.agent(session, agent)
        thread = _Thread(
            self, session, ids, lines, self._agents(session), named, spawning.depth + 1
        )
        thread.opening = [len(_TASK)]
        for taken, step in enumerate(agent.steps, start=1):
            thread.back(step)
            thread.read(step, None, agent.steps[taken:])
        publication, (transcript, *saved) = self._thread(
            session, lines, _moments(agent.steps)
        )
        description = spawning.tool_call.get("first_argument")
        record = lines.recorded(
            agent.type,
            description,
            spawning.tool_call["tool_use_id"],
            spawning.agent,
            spawning.depth + 1,
            self.when(spawning.at),
        )
        publication |= _given(
            agent_id=named,
            agent_type=agent.type,
            description=description,
            spawned_by=spawning.tool_call["tool_use_id"],
            compactions=thread.compactions,
            calls=thread.calls,
        )
        handed = {"agent_id": named, "agent_type": agent.type, "mode": "whole"}
        built = _Built(publication, [transcript, record, *saved], handed, {})
        return built, thread
