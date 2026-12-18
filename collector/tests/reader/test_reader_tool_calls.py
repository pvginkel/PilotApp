"""A transcript's file read into its whole publication: each rule of the reading of its tool calls, their denials and its file edits on a file built for it."""

from pathlib import Path
from typing import Any

import pytest
from pilot_collection.publication import PublishedToolCallSchema

from pilot_collector.reader import read
from tests.reader.support import INTERRUPTED, SETTINGS, _read, _tool_call, _tool_calls
from tests.support import (
    AGENT,
    DIRECTORY,
    assistant,
    denied,
    filed,
    moment,
    requesting,
    result,
    typed,
    user,
)


class TestToolCalls:
    def test_a_tool_call_is_a_calls_request_with_the_result_that_names_its_id(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01", output=1),
                requesting(4.5, "toolu_01", "Read", {"file_path": "warp.md"}),
                requesting(5, "toolu_02", "Bash", {"command": "ls looms"}),
                result(7, "toolu_02", "twill\nsatin", error=False),
                result(9, "toolu_01", "Sixty ends."),
                requesting(12, "toolu_03", "Grep", {"pattern": "weft"}, "msg_02"),
            ],
        )

        first, second = publication.calls
        assert [
            (asked.tool_use_id, asked.tool, asked.requested_at, asked.returned_at)
            for asked in first.tool_calls
        ] == [
            ("toolu_01", "Read", moment(4.5), moment(9)),
            ("toolu_02", "Bash", moment(5), moment(7)),
        ]
        assert [asked.tool_use_id for asked in second.tool_calls] == ["toolu_03"]
        assert first.completed_at == moment(5)

    def test_a_request_no_result_reached_has_no_fact_of_one(
        self, tmp_path: Path
    ) -> None:
        asked = _tool_call(tmp_path, requesting(4))

        assert asked.returned_at is None
        assert (asked.failed, asked.interrupted) == (False, False)
        assert asked.exit_code is None
        assert (asked.result_characters, asked.saved_characters) == (None, None)

    def test_a_request_and_a_result_written_twice_are_one_tool_call(
        self, tmp_path: Path
    ) -> None:
        asked = _tool_call(
            tmp_path,
            requesting(4),
            result(6, said="Twill."),
            requesting(60),
            result(66, said="Twill and satin."),
        )

        assert (asked.requested_at, asked.returned_at) == (moment(4), moment(6))
        assert asked.result_characters == 6

    def test_a_result_that_names_no_request_of_the_file_is_no_tool_calls(
        self, tmp_path: Path
    ) -> None:
        asked = _tool_call(
            tmp_path, result(2, "toolu_00"), requesting(4), result(6, "toolu_09")
        )

        assert (asked.tool_use_id, asked.returned_at) == ("toolu_01", None)

    def test_a_line_claude_code_wrote_itself_requests_no_tool(
        self, tmp_path: Path
    ) -> None:
        synthetic = requesting(5, "toolu_02", message_id="5c0e-a1")
        synthetic["message"]["model"] = "<synthetic>"

        asked = _tool_call(tmp_path, requesting(4), synthetic)

        assert asked.tool_use_id == "toolu_01"

    def test_a_sub_agents_tool_calls_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = [
            user(0, "Count the heddles."),
            requesting(3, given={"command": "wc -l heddles"}),
            result(5, said="Exit code 1\nwc: heddles", error=True),
        ]

        (call,) = read(filed(tmp_path, lines, AGENT), SETTINGS).publication.calls

        (asked,) = call.tool_calls
        assert (asked.tool, asked.first_argument) == ("Bash", "wc -l heddles")
        assert (asked.returned_at, asked.failed) == (moment(5), True)
        assert asked.exit_code == 1

    @pytest.mark.parametrize(
        ("tool", "server"),
        [
            ("mcp__loomhouse__list_patterns", "loomhouse"),
            ("mcp__plugin_dye_vat__mix", "plugin_dye_vat"),
            ("Bash", None),
            ("mcp_tools", None),
            ("mcp__loomhouse", None),
            ("Weave__mcp__twill", None),
        ],
    )
    def test_an_mcp_servers_tool_names_its_server(
        self, tool: str, server: str | None, tmp_path: Path
    ) -> None:
        asked = _tool_call(tmp_path, requesting(4, tool=tool, given={"query": "x"}))

        assert (asked.tool, asked.mcp_server) == (tool, server)

    @pytest.mark.parametrize(
        ("given", "argument"),
        [
            ({"command": "ls looms", "description": "List the looms"}, "ls looms"),
            (
                {"replace_all": False, "file_path": "warp.md", "old_string": "a"},
                "warp.md",
            ),
            ({"limit": 5, "ids": ["a", "b"], "query": "twill"}, "twill"),
            ({"command": "cd looms &&\n  ls\nwc -l *"}, "cd looms &&"),
            ({"command": "\n  \n  ls looms\n"}, "  ls looms"),
            ({"command": "ls looms\r\nwc"}, "ls looms"),
            ({"command": " \n", "description": "Nothing"}, None),
            ({"todos": [{"content": "Tie on"}], "merge": True}, None),
            ({}, None),
        ],
        ids=[
            "the first of its input",
            "the first that is text",
            "past a number and a list",
            "cut to a line",
            "its first line that is not blank",
            "a line a carriage return ends",
            "a blank text",
            "no text",
            "no input",
        ],
    )
    def test_its_argument_is_the_first_text_of_its_input_cut_to_a_line(
        self, given: dict[str, Any], argument: str | None, tmp_path: Path
    ) -> None:
        asked = _tool_call(tmp_path, requesting(4, tool="Loom", given=given))

        assert asked.first_argument == argument

    @pytest.mark.parametrize(
        ("given", "argument"),
        [
            (
                {
                    "description": "Count the heddles",
                    "prompt": "Count every heddle.",
                    "subagent_type": "Explore",
                },
                "Count the heddles",
            ),
            (
                {
                    "subagent_type": "Explore",
                    "description": "Count the heddles",
                    "prompt": "Count every heddle.",
                },
                "Count the heddles",
            ),
            (
                {
                    "model": "haiku",
                    "description": "Count the heddles",
                    "prompt": "Count every heddle.",
                },
                "Count the heddles",
            ),
            (
                {"description": "\n Count the heddles\nand the reeds"},
                " Count the heddles",
            ),
            ({"subagent_type": "Explore", "prompt": "Count every heddle."}, None),
        ],
        ids=[
            "its description first",
            "its type first",
            "a model first",
            "cut to a line",
            "no description",
        ],
    )
    def test_an_agent_calls_argument_is_its_description(
        self, given: dict[str, Any], argument: str | None, tmp_path: Path
    ) -> None:
        asked = _tool_call(tmp_path, requesting(4, tool="Agent", given=given))

        assert asked.first_argument == argument

    @pytest.mark.parametrize(
        ("error", "failed"), [(True, True), (False, False), (None, False)]
    )
    def test_it_failed_where_its_result_is_an_error(
        self, error: bool | None, failed: bool, tmp_path: Path
    ) -> None:
        asked = _tool_call(tmp_path, requesting(4), result(6, error=error))

        assert asked.failed is failed

    @pytest.mark.parametrize(
        ("tool", "said", "error", "exit_code"),
        [
            ("Bash", "Exit code 2\nls: no looms", True, 2),
            ("Bash", "Exit code 137", True, 137),
            ("Bash", "Exit code -1\nKilled", True, -1),
            ("Bash", "The command timed out.", True, None),
            ("Bash", "ls: no looms\nExit code 2", True, None),
            ("Bash", "Exit code 2 was the last run's.", True, None),
            ("Bash", "Exit code 2\nls: no looms", False, None),
            ("Bash", "twill", False, None),
            ("Loom", "Exit code 2\nThe shed jammed.", True, None),
        ],
        ids=[
            "an error that opens with it",
            "an error that is it alone",
            "a negative one",
            "an error that names none",
            "an error that names one further on",
            "an error that opens with the words and no line of them",
            "a result that is no error",
            "a command that exited with 0",
            "another tool's error",
        ],
    )
    def test_an_exit_code_is_the_one_a_commands_error_opens_with(
        self, tool: str, said: str, error: bool, exit_code: int | None, tmp_path: Path
    ) -> None:
        asked = _tool_call(
            tmp_path, requesting(4, tool=tool), result(6, said=said, error=error)
        )

        assert asked.exit_code == exit_code

    @pytest.mark.parametrize(
        ("said", "error", "record", "interrupted"),
        [
            ("twi", False, {"stdout": "twi", "interrupted": True}, True),
            ("twill", False, {"stdout": "twill", "interrupted": False}, False),
            (INTERRUPTED, True, f"Error: {INTERRUPTED}", True),
            (f"Exit code 145\n{INTERRUPTED}\nCommand aborted", True, None, True),
            ("Interrupted by user", True, "Interrupted by user", True),
            (f"{INTERRUPTED} was what the log said.", True, None, False),
            (f"The log:\n{INTERRUPTED}", True, None, False),
            (INTERRUPTED, False, {"stdout": INTERRUPTED, "interrupted": False}, False),
            ("Interrupted by user input on the loom.", True, None, False),
            ("Done.", None, "interrupted", False),
        ],
        ids=[
            "the command's record says so",
            "the command's record says not",
            "an error that is Claude Code's words for it",
            "an error that opens with them past the exit code",
            "an error that is the words of a file's tool",
            "an error that opens with the words and no line of them",
            "an error that quotes them further on",
            "an output that is the words, and no error",
            "an error that opens with other words",
            "a record that is a text",
        ],
    )
    def test_it_was_interrupted_where_its_record_or_its_error_says_so(
        self,
        said: str,
        error: bool | None,
        record: Any,
        interrupted: bool,
        tmp_path: Path,
    ) -> None:
        asked = _tool_call(
            tmp_path, requesting(4), result(6, said=said, error=error, record=record)
        )

        assert asked.interrupted is interrupted

    def test_its_results_size_is_the_characters_of_its_text(
        self, tmp_path: Path
    ) -> None:
        blocks = [
            {"type": "text", "text": "Schußfaden, "},
            {"type": "image", "source": {"type": "base64", "data": "aGVkZGxl"}},
            {"type": "tool_reference", "tool_name": "mcp__loomhouse__list_patterns"},
            {"type": "text", "text": "twill."},
        ]
        publication = _read(
            tmp_path,
            [
                typed(0),
                requesting(4, "toolu_01"),
                requesting(4, "toolu_02"),
                requesting(4, "toolu_03"),
                result(6, "toolu_01", "Schußfaden"),
                result(7, "toolu_02", blocks),
                result(8, "toolu_03", [blocks[2]]),
            ],
        )

        assert [asked.result_characters for asked in _tool_calls(publication)] == [
            10,
            18,
            0,
        ]


HOOK = "PreToolUse:Bash hook error: [guard.sh]: The loom is locked."


"""A result in Claude Code's words for a hook's block of a Bash call."""


def _denied(projects: Path, said: str, kind: str | None) -> PublishedToolCallSchema:
    """The one tool call of a file whose result is an error saying `said`,
    its line naming `kind` as its `toolDenialKind`."""
    returned = result(5, said=said, error=True)
    return _tool_call(
        projects, requesting(4), returned if kind is None else denied(returned, kind)
    )


class TestDenials:
    def test_a_hooks_block_is_a_denial_by_a_hook_whatever_kind_its_line_names(
        self, tmp_path: Path
    ) -> None:
        for kind in ("permission-rule", "user-rejected", None):
            asked = _denied(tmp_path, HOOK, kind)

            assert (asked.denial_kind, asked.failed) == ("hook", True)

    def test_a_rule_and_the_person_deny_by_the_kind_the_line_names(
        self, tmp_path: Path
    ) -> None:
        said = "Permission to use Bash has been denied."

        assert [
            _denied(tmp_path, said, kind).denial_kind
            for kind in ("permission-rule", "user-rejected")
        ] == ["rule", "person"]

    def test_a_kind_the_collector_has_no_word_for_is_published_in_claude_codes(
        self, tmp_path: Path
    ) -> None:
        said = "Permission to use Bash has been denied."

        assert _denied(tmp_path, said, "classifier").denial_kind == "classifier"

    def test_an_older_denial_names_no_kind(self, tmp_path: Path) -> None:
        """Before 2.1.201 the words do not say who denied the call."""
        said = "The user doesn't want to proceed with this tool use."

        assert _denied(tmp_path, said, None).denial_kind is None

    def test_a_call_the_person_interrupted_is_no_denial(self, tmp_path: Path) -> None:
        asked = _denied(tmp_path, "The session ended before the loom.", "interrupted")

        assert (asked.denial_kind, asked.interrupted) == (None, True)

    def test_a_result_that_is_no_error_is_no_denial(self, tmp_path: Path) -> None:
        asked = _tool_call(
            tmp_path,
            requesting(4),
            denied(result(5, said=HOOK, error=False), "permission-rule"),
        )

        assert (asked.denial_kind, asked.failed) == (None, False)

    def test_a_hooks_block_of_another_tool_is_not_the_calls(
        self, tmp_path: Path
    ) -> None:
        said = HOOK.replace("PreToolUse:Bash", "PreToolUse:Write")

        assert [
            _denied(tmp_path, said, kind).denial_kind
            for kind in ("permission-rule", None)
        ] == ["rule", None]

    def test_a_sub_agents_denials_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = [
            user(0, "Count the threads."),
            requesting(4),
            denied(result(5, said=HOOK, error=True), "permission-rule"),
        ]
        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert [asked.denial_kind for asked in _tool_calls(publication)] == ["hook"]


PATCH = [
    {
        "oldStart": 3,
        "oldLines": 4,
        "newStart": 3,
        "newLines": 5,
        "lines": [" warp", "-weft", "-twill", "+satin", "+twill", "+heddle", " shed"],
    },
    {"oldStart": 20, "oldLines": 1, "newStart": 21, "newLines": 0, "lines": ["-hem"]},
]


"""A patch Claude Code records of an edit: three lines added, three removed,
between lines it changed none of."""


TWILL = "/work/Loom/patterns/twill.md"


def _edits(
    projects: Path,
    tool: str,
    given: dict[str, Any],
    record: Any = None,
    error: bool | None = None,
    directory: str = DIRECTORY,
) -> list[tuple[str, str, int, int]]:
    """The file edits of a main thread's one call of `tool`, its line naming
    `directory` and its result `record`: each its repository, its path and
    the lines it added and removed."""
    asked = _tool_call(
        projects,
        requesting(4, tool=tool, given=given) | {"cwd": directory},
        result(6, said="Done.", error=error, record=record),
    )
    return [
        (edit.repository, edit.path, edit.lines_added, edit.lines_removed)
        for edit in asked.file_edits
    ]


class TestFileEdits:
    def test_an_edit_whose_result_carries_the_patch_counts_its_lines(
        self, tmp_path: Path
    ) -> None:
        given = {"file_path": TWILL, "old_string": "weft", "new_string": "satin"}
        record = {"filePath": TWILL, "structuredPatch": PATCH, "originalFile": "warp"}

        assert _edits(tmp_path, "Edit", given, record) == [
            ("Loom", "patterns/twill.md", 3, 3)
        ]

    def test_an_edit_with_no_result_object_counts_a_line_diff_of_its_texts(
        self, tmp_path: Path
    ) -> None:
        given = {
            "file_path": TWILL,
            "old_string": "warp\nweft\ntwill\n",
            "new_string": "warp\nsatin\ntwill\nheddle",
        }

        assert _edits(tmp_path, "Edit", given) == [("Loom", "patterns/twill.md", 2, 1)]

    def test_a_write_of_a_new_file_counts_its_contents_lines_as_added(
        self, tmp_path: Path
    ) -> None:
        content = "warp\nweft\ntwill"
        given = {"file_path": TWILL, "content": content}
        record: dict[str, Any] = {
            "type": "create",
            "filePath": TWILL,
            "content": content,
            "structuredPatch": [],
            "originalFile": None,
        }

        assert _edits(tmp_path, "Write", given, record) == [
            ("Loom", "patterns/twill.md", 3, 0)
        ]

    def test_a_write_over_a_file_counts_the_patchs_lines(self, tmp_path: Path) -> None:
        given = {"file_path": TWILL, "content": "warp\nsatin\n"}
        record = {
            "type": "update",
            "filePath": TWILL,
            "content": "warp\nsatin\n",
            "structuredPatch": PATCH,
            "originalFile": "warp\nweft\n",
        }

        assert _edits(tmp_path, "Write", given, record) == [
            ("Loom", "patterns/twill.md", 3, 3)
        ]

    def test_a_write_with_no_result_object_counts_its_content_as_added_alone(
        self, tmp_path: Path
    ) -> None:
        """What the file held before is not in the transcript."""
        given = {"file_path": TWILL, "content": "warp\nsatin\n"}

        assert _edits(tmp_path, "Write", given) == [("Loom", "patterns/twill.md", 2, 0)]

    @pytest.mark.parametrize(
        ("path", "directory", "edited"),
        [
            (TWILL, "/work/Shuttle", ("Loom", "patterns/twill.md")),
            ("patterns/twill.md", "/work/Loom/src", ("Loom", "src/patterns/twill.md")),
            ("../Shuttle/bobbin.md", "/work/Loom", ("Shuttle", "bobbin.md")),
            (
                "/work/Loom/.claude/worktrees/agent-a1/patterns/twill.md",
                DIRECTORY,
                ("Loom", "patterns/twill.md"),
            ),
            ("/work/scratch/Loom/twill.md", DIRECTORY, None),
            ("/tmp/twill.md", DIRECTORY, None),
            ("/home/ubuntu/.claude/memory/twill.md", DIRECTORY, None),
        ],
        ids=[
            "an absolute path",
            "a path from the line's own directory",
            "a path from it into another checkout",
            "a worktree's, the checkout's own",
            "the scratch folder's",
            "a path under no checkout",
            "a memory note",
        ],
    )
    def test_its_file_is_the_one_a_checkout_holds_at_its_path(
        self,
        path: str,
        directory: str,
        edited: tuple[str, str] | None,
        tmp_path: Path,
    ) -> None:
        given = {"file_path": path, "content": "warp\n"}

        assert _edits(tmp_path, "Write", given, directory=directory) == (
            [] if edited is None else [(*edited, 1, 0)]
        )

    def test_a_failed_call_edits_no_file(self, tmp_path: Path) -> None:
        given = {"file_path": TWILL, "old_string": "weft", "new_string": "satin"}

        assert _edits(tmp_path, "Edit", given, "Error: no weft", error=True) == []

    def test_a_call_whose_result_never_came_edits_no_file(self, tmp_path: Path) -> None:
        given = {"file_path": TWILL, "content": "warp\n"}
        (asked,) = _tool_calls(
            _read(tmp_path, [typed(0), requesting(4, tool="Write", given=given)])
        )

        assert asked.file_edits == []

    @pytest.mark.parametrize("tool", ["MultiEdit", "NotebookEdit", "Read"])
    def test_another_tool_edits_no_file(self, tool: str, tmp_path: Path) -> None:
        given = {"file_path": TWILL, "old_string": "weft", "new_string": "satin"}

        assert _edits(tmp_path, tool, given, {"structuredPatch": PATCH}) == []
