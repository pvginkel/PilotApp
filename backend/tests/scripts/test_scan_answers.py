"""What clears a hit of the scan for credentials (`scripts/scan-credentials.py`):
the answer of a person to the document the run loop's driver stopped with, and
nothing that the slice has in its tree. And the script as the driver runs it, a
process of its own to its exit."""

import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.scripts.scanned import GITHUB, JENKINS, Pushed, pushed_to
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
            ["note: 'accept: it''s an invented one'"],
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

    def test_accepts_every_hit_by_that_option_with_a_reason(
        self, stopped: Stopped
    ) -> None:
        left = stopped.answered("answer: Accept it", BY, "note: The tests' own.")

        assert left == set()

    def test_accepts_by_that_option_those_its_note_gives(
        self, stopped: Stopped
    ) -> None:
        left = stopped.answered("answer: Accept it", BY, f"note: accept {stopped.one}")

        assert left == {stopped.two}

    @pytest.mark.parametrize(
        ("note", "open_"),
        [
            pytest.param("accept {one}", {"two"}, id="one"),
            pytest.param("Accept: [{one}], not the other", {"two"}, id="in brackets"),
            pytest.param("accept `{two}`. Invented.", {"one"}, id="as code"),
            pytest.param("accept {one}, {two}", set(), id="two"),
            pytest.param("accept {one} and {two}", set(), id="one and one"),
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
            pytest.param([BY, "note: accept"], id="no answer"),
        ],
    )
    def test_accepts_nothing_where_no_person_says_so(
        self, stopped: Stopped, lines: list[str]
    ) -> None:
        assert stopped.answered(*lines) == {stopped.one, stopped.two}
        assert "not understood" not in stopped.pushed.scan()[1]

    @pytest.mark.parametrize(
        ("answer", "note"),
        [
            ("Clear it", "accept all but the second"),
            ("Clear it", "accept all, but not the second"),
            ("Clear it", "accept both"),
            ("Clear it", "acceptable"),
            ("Clear it", "I accept them"),
            ("Clear it", "accept, for {one} is invented"),
            ("Clear it", "accept {one}, and later {two}"),
            ("Clear it", "accept 0123456789ab"),
            ("Clear it", "accept\n  all but the second"),
            ("Accept them", "but the second"),
            ("Accept it", "accept all but the second"),
            ("Accept the first", ""),
        ],
    )
    def test_that_is_not_understood_accepts_nothing_and_is_named(
        self, stopped: Stopped, answer: str, note: str
    ) -> None:
        note = note.format(one=stopped.one, two=stopped.two)

        left = stopped.answered(f"answer: {answer}", BY, f"note: {note}")

        assert left == {stopped.one, stopped.two}
        said = " ".join(
            (note if "accept" in note.lower() else f"{answer} {note}").split()
        )
        assert (
            "scan-credentials: not understood, so it accepts nothing:"
            f' asks/4-delivery.md, ada: "{said}". Write `accept` alone, or `accept` and'
            " the ids of those it is about.\n"
        ) in stopped.pushed.scan()[1]

    def test_that_is_not_understood_is_not_named_once_its_hits_are_clear(
        self, stopped: Stopped
    ) -> None:
        first = stopped.asked(CLEAR, BY, "note: accept both")
        second = stopped.asked(CLEAR, BY, "note: accept")
        (stopped.asks / "4-delivery.md").write_text(first)
        (stopped.asks / "5-delivery.md").write_text(second)

        assert "not understood" not in stopped.pushed.scan()[1]

    def test_accepts_none_that_another_section_quotes(self, stopped: Stopped) -> None:
        first = stopped.asked("answer: Stop the slice", BY)
        named = f"See [{stopped.one}]"
        second = stopped.asked(CLEAR, BY, "note: accept", hits=named)
        (stopped.asks / "4-delivery.md").write_text(first + second)

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    @pytest.mark.parametrize("around", ["`````markdown", "~~~"])
    def test_in_a_code_block_is_none(self, stopped: Stopped, around: str) -> None:
        shown = stopped.asked(CLEAR, BY, "note: accept")
        end = around.removesuffix("markdown")
        (stopped.asks / "4-delivery.md").write_text(f"{around}\n{shown}{end}\n")

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    def test_in_a_fence_of_no_blocks_kind_is_none(self, stopped: Stopped) -> None:
        lines = stopped.asked(CLEAR, BY, "note: accept").replace("decision id=D1", "")
        (stopped.asks / "4-delivery.md").write_text(lines)

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}

    def test_accepts_no_other_hit(self, stopped: Stopped) -> None:
        assert stopped.answered(CLEAR, BY, "note: accept") == set()
        commit = stopped.pushed.commit({"one.txt": f"{GITHUB}a\n"})

        assert stopped.pushed.hits() == [f"{commit[:12]} one.txt:1: a GitHub token"]

    def test_is_shown_with_what_it_accepts(self, stopped: Stopped) -> None:
        commit = git(stopped.pushed.repo.root, "rev-parse", "HEAD")
        note = f"note: accept {stopped.one}, {GITHUB} is invented"
        assert stopped.answered(CLEAR, BY, note) == {stopped.two}

        printed = stopped.pushed.scan()[1].splitlines()

        assert printed[:2] == [
            f"ACCEPTED {commit[:12]} one.txt:1: a GitHub token [{stopped.one}] and 1"
            f' more: asks/4-delivery.md, ada: "accept {stopped.one}, *** is invented"',
            f"HIT {commit[:12]} two.txt:1: a Jenkins token [{stopped.two}]",
        ]
        assert printed[2].endswith(": hits 1, accepted 1")

    @pytest.mark.parametrize("named", ["4-delivery.md", "."])
    def test_is_read_from_what_is_named(
        self, stopped: Stopped, monkeypatch: pytest.MonkeyPatch, named: str
    ) -> None:
        stopped.answered(CLEAR, BY, "note: accept")
        monkeypatch.delenv("DEV_DELIVERY_DIR")

        assert set(stopped.pushed.found()) == {stopped.one, stopped.two}
        assert stopped.pushed.found("--answers", str(stopped.asks / named)) == {}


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
