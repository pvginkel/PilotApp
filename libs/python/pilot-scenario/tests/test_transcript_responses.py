"""The scenario as transcript files (F122.3): each thread a file in Claude Code's line shapes, its Calls' responses, its processes and sub-agents, its Tool Calls with their denials, the Events and the Hook Runs."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from scenario_transcript_support import (
    COUNTING,
    UNTIL,
    _blocks,
    _killed,
    _lines,
    _resumed,
    _transcripts,
)

from pilot_scenario import SCENARIO, Builder
from pilot_scenario.script import (
    Call,
    Carried,
    HookRun,
    Launch,
    Occurrence,
    Prompt,
    Tokens,
    ToolUse,
)
from pilot_scenario.transcript import INTERRUPTION, SYNTHETIC, stamp
from pilot_scenario.transcript_tool_calls import _result, text


class TestTheLines:
    def test_an_attempt_that_failed_is_its_request_and_the_error_it_met(
        self,
    ) -> None:
        """The request is sent again, with what the attempt sent, and the
        chain goes on through the error's line."""
        builder = Builder(SCENARIO, UNTIL)
        lines = _lines(builder.files()[0])
        (place,) = [
            place
            for place, line in enumerate(lines)
            if line["type"] == "system" and line["subtype"] == "api_error"
        ]
        attempt, error, again, answer = lines[place - 1 : place + 3]

        assert error["timestamp"] == stamp(builder.when(101))
        assert (error["error"]["status"], error["retryAttempt"]) == (529, 1)
        assert error["parentUuid"] == lines[place - 2]["uuid"]
        assert (again["base"], again["tail"]) == (attempt["id"], [])
        assert again["requestDigest"] == attempt["requestDigest"]
        assert (answer["parentUuid"], answer["requestRef"]) == (
            error["uuid"],
            again["id"],
        )

    def test_an_occurrence_is_the_line_claude_code_writes_of_it(self) -> None:
        """A request that failed for good is a response Claude Code wrote
        itself, which no request sends, and the person's interruption a
        line of their words; each follows the chain's last line."""
        lines = _lines(Builder(_resumed(), UNTIL).files()[0])
        (failed,) = [line for line in lines if line.get("isApiErrorMessage")]
        (interrupted,) = [
            line for line in lines if _blocks(line, "text") and line["type"] == "user"
        ]
        chained = {line["uuid"]: line for line in lines if "uuid" in line}

        assert (failed["message"]["model"], failed["apiErrorStatus"]) == (
            SYNTHETIC,
            500,
        )
        assert chained[failed["parentUuid"]]["type"] == "assistant"
        assert interrupted["message"]["content"] == [
            {"type": "text", "text": INTERRUPTION}
        ]
        assert "promptSource" not in interrupted
        assert chained[interrupted["parentUuid"]]["type"] == "assistant"

    def test_no_line_is_written_for_an_occurrence_of_another_kind(self) -> None:
        resumed = _resumed()
        (session,) = resumed.sessions
        first, *rest = session.launches
        (prompt,) = first.prompts
        step = prompt.steps[0]
        assert isinstance(step, Call)
        call = replace(step, occurred=(Occurrence(6, "gate_red"),))
        steps = (call, *prompt.steps[1:])
        launches = (replace(first, prompts=(replace(prompt, steps=steps),)), *rest)
        other = replace(resumed, sessions=(replace(session, launches=launches),))

        with pytest.raises(ValueError, match="`gate_red`"):
            Builder(other, UNTIL).files()

    def test_a_call_sent_at_no_moment_names_no_request(self) -> None:
        lines = _lines(Builder(_resumed(), UNTIL).files()[0])

        assert not [line for line in lines if line["type"] == "api-request"]
        assert not [line for line in lines if "requestRef" in line]

    def test_a_response_is_a_line_a_block_and_its_last_line_has_its_usage(
        self,
    ) -> None:
        builder = Builder(SCENARIO, UNTIL)
        first = [
            line
            for line in _lines(builder.files()[0])
            if line.get("message", {}).get("id") == "msg_0001"
        ]

        assert [line["message"]["content"][0]["type"] for line in first] == [
            "thinking",
            "text",
            "tool_use",
        ]
        assert [line["message"]["usage"]["output_tokens"] for line in first] == [
            77,
            77,
            310,
        ]
        assert [line["message"]["stop_reason"] for line in first] == [
            None,
            None,
            "tool_use",
        ]
        assert [line["timestamp"] for line in first] == [
            stamp(builder.when(19) - timedelta(milliseconds=80)),
            stamp(builder.when(19) - timedelta(milliseconds=40)),
            stamp(builder.when(19)),
        ]

    def test_a_responses_lines_name_its_choices_and_its_last_its_thinking_and_end(
        self,
    ) -> None:
        halving, counting, _ = _transcripts(Builder(SCENARIO, UNTIL))
        first = [
            line
            for line in _lines(halving)
            if line.get("message", {}).get("id") == "msg_0001"
        ]
        last = [
            line
            for line in _lines(counting)
            if line.get("message", {}).get("id") == "msg_0009"
        ]

        assert {line["requestedModel"] for line in first} == {"claude-opus-4-5"}
        assert {line["effort"] for line in first} == {"high"}
        assert [
            line["message"]["usage"]["output_tokens_details"]["thinking_tokens"]
            for line in first
        ] == [47, 47, 188]
        assert [line["message"]["stop_reason"] for line in last] == ["max_tokens"]
        assert not any("effort" in line or "attributionSkill" in line for line in last)

    def test_a_response_a_fallback_answered_opens_with_its_block(self) -> None:
        """It names the model asked for, which the request asked for and
        each of its lines names."""
        lines = _lines(_transcripts(Builder(SCENARIO, UNTIL))[1])
        answered = [
            line for line in lines if line.get("message", {}).get("id") == "msg_0008"
        ]
        (asked,) = [
            line
            for line in lines
            if line["type"] == "api-request" and line["id"] == answered[0]["requestRef"]
        ]

        assert answered[0]["message"]["content"] == [
            {
                "type": "fallback",
                "from": {"model": "claude-opus-4-5"},
                "to": {"model": "claude-haiku-4-5-20251001"},
            }
        ]
        assert {line["message"]["model"] for line in answered} == {
            "claude-haiku-4-5-20251001"
        }
        assert {line["requestedModel"] for line in answered} == {"claude-opus-4-5"}
        assert asked["params"]["model"] == "claude-opus-4-5"

    def test_a_time_is_written_in_utc_to_the_millisecond(self) -> None:
        assert stamp(UNTIL) == "2026-11-12T09:30:00.250Z"
        assert (
            stamp(datetime.fromisoformat("2026-11-12T10:30:00.250999+01:00"))
            == "2026-11-12T09:30:00.250Z"
        )

    def test_a_process_that_exits_writes_its_cost_line_and_the_next_starts_after_it(
        self,
    ) -> None:
        builder = Builder(_resumed(), UNTIL)
        lines = _lines(builder.files()[0])
        ends = [
            place for place, line in enumerate(lines) if line["type"] == "cost-state"
        ]

        assert len(ends) == 2 and ends[1] == len(lines) - 1
        after = lines[ends[0] + 1 :]
        assert [line["type"] for line in after[:4]] == [
            "permission-mode",
            "queue-operation",
            "queue-operation",
            "user",
        ]
        assert {line["version"] for line in after if "version" in line} == {"2.1.318"}
        assert {line["version"] for line in lines[: ends[0]] if "version" in line} == {
            "2.1.317"
        }

    def test_a_killed_process_writes_no_closing_line_and_the_next_another_version(
        self,
    ) -> None:
        lines = _lines(Builder(_killed(), UNTIL).files()[0])
        (end,) = [
            place for place, line in enumerate(lines) if line["type"] == "cost-state"
        ]
        (started,) = [
            place
            for place, line in enumerate(lines)
            if line.get("version") == "2.1.318"
        ][:1]

        assert end == len(lines) - 1
        assert [line["type"] for line in lines[started - 3 : started + 1]] == [
            "permission-mode",
            "queue-operation",
            "queue-operation",
            "user",
        ]
        assert {line["version"] for line in lines[:started] if "version" in line} == {
            "2.1.317"
        }

    def test_a_skill_of_no_plugin_lies_under_the_homes_skills(self) -> None:
        session = _resumed().sessions[0]
        loading = Call(
            at=2,
            tokens=Tokens(input=10),
            tools=(ToolUse("Skill", "notes", took=1, characters=22),),
        )
        loaded = Call(
            at=9,
            tokens=Tokens(output=1),
            carried=(Carried("skill_body", 400, "notes"),),
        )
        prompt = Prompt(at=0, source="typed", characters=20, steps=(loading, loaded))
        launch = Launch(versions=(("claude-code", "2.1.317"),), prompts=(prompt,))
        scenario = replace(_resumed(), sessions=(replace(session, launches=(launch,)),))

        (body,) = [
            line
            for line in _lines(Builder(scenario, UNTIL).files()[0])
            if line.get("isMeta")
        ]

        assert body["message"]["content"][0]["text"].startswith(
            "Base directory for this skill: /home/ubuntu/.claude/skills/notes\n\n"
        )

    def test_a_rewinds_prompt_follows_the_call_it_went_back_to(self) -> None:
        lines = _lines(Builder(_resumed(), UNTIL).files()[0])
        first = [
            line for line in lines if line.get("message", {}).get("id") == "msg_0001"
        ]
        (rewound,) = [line for line in lines if line.get("promptSource") == "queued"]

        assert rewound["parentUuid"] == first[-1]["uuid"]

    def test_a_tool_that_never_came_back_has_no_result_line(self) -> None:
        lines = _lines(Builder(_resumed(), UNTIL).files()[0])

        assert [block["name"] for line in lines for block in _blocks(line, "tool_use")]
        assert not [block for line in lines for block in _blocks(line, "tool_result")]

    def test_a_sub_agents_file_opens_with_its_task_and_names_it_on_every_line(
        self,
    ) -> None:
        builder = Builder(SCENARIO, UNTIL)
        main, counting, _ = _transcripts(builder)
        (spawning,) = [
            block
            for line in _lines(main)
            for block in _blocks(line, "tool_use")
            if block["name"] == "Agent"
        ]
        (result,) = [
            line
            for line in _lines(main)
            if isinstance(line.get("toolUseResult"), dict)
            and "agentId" in line["toolUseResult"]
        ]
        lines = _lines(counting)

        assert lines[0]["type"] == "user"
        assert lines[0]["message"]["content"] == spawning["input"]["prompt"]
        assert lines[0]["timestamp"] == stamp(builder.when(33))
        assert "promptSource" not in lines[0]
        assert all(line["isSidechain"] for line in lines if "uuid" in line)
        assert [
            (line["agentId"], line["querySource"])
            for line in lines
            if line["type"] == "api-request"
        ] == [(COUNTING, "agent:builtin:Explore")] * 3
        assert not any(line["type"] == "cost-state" for line in lines)
        assert result["toolUseResult"]["agentId"] == COUNTING
        assert spawning["input"]["subagent_type"] == "Explore"

    def test_a_sub_agents_file_names_the_environment_its_thread_does_not(
        self,
    ) -> None:
        """A sub-agent's process loads the managed instruction file too,
        and its thread is hosted by no environment."""
        builder = Builder(SCENARIO, UNTIL)
        _, counting, _ = _transcripts(builder)

        assert b"# Environment: ben-recipebox-51f0c2" in counting.content
        assert "environment" not in builder.publications()[1]

    def test_a_result_too_short_for_claude_codes_words_is_refused(self) -> None:
        session = _resumed().sessions[0]
        short = Prompt(
            at=0,
            source="typed",
            characters=20,
            steps=(
                Call(
                    at=5,
                    tokens=Tokens(input=10),
                    tools=(ToolUse("Bash", "ls", took=1, characters=40, saved=90_000),),
                ),
            ),
        )
        launch = Launch(versions=(("claude-code", "2.1.317"),), prompts=(short,))
        scenario = replace(_resumed(), sessions=(replace(session, launches=(launch,)),))

        with pytest.raises(ValueError, match="shorter than Claude Code's own words"):
            Builder(scenario, UNTIL).files()

    def test_a_results_own_words_are_as_long_as_the_script_says(self) -> None:
        use = ToolUse("Read", "notes.md", took=1, characters=4, gave="soup")

        assert _result(use, None) == "soup"
        with pytest.raises(ValueError, match="words are 4 characters, not 5"):
            _result(replace(use, characters=5), None)

    def test_a_denied_calls_result_is_an_error_in_claude_codes_words_for_it(
        self,
    ) -> None:
        """A hook's block and a rule's name the kind `permission-rule`, the
        person's `user-rejected`."""
        _, counting, gears = _transcripts(Builder(SCENARIO, UNTIL))
        denied = [
            line
            for file in (counting, gears)
            for line in _lines(file)
            if "toolDenialKind" in line
        ]

        assert [
            (line["toolDenialKind"], block["is_error"], block["content"][:29])
            for line in denied
            for block in _blocks(line, "tool_result")
        ] == [
            ("permission-rule", True, "PreToolUse:Bash hook error: ["),
            ("permission-rule", True, "Permission to use Bash has be"),
            ("user-rejected", True, "The user doesn't want to proc"),
        ]
        assert [line["toolUseResult"][:6] for line in denied] == [
            "Error:",
            "Error:",
            "User r",
        ]

    def test_a_denied_call_whose_result_is_no_error_is_refused(self) -> None:
        session = _resumed().sessions[0]
        denied = Prompt(
            at=0,
            source="typed",
            characters=20,
            steps=(
                Call(
                    at=5,
                    tokens=Tokens(input=10),
                    tools=(
                        ToolUse("Bash", "ls", took=1, characters=60, denied="rule"),
                    ),
                ),
            ),
        )
        launch = Launch(versions=(("claude-code", "2.1.317"),), prompts=(denied,))
        scenario = replace(_resumed(), sessions=(replace(session, launches=(launch,)),))

        with pytest.raises(ValueError, match="A denied call's result is an error"):
            Builder(scenario, UNTIL).files()

    def test_the_stop_hooks_are_a_summary_after_the_runs_last_call(self) -> None:
        """Each that failed reports its error before it, under the run's
        `toolUseID`."""
        lines = _lines(_transcripts(Builder(SCENARIO, UNTIL))[2])
        (summary,) = [
            line for line in lines if line.get("subtype") == "stop_hook_summary"
        ]
        (error,) = [
            line
            for line in lines
            if line["type"] == "attachment"
            and line["attachment"]["type"] == "hook_non_blocking_error"
        ]
        last = [
            line for line in lines if line.get("message", {}).get("id") == "msg_0002"
        ][-1]

        assert error["parentUuid"] == last["uuid"]
        assert summary["parentUuid"] == error["uuid"]
        assert summary["timestamp"] == last["timestamp"]
        assert summary["hookInfos"] == [
            {"command": "log_ride.sh", "durationMs": 40},
            {"command": "sync_notes.sh", "durationMs": 1_210},
        ]
        assert summary["hookErrors"] == [error["attachment"]["stderr"]]
        assert summary["preventedContinuation"] is False
        assert (
            error["attachment"]["hookEvent"],
            error["attachment"]["command"],
            error["attachment"]["toolUseID"],
        ) == ("Stop", "sync_notes.sh", summary["toolUseID"])

    def test_a_hooks_error_is_no_message_a_request_sends(self) -> None:
        lines = _lines(_transcripts(Builder(SCENARIO, UNTIL))[2])
        (error,) = [
            line
            for line in lines
            if line["type"] == "attachment"
            and line["attachment"]["type"] == "hook_non_blocking_error"
        ]
        asked = [line for line in lines if line["type"] == "api-request"]

        assert lines.index(error) < lines.index(asked[2])
        assert (asked[2]["keep"], len(asked[2]["tail"])) == (6, 2)

    def test_hooks_that_differ_on_keeping_the_run_from_ending_are_refused(
        self,
    ) -> None:
        """Claude Code says it of all a summary's hooks at once."""
        resumed = _resumed()
        (session,) = resumed.sessions
        first, *rest = session.launches
        (prompt,) = first.prompts
        hooks = (HookRun("a.sh", took_ms=3), HookRun("b.sh", took_ms=4, held=True))
        held = replace(prompt, hooks=hooks)
        launches = (replace(first, prompts=(held,)), *rest)
        other = replace(resumed, sessions=(replace(session, launches=launches),))

        with pytest.raises(ValueError, match="all its hooks at once"):
            Builder(other, UNTIL).files()

    def test_invented_words_are_as_long_as_asked(self) -> None:
        assert [len(text(length)) for length in (0, 1, 57, 58, 4_096)] == [
            0,
            1,
            57,
            58,
            4_096,
        ]
