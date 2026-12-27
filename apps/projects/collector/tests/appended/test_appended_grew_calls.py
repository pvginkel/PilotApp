"""A transcript's file read from its boundary on (F152.15): the appended publication of a file that grew, its Calls, events, compactions and their sending times from the boundary on."""

import json
from pathlib import Path
from typing import Any

import pytest
from pilot_scenario import SCENARIO, Builder, Scenario

from pilot_collector import VERSION
from pilot_collector.carry import Requested
from pilot_collector.home import transcript
from pilot_collector.reader import Read, UnreadableError, read
from pilot_collector.reader_thread import NotContinuedError
from tests.appended.support import (
    SETTINGS,
    _added,
    _continuing,
    _grown,
    _held,
    _places,
    _ticks,
    filed_again,
)
from tests.reader.test_reader import UNTIL, _resumed
from tests.support import (
    AGENT,
    answering,
    assistant,
    boundary,
    erred,
    fallback,
    fell_back,
    filed,
    finished,
    hooked,
    interruption,
    linked,
    moment,
    request,
    requesting,
    result,
    retried,
    sent,
    summary,
    typed,
)


class TestAFileThatGrew:
    def test_it_is_published_appended_on_what_the_carry_was_built_on(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")]),
            linked([assistant(14, "msg_03")], "grown"),
        )

        publication = grown.publication
        assert publication.appended is not None
        assert publication.appended.builds_on.model_dump() == {
            "file_size": before.publication.file_size,
            "file_modified_at": before.publication.file_modified_at,
            "collector": VERSION,
        }
        assert publication.file_size > before.publication.file_size
        assert _places(publication) == (2, 1, 2, 1)
        assert [call.message_id for call in publication.calls] == ["msg_02", "msg_03"]

    @pytest.mark.parametrize(
        ("scenario", "read_whole", "read_on"),
        [(SCENARIO, 3, 85), (_resumed(), 0, 11)],
        ids=["the scenario", "a resumed thread"],
    )
    def test_a_scenarios_file_grown_a_line_at_a_time_reads_as_its_whole(
        self, scenario: Scenario, read_whole: int, read_on: int, tmp_path: Path
    ) -> None:
        """At every step the appended publication, on what Pilot held, is
        the whole one of the file as it then stands, and the carry it leaves
        the whole reading's (F152.16). The steps read whole instead are
        those from a line that goes back in the chain, behind the boundary,
        until the next Call begins and the boundary has passed that line."""
        builder = Builder(scenario, UNTIL)
        builder.write(tmp_path)
        appended = whole_instead = 0
        for file in builder.files():
            if not file.path.endswith(".jsonl"):
                continue
            named = transcript(tmp_path / "projects", tmp_path / file.path)
            assert named is not None
            named.path.write_bytes(b"")
            held: Read | None = None
            last: str | None = None
            behind = False
            for line in file.content.splitlines(keepends=True):
                with named.path.open("ab") as grown:
                    grown.write(line)
                added = json.loads(line)
                follows, last = last, added.get("uuid", last)
                try:
                    whole = read(named, SETTINGS)
                except UnreadableError:
                    assert held is None
                    continue
                if held is not None:
                    try:
                        taken = read(named, SETTINGS, held.carry)
                    except NotContinuedError:
                        assert behind or added["parentUuid"] not in (None, follows)
                        behind = True
                        whole_instead += 1
                    else:
                        behind = False
                        was = _held(held.publication, taken.publication)
                        assert was == whole.publication
                        assert taken.carry == whole.carry
                        appended += 1
                held = whole
        assert (whole_instead, appended) == (read_whole, read_on)

    def test_a_file_with_lines_written_early_grown_a_line_at_a_time_reads_as_its_whole(
        self, tmp_path: Path
    ) -> None:
        """Lines written before the line they follow: a tool's result, a
        `system` line a Call's first line apart from its own, a compaction's
        summary and a response's second line. At every step the file is
        read whole instead, or its appended publication on what Pilot held
        is the whole one, with the whole reading's carry."""
        lines = linked(
            [
                typed(0),
                requesting(4, "toolu_01", message_id="msg_01"),
                result(6, "toolu_01"),
                assistant(9, "msg_02"),
                typed(10),
                assistant(11, "msg_03"),
                *_ticks(2),
                assistant(14, "msg_04"),
                typed(15),
                assistant(16, "msg_05"),
                boundary(30),
                summary(29.7),
                assistant(40, "msg_06", output=1),
                assistant(41, "msg_06", output=5),
                typed(50),
                assistant(54, "msg_07"),
                typed(60),
                assistant(64, "msg_08"),
            ]
        )
        written = [
            lines[at]
            for at in (0, 2, 1, 3, 4, 5, 7, 8, 6, 9, 10, 12, 11, 14, 13, 15, 16, 17, 18)
        ]
        named = filed(tmp_path, written[:1])
        held = read(named, SETTINGS)
        appended, stopped = 0, set()
        for line in written[1:]:
            _added(named, [line])
            whole = read(named, SETTINGS)
            try:
                taken = read(named, SETTINGS, held.carry)
            except NotContinuedError as stop:
                stopped.add(str(stop))
            else:
                assert _held(held.publication, taken.publication) == whole.publication
                assert taken.carry == whole.carry
                appended += 1
            held = whole

        assert [
            (call.predecessor, call.compaction) for call in whole.publication.calls
        ] == [
            (None, None),
            ("msg_01", None),
            ("msg_02", None),
            ("msg_03", None),
            ("msg_04", None),
            ("msg_05", 1),
            ("msg_06", None),
            ("msg_07", None),
        ]
        assert stopped == {
            "a line follows one before its boundary that is not the last there",
            "a line before its boundary follows one written from it on",
        }
        assert appended == 4

    def test_a_line_awaited_before_the_boundary_stays_in_the_carry(
        self, tmp_path: Path
    ) -> None:
        first = linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")])
        first[0]["parentUuid"] = "a-line-of-another-file"

        _, grown = _grown(
            tmp_path, first, _continuing("line-3", [typed(12), assistant(14, "msg_03")])
        )

        assert grown.publication.appended is not None
        assert grown.carry.stands.calls == 2
        assert grown.carry.stands.awaited == ("a-line-of-another-file",)

    def test_a_line_awaited_at_the_files_first_line_stays_in_the_carry_once(
        self, tmp_path: Path
    ) -> None:
        """A sub-agent's file whose first line is its first Call's, following
        a line of another file: the boundary is the file's start, and every
        reading from it on carries that line's id once, as the whole reading
        does."""
        lines = linked([assistant(4, "msg_01"), *_ticks(3)])
        lines[0]["parentUuid"] = "a-line-of-another-file"
        named = filed(tmp_path, lines[:1], AGENT)
        held = read(named, SETTINGS)
        for line in lines[1:]:
            _added(named, [line])
            whole = read(named, SETTINGS)

            taken = read(named, SETTINGS, held.carry)

            assert taken.carry.stands.byte == 0
            assert taken.carry.stands.awaited == ("a-line-of-another-file",)
            assert taken.carry == whole.carry
            held = taken

    def test_the_boundarys_call_takes_what_its_later_lines_say(
        self, tmp_path: Path
    ) -> None:
        """A Call's facts are settled once the next has begun, and not
        before."""
        _, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01", output=2)]),
            linked([assistant(6, "msg_01", output=31)], "grown"),
        )

        (call,) = grown.publication.calls
        assert (call.tokens, call.completed_at) == ({"output": 31}, moment(6))
        assert grown.carry.stands.calls == 0

    def test_the_boundarys_call_takes_its_choices_from_its_lines_from_there_on(
        self, tmp_path: Path
    ) -> None:
        """Each lies on a line of the Call's own."""
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    answering(4, "msg_01", fallback("claude-opus-4-1"))
                    | {"effort": "high", "attributionSkill": "loom:warping"},
                ]
            ),
            _continuing(
                "line-2",
                [finished(assistant(6, "msg_01", output=31), 12, "max_tokens")],
            ),
        )

        (call,) = grown.publication.calls
        assert (call.requested_model, call.effort, call.attributed_skill) == (
            "claude-opus-4-1",
            "high",
            "loom:warping",
        )
        assert (call.thinking_tokens, call.stop_reason) == (12, "max_tokens")
        assert (
            _held(before.publication, grown.publication)
            == read(filed_again(tmp_path), SETTINGS).publication
        )

    def test_a_fallbacks_line_from_the_boundary_on_names_the_boundarys_call(
        self, tmp_path: Path
    ) -> None:
        """Claude Code writes it after the lines of the Call it names."""
        _, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01") | {"requestId": "req_01"}]),
            _continuing("line-2", [fell_back(4.2, "req_01", "claude-opus-4-1")]),
        )

        (call,) = grown.publication.calls
        assert call.requested_model == "claude-opus-4-1"

    def test_a_result_from_the_boundary_on_reaches_its_request(
        self, tmp_path: Path
    ) -> None:
        _, grown = _grown(
            tmp_path,
            linked([typed(0), requesting(4, "toolu_01")]),
            linked([result(7, "toolu_01", "twill")], "grown"),
        )

        (call,) = grown.publication.calls
        (asked,) = call.tool_calls
        assert (asked.returned_at, asked.result_characters) == (moment(7), 5)

    def test_the_boundarys_call_reaches_its_predecessor_behind_its_first_line(
        self, tmp_path: Path
    ) -> None:
        """Pilot takes a predecessor before the boundary by its name."""
        _, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")]),
            _continuing("line-3", [assistant(14, "msg_03")]),
        )

        assert [
            (call.message_id, call.predecessor) for call in grown.publication.calls
        ] == [("msg_02", "msg_01"), ("msg_03", "msg_02")]

    def test_the_boundarys_call_names_a_compaction_it_crossed_before_its_first_line(
        self, tmp_path: Path
    ) -> None:
        """The compaction lies before the boundary, so the call carries
        none, places its next after it and names it by its place among the
        transcript's."""
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    boundary(30),
                    summary(29.7),
                    assistant(40, "msg_02"),
                ]
            ),
            _continuing("line-5", [assistant(42, "msg_02")]),
        )

        publication = grown.publication
        assert _places(publication) == (2, 1, 2, 2)
        assert publication.compactions == []
        (call,) = publication.calls
        assert (call.predecessor, call.compaction) == ("msg_01", 1)
        assert (
            _held(before.publication, publication)
            == read(filed_again(tmp_path), SETTINGS).publication
        )

    def test_the_boundarys_call_was_sent_when_its_request_before_its_first_line_was(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    request(5, "request-2"),
                    sent(assistant(9, "msg_02"), "request-2"),
                ]
            ),
            _continuing(
                "line-3",
                [
                    typed(10),
                    request(11, "request-3"),
                    sent(assistant(14, "msg_03"), "request-3"),
                ],
            ),
        )

        assert [
            (call.message_id, call.sent_at) for call in grown.publication.calls
        ] == [("msg_02", moment(5)), ("msg_03", moment(11))]
        assert grown.carry.stands.requests == (Requested("request-3", moment(11)),)

    def test_a_later_call_was_sent_when_its_request_before_the_boundary_was(
        self, tmp_path: Path
    ) -> None:
        """Claude Code may write the next request before the lines of the
        response it follows, the boundary's Call's."""
        named = filed(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    request(5, "request-2"),
                    request(9.5, "request-3"),
                    sent(assistant(9, "msg_02"), "request-2"),
                ]
            ),
        )
        before = read(named, SETTINGS)
        _added(
            named, _continuing("line-3", [sent(assistant(12, "msg_03"), "request-3")])
        )

        grown = read(named, SETTINGS, before.carry)

        assert [
            (call.message_id, call.sent_at) for call in grown.publication.calls
        ] == [("msg_02", moment(5)), ("msg_03", moment(9.5))]
        assert (
            _held(before.publication, grown.publication)
            == read(named, SETTINGS).publication
        )

    @pytest.mark.parametrize(
        ("changed", "cause"),
        [
            ({}, "unknown"),
            ({"model": "claude-haiku-4-5"}, "model"),
            ({"effort": "low"}, "model"),
            ({"sent": 400}, "ttl"),
            ({"version": "2.1.318"}, "version"),
            ({"shapeHash": "b2"}, "system"),
            ({"keep": 2}, "history"),
            ({"cache_read": 1_000}, None),
        ],
        ids=[
            "nothing",
            "the model",
            "the effort",
            "the wait",
            "the version",
            "the shape",
            "the history",
            "no miss",
        ],
    )
    def test_the_boundarys_call_misses_by_what_its_predecessor_behind_it_left(
        self, changed: dict[str, Any], cause: str | None, tmp_path: Path
    ) -> None:
        """Its own request's line lies behind the boundary too."""
        at = changed.get("sent", 6)
        boundarys = assistant(
            at + 3,
            "msg_02",
            changed.get("model", "claude-opus-4-5"),
            cache_write_5m=1_000 - changed.get("cache_read", 0),
            cache_read=changed.get("cache_read", 0),
        ) | {"effort": changed.get("effort", "high")}
        if "version" in changed:
            boundarys["version"] = changed["version"]
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    request(
                        1, "request-1", shapeHash="a1", keep=0, tail=["a", "b", "c"]
                    ),
                    sent(
                        assistant(4, "msg_01", cache_write_5m=1_000)
                        | {"effort": "high"},
                        "request-1",
                    ),
                    request(
                        at,
                        "request-2",
                        shapeHash=changed.get("shapeHash", "a1"),
                        keep=changed.get("keep", 3),
                        tail=["d"],
                    ),
                    sent(boundarys, "request-2"),
                ]
            ),
            _continuing("line-3", [assistant(at + 9, "msg_03", cache_read=1_000)]),
        )

        whole = read(filed_again(tmp_path), SETTINGS)
        assert [call.miss_cause for call in grown.publication.calls] == [cause, None]
        assert _held(before.publication, grown.publication) == whole.publication
        assert grown.carry == whole.carry

    def test_the_boundarys_call_is_a_rewind_to_the_call_its_line_leads_to(
        self, tmp_path: Path
    ) -> None:
        first = linked(
            [
                typed(0),
                assistant(4, "msg_01", cache_write_5m=1_000),
                typed(6),
                assistant(8, "msg_02", cache_read=1_000),
                typed(10),
                assistant(12, "msg_03", cache_write_5m=1_000),
            ]
        )
        first[4]["parentUuid"] = "line-2"
        before, grown = _grown(
            tmp_path,
            first,
            _continuing("line-6", [assistant(16, "msg_04", cache_read=1_000)]),
        )

        assert [call.miss_cause for call in grown.publication.calls] == ["rewind", None]
        assert (
            _held(before.publication, grown.publication)
            == read(filed_again(tmp_path), SETTINGS).publication
        )

    def test_an_event_before_the_first_call_is_its_from_the_boundary_on(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            [typed(0), retried(1), assistant(4, "msg_01")],
            [assistant(9, "msg_02")],
        )

        first, _ = grown.publication.calls
        assert [(event.kind, event.at) for event in first.events] == [
            ("api_retry", moment(1))
        ]
        whole = read(filed_again(tmp_path), SETTINGS)
        assert _held(before.publication, grown.publication) == whole.publication
        assert grown.carry == whole.carry

    def test_an_event_from_the_boundary_on_is_the_call_before_its(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            [typed(0), assistant(2, "msg_01"), retried(3), assistant(4, "msg_02")],
            [interruption(5), erred(6), assistant(9, "msg_03")],
        )

        assert [
            [event.kind for event in call.events] for call in grown.publication.calls
        ] == [["interrupt", "api_error"], []]
        assert (
            _held(before.publication, grown.publication)
            == read(filed_again(tmp_path), SETTINGS).publication
        )

    def test_a_compaction_from_the_boundary_on_is_placed_after_those_before_it(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    boundary(30, postTokens=9_000),
                    summary(29.7),
                    assistant(40, "msg_02"),
                ]
            ),
            _continuing(
                "line-5",
                [boundary(70, "manual"), summary(69.7), assistant(80, "msg_03")],
            ),
        )

        publication = grown.publication
        assert _places(publication) == (2, 1, 2, 2)
        assert [(made.at, made.trigger) for made in publication.compactions] == [
            (moment(70), "manual")
        ]
        assert [
            (call.message_id, call.predecessor, call.compaction)
            for call in publication.calls
        ] == [("msg_02", "msg_01", 1), ("msg_03", "msg_02", 2)]
        assert grown.carry.stands.compactions == 2
        assert (grown.carry.stands.leads.call, grown.carry.stands.leads.compaction) == (
            "msg_02",
            2,
        )
        assert (
            _held(before.publication, publication)
            == read(filed_again(tmp_path), SETTINGS).publication
        )

    def test_a_stop_hooks_summary_from_the_boundary_on_publishes_its_prompt_again(
        self, tmp_path: Path
    ) -> None:
        """With the runs of the summaries before the boundary, and at its
        place among the Transcript's."""
        first = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                hooked(5, "tidy.sh", prevented=True),
                assistant(8, "msg_02"),
            ]
        )
        before, grown = _grown(
            tmp_path,
            first,
            _continuing("line-4", [hooked(9, "notes.sh", run="hooks-2")]),
        )

        publication = grown.publication
        assert _places(publication) == (2, 1, 1, 1)
        (launch,) = publication.launches
        assert [
            (prompt.received_at, [run.command for run in prompt.hook_runs])
            for prompt in launch.prompts
        ] == [(moment(0), ["tidy.sh", "notes.sh"])]
        whole = read(filed_again(tmp_path), SETTINGS)
        assert _held(before.publication, publication) == whole.publication
        assert grown.carry == whole.carry

    def test_a_summary_from_the_boundary_on_of_a_prompt_taken_there_is_its(
        self, tmp_path: Path
    ) -> None:
        """The Prompt the carry holds is not published again."""
        _, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01")]),
            _continuing(
                "line-2",
                [
                    typed(10, "Beat the weft."),
                    assistant(14, "msg_02"),
                    hooked(15, "notes.sh"),
                ],
            ),
        )

        publication = grown.publication
        assert _places(publication) == (1, 1, 2, 1)
        (launch,) = publication.launches
        assert [
            [run.command for run in prompt.hook_runs] for prompt in launch.prompts
        ] == [["notes.sh"]]
