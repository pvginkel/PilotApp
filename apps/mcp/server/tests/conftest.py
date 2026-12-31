"""The fixtures of the suite: a real Core and a real Projects with the invented fleet in it,
both once for the whole run, and the server under test on the two."""

from collections.abc import Iterator

import pytest

from tests.support import databases, processes
from tests.support.agent import Agent
from tests.support.fleet import Fleet
from tests.support.pair import Pair, a_pair
from tests.support.serving import Line, a_line, a_server


def pytest_configure() -> None:
    processes.need_the_environments()
    databases.wait_for_the_server()


@pytest.fixture(scope="session")
def pair() -> Iterator[Pair]:
    with databases.of_a_run() as make_database, a_pair(make_database) as pair:
        yield pair


@pytest.fixture(scope="session")
def fleet(pair: Pair) -> Iterator[Fleet]:
    fleet = Fleet(pair.projects)
    yield fleet
    fleet.close()


@pytest.fixture(scope="session")
def alone() -> Iterator[Agent]:
    """An agent of the server under test with no app behind it, for what it says by
    itself."""
    nowhere = "http://nowhere.example"
    with a_server(core_url=nowhere, projects_url=nowhere) as agent:
        yield agent


@pytest.fixture(scope="session")
def agent(pair: Pair) -> Iterator[Agent]:
    """An agent of the server under test on the two apps."""
    with a_server(core_url=pair.core.url, projects_url=pair.projects.url) as agent:
        yield agent


@pytest.fixture
def line(pair: Pair) -> Iterator[Line]:
    """A line to Projects."""
    with a_line(pair.projects.url) as line:
        yield line


@pytest.fixture
def agent_on_the_line(pair: Pair, line: Line) -> Iterator[Agent]:
    """An agent of the server under test that calls Projects over the line."""
    with a_server(core_url=pair.core.url, projects_url=line.url) as agent:
        yield agent
