"""A transcript's file read into its whole publication: each rule of the reading of its commits, its hook runs and an output saved to disk on a file built for it, and of a file the collector cannot read."""

from pathlib import Path
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema

from pilot_collector.reader import UnreadableError, read
from tests import support
from tests.reader.support import SETTINGS, _read, _tool_call, _tool_calls
from tests.support import (
    AGENT,
    DIRECTORY,
    FOLDER,
    SESSION,
    Line,
    assistant,
    beside,
    cost,
    filed,
    hook_failed,
    hooked,
    linked,
    over_the_tokens,
    requesting,
    result,
    saved,
    too_large,
    typed,
    user,
)


def _runs(publication: PublicationSchema) -> list[list[tuple[str, int, bool, bool]]]:
    """Each Prompt's Hook Runs: the command, its duration, whether it
    failed and whether it prevented the end."""
    return [
        [
            (run.command, run.duration_ms, run.failed, run.prevented_end)
            for run in prompt.hook_runs
        ]
        for launch in publication.launches
        for prompt in launch.prompts
    ]


def _commits(
    projects: Path,
    command: str,
    said: str = "",
    record: Any = None,
    error: bool = False,
    directory: str = DIRECTORY,
) -> list[tuple[str, str, str | None]]:
    """The commits of a main thread's one Bash call of `command`, its line
    naming `directory`, its result saying `said` with `record`: each its
    repository, its subject and its hash."""
    asked = _tool_call(
        projects,
        requesting(4, given={"command": command}) | {"cwd": directory},
        result(6, said=said, error=error, record=record),
    )
    return [(made.repository, made.subject, made.sha) for made in asked.commits]


def _committing(*commands: tuple[str, str], directory: str = DIRECTORY) -> list[Line]:
    """A prompt and a Call a Bash call each, of each command and what it
    said, in order."""
    lines: list[Line] = [typed(0)]
    for place, (command, said) in enumerate(commands, start=1):
        asked = requesting(
            2 * place,
            f"toolu_0{place}",
            given={"command": command},
            message_id=f"msg_0{place}",
        )
        lines += [
            asked | {"cwd": directory},
            result(2 * place + 1, f"toolu_0{place}", said, error=False),
        ]
    return lines


def _made(publication: PublicationSchema) -> list[list[tuple[str, str, str | None]]]:
    """Each tool call's commits: its repository, its subject and its hash."""
    return [
        [(made.repository, made.subject, made.sha) for made in asked.commits]
        for asked in _tool_calls(publication)
    ]


WEAVE = 'git commit -q -m "Weave the warp"'


"""A commit run quiet: its output shows none of it."""


class TestCommits:
    def test_one_is_its_repository_its_subject_and_the_hash_its_line_shows(
        self, tmp_path: Path
    ) -> None:
        said = "[main 1a2b3c4] Weave the warp\n 1 file changed, 2 insertions(+)\n"

        assert _commits(
            tmp_path, 'git add . && git commit -m "Weave the warp"', said
        ) == [("Loom", "Weave the warp", "1a2b3c4")]

    @pytest.mark.parametrize(
        ("command", "directory", "repository"),
        [
            ("cd /work/Shuttle && git commit -qm Wind", DIRECTORY, "Shuttle"),
            ("git -C /work/Shuttle commit -qm Wind", DIRECTORY, "Shuttle"),
            ("git -C ../../Shuttle commit -qm Wind", "/work/Loom/src", "Shuttle"),
            (
                "cd /work/Shuttle && cd ../Loom && git commit -qm Wind",
                DIRECTORY,
                "Loom",
            ),
            ("git commit -qm Wind && cd /work/Shuttle", DIRECTORY, "Loom"),
            ("git commit -qm Wind", "/work/Shuttle/src", "Shuttle"),
            ("cd $LOOM && git commit -qm Wind", DIRECTORY, None),
            ("cd && git commit -qm Wind", DIRECTORY, None),
            ("cd /tmp/looms && git commit -qm Wind", DIRECTORY, None),
            ("git commit -qm Wind", "/work/scratch/Loom", None),
        ],
        ids=[
            "a cd before it",
            "a -C of its git",
            "a -C from the call's directory",
            "the last cd before it, from the one before",
            "the call's directory, a cd after it aside",
            "the call's directory, its line's own",
            "a cd to a word the collector does not know",
            "a cd home",
            "a directory under no checkout",
            "the scratch folder",
        ],
    )
    def test_its_repository_is_the_checkout_its_directory_lies_under(
        self, command: str, directory: str, repository: str | None, tmp_path: Path
    ) -> None:
        assert _commits(tmp_path, command, directory=directory) == (
            [] if repository is None else [(repository, "Wind", None)]
        )

    @pytest.mark.parametrize(
        "command",
        [
            'git commit -m "Weave the warp"',
            "git commit -m 'Weave the warp'",
            'git commit -qam "Weave the warp"',
            'git commit -m"Weave the warp"',
            'git commit --message="Weave the warp"',
            "git commit --message 'Weave the warp'",
            'git commit -m "Weave the warp" -m "The weft follows."',
            'git commit -m "Weave the\nwarp\n\nThe weft follows."',
            "git commit -q -F - <<'EOF'\n\nWeave the warp  \n\nThe weft follows.\nEOF",
            "git commit -F - <<EOF\nWeave the warp\nEOF",
            "git commit -m \"$(cat <<'EOF'\nWeave the warp\n\n(The weft) follows.\nEOF\n)\"",
            "git add . &&\\\n  git commit -m 'Weave the warp' # the first row",
            'GIT_AUTHOR_NAME=Ada git commit -m "Weave the warp" 2>&1 | tail -1',
            'if git commit -m "Weave the warp"; then git push; fi',
            'git commit -m "$(cat <<EOF\nWeave the warp\nEOF\n)"',
        ],
        ids=[
            "a double-quoted -m",
            "a single-quoted -m",
            "an -m among short options",
            "an -m its message follows in its word",
            "a --message with its value",
            "a --message its value follows",
            "the first of two -m",
            "a first paragraph of two lines",
            "a here-document's, its blank opening line and trailing spaces cut",
            "a here-document its delimiter does not quote, with no expansion",
            "a here-document's cat in a substitution",
            "past a continued line and before a comment",
            "past a variable it sets and before a redirection and a pipe",
            "in an if",
            "a here-document's cat its delimiter does not quote, with no expansion",
        ],
    )
    def test_its_subject_is_its_messages_as_git_gives_it(
        self, command: str, tmp_path: Path
    ) -> None:
        assert _commits(tmp_path, command) == [("Loom", "Weave the warp", None)]

    def test_a_double_quoted_messages_escapes_are_taken(self, tmp_path: Path) -> None:
        command = 'git commit -m "Weave the \\"warp\\" for \\$5"'

        assert _commits(tmp_path, command) == [
            ("Loom", 'Weave the "warp" for $5', None)
        ]

    @pytest.mark.parametrize(
        "command",
        [
            'git commit -m "$ROW"',
            'git commit -m "Weave row $ROW"',
            "git commit -F message.txt",
            "git commit --amend --no-edit",
            "git commit -C HEAD~1",
            "git commit -F - <<EOF\nWeave row $ROW\nEOF",
            'git commit -m "$(git log -1 --format=%s)"',
            'git commit -m "$(cat <<EOF\nWeave row $ROW\nEOF\n)"',
            "echo Weave | git commit -F -",
        ],
        ids=[
            "a variable",
            "a variable among its words",
            "a file's",
            "an amend's, the commit's own",
            "another commit's",
            "a here-document the shell expands",
            "a command's output",
            "a here-document's cat the shell expands",
            "a pipe's",
        ],
    )
    def test_one_whose_message_the_collector_does_not_know_and_no_line_shows_is_none(
        self, command: str, tmp_path: Path
    ) -> None:
        assert _commits(tmp_path, command) == []

    def test_one_whose_message_the_command_does_not_give_takes_its_lines_subject(
        self, tmp_path: Path
    ) -> None:
        said = "[main 5e6f7a8] Weave the warp\n Date: Thu Nov 12 09:00:00 2026\n"

        assert _commits(tmp_path, "git commit --amend --no-edit", said) == [
            ("Loom", "Weave the warp", "5e6f7a8")
        ]

    @pytest.mark.parametrize(
        ("command", "said", "record", "sha"),
        [
            (WEAVE, "[main (root-commit) 1a2b3c4] Weave the warp", None, "1a2b3c4"),
            (WEAVE, "[detached HEAD 1a2b3c4] Weave the warp", None, "1a2b3c4"),
            (WEAVE, "[phase/052-P10 1a2b3c4] Weave the warp", None, "1a2b3c4"),
            (
                f"{WEAVE} && git log --oneline -1",
                "1a2b3c4 Weave the warp",
                None,
                "1a2b3c4",
            ),
            (
                f"{WEAVE} && git log --oneline --decorate -1",
                "1a2b3c4 (HEAD -> main, origin/main) Weave the warp",
                None,
                "1a2b3c4",
            ),
            (f"{WEAVE} && git log --oneline -1", "1a2b3c4 Wind the bobbin", None, None),
            (f"git log --oneline -1 && {WEAVE}", "1a2b3c4 Weave the warp", None, None),
            (
                f"{WEAVE} && git -C /work/Shuttle log --oneline -1",
                "1a2b3c4 Weave the warp",
                None,
                None,
            ),
            (
                f"{WEAVE} && echo 1a2b3c4 Weave the warp",
                "1a2b3c4 Weave the warp",
                None,
                None,
            ),
            (
                f"{WEAVE} && git rev-parse --short HEAD",
                "9f8e7d6\n",
                None,
                "9f8e7d6",
            ),
            (f"git rev-parse HEAD && {WEAVE}", "9f8e7d6\n", None, None),
            (
                WEAVE,
                "",
                {"stdout": "", "gitOperation": {"commit": {"sha": "1a2b3c4"}}},
                "1a2b3c4",
            ),
            (WEAVE, "", {"stdout": "", "gitOperation": {"commit": {"sha": "2"}}}, None),
            (
                WEAVE,
                "",
                {"stdout": "", "gitOperation": {"push": {"branch": "main"}}},
                None,
            ),
            (WEAVE, "", None, None),
        ],
        ids=[
            "its line, a first commit's",
            "its line, on no branch",
            "its line, on a branch of slashes",
            "a git log that follows it",
            "a decorated git log that follows it",
            "a git log of another subject",
            "a git log before it",
            "a git log in another repository",
            "a line no git log printed",
            "a git rev-parse that follows it",
            "a git rev-parse before it",
            "Claude Code's record of it",
            "Claude Code's record, where it is no hash",
            "Claude Code's record of another operation",
            "nothing that shows it",
        ],
    )
    def test_its_hash_is_the_first_that_shows(
        self, command: str, said: str, record: Any, sha: str | None, tmp_path: Path
    ) -> None:
        assert _commits(tmp_path, command, said, record) == [
            ("Loom", "Weave the warp", sha)
        ]

    def test_each_of_a_commands_commits_takes_its_own_line(
        self, tmp_path: Path
    ) -> None:
        command = (
            f"{WEAVE} && cd /work/Shuttle && git commit -m 'Wind the bobbin'"
            " && git commit --amend --no-edit"
        )
        said = "[main 9f8e7d6] Wind the bobbin\n[main 0a0b0c0] Wind the bobbin, again\n"

        assert _commits(tmp_path, command, said) == [
            ("Loom", "Weave the warp", None),
            ("Shuttle", "Wind the bobbin", "9f8e7d6"),
            ("Shuttle", "Wind the bobbin, again", "0a0b0c0"),
        ]

    def test_a_later_calls_git_log_shows_the_latest_commits_hash_first(
        self, tmp_path: Path
    ) -> None:
        """A log prints the newest first: the latest commit of its subject
        that showed no hash takes the first line that names it."""
        said = "bbbbbbb Weave the warp\naaaaaaa Weave the warp\n"

        assert _made(
            _read(
                tmp_path,
                _committing((WEAVE, ""), (WEAVE, ""), ("git log --oneline -2", said)),
            )
        ) == [
            [("Loom", "Weave the warp", "aaaaaaa")],
            [("Loom", "Weave the warp", "bbbbbbb")],
            [],
        ]

    @pytest.mark.parametrize(
        "log",
        ["git -C /work/Shuttle log --oneline -1", "echo 1a2b3c4 Weave the warp"],
        ids=["another repository's git log", "no git log"],
    )
    def test_a_later_call_shows_no_hash_but_by_a_git_log_in_its_repository(
        self, log: str, tmp_path: Path
    ) -> None:
        commands = _committing((WEAVE, ""), (log, "1a2b3c4 Weave the warp"))

        assert _made(_read(tmp_path, commands)) == [
            [("Loom", "Weave the warp", None)],
            [],
        ]

    def test_a_failed_call_makes_no_commit(self, tmp_path: Path) -> None:
        said = "[main 1a2b3c4] Weave the warp\nerror: failed to push some refs"

        assert _commits(tmp_path, f"{WEAVE} && git push", said, error=True) == []

    def test_a_hash_held_as_another_commits_is_not_held_again(
        self, tmp_path: Path
    ) -> None:
        line = "[main 1a2b3c4] Weave the warp"
        commands = _committing(
            ('git commit -m "Weave the warp"', line),
            ('git commit -m "Weave the warp"', line),
            (WEAVE, ""),
            ("git log --oneline -1", "1a2b3c4 Weave the warp"),
        )

        assert _made(_read(tmp_path, commands)) == [
            [("Loom", "Weave the warp", "1a2b3c4")],
            [],
            [("Loom", "Weave the warp", None)],
            [],
        ]


class TestHookRuns:
    def test_a_stop_hooks_summary_is_a_run_of_each_command_on_the_latest_prompt(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    typed(10, "Beat the weft."),
                    assistant(14, "msg_02"),
                    hooked(15, "tidy.sh", "notes.sh"),
                ]
            ),
        )

        assert _runs(publication) == [
            [],
            [("tidy.sh", 10, False, False), ("notes.sh", 11, False, False)],
        ]

    def test_each_summary_adds_its_runs_to_its_prompts(self, tmp_path: Path) -> None:
        """A hook that kept the run from ending makes it go on."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    hooked(5, "tidy.sh", prevented=True),
                    assistant(8, "msg_02"),
                    hooked(9, "tidy.sh", run="hooks-2"),
                ]
            ),
        )

        assert _runs(publication) == [
            [("tidy.sh", 10, False, True), ("tidy.sh", 10, False, False)]
        ]

    def test_a_run_failed_where_an_error_at_the_stop_event_names_it(
        self, tmp_path: Path
    ) -> None:
        """The error names the summary's run and the command."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    hook_failed(1, "tidy.sh", event="SessionStart"),
                    assistant(4, "msg_01"),
                    hook_failed(5, "notes.sh"),
                    hook_failed(5, "tidy.sh", run="hooks-0"),
                    hooked(5, "tidy.sh", "notes.sh", errors=("The shuttle jammed.",)),
                ]
            ),
        )

        assert _runs(publication) == [
            [("tidy.sh", 10, False, False), ("notes.sh", 11, True, False)]
        ]

    def test_a_newer_summary_names_the_places_of_those_that_failed(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    hooked(
                        5,
                        "tidy.sh",
                        "notes.sh",
                        errors=("The shuttle jammed.",),
                        failedHookErrorIndexes=[0],
                    ),
                ]
            ),
        )

        assert [[run[2] for run in ran] for ran in _runs(publication)] == [
            [True, False]
        ]

    def test_one_hook_and_an_error_is_its_failure(self, tmp_path: Path) -> None:
        """Where a summary names several hooks, an error alone does not say
        whose it is."""
        failing = ("The shuttle jammed.",)
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            hooked(5, "tidy.sh", errors=failing),
            typed(10, "Beat the weft."),
            assistant(14, "msg_02"),
            hooked(15, "tidy.sh", "notes.sh", run="hooks-2", errors=failing),
        ]

        assert [
            [run[2] for run in ran] for ran in _runs(_read(tmp_path, linked(lines)))
        ] == [
            [True],
            [False, False],
        ]

    def test_a_summary_lies_on_the_latest_prompt_wherever_it_was_received(
        self, tmp_path: Path
    ) -> None:
        """A Launch that received none."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    cost(),
                    assistant(30, "msg_02"),
                    hooked(31, "tidy.sh"),
                ]
            ),
        )

        assert [len(launch.prompts) for launch in publication.launches] == [1, 0]
        assert _runs(publication) == [[("tidy.sh", 10, False, False)]]

    def test_a_summary_before_any_prompt_lies_on_none(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path, linked([assistant(4, "msg_01"), hooked(5, "tidy.sh")])
        )

        assert [len(launch.prompts) for launch in publication.launches] == [0]

    def test_a_sub_agents_summary_lies_on_none(self, tmp_path: Path) -> None:
        lines = [
            user(0, "Count the threads."),
            assistant(4, "msg_01"),
            hooked(5, "tidy.sh"),
        ]

        assert read(filed(tmp_path, lines, AGENT), SETTINGS).publication.launches == []


class TestAnOutputSavedToDisk:
    """The two wordings are Claude Code's; the paths and outputs invented."""

    def test_its_full_size_is_the_saved_files_characters(self, tmp_path: Path) -> None:
        output = "Schußfaden und Kettfaden.\n" * 400
        path = saved(tmp_path, "b7q2x9k1m.txt", output.encode())

        asked = _tool_call(
            tmp_path,
            requesting(4),
            result(6, said=too_large(path, "10.6KB"), error=False),
        )

        assert asked.saved_characters == len(output) == 10_400
        assert asked.result_characters == len(too_large(path, "10.6KB"))

    def test_the_file_is_found_by_the_path_the_result_names(
        self, tmp_path: Path
    ) -> None:
        """Under another conversation's folder, on a home filed elsewhere,
        and by no name the tool call's id gives."""
        other = "9d3e7b52-1c4f-4a68-b0d9-5e2f8a1c6b37"
        name = "mcp-loomhouse-list_patterns-1794474000123.txt"
        path = saved(tmp_path, name, b"twill", other)
        saved(tmp_path, "toolu_01.txt", b"not this one")
        elsewhere = path.replace("/home/ubuntu/.claude", "/home/cleo/.config/claude")

        asked = _tool_call(
            tmp_path,
            requesting(4, tool="mcp__loomhouse__list_patterns"),
            result(6, said=over_the_tokens(elsewhere, "48,300 characters")),
        )

        assert asked.saved_characters == 5

    def test_a_saved_file_that_is_no_utf_8_counts_each_such_byte_a_character(
        self, tmp_path: Path
    ) -> None:
        path = saved(tmp_path, "b7q2x9k1m.txt", b"Schu\xdffaden\xff\n")

        asked = _tool_call(
            tmp_path, requesting(4), result(6, said=too_large(path, "30KB"))
        )

        assert asked.saved_characters == 12

    @pytest.mark.parametrize(
        ("stated", "characters"),
        [
            ("48,300 characters", 48_300),
            ("1,343,190 characters", 1_343_190),
            ("912 characters across 1 line", 912),
            ("61,004 characters across 2,210 lines", 61_004),
        ],
    )
    def test_a_file_that_is_gone_leaves_the_characters_the_result_states(
        self, stated: str, characters: int, tmp_path: Path
    ) -> None:
        path = saved(tmp_path, "mcp-loomhouse-list_patterns-17.txt", b"twill")
        (tmp_path / FOLDER / SESSION / "tool-results").rename(tmp_path / "gone")

        asked = _tool_call(
            tmp_path,
            requesting(4),
            result(6, said=over_the_tokens(path, stated), error=True),
        )

        assert asked.saved_characters == characters

    def test_a_file_that_is_gone_leaves_none_where_the_result_states_a_rounded_size(
        self, tmp_path: Path
    ) -> None:
        path = f"/home/ubuntu/.claude/projects/{FOLDER}/{SESSION}/tool-results/b7.txt"

        asked = _tool_call(
            tmp_path, requesting(4), result(6, said=too_large(path, "207.8KB"))
        )

        assert asked.saved_characters is None

    @pytest.mark.parametrize(
        "quoting",
        [
            "The log said:\n{wording}",
            " {wording}",
            "Exit code 1\n{wording}",
            "[{wording}]",
        ],
    )
    @pytest.mark.parametrize("wording", ["too large", "over the tokens"])
    def test_an_output_that_quotes_the_words_was_not_saved(
        self, wording: str, quoting: str, tmp_path: Path
    ) -> None:
        path = saved(tmp_path, "b7q2x9k1m.txt", b"twill")
        said = (
            too_large(path, "30KB")
            if wording == "too large"
            else over_the_tokens(path, "48,300 characters")
        )

        asked = _tool_call(
            tmp_path,
            requesting(4),
            result(6, said=quoting.format(wording=said), error=True),
        )

        assert asked.saved_characters is None

    @pytest.mark.parametrize(
        "path",
        [
            "/etc/passwd",
            "/tool-results/b7q2x9k1m.txt",
            f"/home/ubuntu/.claude/projects/{FOLDER}/{SESSION}/b7q2x9k1m.txt",
            f"/home/ubuntu/.claude/projects/{FOLDER}/../tool-results/b7q2x9k1m.txt",
            f"/home/ubuntu/.claude/projects/../{SESSION}/tool-results/b7q2x9k1m.txt",
            f"/home/ubuntu/.claude/projects/{FOLDER}/{SESSION}/tool-results/..",
        ],
    )
    def test_a_path_that_is_no_saved_outputs_place_is_not_read(
        self, path: str, tmp_path: Path
    ) -> None:
        saved(tmp_path, "b7q2x9k1m.txt", b"twill")
        (tmp_path / "tool-results").mkdir()
        (tmp_path / "tool-results" / "b7q2x9k1m.txt").write_bytes(b"not this one")

        large = _tool_call(
            tmp_path, requesting(4), result(6, said=too_large(path, "30KB"))
        )
        stated = _tool_call(
            tmp_path,
            requesting(4),
            result(6, said=over_the_tokens(path, "48,300 characters")),
        )

        assert large.saved_characters is None
        assert stated.saved_characters == 48_300


class TestAFileTheCollectorCannotRead:
    def test_a_line_that_is_no_json_is_named(self, tmp_path: Path) -> None:
        torn = support.content([typed(0)]) + b'{"type": "assist\n'

        with pytest.raises(UnreadableError, match="line 2 is not a line"):
            _read(tmp_path, torn)

    def test_a_line_that_is_no_object_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(UnreadableError, match="line 1 .* the line is no object"):
            _read(tmp_path, b'["Warp the loom."]\n')

    def test_a_response_that_carries_no_usage_is_named(self, tmp_path: Path) -> None:
        bare = assistant(4, output=3)
        del bare["message"]["usage"]

        with pytest.raises(UnreadableError, match="line 2 .* KeyError: 'usage'"):
            _read(tmp_path, [typed(0), bare])

    def test_a_file_that_names_no_working_directory_is_refused(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(UnreadableError, match="no line names a working directory"):
            _read(tmp_path, [beside("bridge-session", bridgeSessionId="cse_41")])

    def test_a_fact_the_publications_shape_refuses_is_named(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(UnreadableError, match="its facts are no publication"):
            _read(tmp_path, [typed(0), assistant(4, output=2**31)])
