"""The check on what the code names in a text across the line between Agents' side and
the rest (`tools/crossing_queries.py`), on an invented app: a harbour whose tugs are
Agents', with a table of the hulls in the schema `agents`, and whose berths and ropes
are the rest's, with one of the ships. Raw SQL is read however it is put together, and
so is a key given as text; an exception the code doesn't need is refused; and the
repo's own code passes with its own list."""

import json
from pathlib import Path

import pytest

from tools.crossing_queries import main

TABLES = {"ships": ["id", "name"], "agents.hulls": ["id", "ship"]}

HARBOUR = {
    "__init__": "",
    "tugs/__init__": "",
    "tugs/engine": 'HULLS = "SELECT id FROM agents.hulls"\nclass Engine:\n    def run(self): ...',
    "tugs/horn": "",
    "berths/__init__": "",
    "berths/ship": 'SHIPS = "SELECT id FROM ships"',
    "ropes": 'KNOTS = "SELECT id FROM ships"',
    "pier": 'ALL = "SELECT 1 FROM ships, agents.hulls"',
}


def _harbour(
    root: Path,
    code: dict[str, str] | None = None,
    *,
    in_the_code: list[str] | None = None,
    as_sent: list[str] | None = None,
) -> Path:
    for name, source in {**HARBOUR, **(code or {})}.items():
        path = root / "app" / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    (root / "crossings-agents.toml").write_text(
        'agents = ["app.tugs", "app.tugs.*"]\n'
        'calls = ["app.tugs.horn"]\n'
        'shared = ["app.ropes"]\n'
        'wiring = ["app", "app.pier"]\n'
        "[exceptions]\n"
        "[queries]\n"
        f"in_the_code = {json.dumps(in_the_code or [])}\n"
        f"as_sent = {json.dumps(as_sent or [])}\n"
    )
    return root


def _faults(root: Path, capsys: pytest.CaptureFixture[str]) -> list[str]:
    assert main(root, TABLES) == 1
    return capsys.readouterr().out.splitlines()


def test_the_repos_own_code_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main() == 0, capsys.readouterr().out


def test_each_side_names_its_own_and_wiring_both(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_harbour(tmp_path), TABLES) == 0
    assert capsys.readouterr().out == (
        "crossings-agents.toml: no text names a table across the line but the 0 "
        "exceptions, and the line guard lets 0 functions be.\n"
    )


@pytest.mark.parametrize(
    ("module", "source", "crossing"),
    [
        pytest.param(
            "berths/ship",
            'HULLS = "SELECT id FROM agents.hulls"',
            "app.berths.ship (outside Agents' side) names the table agents.hulls "
            "(Agents')",
            id="the rest's to Agents'",
        ),
        pytest.param(
            "tugs/engine",
            'SHIPS = "SELECT id FROM ships"',
            "app.tugs.engine (Agents') names the table ships (outside Agents' side)",
            id="Agents' to the rest's",
        ),
        pytest.param(
            "tugs/horn",
            'SHIPS = "SELECT id FROM ships"',
            "app.tugs.horn (Agents' calls) names the table ships (outside Agents' "
            "side)",
            id="Agents' calls to the rest's",
        ),
        pytest.param(
            "ropes",
            'HULLS = "SELECT id FROM agents.hulls"',
            "app.ropes (shared by the two) names the table agents.hulls (Agents')",
            id="shared to Agents'",
        ),
    ],
)
def test_a_crossing_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    module: str,
    source: str,
    crossing: str,
) -> None:
    [fault] = _faults(_harbour(tmp_path, {module: source}), capsys)
    assert fault.startswith(f"app/{module}.py:1: {crossing} in a text. ")
    assert "a new crossing is not added" in fault


@pytest.mark.parametrize(
    ("source", "line"),
    [
        pytest.param('text("select id from ships")', 1, id="in lower case"),
        pytest.param('text("UPDATE public.ships SET id = 1")', 1, id="with its schema"),
        pytest.param('text("SELECT 1 "\n    "FROM ships")', 1, id="in two pieces"),
        pytest.param('text("SELECT 1 FROM " + "ships")', 1, id="added up"),
        pytest.param('text(f"SELECT {what} FROM ships")', 1, id="in an f-string"),
        pytest.param("f\"{text('SELECT 1 FROM ships')}\"", 1, id="within an f-string"),
        pytest.param('what + text("DELETE FROM ships")', 1, id="within a sum"),
        pytest.param('\n\nX = """SELECT 1\n FROM ships"""', 3, id="over several lines"),
        pytest.param('ForeignKey("ships.id")', 1, id="a key"),
        pytest.param('ForeignKeyConstraint(["ship"], ["ships.id"])', 1, id="a list's"),
    ],
)
def test_a_text_is_read_however_it_is_put_together(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str, line: int
) -> None:
    [fault] = _faults(_harbour(tmp_path, {"tugs/engine": source}), capsys)
    assert fault.startswith(f"app/tugs/engine.py:{line}: app.tugs.engine (Agents') ")


@pytest.mark.parametrize(
    "source", ['ForeignKey("agents.hulls.id")', 'metadata.tables["agents.hulls"]']
)
def test_a_key_to_agents_or_its_table_by_name_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str
) -> None:
    [fault] = _faults(_harbour(tmp_path, {"berths/ship": source}), capsys)
    assert "names the table agents.hulls (Agents')" in fault


@pytest.mark.parametrize(
    "source",
    [
        pytest.param('"""Taken from ships."""', id="what documents a module"),
        pytest.param('X = 1\n"""Taken from ships."""', id="what documents a name"),
        pytest.param('X = "the ships"', id="a word that is a table's name"),
        pytest.param('X = "ships.mast"', id="a name that is no column's"),
        pytest.param('X = "/ships"', id="an address"),
    ],
)
def test_what_names_no_table_is_let_be(tmp_path: Path, source: str) -> None:
    assert main(_harbour(tmp_path, {"tugs/engine": source}), TABLES) == 0


def test_a_listed_crossing_is_let_be_and_goes_with_its_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listed = ["app.tugs.engine -> ships"]
    code = {"tugs/engine": 'SHIPS = "SELECT id FROM ships"'}
    assert main(_harbour(tmp_path, code, in_the_code=listed), TABLES) == 0

    capsys.readouterr()
    assert _faults(_harbour(tmp_path, in_the_code=listed), capsys) == [
        f'crossings-agents.toml:7: "{listed[0]}" is no crossing of the code under '
        "`in_the_code`. Take the exception out."
    ]
    assert _faults(_harbour(tmp_path, code, in_the_code=listed * 2), capsys) == [
        f'crossings-agents.toml:7: "{listed[0]}" is listed 2 times. Leave it there once.'
    ]


def test_whom_the_line_guard_lets_be_is_in_the_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    there = "app/tugs/engine.py:Engine.run"
    assert main(_harbour(tmp_path, as_sent=[there]), TABLES) == 0

    capsys.readouterr()
    gone = "app/tugs/engine.py:Engine.stop"
    assert _faults(_harbour(tmp_path, as_sent=[there, gone]), capsys) == [
        f'crossings-agents.toml:8: "{gone}" under `as_sent` is no function of app/. '
        "Take the exception out, or correct it."
    ]
