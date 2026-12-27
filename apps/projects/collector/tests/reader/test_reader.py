"""A transcript's file read into its whole publication: the scenario's
files read as the builder's publications, and each rule of the reading on a
file built for it."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema
from pilot_scenario import COLLECTOR, SCENARIO, TALLY, Builder, Scenario
from pilot_scenario.script import (
    Call,
    Launch,
    Occurrence,
    Prompt,
    Session,
    SubAgent,
    Tokens,
    ToolUse,
)

from pilot_collector import VERSION
from pilot_collector.home import transcript
from pilot_collector.reader import UnreadableError, read
from tests import support
from tests.reader.support import FORKED, SETTINGS, SPAWNING, _forked, _read, _tool_calls
from tests.support import (
    AGENT,
    DIRECTORY,
    SESSION,
    Line,
    answering,
    assistant,
    beside,
    chained,
    cost,
    filed,
    instructions,
    linked,
    loaded,
    moment,
    queue,
    recorded,
    result,
    retried,
    typed,
    user,
    words,
)

UNTIL = datetime(2026, 11, 12, 9, 30, 0, 250_000, tzinfo=UTC)


OPENING = ("system_prompt", "tool_schemas", "instruction_file", "prompt")


"""The Context Part Kinds a Launch's first Call carries that no later Call
does."""


def _resumed() -> Scenario:
    """A thread two processes wrote, in a directory under no checkout,
    hosted by no environment: the first was killed after the person
    interrupted its last response, and the second, under a later version,
    took a queued prompt and went back to the first's Call, whose request
    then failed for good."""
    first = Prompt(
        at=0,
        source="typed",
        characters=24,
        steps=(
            Call(at=6, name="the first", tokens=Tokens(input=12, output=7)),
            Call(
                at=9,
                tokens=Tokens(cache_read=30, output=2),
                occurred=(Occurrence(10, "interrupt"),),
            ),
        ),
    )
    second = Prompt(
        at=44,
        source="queued",
        characters=15,
        steps=(
            Call(
                at=52,
                back_to="the first",
                tokens=Tokens(output=4),
                occurred=(Occurrence(53, "api_error", detail="500"),),
            ),
        ),
    )
    return Scenario(
        name="a resumed thread",
        people=("cleo",),
        projects=(),
        kinds=(),
        units=(),
        sessions=(
            Session(
                name="resumed",
                directory="/tmp/looms",
                person="cleo",
                launches=(
                    Launch(
                        versions=(("claude-code", "2.1.317"),),
                        prompts=(first,),
                        killed=True,
                    ),
                    Launch(versions=(("claude-code", "2.1.318"),), prompts=(second,)),
                ),
            ),
        ),
    )


def _nested() -> Scenario:
    """A thread whose sub-agent starts one of its own: the main thread's
    call starts `tracing`, and a call of `tracing`'s starts `counting`."""
    agent = ToolUse(
        "Agent", "Trace the warp", took=30, characters=200, spawns="tracing"
    )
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
                        "Count the heddles",
                        took=10,
                        characters=90,
                        spawns="counting",
                    ),
                ),
            ),
            Call(at=22, tokens=Tokens(cache_read=40, output=3)),
        ),
    )
    counting = SubAgent(
        name="counting",
        type="Explore",
        steps=(Call(at=12, tokens=Tokens(input=30, output=2)),),
    )
    first = Prompt(
        at=0,
        source="typed",
        characters=30,
        steps=(
            Call(at=4, tokens=Tokens(input=20, output=5), tools=(agent,)),
            Call(at=40, tokens=Tokens(cache_read=20, output=3)),
        ),
    )
    return Scenario(
        name="a nested sub-agent",
        people=("cleo",),
        projects=(),
        kinds=(),
        units=(),
        sessions=(
            Session(
                name="nested",
                directory="/tmp/looms",
                person="cleo",
                launches=(
                    Launch(versions=(("claude-code", "2.1.317"),), prompts=(first,)),
                ),
                sub_agents=(tracing, counting),
            ),
        ),
    )


def _cut(publication: dict[str, Any]) -> dict[str, Any]:
    """A publication of the builder's but for the labeller's `group` and
    `labelling`, which the reader reads none of."""
    return {
        name: fact
        for name, fact in publication.items()
        if name not in ("group", "labelling")
    }


class TestTheScenario:
    @pytest.mark.parametrize(
        "scenario",
        [SCENARIO, TALLY, _resumed(), _nested()],
        ids=["the scenario", "the tally", "a resumed thread", "a nested sub-agent"],
    )
    def test_each_file_reads_as_the_builders_publication(
        self, scenario: Scenario, tmp_path: Path
    ) -> None:
        builder = Builder(scenario, UNTIL)
        builder.write(tmp_path)
        projects = tmp_path / "projects"
        files = [file for file in builder.files() if file.path.endswith(".jsonl")]

        assert len(files) == len(builder.publications())
        for file, publication in zip(files, builder.publications(), strict=True):
            named = transcript(projects, tmp_path / file.path)
            assert named is not None
            expected = PublicationSchema.model_validate(_cut(publication))
            assert (
                read(named, SETTINGS).publication.model_dump() == expected.model_dump()
            )

    def test_the_scenario_has_each_fact_the_reading_is_proved_on(self) -> None:
        """The reading above proves nothing of a fact no thread has."""
        publications = Builder(SCENARIO, UNTIL).publications()
        resumed = Builder(_resumed(), UNTIL).publications()
        prompts = [
            prompt
            for publication in publications
            for launch in publication.get("launches", [])
            for prompt in launch["prompts"]
        ]
        tokens = {
            kind
            for publication in publications
            for call in publication["calls"]
            for kind in call["tokens"]
        }

        assert any("agent_id" in publication for publication in publications)
        for publication in publications:
            if "agent_id" in publication:
                assert {"agent_type", "description", "spawned_by"} <= set(publication)
        nested = Builder(_nested(), UNTIL).publications()
        holders = {
            asked["tool_use_id"]: publication.get("agent_id")
            for publication in nested
            for call in publication["calls"]
            for asked in call.get("tool_calls", [])
        }
        assert [
            holders[publication["spawned_by"]] is None
            for publication in nested
            if "agent_id" in publication
        ] == [True, False]
        assert {prompt["source"] for prompt in prompts} >= {"sdk", "typed"}
        assert tokens == {
            "input",
            "cache_write_5m",
            "cache_write_1h",
            "cache_read",
            "output",
        }
        assert all("environment" in one for one in publications if "launches" in one)
        tool_calls = [
            asked
            for publication in publications
            for call in publication["calls"]
            for asked in call.get("tool_calls", [])
        ]
        assert {asked["tool"] for asked in tool_calls} >= {"Bash", "Edit", "Agent"}
        assert {asked["tool"] for asked in tool_calls if "file_edits" in asked} == {
            "Edit",
            "Write",
        }
        assert [
            made["sha"] for asked in tool_calls for made in asked.get("commits", [])
        ] == ["4be1d2c"]
        assert any("mcp_server" in asked for asked in tool_calls)
        assert any(asked.get("exit_code") for asked in tool_calls)
        assert any(asked["interrupted"] for asked in tool_calls)
        assert sum("saved_characters" in asked for asked in tool_calls) == 2
        assert any(
            "agent_id" in publication and call.get("tool_calls")
            for publication in publications
            for call in publication["calls"]
        )
        assert len(resumed[0]["launches"]) == 2
        assert _resumed().sessions[0].launches[0].killed
        assert {
            used["component"]
            for publication in publications
            for launch in publication.get("launches", [])
            for used in launch["components"]
        } == {"claude-code", "plugin:pantry"}
        assert "environment" not in resumed[0] and "repository" not in resumed[0]
        (compaction,) = [
            compaction
            for publication in publications
            for compaction in publication.get("compactions", [])
        ]
        assert {"tokens_after", "duration_ms"} <= set(compaction)
        assert all(
            "sent_at" in call
            for publication in publications
            for call in publication["calls"]
        )
        assert not any("sent_at" in call for call in resumed[0]["calls"])
        for threads in (publications, resumed):
            calls = [thread["calls"] for thread in threads]
            assert any("predecessor" not in thread[0] for thread in calls)
            assert any(
                later["predecessor"] != earlier["message_id"]
                for thread in calls
                for earlier, later in zip(thread, thread[1:], strict=False)
            )
        assert [
            call["predecessor"]
            for publication in publications
            for call in publication["calls"]
            if "compaction" in call
        ] == ["msg_0004"]
        calls = [call for publication in publications for call in publication["calls"]]
        assert [call["requested_model"] for call in calls if "requested_model" in call]
        assert [call["stop_reason"] for call in calls if "stop_reason" in call]
        for chosen in ("effort", "thinking_tokens", "attributed_skill"):
            assert any(chosen in call for call in calls)
            assert not all(chosen in call for call in calls)
        assert any("attributed_plugin" in call for call in calls)
        assert {call["miss_cause"] for call in calls if "miss_cause" in call} == {
            "compaction",
            "rewind",
            "ttl",
        }
        assert [
            event["kind"] for call in calls for event in call.get("events", [])
        ] == ["api_retry"]
        assert [
            (event["kind"], event["is_error"])
            for call in resumed[0]["calls"]
            for event in call.get("events", [])
        ] == [("interrupt", False), ("api_error", True)]
        assert {
            asked["denial_kind"] for asked in tool_calls if "denial_kind" in asked
        } == {"rule", "person", "hook"}
        runs = [prompt.get("hook_runs", []) for prompt in prompts]
        assert {run["failed"] for ran in runs for run in ran} == {True, False}
        assert any(len(ran) > 1 for ran in runs)
        for publication in publications:
            first, *later = publication["calls"]
            assert {part["kind"] for part in first["context_parts"]} >= set(OPENING)
            assert not any(
                part["kind"] in ("system_prompt", "tool_schemas", "prompt")
                for call in later
                for part in call.get("context_parts", [])
            )
        assert {
            (later > 0, part["kind"])
            for publication in publications
            for later, call in enumerate(publication["calls"])
            for part in call.get("context_parts", [])
        } >= {
            (False, "reminder"),
            (True, "reminder"),
            (True, "instruction_file"),
            (True, "skill_body"),
            (True, "compact_summary"),
        }
        assert [
            [part["kind"] for part in call.get("context_parts", [])]
            for call in resumed[0]["calls"]
        ] == [["prompt"], [], ["prompt"]]

    def test_a_reading_is_a_call_pilot_takes_by_its_shape(self, tmp_path: Path) -> None:
        builder = Builder(SCENARIO, UNTIL)
        builder.write(tmp_path)
        named = transcript(tmp_path / "projects", tmp_path / builder.files()[0].path)
        assert named is not None

        sent = read(named, SETTINGS).publication.model_dump_json(exclude_none=True)

        assert (
            PublicationSchema.model_validate_json(sent)
            == read(named, SETTINGS).publication
        )


class TestTheCollectionRecord:
    def test_the_ids_are_its_places_and_the_version_the_collectors(
        self, tmp_path: Path
    ) -> None:
        lines = [typed(0), assistant(4, output=3)]

        main = read(filed(tmp_path, lines), SETTINGS).publication
        sub = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert (main.session_id, main.agent_id) == (SESSION, None)
        assert (sub.session_id, sub.agent_id) == (SESSION, AGENT)
        assert main.collector.version == VERSION == COLLECTOR

    def test_the_size_is_the_files_bytes_and_the_time_its_own_to_the_microsecond(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, [typed(0, "Schußfaden"), assistant(4, output=3)])
        written = 1_794_474_000_123_456_789
        os.utime(named.path, ns=(written, written))

        publication = read(named, SETTINGS).publication

        assert publication.file_size == named.path.stat().st_size
        assert publication.file_modified_at == datetime(
            2026, 11, 12, 9, 0, 0, 123_456, tzinfo=UTC
        )

    def test_a_line_still_being_written_is_not_read_and_its_bytes_count(
        self, tmp_path: Path
    ) -> None:
        whole = support.content([typed(0), assistant(4, "msg_01", output=3)])
        begun = support.content([assistant(9, "msg_02", output=5)])[:-40]

        publication = _read(tmp_path, whole + begun)

        assert [call.message_id for call in publication.calls] == ["msg_01"]
        assert publication.file_size == len(whole) + len(begun)


class TestThePlace:
    def test_the_working_directory_is_the_first_lines_that_carries_one(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                beside("permission-mode", permissionMode="default"),
                queue("enqueue", 0, "Warp the loom."),
                typed(1) | {"cwd": "/work/Loom/patterns"},
                assistant(4, output=3) | {"cwd": "/work/Shuttle"},
            ],
        )

        assert publication.working_directory == "/work/Loom/patterns"
        assert publication.repository == "Loom"

    @pytest.mark.parametrize(
        ("directory", "repository"),
        [
            ("/work/Loom", "Loom"),
            ("/work/Loom/src/heddles", "Loom"),
            ("/work/Loom/.claude/worktrees/twill", "Loom"),
            ("/work", None),
            ("/work/scratch", None),
            ("/work/scratch/Shuttle", None),
            ("/workshop/Loom", None),
            ("/tmp/looms", None),
            ("/srv/checkouts/Loom", None),
        ],
    )
    def test_the_repository_is_the_checkout_that_holds_the_directory(
        self, directory: str, repository: str | None, tmp_path: Path
    ) -> None:
        publication = _read(tmp_path, [typed(0) | {"cwd": directory}])

        assert publication.repository == repository

    def test_the_checkout_roots_are_a_setting(self, tmp_path: Path) -> None:
        settings = support.settings(
            COLLECTOR_CHECKOUT_ROOTS=["/srv/checkouts", "/srv/more"]
        )
        elsewhere = filed(tmp_path, [typed(0) | {"cwd": "/srv/more/Shuttle/src"}])

        assert read(elsewhere, settings).publication.repository == "Shuttle"
        assert (
            read(filed(tmp_path, [typed(0)]), settings).publication.repository is None
        )

    def test_the_environment_is_the_id_the_managed_file_opens_with(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                instructions(
                    0,
                    loaded("User", "# Environment: not-this", "/home/ubuntu/CLAUDE.md"),
                    loaded(
                        "Managed", "# Environment: cleo-loom-7a41d9\n\nA workspace."
                    ),
                    loaded("Project", "# House rules", f"{DIRECTORY}/CLAUDE.md"),
                ),
            ],
        )

        assert publication.environment == "cleo-loom-7a41d9"

    def test_a_file_that_names_two_environments_is_its_first_ones(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                instructions(0, loaded("Managed", "# Environment: cleo-loom-7a41d9\n")),
                cost(),
                typed(60),
                instructions(
                    60, loaded("Managed", "# Environment: cleo-loom-b02e55\n")
                ),
            ],
        )

        assert publication.environment == "cleo-loom-7a41d9"

    def test_the_pattern_that_finds_the_id_is_a_setting(self, tmp_path: Path) -> None:
        settings = support.settings(
            COLLECTOR_ENVIRONMENT_PATTERN=re.compile(r"# Host: (\S+)")
        )
        hosted = filed(
            tmp_path,
            [typed(0), instructions(0, loaded("Managed", "# Host: loom-9\n"))],
        )

        assert read(hosted, settings).publication.environment == "loom-9"
        assert read(hosted, SETTINGS).publication.environment is None

    def test_the_id_is_read_where_the_managed_file_opens_and_nowhere_else(
        self, tmp_path: Path
    ) -> None:
        quoted = "# Environment: cleo-loom-7a41d9\n"
        publication = _read(
            tmp_path,
            [
                typed(0, quoted),
                instructions(0, loaded("Managed", f"# Workspace\n\n{quoted}")),
                chained(
                    "attachment", 1, attachment={"type": "file", "content": quoted}
                ),
                result(2) | {"toolUseResult": quoted},
                beside("api-request-blob", content=quoted),
            ],
        )

        assert publication.environment is None

    def test_a_sub_agents_thread_names_no_environment(self, tmp_path: Path) -> None:
        lines = [
            user(0, "Count the heddles."),
            instructions(0, loaded("Managed", "# Environment: cleo-loom-7a41d9\n")),
            assistant(3, output=2),
        ]

        assert (
            read(filed(tmp_path, lines, AGENT), SETTINGS).publication.environment
            is None
        )
        assert _read(tmp_path, lines).environment == "cleo-loom-7a41d9"


def _sub_agent(projects: Path, lines: list[Line], **record: Any) -> PublicationSchema:
    """The publication of a sub-agent's file holding `lines`, its record
    holding `record` where it has any."""
    named = filed(projects, lines, AGENT)
    if record:
        recorded(projects, **record)
    return read(named, SETTINGS).publication


class TestASubAgentsRecord:
    def test_its_type_description_and_spawning_call_are_its_records(
        self, tmp_path: Path
    ) -> None:
        publication = _sub_agent(
            tmp_path,
            linked([user(0), assistant(4)]),
            agentType="Explore",
            description="Count the heddles",
            toolUseId="toolu_09",
            spawnDepth=2,
            parentAgentId="a1b2c3d4e5f607182",
        )

        assert (
            publication.agent_type,
            publication.description,
            publication.spawned_by,
        ) == ("Explore", "Count the heddles", "toolu_09")

    @pytest.mark.parametrize(
        ("record", "facts"),
        [
            ({}, (None, None, None)),
            ({"agentType": "weaver"}, ("weaver", None, None)),
            (
                {"agentType": "Explore", "description": "Count the heddles"},
                ("Explore", "Count the heddles", None),
            ),
        ],
        ids=["no record", "a workflow's agent", "older than 2.1.144"],
    )
    def test_each_is_none_where_the_record_or_its_key_is_missing(
        self,
        record: dict[str, str],
        facts: tuple[str | None, str | None, str | None],
        tmp_path: Path,
    ) -> None:
        publication = _sub_agent(tmp_path, linked([user(0), assistant(4)]), **record)

        assert (
            publication.agent_type,
            publication.description,
            publication.spawned_by,
        ) == facts

    @pytest.mark.parametrize("content", ['{"agentType": "Ex', "[]"])
    def test_a_record_that_is_no_json_object_makes_the_file_unreadable(
        self, content: str, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, linked([user(0), assistant(4)]), AGENT)
        named.path.with_name(f"agent-{AGENT}.meta.json").write_text(content)

        with pytest.raises(UnreadableError, match="its record is no JSON"):
            read(named, SETTINGS)


class TestAFork:
    def test_its_copies_of_its_parents_lines_are_no_facts_of_its(
        self, tmp_path: Path
    ) -> None:
        publication = _sub_agent(tmp_path, _forked(), **FORKED)

        assert publication.spawned_by == SPAWNING
        assert [call.model_dump(exclude_none=True) for call in publication.calls] == [
            {
                "message_id": "msg_03",
                "completed_at": moment(14),
                "model": "claude-opus-4-5",
                "tokens": {"output": 4},
                "tool_calls": [],
                "events": [],
                "context_parts": [],
            }
        ]

    def test_a_line_timed_at_or_before_its_spawning_calls_is_a_copy_where_it_stands(
        self, tmp_path: Path
    ) -> None:
        copied = [
            assistant(3, "msg_00", output=2) | {"uuid": "copy-0", "parentUuid": None},
            retried(9) | {"uuid": "copy-9", "parentUuid": None},
        ]
        lines = _forked()
        lines[-1:-1] = copied

        publication = _sub_agent(tmp_path, lines, **FORKED)

        assert [call.message_id for call in publication.calls] == ["msg_03"]
        assert publication.calls[0].events == []

    def test_a_line_of_its_spawning_message_is_a_copy_whatever_its_time(
        self, tmp_path: Path
    ) -> None:
        lines = _forked()
        spawned = next(line for line in lines if line.get("uuid") == "copy-7")
        later = answering(11, "msg_02", words("And then the satin.")) | {
            "uuid": "copy-8",
            "parentUuid": spawned["uuid"],
        }
        lines.insert(-1, later)

        publication = _sub_agent(tmp_path, lines, **FORKED)

        assert [call.message_id for call in publication.calls] == ["msg_03"]

    def test_one_whose_file_holds_no_line_of_its_spawning_call_copies_none(
        self, tmp_path: Path
    ) -> None:
        publication = _sub_agent(
            tmp_path, _forked(), **(FORKED | {"toolUseId": "toolu_77"})
        )

        assert [call.message_id for call in publication.calls] == [
            "msg_01",
            "msg_02",
            "msg_03",
        ]

    def test_a_sub_agent_that_is_no_fork_takes_every_line(self, tmp_path: Path) -> None:
        publication = _sub_agent(
            tmp_path, _forked(), **(FORKED | {"agentType": "general-purpose"})
        )

        assert [call.message_id for call in publication.calls] == [
            "msg_01",
            "msg_02",
            "msg_03",
        ]
        assert [asked.tool_use_id for asked in _tool_calls(publication)] == [
            "toolu_01",
            SPAWNING,
        ]
        assert [event.kind for event in publication.calls[0].events] == ["api_retry"]
