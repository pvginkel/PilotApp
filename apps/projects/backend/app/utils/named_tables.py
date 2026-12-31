"""The tables that a piece of SQL names, by their place in it: behind `FROM`, `JOIN`,
`INTO`, `UPDATE` and the like, and behind each comma of such a list. For the two
guards of the line between Agents' side and the rest: the check of the code
(`tools/crossing_queries.py`) and the line guard (app/utils/line_guard.py).

No parser of SQL: a name in such a place that is no table's, as that of a common
table expression, is given too, and whoever asks knows which tables there are.
"""

import re

_TOKENS = re.compile(
    r"""
      '(?:[^']|'')*' | --[^\n]* | /\*.*?\*/     # a value, or a comment
    | (?P<name> (?:"[^"]+"|[A-Za-z_]\w*) (?:\s*\.\s*(?:"[^"]+"|[A-Za-z_]\w*))* )
    | (?P<mark> [(),;] )
    """,
    re.VERBOSE | re.DOTALL,
)

_BEFORE_A_TABLE = frozenset(
    ("from", "join", "into", "update", "using", "table", "truncate", "references")
)

# What can stand between one of those and its table.
_BETWEEN = frozenset(("only", "lateral", "table", "if", "not", "exists"))

_ENDS_THE_LIST = frozenset(
    (
        *("select", "where", "set", "values", "returning", "group", "order", "having"),
        *("window", "limit", "offset", "for", "union", "intersect", "except"),
    )
)


def named_tables(sql: str) -> frozenset[tuple[str | None, str]]:
    """Each table that `sql` names, with its schema, None where it names none."""
    found: set[tuple[str | None, str]] = set()
    expected = listing = alone = False
    around: list[bool] = []
    for token in _TOKENS.finditer(sql):
        mark, name = token["mark"], token["name"]
        if mark == "(":
            # In place of a table, a query: the list goes on behind it.
            around.append(expected or listing)
            expected = listing = False
        elif mark == ")":
            expected, listing = False, bool(around) and around.pop()
        elif mark == ",":
            expected = expected or listing
        elif mark == ";":
            expected = listing = False
        elif name is None:
            continue
        elif (word := name.lower()) in _BETWEEN and expected:
            continue
        elif word in _BEFORE_A_TABLE:
            expected, listing = True, False
            alone = word == "references"
        elif word in _ENDS_THE_LIST:
            expected = listing = False
        elif expected:
            parts = [part.strip().strip('"') for part in name.split(".")]
            found.add((None, parts[0]) if len(parts) == 1 else (parts[0], parts[1]))
            expected, listing = False, not alone
    return frozenset(found)
