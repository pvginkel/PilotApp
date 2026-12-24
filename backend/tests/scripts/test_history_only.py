"""The lines that a push publishes in its history alone (`scripts/history-only.py`),
over commits of a repository of the test's own: which are listed and which are not,
and how the script ends, as a process of its own."""

from pathlib import Path

import pytest

from tests.scripts.scanned import GITHUB
from tests.scripts.support import Repo, ends, git, load

EXCERPT = "Ada wrote that the lamp goes out at nine."


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    load("history-only", monkeypatch)
    monkeypatch.setenv("PILOT_DEV_TEST_USERNAME", "an-invented-editor")
    monkeypatch.setenv("PILOT_DEV_TEST_PASSWORD", "words of a pass phrase")
    repo = Repo(tmp_path, "PilotApp", {"page.txt": "One\nTwo\n"})
    monkeypatch.chdir(repo.root)
    return repo


def _listed(*spans: str) -> list[str]:
    """What the script lists, its count checked and left out."""
    ended = ends("history-only", *spans)
    assert ended.returncode == 0
    *lines, count = ended.stdout.splitlines()
    alone = f"in the history of {' '.join(spans)} alone"
    assert count == f"history-only: {len(lines)} lines {alone}"
    return lines


class TestWhatIsListed:
    def test_a_line_that_a_later_commit_takes_out(self, repo: Repo) -> None:
        commit = repo.commit({"page.txt": f"One\n{EXCERPT}\nTwo\n"})
        repo.commit({"page.txt": "One\nTwo\nThree\n"})

        assert _listed(f"{repo.first}..main") == [
            f"{commit[:12]} page.txt:2: {EXCERPT}"
        ]

    def test_a_line_that_a_later_commit_changes(self, repo: Repo) -> None:
        commit = repo.commit({"page.txt": f"{EXCERPT}\nTwo\n"})
        repo.commit({"page.txt": f"{EXCERPT} At nine.\nTwo\n"})

        assert _listed(f"{repo.first}..main") == [
            f"{commit[:12]} page.txt:1: {EXCERPT}"
        ]

    def test_a_file_that_a_later_commit_deletes(self, repo: Repo) -> None:
        commit = repo.commit({"notes/new.txt": f"{EXCERPT}\n"})
        git(repo.root, "rm", "--quiet", "notes/new.txt")
        repo.commit()

        assert _listed(f"{repo.first}..main") == [
            f"{commit[:12]} notes/new.txt:1: {EXCERPT}"
        ]

    def test_each_range_by_its_own_net_diff(self, repo: Repo) -> None:
        one = repo.commit({"new.txt": f"{EXCERPT}\n"})
        two = repo.commit({"new.txt": "One\n"})
        three = repo.commit({"new.txt": f"One\n{EXCERPT}\n"})

        assert _listed(f"{repo.first}..{two}", f"{two}..{three}") == [
            f"{one[:12]} new.txt:1: {EXCERPT}"
        ]

    def test_a_credential_without_what_it_is(self, repo: Repo) -> None:
        text = f"The token {GITHUB}."
        commit = repo.commit({"an-invented-editor.txt": f"{text}\n"})
        git(repo.root, "rm", "--quiet", "an-invented-editor.txt")
        repo.commit()

        assert _listed(f"{repo.first}..main") == [
            f"{commit[:12]} ***.txt:1: The token ***."
        ]


class TestWhatIsNot:
    def test_a_line_that_stays(self, repo: Repo) -> None:
        repo.commit({"page.txt": f"One\n{EXCERPT}\n"})
        repo.commit({"page.txt": f"A line above\nOne\n{EXCERPT}\n"})

        assert _listed(f"{repo.first}..main") == []

    def test_a_line_that_moves_to_another_file(self, repo: Repo) -> None:
        repo.commit({"page.txt": f"One\n{EXCERPT}\nTwo\n"})
        repo.commit({"page.txt": "One\nTwo\n", "other.txt": f"{EXCERPT}\n"})

        assert _listed(f"{repo.first}..main") == []

    def test_a_line_with_no_word(self, repo: Repo) -> None:
        repo.commit({"page.txt": "One\n\n    ) -> {\n___\nTwo\n"})
        repo.commit({"page.txt": "One\nTwo\nThree\n"})

        assert _listed(f"{repo.first}..main") == []

    def test_a_line_that_a_merge_brings_and_the_range_keeps(self, repo: Repo) -> None:
        git(repo.root, "checkout", "--quiet", "-b", "side")
        repo.commit({"other.txt": f"{EXCERPT}\n"})
        git(repo.root, "checkout", "--quiet", "main")
        repo.commit({"page.txt": "One\nTwo\nThree\n"})
        git(repo.root, "merge", "--quiet", "--no-edit", "side")

        assert _listed(f"{repo.first}..main") == []


@pytest.mark.parametrize("of", ["a sibling", "a folder within it"])
def test_it_reads_the_repository_it_is_run_in(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    read = Repo(tmp_path, "AIWorkflow") if of == "a sibling" else repo
    commit = read.commit({"notes/new.txt": f"{EXCERPT}\n"})
    monkeypatch.chdir(read.root / "notes")
    read.commit({"notes/new.txt": "One\n"})

    assert _listed(f"{read.first}..main") == [
        f"{commit[:12]} notes/new.txt:1: {EXCERPT}"
    ]


@pytest.mark.parametrize("span", ["main", "main..", "..main"])
def test_what_is_no_range_ends_it_with_2(repo: Repo, span: str) -> None:
    ended = ends("history-only", span)

    assert ended.returncode == 2
    assert ended.stdout == f"history-only: {span} is no range, <base>..<head>\n"


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--all"],
        ["gone..main"],
        ["main..gone"],
        ["main...main"],
        ["main..main", "gone..main"],
    ],
    ids=" ".join,
)
def test_what_cannot_be_read_ends_it_with_2(repo: Repo, arguments: list[str]) -> None:
    ended = ends("history-only", *arguments)

    assert ended.returncode == 2
    assert "lines in the history" not in ended.stdout


def test_it_ends_with_2_without_the_test_accounts_variables(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PILOT_DEV_TEST_USERNAME")

    assert ends("history-only", f"{repo.first}..main").returncode == 2
