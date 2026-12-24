"""The scan of a push for credentials (`scripts/scan-credentials.py`), over
commits of a repository of the test's own: what is a hit and where it is said to
be, what is none, the id each has, and the range it reads. What clears a hit, and
how the script ends, is in `test_scan_answers.py`.

The scan reads this file too, before every push, so each credential here is
invented and put together when the test runs."""

import base64
import json
import re
import time
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import quote, quote_plus

import pytest

from tests.scripts.scanned import GENERATED, GITHUB, JENKINS, MIXED, Pushed, pushed_to
from tests.scripts.support import Repo, git

KEY = "-----BEGIN {}" + "PRIVATE KEY-----"

LITERAL = "a literal password, token or key"

CREDENTIALS = [
    ("a private key", KEY.format("")),
    ("a private key", KEY.format("RSA ")),
    ("a private key", KEY.format("PGP ").replace("KEY", "KEY BLOCK")),
    *(
        (
            "a private key in base64",
            base64.b64encode(KEY.format(kind).encode()).decode(),
        )
        for kind in ("", "RSA ", "EC ", "OPENSSH ", "ENCRYPTED ")
    ),
    *(("a GitHub token", f"gh{kind}_" + MIXED * 12) for kind in "pousr"),
    ("a GitHub token", "github_pat_" + MIXED * 20),
    ("a GitLab token", "glpat-" + MIXED * 7),
    ("an Anthropic key", "sk-ant-" + MIXED * 8),
    ("an OpenAI key", "sk-" + MIXED * 14),
    ("an OpenAI key", "sk-proj-" + MIXED * 14),
    ("an AWS key id", "AKIA" + "AB12" * 4),
    ("an AWS key id", "ASIA" + "AB12" * 4),
    ("a Google key", "AIza" + "Ab123" * 7),
    *(("a Slack token", f"xox{kind}-" + "1234567890-" * 2) for kind in "abeoprs"),
    ("a Telegram bot's token", "123456789" + ":AA" + MIXED * 11),
    ("a Telegram bot's token", "123456789" + ":AA" + MIXED * 10 + "Ab-"),
    *(("a Vault token", f"hv{kind}." + MIXED * 8) for kind in "sbr"),
    ("a YouTrack token", "perm" + ":YWRh.UHJv." + MIXED * 7),
    ("a YouTrack token", "perm" + "-YWRh.UHJv." + MIXED * 7),
    ("an npm token", "npm_" + MIXED * 12),
    ("a PyPI token", "pypi-" + "AgE" + MIXED * 14),
    ("a Docker token", "dckr_pat_" + MIXED * 8),
    ("a Docker token", "dckr_oat_" + MIXED * 8),
    ("a Jenkins token", JENKINS),
    ("a signed JWT", ".".join(["eyJ" + MIXED * 6] * 2 + [MIXED * 11])),
    *(("an OpenBao token", f"X-Any: {kind}.{GENERATED[:24]}") for kind in "sbr"),
    ("a password in a URL", f"postgresql://ada:{GENERATED}@db.invalid/pilot"),
    ("a password in a URL", f"redis://:{GENERATED}@cache.invalid/0"),
    ("a literal Authorization header", f"curl -H 'X-Any: Bearer {GENERATED}'"),
    ("a literal Authorization header", f"authorization: basic {GENERATED}"),
]
"""Each kind of token or key, whoever's it is."""

LITERALS = [
    f'db_password = "{GENERATED}"',
    f"passwd: '{GENERATED}'",
    f"client_secret=`{GENERATED}`",
    f'"ADA_TOKEN" => "{GENERATED}",',
    f"apiKey: {GENERATED}",
    f'private-key := "{GENERATED}"',
    f"export INVENTED_ACCESS_KEY={GENERATED}",
    f"credential: {GENERATED}",
    f"credentials: {GENERATED}",
    f'"password_of_ada": "{GENERATED}"',
    f'token = "{GENERATED[:16]}"',
    f"DB_PASSWORD={GENERATED[:16]}",
    f"{{password: {GENERATED}, user: ada}}",
    f"{{user: ada, password: {GENERATED}}}",
    f"password={GENERATED}&user=ada",
    f"password={GENERATED};",
    f'["-e", "DB_PASSWORD={GENERATED}"]',
    f'curl -d "{{\\"password\\":\\"{GENERATED}\\"}}"',
    f'token: str = "{GENERATED}"',
    f'const token: string | undefined = "{GENERATED}";',
    f'os.environ.get("API_TOKEN", "{GENERATED}")',
    f'os.environ["API_TOKEN"] or "{GENERATED}"',
    f'process.env.API_TOKEN ?? "{GENERATED}"',
    f'process.env.API_TOKEN || "{GENERATED}"',
    f"${{API_TOKEN:-{GENERATED}}}",
    f'${{API_TOKEN:-"{GENERATED}"}}',
    f"tool --password {GENERATED} run",
    f"tool --api-token-of-ada '{GENERATED}'",
    f'{{"name": "DB_PASSWORD", "value": "{GENERATED}"}}',
]
"""A generated value written where a credential stands."""

NO_CREDENTIALS = [
    'JENKINS_TOKEN = "a-token"',
    'password = "an-invented-password-of-the-tests-1"',
    'password = "abcdefghijklmnopqrstuvwx"',
    'password = "aB1aB1aB1aB1aB1aB1aB1aB1"',
    'token: "${PILOT_TOKEN_A1_B2_C3}"',
    'token: "/a1/b2/c3/d4/e5/f6/g7"',
    'token: "a1...b2c3d4e5f6g7h8i9"',
    'token: "a1b2://c3d4e5f6g7h8i9"',
    'token: "app2.env3.key4.v5"',
    "Authorization: Bearer $JENKINS_TOKEN_A1_B2_C3",
    "git clone https://ada:$GH_TOKEN_A1_B2@git.invalid/pilot",
    "token = settings.fleet2.token1",
    "tasks.readTheValueOf2TokensNow()",
    "s.readTheValuesOfAllTheseTokens()",
    "disk-of-the-second-node-1-and-the-third-node-2-and-3",
    f"0{JENKINS}",
    f"{JENKINS}0",
    f"credentialsId: '{GENERATED}'",
    f"digest: {GENERATED}",
]
"""What only looks like one: an invented value, a reference to one, its id."""

ALL = CREDENTIALS + [(LITERAL, line) for line in LITERALS]


@pytest.fixture
def pushed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Pushed:
    return pushed_to(tmp_path, monkeypatch, capsys)


def _a_file_each(lines: Iterable[str]) -> dict[str, str]:
    """A file for each line, so that each is a hit of its own, or none."""
    return {
        f"notes/{number:02}.txt": f"First\n{line}\nLast\n"
        for number, line in enumerate(lines)
    }


class TestWhatIsAHit:
    def test_a_credential_is_named_by_its_commit_line_and_rule_and_never_printed(
        self, pushed: Pushed
    ) -> None:
        commit = pushed.commit(_a_file_each(line for _, line in ALL))

        status, printed = pushed.scan()

        assert status == 1
        assert re.findall(r"^HIT (.*) \[\w+\]$", printed, re.MULTILINE) == [
            f"{commit[:12]} notes/{number:02}.txt:2: {rule}"
            for number, (rule, _) in enumerate(ALL)
        ]
        assert [line for _, line in ALL if line in printed] == []
        assert GENERATED[:16] not in printed

    def test_every_rule_has_a_credential_here(self, pushed: Pushed) -> None:
        literals = {rule for rule, _ in pushed.script.LITERALS}

        assert {rule for rule, _ in ALL} == {*pushed.script.RULES, *literals}

    @pytest.mark.parametrize(
        ("rule", "token"),
        [
            ("a GitHub token", GITHUB),
            ("an OpenAI key", "sk-" + MIXED * 14),
            ("a Jenkins token", JENKINS),
            ("an OpenBao token", f"s.{GENERATED[:24]}"),
        ],
        ids=["GitHub", "OpenAI", "Jenkins", "OpenBao"],
    )
    def test_one_behind_an_escape_or_a_colour_code(
        self, pushed: Pushed, rule: str, token: str
    ) -> None:
        before = ["KEY_", "\x1b[32m", "\x1b[m", "\\n", "\\u003c", "\\x3a", "%3A%2F"]
        commit = pushed.commit(_a_file_each(f"{text}{token}" for text in before))

        assert pushed.hits() == [
            f"{commit[:12]} notes/{number:02}.txt:2: {rule}"
            for number in range(len(before))
        ]

    def test_a_telegram_bots_token_in_its_url(self, pushed: Pushed) -> None:
        token = "123456789" + ":AA" + MIXED * 11
        commit = pushed.commit({"page.txt": f"https://bot.invalid/bot{token}/send\n"})

        assert pushed.hits() == [f"{commit[:12]} page.txt:1: a Telegram bot's token"]

    @pytest.mark.parametrize(
        "lines",
        [
            pytest.param(f"- name: DB_PASSWORD\n  value: {GENERATED}", id="a variable"),
            pytest.param(
                f"token =\nTHE_KEY_OF_ADA_TOKEN={GENERATED}", id="a line's own"
            ),
            pytest.param(f'token = (\n    "{GENERATED}"\n)', id="in brackets"),
            pytest.param(f'token =\nthe_password_of_ada = "{GENERATED}"', id="its own"),
        ],
    )
    def test_a_literal_over_two_lines(self, pushed: Pushed, lines: str) -> None:
        commit = pushed.commit({"page.txt": f"{lines}\n"})

        assert pushed.hits() == [f"{commit[:12]} page.txt:2: {LITERAL}"]

    def test_a_literal_whose_name_stands_above_it_already(self, pushed: Pushed) -> None:
        pushed.commit({"page.txt": "- name: DB_PASSWORD\n  value: none\n"})
        commit = pushed.commit(
            {"page.txt": f"- name: DB_PASSWORD\n  value: {GENERATED}\n"}
        )

        assert pushed.hits() == [f"{commit[:12]} page.txt:2: {LITERAL}"]

    def test_a_known_token_in_a_literal_is_that_token_alone(
        self, pushed: Pushed
    ) -> None:
        commit = pushed.commit({"page.txt": f'token = "ghp_{GENERATED}aB3dE5"\n'})

        assert pushed.hits() == [f"{commit[:12]} page.txt:1: a GitHub token"]

    def test_text_in_utf_16(self, pushed: Pushed) -> None:
        text = "".join(f"{char}\0" for char in f"One\n{GITHUB}\n")
        commit = pushed.commit({"page.txt": text})

        assert pushed.hits() == [f"{commit[:12]} page.txt:2: a GitHub token"]

    def test_a_line_as_long_as_a_minified_files(self, pushed: Pushed) -> None:
        started = time.monotonic()
        commit = pushed.commit({"page.js": "a-" * 50_000 + f" {GITHUB}\n"})

        assert pushed.hits() == [f"{commit[:12]} page.js:1: a GitHub token"]
        assert time.monotonic() - started < 10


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

    @pytest.mark.parametrize(
        ("name", "line", "rule"),
        [
            pytest.param(
                "an-invented-editor",
                GITHUB,
                "a GitHub token",
                id="a secret of the environment's",
            ),
            pytest.param(GENERATED, f"token={GENERATED}", LITERAL, id="the line's own"),
        ],
    )
    def test_the_path_of_a_line_is_printed_without_what_it_has_of_one(
        self, pushed: Pushed, name: str, line: str, rule: str
    ) -> None:
        commit = pushed.commit({f"notes/{name}.txt": f"{line}\n"})

        assert f"{commit[:12]} notes/***.txt:1: {rule}" in pushed.hits()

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

    @pytest.mark.parametrize(
        ("own", "attributes"),
        [
            pytest.param(GITHUB, "", id="text"),
            pytest.param(f"\0{GITHUB}", "", id="a file with a NUL byte"),
            pytest.param(GITHUB, "*.txt -diff\n", id="a file git shows no diff of"),
        ],
    )
    def test_the_line_a_merge_has_beside_both_its_parents(
        self, pushed: Pushed, own: str, attributes: str
    ) -> None:
        (pushed.repo.root / ".git/info/attributes").write_text(attributes)
        commit = _merge(pushed, theirs="Theirs", own=own)

        assert pushed.hits() == [f"{commit[:12]} page.txt:2: a GitHub token"]

    @pytest.mark.parametrize(
        ("setting", "value"),
        [
            ("diff.relative", "true"),
            ("diff.noprefix", "true"),
            ("diff.external", "true"),
            ("diff.context", "9"),
            ("diff.suppressBlankEmpty", "true"),
            ("diff.upper.textconv", "echo Nothing; true"),
            ("color.ui", "always"),
            ("core.bigFileThreshold", "1"),
            ("core.quotePath", "true"),
            ("log.showSignature", "true"),
            ("i18n.logOutputEncoding", "UTF-16"),
        ],
    )
    def test_whatever_the_repositorys_configuration_makes_of_a_diff(
        self,
        pushed: Pushed,
        monkeypatch: pytest.MonkeyPatch,
        setting: str,
        value: str,
    ) -> None:
        root = pushed.repo.root
        pushed.commit({"sub/one.txt": "One\n", "é.txt": "One\n\nTwo\n\nThree\n"})
        git(root, "push", "--quiet", "origin", "main")
        commit = pushed.commit(
            {"é.txt": f"One\n\nTwo\n\n{GITHUB}\n"}, message=f"With {GITHUB}"
        )
        (root / ".git/info/attributes").write_text("*.txt diff=upper\n")
        git(root, "config", setting, value)
        monkeypatch.chdir(root / "sub")

        assert pushed.hits() == [
            f"{commit[:12]} line 1 of its message: a GitHub token",
            f"{commit[:12]} é.txt:5: a GitHub token",
        ]

    def test_a_first_commit_that_the_log_is_set_to_show_nothing_of(
        self, pushed: Pushed
    ) -> None:
        git(pushed.repo.root, "config", "log.showRoot", "false")
        git(pushed.repo.root, "checkout", "--quiet", "--orphan", "apart")
        commit = pushed.commit({"page.txt": f"{GITHUB}\n"})

        [hit] = pushed.found("apart").values()
        assert hit == f"{commit[:12]} page.txt:1: a GitHub token"

    @pytest.mark.parametrize("by", ["a replacement", "a graft"])
    def test_a_commit_that_this_clone_shows_as_another(
        self, pushed: Pushed, by: str
    ) -> None:
        root = pushed.repo.root
        other = pushed.commit({"page.txt": f"{GITHUB}\n"})
        git(root, "reset", "--quiet", "--hard", pushed.repo.first)
        commit = pushed.commit({"page.txt": f"{GITHUB}\n", "two.txt": "Two\n"})
        if by == "a graft":
            (root / ".git/info/grafts").write_text(f"{commit} {other}\n")
        else:
            git(root, "replace", commit, pushed.repo.first)

        assert pushed.hits() == [f"{commit[:12]} page.txt:1: a GitHub token"]


class TestWhatIsNoHit:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("One\nThree\n", id="a line taken out"),
            pytest.param(f"1\n{GITHUB}\n3\n", id="a line between those changed"),
        ],
    )
    def test_what_origin_holds_already(self, pushed: Pushed, text: str) -> None:
        pushed.commit({"page.txt": f"One\n{GITHUB}\nThree\n"})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        pushed.commit({"page.txt": text})

        assert pushed.hits() == []

    def test_a_line_of_a_file_that_moved(self, pushed: Pushed) -> None:
        pushed.commit({"page.txt": f"One\n{GITHUB}\nThree\n"})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        git(pushed.repo.root, "mv", "page.txt", "moved.txt")
        pushed.commit()

        assert pushed.hits() == []

    def test_the_path_of_a_file_that_goes(self, pushed: Pushed) -> None:
        pushed.commit({f"{GITHUB}.txt": "One\n"})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        git(pushed.repo.root, "rm", "--quiet", f"{GITHUB}.txt")
        pushed.commit()

        assert pushed.hits() == []

    def test_a_line_that_a_merge_has_from_origin(self, pushed: Pushed) -> None:
        _merge(pushed, theirs=GITHUB, own="Both")

        assert pushed.hits() == []

    def test_the_path_of_a_file_that_a_merge_has_from_origin(
        self, pushed: Pushed
    ) -> None:
        root = pushed.repo.root
        pushed.commit({f"{GITHUB}.txt": "One\n"})
        git(root, "push", "--quiet", "origin", "main")
        git(root, "reset", "--quiet", "--hard", pushed.repo.first)
        pushed.commit({"page.txt": "Mine\n"})
        git(root, "merge", "--quiet", "--no-edit", "origin/main")

        assert pushed.hits() == []

    def test_an_invented_value_a_reference_or_an_id(self, pushed: Pushed) -> None:
        pushed.commit(_a_file_each(NO_CREDENTIALS))

        assert pushed.hits() == []


PHRASE = 'Any+ "phrase"? ~/ü>1'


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
        "written",
        [
            pytest.param(quote(PHRASE), id="percent-encoded"),
            pytest.param(quote(PHRASE, safe=""), id="percent-encoded, a slash too"),
            pytest.param(quote_plus(PHRASE), id="in a form's body"),
            pytest.param(quote(PHRASE, safe="").lower(), id="in lower-case digits"),
            pytest.param(json.dumps(PHRASE)[1:-1], id="in JSON"),
            pytest.param(
                json.dumps(PHRASE, ensure_ascii=False)[1:-1], id="its letters"
            ),
            pytest.param(
                json.dumps(PHRASE)[1:-1].replace(">", "\\u003E"), id="escaped"
            ),
            *(
                pytest.param(encode(f"{before}{PHRASE}z".encode()).decode(), id=name)
                for encode in (base64.b64encode, base64.urlsafe_b64encode)
                for before in ("", "u", "u:", "u::")
                for name in [f"{encode.__name__} behind {len(before)}"]
            ),
        ],
    )
    def test_the_value_of_one_as_a_text_encodes_it(
        self, pushed: Pushed, monkeypatch: pytest.MonkeyPatch, written: str
    ) -> None:
        value = PHRASE.lower() if written == written.lower() else PHRASE
        monkeypatch.setenv("PILOT_DEV_TEST_PASSWORD", value)
        commit = pushed.commit({"page.txt": f"It is <{written}>.\n"})

        assert pushed.hits() == [
            f"{commit[:12]} page.txt:1: the value of PILOT_DEV_TEST_PASSWORD"
        ]

    @pytest.mark.parametrize(
        ("name", "value", "written"),
        [
            pytest.param("OTHER_TOKEN", "fifteen, a word", None, id="a short one"),
            pytest.param("OTHER_NAME", "sixteen of words", None, id="named no secret"),
            pytest.param("OTHER_TOKENS", "sixteen of words", None, id="another name"),
            pytest.param(
                "PILOT_DEV_TEST_USERNAME",
                "ada",
                base64.b64encode(b"\0ada").decode()[2:5],
                id="base64 that any text has",
            ),
        ],
    )
    def test_another_variables_is_none(
        self,
        pushed: Pushed,
        monkeypatch: pytest.MonkeyPatch,
        name: str,
        value: str,
        written: str | None,
    ) -> None:
        monkeypatch.setenv(name, value)
        pushed.commit({"page.txt": f"It is <{written or value}>.\n"})

        assert pushed.hits() == []


class TestAChangeOfTheScan:
    SCAN = "scripts/scan-credentials.py"
    CONTRACT = ".aiworkflowrc"
    CALL = f'before = ["{SCAN}"]\n'

    @pytest.fixture(autouse=True)
    def scanned(self, pushed: Pushed, monkeypatch: pytest.MonkeyPatch) -> None:
        """An origin that has both, read from a folder of the repository's."""
        pushed.commit({self.SCAN: "One\n", self.CONTRACT: f"[delivery]\n{self.CALL}"})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        (pushed.repo.root / "docs").mkdir()
        monkeypatch.chdir(pushed.repo.root / "docs")

    @pytest.mark.parametrize(
        ("path", "text"),
        [
            pytest.param(SCAN, "Two\n", id="the scan"),
            pytest.param(CONTRACT, "[delivery]\n", id="its call gone"),
            pytest.param(CONTRACT, f"{CALL}{CALL}", id="a call more"),
            pytest.param(CONTRACT, f"# {CALL}", id="its call changed"),
        ],
    )
    def test_is_a_hit(self, pushed: Pushed, path: str, text: str) -> None:
        commit = pushed.commit({path: text})

        assert pushed.hits() == [f"{commit[:12]} {path}: a change of this scan"]

    @pytest.mark.parametrize("by", [["rm"], ["mv", SCAN, "scan.py"]], ids=["rm", "mv"])
    def test_so_is_its_end(self, pushed: Pushed, by: list[str]) -> None:
        git(pushed.repo.root, *(by if len(by) > 1 else ["rm", self.SCAN]))
        commit = pushed.commit()

        assert pushed.hits() == [f"{commit[:12]} {self.SCAN}: a change of this scan"]

    def test_each_further_one_is_another(self, pushed: Pushed) -> None:
        assert len({pushed.id_of({self.SCAN: text}) for text in ("Two", "Three")}) == 2

    def test_another_line_of_the_contract_is_none(self, pushed: Pushed) -> None:
        pushed.commit({self.CONTRACT: f"[delivery]\n# A line.\n{self.CALL}"})

        assert pushed.hits() == []

    def test_one_that_a_merge_has_from_origin_is_none(self, pushed: Pushed) -> None:
        root = pushed.repo.root
        before = git(root, "rev-parse", "HEAD")
        pushed.commit({self.SCAN: "Two\n"})
        git(root, "push", "--quiet", "origin", "main")
        git(root, "reset", "--quiet", "--hard", before)
        pushed.commit({"page.txt": "Mine\n"})
        git(root, "merge", "--quiet", "--no-edit", "origin/main")

        assert pushed.hits() == []

    def test_a_file_so_named_in_another_repository_is_none(
        self, pushed: Pushed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        other = Repo(tmp_path, "AIWorkflow")
        other.commit({self.SCAN: "One\n", self.CONTRACT: self.CALL})
        monkeypatch.chdir(other.root)

        assert pushed.hits() == []


class TestTheIdOfAHit:
    def test_stands_in_another_commit_at_another_line(self, pushed: Pushed) -> None:
        before = pushed.id_of({"page.txt": GITHUB})

        assert pushed.id_of({"page.txt": f"One\n{GITHUB}", "a.txt": "A"}) == before

    @pytest.mark.parametrize(
        "files",
        [
            pytest.param({"page.txt": GITHUB + "a"}, id="another value there"),
            pytest.param({"other.txt": GITHUB}, id="the value in another file"),
        ],
    )
    def test_is_another_for(self, pushed: Pushed, files: dict[str, str]) -> None:
        before = pushed.id_of({"page.txt": GITHUB})

        assert pushed.id_of(files) != before

    def test_is_another_for_the_same_file_of_another_repository(
        self, pushed: Pushed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = pushed.id_of({"page.txt": GITHUB})
        other = Repo(tmp_path, "AIWorkflow")
        other.commit({"page.txt": GITHUB})
        monkeypatch.chdir(other.root)

        assert list(pushed.found()) != [before]

    @pytest.mark.parametrize("path", ["page.txt", "of-{}.txt"])
    def test_tells_nothing_of_a_value_of_the_environments(
        self, pushed: Pushed, monkeypatch: pytest.MonkeyPatch, path: str
    ) -> None:
        ids = []
        for value in ("ada", "ben"):
            monkeypatch.setenv("PILOT_DEV_TEST_USERNAME", value)
            of = path.format(value)
            commit = pushed.commit({of: f"password = '{GENERATED}{value}1'\n"})
            ids.append(set(pushed.found(f"{commit}~1..{commit}")))

        assert ids[0] == ids[1]
        assert len(ids[0]) == 2

    @pytest.mark.parametrize(
        ("one", "other", "same"),
        [
            pytest.param("{}\nOne\n{end}\nA", "{}\nOne\n{end}\nB", True, id="a key"),
            pytest.param("{}\nOne\n{end}", "{}\nTwo\n{end}", False, id="another"),
            pytest.param("{}\nOne", "{}\nTwo", False, id="another with no end"),
            pytest.param(
                "'{}\\nOne{end}' A", "'{}\\nOne{end}' B", True, id="on a line"
            ),
            pytest.param("{}\\nOne{end}", "{}\\nTwo{end}", False, id="another on one"),
        ],
    )
    def test_of_a_private_key_is_that_of_its_body(
        self, pushed: Pushed, one: str, other: str, same: bool
    ) -> None:
        start = KEY.format("")
        first, second = (
            pushed.id_of(
                {"key.pem": key.format(start, end=start.replace("BEGIN", "END"))}
            )
            for key in (one, other)
        )

        assert (first == second) == same

    def test_of_a_private_key_with_no_end_is_that_of_its_file_alone(
        self, pushed: Pushed
    ) -> None:
        key = f"{KEY.format('')}\nOne\n"
        first, second = (
            pushed.id_of({"key.pem": key, "later.txt": text}) for text in ("A", "B")
        )

        assert first == second

    def test_is_printed_once_with_the_first_place_and_how_many_more(
        self, pushed: Pushed
    ) -> None:
        commit = pushed.commit({"page.txt": f"{GITHUB}\n{GITHUB} {GITHUB}\n"})
        pushed.commit({"page.txt": f"One\nTwo\n{GITHUB}.\n"})

        assert pushed.hits() == [f"{commit[:12]} page.txt:1: a GitHub token and 2 more"]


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
        git(pushed.repo.root, "checkout", "--quiet", "--detach")
        pushed.commit({"four.txt": f"{GITHUB}\n"})
        if variable:
            monkeypatch.setenv("DEV_PUSH_RANGE", variable.format(**commits))

        _, printed = pushed.scan(*([argument.format(**commits)] if argument else []))

        assert re.findall(r"^HIT \S+ (\w+)\.txt:1:", printed, re.MULTILINE) == read
