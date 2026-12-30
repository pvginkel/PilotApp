"""The scenario as transcript files (F122.3): each thread a file in Claude
Code's line shapes, in a home laid out as the fleet's is, and each
publication what its file says: read back off the lines here, a thread's
ids and place, its Launches, Prompts and their Hook Runs, its Calls and Tool
Calls with their denials, its Compactions, each Call's place on the chain
and when it was sent, the Events, and each Call's context parts are the
publication's."""

import json
import posixpath
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from scenario_transcript_support import (
    COUNTING,
    UNTIL,
    _blocks,
    _is_boundary,
    _killed,
    _lines,
    _resumed,
    _shaped,
    _transcripts,
)

from pilot_scenario import SCENARIO, Builder, HomeFile, Scenario, labeller_records
from pilot_scenario.script import (
    Call,
    Launch,
    Prompt,
    Session,
    SubAgent,
    Tokens,
    ToolUse,
)
from pilot_scenario.transcript import INTERRUPTION, SYNTHETIC, folder

HALVING = "8766dbc8-267a-5322-9a1d-cc49ad56eedd"


GEARS = "037915e7-de88-5550-9746-3e7a4472413a"


SAVED = re.compile(
    r"<persisted-output>\nOutput too large \([\d.]+KB\)\. Full output saved to: (\S+)\n"
)


SAVED_STATED = re.compile(
    r"Error: result \(([\d,]+) characters\) exceeds maximum allowed tokens\."
    r" Output has been saved to (\S+)\.\n"
)


FACTS = {
    "session_id",
    "agent_id",
    "file_size",
    "file_modified_at",
    "working_directory",
    "environment",
    "agent_type",
    "description",
    "spawned_by",
    "compactions",
}


"""What a publication says of its thread that its file's name, size, time,
lines and record say."""


LAUNCH_FACTS = ("started_at", "ended_at", "components", "prompts")


CALL_FACTS = (
    "message_id",
    "prompt",
    "predecessor",
    "compaction",
    "sent_at",
    "completed_at",
    "model",
    "requested_model",
    "effort",
    "stop_reason",
    "thinking_tokens",
    "attributed_skill",
    "attributed_plugin",
    "tokens",
    "events",
)


TOOL_CALL_FACTS = (
    "tool_use_id",
    "tool",
    "mcp_server",
    "first_argument",
    "requested_at",
    "returned_at",
    "failed",
    "exit_code",
    "interrupted",
    "denial_kind",
    "result_characters",
    "saved_characters",
    "commits",
    "file_edits",
)


DENIALS = {"permission-rule": "rule", "user-rejected": "person"}


"""A Denial Kind by the `toolDenialKind` a result's line names."""


CHECKOUT = re.compile(r"/work/(?P<repository>[^/]+)")


"""A checkout of the scenario's world, by its folder."""


COMMITTED = re.compile(r"^\[main (?P<sha>[0-9a-f]+)\] (?P<subject>.+)$", re.MULTILINE)


"""The line a command's output shows a commit it made as."""


def _time(line: dict[str, Any]) -> str:
    """A line's time as a publication writes one."""
    return datetime.fromisoformat(line["timestamp"]).isoformat()


def _tool_call(
    asked: dict[str, Any],
    requested: dict[str, Any],
    result: dict[str, Any] | None,
    home: dict[str, HomeFile],
) -> dict[str, Any]:
    """A Tool Call read off its request's block and line and its result's
    line."""
    read: dict[str, Any] = {
        "tool_use_id": asked["id"],
        "tool": asked["name"],
        "requested_at": _time(requested),
        "failed": False,
        "interrupted": False,
    }
    if asked["name"].startswith("mcp__"):
        read["mcp_server"] = asked["name"].split("__")[1]
    if asked["input"]:
        given = asked["input"]
        read["first_argument"] = (
            given["description"]
            if asked["name"] == "Agent"
            else next(iter(given.values()))
        )
    if result is None:
        return read
    (block,) = _blocks(result, "tool_result")
    said = block["content"]
    if isinstance(said, list):
        said = "".join(part["text"] for part in said)
    record = result["toolUseResult"]
    read |= {
        "returned_at": _time(result),
        "failed": block.get("is_error", False),
        "result_characters": len(said),
    }
    if said.startswith(f"PreToolUse:{asked['name']} hook error:"):
        read["denial_kind"] = "hook"
    elif "toolDenialKind" in result:
        read["denial_kind"] = DENIALS[result["toolDenialKind"]]
    if asked["name"] == "Bash":
        exited = re.match(r"Exit code (-?\d+)", said) if read["failed"] else None
        if exited is not None:
            read["exit_code"] = int(exited.group(1))
        elif not read["failed"]:
            read["interrupted"] = record["interrupted"]
    if (saved := SAVED.match(said)) is not None:
        on_disk = home[saved.group(1).split("/.claude/")[1]]
        read["saved_characters"] = len(on_disk.content.decode())
    elif (stated := SAVED_STATED.match(said)) is not None:
        read["saved_characters"] = int(stated.group(1).replace(",", ""))
    if not read["failed"]:
        read |= _changed(asked, requested["cwd"], said, record)
    return read


def _changed(
    asked: dict[str, Any], directory: str, said: str, record: Any
) -> dict[str, Any]:
    """What a successful call of the `asked` block, its line in `directory`,
    changed of the checkout that holds it: the commits its output shows, and
    the lines its record shows an edit changed of a file."""
    held = CHECKOUT.match(directory)
    if held is None:
        return {}
    repository = held["repository"]
    if asked["name"] == "Bash":
        commits = [
            {"repository": repository, "subject": made["subject"], "sha": made["sha"]}
            for made in COMMITTED.finditer(said)
        ]
        return {"commits": commits} if commits else {}
    if asked["name"] not in ("Edit", "Write"):
        return {}
    path = posixpath.join(directory, asked["input"]["file_path"])
    if record.get("type") == "create":
        added, removed = record["content"].count("\n"), 0
    else:
        lines = [line for hunk in record["structuredPatch"] for line in hunk["lines"]]
        added = sum(line.startswith("+") for line in lines)
        removed = sum(line.startswith("-") for line in lines)
    edited = {
        "repository": repository,
        "path": posixpath.relpath(path, held[0]),
        "lines_added": added,
        "lines_removed": removed,
    }
    return {"file_edits": [edited]}


def _chain(
    line: dict[str, Any], lines: list[dict[str, Any]]
) -> tuple[str | None, int | None]:
    """The Call the chain reaches from the line, by its `message.id`, and
    the compaction it crosses on the way, by its place among the file's: up
    each line's `parentUuid` and a boundary's `logicalParentUuid`."""
    named = {each["uuid"]: each for each in lines if "uuid" in each}
    boundaries = [each["uuid"] for each in lines if _is_boundary(each)]
    crossed = None
    while True:
        boundary = _is_boundary(line)
        if boundary and crossed is None:
            crossed = boundaries.index(line["uuid"]) + 1
        follows = line["logicalParentUuid" if boundary else "parentUuid"]
        if follows is None:
            return None, crossed
        line = named[follows]
        if line["type"] == "assistant" and line["message"]["model"] != SYNTHETIC:
            return line["message"]["id"], crossed


def _read(file: HomeFile, home: dict[str, HomeFile]) -> dict[str, Any]:
    """The facts of a thread as its file says them, in a publication's
    words: an independent reading, with none of the builder's code."""
    filed = re.fullmatch(
        r"projects/([^/]+)/([0-9a-f-]{36})(?:/subagents/agent-([0-9a-f]+))?\.jsonl",
        file.path,
    )
    assert filed is not None
    lines = _lines(file)
    read: dict[str, Any] = {
        "session_id": filed.group(2),
        "file_size": len(file.content),
        "file_modified_at": file.modified_at.isoformat(),
        "working_directory": next(line["cwd"] for line in lines if "cwd" in line),
    }
    assert filed.group(1) == folder(read["working_directory"])
    main = filed.group(3) is None
    if not main:
        read["agent_id"] = filed.group(3)
        assert {line["agentId"] for line in lines if "uuid" in line} == {
            read["agent_id"]
        }
        record = json.loads(
            home[file.path.removesuffix(".jsonl") + ".meta.json"].content
        )
        read["agent_type"] = record["agentType"]
        read["description"] = record["description"]
        read["spawned_by"] = record["toolUseId"]
    results = {
        block["tool_use_id"]: line
        for line in lines
        for block in _blocks(line, "tool_result")
    }
    requests = {line["id"]: line for line in lines if line["type"] == "api-request"}
    shapes = {
        line["shapeHash"]: line["shape"]
        for line in lines
        if line["type"] == "api-request-shape"
    }
    opening: dict[str, list[Any]] | None = None if main else {"files": [], "tasks": []}
    """What the first Call of the Launch open, or of a sub-agent's thread,
    carries, as the lines so far say: none once it began."""
    injected: list[dict[str, Any]] = []
    """The parts the lines since the last Call's first line, or the Launch's
    start, injected."""
    skills = {
        block["id"]: block["input"]["skill"]
        for line in lines
        for block in _blocks(line, "tool_use")
        if block["name"] == "Skill"
    }
    """The skill each `Skill` call asked for, by its id."""
    launches: list[dict[str, Any]] = []
    timed: list[list[tuple[str, str | None]]] = []
    """Each Launch's lines that carry a time: the time, and Claude Code's
    version where the line names one."""
    plugged: list[dict[str, str]] = []
    """The version of each plugin a skill's body of each Launch's names."""
    calls: dict[str, dict[str, Any]] = {}
    exited, prompts, enqueued = True, 0, None
    early: list[dict[str, Any]] = []
    """The Events before the first Call, which it marks."""
    failing: dict[str, set[str]] = {}
    """The Stop hooks' commands that reported an error, by their run's
    `toolUseID`."""

    def occurred(kind: str, is_error: bool, line: dict[str, Any], status: Any) -> None:
        """An Event, on the last Call begun before it, else the first."""
        event = {"kind": kind, "is_error": is_error, "at": _time(line)}
        if status is not None:
            event["detail"] = str(status)
        marks = list(calls.values())[-1] if calls else None
        (early if marks is None else marks.setdefault("events", [])).append(event)

    for line in lines:
        if line["type"] == "cost-state":
            exited = True
        if "timestamp" not in line:
            continue
        if main and not exited:
            own = next((named for _, named in timed[-1] if named), None)
            if own is not None and line.get("version") not in (None, own):
                unnamed = 0
                while timed[-1][-1 - unnamed][1] is None:
                    unnamed += 1
                timed.append(timed[-1][len(timed[-1]) - unnamed :])
                del timed[-2][len(timed[-2]) - unnamed :]
                launches.append({"prompts": []})
                plugged.append({})
                opening = {"files": [], "tasks": []}
                injected = []
        if main and exited:
            launches.append({"prompts": []})
            timed.append([])
            plugged.append({})
            exited = False
            opening = {"files": [], "tasks": []}
            injected = []
        if main:
            timed[-1].append((_time(line), line.get("version")))
        if line["type"] == "queue-operation" and line["operation"] == "enqueue":
            enqueued = line
        elif line["type"] == "attachment":
            attached = line["attachment"]
            if attached["type"] == "hook_non_blocking_error":
                assert main and attached["hookEvent"] == "Stop"
                failing.setdefault(attached["toolUseID"], set()).add(
                    attached["command"]
                )
                continue
            if attached["type"] == "nested_memory":
                loaded = attached["content"]["content"]
                assert line["rendered"] == [
                    {"content": f"Contents of {attached['path']}:\n\n{loaded}"}
                ]
                injected.append(
                    {
                        "kind": "instruction_file",
                        "name": attached["path"],
                        "characters": len(loaded),
                    }
                )
                continue
            if attached["type"] != "instructions":
                (shown,) = line["rendered"]
                injected.append(
                    {
                        "kind": "reminder",
                        "name": attached["type"],
                        "characters": len(shown["content"]),
                    }
                )
                continue
            assert opening is not None
            opening["files"] += [
                {
                    "kind": "instruction_file",
                    "name": instructions["path"],
                    "characters": len(instructions["content"]),
                }
                for instructions in attached["files"]
            ]
            for instructions in attached["files"]:
                named = re.match(r"# Environment: (\S+)\n", instructions["content"])
                if main and instructions["type"] == "Managed" and named is not None:
                    read.setdefault("environment", named.group(1))
        elif line["type"] == "system" and line["subtype"] == "api_error":
            occurred("api_retry", True, line, line["error"].get("status"))
        elif line["type"] == "system" and line["subtype"] == "stop_hook_summary":
            failed = failing.pop(line["toolUseID"], set())
            launches[-1]["prompts"][-1]["hook_runs"] = [
                {
                    "command": hook["command"],
                    "duration_ms": hook["durationMs"],
                    "failed": hook["command"] in failed,
                    "prevented_end": line["preventedContinuation"],
                }
                for hook in line["hookInfos"]
            ]
        elif line["type"] == "assistant" and line["message"]["model"] == SYNTHETIC:
            assert line["isApiErrorMessage"]
            occurred("api_error", True, line, line["apiErrorStatus"])
        elif [block["text"] for block in _blocks(line, "text")] == [INTERRUPTION]:
            occurred("interrupt", False, line, None)
        elif line["type"] == "user" and line.get("isCompactSummary"):
            said = line["message"]["content"]
            injected.append({"kind": "compact_summary", "characters": len(said)})
        elif line["type"] == "user" and line.get("isMeta"):
            (said,) = _blocks(line, "text")
            assert said["text"].startswith("Base directory for this skill: ")
            base = (
                said["text"]
                .split("\n")[0]
                .removeprefix("Base directory for this skill: ")
            )
            if main and "/plugins/cache/" in base:
                _, plugin, version, *_ = base.split("/plugins/cache/")[1].split("/")
                plugged[-1].setdefault(plugin, version)
            injected.append(
                {
                    "kind": "skill_body",
                    "name": skills[line["sourceToolUseID"]],
                    "characters": len(said["text"]),
                }
            )
        elif line["type"] == "user" and main and "promptSource" in line:
            said = line["message"]["content"]
            if enqueued is not None:
                assert enqueued["content"] == said
            prompts += 1
            if opening is not None:
                opening["tasks"].append(len(said))
            launches[-1]["prompts"].append(
                {
                    "received_at": _time(enqueued or line),
                    "source": line["promptSource"],
                    "characters": len(said),
                }
            )
            enqueued = None
        elif (
            line["type"] == "user"
            and not main
            and isinstance(line["message"]["content"], str)
            and opening is not None
        ):
            opening["tasks"].append(len(line["message"]["content"]))
        elif _is_boundary(line):
            made = line["compactMetadata"]
            facts = {
                "at": _time(line),
                "trigger": made["trigger"],
                "tokens_before": made["preTokens"],
                "tokens_after": made.get("postTokens"),
                "duration_ms": made.get("durationMs"),
            }
            read.setdefault("compactions", []).append(
                {name: fact for name, fact in facts.items() if fact is not None}
            )
        elif line["type"] == "assistant":
            message = line["message"]
            if message["id"] not in calls:
                call = {"message_id": message["id"], "tool_calls": []}
                predecessor, compaction = _chain(line, lines)
                if predecessor is not None:
                    call["predecessor"] = predecessor
                if compaction is not None:
                    call["compaction"] = compaction
                if "requestRef" in line:
                    call["sent_at"] = _time(requests[line["requestRef"]])
                if main:
                    call["prompt"] = prompts
                if early:
                    call["events"], early = early, []
                parts = injected
                if opening is not None:
                    parts = (
                        _shaped(shapes[requests[line["requestRef"]]["shapeHash"]])
                        if "requestRef" in line
                        else []
                    )
                    parts += opening["files"] + injected
                    parts += [
                        {"kind": "prompt", "characters": characters}
                        for characters in opening["tasks"]
                    ]
                    opening = None
                if parts:
                    call["context_parts"] = parts
                injected = []
                calls[message["id"]] = call
            call = calls[message["id"]]
            spent = message["usage"]
            written = spent["cache_creation"]
            assert spent["cache_creation_input_tokens"] == sum(written.values())
            counted = {
                "input": spent["input_tokens"],
                "cache_write_5m": written["ephemeral_5m_input_tokens"],
                "cache_write_1h": written["ephemeral_1h_input_tokens"],
                "cache_read": spent["cache_read_input_tokens"],
                "output": spent["output_tokens"],
            }
            call |= {
                "completed_at": _time(line),
                "model": message["model"],
                "tokens": {kind: tokens for kind, tokens in counted.items() if tokens},
            }
            for fact, key in (
                ("effort", "effort"),
                ("attributed_skill", "attributionSkill"),
                ("attributed_plugin", "attributionPlugin"),
            ):
                if key in line:
                    call[fact] = line[key]
            asked = [block["from"]["model"] for block in _blocks(line, "fallback")]
            if asked:
                call["requested_model"] = asked[0]
            elif line["requestedModel"] != message["model"]:
                call.setdefault("requested_model", line["requestedModel"])
            if "output_tokens_details" in spent:
                call["thinking_tokens"] = spent["output_tokens_details"][
                    "thinking_tokens"
                ]
            if message["stop_reason"] not in (None, "end_turn", "tool_use"):
                call["stop_reason"] = message["stop_reason"]
            call["tool_calls"] += [
                _tool_call(asked, line, results.get(asked["id"]), home)
                for asked in _blocks(line, "tool_use")
            ]
    for launch, written, plugins in zip(launches, timed, plugged, strict=True):
        launch["started_at"], launch["ended_at"] = written[0][0], written[-1][0]
        launch["components"] = [
            {
                "component": "claude-code",
                "version": next(named for _, named in written if named),
            },
            *(
                {"component": f"plugin:{plugin}", "version": version}
                for plugin, version in plugins.items()
            ),
        ]
    if main:
        read["launches"] = [
            {name: launch[name] for name in LAUNCH_FACTS} for launch in launches
        ]
    read["calls"] = list(calls.values())
    return read


def _facts(publication: dict[str, Any]) -> dict[str, Any]:
    """A publication cut to the facts its file's lines carry."""
    cut = {name: fact for name, fact in publication.items() if name in FACTS}
    if "launches" in publication:
        cut["launches"] = publication["launches"]
    cut["calls"] = []
    for call in publication["calls"]:
        facts = {name: call[name] for name in CALL_FACTS if name in call}
        facts["tool_calls"] = [
            {name: asked[name] for name in TOOL_CALL_FACTS if name in asked}
            for asked in call.get("tool_calls", [])
        ]
        if "context_parts" in call:
            facts["context_parts"] = call["context_parts"]
        cut["calls"].append(facts)
    return cut


def _nested() -> Scenario:
    """A thread whose sub-agent starts one of its own: the main thread's
    call starts `tracing`, and a call of `tracing`'s starts `counting`."""
    tracing = SubAgent(
        name="tracing",
        type="general-purpose",
        steps=(
            Call(
                at=8,
                tokens=Tokens(input=40, output=6),
                tools=(
                    ToolUse(
                        "Agent",
                        "Count the spokes",
                        took=10,
                        characters=90,
                        spawns="counting",
                    ),
                ),
            ),
        ),
    )
    counting = SubAgent(
        name="counting",
        type="Explore",
        steps=(Call(at=12, tokens=Tokens(input=30, output=2)),),
    )
    agent = ToolUse(
        "Agent", "Trace the chain", took=30, characters=200, spawns="tracing"
    )
    first = Prompt(
        at=0,
        source="typed",
        characters=20,
        steps=(Call(at=4, tokens=Tokens(input=20, output=5), tools=(agent,)),),
    )
    return Scenario(
        name="nested",
        people=("ada",),
        projects=(),
        kinds=(),
        units=(),
        sessions=(
            Session(
                name="nested",
                directory="/tmp/rides",
                person="ada",
                launches=(
                    Launch(versions=(("claude-code", "2.1.317"),), prompts=(first,)),
                ),
                sub_agents=(tracing, counting),
            ),
        ),
    )


class TestTheHome:
    def test_a_thread_is_a_file_where_claude_code_files_it(self) -> None:
        assert [file.path for file in Builder(SCENARIO, UNTIL).files()] == [
            f"projects/-work-RecipeBox/{HALVING}.jsonl",
            f"projects/-work-RecipeBox/{HALVING}/tool-results"
            "/mcp-pantry-list_recipes-toolu_0004.txt",
            f"projects/-work-RecipeBox/{HALVING}/subagents/agent-{COUNTING}.jsonl",
            f"projects/-work-RecipeBox/{HALVING}/subagents/agent-{COUNTING}.meta.json",
            f"projects/-work-RecipeBox/{HALVING}/tool-results/toolu_0010.txt",
            f"projects/-work-BikeLog/{GEARS}.jsonl",
        ]

    def test_the_files_are_written_under_a_home_at_their_times(
        self, tmp_path: Path
    ) -> None:
        builder = Builder(SCENARIO, UNTIL)

        builder.write(tmp_path)

        written = sorted(
            str(path.relative_to(tmp_path))
            for path in tmp_path.rglob("*")
            if path.is_file()
        )
        assert written == sorted(
            [
                *(file.path for file in builder.files()),
                f"plugins/data/{labeller_records.DATA}/{labeller_records.RECORDS}",
            ]
        )
        for file in builder.files():
            on_disk = tmp_path / file.path
            assert on_disk.read_bytes() == file.content
            assert on_disk.stat().st_mtime_ns == (
                (file.modified_at - datetime.fromtimestamp(0, UTC))
                // timedelta(microseconds=1)
                * 1000
            )

    def test_a_second_build_writes_the_same_files_but_for_their_times(self) -> None:
        first = Builder(SCENARIO, UNTIL).files()
        later = Builder(SCENARIO, UNTIL + timedelta(days=3)).files()

        assert [(file.path, len(file.content)) for file in first] == [
            (file.path, len(file.content)) for file in later
        ]
        assert first[0].content != later[0].content
        assert first[1].content == later[1].content

    def test_a_sub_agents_record_lies_beside_its_file(self) -> None:
        home = {file.path: file for file in Builder(_nested(), UNTIL).files()}
        records = {
            path: json.loads(file.content)
            for path, file in home.items()
            if path.endswith(".meta.json")
        }
        tracing, counting = (
            path.removesuffix(".jsonl").rsplit("agent-", 1)[1]
            for path in home
            if "/subagents/" in path and path.endswith(".jsonl")
        )

        assert list(records.values()) == [
            {
                "agentType": "general-purpose",
                "description": "Trace the chain",
                "toolUseId": "toolu_0001",
                "spawnDepth": 1,
            },
            {
                "agentType": "Explore",
                "description": "Count the spokes",
                "toolUseId": "toolu_0002",
                "parentAgentId": tracing,
                "spawnDepth": 2,
            },
        ]
        assert [path.rsplit("agent-", 1)[1] for path in records] == [
            f"{tracing}.meta.json",
            f"{counting}.meta.json",
        ]

    def test_a_file_is_json_lines_each_an_object(self) -> None:
        for file in _transcripts(Builder(SCENARIO, UNTIL)):
            assert file.content.endswith(b"\n")
            assert all(isinstance(line, dict) for line in _lines(file))


class TestAPublicationIsWhatItsFileSays:
    @pytest.mark.parametrize(
        "scenario",
        [SCENARIO, _resumed(), _killed(), _nested()],
        ids=[
            "the scenario",
            "a resumed thread",
            "a killed process's thread",
            "a nested sub-agent",
        ],
    )
    def test_each_thread_read_off_its_lines_is_its_publication(
        self, scenario: Scenario
    ) -> None:
        builder = Builder(scenario, UNTIL)
        home = {file.path: file for file in builder.files()}
        transcripts = _transcripts(builder)

        assert len(transcripts) == len(builder.publications())
        for file, publication in zip(transcripts, builder.publications(), strict=True):
            assert _read(file, home) == _facts(publication)

    def test_the_scenarios_threads_carry_each_fact_a_file_says(self) -> None:
        """The reading above proves nothing of a fact no thread has."""
        tool_calls = [
            tool_call
            for publication in Builder(SCENARIO, UNTIL).publications()
            for call in publication["calls"]
            for tool_call in call.get("tool_calls", [])
        ]

        publications = Builder(SCENARIO, UNTIL).publications()
        (resumed,) = Builder(_resumed(), UNTIL).publications()
        calls = [call for publication in publications for call in publication["calls"]]
        assert [
            sorted(made)
            for publication in [*publications, resumed]
            for made in publication.get("compactions", [])
        ] == [
            ["at", "duration_ms", "tokens_after", "tokens_before", "trigger"],
            ["at", "tokens_before", "trigger"],
        ]
        assert sum("compaction" in call for call in calls) == 1
        assert all("sent_at" in call for call in calls)
        assert sorted(
            (asked["tool"], edited["lines_added"], edited["lines_removed"])
            for call in calls
            for asked in call.get("tool_calls", [])
            for edited in asked.get("file_edits", [])
        ) == [("Edit", 4, 4), ("Write", 6, 0)]
        assert [
            made
            for call in calls
            for asked in call.get("tool_calls", [])
            for made in asked.get("commits", [])
        ] == [
            {"repository": "RecipeBox", "subject": "Halve the stew", "sha": "4be1d2c"}
        ]
        for chosen in (
            "requested_model",
            "effort",
            "stop_reason",
            "thinking_tokens",
            "attributed_skill",
            "attributed_plugin",
        ):
            assert any(chosen in call for call in calls)
        assert not any("sent_at" in call for call in resumed["calls"])
        assert sorted(
            event["kind"]
            for call in [*calls, *resumed["calls"]]
            for event in call.get("events", [])
        ) == ["api_error", "api_retry", "interrupt"]
        assert [call.get("predecessor") for call in resumed["calls"]] == [
            None,
            "msg_0001",
            "msg_0001",
            "msg_0003",
        ]
        assert {call["tool"] for call in tool_calls} >= {"Bash", "Read", "Agent"}
        assert any(call.get("mcp_server") for call in tool_calls)
        assert any(call["failed"] and call.get("exit_code") for call in tool_calls)
        assert any(call["interrupted"] for call in tool_calls)
        assert sorted(
            call["denial_kind"] for call in tool_calls if "denial_kind" in call
        ) == [
            "hook",
            "person",
            "rule",
        ]
        runs = [
            run
            for publication in publications
            for launch in publication.get("launches", [])
            for prompt in launch["prompts"]
            for run in prompt.get("hook_runs", [])
        ]
        assert {run["failed"] for run in runs} == {True, False}
        assert any(
            len(prompt.get("hook_runs", [])) > 1
            for publication in publications
            for launch in publication.get("launches", [])
            for prompt in launch["prompts"]
        )
        assert sorted(
            (call["tool"], call["saved_characters"])
            for call in tool_calls
            if "saved_characters" in call
        ) == [("Bash", 33_180), ("mcp__pantry__list_recipes", 48_300)]

    def test_a_saved_outputs_file_holds_the_characters_its_call_names(self) -> None:
        home = {file.path: file for file in Builder(SCENARIO, UNTIL).files()}
        stated = f"projects/-work-RecipeBox/{HALVING}/tool-results"

        assert len(home[f"{stated}/toolu_0010.txt"].content) == 33_180
        assert (
            len(home[f"{stated}/mcp-pantry-list_recipes-toolu_0004.txt"].content)
            == 48_300
        )

    def test_a_thread_under_no_checkout_and_no_environment_names_neither(
        self,
    ) -> None:
        builder = Builder(_resumed(), UNTIL)
        (file,) = builder.files()
        (publication,) = builder.publications()

        assert file.path.startswith("projects/-tmp-rides/")
        assert "environment" not in publication
        assert "repository" not in publication
        assert b"# Environment:" not in file.content
