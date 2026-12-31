"""The line guard: where the app reads or writes tables of both sides of the line
between Agents' side and the rest in one statement or in one transaction, what it
sent and where.

Agents' tables are those in the schema `agents`, and it is to become an app of its
own, with them in a database of its own. No statement can join the two then, and no
transaction can hold both. The guard fails a test that does either: a backend test
(tests/conftest.py), and a Playwright spec, whose backend runs it under LINE_GUARD
and hands what it found to the spec's teardown (app/api/testing_line_guard.py).
What the code names in a text without sending it is `tools/crossing_queries.py`'s.

A statement counts by the tables that its text names (app/utils/named_tables.py), a
flush's as any other. A transaction counts where sessions are real. A backend test
on `session` hands every caller its one connection, in one transaction from the
test's begin to its end, which says so by the execution option `ONE_FOR_ALL`, and
there the guard looks at the statements alone. On `committed_app` it sees both.

In the backend suite, a statement is the app's where the innermost frame of the
backend's own code that sends it is in `app/` or `pilot_mcp/`, so that a test reads
both sides as it likes, and a revision writes both. A transaction is the app's where
the stacks of the two statements part in the app's code; where they part in a test,
the test put the two together. In a Playwright backend all of it is the app's.

What may cross all the same is named in `crossings-agents.toml`, under `as_sent`: the
function that sends the statement, or the one that the two stacks part in, which is
the last that has a hand in both. Where no function has, as for what a request's
commit sends behind its view, it is the one that sends the second.
"""

import threading
import tomllib
from collections.abc import Collection
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from weakref import WeakKeyDictionary

from sqlalchemy import Connection, Engine, RootTransaction, event

from app.extensions import db
from app.utils.named_tables import named_tables
from app.utils.stacks import APP, Frame, backend_stack, format_stack, shared_stack

AGENTS = "agents"
"""The schema of Agents' tables."""

ONE_FOR_ALL = "one_transaction_for_all"
"""The execution option of a connection that a test hands to every caller."""

_EXCEPTIONS = Path(__file__).resolve().parents[2] / "crossings-agents.toml"

_HERE = "app/utils/line_guard.py"

# These hold anyone's transaction, and send what a session still has as they end it.
# Whose it is says the function that called them.
_ANYONES = frozenset(
    f"app/database.py:{name}" for name in ("scoped_session", "scoped_savepoint")
)


def read_exceptions() -> frozenset[str]:
    """The functions that may still cross the line."""
    with _EXCEPTIONS.open("rb") as listing:
        return frozenset(tomllib.load(listing)["queries"]["as_sent"])


@lru_cache(maxsize=4096)
def _tables(sql: str) -> tuple[frozenset[str], frozenset[str]]:
    """The tables of the rest and those of Agents' that a statement names."""
    named = named_tables(sql)
    return (
        frozenset(
            name
            for schema, name in named
            if schema in (None, "public") and name in db.metadata.tables
        ),
        frozenset(f"{AGENTS}.{name}" for schema, name in named if schema == AGENTS),
    )


@dataclass(frozen=True)
class _Sent:
    text: str
    tables: frozenset[str]
    stack: tuple[Frame, ...]


@dataclass
class _Touched:
    """What one transaction has sent to each side, Agents' by True: the latest of it."""

    latest: dict[bool, _Sent] = field(default_factory=dict)
    told: set[str] = field(default_factory=set)
    """The functions that it was found out at."""


@dataclass(frozen=True)
class Crossing:
    """A statement with tables of both sides, or the two of one transaction."""

    sent: tuple[_Sent, ...]
    by: str
    """The function that `as_sent` would name."""

    def describe(self) -> str:
        what = (
            "A statement names tables of both sides"
            if len(self.sent) == 1
            else "One transaction has touched tables of both sides"
        )
        statements = "\n".join(
            f"  {', '.join(sorted(sent.tables))}, sent at:\n"
            f"{format_stack(sent.stack)}\n    {sent.text}"
            for sent in self.sent
        )
        return (
            f"{what} of the line between Agents' side and the rest, in {self.by}. What "
            f"one side needs of the other it gets by a call.\n{statements}"
        )


class LineGuard:
    """Every statement each engine sends, from `install()` on; what crosses the line
    since the last `drain()` in the code under `watched`, the paths from backend/ it
    starts with, and in no function `exempt` names, by default those of
    `crossings-agents.toml`. With `watched` None, whatever crosses, a backend's own
    process's."""

    def __init__(
        self,
        watched: tuple[str, ...] | None = APP,
        exempt: Collection[str] | None = None,
    ) -> None:
        self._watched = watched
        self._exempt = exempt
        self._lock = threading.Lock()
        self._found: list[Crossing] = []
        # Each used by the thread alone that has the transaction.
        self._transactions: WeakKeyDictionary[RootTransaction, _Touched] = (
            WeakKeyDictionary()
        )
        self.installed = False

    def install(self) -> None:
        if self._exempt is None:
            self._exempt = read_exceptions()
        event.listen(Engine, "before_cursor_execute", self._before_cursor_execute)
        self.installed = True

    def uninstall(self) -> None:
        event.remove(Engine, "before_cursor_execute", self._before_cursor_execute)
        self.installed = False

    def drain(self) -> list[Crossing]:
        with self._lock:
            found, self._found = self._found, []
        return found

    def _before_cursor_execute(
        self,
        connection: Connection,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        context: Any,
        _executemany: bool,
    ) -> None:
        compiled = context.compiled
        text = statement if compiled is None else compiled.string
        of_the_rest, of_agents = _tables(text)
        if of_the_rest and of_agents:
            sent = _Sent(text, of_the_rest | of_agents, _whose())
            if self._is_the_apps(sent.stack):
                self._keep(Crossing((sent,), _name(sent.stack)))
        elif of_the_rest or of_agents:
            self._note(connection, text, of_the_rest or of_agents, bool(of_agents))

    def _note(
        self, connection: Connection, text: str, tables: frozenset[str], agents: bool
    ) -> None:
        """Note a statement of one side, and find the transaction out that has sent
        one to the other. It is held against the latest of those, so that a function
        with a hand in both is found out behind one that is let be."""
        transaction = connection.get_transaction()
        if transaction is None or connection.get_execution_options().get(ONE_FOR_ALL):
            return
        with self._lock:
            touched = self._transactions.setdefault(transaction, _Touched())
        sent = _Sent(text, tables, _whose())
        if not self._is_the_apps(sent.stack):
            return
        touched.latest[agents] = sent
        other = touched.latest.get(not agents)
        if other is None:
            return
        shared = shared_stack(other.stack, sent.stack)
        if not self._is_the_apps(shared):
            return
        # A request's view and the end of its transaction share none.
        by = _name(shared or sent.stack)
        if by not in touched.told:
            touched.told.add(by)
            self._keep(Crossing((other, sent), by))

    def _is_the_apps(self, stack: tuple[Frame, ...]) -> bool:
        return self._watched is None or (
            bool(stack) and stack[-1][0].startswith(self._watched)
        )

    def _keep(self, crossing: Crossing) -> None:
        assert self._exempt is not None
        if crossing.by not in self._exempt:
            with self._lock:
                self._found.append(crossing)


def _whose() -> tuple[Frame, ...]:
    """The stack of whoever sends a statement."""
    stack = backend_stack()
    while stack and (stack[-1][0] == _HERE or _name(stack) in _ANYONES):
        stack = stack[:-1]
    return stack


def _name(stack: tuple[Frame, ...]) -> str:
    """The function that a stack ends in."""
    if not stack:
        return "no function of the backend's"
    path, _, name = stack[-1]
    return f"{path}:{name}"
