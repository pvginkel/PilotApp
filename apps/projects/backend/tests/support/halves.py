"""One half of the suite, ``--half 1/2`` or ``--half 2/2``. CI's build runs the
two side by side, each in a Job of its own (the Jenkinsfile's ``testBackend``).
A run without the option is whole.

A test's half goes by its name alone. So each test is in exactly one of the two,
one that is added tomorrow too, whatever else a run collects, and there is no list
to keep. The halves take the same time to within a minute, where halves by file
would not, since a few files take minutes. It costs no fixture a second
time: a fixture here is a test's own or the whole process's, never a file's.

tests/conftest.py takes the two hooks in, and pytest calls them there."""

from zlib import crc32

import pytest

HALVES = ("1/2", "2/2")


def half_of(test: str) -> str:
    """The half a test is in, by its name (``item.nodeid``). By a checksum, since
    ``hash()`` of a text differs from process to process."""
    return HALVES[crc32(test.encode()) % 2]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--half",
        choices=HALVES,
        help="Run one half of the tests, as each of CI's two backend Jobs does.",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    half = config.getoption("half")
    if half is None:
        return
    others = [item for item in items if half_of(item.nodeid) != half]
    items[:] = [item for item in items if half_of(item.nodeid) == half]
    config.hook.pytest_deselected(items=others)
