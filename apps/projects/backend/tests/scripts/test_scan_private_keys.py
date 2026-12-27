"""The private keys that the scan of a push finds (`scripts/scan-credentials.py`): a
key is its lines, any of which a commit can change alone, so it is looked for in the
whole of each file changed.

The scan reads this file too, before every push, so each key here is invented and
put together when the test runs."""

import base64
import re
from pathlib import Path

import pytest

from tests.scripts.scanned import KEY, MIXED, Pushed, key, merge, pushed_to
from tests.scripts.support import git


@pytest.fixture
def pushed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Pushed:
    return pushed_to(tmp_path, monkeypatch, capsys)


WRAPPED = [
    base64.b64encode(key(MIXED * 30, line * 60).encode()).decode() for line in "ab"
]
"""Two keys in base64 whose first 80 characters are the same."""


class TestAPrivateKeyInTheFile:
    """A key that a file has on origin, and what a push makes of the file. The lines
    a commit adds do not hold the header where only the body changes."""

    def _next(self, pushed: Pushed, before: str, after: str) -> list[str]:
        """The hits once a file of origin's has another text."""
        pushed.commit({"key.txt": before})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        pushed.commit({"key.txt": after})
        return [hit.partition(" ")[2] for hit in pushed.hits()]

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            pytest.param(key("One"), key("Two"), id="another"),
            pytest.param(key("One", "Two"), key("One", "2"), id="a line"),
            pytest.param(key("One"), key("One", "Two"), id="a line more"),
            pytest.param(
                key("One: 4, A", "", "One"), key("One: 4, A", "", "Two"), id="locked"
            ),
            pytest.param(
                key("One", end=False), key("Two", end=False), id="with no end"
            ),
            pytest.param(
                key("One", "Two", end=False),
                key("One", "2", end=False),
                id="with no end, a line",
            ),
            pytest.param(
                key("One-+/1=", end=False),
                key("One-+/2=", end=False),
                id="with no end, of base64's signs",
            ),
            *(
                pytest.param(
                    key("One", end=False).replace("\n", newline),
                    key("Two", end=False).replace("\n", newline),
                    id=f"with no end, in lines of {newline!r}",
                )
                for newline in ("\r\n", "\\n", "\n> ", "',\n'")
            ),
            pytest.param(
                key("One", end=False) + key("One"),
                key("Two", end=False) + key("One"),
                id="with no end before another",
            ),
            pytest.param(
                key("One").replace("\n", "\n  "),
                key("Two").replace("\n", "\n  "),
                id="indented",
            ),
        ],
    )
    def test_is_a_hit_where_another_takes_its_place(
        self, pushed: Pushed, before: str, after: str
    ) -> None:
        above = "One\nTwo\nThree\n"

        hits = self._next(pushed, above + before, above + after)

        assert hits == ["key.txt:4: a private key"]

    def test_is_a_hit_so_in_base64_over_lines(self, pushed: Pushed) -> None:
        before, after = ("\n  ".join(re.findall(".{1,80}", key)) for key in WRAPPED)

        hits = self._next(pushed, f"key: |\n  {before}\n", f"key: |\n  {after}\n")

        assert hits == ["key.txt:2: a private key in base64"]

    def test_is_a_hit_so_in_utf_16(self, pushed: Pushed) -> None:
        before, after = (
            "".join(f"{char}\0" for char in key(body)) for body in ("One", "Two")
        )

        assert self._next(pushed, before, after) == ["key.txt:1: a private key"]

    def test_is_a_hit_so_in_a_file_that_moves(self, pushed: Pushed) -> None:
        text = "".join(f"Line {number}\n" for number in range(20))
        pushed.commit({"key.txt": key("One") + text})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        git(pushed.repo.root, "mv", "key.txt", "moved.txt")
        commit = pushed.commit({"moved.txt": key("Two") + text})

        assert pushed.hits() == [f"{commit[:12]} moved.txt:1: a private key"]

    @pytest.mark.parametrize(
        "after",
        [
            pytest.param(f"One\n{key('One')}Two\n", id="lines around it"),
            pytest.param("One\n", id="none"),
        ],
    )
    @pytest.mark.parametrize("end", [True, False], ids=["", "with no end"])
    def test_is_none_where_it_stands(
        self, pushed: Pushed, after: str, end: bool
    ) -> None:
        before = f"{key('One', end=end)}\n"
        if not end:
            after = after.replace(key("One"), before)

        assert self._next(pushed, before, after) == []

    def test_is_none_where_the_one_behind_it_is_another(self, pushed: Pushed) -> None:
        first = key("One", end=False)

        hits = self._next(pushed, first + key("One"), first + key("Two"))

        assert hits == ["key.txt:3: a private key"]

    def test_is_none_where_the_next_one_in_base64_is_gone(self, pushed: Pushed) -> None:
        one, two = (f"- {key}\n" for key in WRAPPED)

        assert self._next(pushed, one + two, one) == []

    def test_is_none_where_a_page_only_speaks_of_one(self, pushed: Pushed) -> None:
        page = KEY.format("") + " is its first line.\n{}\nThe page's end.\n"

        assert self._next(pushed, page.format("Ada's."), page.format("Its own.")) == []

    def test_is_none_where_its_file_moves(self, pushed: Pushed) -> None:
        pushed.commit({"key.txt": key("One")})
        git(pushed.repo.root, "push", "--quiet", "origin", "main")
        git(pushed.repo.root, "mv", "key.txt", "moved.txt")
        pushed.commit()

        assert pushed.hits() == []

    def test_is_none_where_a_merge_has_it_from_origin(self, pushed: Pushed) -> None:
        merge(pushed, theirs=key("One"), own="Both")

        assert pushed.hits() == []

    def test_each_of_two_on_a_line_is_one(self, pushed: Pushed) -> None:
        keys = [key(body).replace("\n", "\\n") for body in ("One", "Two")]
        commit = pushed.commit({"key.txt": "".join(keys)})

        assert pushed.hits() == [f"{commit[:12]} key.txt:1: a private key"] * 2

    def test_in_a_message_is_a_hit(self, pushed: Pushed) -> None:
        commit = pushed.commit(message=f"A change\n\n{key('One')}")

        assert pushed.hits() == [f"{commit[:12]} line 3 of its message: a private key"]

    def test_in_a_program_or_a_link_is_a_hit(self, pushed: Pushed) -> None:
        program, link = pushed.repo.root / "run.sh", pushed.repo.root / "link"
        program.write_text(key("One"))
        program.chmod(0o755)
        link.symlink_to(key("One"))
        commit = pushed.commit()

        assert pushed.hits() == [
            f"{commit[:12]} link:1: a private key",
            f"{commit[:12]} run.sh:1: a private key",
        ]

    def test_a_submodule_has_none(self, pushed: Pushed) -> None:
        root = pushed.repo.root
        gitlink = f"160000,{pushed.repo.first},sub"
        git(root, "update-index", "--add", "--cacheinfo", gitlink)
        git(root, "commit", "--quiet", "-m", "A submodule")

        assert pushed.hits() == []
