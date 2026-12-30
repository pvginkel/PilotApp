"""The scenario as transcript files (F122.3): each thread a file in Claude Code's line shapes, its chain and Compactions, and the requests its Calls send with what each carries."""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from scenario_transcript_support import (
    COUNTING,
    UNTIL,
    _blocks,
    _is_boundary,
    _lines,
    _resumed,
    _shaped,
    _transcripts,
)

from pilot_scenario import SCENARIO, Builder, HomeFile
from pilot_scenario.script import (
    Call,
    Carried,
    Compaction,
    Launch,
    Prompt,
    Tokens,
    ToolUse,
)
from pilot_scenario.transcript import MANAGED, stamp
from pilot_scenario.transcript_tool_calls import text

SUMMARY = "compact_summary"


"""The Context Part Kind of a compaction's summary."""


class TestTheLines:
    def test_a_line_of_the_chain_follows_the_one_before_it(self) -> None:
        """A compaction's boundary follows none, and names the one it
        continues."""
        for file in _transcripts(Builder(SCENARIO, UNTIL)):
            chain = [line for line in _lines(file) if "uuid" in line]
            seen: set[str] = set()
            assert chain[0]["parentUuid"] is None
            for line in chain[1:]:
                follows = line["parentUuid"]
                if _is_boundary(line):
                    assert follows is None
                    follows = line["logicalParentUuid"]
                assert follows in seen | {chain[0]["uuid"]}
                seen.add(line["uuid"])
            assert len({line["uuid"] for line in chain}) == len(chain)

    def test_a_compaction_is_a_boundary_and_the_summary_the_chain_goes_on_from(
        self,
    ) -> None:
        builder = Builder(SCENARIO, UNTIL)
        lines = _lines(builder.files()[0])
        (place,) = [place for place, line in enumerate(lines) if _is_boundary(line)]
        before, made, summary, asked, after = lines[place - 1 : place + 4]

        assert (made["parentUuid"], made["logicalParentUuid"]) == (None, before["uuid"])
        assert made["compactMetadata"] == {
            "trigger": "auto",
            "preTokens": 160_400,
            "postTokens": 21_300,
            "durationMs": 38_000,
        }
        assert made["timestamp"] == stamp(builder.when(150))
        assert (summary["type"], summary["isCompactSummary"]) == ("user", True)
        assert summary["parentUuid"] == made["uuid"]
        assert "promptSource" not in summary and "isMeta" not in summary
        assert summary["timestamp"] == stamp(
            builder.when(150) - timedelta(milliseconds=300)
        )
        assert len(summary["message"]["content"]) == 8_400
        assert asked["type"] == "api-request"
        assert (after["type"], after["parentUuid"]) == ("assistant", summary["uuid"])
        assert {made["version"], summary["version"]} == {"2.1.317"}

    def test_a_boundary_records_what_its_compaction_gives_and_no_more(self) -> None:
        lines = _lines(Builder(_resumed(), UNTIL).files()[0])
        (made,) = [line for line in lines if _is_boundary(line)]

        assert made["compactMetadata"] == {"trigger": "manual", "preTokens": 900}

    def test_a_line_beside_the_chain_carries_no_directory_and_the_queues_and_the_requests_alone_a_time(
        self,
    ) -> None:
        (halving, _, _) = _transcripts(Builder(SCENARIO, UNTIL))

        beside = [line for line in _lines(halving) if "uuid" not in line]
        assert [line["type"] for line in beside] == [
            "permission-mode",
            "queue-operation",
            "queue-operation",
            "api-request-shape",
            *["api-request"] * 7,
            "last-prompt",
            "cost-state",
        ]
        assert not any("cwd" in line for line in beside)
        assert [line["type"] for line in beside if "timestamp" in line] == [
            "queue-operation",
            "queue-operation",
            "api-request-shape",
            *["api-request"] * 7,
        ]
        assert "cwd" not in _lines(halving)[0]

    def test_a_request_is_written_before_its_responses_first_line_which_names_it(
        self,
    ) -> None:
        """An attempt that failed is followed by its error, and named by no
        response."""
        builder = Builder(SCENARIO, UNTIL)
        lines = _lines(builder.files()[0])
        places = [
            place for place, line in enumerate(lines) if line["type"] == "api-request"
        ]

        assert [lines[place]["timestamp"] for place in places] == [
            stamp(builder.when(moment)) for moment in (5, 21, 79, 96, 102, 151, 208)
        ]
        assert len({lines[place]["id"] for place in places}) == len(places)
        (failed,) = [place for place in places if lines[place + 1]["type"] == "system"]
        assert lines[failed + 1]["subtype"] == "api_error"
        assert lines[failed]["id"] not in {line.get("requestRef") for line in lines}
        places.remove(failed)
        for place in places:
            answered = lines[place + 1]["message"]["id"]
            assert {
                line["requestRef"]
                for line in lines
                if line.get("message", {}).get("id") == answered
            } == {lines[place]["id"]}
        assert {lines[place]["version"] for place in places} == {"2.1.317"}
        assert {lines[place]["querySource"] for place in places} == {"sdk"}

    def test_a_requests_shape_is_written_once_before_the_first_request_naming_it(
        self,
    ) -> None:
        """It holds the system prompt and the tools the thread's first Call
        carries."""
        halving, counting, gears = _transcripts(Builder(SCENARIO, UNTIL))

        for file, system, tools in (
            (halving, 9_100, 45_200),
            (counting, 3_900, 11_800),
            (gears, 9_100, 45_200),
        ):
            lines = _lines(file)
            (shape,) = [
                place
                for place, line in enumerate(lines)
                if line["type"] == "api-request-shape"
            ]
            requests = [
                place
                for place, line in enumerate(lines)
                if line["type"] == "api-request"
            ]
            assert shape < requests[0]
            assert {lines[place]["shapeHash"] for place in requests} == {
                lines[shape]["shapeHash"]
            }
            assert _shaped(lines[shape]["shape"]) == [
                {"kind": "system_prompt", "characters": system},
                {"kind": "tool_schemas", "characters": tools},
            ]
        assert [
            line.get("agentId")
            for line in _lines(counting)
            if line["type"] == "api-request-shape"
        ] == [COUNTING]

    def test_a_processs_instruction_files_are_those_its_first_call_carries(
        self,
    ) -> None:
        """Each its path and as long as the script has it; the managed one
        names the environment, and a process that loaded none writes none."""
        halving, counting, _ = _transcripts(Builder(SCENARIO, UNTIL))
        (resumed,) = _transcripts(Builder(_resumed(), UNTIL))

        for file in (halving, counting):
            (attached,) = [
                line["attachment"]
                for line in _lines(file)
                if line["type"] == "attachment"
                and line["attachment"]["type"] == "instructions"
            ]
            assert [
                (loaded["type"], loaded["path"], len(loaded["content"]))
                for loaded in attached["files"]
            ] == [
                ("Managed", MANAGED, 2_350),
                ("Project", "/work/RecipeBox/CLAUDE.md", 3_750),
            ]
            assert attached["files"][0]["content"].startswith(
                "# Environment: ben-recipebox-51f0c2\n\n"
            )
        assert not any(line["type"] == "attachment" for line in _lines(resumed))

    @pytest.mark.parametrize(
        ("carried", "environment", "refused"),
        [
            (
                (Carried("system_prompt", 900),),
                None,
                "read off the shape its request sent: it is `sent`",
            ),
            ((), "cleo-rides-7a1e04", "loads the managed instruction file"),
            ((Carried("instruction_file", 400),), None, "named by its path"),
        ],
        ids=[
            "a system prompt no request sent",
            "a hosted process with no managed file",
            "a file with no path",
        ],
    )
    def test_a_first_call_whose_parts_no_line_can_say_is_refused(
        self, carried: tuple[Carried, ...], environment: str | None, refused: str
    ) -> None:
        session = _resumed().sessions[0]
        prompt = Prompt(
            at=0,
            source="typed",
            characters=20,
            steps=(Call(at=5, tokens=Tokens(input=10), carried=carried),),
        )
        launch = Launch(versions=(("claude-code", "2.1.317"),), prompts=(prompt,))
        scenario = replace(
            _resumed(),
            sessions=(replace(session, launches=(launch,), environment=environment),),
        )

        with pytest.raises(ValueError, match=refused):
            Builder(scenario, UNTIL).files()

    def test_what_a_later_call_carries_is_written_before_its_first_request(
        self,
    ) -> None:
        """A skill's body is the expansion of the `Skill` call that asked
        for it, a reminder an attachment shown to the model, and an
        instruction file loaded later a `nested_memory` one, each as long as
        the script has it."""
        halving, _, gears = _transcripts(Builder(SCENARIO, UNTIL))
        lines = _lines(halving)
        asked = [
            place for place, line in enumerate(lines) if line["type"] == "api-request"
        ]
        (loading,) = [
            (line, block)
            for line in lines
            for block in _blocks(line, "tool_use")
            if block["name"] == "Skill"
        ]
        (body,) = [place for place, line in enumerate(lines) if line.get("isMeta")]
        (said,) = _blocks(lines[body], "text")
        (launched,) = [
            line
            for line in lines
            for block in _blocks(line, "tool_result")
            if block["tool_use_id"] == loading[1]["id"]
        ]
        (noted,) = [
            place
            for place, line in enumerate(lines)
            if line["type"] == "attachment"
            and line["attachment"]["type"] == "bash_output_audience_note"
        ]

        assert loading[1]["input"] == {"skill": "pantry:scaling"}
        assert launched["message"]["content"][0]["content"] == (
            "Launching skill: pantry:scaling"
        )
        assert (lines[body]["type"], lines[body]["sourceToolUseID"]) == (
            "user",
            loading[1]["id"],
        )
        assert said["text"].startswith(
            "Base directory for this skill: /home/ubuntu/.claude/plugins/cache"
            "/larder/pantry/0.3.1/skills/scaling\n\n"
        )
        assert len(said["text"]) == 4_300
        assert asked[1] < body < asked[2]
        assert lines[noted]["rendered"] == [{"content": text(186)}]
        assert asked[2] < noted < asked[3]
        assert lines[asked[3]]["timestamp"] == lines[noted]["timestamp"]
        (nested,) = [
            line
            for line in _lines(gears)
            if line["type"] == "attachment"
            and line["attachment"]["type"] == "nested_memory"
        ]
        assert nested["attachment"]["path"] == "/work/BikeLog/rides/CLAUDE.md"
        assert len(nested["attachment"]["content"]["content"]) == 620

    @pytest.mark.parametrize(
        ("steps", "refused"),
        [
            (
                (
                    Compaction(at=4, trigger="manual", before=900),
                    Call(at=9, tokens=Tokens(output=1)),
                ),
                "a part of the next Call of its Launch",
            ),
            (
                (Call(at=9, tokens=Tokens(output=1), carried=(Carried(SUMMARY, 40),)),),
                "the summary of each compaction since the Call before it",
            ),
            (
                (
                    Compaction(at=4, trigger="manual", before=900),
                    Call(
                        at=9,
                        tokens=Tokens(output=1),
                        carried=(Carried("reminder", 40, "date"), Carried(SUMMARY, 40)),
                    ),
                ),
                "listed as its lines are written",
            ),
            (
                (
                    Call(
                        at=9,
                        tokens=Tokens(output=1),
                        carried=(Carried("reminder", 40),),
                    ),
                ),
                "of the kind `reminder` is named",
            ),
            (
                (
                    Call(
                        at=9,
                        tokens=Tokens(output=1),
                        carried=(Carried("digest_section", 40, "Phase P1"),),
                    ),
                ),
                "No line is written for a part of the kind `digest_section`",
            ),
            (
                (
                    Call(
                        at=9,
                        tokens=Tokens(output=1),
                        tools=(ToolUse("Skill", "loom:weave", took=1, characters=27),),
                        carried=(Carried("skill_body", 900, "loom:weave"),),
                    ),
                ),
                "expansion of a `Skill` call before it",
            ),
        ],
        ids=[
            "a compaction the Call after carries no summary of",
            "a summary with no compaction",
            "a summary after what else was injected",
            "a reminder of no type",
            "a part no line says",
            "a skill's body its own Call asked for",
        ],
    )
    def test_a_later_part_no_line_can_say_is_refused(
        self, steps: tuple[Call | Compaction, ...], refused: str
    ) -> None:
        session = _resumed().sessions[0]
        opened = Call(at=2, tokens=Tokens(input=10))
        prompt = Prompt(at=0, source="typed", characters=20, steps=(opened, *steps))
        launch = Launch(versions=(("claude-code", "2.1.317"),), prompts=(prompt,))
        scenario = replace(_resumed(), sessions=(replace(session, launches=(launch,)),))

        with pytest.raises(ValueError, match=refused):
            Builder(scenario, UNTIL).files()

    def test_a_request_keeps_what_the_last_one_sent_that_its_chain_still_holds(
        self,
    ) -> None:
        """Its process's first keeps none and builds on none; one past a
        compaction keeps none, a rewind fewer than the last sent, and one
        sent again all the attempt that failed sent."""
        halving, _, gears = _transcripts(Builder(SCENARIO, UNTIL))

        def sent(file: HomeFile) -> list[dict[str, Any]]:
            return [line for line in _lines(file) if line["type"] == "api-request"]

        for requests in (sent(halving), sent(gears)):
            assert "base" not in requests[0]
            assert [request["base"] for request in requests[1:]] == [
                request["id"] for request in requests[:-1]
            ]
        assert [
            (request["keep"], len(request["tail"])) for request in sent(halving)
        ] == [
            (0, 4),
            (4, 2),
            (6, 3),
            (9, 3),
            (12, 0),
            (0, 1),
            (1, 2),
        ]
        assert [(request["keep"], len(request["tail"])) for request in sent(gears)] == [
            (0, 3),
            (3, 3),
            (6, 2),
            (7, 1),
            (8, 3),
        ]
