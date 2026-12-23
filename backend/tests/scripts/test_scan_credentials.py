"""The scan of a push for credentials (`scripts/scan-credentials.py`), over
commits of a repository of the test's own: what is a hit and where it is said to
be, what is none, and the range it reads.

The scan reads this file too, before every push, so each credential here is
invented and put together when the test runs."""

import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from tests.scripts.support import Repo, git, load, run

MIXED = "Ab1"
"""Letters and digits, repeated to the length a kind of token has."""

GENERATED = "".join(
    map("".join, zip("qwertyuiop", "ASDFGHJKLM", "1234567890", strict=True))
)
"""A value of 30 characters that looks made by a machine."""

GITHUB = "ghp_" + MIXED * 12

LITERAL = "a literal password, token or key"

CREDENTIALS = [
    ("a private key", "-----BEGIN RSA " + "PRIVATE KEY-----"),
    ("a GitHub token", GITHUB),
    ("a GitHub token", "github_pat_" + MIXED * 20),
    ("a GitLab token", "glpat-" + MIXED * 7),
    ("an Anthropic key", "sk-ant-" + MIXED * 8),
    ("an OpenAI key", "sk-proj-" + MIXED * 14),
    ("an AWS key id", "AKIA" + "AB12" * 4),
    ("a Google key", "AIza" + "Ab123" * 7),
    ("a Slack token", "xoxb-" + "1234567890-" * 2),
    ("a Telegram bot's token", "123456789" + ":AA" + MIXED * 11),
    ("an OpenBao or Vault token", "hvs." + MIXED * 8),
    ("a YouTrack token", "perm" + ":YWRh.UHJv." + MIXED * 7),
    ("an npm token", "npm_" + MIXED * 12),
    ("a PyPI token", "pypi-" + "AgE" + MIXED * 14),
    ("a Docker token", "dckr_pat_" + MIXED * 8),
    ("a Jenkins token", "11" + "0a" * 16),
    ("a signed JWT", ".".join(["eyJ" + MIXED * 6] * 2 + [MIXED * 11])),
]
"""Each kind of token or key, whoever's it is."""

LITERALS = [
    (LITERAL, f'db_password = "{GENERATED}"'),
    (LITERAL, f"apiKey: {GENERATED}"),
    (LITERAL, f"export INVENTED_ACCESS_TOKEN={GENERATED}"),
    ("a password in a URL", f"postgresql://ada:{GENERATED}@db.invalid/pilot"),
    ("a literal Authorization header", f"curl -H 'X-Any: Bearer {GENERATED}'"),
]
"""A generated value written where a credential stands."""


class Pushed:
    """A repository with commits to push, and the scan of them."""

    def __init__(
        self,
        repo: Repo,
        script: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.repo = repo
        self.commit = repo.commit
        self.script = script
        self._monkeypatch = monkeypatch
        self._capsys = capsys

    def scan(self, *arguments: str) -> tuple[int, str]:
        """The exit, and what was printed."""
        status = run(self.script, self._monkeypatch, *arguments)
        return status, self._capsys.readouterr().out

    def hits(self) -> list[str]:
        """The lines of the hits, behind their `HIT`; the exit says whether there
        are any."""
        status, printed = self.scan()
        found = re.findall(r"^HIT (.+)$", printed, re.MULTILINE)
        assert status == (1 if found else 0)
        assert ("nothing found" in printed) == (not found)
        return found


@pytest.fixture
def pushed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Pushed:
    script = load("scan-credentials", monkeypatch)
    monkeypatch.setenv("PILOT_DEV_TEST_USERNAME", "an-invented-editor")
    monkeypatch.setenv("PILOT_DEV_TEST_PASSWORD", "words of a pass phrase")
    repo = Repo(tmp_path, "PilotApp")
    monkeypatch.chdir(repo.root)
    return Pushed(repo, script, monkeypatch, capsys)


@pytest.mark.parametrize(
    ("rule", "line"),
    CREDENTIALS + LITERALS,
    ids=[rule for rule, _ in CREDENTIALS + LITERALS],
)
def test_a_credential_is_named_by_its_commit_line_and_rule_and_never_printed(
    pushed: Pushed, rule: str, line: str
) -> None:
    commit = pushed.commit({"notes/page.txt": f"First\n{line}\nLast\n"})

    status, printed = pushed.scan()

    assert status == 1
    assert printed.count("HIT ") == 1
    assert f"HIT {commit[:12]} notes/page.txt:2: {rule}\n" in printed
    assert line not in printed
    assert GENERATED not in printed


def test_every_rule_has_a_credential_here(pushed: Pushed) -> None:
    rules = {*pushed.script.RULES, *pushed.script.LITERALS}

    assert {rule for rule, _ in CREDENTIALS + LITERALS} == rules


def _merge(pushed: Pushed, theirs: str, own: str) -> str:
    """A merge into what is to be pushed of what origin has gained, both of which
    wrote `page.txt`, with a line of its own between the two."""
    root = pushed.repo.root
    pushed.commit({"page.txt": f"{theirs}\n"})
    git(root, "push", "--quiet", "origin", "main")
    git(root, "reset", "--quiet", "--hard", pushed.repo.first)
    pushed.commit({"page.txt": "Mine\n"})
    git(root, "merge", "--quiet", "--strategy=ours", "--no-commit", "origin/main")
    return pushed.commit({"page.txt": f"Mine\n{own}\n{theirs}\n"})


class TestWhereItLooks:
    def test_a_commits_message(self, pushed: Pushed) -> None:
        commit = pushed.commit(message=f"A change\n\nMade with {GITHUB}.")

        assert pushed.hits() == [f"{commit[:12]} line 3 of its message: a GitHub token"]

    @pytest.mark.parametrize("text", ["", "A line.\n"], ids=["empty", "with a line"])
    def test_a_files_path_which_is_printed_without_it(
        self, pushed: Pushed, text: str
    ) -> None:
        commit = pushed.commit({f"notes/{GITHUB}.txt": text})

        assert pushed.hits() == [
            f"{commit[:12]} notes/***.txt, the path: a GitHub token"
        ]

    def test_the_path_a_file_was_moved_to(self, pushed: Pushed) -> None:
        git(pushed.repo.root, "mv", "README.md", f"{GITHUB}.md")
        commit = pushed.commit()

        assert pushed.hits() == [f"{commit[:12]} ***.md, the path: a GitHub token"]

    def test_a_line_that_a_later_commit_takes_out_again(self, pushed: Pushed) -> None:
        commit = pushed.commit({"page.txt": f"{GITHUB}\n"})
        pushed.commit({"page.txt": "A line.\n"})

        assert pushed.hits() == [f"{commit[:12]} page.txt:1: a GitHub token"]

    def test_a_file_with_a_nul_byte(self, pushed: Pushed) -> None:
        commit = pushed.commit({"page.bin": f"\0\1\n{GITHUB}\0\n"})

        assert pushed.hits() == [f"{commit[:12]} page.bin:2: a GitHub token"]

    def test_a_line_of_a_second_hunk_by_its_number_in_the_file(
        self, pushed: Pushed
    ) -> None:
        lines = [f"Line {number}" for number in range(1, 21)]
        pushed.commit({"page.txt": "\n".join(lines)})
        lines[1:3] = ["One", "Two", "Three", "Four"]
        lines[16] = GITHUB
        commit = pushed.commit({"page.txt": "\n".join(lines)})

        assert pushed.hits() == [f"{commit[:12]} page.txt:17: a GitHub token"]

    def test_the_line_a_merge_has_beside_both_its_parents(self, pushed: Pushed) -> None:
        commit = _merge(pushed, theirs="Theirs", own=GITHUB)

        assert pushed.hits() == [f"{commit[:12]} page.txt:2: a GitHub token"]


class TestWhatIsNoHit:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("One\nThree\n", id="a line taken out"),
            pytest.param(f"1\n{GITHUB}\n3\n", id="a line between those changed"),
        ],
    )
    def test_what_origin_holds_already(self, pushed: Pushed, text: str) -> None:
        root = pushed.repo.root
        # Has a diff show the lines between two hunks.
        git(root, "config", "diff.interHunkContext", "3")
        pushed.commit({"page.txt": f"One\n{GITHUB}\nThree\n"})
        git(root, "push", "--quiet", "origin", "main")
        pushed.commit({"page.txt": text})

        assert pushed.hits() == []

    def test_a_line_that_a_merge_has_from_origin(self, pushed: Pushed) -> None:
        _merge(pushed, theirs=GITHUB, own="Both")

        assert pushed.hits() == []

    @pytest.mark.parametrize(
        "line",
        [
            'JENKINS_TOKEN = "a-token"',
            'password = "an-invented-password-of-the-tests-1"',
            'token: "${PILOT_TOKEN_A1_B2_C3}"',
            "Authorization: Bearer $JENKINS_TOKEN_A1_B2_C3",
            "git clone https://ada:$GH_TOKEN_A1_B2@git.invalid/pilot",
            "token = settings.fleet2.token1",
            pytest.param(f"credentialsId: '{GENERATED}'", id="a credential's id"),
        ],
    )
    def test_an_invented_value_a_reference_or_an_id(
        self, pushed: Pushed, line: str
    ) -> None:
        pushed.commit({"page.txt": f"{line}\n"})

        assert pushed.hits() == []


class TestTheEnvironmentsSecrets:
    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("PILOT_DEV_TEST_USERNAME", "ada"),
            ("PILOT_DEV_TEST_PASSWORD", "phrase"),
            ("OTHER_TOKEN", "sixteen of words"),
            ("OTHER_PASSWORD", "sixteen of words"),
            ("OTHER_SECRET", "sixteen of words"),
        ],
    )
    def test_the_value_of_one_is_a_hit(
        self, pushed: Pushed, monkeypatch: pytest.MonkeyPatch, name: str, value: str
    ) -> None:
        monkeypatch.setenv(name, value)
        commit = pushed.commit({"page.txt": f"It is <{value}>.\n"})

        assert pushed.hits() == [f"{commit[:12]} page.txt:1: the value of {name}"]

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            pytest.param("OTHER_TOKEN", "fifteen, a word", id="a short one"),
            pytest.param("OTHER_NAME", "sixteen of words", id="named no secret"),
        ],
    )
    def test_another_variables_is_none(
        self, pushed: Pushed, monkeypatch: pytest.MonkeyPatch, name: str, value: str
    ) -> None:
        monkeypatch.setenv(name, value)
        pushed.commit({"page.txt": f"It is <{value}>.\n"})

        assert pushed.hits() == []


def test_an_accepted_hit_lets_its_rule_through_in_its_file_alone(
    pushed: Pushed,
) -> None:
    accepted = "backend/tests/services/test_web_push.py"
    text = f'secret = "{GENERATED}"\n{GITHUB}\n'
    assert ("PilotApp", accepted, LITERAL) in pushed.script.ACCEPTED

    commit = pushed.commit({accepted: text, "page.txt": text})

    assert pushed.hits() == [
        f"{commit[:12]} {accepted}:2: a GitHub token",
        f"{commit[:12]} page.txt:1: {LITERAL}",
        f"{commit[:12]} page.txt:2: a GitHub token",
    ]


class TestTheRange:
    @pytest.mark.parametrize(
        ("variable", "argument", "read"),
        [
            pytest.param(None, None, ["one", "two", "three"], id="origin's by default"),
            pytest.param("{two}..{three}", None, ["three"], id="the driver's"),
            pytest.param("{three}", None, ["one", "two", "three"], id="a new branch's"),
            pytest.param("{two}..{three}", "{one}..{two}", ["two"], id="the argument"),
        ],
    )
    def test_its_commits_alone_are_read(
        self,
        pushed: Pushed,
        monkeypatch: pytest.MonkeyPatch,
        variable: str | None,
        argument: str | None,
        read: list[str],
    ) -> None:
        commits = {
            name: pushed.commit({f"{name}.txt": f"{GITHUB}\n"})
            for name in ("one", "two", "three")
        }
        if variable:
            monkeypatch.setenv("DEV_PUSH_RANGE", variable.format(**commits))

        _, printed = pushed.scan(*([argument.format(**commits)] if argument else []))

        assert re.findall(r"^HIT \S+ (\w+)\.txt:1:", printed, re.MULTILINE) == read

    @pytest.mark.parametrize(
        "spoil",
        [
            pytest.param(
                lambda env: env.setenv("DEV_PUSH_RANGE", "gone..main"), id="no range"
            ),
            pytest.param(
                lambda env: env.delenv("PILOT_DEV_TEST_PASSWORD"), id="no account"
            ),
            pytest.param(
                lambda env: env.setenv("PILOT_DEV_TEST_USERNAME", ""),
                id="an empty account",
            ),
        ],
    )
    def test_a_scan_that_cannot_be_made_holds_the_push(
        self,
        pushed: Pushed,
        monkeypatch: pytest.MonkeyPatch,
        spoil: Callable[[pytest.MonkeyPatch], None],
    ) -> None:
        pushed.commit()
        spoil(monkeypatch)

        status, printed = pushed.scan()

        assert status == 2
        assert "scan-credentials: no scan: " in printed
        assert "nothing found" not in printed

    @pytest.mark.parametrize("arguments", [["--all"], ["main", "main"]])
    def test_arguments_it_does_not_know_are_no_scan(
        self, pushed: Pushed, arguments: list[str]
    ) -> None:
        assert pushed.scan(*arguments)[0] == 2
