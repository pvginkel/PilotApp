"""The check of the links in the docs (`scripts/check-doc-links.py`), a process of
its own on an invented tree: a harbour with a page of docs at the root and one of
its gauges' app. Which files it covers, what it refuses and how it says so, what
is a link in Markdown and in HTML and what is none, and the anchor of a heading. And
the components of the repository whose lint runs it."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.tests.support import ROOT, ends

HARBOUR = {
    "CLAUDE.md": "# The harbour\n\nStart at [its page](docs/harbour.md).\n",
    "README.md": "See [the docs](docs/), [the tide](apps/gauges/docs/tide.md) too.\n",
    "docs/harbour.md": "# The harbour\n\n## Low water\n\nSee [above](#the-harbour).\n",
    "apps/gauges/docs/tide.md": (
        "# The tide\n\nIt [turns](../../../docs/harbour.md#low-water) twice.\n"
    ),
}

GREEN = (
    "Every link leads somewhere: {} in the {} files under docs/ and apps/*/docs/, "
    "and {} in CLAUDE.md and README.md."
)

PAGE = "docs/page.md"

CHECK = "scripts/check-doc-links.py"


class Tree:
    """The harbour's tree, with the files a test adds to it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.write(HARBOUR)

    def write(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)

    def passes(self, files: dict[str, str]) -> str:
        """The line of a check that ends green with the files."""
        self.write(files)
        ended = ends("check-doc-links", str(self.root))
        assert (ended.returncode, ended.stderr) == (0, ""), ended.stdout
        [line] = ended.stdout.splitlines()
        return line

    def refused(self, files: dict[str, str]) -> list[str]:
        """The lines of a check that ends red with the files."""
        self.write(files)
        ended = ends("check-doc-links", str(self.root))
        assert (ended.returncode, ended.stderr) == (1, ""), ended.stdout
        return ended.stdout.splitlines()


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return Tree(tmp_path / "harbour")


class TestAGoodTree:
    def test_it_passes_with_the_docs_links_apart_from_those_at_the_root(
        self, tree: Tree
    ) -> None:
        assert tree.passes({}) == GREEN.format(2, 2, 3)

    def test_without_an_argument_it_is_the_checkout_the_script_stands_in(
        self, tree: Tree
    ) -> None:
        script = tree.root / "scripts" / "check-doc-links.py"
        script.parent.mkdir()
        shutil.copy(ROOT / "scripts" / "check-doc-links.py", script)

        ended = subprocess.run(
            [str(script)], capture_output=True, check=False, text=True
        )

        assert ended.stdout == GREEN.format(2, 2, 3) + "\n"

    @pytest.mark.parametrize(
        "target",
        [
            pytest.param("harbour.md", id="a file beside it"),
            pytest.param("../apps/gauges/docs/tide.md", id="a file elsewhere"),
            pytest.param("/apps/gauges/docs/tide.md#the-tide", id="from the root"),
            pytest.param("deep", id="a folder"),
            pytest.param("deep/", id="a folder with its slash"),
            pytest.param("deep/low%20water.md", id="a name with a space"),
            pytest.param("deep/plan.html#berth-2", id="an id of an HTML file"),
            pytest.param("harbour.md?plain=1#low-water", id="a query"),
            pytest.param("../Makefile", id="a file that is no page"),
            pytest.param("../apps/gauges/README.md#a-gauge", id="no page of the docs"),
        ],
    )
    def test_a_link_to_what_is_there_passes(self, tree: Tree, target: str) -> None:
        files = {
            PAGE: f"[It]({target})\n",
            "docs/deep/low water.md": "Low.\n",
            "docs/deep/plan.html": '<h2 id="berth-2">Berth 2</h2>\n',
            "Makefile": "all:\n",
            "apps/gauges/README.md": "# A gauge\n\n[Not checked](gone.md)\n",
        }

        assert tree.passes(files) == GREEN.format(3, 5, 3)


class TestALinkThatLeadsNowhere:
    @pytest.mark.parametrize(
        ("file", "folder"),
        [
            ("CLAUDE.md", ""),
            ("README.md", ""),
            ("docs/harbour.md", "docs/"),
            ("docs/deep/deeper/quay.md", "docs/deep/deeper/"),
            ("apps/gauges/docs/tide.md", "apps/gauges/docs/"),
            pytest.param(
                "apps/cranes/docs/hoist.md", "apps/cranes/docs/", id="another app's"
            ),
        ],
    )
    def test_it_is_refused_in_each_of_the_places(
        self, tree: Tree, file: str, folder: str
    ) -> None:
        page = (
            "# The harbour\n\n## Low water\n\nSee [a page](gone.md),\n"
            "[a part](#gone) and [another's](/docs/harbour.md#gone).\n"
        )

        assert tree.refused({file: page}) == [
            f"{file}:5: [a page](gone.md): there is no {folder}gone.md.",
            f"{file}:6: [a part](#gone): {file} has no heading with that anchor.",
            f"{file}:6: [another's](/docs/harbour.md#gone): docs/harbour.md has no"
            " heading with that anchor.",
        ]

    def test_each_one_of_a_run_is_reported(self, tree: Tree) -> None:
        lost = "[One](gone.md)\n\n[Two](gone.md)\n"
        files = ("docs/a.md", "docs/b.md", "apps/gauges/docs/c.md", "README.md")

        lines = tree.refused(dict.fromkeys(files, lost))

        assert [line.split(": ")[:2] for line in lines] == [
            [f"{file}:{number}", link]
            for file in files
            for number, link in ((1, "[One](gone.md)"), (3, "[Two](gone.md)"))
        ]

    @pytest.mark.parametrize(
        ("target", "why"),
        [
            pytest.param(
                "../../quay/page.md",
                "it leaves the repository, and only this environment has a file there."
                " Name the file in a code span instead",
                id="out of the repository",
            ),
            pytest.param(
                "../../harbour/docs/harbour.md",
                "it leaves the repository, and only this environment has a file there."
                " Name the file in a code span instead",
                id="out of the repository and back in by the checkout's name",
            ),
            pytest.param(
                "../docs#low-water",
                "docs is no Markdown or HTML file, the only ones with headings",
                id="a heading of a folder",
            ),
            pytest.param(
                "berths.yaml#low-water",
                "docs/berths.yaml is no Markdown or HTML file, the only ones with"
                " headings",
                id="a heading of a file without any",
            ),
            pytest.param("", "it names no file", id="nothing"),
        ],
    )
    def test_what_else_is_refused(self, tree: Tree, target: str, why: str) -> None:
        tree.write({"../quay/page.md": "A page.\n", "docs/berths.yaml": "berths: 2\n"})

        assert tree.refused({PAGE: f"[It]({target})\n"}) == [
            f"{PAGE}:1: [It]({target}): {why}."
        ]


class TestWhatIsALink:
    @pytest.mark.parametrize(
        ("text", "written"),
        [
            ("[it](gone.md)", "[it](gone.md)"),
            ("![it](gone.md)", "![it](gone.md)"),
            ("[![it](harbour.md)](gone.md)", "[![it](harbour.md)](gone.md)"),
            ("[![it](gone.md)](harbour.md)", "![it](gone.md)"),
            ("[a [b] `[c`](gone.md)", "[a [b] `[c`](gone.md)"),
            ("a [ and [it](gone.md)", "[it](gone.md)"),
            ('[it](gone.md "A title")', '[it](gone.md "A title")'),
            ("[it](<gone.md> 'A title')", "[it](<gone.md> 'A title')"),
            ("[the tide\nturns](gone.md)", "[the tide turns](gone.md)"),
            ("[the `low\nwater`](gone.md)", "[the `low water`](gone.md)"),
            ("[the\n`tide`\nturns](gone.md)", "[the `tide` turns](gone.md)"),
            ("[it](\ngone.md\n'A title')", "[it]( gone.md 'A title')"),
            ("> [the tide\n> turns](gone.md)", "[the tide turns](gone.md)"),
            ("| a | [it](gone.md) |", "[it](gone.md)"),
            ("## A [heading](gone.md)", "[heading](gone.md)"),
            ("[it]: gone.md", "[it]: gone.md"),
            ("[it]: <gone.md>\n  'A title'", "[it]: <gone.md> 'A title'"),
            ('<a\nhref="gone.md">it</a>', '<a href="gone.md">'),
            ("<img src='gone.md'/>", "<img src='gone.md'/>"),
            ('A <title> and <a href="gone.md">', '<a href="gone.md">'),
        ],
    )
    def test_each_form_is_refused_by_the_line_it_begins_on(
        self, tree: Tree, text: str, written: str
    ) -> None:
        assert tree.refused({PAGE: f"# A page\n\n{text}\n"}) == [
            f"{PAGE}:3: {written}: there is no docs/gone.md."
        ]

    @pytest.mark.parametrize(
        ("target", "name"),
        [("gone_(1).md", "gone_(1).md"), (r"gone\_1.md", "gone_1.md")],
    )
    def test_a_target_with_brackets_or_an_escape_is_read_whole(
        self, tree: Tree, target: str, name: str
    ) -> None:
        assert tree.refused({PAGE: f"[It]({target})\n"}) == [
            f"{PAGE}:1: [It]({target}): there is no docs/{name}."
        ]

    def test_in_an_html_file_it_is_each_href_and_src(self, tree: Tree) -> None:
        page = (
            '<h1 id="top">It</h1> <!-- <a href="gone.md"> -->\n'
            "<script>'<a href=\"gone.md\">'</script> [no](gone.md)\n"
            '<a href="#top"><img src="gone.png"></a> <a name="end" href="#gone">\n'
        )

        assert tree.refused({"docs/plan.html": page}) == [
            'docs/plan.html:3: <img src="gone.png">: there is no docs/gone.png.',
            'docs/plan.html:3: <a name="end" href="#gone">: docs/plan.html has no'
            " heading with that anchor.",
        ]


class TestWhatIsNoLink:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("```\n[it](gone.md)\n```", id="a fenced block"),
            pytest.param("~~~ text `a`\n[it](gone.md)\n~~~", id="one of tildes"),
            pytest.param("- a\n\n  ```sh\n  [it](gone.md)\n  ```", id="one in a list"),
            pytest.param("- ```\n  [it](gone.md)\n  ```", id="one that begins an item"),
            pytest.param("> ```\n> [it](gone.md)\n> ```", id="one in a quote"),
            pytest.param("````\n```\n[it](gone.md)\n````", id="a longer fence"),
            pytest.param("```\n~~~\n[it](gone.md)\n`````", id="a longer end"),
            pytest.param("A `[it](gone.md)`.", id="a code span"),
            pytest.param("A `` ` [it](gone.md) ``.", id="one of two backticks"),
            pytest.param("A `[it]\n(gone.md) [a](gone.md)`.", id="one over two lines"),
            pytest.param("<!-- [it](gone.md)\n\n[it](gone.md) -->", id="a comment"),
            pytest.param('<!-- <a href="gone.md"> -->', id="a tag in a comment"),
            pytest.param('A `<a href="gone.md">`.', id="a tag in a code span"),
            pytest.param(r"\[it](gone.md)", id="an escaped bracket"),
            pytest.param("[it] (gone.md)", id="a space between"),
            pytest.param("A [bracket\n\nend](gone.md)", id="two paragraphs"),
            pytest.param("[^1]: gone.md", id="a footnote"),
            pytest.param(
                "<https://a.example/src/x>", id="an address in angle brackets"
            ),
        ],
    )
    def test_it_is_passed_over_and_the_link_after_it_is_not(
        self, tree: Tree, text: str
    ) -> None:
        line = text.count("\n") + 3

        assert tree.refused({PAGE: f"{text}\n\n[seen](lost.md)\n"}) == [
            f"{PAGE}:{line}: [seen](lost.md): there is no docs/lost.md."
        ]

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("A ` alone.\n\n[it](gone.md) and `", id="two paragraphs"),
            pytest.param("- a ` alone\n- [it](gone.md) and `", id="two items"),
            pytest.param(r"A \` [it](gone.md) and `", id="an escaped backtick"),
            pytest.param("A `` b ` [it](gone.md) and ``` c", id="other lengths"),
        ],
    )
    def test_backticks_that_are_no_pair_hide_nothing(
        self, tree: Tree, text: str
    ) -> None:
        [line] = tree.refused({PAGE: f"{text}\n"})

        assert "[it](gone.md)" in line

    @pytest.mark.parametrize(
        "address",
        [
            "https://harbour.example/tide#gone",
            "mailto:ada@harbour.example",
            "data:image/png;base64,AAAA",
            "//harbour.example/tide",
        ],
    )
    def test_an_address_on_the_web_is_neither_followed_nor_counted(
        self, tree: Tree, address: str
    ) -> None:
        page = f'[It]({address})\n\n[it]: {address}\n\n<img src="{address}">\n'

        assert tree.passes({PAGE: page}) == GREEN.format(2, 3, 3)


class TestAHeadingsAnchor:
    @pytest.mark.parametrize(
        ("heading", "anchor"),
        [
            ("## Low Water", "low-water"),
            ("## Low water ##", "low-water"),
            ("## What's new, and why?", "whats-new-and-why"),
            ("## Tides & winds - a log", "tides--winds---a-log"),
            ("## Tides &amp; winds", "tides--winds"),
            ("## §4.2: the berths", "42-the-berths"),
            ("## `set_tide(low, high)` and `low`", "set_tidelow-high-and-low"),
            ("## The `` `low` `` mark", "the-low-mark"),
            ("## The `_low_` mark", "the-_low_-mark"),
            ("## A **low** and _very low_ snake_case", "a-low-and-very-low-snake_case"),
            ("## The [low `water`](tide.md) mark", "the-low-water-mark"),
            ("## The <em>low</em> <water> mark <!-- a note -->", "the-low--mark"),
            ("## Ebbe à Üsküdar", "ebbe-à-üsküdar"),
            ("## Ebbe à Üsküdar", "ebbe-%C3%A0-%C3%BCsk%C3%BCdar"),
            ("- a list\n\n  ### Low water", "low-water"),
            ("> ## Low water", "low-water"),
            ("Low water\n=========", "low-water"),
            ("A line.\n\nLow water\n---", "low-water"),
            ('A line.\n\n<a id="Low"></a>', "Low"),
            ('<a name="low"></a> A line.', "low"),
        ],
    )
    def test_it_is_githubs(self, tree: Tree, heading: str, anchor: str) -> None:
        files = {
            PAGE: f"{heading}\n\nText.\n",
            "docs/tide.md": f"[It](page.md#{anchor})",
        }

        assert tree.passes(files)

    @pytest.mark.parametrize(
        ("text", "anchor"),
        [
            pytest.param("## Low water", "Low-Water", id="its case"),
            pytest.param("## Tides & winds", "tides-winds", id="one hyphen for two"),
            pytest.param(
                "```sh\n# Low water\n```", "low-water", id="a comment of code"
            ),
            pytest.param("Low water\n\n---", "low-water", id="a rule"),
            pytest.param("- Low\n  water\n---", "water", id="a rule after a list"),
            pytest.param("#Low water", "low-water", id="no space"),
            pytest.param('`<a id="low">`', "low", id="an id in a code span"),
        ],
    )
    def test_nothing_else_is_an_anchor(
        self, tree: Tree, text: str, anchor: str
    ) -> None:
        assert tree.refused({PAGE: f"{text}\n\n[It](#{anchor})\n"}) == [
            f"{PAGE}:{text.count(chr(10)) + 3}: [It](#{anchor}): {PAGE} has no heading"
            " with that anchor."
        ]

    def test_a_repeated_one_has_a_number(self, tree: Tree) -> None:
        page = "# Tide\n\n## Tide\n\n### `Tide`\n\n## Wind\n\n"
        links = "".join(
            f"[It](#{to})\n" for to in ("tide", "tide-1", "tide-2", "tide-3")
        )

        assert tree.refused({PAGE: page + links}) == [
            f"{PAGE}:12: [It](#tide-3): {PAGE} has no heading with that anchor."
        ]


class TestNothingToCheck:
    @pytest.mark.parametrize(
        ("gone", "place"),
        [
            ("CLAUDE.md", "CLAUDE.md"),
            ("README.md", "README.md"),
            ("docs/harbour.md", "docs/"),
            ("docs", "docs/"),
            ("apps/gauges/docs/tide.md", "apps/*/docs/"),
            ("apps", "apps/*/docs/"),
        ],
    )
    def test_a_place_with_no_file_is_refused(
        self, tree: Tree, gone: str, place: str
    ) -> None:
        tree.write(dict.fromkeys(HARBOUR, "No link.\n"))
        path = tree.root / gone
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()

        assert tree.refused({}) == [
            f"{place}: there is no Markdown or HTML file to check. Where the docs"
            " moved, change the places in this script."
        ]

    def test_an_empty_tree_is_refused_for_each_place(self, tmp_path: Path) -> None:
        ended = ends("check-doc-links", str(tmp_path))

        assert ended.returncode == 1
        assert [line.partition(":")[0] for line in ended.stdout.splitlines()] == [
            "docs/",
            "apps/*/docs/",
            "CLAUDE.md",
            "README.md",
        ]


def test_the_lint_of_the_root_and_of_every_docs_folder_runs_the_check() -> None:
    settings = yaml.safe_load((ROOT / ".kubecoder" / "project.yaml").read_text())
    runs = {
        name: [each for each in made.get("lint", []) if CHECK in each]
        for name, made in settings["projects"].items()
    }

    # On the whole repository in each. The root's is for the two pages at the root.
    assert runs.pop("root") == [f"cexec modern-app uv run python {CHECK}"]
    for name, checks in runs.items():
        up = "/".join([".."] * len(Path(settings["projects"][name]["cwd"]).parts))
        command = f"cexec modern-app uv run --project {up} python {up}/{CHECK}"
        assert checks == ([command] if name.startswith("docs:") else []), name
