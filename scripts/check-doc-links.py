#!/usr/bin/env python3
"""The check of the links in the docs: each leads to a file that is there, and to
a heading that the file has.

Usage:
    scripts/check-doc-links.py [<root>]

The root is that of the tree to check, by default the checkout the script stands
in. The check covers its `CLAUDE.md` and `README.md`, and every Markdown and HTML
file under `docs/` and under each app's `apps/*/docs/`. Where one of these four
has nothing to check, that is a failure too.

A link goes from the folder of the file it stands in, or from the root where it
begins with `/`, as on GitHub. Refused is one to a file or a folder that is not
there, one out of the repository, and one to a heading that its file does not
have. A heading's anchor is the one GitHub gives it, and an `id` or a `name` in
HTML counts as one. An address on the web is neither fetched nor counted.

Links are Markdown's inline ones, its images and its definitions (`[label]:
target`), and each `href` and `src` of HTML, in a Markdown file as well. What
stands in a fenced block, a code span or an HTML comment is no link. A block that
is code by its indentation alone is read as text, and so is one of raw HTML.

Exit status:
    0  every link leads somewhere, and one line says how many there are
    1  some do not: each is on a line of its own, `<path>:<line>: <the link>: <why>`,
       with the line the link begins on
"""

import html
import posixpath
import re
import sys
from collections.abc import Iterator
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from unicodedata import category
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent

FOLDERS = ("docs/**/*", "apps/*/docs/**/*")
AT_THE_ROOT = ("CLAUDE.md", "README.md")
PAGES = (".md", ".html")

WEB = re.compile(r"[a-z][a-z0-9+.-]*:|//", re.IGNORECASE)

ITEM = r"(?:[-*+]|\d+[.)])[ \t]+"
BLOCK = rf"[ \t]*(?:$|{ITEM}|\#{{1,6}}[ \t]|`{{3}}|~{{3}})"
"""How a line begins that does not carry on the paragraph before it."""

UNDERLINE = r"[ ]{0,3}(?:=+|-+)[ \t]*$"
TEXT = rf"(?!{BLOCK}|{UNDERLINE}).+"
"""A line of a paragraph."""

ESCAPED = r"\\([!-/:-@\[-`{-~])"

QUOTE = re.compile(r"^[ \t]*>(?:[ \t]*>)*", re.MULTILINE)

HIDDEN = re.compile(
    rf"""
    (?P<block>
        ^[ \t]*(?:{ITEM})*(?P<fence>(?P<mark>[`~])(?P=mark){{2,}}+)
        (?:(?<=~).*|[^`\n]*)\n
        (?:[\s\S]*?^[ \t]*(?P=fence)(?P=mark)*[ \t]*$|[\s\S]*)
      | <!--[\s\S]*?-->
    )
    | {ESCAPED}
    | <[a-zA-Z][\w+.-]+:[^\s<>]*>
    | (?P<ticks>`++)(?:(?!\n{BLOCK})[\s\S])+?(?<!`)(?P=ticks)(?!`)
    | `+
    """,
    re.MULTILINE | re.VERBOSE,
)
"""What holds no link and no markup: a fenced block, to the text's end where none
closes it, a comment, an escaped character, an address in angle brackets, a code
span and a backtick alone."""

GAP = r"[ \t]*\n?[ \t]*"
TARGET = rf"""
    (?P<target><[^<>\n]*>|(?!<)(?:[^\s()]|\([^\s()]*\))*)
    (?:(?=\s){GAP}(?:"[^"]*"|'[^']*'|\([^()]*\)))?
"""
"""A link's target, and its title if it has one."""

INLINE = re.compile(
    rf"\n(?={BLOCK}) | !?\[ | \](?:\({GAP}{TARGET}{GAP}\))?",
    re.MULTILINE | re.VERBOSE,
)
DEFINITION = re.compile(
    rf"^[ \t]*(?P<link>\[(?!\^)[^\[\]]+\]:{GAP}(?=\S){TARGET})[ \t]*$",
    re.MULTILINE | re.VERBOSE,
)

HEADING = re.compile(
    rf"""
    ^[ \t]*(?:{ITEM})*\#{{1,6}}[ \t]+(?P<line>.*?)(?:[ \t]+\#+)?[ \t]*$
    | ^[ \t]*{ITEM}.*(?:\n{TEXT})*  # an item, which `---` ends and does not underline
    | ^(?P<paragraph>{TEXT}(?:\n{TEXT})*)\n{UNDERLINE}
    """,
    re.MULTILINE | re.VERBOSE,
)

MARKUP = re.compile(
    r"""(
    ^[ \t]+ | [ \t]+$  # the ends of its lines
    | !\[[^\[\]]*\]\((?:[^()]|\([^()]*\))*\)  # an image
    | (?<=\])(?:\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\])  # what follows a link's text
    | </?[a-zA-Z][a-zA-Z0-9-]*(?:[\s/][^<>]*)?>  # a tag
    )""",
    re.MULTILINE | re.VERBOSE,
)
EMPHASIS = re.compile(r"(?<!\w)(_+)(?=\S).*?(?<=\S)(\1)(?!\w)")
"""The groups of these two are what a heading's text does not show. The rest of
its markup is punctuation, which no anchor has."""

SPAN = re.compile(r"(`++)( ?)(.+?)\2(?<!`)\1(?!`)")
"""A code span: it does not show the space at both its ends."""


class Link(NamedTuple):
    line: int
    written: str
    target: str


class Page(NamedTuple):
    links: list[Link]
    anchors: set[str]


class Tags(HTMLParser):
    """The links and the anchors of a text's HTML."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.links: list[Link] = []
        self.anchors: set[str] = set()
        self.feed(text)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("href", "src"):
                written = _on_one_line(self.get_starttag_text() or "")
                target = (value or "").strip()
                self.links.append(Link(self.getpos()[0], written, target))
            elif name in ("id", "name") and value:
                self.anchors.add(value)


class TagsOfMarkdown(Tags):
    """Those of Markdown, where a `<title>` or a `<script>` in the prose does not
    make text of the tags after it."""

    def set_cdata_mode(self, *_: object, **__: object) -> None: ...


def _on_one_line(text: str) -> str:
    return " ".join(text.split())


def _hide(found: re.Match[str]) -> str:
    """Blanks for a block, which parts the text around it, and letters for what
    stands in a line. Each character and each line keeps its place."""
    return re.sub(".", " " if found["block"] else "x", found[0])


def _links(text: str, masked: str) -> Iterator[Link]:
    """Markdown's own links: found in the masked text, and read from the text."""

    def link(start: int, found: re.Match[str]) -> Link:
        target = text[slice(*found.span("target"))]
        if target.startswith("<"):
            target = target[1:-1]
        return Link(
            text.count("\n", 0, start) + 1,
            _on_one_line(text[start : found.end()]),
            html.unescape(re.sub(ESCAPED, r"\1", target)),
        )

    for found in DEFINITION.finditer(masked):
        yield link(found.start("link"), found)
    opened: list[int] = []
    for found in INLINE.finditer(masked):
        if found[0] == "\n":
            opened.clear()
        elif found[0].endswith("["):
            opened.append(found.start())
        elif opened:
            start = opened.pop()
            if found["target"] is not None:
                yield link(start, found)


def _anchor(heading: str, masked: str) -> str:
    """The anchor GitHub gives a heading that is the first of its text."""
    unshown = {
        at
        for pattern in (MARKUP, EMPHASIS)
        for found in pattern.finditer(masked)
        for group in range(1, pattern.groups + 1)
        for at in range(*found.span(group))
    }
    shown = "".join(each for at, each in enumerate(heading) if at not in unshown)
    return "".join(
        "-" if each == " " else each
        for each in html.unescape(SPAN.sub(r"\3", shown)).lower()
        if each in " -_" or category(each)[0] in "LM" or category(each) == "Nd"
    )


def _heading_anchors(text: str, masked: str) -> set[str]:
    anchors: set[str] = set()
    for found in HEADING.finditer(masked):
        if found.lastgroup is None:
            continue
        heading = slice(*found.span(found.lastgroup))
        first = anchor = _anchor(text[heading], masked[heading])
        times = 0
        while anchor in anchors:
            times += 1
            anchor = f"{first}-{times}"
        anchors.add(anchor)
    return anchors


@cache
def _read(path: Path) -> Page:
    text = path.read_text()
    if path.suffix == ".html":
        tags = Tags(text)
        return Page(tags.links, tags.anchors)
    text = QUOTE.sub(lambda found: " " * len(found[0]), text)
    masked = HIDDEN.sub(_hide, text)
    tags = TagsOfMarkdown(masked)
    links = sorted([*_links(text, masked), *tags.links], key=lambda link: link.line)
    return Page(links, tags.anchors | _heading_anchors(text, masked))


def _leads_to(file: str, path: str) -> str:
    """The file that a link names, by its path from the root: one outside it
    begins with `..`."""
    if not path:
        return file
    if path.startswith("/"):
        return posixpath.normpath(path.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(file), path))


def _why_refused(root: Path, file: str, target: str) -> str | None:
    address, _, fragment = target.partition("#")
    named = _leads_to(file, unquote(address.partition("?")[0]))
    path = root / named
    if not target:
        return "it names no file"
    if named.split("/")[0] == "..":
        return (
            "it leaves the repository, and only this environment has a file there. "
            "Name the file in a code span instead"
        )
    if not path.exists():
        return f"there is no {named}"
    if not fragment:
        return None
    if path.suffix not in PAGES or not path.is_file():
        return f"{named} is no Markdown or HTML file, the only ones with headings"
    if unquote(fragment) not in _read(path).anchors:
        return f"{named} has no heading with that anchor"
    return None


def _pages(root: Path, place: str) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.glob(place)
        if path.suffix in PAGES and path.is_file()
    )


def _check(root: Path, places: tuple[str, ...]) -> tuple[int, int, list[str]]:
    """How many links and files the places have, and their faults."""
    faults = []
    files = []
    for place in places:
        found = _pages(root, place)
        files += found
        if not found:
            faults.append(
                f"{place.removesuffix('**/*')}: there is no Markdown or HTML file to "
                "check. Where the docs moved, change the places in this script."
            )
    links = 0
    for file in files:
        for link in _read(root / file).links:
            if WEB.match(link.target):
                continue
            links += 1
            why = _why_refused(root, file, link.target)
            if why is not None:
                faults.append(f"{file}:{link.line}: {link.written}: {why}.")
    return links, len(files), faults


def main(root: Path = ROOT) -> int:
    links, files, faults = _check(root, FOLDERS)
    links_at_the_root, _, faults_at_the_root = _check(root, AT_THE_ROOT)
    if faults or faults_at_the_root:
        print("\n".join(faults + faults_at_the_root))
        return 1
    print(
        f"Every link leads somewhere: {links} in the {files} files under docs/ and "
        f"apps/*/docs/, and {links_at_the_root} in {' and '.join(AT_THE_ROOT)}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(*map(Path, sys.argv[1:2])))
