"""A transcript's file read into its whole publication: each rule of the reading of a Call's own choices, its compactions, its chain and its cache misses on a file built for it."""

from pathlib import Path
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema

from pilot_collector.reader import UnreadableError, read
from tests.reader.support import SETTINGS, _read, _sources
from tests.support import (
    AGENT,
    Line,
    answering,
    assistant,
    boundary,
    chained,
    fallback,
    fell_back,
    filed,
    finished,
    linked,
    moment,
    request,
    requesting,
    result,
    sent,
    summary,
    synthetic,
    typed,
    user,
)

CHOICES = (
    "requested_model",
    "effort",
    "stop_reason",
    "thinking_tokens",
    "attributed_skill",
    "attributed_plugin",
)


"""What Claude Code records of a Call's own choices."""


def _chains(publication: PublicationSchema) -> list[tuple[str | None, int | None]]:
    """Each Call's predecessor and the compaction its chain crossed."""
    return [(call.predecessor, call.compaction) for call in publication.calls]


def _missed(**spent: int) -> list[Line]:
    """A prompt and two Calls, the first leaving 1,000 tokens in the cache
    and the second spending `spent`: a chain."""
    return linked(
        [
            typed(0),
            assistant(4, "msg_01", cache_write_5m=1_000),
            assistant(9, "msg_02", "claude-opus-4-5", **spent),
        ]
    )


class TestOwnChoices:
    def test_a_calls_choices_are_what_its_lines_name(self, tmp_path: Path) -> None:
        (call,) = _read(
            tmp_path,
            [
                typed(0),
                finished(assistant(4, output=12), 60, "max_tokens")
                | {
                    "requestedModel": "claude-opus-4-1",
                    "effort": "high",
                    "attributionSkill": "loom:warping",
                    "attributionPlugin": "loom",
                },
            ],
        ).calls

        assert (call.model, call.requested_model) == (
            "claude-opus-4-5",
            "claude-opus-4-1",
        )
        assert (call.effort, call.attributed_skill, call.attributed_plugin) == (
            "high",
            "loom:warping",
            "loom",
        )
        assert (call.thinking_tokens, call.stop_reason) == (60, "max_tokens")

    def test_a_model_asked_for_that_answered_is_none(self, tmp_path: Path) -> None:
        """Pilot refuses a `requested_model` that is the Call's `model`."""
        (call,) = _read(
            tmp_path,
            [typed(0), assistant(4) | {"requestedModel": "claude-opus-4-5"}],
        ).calls

        assert call.requested_model is None

    def test_a_fallback_block_names_the_model_asked_for(self, tmp_path: Path) -> None:
        """A fallback's request may name the model that answered it."""
        (call,) = _read(
            tmp_path,
            [
                typed(0),
                answering(4, "msg_01", fallback("claude-opus-4-1"))
                | {"requestedModel": "claude-opus-4-5"},
                assistant(5) | {"requestedModel": "claude-opus-4-5"},
            ],
        ).calls

        assert call.requested_model == "claude-opus-4-1"

    def test_a_fallbacks_line_names_the_model_its_requests_call_asked_for(
        self, tmp_path: Path
    ) -> None:
        """It follows the Call, and names the request the Call answered."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01") | {"requestId": "req_01"},
                assistant(9, "msg_02") | {"requestId": "req_02"},
                assistant(10, "msg_02") | {"requestId": "req_02"},
                fell_back(10.2, "req_02", "claude-opus-4-1"),
            ],
        )

        assert [
            (call.message_id, call.requested_model) for call in publication.calls
        ] == [
            ("msg_01", None),
            ("msg_02", "claude-opus-4-1"),
        ]

    def test_a_fallbacks_line_that_names_no_calls_request_is_none(
        self, tmp_path: Path
    ) -> None:
        (call,) = _read(
            tmp_path,
            [
                typed(0),
                assistant(4) | {"requestId": "req_01"},
                fell_back(4.2, "req_of_no_call", "claude-opus-4-1"),
            ],
        ).calls

        assert call.requested_model is None

    def test_a_calls_thinking_and_end_are_its_last_lines(self, tmp_path: Path) -> None:
        (call,) = _read(
            tmp_path,
            [
                typed(0),
                finished(assistant(4, output=3), 12, "refusal"),
                finished(assistant(5, output=40), 31, "max_tokens"),
            ],
        ).calls

        assert (call.thinking_tokens, call.stop_reason) == (31, "max_tokens")

    @pytest.mark.parametrize("ended", ["end_turn", "tool_use", None])
    def test_an_ordinary_end_is_no_stop_reason(
        self, ended: str | None, tmp_path: Path
    ) -> None:
        (call,) = _read(tmp_path, [typed(0), finished(assistant(4), 0, ended)]).calls

        assert (call.thinking_tokens, call.stop_reason) == (0, None)

    def test_a_choice_the_lines_name_once_is_the_calls(self, tmp_path: Path) -> None:
        """Before Claude Code 2.1.293 a Call's effort is on some of its
        lines alone."""
        (call,) = _read(
            tmp_path,
            [
                typed(0),
                assistant(4) | {"effort": "medium", "attributionSkill": "loom"},
                assistant(5, output=8),
            ],
        ).calls

        assert (call.effort, call.attributed_skill) == ("medium", "loom")

    def test_an_older_calls_lines_record_no_choice(self, tmp_path: Path) -> None:
        """Its lines name no model asked for, effort or attribution, count
        no thinking tokens, and, before Claude Code 2.1.300, its last line
        may say no end."""
        (call,) = _read(tmp_path, [typed(0), assistant(4), assistant(5)]).calls

        assert call.model_dump(include=set(CHOICES)) == dict.fromkeys(CHOICES)

    def test_a_sub_agents_choices_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = [
            user(0, "Count the heddles."),
            finished(assistant(3, "msg_07", "claude-haiku-4-5"), 9, "refusal")
            | {"requestedModel": "claude-opus-4-5", "effort": "low"},
        ]

        (call,) = read(filed(tmp_path, lines, AGENT), SETTINGS).publication.calls

        assert (call.requested_model, call.effort) == ("claude-opus-4-5", "low")
        assert (call.thinking_tokens, call.stop_reason) == (9, "refusal")


class TestCompactions:
    def test_a_compaction_is_a_boundary_with_what_its_record_gives(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            boundary(30, "manual", 160_400, postTokens=21_300, durationMs=38_000),
            summary(29.7),
            assistant(40, "msg_02"),
            boundary(90, "auto", 171_000, postTokens=19_800, durationMs=41_500),
        ]

        publication = _read(tmp_path, linked(lines))

        assert [made.model_dump() for made in publication.compactions] == [
            {
                "at": moment(30),
                "trigger": "manual",
                "tokens_before": 160_400,
                "tokens_after": 21_300,
                "duration_ms": 38_000,
            },
            {
                "at": moment(90),
                "trigger": "auto",
                "tokens_before": 171_000,
                "tokens_after": 19_800,
                "duration_ms": 41_500,
            },
        ]

    def test_a_version_that_records_neither_gives_no_tokens_after_and_no_duration(
        self, tmp_path: Path
    ) -> None:
        """Before Claude Code 2.1.126 a boundary's record holds its trigger
        and the tokens before it alone."""
        lines = [user(0), assistant(4, "msg_01"), boundary(30, before=88_000)]

        (made,) = read(filed(tmp_path, lines, AGENT), SETTINGS).publication.compactions

        assert (made.trigger, made.tokens_before) == ("auto", 88_000)
        assert (made.tokens_after, made.duration_ms) == (None, None)

    def test_its_summary_is_no_prompt(self, tmp_path: Path) -> None:
        lines = [typed(0), assistant(4, "msg_01"), boundary(30), summary(29.7)]

        assert _sources(_read(tmp_path, linked(lines))) == ["typed"]

    def test_a_system_line_of_another_subtype_is_none(self, tmp_path: Path) -> None:
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            chained("system", 6, subtype="turn_duration", durationMs=6_000),
        ]

        assert _read(tmp_path, linked(lines)).compactions == []

    def test_a_boundary_that_carries_no_record_is_named(self, tmp_path: Path) -> None:
        unrecorded = boundary(30)
        del unrecorded["compactMetadata"]

        with pytest.raises(UnreadableError, match="line 2 is not a line .* KeyError"):
            _read(tmp_path, [typed(0), unrecorded])


class TestACallsChain:
    def test_its_predecessor_is_the_nearest_call_up_its_chain(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            requesting(4, "toolu_01", message_id="msg_01"),
            result(6, "toolu_01"),
            typed(8),
            assistant(10, "msg_02", output=1),
            assistant(11, "msg_02", output=5),
            assistant(14, "msg_03"),
        ]

        assert _chains(_read(tmp_path, linked(lines))) == [
            (None, None),
            ("msg_01", None),
            ("msg_02", None),
        ]

    def test_a_chain_from_a_parallel_tool_call_lands_on_the_call_before(
        self, tmp_path: Path
    ) -> None:
        """Each result follows its own request's line, so the next Call's
        chain reaches a line of the Call before that is not its last."""
        lines = linked(
            [
                typed(0),
                requesting(4, "toolu_01", message_id="msg_01"),
                requesting(4.1, "toolu_02", message_id="msg_01"),
                result(7, "toolu_02"),
                result(6, "toolu_01"),
                assistant(9, "msg_02"),
            ]
        )
        lines[4]["parentUuid"] = "line-2"

        assert _chains(_read(tmp_path, lines)) == [(None, None), ("msg_01", None)]

    def test_a_rewind_follows_the_call_it_went_back_to(self, tmp_path: Path) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                typed(8),
                assistant(10, "msg_02"),
                typed(20),
                assistant(24, "msg_03"),
            ]
        )
        lines[4]["parentUuid"] = "line-2"

        assert _chains(_read(tmp_path, lines)) == [
            (None, None),
            ("msg_01", None),
            ("msg_01", None),
        ]

    def test_a_line_claude_code_wrote_itself_is_no_predecessor(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            synthetic(6, "No response requested."),
            assistant(9, "msg_02"),
        ]

        assert _chains(_read(tmp_path, linked(lines)))[1] == ("msg_01", None)

    def test_a_chain_that_crosses_a_compaction_names_it_and_goes_on_past_it(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            boundary(30),
            summary(29.7),
            assistant(40, "msg_02"),
            assistant(44, "msg_03"),
            boundary(70),
            summary(69.7),
            typed(80),
            assistant(84, "msg_04"),
        ]

        assert _chains(_read(tmp_path, linked(lines))) == [
            (None, None),
            ("msg_01", 1),
            ("msg_02", None),
            ("msg_03", 2),
        ]

    def test_a_boundary_continues_the_line_it_names_whichever_lies_before_it(
        self, tmp_path: Path
    ) -> None:
        """A compaction the person asked for names the last line of the
        turn before the request."""
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                typed(8, "/compact"),
                assistant(9, "msg_02"),
                boundary(30, "manual"),
                summary(29.7),
                assistant(40, "msg_03"),
            ]
        )
        assert lines[4]["logicalParentUuid"] == "line-4"
        lines[4]["logicalParentUuid"] = "line-2"

        assert _chains(_read(tmp_path, lines))[2] == ("msg_01", 1)

    def test_a_boundary_that_names_no_line_of_the_file_leaves_its_compaction_alone(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                boundary(30),
                summary(29.7),
                assistant(40, "msg_02"),
            ]
        )
        lines[2]["logicalParentUuid"] = "a-line-of-another-file"

        assert _chains(_read(tmp_path, lines)) == [(None, None), (None, 1)]

    def test_the_nearest_of_the_compactions_a_chain_crosses_is_the_calls(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            boundary(30),
            summary(29.7),
            boundary(50),
            summary(49.7),
            assistant(60, "msg_02"),
        ]

        publication = _read(tmp_path, linked(lines))

        assert len(publication.compactions) == 2
        assert _chains(publication)[1] == ("msg_01", 2)

    @pytest.mark.parametrize(
        "follows",
        [None, "a-line-of-another-file", "line-4"],
        ids=["no line", "a line the file does not hold", "a line after it"],
    )
    def test_a_chain_that_reaches_no_call_has_no_predecessor(
        self, follows: str | None, tmp_path: Path
    ) -> None:
        """A chain's first Call, one after a line in the middle of the file
        that follows none, and one whose chain leaves the file or turns back
        on itself."""
        lines = linked(
            [typed(0), assistant(4, "msg_01"), typed(10), assistant(14, "msg_02")]
        )
        lines[2]["parentUuid"] = follows

        assert _chains(_read(tmp_path, lines)) == [(None, None), (None, None)]

    @pytest.mark.parametrize(
        "between",
        [
            [requesting(4.1, "toolu_01", message_id="msg_01"), result(6, "toolu_01")],
            [
                chained("system", 5, subtype="turn_duration", durationMs=1_000),
                chained("system", 6, subtype="turn_duration", durationMs=1_000),
            ],
        ],
        ids=["a tool's result before its request's line", "a `system` line"],
    )
    def test_a_chain_goes_on_through_a_line_written_before_the_line_it_follows(
        self, between: list[Line], tmp_path: Path
    ) -> None:
        """Claude Code writes some lines before the line their `parentUuid`
        names."""
        lines = linked(
            [typed(0), assistant(4, "msg_01"), *between, assistant(9, "msg_02")]
        )
        early = [lines[at] for at in (0, 1, 3, 2, 4)]

        assert _chains(_read(tmp_path, lines)) == [(None, None), ("msg_01", None)]
        assert _chains(_read(tmp_path, early)) == [(None, None), ("msg_01", None)]

    def test_a_chain_goes_on_through_a_line_written_after_the_call_it_leads_from(
        self, tmp_path: Path
    ) -> None:
        """The line a Call's chain waits for is written once two later Calls
        have begun."""
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                chained("system", 5, subtype="turn_duration", durationMs=1_000),
                chained("system", 6, subtype="turn_duration", durationMs=1_000),
                assistant(9, "msg_02"),
                typed(12),
                assistant(14, "msg_03"),
            ]
        )
        late = [lines[at] for at in (0, 1, 3, 4, 5, 6, 2)]

        assert _chains(_read(tmp_path, late)) == [
            (None, None),
            ("msg_01", None),
            ("msg_02", None),
        ]

    def test_a_chain_crosses_a_boundary_written_after_the_line_that_follows_it(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                boundary(30),
                summary(29.7),
                assistant(40, "msg_02"),
            ]
        )
        early = [lines[at] for at in (0, 1, 3, 2, 4)]

        assert _chains(_read(tmp_path, early)) == [(None, None), ("msg_01", 1)]

    def test_a_chain_passes_a_line_of_its_own_call(self, tmp_path: Path) -> None:
        """A Call's second line is written before its first, which it
        follows."""
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                typed(8),
                assistant(10, "msg_02", output=1),
                assistant(11, "msg_02", output=5),
                assistant(14, "msg_03"),
            ]
        )
        early = [lines[at] for at in (0, 1, 2, 4, 3, 5)]

        assert _chains(_read(tmp_path, early)) == [
            (None, None),
            ("msg_01", None),
            ("msg_02", None),
        ]

    def test_a_chain_passes_a_call_that_began_later_in_the_file(
        self, tmp_path: Path
    ) -> None:
        """A predecessor is an earlier Call: `msg_03`'s chain runs through
        `msg_02`'s line, written after `msg_03` began."""
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                typed(8),
                assistant(10, "msg_02"),
                typed(12),
                assistant(14, "msg_03"),
            ]
        )
        late = [lines[at] for at in (0, 1, 2, 4, 5, 3)]

        publication = _read(tmp_path, late)

        assert [call.message_id for call in publication.calls] == [
            "msg_01",
            "msg_03",
            "msg_02",
        ]
        assert _chains(publication) == [
            (None, None),
            ("msg_01", None),
            ("msg_01", None),
        ]

    def test_a_sub_agents_chain_is_read_as_a_main_threads(self, tmp_path: Path) -> None:
        lines = linked(
            [
                user(0),
                assistant(4, "msg_01"),
                boundary(30),
                summary(29.7),
                assistant(40, "msg_02"),
            ]
        )

        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert len(publication.compactions) == 1
        assert _chains(publication) == [(None, None), ("msg_01", 1)]


class TestACacheMiss:
    @pytest.mark.parametrize(
        ("spent", "missed"),
        [
            ({"cache_read": 1_000, "cache_write_5m": 50}, False),
            ({"cache_read": 500, "cache_write_5m": 550}, False),
            ({"cache_read": 499, "cache_write_5m": 551}, True),
            ({"cache_write_5m": 899}, False),
            ({"cache_write_5m": 900}, True),
            ({"input": 900}, True),
            ({"cache_read": 300, "cache_write_5m": 5_000}, True),
        ],
        ids=[
            "read all",
            "half unread",
            "more than half unread",
            "under nine tenths",
            "nine tenths",
            "its input counts",
            "more than was left",
        ],
    )
    def test_a_call_missed_where_more_than_half_of_what_was_left_was_unread(
        self, spent: dict[str, int], missed: bool, tmp_path: Path
    ) -> None:
        """DB 546: of the lesser of what its predecessor left and its own
        context, and with that context at least nine tenths of what was
        left."""
        publication = _read(tmp_path, _missed(**spent))

        assert [call.miss_cause for call in publication.calls] == [
            None,
            "unknown" if missed else None,
        ]

    def test_a_call_with_no_predecessor_missed_nothing(self, tmp_path: Path) -> None:
        lines = [typed(0), assistant(4, "msg_01", cache_write_5m=1_000)]

        assert _read(tmp_path, linked(lines)).calls[0].miss_cause is None
        assert (
            _read(tmp_path, _missed(cache_write_5m=1_000)[:2]).calls[0].miss_cause
            is None
        )

    def test_what_a_predecessor_left_is_what_it_read_and_wrote(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01", cache_read=600, cache_write_1h=400),
                assistant(9, "msg_02", cache_read=400, cache_write_5m=600),
            ]
        )

        assert _read(tmp_path, lines).calls[1].miss_cause == "unknown"

    @pytest.mark.parametrize(
        ("changed", "cause"),
        [
            ({"model": "claude-haiku-4-5"}, "model"),
            ({"effort": "low"}, "model"),
            ({"version": "2.1.318"}, "version"),
            ({}, "unknown"),
        ],
        ids=["the model", "the effort", "the version", "nothing"],
    )
    def test_a_cause_is_what_changed_from_its_predecessor(
        self, changed: dict[str, str], cause: str, tmp_path: Path
    ) -> None:
        lines = _missed(cache_write_5m=1_000)
        lines[1] |= {"effort": "high"}
        lines[2] |= {"effort": "high"} | {
            name: value for name, value in changed.items() if name != "model"
        }
        if "model" in changed:
            lines[2]["message"]["model"] = changed["model"]

        assert _read(tmp_path, lines).calls[1].miss_cause == cause

    def test_an_effort_one_of_them_names_alone_changed_nothing(
        self, tmp_path: Path
    ) -> None:
        lines = _missed(cache_write_5m=1_000)
        lines[2] |= {"effort": "low"}

        assert _read(tmp_path, lines).calls[1].miss_cause == "unknown"

    def test_a_chain_that_crossed_a_compaction_is_the_first_cause(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01", cache_write_5m=1_000),
                boundary(500),
                summary(499.7),
                assistant(510, "msg_02", model="claude-haiku-4-5", cache_write_5m=950),
            ]
        )

        assert _read(tmp_path, lines).calls[1].miss_cause == "compaction"

    @pytest.mark.parametrize(
        ("written", "seconds", "cause"),
        [
            ("cache_write_5m", 304, "unknown"),
            ("cache_write_5m", 304.001, "ttl"),
            ("cache_write_1h", 3_604, "unknown"),
            ("cache_write_1h", 3_604.001, "ttl"),
        ],
        ids=[
            "five minutes",
            "past five minutes",
            "an hour",
            "past an hour",
        ],
    )
    def test_a_wait_past_what_its_predecessor_left_lasts_is_ttl(
        self, written: str, seconds: float, cause: str, tmp_path: Path
    ) -> None:
        """What a Call wrote to the cache that lasts an hour lasts an hour,
        and anything else five minutes; the wait runs from the predecessor's
        completion to the Call's completion, where it names no request."""
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01", "claude-opus-4-5", **{written: 1_000}),
                assistant(seconds, "msg_02", cache_write_5m=1_000),
            ]
        )

        assert _read(tmp_path, lines).calls[1].miss_cause == cause

    def test_a_wait_runs_to_the_calls_sending_time(self, tmp_path: Path) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01", cache_write_5m=1_000),
                request(300),
                sent(assistant(900, "msg_02", cache_write_5m=1_000)),
            ]
        )

        assert _read(tmp_path, lines).calls[1].miss_cause == "unknown"

    def test_a_predecessor_that_is_not_the_call_before_is_a_rewind(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01", cache_write_5m=1_000),
                typed(8),
                assistant(10, "msg_02", cache_read=1_000),
                typed(20),
                assistant(24, "msg_03", cache_write_5m=1_000),
            ]
        )
        lines[4]["parentUuid"] = "line-2"

        assert [call.miss_cause for call in _read(tmp_path, lines).calls] == [
            None,
            None,
            "rewind",
        ]

    @pytest.mark.parametrize(
        ("first", "second", "cause"),
        [
            ({"shapeHash": "a1"}, {"shapeHash": "b2"}, "system"),
            ({"shapeHash": "a1"}, {}, "unknown"),
            ({"keep": 3, "tail": ["d", "e"]}, {"keep": 4, "tail": ["f"]}, "history"),
            ({"keep": 3, "tail": ["d", "e"]}, {"keep": 5, "tail": []}, "unknown"),
            ({"keep": 3, "tail": ["d", "e"]}, {"keep": 0, "tail": ["f"]}, "unknown"),
        ],
        ids=[
            "another shape",
            "a shape one names alone",
            "fewer kept than were sent",
            "all kept",
            "none kept",
        ],
    )
    def test_a_cause_is_what_its_request_sent_unlike_its_predecessors(
        self,
        first: dict[str, Any],
        second: dict[str, Any],
        cause: str,
        tmp_path: Path,
    ) -> None:
        lines = linked(
            [
                typed(0),
                request(1, "request-1", **first),
                sent(assistant(4, "msg_01", cache_write_5m=1_000), "request-1"),
                request(5, "request-2", **second),
                sent(assistant(9, "msg_02", cache_write_5m=1_000), "request-2"),
            ]
        )

        assert _read(tmp_path, lines).calls[1].miss_cause == cause

    @pytest.mark.parametrize(
        ("causes", "cause"),
        [
            ({"model"}, "model"),
            ({"ttl"}, "ttl"),
            ({"rewind"}, "rewind"),
            ({"version"}, "version"),
            ({"system"}, "system"),
            ({"history"}, "history"),
            ({"model", "ttl"}, "model"),
            ({"ttl", "rewind"}, "ttl"),
            ({"rewind", "version"}, "rewind"),
            ({"version", "system"}, "version"),
            ({"system", "history"}, "system"),
        ],
        ids=lambda given: "+".join(sorted(given)) if isinstance(given, set) else None,
    )
    def test_the_first_cause_that_holds_is_the_calls(
        self, causes: set[str], cause: str, tmp_path: Path
    ) -> None:
        """The third Call misses: it follows the second, which read what the
        first left, or with a rewind the first."""
        lines = linked(
            [
                typed(0),
                request(1, "request-1", shapeHash="a1", keep=0, tail=["a", "b", "c"]),
                sent(assistant(4, "msg_01", cache_write_5m=1_000), "request-1"),
                typed(6),
                request(7, "request-2", shapeHash="a1", keep=3, tail=["d"]),
                sent(assistant(8, "msg_02", cache_read=1_000), "request-2"),
                typed(10),
                request(
                    310 if "ttl" in causes else 11,
                    "request-3",
                    shapeHash="b2" if "system" in causes else "a1",
                    keep=1 if "history" in causes else 4,
                    tail=["e"],
                ),
                sent(
                    assistant(
                        312 if "ttl" in causes else 12,
                        "msg_03",
                        "claude-haiku-4-5" if "model" in causes else "claude-opus-4-5",
                        cache_write_5m=1_000,
                    ),
                    "request-3",
                ),
            ]
        )
        if "rewind" in causes:
            lines[6]["parentUuid"] = "line-2"
        if "version" in causes:
            lines[8]["version"] = "2.1.318"

        assert [call.miss_cause for call in _read(tmp_path, lines).calls] == [
            None,
            None,
            cause,
        ]

    def test_a_sub_agents_misses_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = _missed(cache_write_5m=1_000)[1:]
        named = filed(tmp_path, [user(0, "Count the threads."), *lines], AGENT)

        assert [
            call.miss_cause for call in read(named, SETTINGS).publication.calls
        ] == [
            None,
            "unknown",
        ]
