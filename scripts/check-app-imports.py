#!/usr/bin/env python3
"""The check of what each app takes from outside its own folder: libraries alone,
those of the top-level `libs/` and of the `libs/` of the apps it depends on, each by
its name and only where the project that takes it names it in its own files.

Usage, from anywhere in the repository to be checked:
    scripts/check-app-imports.py [<folder>]

It checks the code in the folder, by default the current one. The lint of each
component of an app's in `.kubecoder/project.yaml` runs it on the component's own,
and the root's on the whole repository, where it reads no docs folder.

`apps/dependencies.toml` says which apps each one depends on, and which folder of an
app's takes a library of another beside that, an exception. What an app and a
library is, and what a project names, `scripts/app_libraries.py` reads. A library is
held to its own folder as an app is, one in an app's `libs/` too, and a top-level one
takes from no app.

Refused is:
    - an import by a path that leaves the folder, wherever it leads: Python's
      relative ones, TypeScript's of every kind, a worker's `new URL()`, a
      stylesheet's and a page's
    - an import by its name of code of the repository's that no dependency of the
      project leads to
    - an import of a library that the app has by an exception, from anywhere but the
      folder that has it
    - a dependency by a path on what the app may not take
    - a path that leaves the folder in a project's settings, where an alias or a
      search path is set: `pyproject.toml`, `package.json` but for its scripts,
      `tsconfig.json` and its like, an `.ini`, a `go.mod`, and the TypeScript and
      JavaScript directly in a project's folder, as `vite.config.ts`
    - Python that changes its search path or loads code by a path, wherever that is
    - a symbolic link that leaves the folder
    - what a Dockerfile copies into its image from outside the app's folder and the
      libraries that the app uses, through others too: a change there has no build
      make the image again. The build context of one with a Dockerfile.dockerignore
      beside it is the repository's root, and any other's is its own folder, which no
      copy leaves

A file that a program reads is no import, so a test may open one of another folder.
No shell script is read.

Exit status:
    0  nothing is refused, and one line says how many files were checked
    1  something is: each on a line of its own, `<path>:<line>: <what and why>`
"""

import ast
import json
import os
import posixpath
import re
import sys
import tomllib
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

import tree_sitter_typescript
from app_libraries import PYTHON, TYPESCRIPT, Dependency, Repository, is_in
from tree_sitter import Language, Node, Parser, Query, QueryCursor

LIST = "apps/dependencies.toml"

DOCKERFILE = "Dockerfile"

RULE = f"""\
An app takes from outside its folder a library alone, one of the top-level libs/ or
of the libs/ of an app that it depends on, as {LIST} says. It imports the
library by its name, and names it with the path to it in the project's own files,
pyproject.toml or package.json. A library is held to its folder in the same way, and
an image to what its app may take. {LIST} has the exceptions, each a folder that takes
one library more."""

TS = Language(tree_sitter_typescript.language_typescript())
TSX = Language(tree_sitter_typescript.language_tsx())

SCRIPTS = {
    **dict.fromkeys((".ts", ".mts", ".cts"), TS),
    **dict.fromkeys((".tsx", ".jsx", ".js", ".mjs", ".cjs"), TSX),
}
"""What the TypeScript and the JavaScript is read with, by a file's ending."""

IMPORTS = r"""
(import_statement source: (string) @import)
(export_statement source: (string) @import)
(import_require_clause source: (string) @import)
(call_expression function: (import) arguments: (arguments (_) @import))
(call_expression
  function: [(identifier) (member_expression)] @called
  arguments: (arguments (_) @import)
  (#match? @called "^(require|require\\.resolve|import\\.meta\\.resolve)$"))
(call_expression
  function: (member_expression) @called
  arguments: (arguments [
    (string) @import
    (array (string) @import)
    (object (pair value: (string) @import))
  ])
  (#eq? @called "import.meta.glob"))
(new_expression
  constructor: (identifier) @called
  arguments: (arguments (_) @import (member_expression) @here)
  (#eq? @called "URL") (#eq? @here "import.meta.url"))
((comment) @reference (#match? @reference "^///"))
"""
"""Every way that TypeScript names a module, or a file to be built in."""

STRINGS = "[(string) (template_string)] @string"

REFERENCE = re.compile(r"""<reference\s+(?:path|types)=["']([^"']+)["']""")

STYLESHEET = re.compile(
    r"""
    @(?:import|plugin|config|reference|source(?:\s+not)?)\s+["'](?P<rule>[^"']+)["']
    | \b(?:url|source)\(\s*["']?(?P<call>[^"')\s]+)
    | /\*[\s\S]*?\*/
    """,
    re.VERBOSE,
)
"""What a stylesheet takes, by Tailwind's own rules too, or a comment."""

PAGE = re.compile(r"""\b(?:src|href)\s*=\s*["'](?P<file>[^"']+)["']|<!--[\s\S]*?-->""")

LOADERS = {
    "SourceFileLoader",
    "addsitedir",
    "spec_from_file_location",
    "syspath_prepend",
}
"""What in Python finds or runs code by a path, whatever it is called on."""

SEARCH_PATHS = {"sys.path", "runpy.run_path"}

WORDY = re.compile(r".*\.(?:ini|cfg)|go\.(?:mod|work)|pnpm-workspace\.yaml")
"""The settings that are read word by word."""

NOT_A_WORD = re.compile(r"(?:#|;|//).*|%\(\w+\)s/|[\s\"'=,:()\[\]{}]+")

JSON = re.compile(r"[jt]sconfig.*\.json|.*\.config\.json")

COPIES = re.compile(
    r"^[ \t]*(?:COPY|ADD)[ \t]+(?P<given>(?:.*\\\n)*.*)", re.MULTILINE | re.IGNORECASE
)
"""What a Dockerfile copies, over all the lines it is written on."""


class Unit(NamedTuple):
    """What takes from outside: an app, or a library alone."""

    folder: str
    app: str | None
    """The app it is, or that it belongs to; none for a top-level library."""


class Found(NamedTuple):
    line: int
    what: str


class Check:
    def __init__(
        self,
        repository: Repository,
        depends_on: dict[str, list[str]],
        exceptions: dict[str, str],
    ):
        self.repository = repository
        self.depends_on = depends_on
        self.exceptions = exceptions
        """The one library more that a folder of an app's takes, both by their folders."""
        self.dependencies = cache(repository.dependencies)
        self.own: dict[str, set[str]] = {}
        """What stands in each Python project's folder and its `src/`, by the name
        an import has for it."""
        self.modules: dict[str, list[str]] = {}
        """The Python projects' folders by the modules that others could import:
        all of a `src/`, and the packages beside it."""
        self.packages: dict[str, str] = {}
        """The TypeScript projects' folders by their names."""
        for manifest in repository.manifests:
            folder, name = posixpath.split(manifest)
            if name == TYPESCRIPT:
                package = json.loads(self._read(manifest)).get("name", folder)
                self.packages[package] = folder
                continue
            top = re.compile(rf"{re.escape(folder)}/(src/)?(\w+)(?:\.py|/(.*))")
            files = [each for file in repository.files if (each := top.fullmatch(file))]
            self.own[folder] = {each[2] for each in files}
            for each in files:
                if each[1] or each[3] == "__init__.py":
                    self.modules.setdefault(each[2], []).append(folder)

    def _read(self, file: str) -> str:
        return (self.repository.root / file).read_text()

    def faults(self, folder: str) -> tuple[list[str], int]:
        """What is refused in the folder, and how many files were checked."""
        faults, checked = [], 0
        for file in self.repository.files:
            unit = self._unit_of(file)
            if unit is None or not (folder == "." or is_in(file, folder)):
                continue
            # Where a page of the docs links to is for the check of the links.
            if is_in(file, f"apps/{unit.app}/docs"):
                continue
            checked += 1
            found = sorted(set(self._judge(file, unit)))
            faults += [f"{file}:{each.line}: {each.what}" for each in found]
        return faults, checked

    def _unit_of(self, file: str) -> Unit | None:
        app = self.repository.app_of(file)
        library = self.repository.library_of(file)
        if library is not None:
            return Unit(library, app)
        return Unit(f"apps/{app}", app) if app is not None else None

    def _judge(self, file: str, unit: Unit) -> Iterator[Found]:
        path = self.repository.root / file
        folder, name = posixpath.split(file)
        ending = posixpath.splitext(name)[1]
        if path.is_symlink():
            leads = os.readlink(path)
            if posixpath.isabs(leads) or _leaves(leads, folder, unit):
                yield Found(1, f"a link to {leads}, which leaves {unit.folder}")
        elif ending in (".py", ".pyi"):
            yield from self._python(file, unit)
        elif ending in SCRIPTS:
            yield from self._typescript(file, unit, SCRIPTS[ending])
        elif ending in (".css", ".html"):
            taken = STYLESHEET if ending == ".css" else PAGE
            yield from self._styled(file, unit, taken)
        elif name in (PYTHON, TYPESCRIPT):
            yield from self._manifest(file, unit)
        elif name == DOCKERFILE:
            yield from self._dockerfile(file, unit)
        elif JSON.fullmatch(name):
            yield from _json(path.read_text(), folder, unit)
        elif WORDY.fullmatch(name):
            for line, text in enumerate(path.read_text().splitlines(), 1):
                for word in NOT_A_WORD.split(text):
                    yield from _setting(word, folder, unit, line)

    def _manifest(self, manifest: str, unit: Unit) -> Iterator[Found]:
        text = self._read(manifest)
        folder, name = posixpath.split(manifest)
        for each in self.dependencies(manifest):
            why = self._why_not(each.folder, unit)
            excepted = any(
                self._project_of(place, name) == manifest
                for place in self._excepted(each.folder, unit)
            )
            if why is not None and not excepted:
                line = _line_that(text, rf"\s*[\"']?{_any_dash(each.name)}\b")
                yield Found(line, f"{each.name} leads to {each.folder}, {why}")
        # The rest is all but those dependencies, and the scripts, which are commands.
        if name == PYTHON:
            rest = tomllib.loads(text)
            rest.get("tool", {}).get("uv", {}).pop("sources", None)
        else:
            rest = {
                key: value
                for key, value in json.loads(text).items()
                if key != "scripts" and not key.lower().endswith("dependencies")
            }
        for value in _strings(rest):
            line = _line_that(text, rf".*[\"']{re.escape(value)}[\"']")
            yield from _setting(value, folder, unit, line)

    def _dockerfile(self, file: str, unit: Unit) -> Iterator[Found]:
        if f"{file}.dockerignore" not in self.repository.files:
            return
        used = self.repository.libraries_used(unit.app) if unit.app else set()
        text = self._read(file)
        for copied in COPIES.finditer(text):
            words = re.sub(r"[\\\[\]\",]", " ", copied["given"]).split()
            if any(word.startswith("--from=") for word in words):
                continue
            *sources, _ = [word for word in words if not word.startswith("--")]
            for source in sources:
                place = posixpath.normpath(source.lstrip("/"))
                if (
                    not re.match(r"https?://", source)
                    and not is_in(place, unit.folder)
                    and self.repository.library_of(place) not in used
                ):
                    line = text.count("\n", 0, copied.start()) + 1
                    what = f"copies {source}, which is not in {unit.folder} nor in a library that it uses"
                    yield Found(line, what)

    def _why_not(self, folder: str, unit: Unit) -> str | None:
        """Why the unit may not take what is in a folder, where it may not."""
        if is_in(folder, unit.folder):
            return None
        library = self.repository.library_of(folder)
        if library is None:
            return "which is no library"
        owner = self.repository.app_of(library)
        if owner is None or owner == unit.app:
            return None
        if unit.app is None:
            return f"a library of {owner}, and a top-level library takes from no app"
        if owner not in self.depends_on[unit.app]:
            return f"a library of {owner}, on which {unit.app} does not depend"
        return None

    def _excepted(self, folder: str, unit: Unit) -> list[str]:
        """The folders of the unit that take the library in a folder by an exception."""
        library = self.repository.library_of(folder)
        return [
            place
            for place, taken in self.exceptions.items()
            if taken == library and is_in(place, unit.folder)
        ]

    def _outside(
        self, taken: str, folder: str, file: str, unit: Unit, line: int
    ) -> Iterator[Found]:
        """An import of a library that the unit has by an exception, from elsewhere."""
        places = self._excepted(folder, unit)
        if (
            places
            and self._why_not(folder, unit) is not None
            and not any(is_in(file, place) for place in places)
        ):
            what = f"imports {taken}, which {' and '.join(places)} alone may take"
            yield Found(line, what)

    def _project_of(self, folder: str, name: str) -> str | None:
        """The manifest of this name of the project that a folder is in: the nearest."""
        while folder and f"{folder}/{name}" not in self.repository.manifests:
            folder = posixpath.dirname(folder)
        return f"{folder}/{name}" if folder else None

    def _named(self, file: str, name: str) -> list[Dependency]:
        """What the project that a file is in names in its own files."""
        manifest = self._project_of(posixpath.dirname(file), name)
        return self.dependencies(manifest) if manifest is not None else []

    def _unnamed(self, taken: str, folder: str, manifest: str) -> str:
        """That no dependency leads to what an import takes from a project."""
        library = self.repository.library_of(folder)
        where = f"{folder}, no library" if library is None else folder
        return (
            f"imports {taken}, which is in {where}, and no dependency in the "
            f"project's {manifest} leads to it"
        )

    def _python(self, file: str, unit: Unit) -> Iterator[Found]:
        for node in ast.walk(ast.parse(self._read(file))):
            for dotted in _imported(node):
                yield from self._module(dotted, file, unit, node.lineno)
            if isinstance(node, ast.ImportFrom) and node.level:
                up = "../" * (node.level - 1)
                if _leaves(up, posixpath.dirname(file), unit):
                    what = f"a relative import that leaves {unit.folder}"
                    yield Found(node.lineno, what)
            for loader in _loaders(node):
                yield Found(node.lineno, f"{loader} takes code by a path")

    def _module(self, dotted: str, file: str, unit: Unit, line: int) -> Iterator[Found]:
        module, _, rest = dotted.partition(".")
        if any(
            module in own
            for folder, own in self.own.items()
            if is_in(folder, unit.folder)
        ):
            return
        if module in ("apps", "libs") and rest:
            what = f"imports {dotted}, by its place in the repository"
            yield Found(line, what)
        folders = self.modules.get(module, [])
        named = {each.folder for each in self._named(file, PYTHON)}
        if folders and named.isdisjoint(folders):
            yield Found(line, self._unnamed(module, folders[0], PYTHON))
        for folder in named.intersection(folders):
            yield from self._outside(module, folder, file, unit, line)

    def _typescript(self, file: str, unit: Unit, language: Language) -> Iterator[Found]:
        code = self._read(file)
        found = _captured(language, IMPORTS, code)
        imports = [text for node in found.get("import", []) for text in _first(node)]
        for node in imports:
            yield from self._specifier(_text(node), file, unit, _line(node))
        for node in found.get("reference", []):
            for given in REFERENCE.findall((node.text or b"").decode()):
                yield from self._specifier(given, file, unit, _line(node))

        # Directly in a project's folder is the code of its settings, whose aliases
        # are paths made of strings.
        folder = posixpath.dirname(file)
        if f"{folder}/{TYPESCRIPT}" not in self.repository.manifests:
            return
        judged = {node.start_byte for node in imports}
        for node in _captured(language, STRINGS, code).get("string", []):
            if node.start_byte in judged:
                continue
            parts = [node]
            if node.parent is not None and node.parent.type == "arguments":
                # resolve(__dirname, '..', 'src') is one path, judged at its first.
                parts = [each for each in node.parent.children if _is_text(each)]
                if node != parts[0]:
                    continue
            path = "/".join(_path(each) for each in parts)
            yield from _setting(path, folder, unit, _line(node))

    def _styled(self, file: str, unit: Unit, taken: re.Pattern[str]) -> Iterator[Found]:
        text = self._read(file)
        for found in taken.finditer(text):
            line = text.count("\n", 0, found.start()) + 1
            for given in filter(None, found.groups()):
                yield from self._specifier(given, file, unit, line)

    def _specifier(
        self, given: str, file: str, unit: Unit, line: int
    ) -> Iterator[Found]:
        """What an import of a TypeScript file, a stylesheet or a page names."""
        path = re.sub(r"^!|[?#].*$", "", given)
        if re.match(r"[a-z][a-z0-9+.-]*:|/", path):
            return
        if path.startswith("."):
            if _leaves(path, posixpath.dirname(file), unit):
                yield Found(line, f"imports {given}, a path that leaves {unit.folder}")
            return
        # An alias leads into its app, which the settings it is made in are held to.
        first, _, rest = path.partition("/")
        if posixpath.normpath(rest).startswith(".."):
            yield Found(line, f"imports {given}, a path that leaves {first}")
            return
        package = "/".join(path.split("/")[: 2 if path.startswith("@") else 1])
        folder = self.packages.get(package)
        if folder is None or is_in(folder, unit.folder):
            return
        if all(each.name != package for each in self._named(file, TYPESCRIPT)):
            yield Found(line, self._unnamed(package, folder, TYPESCRIPT))
        else:
            yield from self._outside(package, folder, file, unit, line)


def _leaves(path: str, folder: str, unit: Unit) -> bool:
    """Whether a path from a folder leads out of the unit's own."""
    return ".." in path.split("/") and not is_in(
        posixpath.normpath(posixpath.join(folder, path)), unit.folder
    )


def _setting(value: str, folder: str, unit: Unit, line: int) -> Iterator[Found]:
    if _leaves(re.sub(r"^!|^[a-z]+:", "", value), folder, unit):
        yield Found(line, f"the path {value} leaves {unit.folder}")


def _json(text: str, folder: str, unit: Unit) -> Iterator[Found]:
    """What leaves in a `tsconfig.json` or its like. It may have comments, so it is
    read as the TypeScript that it also is."""
    found = _captured(TS, STRINGS, f"({text}\n)").get("string", [])
    pairs = {
        _text(key): value
        for node in found
        if node.parent is not None
        and (key := node.parent.child_by_field_name("key"))
        and (value := node.parent.child_by_field_name("value"))
    }
    base = pairs.get("baseUrl")
    aliased = posixpath.join(folder, _text(base)) if base is not None else folder
    aliases = pairs.get("paths")
    for node in found:
        inside = aliases is not None and (
            aliases.start_byte <= node.start_byte < aliases.end_byte
        )
        yield from _setting(
            _text(node), aliased if inside else folder, unit, _line(node)
        )


def _strings(value: Any) -> Iterator[str]:
    """Each string in what a TOML or a JSON file holds, the keys among them."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, each in value.items():
            yield key
            yield from _strings(each)
    elif isinstance(value, list):
        for each in value:
            yield from _strings(each)


def _any_dash(name: str) -> str:
    """A pattern for a Python package's name, however its manifest writes it."""
    return "[-_.]".join(re.escape(each) for each in name.split("-"))


def _line_that(text: str, begins: str) -> int:
    """The first line that begins as a pattern has it."""
    pattern = re.compile(begins, re.IGNORECASE)
    lines = enumerate(text.splitlines(), 1)
    return next((at for at, line in lines if pattern.match(line)), 1)


def _imported(node: ast.AST) -> list[str]:
    """The modules that a part of a Python file imports by their names."""
    if isinstance(node, ast.Import):
        return [each.name for each in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        return [node.module]
    if isinstance(node, ast.Call) and node.args:
        called = ast.unparse(node.func).rpartition(".")[2]
        first = node.args[0]
        if called in ("import_module", "__import__") and isinstance(
            first, ast.Constant
        ):
            return [str(first.value)]
    return []


def _loaders(node: ast.AST) -> list[str]:
    """What of a part of a Python file finds or runs code by a path."""
    if isinstance(node, ast.ImportFrom):
        names = [f"{node.module}.{each.name}" for each in node.names]
    elif isinstance(node, ast.Attribute):
        names = [ast.unparse(node)]
    else:
        return []
    return [
        name
        for name in names
        if name in SEARCH_PATHS or name.rpartition(".")[2] in LOADERS
    ]


@cache
def _query(language: Language, source: str) -> Query:
    return Query(language, source)


def _captured(language: Language, source: str, code: str) -> dict[str, list[Node]]:
    tree = Parser(language).parse(code.encode())
    return QueryCursor(_query(language, source)).captures(tree.root_node)


def _is_text(node: Node) -> bool:
    return node.type in ("string", "template_string")


def _first(node: Node) -> list[Node]:
    """The text that an import's address begins with: none where that is a value."""
    while node.type == "binary_expression":
        left = node.child_by_field_name("left")
        assert left is not None
        node = left
    return [node] if _is_text(node) else []


def _text(node: Node) -> str:
    """A string's text, and a template's before its first value."""
    text = (node.text or b"").decode()[1:-1]
    return text.partition("${")[0]


def _path(node: Node) -> str:
    """The path that a string or a template has, less the folder that a template
    may begin with, `${__dirname}/../libs`."""
    return re.sub(r"^\$\{[^}]*\}/", "", (node.text or b"").decode()[1:-1])


def _line(node: Node) -> int:
    return node.start_point.row + 1


def faults_of_list(depends_on: dict[str, list[str]], apps: list[str]) -> list[str]:
    """What is wrong with the list of what each app depends on."""
    faults = [
        f"{app} is an app of apps/ and has no line"
        for app in apps
        if app not in depends_on
    ]
    for app, others in depends_on.items():
        faults += [
            f"{each} is no app of apps/" for each in (app, *others) if each not in apps
        ]
    if faults:
        return faults
    for app in apps:
        reached, left = set(), list(depends_on[app])
        while left:
            other = left.pop()
            if other not in reached:
                reached.add(other)
                left += depends_on[other]
        if app in reached:
            faults.append(f"{app} depends on itself, through the lines of the list")
    return faults


def main() -> int:
    given = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    root = next(each for each in (given, *given.parents) if (each / LIST).exists())
    repository = Repository(root)
    depends_on = tomllib.loads((root / LIST).read_text())
    exceptions = depends_on.pop("exceptions", {})
    # A wrong list makes faults of its own, so it is put right first.
    faults = [f"{LIST}: {each}" for each in faults_of_list(depends_on, repository.apps)]
    checked = 0
    if not faults:
        folder = given.relative_to(root).as_posix()
        faults, checked = Check(repository, depends_on, exceptions).faults(folder)
    if faults:
        print("\n".join(faults))
        print(f"\n{RULE}")
        return 1
    print(f"No import and no path leaves its app or its library, in {checked} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
