"""The builder: a scenario's sub-agents, the labels its threads carry and the Turns of Pilot's its sessions ran under (F122.2)."""

import ast
import json
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from scenario_builder_support import LENGTH, UNTIL, _at, _built, _calls, _one

import pilot_scenario
from pilot_scenario import (
    SCENARIO,
    TALLY,
    Builder,
    Scenario,
    SentRun,
    SentTurn,
    labeller_labels,
    labeller_records,
)
from pilot_scenario.script import Call, Occurrence, SubAgent, Tokens, ToolUse
from pilot_scenario.transcript import stamp


def _nested(*order: str) -> Scenario:
    """A scenario of one session whose main thread's call starts `tracing`,
    and a call of `tracing`'s `counting`, the sub-agents in that `order`."""
    agents = {
        "tracing": SubAgent(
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
        ),
        "counting": SubAgent(
            name="counting",
            type="Explore",
            steps=(Call(at=12, tokens=Tokens(input=30, output=2)),),
        ),
    }
    agent = ToolUse(
        "Agent", "Trace the chain", took=30, characters=200, spawns="tracing"
    )
    scenario = _one(Call(at=4, tokens=Tokens(input=20, output=5), tools=(agent,)))
    (session,) = scenario.sessions
    started = replace(session, sub_agents=tuple(agents[name] for name in order))
    return replace(scenario, sessions=(started,))


class TestASubAgent:
    def test_it_names_the_call_that_started_it(self) -> None:
        built = _built()
        (spawning,) = [
            tool_call
            for call in built["halving"]["calls"]
            for tool_call in call.get("tool_calls", [])
            if tool_call["tool"] == "Agent"
        ]

        assert spawning["tool_use_id"] == "toolu_0002"
        assert built["counting"]["spawned_by"] == "toolu_0002"
        assert built["counting"]["description"] == spawning["first_argument"]
        assert built["counting"]["agent_type"] == "Explore"

    def test_one_a_sub_agents_call_started_names_that_call(self) -> None:
        main, tracing, counting = Builder(
            _nested("tracing", "counting"), UNTIL
        ).publications()

        (started,) = tracing["calls"][0]["tool_calls"]
        assert tracing["spawned_by"] == main["calls"][0]["tool_calls"][0]["tool_use_id"]
        assert counting["spawned_by"] == started["tool_use_id"]
        assert (
            counting["description"] == started["first_argument"] == "Count the spokes"
        )
        assert counting["agent_type"] == "Explore"

    def test_one_no_thread_before_it_starts_is_refused(self) -> None:
        with pytest.raises(ValueError, match="none starts `counting`"):
            Builder(_nested("counting", "tracing"), UNTIL).publications()

    def test_its_first_call_carries_its_task(self) -> None:
        first, *later = _built()["counting"]["calls"]

        assert first["context_parts"][-1] == {"kind": "prompt", "characters": 220}
        assert not any("context_parts" in call for call in later)

    def test_its_ids_repeat_none_of_its_main_threads(self) -> None:
        """A conversation's threads name their messages and tool calls
        through all of them, as Claude's own ids never repeat: a sub-agent
        holding its main thread's tool_use_id is joined to no call."""
        built = _built()

        def ids(thread: dict[str, Any]) -> tuple[set[str], set[str]]:
            return set(_calls(thread, "message_id")), {
                tool_call["tool_use_id"]
                for call in thread["calls"]
                for tool_call in call.get("tool_calls", [])
            }

        (main_messages, main_tools), (agent_messages, agent_tools) = (
            ids(built["halving"]),
            ids(built["counting"]),
        )
        assert agent_messages and agent_tools
        assert not main_messages & agent_messages
        assert not main_tools & agent_tools

    def test_it_is_a_thread_of_its_sessions_conversation(self) -> None:
        built = _built()

        assert built["counting"]["session_id"] == built["halving"]["session_id"]
        assert built["counting"]["working_directory"] == "/work/RecipeBox"
        assert built["counting"]["repository"] == "RecipeBox"
        assert built["counting"]["file_modified_at"] == _at(74)

    def test_it_has_no_launch_no_prompt_and_no_environment(self) -> None:
        counting = _built()["counting"]

        assert "launches" not in counting
        assert "environment" not in counting
        assert _calls(counting, "prompt") == [None, None, None]
        assert _calls(counting, "model") == ["claude-haiku-4-5-20251001"] * 3

    def test_it_runs_while_its_spawning_call_waits(self) -> None:
        built = _built()
        spawning = built["halving"]["calls"][1]["tool_calls"][0]

        assert spawning["requested_at"] == _at(33)
        assert spawning["returned_at"] == _at(78)
        assert _calls(built["counting"], "completed_at") == [_at(46), _at(58), _at(74)]
        assert _calls(built["counting"], "sent_at") == [_at(34), _at(49), _at(60)]


HALVING = "8766dbc8-267a-5322-9a1d-cc49ad56eedd"


GEARS = "037915e7-de88-5550-9746-3e7a4472413a"


STEW = "recipe-box|Scale the recipes|Halve the stew"


"""The key of the unit the halving ran."""


class TestItsLabels:
    def test_every_thread_carries_the_stubs_labelling_of_its_file(self) -> None:
        """What a collector publishes under the stub, where Pilot hands
        nothing for the conversation: the `label` line's stamp, labels,
        units, suites and builds under the stub's version, but for the
        transcript's own label, which is the `group`, and the batchable
        condition, which the record keeps no place for."""
        builder = Builder(SCENARIO, UNTIL)
        publications = builder.publications()
        contents = [
            file.content for file in builder.files() if file.path.endswith(".jsonl")
        ]

        for publication, content in zip(publications, contents, strict=True):
            main = "agent_id" not in publication
            handed = {
                "agent_id": publication.get("agent_id"),
                "mode": "whole",
                "calls": [
                    {
                        "id": call["message_id"],
                        "position": n,
                        "launch": 1 if main else None,
                    }
                    for n, call in enumerate(publication["calls"], start=1)
                ],
                "launches": [
                    {"n": 1, "started_at": publication["launches"][0]["started_at"]}
                ]
                if main
                else [],
            }
            if not main:
                handed["agent_type"] = publication["agent_type"]
            answer = labeller_labels.label(
                content,
                handed,
                {"session_id": publication["session_id"]},
                frozenset(),
                builder.records(),
            )
            labelling = publication["labelling"]
            assert labelling["version"] == labeller_records.VERSION
            assert labelling["stamp"] == answer["stamp"]
            assert set(labelling["labels"]) == set(answer["labels"]) - {"transcript"}
            assert labelling["labels"]["calls"] == [
                {
                    name: label
                    for name, label in call.items()
                    if name != "batchable_condition"
                }
                for call in answer["labels"]["calls"]
            ]
            for name in ("launches", "segments", "tool_calls", "events", "documents"):
                assert labelling["labels"][name] == answer["labels"][name]
            for name in ("units", "test_suites", "ci_builds"):
                assert labelling[name] == answer[name]

    def test_the_halvings_labels_are_the_scenarios_own(self) -> None:
        halving = _built()["halving"]["labelling"]

        assert halving["labels"]["launches"] == [{"n": 1, "work_unit": STEW}]
        assert [unit["key"] for unit in halving["units"]] == [
            "recipe-box|Scale the recipes",
            STEW,
        ]
        assert [
            (call["call_class"], call["segment"], call["wait_cause"])
            for call in halving["labels"]["calls"]
        ] == [
            ("look", 1, "lighting"),
            ("send", 2, "stove"),
            ("spill", 2, "helper"),
            ("stir", 2, "stove"),
            ("run", 3, "stove"),
            ("muse", 4, "stove"),
        ]
        assert halving["labels"]["segments"] == [
            {"position": 1, "kind": "prep"},
            {"position": 2, "kind": "cook"},
            {"position": 3, "kind": "simmer"},
            {"position": 4, "kind": "cook"},
        ]
        assert halving["labels"]["events"] == [
            {
                "call": "msg_0003",
                "kind": "burnt",
                "at": stamp(datetime.fromisoformat(_at(95))),
                "detail": "scale.py",
            }
        ]

    def test_a_line_claude_code_wrote_itself_is_handed_and_its_labels_left_out(
        self,
    ) -> None:
        """The labeller counts each assistant line's message as a Call, a
        request that failed for good among them, which the publication holds
        as an Event of the Call before it: its labels are not the
        publication's, and every Call it holds names a Segment."""
        scenario = _one(
            Call(
                at=6,
                tokens=Tokens(input=10, output=2),
                occurred=(Occurrence(7, "api_error", detail="429"),),
            ),
            Call(at=12, tokens=Tokens(input=10, output=2)),
        )

        (publication,) = Builder(scenario, UNTIL).publications()

        labels = publication["labelling"]["labels"]
        assert [call["id"] for call in labels["calls"]] == ["msg_0001", "msg_0002"]
        assert [call["segment"] for call in labels["calls"]] == [1, 1]
        assert labels["segments"] == [{"position": 1, "kind": "cook"}]

    def test_a_sub_agent_carries_no_unit_and_its_breach_of_a_rule(self) -> None:
        counting = _built()["counting"]["labelling"]

        assert counting["labels"]["launches"] == []
        assert counting["units"] == []
        assert [
            (row["command_class"], row["rules"])
            for row in counting["labels"]["tool_calls"]
        ] == [("search", []), (None, ["no_pantry_token"]), ("fetch", [])]

    def test_its_run_records_are_its_units_what_ran_them_and_its_groups(self) -> None:
        assert Builder(SCENARIO, UNTIL).records() == {
            "kinds": ["errand", "leg"],
            "units": [
                {
                    "key": "recipe-box|Scale the recipes",
                    "kind": "errand",
                    "title": "Scale the recipes",
                    "part_of": None,
                    "measures": [{"measure": "parts", "amount": 2}],
                },
                {
                    "key": STEW,
                    "kind": "leg",
                    "title": "Halve the stew",
                    "part_of": "recipe-box|Scale the recipes",
                    "started_at": _at(0),
                    "ended_at": _at(224),
                    "outcome": labeller_records.SERVED,
                },
                {
                    "key": "recipe-box|Scale the recipes|Halve the dumplings",
                    "kind": "leg",
                    "title": "Halve the dumplings",
                    "part_of": "recipe-box|Scale the recipes",
                },
            ],
            "ran": {HALVING: STEW},
            "groups": [
                {
                    "key": "bike-log-first-rides",
                    "name": "Bike log: the first rides",
                    "summary": (
                        "The gear tables and ride notes Ada kept by hand, before"
                        " Pilot kept the log."
                    ),
                    "repository": "BikeLog",
                    "conversations": [GEARS],
                }
            ],
        }

    def test_a_units_role_round_and_rework_kind_are_its_rows(self) -> None:
        dumplings = replace(
            SCENARIO.units[2],
            role="taster",
            round=2,
            rework_kind=labeller_records.RECOOKED,
        )
        scenario = replace(SCENARIO, units=(*SCENARIO.units[:2], dumplings))

        rows = Builder(scenario, UNTIL).records()["units"]

        assert rows[2] == {
            "key": "recipe-box|Scale the recipes|Halve the dumplings",
            "kind": "leg",
            "title": "Halve the dumplings",
            "part_of": "recipe-box|Scale the recipes",
            "role": "taster",
            "round": 2,
            "rework_kind": "recooked",
        }
        assert all(
            fact not in row
            for row in rows[:2]
            for fact in ("role", "round", "rework_kind")
        )

    def test_they_are_written_where_the_stub_reads_them(self, tmp_path: Path) -> None:
        builder = Builder(SCENARIO, UNTIL)

        builder.write(tmp_path)

        held = (
            tmp_path
            / "plugins"
            / "data"
            / labeller_records.DATA
            / labeller_records.RECORDS
        )
        assert json.loads(held.read_text()) == builder.records()

    def test_its_vocabularies_are_the_stubs_as_a_collector_declares_them(
        self,
    ) -> None:
        """Every list the record keeps, the kinds of work the scenario's,
        and the nestings; the groups and the batchable condition left
        out."""
        builder = Builder(SCENARIO, UNTIL)
        declared = labeller_records.vocabularies(builder.records())

        vocabularies = builder.vocabularies()

        assert set(vocabularies) == {"version", "lists", "nesting"}
        assert vocabularies["version"] == labeller_records.VERSION
        assert set(vocabularies["lists"]) == set(declared["lists"]) - {
            "batchable_condition"
        }
        assert [kind["code"] for kind in vocabularies["lists"]["work_unit_kind"]] == [
            "errand",
            "leg",
        ]
        assert vocabularies["nesting"] == [{"inner": "leg", "outer": "errand"}]

    def test_a_scenario_that_pairs_its_kinds_gives_the_stub_its_nesting(
        self,
    ) -> None:
        scenario = replace(
            SCENARIO,
            kinds=("errand", "leg", "check"),
            nesting=(("leg", "errand"), ("check", "errand"), ("check", "leg")),
        )

        records = Builder(scenario, UNTIL).records()

        assert records["nesting"] == [
            {"inner": "leg", "outer": "errand"},
            {"inner": "check", "outer": "errand"},
            {"inner": "check", "outer": "leg"},
        ]
        assert "nesting" not in Builder(SCENARIO, UNTIL).records()
        assert labeller_records.vocabularies(records)["nesting"] == records["nesting"]


class TestTheRunsOfPilots:
    def test_what_pilot_holds_of_the_session_it_ran(self) -> None:
        builder = Builder(SCENARIO, UNTIL)

        assert builder.runs() == [
            SentRun(
                project="recipe-box",
                conversation=builder.conversation(SCENARIO.sessions[0]),
                directory="/work/RecipeBox",
                environment="ben-recipebox-51f0c2",
                kind="work",
                title=None,
                trigger=None,
                chat=None,
                turns=(
                    SentTurn(
                        message=(
                            "Halve the stew: it serves eight, and the pot holds four."
                        ),
                        cause="brief",
                        author=None,
                        words=None,
                        sent_at=UNTIL - timedelta(seconds=LENGTH),
                        ended_at=UNTIL - timedelta(seconds=LENGTH - 224),
                    ),
                ),
            )
        ]

    def test_its_turn_is_sent_before_its_conversations_launch_starts(self) -> None:
        builder = Builder(SCENARIO, UNTIL)
        (run,) = builder.runs()
        (turn,) = run.turns
        halving = builder.publications()[0]

        assert run.conversation == halving["session_id"]
        assert turn.sent_at.isoformat() <= halving["launches"][0]["started_at"]
        assert halving["launches"][0]["started_at"] <= turn.ended_at.isoformat()

    def test_each_turn_is_sent_as_the_launch_it_starts_starts(self) -> None:
        builder = Builder(TALLY, UNTIL)
        publications = {
            publication["session_id"]: publication
            for publication in builder.publications()
            if "agent_id" not in publication
        }

        for run in builder.runs():
            launches = publications[run.conversation]["launches"]
            assert len(launches) == len(run.turns)
            for turn, launch in zip(run.turns, launches, strict=True):
                assert turn.sent_at.isoformat() <= launch["started_at"]
                assert launch["started_at"] <= turn.ended_at.isoformat()

    def test_a_build_starting_at_a_moment_lays_the_scenario_from_there(self) -> None:
        builder = Builder.starting(TALLY, UNTIL)

        assert builder.when(0) == UNTIL
        assert builder.runs()[0].turns[-1].ended_at == UNTIL + timedelta(seconds=4_040)


class TestThePackage:
    def test_it_imports_nothing_but_the_standard_library(self) -> None:
        source = Path(pilot_scenario.__file__).parent
        imported: set[str] = set()
        for module in source.glob("*.py"):
            for node in ast.walk(ast.parse(module.read_text())):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    assert node.module is not None
                    imported.add(node.module.split(".")[0])

        assert "pilot_scenario" in imported
        assert imported - {"pilot_scenario"} <= sys.stdlib_module_names
