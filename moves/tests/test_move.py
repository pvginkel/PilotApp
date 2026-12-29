"""What any move gets from `move.py`, on tables of the test's own."""

from pathlib import Path

import pytest

from tests.databases import Databases
from tests.stage import Stage


@pytest.fixture
def lamps(run: Databases) -> Stage:
    """Two databases, the first one with the lamps that go to the second."""
    lamps = "CREATE TABLE lamps (id int PRIMARY KEY, state text NOT NULL)"
    stage = Stage(projects=run.make("projects"), core=run.make("core"))
    stage.projects.run(lamps)
    stage.core.run(lamps)
    stage.projects.put(
        "lamps", {"id": 1, "state": "lit"}, {"id": 2, "state": "a\tb\\n"}
    )
    return stage


def _script(folder: Path, old_owner: str, new_owner: str) -> Path:
    script = folder / "lamps"
    script.mkdir()
    (script / "old_owner.sql").write_text(old_owner)
    (script / "new_owner.sql").write_text(new_owner)
    return script


ALL = "SELECT to_jsonb(lamps) FROM lamps -- every one\n"
TAKEN = """
INSERT INTO lamps SELECT lamp.* FROM moved, jsonb_populate_record(NULL::lamps, data) lamp;
"""


def test_the_answer_of_each_query_is_printed_and_no_other_statement_is(
    lamps: Stage, tmp_path: Path
) -> None:
    shown = "SELECT count(*) AS lamps FROM lamps; SELECT NULL AS none, 'yes' AS lit;"
    script = _script(tmp_path, ALL, TAKEN + shown)

    ended = lamps.move(script, tmp_path)

    assert ended.exit == 0
    assert ended.said == (
        f"From {lamps.projects.name} to {lamps.core.name}.\n"
        "\nlamps\n-----\n2\n"
        "\nnone  lit\n----  ---\n      yes\n"
        "\nMoved.\n"
    )
    assert lamps.core.rows("lamps") == lamps.projects.rows("lamps")


def test_nothing_can_be_written_in_the_old_owners_database(
    lamps: Stage, tmp_path: Path
) -> None:
    emptied = "DELETE FROM lamps RETURNING to_jsonb(lamps)"
    script = _script(tmp_path, emptied, TAKEN)

    ended = lamps.move(script, tmp_path)

    assert ended.exit == 1
    assert "\nNot moved: cannot execute DELETE in a read-only transaction" in ended.said
    assert len(lamps.projects.rows("lamps")) == 2
    assert lamps.core.rows("lamps") == []


def test_what_fails_at_the_very_end_has_moved_nothing(
    lamps: Stage, tmp_path: Path
) -> None:
    late = """
CREATE TABLE seen (lamp int REFERENCES lamps DEFERRABLE INITIALLY DEFERRED);
INSERT INTO seen VALUES (3);
"""
    script = _script(tmp_path, ALL, TAKEN + late)

    ended = lamps.move(script, tmp_path)

    assert ended.exit == 1
    assert "\nNot moved: insert or update on table" in ended.said
    assert "\nMoved." not in ended.said
    assert lamps.core.rows("lamps") == []


def test_a_database_that_is_not_there_is_said_and_no_password_is(
    lamps: Stage, tmp_path: Path
) -> None:
    gone = lamps.core._replace(name="pilot_moves_nowhere")
    script = _script(tmp_path, ALL, TAKEN)

    ended = lamps._replace(core=gone).move(script, tmp_path)

    assert ended.exit == 1
    assert "\nNot moved: " in ended.said
    assert '"pilot_moves_nowhere" does not exist' in ended.said
    assert f":{gone.role}@" not in ended.said
