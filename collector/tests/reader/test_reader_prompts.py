"""A transcript's file read into its whole publication: each rule of the reading of its prompts, its Calls and their sending times on a file built for it."""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema

from pilot_collector.reader import read
from tests import support
from tests.reader.support import FORKED, SETTINGS, _forked, _read, _sources
from tests.support import (
    AGENT,
    Line,
    assistant,
    chained,
    cost,
    filed,
    moment,
    queue,
    recorded,
    request,
    result,
    sent,
    synthetic,
    taken,
    typed,
    user,
)

NOTIFIED = (
    "<task-notification>\n<task-id>b7wq2k</task-id>\n<status>completed</status>\n"
    "<summary>The dye vat settled</summary>\n</task-notification>"
)


"""A task notification, as a background task's end is announced."""


def _sends(publication: PublicationSchema) -> list[tuple[str, datetime | None]]:
    """Each Call's `message_id` and when it was sent."""
    return [(call.message_id, call.sent_at) for call in publication.calls]


class TestPrompts:
    def test_a_prompt_is_a_user_line_whose_source_claude_code_names(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                user(0, "Warp the loom.", promptSource="sdk"),
                user(10, "Tie on.", promptSource="typed"),
                user(20, "A shed finished.", promptSource="system"),
                user(30, "Beat.", promptSource="queued"),
                user(40, "Weave on.", promptSource="suggestion_accepted"),
            ],
        )

        (launch,) = publication.launches
        assert [
            (prompt.received_at, prompt.source, prompt.characters)
            for prompt in launch.prompts
        ] == [
            (moment(0), "sdk", 14),
            (moment(10), "typed", 7),
            (moment(20), "system", 16),
            (moment(30), "queued", 5),
            (moment(40), "suggestion_accepted", 9),
        ]

    @pytest.mark.parametrize(
        ("fields", "source"),
        [
            ({"turnOrigin": "human"}, "typed"),
            ({"turnOrigin": "sdk"}, "sdk"),
            ({"turnOrigin": "task_notification"}, "system"),
            ({"origin": {"kind": "human"}}, "typed"),
            ({"origin": {"kind": "task-notification"}}, "system"),
            ({"turnOrigin": "scheduled"}, "scheduled"),
            ({"origin": {"kind": "peer"}}, "peer"),
            ({"turnOrigin": "sdk", "origin": {"kind": "human"}}, "sdk"),
            ({"promptSource": "queued", "turnOrigin": "human"}, "queued"),
            (
                {"promptSource": "system", "origin": {"kind": "peer"}, "isMeta": True},
                "system",
            ),
            (
                {
                    "turnOrigin": "task_notification",
                    "permissionMode": "default",
                    "entrypoint": "cli",
                },
                "system",
            ),
        ],
    )
    def test_an_older_fields_word_is_read_in_the_newer_where_it_means_the_same(
        self, fields: dict[str, Any], source: str, tmp_path: Path
    ) -> None:
        publication = _read(tmp_path, [user(0, "Warp the loom.", **fields)])

        assert _sources(publication) == [source]

    @pytest.mark.parametrize(
        ("entrypoint", "mode", "source"),
        [
            ("cli", "default", "typed"),
            ("cli", "acceptEdits", "typed"),
            ("sdk-cli", "bypassPermissions", "sdk"),
            ("sdk-ts", "default", "sdk"),
        ],
    )
    def test_an_older_prompt_that_names_no_source_is_read_by_its_entry_point(
        self, entrypoint: str, mode: str, source: str, tmp_path: Path
    ) -> None:
        """Before Claude Code 2.1.161 a prompt a person typed or a caller
        sent names no source: `sdk` in a headless session, `typed` in an
        interactive one."""
        older = user(0, "Warp the loom.", permissionMode=mode, entrypoint=entrypoint)

        publication = _read(tmp_path, [older, assistant(4, output=3)])

        assert _sources(publication) == [source]
        assert [call.prompt for call in publication.calls] == [1]

    @pytest.mark.parametrize(
        "line",
        [
            user(5, "Warp the loom."),
            user(5, "Warp the loom.", permissionMode="default"),
            user(5, "Warp the loom.", entrypoint="cli"),
            user(5, "Warp the loom.", permissionMode="default", entrypoint="desktop"),
            user(5, [{"type": "text", "text": "[Request interrupted by user]"}]),
            user(5, "The skill's words.", isMeta=True, origin={"kind": "human"}),
            user(
                5,
                "The skill's words.",
                isMeta=True,
                permissionMode="default",
                entrypoint="cli",
            ),
            user(5, "What came before.", isCompactSummary=True),
            result(5),
            taken(5, "! ls looms", "bash"),
            chained(
                "attachment",
                5,
                attachment={
                    "type": "hook_additional_context",
                    "content": ["Mind the selvedge."],
                    "hookEvent": "UserPromptSubmit",
                },
            ),
        ],
        ids=[
            "no word",
            "no word, a permission mode and no entry point",
            "no word, an entry point and no permission mode",
            "no word, an entry point neither headless nor interactive",
            "an interruption",
            "a skill's words",
            "a skill's words, in an older session",
            "a compaction's summary",
            "a tool's result",
            "a message taken in the middle of a run of another mode",
            "a hook's added context",
        ],
    )
    def test_a_line_whose_source_claude_code_does_not_name_is_no_prompt(
        self, line: Line, tmp_path: Path
    ) -> None:
        publication = _read(tmp_path, [typed(0), line, assistant(9, output=3)])

        assert _sources(publication) == ["typed"]
        assert [call.prompt for call in publication.calls] == [1]

    def test_a_prompts_length_is_its_words_a_lists_text_blocks_together(
        self, tmp_path: Path
    ) -> None:
        blocks = [
            {"type": "text", "text": "Match this "},
            {"type": "image", "source": {"type": "base64", "data": "aGVkZGxl"}},
            {"type": "text", "text": "twill."},
        ]

        publication = _read(tmp_path, [typed(0, "Schußfaden"), typed(5, blocks)])

        (launch,) = publication.launches
        assert [prompt.characters for prompt in launch.prompts] == [10, 17]

    def test_a_prompt_that_waited_was_received_when_it_was_queued(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                queue("enqueue", 0, "Warp the loom."),
                queue("dequeue", 2),
                user(2.5, "Warp the loom.", promptSource="sdk"),
            ],
        )

        (launch,) = publication.launches
        assert launch.started_at == moment(0)
        assert [prompt.received_at for prompt in launch.prompts] == [moment(0)]

    def test_a_prompt_takes_the_queues_first_of_its_text_and_no_other(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                queue("enqueue", 10, "A shed finished."),
                queue("enqueue", 11, "Beat."),
                queue("enqueue", 12, "Beat."),
                typed(20, "Tie on."),
                queue("dequeue", 30),
                user(31, "Beat.", promptSource="queued"),
                queue("dequeue", 40),
                user(41, [{"type": "text", "text": "Beat."}], promptSource="queued"),
                queue("dequeue", 50),
                user(51, "Beat.", promptSource="queued"),
                queue("dequeue", 60),
                user(61, "A shed finished.", promptSource="system"),
            ],
        )

        (launch,) = publication.launches
        assert [prompt.received_at for prompt in launch.prompts] == [
            moment(0),
            moment(20),
            moment(11),
            moment(12),
            moment(51),
            moment(10),
        ]

    def test_a_prompt_the_queue_let_go_of_lends_no_later_one_its_time(
        self, tmp_path: Path
    ) -> None:
        """A `remove` names the prompt it takes out by its text, and one
        that names none takes none out; a `popAll` empties the queue."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                queue("enqueue", 20, "Tie on."),
                queue("enqueue", 21, "Weave on."),
                queue("popAll", 22, "Tie on.\nWeave on."),
                queue("enqueue", 30, "Thread the heddles."),
                queue("remove", 31),
                queue("enqueue", 40, "Beat."),
                queue("remove", 42, "Beat."),
                user(100, "Beat.", promptSource="queued"),
                user(110, "Tie on.", promptSource="queued"),
                user(120, "Weave on.", promptSource="queued"),
                user(130, "Thread the heddles.", promptSource="queued"),
            ],
        )

        (launch,) = publication.launches
        assert [prompt.received_at for prompt in launch.prompts] == [
            moment(0),
            moment(100),
            moment(110),
            moment(120),
            moment(30),
        ]

    def test_a_message_taken_in_the_middle_of_a_run_is_a_prompt(
        self, tmp_path: Path
    ) -> None:
        """A task notification reads `system` and a person's message
        `queued`, received when it was queued, else at its own time; the
        Calls after it follow it."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01", output=3),
                queue("enqueue", 5, NOTIFIED),
                taken(8, NOTIFIED, "task-notification"),
                assistant(9, "msg_02", output=3),
                queue("enqueue", 10, "Beat."),
                taken(13, [{"type": "text", "text": "Beat."}]),
                assistant(14, "msg_03", output=3),
                taken(20, "Weave on."),
                assistant(21, "msg_04", output=3),
            ],
        )

        (launch,) = publication.launches
        assert [
            (prompt.received_at, prompt.source, prompt.characters)
            for prompt in launch.prompts
        ] == [
            (moment(0), "typed", 14),
            (moment(5), "system", len(NOTIFIED)),
            (moment(10), "queued", 5),
            (moment(20), "queued", 9),
        ]
        assert [call.prompt for call in publication.calls] == [1, 2, 3, 4]

    def test_one_a_remove_took_out_of_the_queue_first_was_received_when_queued(
        self, tmp_path: Path
    ) -> None:
        """Claude Code writes the queue's `remove` of a message it takes in
        the middle of a run before the attachment or after it."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                queue("enqueue", 10, "Beat."),
                queue("enqueue", 11, "Tie on."),
                queue("remove", 12, "Tie on."),
                queue("remove", 12, "Beat."),
                assistant(12.5, "msg_01", output=3),
                taken(13, "Beat."),
                taken(13, "Tie on."),
                queue("enqueue", 20, "Weave on."),
                taken(22, "Weave on."),
                queue("remove", 22, "Weave on."),
            ],
        )

        (launch,) = publication.launches
        assert [prompt.received_at for prompt in launch.prompts] == [
            moment(0),
            moment(10),
            moment(11),
            moment(20),
        ]

    def test_one_takes_its_text_out_of_the_queue(self, tmp_path: Path) -> None:
        """So a later prompt of its text was received at its own time."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                queue("enqueue", 10, "Beat."),
                taken(13, "Beat."),
                user(100, "Beat.", promptSource="queued"),
            ],
        )

        (launch,) = publication.launches
        assert [prompt.received_at for prompt in launch.prompts] == [
            moment(0),
            moment(10),
            moment(100),
        ]

    def test_a_process_that_exits_lends_the_next_one_none_a_remove_took_out(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                queue("enqueue", 10, "Beat."),
                queue("remove", 11, "Beat."),
                cost(),
                typed(60),
                taken(70, "Beat."),
            ],
        )

        assert [
            [prompt.received_at for prompt in launch.prompts]
            for launch in publication.launches
        ] == [[moment(0)], [moment(60), moment(70)]]

    def test_a_sub_agents_message_taken_in_the_middle_of_a_run_is_no_prompt(
        self, tmp_path: Path
    ) -> None:
        lines = [user(0, "Count the heddles."), taken(3, "Beat."), assistant(4)]

        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert [call.prompt for call in publication.calls] == [None]

    def test_a_queued_prompt_a_process_never_took_lends_the_next_process_no_time(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                queue("enqueue", 10, "Beat."),
                cost(),
                user(100, "Beat.", promptSource="queued"),
            ],
        )

        assert [
            [prompt.received_at for prompt in launch.prompts]
            for launch in publication.launches
        ] == [[moment(0)], [moment(100)]]


class TestCalls:
    def test_a_call_is_its_responses_lines_and_its_facts_the_last_ones(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4.0, "msg_01", input=12, cache_read=900, output=1),
                assistant(4.5, "msg_01", input=12, cache_read=900, output=1),
                assistant(
                    5.25,
                    "msg_01",
                    input=12,
                    cache_write_5m=40,
                    cache_write_1h=700,
                    cache_read=900,
                    output=318,
                ),
                result(8),
                assistant(9, "msg_02", "claude-haiku-4-5", output=6),
            ],
        )

        first, second = publication.calls
        assert first.message_id == "msg_01"
        assert first.completed_at == moment(5.25)
        assert first.model == "claude-opus-4-5"
        assert first.tokens == {
            "input": 12,
            "cache_write_5m": 40,
            "cache_write_1h": 700,
            "cache_read": 900,
            "output": 318,
        }
        assert (second.message_id, second.model) == ("msg_02", "claude-haiku-4-5")
        assert second.tokens == {"output": 6}

    def test_a_call_is_placed_by_its_first_line(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01", output=1),
                assistant(5, "msg_02", output=2),
                assistant(6, "msg_01", output=9),
                assistant(7, "msg_03", output=3),
            ],
        )

        assert [
            (call.message_id, call.completed_at, call.tokens)
            for call in publication.calls
        ] == [
            ("msg_01", moment(6), {"output": 9}),
            ("msg_02", moment(5), {"output": 2}),
            ("msg_03", moment(7), {"output": 3}),
        ]

    def test_a_call_follows_the_prompt_before_its_first_line(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                assistant(0, "msg_01", output=1),
                typed(1),
                assistant(4, "msg_02", output=1),
                typed(5, "Tie on."),
                assistant(6, "msg_02", output=7),
                assistant(7, "msg_03", output=1),
                cost(),
                typed(60, "Beat."),
                assistant(64, "msg_04", output=1),
            ],
        )

        assert [(call.message_id, call.prompt) for call in publication.calls] == [
            ("msg_01", None),
            ("msg_02", 1),
            ("msg_03", 2),
            ("msg_04", 3),
        ]

    def test_a_line_claude_code_wrote_itself_is_no_call(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01", output=3),
                assistant(5, "5c0e-a1", "<synthetic>") | {"isApiErrorMessage": True},
            ],
        )

        assert [call.message_id for call in publication.calls] == ["msg_01"]

    def test_a_sub_agents_calls_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = [
            user(0, "Count the heddles."),
            assistant(3, "msg_07", input=5, output=1),
            assistant(4, "msg_07", input=5, output=22),
        ]

        (call,) = read(filed(tmp_path, lines, AGENT), SETTINGS).publication.calls

        assert (call.message_id, call.completed_at) == ("msg_07", moment(4))
        assert call.tokens == {"input": 5, "output": 22}


class TestTheLabellersCalls:
    """The Calls the labeller reads in what a reading took, which it is
    handed: every assistant line's `message.id`, in the order of its first
    (`labeller.md` § Names both sides compute)."""

    def test_a_line_claude_code_wrote_itself_and_one_with_no_time_are_among_them(
        self, tmp_path: Path
    ) -> None:
        untimed = assistant(6, "msg_untimed")
        del untimed["timestamp"]

        taken = read(
            filed(
                tmp_path,
                [
                    typed(0),
                    assistant(4, "msg_01", output=1),
                    synthetic(5, "API Error: 529 overloaded"),
                    untimed,
                    assistant(7, "msg_02", output=1),
                    assistant(8, "msg_01", output=2),
                ],
            ),
            SETTINGS,
        )

        assert taken.calls == ("msg_01", "msg_synthetic", "msg_untimed", "msg_02")
        assert [call.message_id for call in taken.publication.calls] == [
            "msg_01",
            "msg_02",
        ]

    def test_a_forks_copies_of_its_parents_calls_are_among_them(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _forked(), AGENT)
        recorded(tmp_path, **FORKED)

        taken = read(named, SETTINGS)

        assert taken.calls == ("msg_01", "msg_02", "msg_03")
        assert [call.message_id for call in taken.publication.calls] == ["msg_03"]

    @pytest.mark.parametrize(
        ("cut", "calls"),
        [(0, ("msg_01", "msg_02")), (40, ("msg_01",))],
        ids=["it parses", "it does not"],
    )
    def test_the_files_last_line_with_no_newline_yet_is_read_where_it_parses(
        self, tmp_path: Path, cut: int, calls: tuple[str, ...]
    ) -> None:
        whole = support.content([typed(0), assistant(4, "msg_01", output=3)])
        begun = support.content([assistant(9, "msg_02", output=5)])[: -1 - cut]

        taken = read(filed(tmp_path, whole + begun), SETTINGS)

        assert taken.calls == calls
        assert [call.message_id for call in taken.publication.calls] == ["msg_01"]


class TestASendingTime:
    def test_a_call_was_sent_when_the_request_its_lines_name_was_written(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                request(1, "request-1"),
                sent(assistant(4, "msg_01", output=1), "request-1"),
                sent(assistant(5, "msg_01", output=3), "request-1"),
                result(6),
                request(6.5, "request-2"),
                sent(assistant(9, "msg_02"), "request-2"),
            ],
        )

        assert _sends(publication) == [("msg_01", moment(1)), ("msg_02", moment(6.5))]

    def test_a_retried_request_was_sent_when_the_last_its_call_names_was(
        self, tmp_path: Path
    ) -> None:
        """A retry writes its request line again, and the Call names the
        last."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                request(1, "request-1"),
                request(1.3, "request-2"),
                sent(assistant(4, "msg_01"), "request-2"),
            ],
        )

        assert _sends(publication) == [("msg_01", moment(1.3))]

    def test_a_call_that_names_no_request_was_sent_at_none(
        self, tmp_path: Path
    ) -> None:
        """A version that records no send writes no request line, and no
        `requestRef` names one."""
        publication = _read(
            tmp_path, [typed(0), request(1), assistant(4, "msg_01", output=1)]
        )

        assert _sends(publication) == [("msg_01", None)]

    def test_a_request_its_file_holds_no_line_of_was_sent_at_none(
        self, tmp_path: Path
    ) -> None:
        """A fork's requests are written in its main thread's file, and a
        history copied in names those of the file it was copied from."""
        publication = _read(
            tmp_path,
            [typed(0), request(1), sent(assistant(4), "a-request-of-another-file")],
        )

        assert _sends(publication) == [("msg_01", None)]

    def test_a_request_written_after_its_calls_first_line_is_not_its_send(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                sent(assistant(4, "msg_01", output=1)),
                request(4.5),
                sent(assistant(5, "msg_01", output=3)),
            ],
        )

        assert _sends(publication) == [("msg_01", None)]

    def test_the_request_written_before_a_responses_lines_is_the_next_calls(
        self, tmp_path: Path
    ) -> None:
        """Claude Code may write the next request before the lines of the
        response it follows."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                request(1, "request-1"),
                request(4.2, "request-2"),
                sent(assistant(4, "msg_01"), "request-1"),
                sent(assistant(9, "msg_02"), "request-2"),
            ],
        )

        assert _sends(publication) == [("msg_01", moment(1)), ("msg_02", moment(4.2))]

    def test_a_request_a_call_named_and_those_before_it_are_no_later_calls(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                request(1, "request-1"),
                request(2, "request-2"),
                sent(assistant(4, "msg_01"), "request-2"),
                sent(assistant(9, "msg_02"), "request-1"),
                sent(assistant(12, "msg_03"), "request-2"),
            ],
        )

        assert _sends(publication) == [
            ("msg_01", moment(2)),
            ("msg_02", None),
            ("msg_03", None),
        ]

    def test_a_line_claude_code_wrote_itself_takes_no_request(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                request(1),
                sent(synthetic(2, "API Error: 529 overloaded")),
                sent(assistant(4)),
            ],
        )

        assert _sends(publication) == [("msg_01", moment(1))]

    def test_a_sub_agents_calls_are_sent_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = [
            user(0, "Count the heddles."),
            request(1),
            sent(assistant(3, "msg_07")),
        ]

        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert _sends(publication) == [("msg_07", moment(1))]
