"""What clears a hit of the scan for credentials (`scripts/scan-credentials.py`):
the answer of a person to the document the run loop's driver stopped with, and
nothing that the slice has in its tree. And the script as the driver runs it, a
process of its own to its exit."""

import re
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.scripts.scanned import GENERATED, GITHUB, JENKINS, Pushed, pushed_to
from tests.scripts.support import ROOT, Repo, ends, git


@pytest.fixture
def pushed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Pushed:
    return pushed_to(tmp_path, monkeypatch, capsys)


class Stopped:
    """A slice whose push a scan held, and the documents its driver stopped with."""

    def __init__(
        self, pushed: Pushed, slice_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        own = slice_dir / "delivery" / "r1" / "PilotApp_before-1"
        monkeypatch.setenv("DEV_DELIVERY_DIR", str(own))
        self.pushed = pushed
        self.asks = slice_dir / "asks"
        self.asks.mkdir(parents=True)
        pushed.commit({"one.txt": f"{GITHUB}\n{GITHUB}.\n", "two.txt": f"{JENKINS}\n"})
        self.one, self.two = pushed.found()

    def asked(self, *lines: str, hits: str = "") -> str:
        """A document as the driver writes one, that quotes the scan's output or
        the hits given, with the answer's lines in its block."""
        printed = hits or self.pushed.scan()[1]
        quoted = "\n".join(f"> {line}" for line in printed.splitlines())
        return "\n".join(
            [
                "---",
                "title: A check holds the push",
                "---",
                "",
                "## Clear what holds PilotApp's push, or stop the slice",
                "",
                f"The end of its output:\n\n{quoted}",
                "",
                "```decision id=D1",
                "options:",
                "  - Clear it: It is put right by hand, and the check runs again.",
                "  - Stop the slice: The run stays stopped here.",
                "recommend: Clear it",
                *lines,
                "```",
                "",
            ]
        )

    def answered(self, *lines: str) -> set[str]:
        """The ids still open once the document has these answer lines."""
        (self.asks / "4-delivery.md").write_text(self.asked(*lines))
        return set(self.pushed.found())


@pytest.fixture
def stopped(pushed: Pushed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Stopped:
    return Stopped(pushed, tmp_path / "slices" / "104_a_lamp", monkeypatch)


BY = "by: ada"
CLEAR = "answer: Clear it"


TAKEN_BACK = [
    "if it is invented",
    "Not until I have looked",
    "assuming it is invented",
    "as long as it is invented",
    "Provided it is invented",
    "maybe",
    "It might be real",
    "I am not sure",
    "This is a mistake I made",
    "The repository is public!",
    "Test account's real password, revoke it",
    "Not yet",
    "wait",
    "stop",
    "It should go",
    "This was a mistake",
    "Sorry, the wrong button",
    "no idea",
    "later",
    "Pending a look",
    "Subject to a look",
    "It needs a look",
    "It is one of ours",
    "To be rotated",
    "revoked tomorrow",
    "Remove it",
    "Take it out",
    "For now",
    "this once",
    "Once it is gone",
    "After the change",
    "I don't know",
    "I did not look at it",
    "do not push this",
    "No",
    "nope, it goes",
    "is it fake?",
    "It is real",
    "That's a live one",
    "Mine!",
]
"""Reasons that set a condition, put a question or take the acceptance back."""


class TestAnAnswer:
    @pytest.mark.parametrize(
        "lines",
        [
            ["note: accept"],
            ["note: Accept."],
            ["note: accept it"],
            ["note: ACCEPT ALL"],
            ["note: accept them, both are invented"],
            ["note: accept - the tests invent them"],
            ["note: accept (the tests')"],
            ["note: accept; invented"],
            ["note: accept! They are invented."],
            ["note: accept – invented"],
            ["note: accept them — invented"],
            ["note: 'accept: it''s an invented value'"],
            ['note: "accept\\nThe tests\\x27 own."'],
            ["note: |", "    accept", "", "    They are the tests' own."],
            ["note: |4-", "    accept them", "    They are the tests' own."],
        ],
        ids=" ".join,
    )
    def test_accepts_every_hit_its_section_quotes(
        self, stopped: Stopped, lines: list[str]
    ) -> None:
        assert stopped.answered(CLEAR, BY, *lines) == set()

    @pytest.mark.parametrize("answer", ["Accept it", "Accept all: none is a secret"])
    def test_accepts_by_an_option_that_says_so(
        self, stopped: Stopped, answer: str
    ) -> None:
        assert stopped.answered(f"answer: '{answer}'", BY) == set()

    @pytest.mark.parametrize(
        "note",
        [
            "The tests' own.",
            "These are not secrets.",
            "They aren't real secrets, just what the tests invent.",
            "None of these is a secret",
            "Not real",
            "Invented values, only used in the tests.",
            "Nothing but test data",
            "They look like secrets but are not.",
            "They look like tokens but they aren't",
            "Fine",
            "A false alarm: these are digests.",
            "I made these up",
            "Not a secret but a test value",
            "Both are invented, for slice 104.",
            "They do not open anything.",
            "Made when the test runs, and no action needed",
            "I'd accept these any day: invented",
        ],
    )
    def test_accepts_every_hit_by_that_option_with_a_reason(
        self, stopped: Stopped, note: str
    ) -> None:
        assert stopped.answered("answer: Accept it", BY, f'note: "{note}"') == set()

    @pytest.mark.parametrize(
        "note",
        [
            "These are not secrets, the second is.",
            "The last isn't invented",
            "One of them is real",
            "Three of them are real",
            "I know the others",
            "The lower is real",
            "Just the former",
            "Some are invented",
            "not all of them",
            "They aren't all invented",
            "All but one",
            "not the real key",
            "but not those that work",
            "Not for those in use",
            "All invented but these",
            "They aren’t all invented",
            "Mostly invented",
            "Just the invented",
            "Only the fake ones",
            "Invented, that key not.",
            "This is a test's, that isn't",
            "Invented, though I doubt it",
            "All bar that",
            "Everything else is invented",
            "The Jenkins token is real.",
            "Leave out the GitHub tokens",
            "two.txt has a real one",
            "What stands at 1 is invented",
            "Not yet",
            "Not until I have looked",
            "if they are invented",
            "except what works",
            "without the account's",
        ],
    )
    def test_accepts_no_hit_where_the_reason_holds_one_back(
        self, stopped: Stopped, note: str
    ) -> None:
        left = stopped.answered("answer: Accept it", BY, f'note: "{note}"')

        assert left == {stopped.one, stopped.two}
        assert f'{note}". Under the hits' in stopped.pushed.scan()[1]

    @pytest.mark.parametrize(
        ("note", "open_"),
        [
            pytest.param("The tests invent them", False, id="a reason"),
            pytest.param("Only the tests' own", True, id="those in the tests alone"),
            pytest.param("All but tests", True, id="all but those"),
            pytest.param("At 12 it is real", True, id="a line"),
            pytest.param("Docs' is real", True, id="a folder"),
            pytest.param("Slice 104 invented them for its pages", False, id="neither"),
            pytest.param("Both GitHub tokens are invented", False, id="what both are"),
            pytest.param("One of the pair is real", True, id="one of them"),
            pytest.param("Neither is a real one.", False, id="none of them"),
            pytest.param("The ones in use are real", True, id="those of them"),
            pytest.param("Not allowed in anywhere", False, id="a longer word"),
        ],
    )
    def test_reads_a_reason_against_the_places_of_the_hits(
        self, stopped: Stopped, note: str, open_: bool
    ) -> None:
        stopped.pushed.commit(
            {
                "tests/a.py": f"{GITHUB}a\n",
                "docs/a.md": "\n" * 11 + f"{GITHUB}b\n",
            }
        )
        both = [f"HIT {hit} [{id}]" for id, hit in stopped.pushed.found().items()][2:]
        lines = ("answer: Accept it", BY, f'note: "{note}"')
        document = stopped.asks / "4-delivery.md"
        document.write_text(stopped.asked(*lines, hits="\n".join(both)))

        assert len(stopped.pushed.found()) == (4 if open_ else 2)

    @pytest.mark.parametrize(
        ("note", "open_"),
        [
            pytest.param(
                "No secret or credential: the line, its message and this change have"
                " a value of the tests' own",
                False,
                id="words of a hit's place that say nothing of which",
            ),
            pytest.param("The URL is real", True, id="a short word"),
            pytest.param("What signs in is real", True, id="a part of a file's name"),
        ],
    )
    def test_reads_a_reason_against_hits_of_all_kinds(
        self,
        stopped: Stopped,
        monkeypatch: pytest.MonkeyPatch,
        note: str,
        open_: bool,
    ) -> None:
        monkeypatch.setenv("OTHER_SECRET", "sixteen of words")
        stopped.pushed.commit(
            {
                "scripts/scan-credentials.py": "One\n",
                "a.txt": "sixteen of words\n",
                "test_sign_in.py": f"redis://:{GENERATED}@cache.invalid\n",
            },
            message=f"With {GITHUB}",
        )
        hits = [f"HIT {hit} [{id}]" for id, hit in stopped.pushed.found().items()][2:]
        lines = ("answer: Accept it", BY, f'note: "{note}"')
        document = stopped.asks / "4-delivery.md"
        document.write_text(stopped.asked(*lines, hits="\n".join(hits)))

        assert len(hits) == 4
        assert len(stopped.pushed.found()) == (6 if open_ else 2)

    def test_accepts_the_one_hit_there_is_whatever_its_reason_says(
        self, stopped: Stopped
    ) -> None:
        [hit] = [
            f"HIT {hit} [{id}]"
            for id, hit in stopped.pushed.found().items()
            if id == stopped.two
        ]
        lines = ("answer: Accept it", BY, "note: Only the first of two examples")
        document = stopped.asks / "4-delivery.md"
        document.write_text(stopped.asked(*lines, hits=hit))

        assert set(stopped.pushed.found()) == {stopped.one}

    def test_accepts_not_even_one_hit_where_the_reason_takes_it_back(
        self, stopped: Stopped
    ) -> None:
        hit = f"HIT {stopped.pushed.hits()[0]} [{stopped.one}]"
        for number, note in enumerate(TAKEN_BACK):
            lines = ("answer: Accept it", BY, f'note: "{note}"')
            document = stopped.asks / f"{number}-delivery.md"
            document.write_text(stopped.asked(*lines, hits=hit))

        printed = stopped.pushed.scan()[1].splitlines()
        assert [line for line in printed if line.startswith("ACCEPTED")] == []

    def test_accepts_by_that_option_those_its_note_gives(
        self, stopped: Stopped
    ) -> None:
        left = stopped.answered("answer: Accept it", BY, f"note: Accept {stopped.one}")

        assert left == {stopped.two}

    @pytest.mark.parametrize(
        ("note", "open_"),
        [
            pytest.param("accept {one}", {"two"}, id="one"),
            pytest.param("Accept: [{one}], not the other", {"two"}, id="in brackets"),
            pytest.param("accept `{two}`. Invented.", {"one"}, id="as code"),
            pytest.param("accept {one}, {two}", set(), id="two"),
            pytest.param("accept {one} and {two}", set(), id="one and one"),
            pytest.param("accept [{one}], [{two}]", set(), id="each in brackets"),
        ],
    )
    def test_accepts_those_whose_ids_it_gives(
        self, stopped: Stopped, note: str, open_: set[str]
    ) -> None:
        ids = {"one": stopped.one, "two": stopped.two.upper()}

        left = stopped.answered(CLEAR, BY, f"note: '{note.format(**ids)}'")

        assert left == {ids[name].lower() for name in open_}

    @pytest.mark.parametrize(
        "lines",
        [
            pytest.param([CLEAR, BY], id="no note"),
            pytest.param([CLEAR, BY, "note: Both are invented."], id="another note"),
            pytest.param([CLEAR, "note: accept"], id="by nobody"),
            pytest.param([CLEAR, "by: agent", "note: accept"], id="by Pilot"),
            pytest.param([CLEAR, 'by: ""', "note: accept"], id="by no name"),
            pytest.param([BY, "note: accept"], id="no answer"),
            pytest.param([BY, "answer: Stop the slice"], id="another answer"),
        ],
    )
    def test_accepts_nothing_where_no_person_says_so(
        self, stopped: Stopped, lines: list[str]
    ) -> None:
        assert stopped.answered(*lines) == {stopped.one, stopped.two}
        assert "not understood" not in stopped.pushed.scan()[1]

    def test_is_none_that_the_words_of_a_note_give(self, stopped: Stopped) -> None:
        lines = ("answer: Stop the slice", BY, "note: |", "  answer: Accept it")

        assert stopped.answered(*lines) == {stopped.one, stopped.two}

    @pytest.mark.parametrize(
        ("answer", "note"),
        [
            ("Clear it", "accept all but the second"),
            ("Clear it", "accept all, but not the second"),
            ("Clear it", "accept both"),
            ("Clear it", "acceptable"),
            ("Clear it", "I accept them"),
            ("Clear it", "accept, for {one} is invented"),
            ("Clear it", "accept, for {upper} is invented"),
            ("Clear it", "accept {one}, 0123456789ab"),
            ("Clear it", '"accept'),
            ("Clear it", "accept {one}, and later {two}"),
            ("Clear it", "accept 0123456789ab"),
            ("Clear it", "accept\n  all but the second"),
            ("Accept them", "but the second"),
            ("Accept it", "accept all but the second"),
            ("Accept the first", ""),
            ("Stop the slice", "accept"),
            ("Not cleared", "accept"),
            ("deferred", "accept them"),
        ],
    )
    def test_that_is_not_understood_accepts_nothing_and_is_named(
        self, stopped: Stopped, answer: str, note: str
    ) -> None:
        ids = {"one": stopped.one, "two": stopped.two, "upper": stopped.one.upper()}
        note = note.format(**ids)

        left = stopped.answered(f"answer: {answer}", BY, f"note: {note}")

        assert left == {stopped.one, stopped.two}
        said = " ".join(
            (note if "accept" in note.lower() else f"{answer} {note}").split()
        )
        assert (
            "scan-credentials: not understood, so it accepts nothing:"
            f' asks/4-delivery.md, ada: "{said}". Under the hits as they are'
            " printed, answer `Accept it` with no note, or `Clear it` with the note"
            " `accept` and the ids of those it is about.\n"
        ) in stopped.pushed.scan()[1]

    def test_that_is_not_understood_is_not_named_once_its_hits_are_clear(
        self, stopped: Stopped
    ) -> None:
        first = stopped.asked(CLEAR, BY, "note: accept both")
        second = stopped.asked(CLEAR, BY, "note: accept")
        (stopped.asks / "4-delivery.md").write_text(first)
        (stopped.asks / "5-delivery.md").write_text(second)

        assert "not understood" not in stopped.pushed.scan()[1]

    @pytest.mark.parametrize("kind", ["decision", "question", "action"])
    @pytest.mark.parametrize(
        "named", ["See [{one}]", "It was HIT {hit}", "HIT {hit} is another's"]
    )
    def test_accepts_none_that_another_section_quotes(
        self, stopped: Stopped, kind: str, named: str
    ) -> None:
        hit = f"{stopped.pushed.hits()[0]} [{stopped.one}]"
        first = stopped.asked("answer: Stop the slice", BY).replace("decision", kind)
        hits = named.format(one=stopped.one, hit=hit)
        second = stopped.asked(CLEAR, BY, "note: accept", hits=hits)
        (stopped.asks / "4-delivery.md").write_text(first + second)

        _, printed = stopped.pushed.scan()
        assert len(re.findall("^HIT ", printed, re.MULTILINE)) == 2
        assert "not understood, so it accepts nothing: asks/4-delivery.md" in printed

    @pytest.mark.parametrize(
        "line",
        [
            "- {}",
            "  * {}",
            "+ {}",
            "1. {}",
            "1) {}",
            "`{}`",
            "- `{}`",
            "> - {}",
            "\t{}",
        ],
    )
    def test_accepts_the_hits_that_a_list_or_code_quotes(
        self, stopped: Stopped, line: str
    ) -> None:
        hits = [f"HIT {hit} [{id}]" for id, hit in stopped.pushed.found().items()]
        text = stopped.asked("answer: Accept it", BY, hits="{hits}")
        quoted = "\n".join(line.format(hit) for hit in hits)
        document = stopped.asks / "4-delivery.md"
        document.write_text(text.replace("> {hits}", quoted))

        assert stopped.pushed.found() == {}

    @pytest.mark.parametrize("around", ["`````markdown", "~~~"])
    def test_in_a_code_block_is_none(self, stopped: Stopped, around: str) -> None:
        shown = stopped.asked(CLEAR, BY, "note: accept") * 2
        end = around.removesuffix("markdown")
        (stopped.asks / "4-delivery.md").write_text(f"{around}\n{shown}{end}\n")

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    def test_in_a_fence_of_no_blocks_kind_is_none(self, stopped: Stopped) -> None:
        lines = stopped.asked(CLEAR, BY, "note: accept").replace("decision id=D1", "")
        (stopped.asks / "4-delivery.md").write_text(lines)

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    def test_in_a_block_with_no_end_is_none(self, stopped: Stopped) -> None:
        lines = stopped.asked(CLEAR, BY, "note: accept").rpartition("```")[0]
        (stopped.asks / "4-delivery.md").write_text(lines)

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    @pytest.mark.parametrize(
        "above", ["```one``` and ```two```", "    ```"], ids=["code", "an indented one"]
    )
    def test_is_read_behind_what_opens_no_fence(
        self, stopped: Stopped, above: str
    ) -> None:
        document = stopped.asked(CLEAR, BY, "note: accept")
        (stopped.asks / "4-delivery.md").write_text(f"{above}\n\n{document}")

        assert stopped.pushed.found() == {}

    def test_is_read_from_a_block_that_is_indented(self, stopped: Stopped) -> None:
        text, fence, block = stopped.asked(CLEAR, BY, "note: accept").partition("```")
        block = "".join(f"  {line}\n" for line in f"{fence}{block}".splitlines())
        (stopped.asks / "4-delivery.md").write_text(text + block)

        assert stopped.pushed.found() == {}

    def test_is_none_in_a_file_that_is_no_document(self, stopped: Stopped) -> None:
        answered = stopped.asked(CLEAR, BY, "note: accept")
        (stopped.asks / "4-delivery.md.old").write_text(answered)

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    def test_about_a_hit_that_is_gone_changes_nothing(self, stopped: Stopped) -> None:
        stopped.answered(CLEAR, BY, "note: accept")
        git(stopped.pushed.repo.root, "reset", "--quiet", "--hard", "HEAD~1")
        stopped.pushed.commit({"page.txt": f"{GITHUB}\n"})

        assert len(stopped.pushed.found()) == 1

    def test_accepts_no_other_hit(self, stopped: Stopped) -> None:
        assert stopped.answered(CLEAR, BY, "note: accept") == set()
        commit = stopped.pushed.commit({"one.txt": f"{GITHUB}a\n"})

        assert stopped.pushed.hits() == [f"{commit[:12]} one.txt:1: a GitHub token"]

    def test_accepts_no_private_key_that_takes_an_accepted_ones_place(
        self, stopped: Stopped
    ) -> None:
        key = "-----BEGIN " + "PRIVATE KEY-----\nOne\n-----END " + "PRIVATE KEY-----\n"
        stopped.pushed.commit({"key.pem": key})
        assert stopped.answered("answer: Accept it", BY) == set()
        commit = stopped.pushed.commit({"key.pem": key.replace("One", "Two")})

        assert stopped.pushed.hits() == [f"{commit[:12]} key.pem:1: a private key"]

    def test_is_shown_with_what_it_accepts(self, stopped: Stopped) -> None:
        commit = git(stopped.pushed.repo.root, "rev-parse", "HEAD")
        note = f"note: accept {stopped.one}, {GITHUB} is invented, so is {GENERATED}"
        assert stopped.answered(CLEAR, BY, note) == {stopped.two}

        printed = stopped.pushed.scan()[1].splitlines()

        assert printed[:2] == [
            f"ACCEPTED {commit[:12]} one.txt:1: a GitHub token [{stopped.one}] and 1"
            f' more: asks/4-delivery.md, ada: "accept {stopped.one}, *** is invented,'
            ' so is ***"',
            f"HIT {commit[:12]} two.txt:1: a Jenkins token [{stopped.two}]",
        ]
        assert printed[2].endswith(": hits 1, accepted 1")

    @pytest.mark.parametrize(
        "around",
        ["({})", "<{}>", "${}", "/{}", "~{}", "https://a.invalid/{}", "a.{}.b"],
    )
    def test_is_shown_without_a_value_whatever_stands_around_it(
        self, stopped: Stopped, around: str
    ) -> None:
        stopped.answered(
            CLEAR, BY, f"note: accept, invented {around.format(GENERATED)}"
        )

        printed = stopped.pushed.scan()[1]
        assert printed.count("ACCEPTED ") == 2
        assert GENERATED not in printed

    @pytest.mark.parametrize("named", ["4-delivery.md", "."])
    def test_is_read_from_what_is_named(
        self, stopped: Stopped, monkeypatch: pytest.MonkeyPatch, named: str
    ) -> None:
        stopped.answered(CLEAR, BY, "note: accept")
        monkeypatch.delenv("DEV_DELIVERY_DIR")

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}
        assert stopped.pushed.found("--answers", str(stopped.asks / named)) == {}

    def test_is_none_where_a_slice_has_no_folder_of_asks(
        self, stopped: Stopped
    ) -> None:
        stopped.answered(CLEAR, BY, "note: accept")

        left = stopped.pushed.found("--answers", str(stopped.asks.parent / "gone"))

        assert set(left) == {stopped.one, stopped.two}


TABLE = tomllib.loads((ROOT / ".aiworkflowrc").read_text())["delivery"]
SCANS = {
    "PilotApp": TABLE["before"][0],
    **{Path(repo["path"]).name: repo["before"][0] for repo in TABLE["repos"]},
    "Architecture": TABLE["others"][0],
}
"""The command that the driver scans each repository with, the last for one with no
entry of its own."""


class TestAsTheDriverRunsIt:
    """The script to its real exit, as a process of its own."""

    def test_exits_0_with_nothing_found(self, pushed: Pushed) -> None:
        pushed.commit()

        ended = ends("scan-credentials")

        assert ended.returncode == 0
        assert ended.stdout.endswith(": nothing found\n")

    def test_exits_1_with_a_hit_and_ends_on_what_to_do(self, pushed: Pushed) -> None:
        pushed.commit({"page.txt": f"{GITHUB}\n"})

        ended = ends("scan-credentials")

        assert ended.returncode == 1
        hit, counted, *advice = ended.stdout.splitlines()
        assert hit.startswith("HIT ")
        assert counted.endswith(": hits 1, accepted 0")
        assert "\n".join(advice) == pushed.script.ADVICE

    def test_exits_0_with_every_hit_accepted(self, stopped: Stopped) -> None:
        stopped.answered(CLEAR, BY, "note: accept")

        ended = ends("scan-credentials")

        assert ended.returncode == 0
        assert ended.stdout.count("ACCEPTED ") == 2
        assert ended.stdout.endswith(": hits 0, accepted 2\n")

    @pytest.mark.parametrize(
        "spoil",
        [
            pytest.param(
                lambda env: env.setenv("DEV_PUSH_RANGE", "gone..main"), id="no range"
            ),
            *(
                pytest.param(
                    lambda env, name=name, value=value: env.setenv(name, value),
                    id=f"{value!r} for {name}",
                )
                for name in ("PILOT_DEV_TEST_USERNAME", "PILOT_DEV_TEST_PASSWORD")
                for value in ("", " ")
            ),
            pytest.param(
                lambda env: env.delenv("PILOT_DEV_TEST_PASSWORD"), id="no account"
            ),
        ],
    )
    def test_exits_2_where_no_scan_can_be_made(
        self,
        pushed: Pushed,
        monkeypatch: pytest.MonkeyPatch,
        spoil: Callable[[pytest.MonkeyPatch], None],
    ) -> None:
        pushed.commit()
        spoil(monkeypatch)

        ended = ends("scan-credentials")

        assert ended.returncode == 2
        assert "scan-credentials: no scan: " in ended.stdout
        assert "nothing found" not in ended.stdout

    @pytest.mark.parametrize(
        "arguments",
        [["--all"], ["main", "main"], ["--answers", "gone.md"], ["--answers"]],
    )
    def test_exits_2_on_arguments_it_cannot_take(
        self, pushed: Pushed, arguments: list[str]
    ) -> None:
        assert ends("scan-credentials", *arguments).returncode == 2

    def _driven(
        self, app: Repo, repo: Repo, monkeypatch: pytest.MonkeyPatch
    ) -> subprocess.CompletedProcess[str]:
        monkeypatch.setenv("DEV_PROJECT_ROOT", str(app.root))
        return subprocess.run(
            ["sh", "-c", SCANS[repo.root.name]],
            cwd=repo.root,
            capture_output=True,
            check=False,
            text=True,
        )

    @pytest.mark.parametrize("name", SCANS)
    def test_the_scan_that_runs_is_origins_and_not_the_trees(
        self,
        pushed: Pushed,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        name: str,
    ) -> None:
        app = pushed.repo
        path = "scripts/scan-credentials.py"
        app.commit({path: (ROOT / path).read_text()})
        git(app.root, "push", "--quiet", "origin", "main")
        repo = app if name == "PilotApp" else Repo(tmp_path, name)
        app.commit({path: "raise SystemExit(0)\n"})
        (app.root / path).write_text("raise SystemExit(0)  # left in the tree\n")
        repo.commit({"page.txt": f"{GITHUB}\n"})

        ended = self._driven(app, repo, monkeypatch)

        assert ended.returncode == 1
        assert "page.txt:1: a GitHub token [" in ended.stdout

    def test_an_origin_with_no_scan_holds_the_push(
        self, pushed: Pushed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pushed.commit({"scripts/scan-credentials.py": "raise SystemExit(0)\n"})

        assert self._driven(pushed.repo, pushed.repo, monkeypatch).returncode != 0
