"""The check that no import crosses one of the two lines through `app/`, run from
`backend/`: the one between the dashboard's code and the main app's, and the one
between Agents' side and everything else, the dashboard's too:

    uv run python -m tools.crossings

Each line has a list of its own, `crossings.toml` and `crossings-agents.toml`,
which says whose each module of `app/` is and names the crossings there are. The
check refuses a crossing that is not listed, a listed one the code does not have, a
name there that matches no module, and a module that two of its lists claim.

Every import counts, wherever in its file it stands. A name a package has from
another module is judged by that module, whether it is imported from the package
or read off it (`models.Item`), and a star import takes every name a package
has. A name taken from any other module is judged by the module it is taken
from.
"""

import ast
import sys
import tomllib
from collections import Counter
from collections.abc import Mapping, Sequence
from fnmatch import fnmatchcase
from importlib.util import resolve_name
from pathlib import Path
from typing import Any, NamedTuple

BACKEND = Path(__file__).resolve().parents[1]


class Line(NamedTuple):
    """A line through `app/` that no import crosses."""

    file: str
    """Its list, beside `app/`."""
    sides: Mapping[str, str]
    """Its sides, and whose a module of each is, as the check's words have it. The
    first has the modules no list names, and each other one is a list."""
    refused: Mapping[tuple[str, str], str]
    """The crossings, by the side that imports and the side imported, each with
    the name of its list of exceptions."""
    rule: str
    door: tuple[str, str] | None = None
    """The side whose modules are another side's too, by that one's list, and that
    side: what it lets in."""


DASHBOARD = Line(
    file="crossings.toml",
    sides={
        "main": "the main app's",
        "dashboard": "the dashboard's",
        "shared": "shared by the two",
        "wiring": "wiring",
    },
    refused={
        ("main", "dashboard"): "main_imports_dashboard",
        ("dashboard", "main"): "dashboard_imports_main",
        ("shared", "dashboard"): "shared_imports_dashboard",
    },
    rule="The dashboard and the main app do not import each other, and shared code "
    "does not import the dashboard's.",
)

AGENTS = Line(
    file="crossings-agents.toml",
    sides={
        "outside": "outside Agents' side",
        "agents": "Agents'",
        "calls": "Agents' calls",
        "shared": "shared by the two",
        "wiring": "wiring",
    },
    refused={
        ("outside", "agents"): "outside_imports_agents",
        ("agents", "outside"): "agents_imports_outside",
        ("calls", "outside"): "agents_imports_outside",
        ("shared", "agents"): "shared_imports_agents",
        ("shared", "calls"): "shared_imports_agents",
    },
    rule="A module outside Agents' side imports nothing of it but its calls, Agents' "
    "side imports nothing that is outside it, and shared code imports nothing of it.",
    door=("calls", "agents"),
)

LINES = (DASHBOARD, AGENTS)


class Import(NamedTuple):
    """A name taken from a module, or the module whole where `name` is None."""

    line: int
    module: str
    name: str | None
    called: str
    """What the importer calls it; empty for a name read off a module."""


def find_modules(root: Path) -> dict[str, Path]:
    """The modules of `app/` by name, a package by its `__init__.py`."""
    modules = {}
    for path in sorted((root / "app").rglob("*.py")):
        parts = path.relative_to(root).with_suffix("").parts
        modules[".".join(parts).removesuffix(".__init__")] = path
    return modules


def is_package(path: Path) -> bool:
    return path.name == "__init__.py"


def read_imports(module: str, modules: Mapping[str, Path]) -> list[Import]:
    """What a module's file imports, and what it reads off a module it has
    whole."""
    path = modules[module]
    tree = ast.parse(path.read_text())
    package = module if is_package(path) else module.rpartition(".")[0]
    found: list[Import] = []
    whole: dict[str, str] = {}  # the modules it has whole, by what it calls them

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for each in node.names:
                # `import a.b` gives the name `a`, and `a.b` is read off it.
                called = each.asname or each.name.partition(".")[0]
                whole[called] = each.name if each.asname else called
                found.append(Import(node.lineno, each.name, None, called))
        elif isinstance(node, ast.ImportFrom):
            source = resolve_name("." * node.level + (node.module or ""), package)
            for each in node.names:
                called = each.asname or each.name
                if f"{source}.{each.name}" in modules:
                    whole[called] = f"{source}.{each.name}"
                found.append(Import(node.lineno, source, each.name, called))

    def named(node: ast.expr) -> str | None:
        """The module an expression names, if it names one."""
        if isinstance(node, ast.Name):
            return whole.get(node.id)
        if isinstance(node, ast.Attribute) and (parent := named(node.value)):
            below = f"{parent}.{node.attr}"
            return below if below in modules else None
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and (owner := named(node.value)):
            found.append(Import(node.lineno, owner, node.attr, ""))
    return found


def find_pairs(modules: Mapping[str, Path]) -> dict[tuple[str, str], int]:
    """Each importer and module imported, with the first line that does it."""
    imports = {module: read_imports(module, modules) for module in modules}

    def origins(module: str, name: str | None) -> set[str]:
        """The modules a name taken from `module` is judged by: one, but for a
        star; none where it is not of `app/`."""
        if name and f"{module}.{name}" in modules:
            return {f"{module}.{name}"}
        if module not in modules:
            return set()
        behind: set[str] = set()
        if name and is_package(modules[module]):
            for each in imports[module]:
                # Whose a name is that a star may have brought, the star does not
                # say: it counts as each star's.
                if name in (each.called, "*") or each.called == "*":
                    behind |= origins(each.module, each.name)
        return behind or {module}

    pairs: dict[tuple[str, str], int] = {}
    for importer, taken in imports.items():
        for each in taken:
            for imported in origins(each.module, each.name):
                line = pairs.get((importer, imported), each.line)
                pairs[importer, imported] = min(line, each.line)
    return pairs


def place(line: Line, text: str, entry: str) -> str:
    """Where a line's list has an entry, the last of its lines if several."""
    lines = enumerate(text.splitlines(), 1)
    at = max((at for at, each in lines if f'"{entry}"' in each), default=1)
    return f"{line.file}:{at}"


def divide(
    line: Line, modules: Mapping[str, Path], lists: Mapping[str, Any], text: str
) -> tuple[dict[str, str], list[str]]:
    """Each module's side, and the faults of the lists that say it."""
    claims: dict[str, dict[str, str]] = {module: {} for module in modules}
    faults = []
    unnamed, *named = line.sides
    for side in named:
        for name in lists[side]:
            matched = [module for module in modules if fnmatchcase(module, name)]
            for module in matched:
                claims[module][side] = name
            if not matched:
                faults.append(
                    f'{place(line, text, name)}: "{name}" under `{side}` matches no module of '
                    "app/. Correct it or take it out."
                )
    for module, claimed in claims.items():
        if line.door and line.door[0] in claimed:
            claimed.pop(line.door[1], None)
        if len(claimed) > 1:
            faults.append(
                f"{place(line, text, list(claimed.values())[-1])}: {module} is claimed by "
                f"more than one list, {' and '.join(f'`{side}`' for side in claimed)}. "
                "A module is in one list."
            )
    return {module: next(iter(claims[module]), unnamed) for module in modules}, faults


def judge(
    line: Line,
    root: Path,
    modules: Mapping[str, Path],
    pairs: Mapping[tuple[str, str], int],
    sides: Mapping[str, str],
    listed: Counter[tuple[str, str]],
    text: str,
) -> list[str]:
    """The crossings no exception lists, and the exceptions that list none."""
    faults = []
    crossings = set()
    for (importer, imported), at in sorted(pairs.items()):
        direction = line.refused.get((sides[importer], sides[imported]))
        if direction is None:
            continue
        crossing = (direction, f"{importer} -> {imported}")
        crossings.add(crossing)
        if crossing not in listed:
            faults.append(
                f"{modules[importer].relative_to(root)}:{at}: {importer} "
                f"({line.sides[sides[importer]]}) imports {imported} "
                f"({line.sides[sides[imported]]}). {line.rule} Where a module's side "
                f"is wrong or new, say whose it is in {line.file}. The list of "
                "exceptions there only gets shorter: a new crossing is not added to it."
            )
    for (direction, entry), times in listed.items():
        if (direction, entry) not in crossings:
            faults.append(
                f'{place(line, text, entry)}: "{entry}" is no crossing of the code under '
                f"`{direction}`. Take the exception out."
            )
        elif times > 1:
            faults.append(
                f'{place(line, text, entry)}: "{entry}" is listed {times} times under '
                f"`{direction}`. Leave it there once."
            )
    return faults


def hold(
    line: Line,
    root: Path,
    modules: Mapping[str, Path],
    pairs: Mapping[tuple[str, str], int],
) -> tuple[bool, str]:
    """Whether the code keeps to a line, and what the check says of it."""
    text = (root / line.file).read_text()
    lists = tomllib.loads(text)
    listed = Counter(
        (direction, entry)
        for direction, entries in lists["exceptions"].items()
        for entry in entries
    )
    sides, faults = divide(line, modules, lists, text)
    # A wrong division makes crossings of its own, so it is put right first.
    faults = faults or judge(line, root, modules, pairs, sides, listed, text)
    if faults:
        return False, "\n".join(faults)
    count = Counter(sides.values())
    return True, (
        f"{line.file}: no crossing but the {listed.total()} exceptions. Modules: "
        + ", ".join(f"{count[side]} {whose}" for side, whose in line.sides.items())
        + "."
    )


def main(root: Path = BACKEND, lines: Sequence[Line] = LINES) -> int:
    modules = find_modules(root)
    pairs = find_pairs(modules)
    held = [hold(line, root, modules, pairs) for line in lines]
    print("\n".join(words for _, words in held))
    return 0 if all(kept for kept, _ in held) else 1


if __name__ == "__main__":
    sys.exit(main())
