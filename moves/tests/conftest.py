"""The fixtures of the suite: the databases that the apps' own migrations make once in a
run, and a stage of a test's own on copies of them."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests import databases
from tests.databases import Database, Databases
from tests.stage import MOVES, Ended, Stage, migrate_projects

PRODUCTIONS = "0077"
"""The revision of today's app's database that production has as the users move there."""


def pytest_configure() -> None:
    databases.wait_for_the_server()


@pytest.fixture(scope="session")
def run() -> Iterator[Databases]:
    with databases.of_a_run() as run:
        yield run


@pytest.fixture(scope="session")
def todays_at_productions(run: Databases) -> Database:
    made = run.make("projects")
    migrate_projects(made, PRODUCTIONS)
    return made


@pytest.fixture(scope="session")
def todays_newest(run: Databases, todays_at_productions: Database) -> Database:
    made = run.make("projects", like=todays_at_productions)
    migrate_projects(made, "head")
    return made


@pytest.fixture(scope="session")
def cores_newest(run: Databases) -> Database:
    made = run.make("core")
    ended = Stage(projects=made, core=made).make_cores_tables()
    assert ended.exit == 0, ended.said
    return made


@pytest.fixture
def before(
    run: Databases, todays_at_productions: Database, cores_newest: Database
) -> Stage:
    """A stage that Core has just come to: today's app's database as production has it."""
    return Stage(
        projects=run.make("projects", like=todays_at_productions),
        core=run.make("core", like=cores_newest),
    )


@pytest.fixture
def after(run: Databases, todays_newest: Database, cores_newest: Database) -> Stage:
    """A stage that has had its move, with Core's database made anew."""
    return Stage(
        projects=run.make("projects", like=todays_newest),
        core=run.make("core", like=cores_newest),
    )


@pytest.fixture
def move_users(tmp_path: Path) -> Callable[[Stage], Ended]:
    return lambda stage: stage.move(MOVES / "users", tmp_path)
