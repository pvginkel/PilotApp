"""The check that no text in the code reaches across the line between Agents' side
and the rest for a table, run from `backend/`:

    uv run python -m tools.crossing_queries

An import of the other side's model is `tools/crossings.py`'s to refuse. This reads
what needs none: raw SQL that names a table of the other side, and a key given as
text, `ForeignKey("trees.id")`, or a table by its whole name, `"agents.trees"`. A
table in the schema `agents` is Agents', and every other one is the rest's.

Whose each module is, and what crosses all the same, is in `crossings-agents.toml`,
where the exceptions are held to the code as those of the imports are. The functions
that the line guard lets be (app/utils/line_guard.py), which are named there too,
have to be there in the code.
"""

import ast
import sys
import tomllib
from collections import Counter
from collections.abc import Collection, Iterator, Mapping
from pathlib import Path

from app.utils.named_tables import named_tables
from tools.crossings import AGENTS, BACKEND, divide, find_modules, place

type Tables = Mapping[str, Collection[str]]
"""Every table by its name, with its schema where that isn't the default one, and
the names of its columns."""

SCHEMA = "agents"

_UNREAD = "?"
"""What stands for the part of an f-string that only a run fills in."""


def find_tables() -> Tables:
    """The tables of the app's models."""
    import app.models  # noqa: F401 - every table is on the one MetaData by it
    from app.extensions import db

    return {
        name: list(table.columns.keys()) for name, table in db.metadata.tables.items()
    }


def texts(tree: ast.Module) -> Iterator[tuple[int, str]]:
    """Each text in a module, with its line: one that is put together of several is
    one text. What documents the code is none."""
    waiting: list[ast.AST] = [tree]
    while waiting:
        node = waiting.pop()
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        parts = _parts(node)
        if any(isinstance(part, str) for part in parts):
            assert isinstance(node, ast.expr)
            yield (
                node.lineno,
                "".join(part if isinstance(part, str) else _UNREAD for part in parts),
            )
            waiting.extend(part for part in parts if isinstance(part, ast.AST))
        else:
            waiting.extend(ast.iter_child_nodes(node))


def _parts(node: ast.AST) -> list[str | ast.AST]:
    """What an expression's text is put together of, with an expression for each part
    that only a run gives; the node alone where it is no text."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return [part for value in node.values for part in _parts(value)] or [""]
    if isinstance(node, ast.FormattedValue):
        return [node.value]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        parts = [*_parts(node.left), *_parts(node.right)]
        if any(isinstance(part, str) for part in parts):
            return parts
    return [node]


def names(text: str, tables: Tables) -> set[str]:
    """The tables that a text names: one in SQL by its place there, and one by a text
    that is nothing but a column's or a table's name."""
    found = {
        f"{schema}.{name}" if schema else name for schema, name in named_tables(text)
    }
    if text.startswith(f"{SCHEMA}."):
        found.add(text)
    table, _, column = text.rpartition(".")
    if column in tables.get(table, ()):
        found.add(table)
    return {name.removeprefix("public.") for name in found} & tables.keys()


def functions(root: Path, modules: Mapping[str, Path]) -> set[str]:
    """Every function of `app/`, as a stack's frame has it: its file from `backend/`
    and its qualified name."""
    found = set()

    def add(node: ast.AST, path: str, within: str) -> None:
        for each in ast.iter_child_nodes(node):
            if isinstance(each, ast.ClassDef):
                add(each, path, f"{within}{each.name}.")
            elif isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef):
                found.add(f"{path}:{within}{each.name}")
                add(each, path, f"{within}{each.name}.<locals>.")
            else:
                add(each, path, within)

    for path in modules.values():
        add(ast.parse(path.read_text()), str(path.relative_to(root)), "")
    return found


def main(root: Path = BACKEND, tables: Tables | None = None) -> int:
    tables = find_tables() if tables is None else tables
    modules = find_modules(root)
    listing = (root / AGENTS.file).read_text()
    lists = tomllib.loads(listing)
    in_the_code = Counter(lists["queries"]["in_the_code"])
    as_sent = Counter(lists["queries"]["as_sent"])
    # A list that doesn't fit the modules is the other check's to refuse.
    sides, _ = divide(AGENTS, modules, lists, listing)

    faults = []
    crossings = set()
    for module, path in modules.items():
        for line, text in texts(ast.parse(path.read_text())):
            for table in sorted(names(text, tables)):
                whose = "agents" if table.startswith(f"{SCHEMA}.") else "outside"
                if (sides[module], whose) not in AGENTS.refused:
                    continue
                crossing = f"{module} -> {table}"
                crossings.add(crossing)
                if crossing not in in_the_code:
                    faults.append(
                        f"{path.relative_to(root)}:{line}: {module} "
                        f"({AGENTS.sides[sides[module]]}) names the table {table} "
                        f"({AGENTS.sides[whose]}) in a text. Neither side reads, writes "
                        "or has a key to a table of the other's: a call gets what the "
                        f"other side has. The exceptions in {AGENTS.file} only get "
                        "fewer: a new crossing is not added to them."
                    )
    known = functions(root, modules)
    for entry, times in (in_the_code + as_sent).items():
        at = place(AGENTS, listing, entry)
        if times > 1:
            faults.append(
                f'{at}: "{entry}" is listed {times} times. Leave it there once.'
            )
        elif entry in in_the_code and entry not in crossings:
            faults.append(
                f'{at}: "{entry}" is no crossing of the code under `in_the_code`. Take '
                "the exception out."
            )
        elif entry in as_sent and entry not in known:
            faults.append(
                f'{at}: "{entry}" under `as_sent` is no function of app/. Take the '
                "exception out, or correct it."
            )
    if faults:
        print("\n".join(faults))
        return 1
    print(
        f"{AGENTS.file}: no text names a table across the line but the "
        f"{len(in_the_code)} exceptions, and the line guard lets {len(as_sent)} "
        "functions be."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
