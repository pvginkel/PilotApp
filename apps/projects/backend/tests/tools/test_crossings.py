"""The check on the imports across the two lines through the app
(`tools/crossings.py`), on an invented app: a harbour whose gauges are the
dashboard's, whose tugs are Agents' and whose berths are neither's, with the ropes
that all use and the quay that puts them together. A crossing is refused in each
direction however it is written, and let be where it is listed; an exception the
code does not need and a list that does not fit the modules are refused; the horn
is all of the tugs' that the rest may import; and the repo's own code passes with
its own lists."""

from pathlib import Path

import pytest

from tools.crossings import AGENTS, DASHBOARD, Line, main

HARBOUR = {
    "__init__": "",
    "gauges/__init__": "",
    "gauges/tide": "class Tide: ...",
    "gauges/wind": "class Wind: ...",
    "berths/__init__": "",
    "berths/ship": "class Ship: ...",
    "berths/crew": "class Crew: ...",
    "tugs/__init__": "",
    "tugs/engine": "from app.ropes import Rope\nclass Engine: ...",
    # Agents' calls may import the rest of its side.
    "tugs/horn": "from app.tugs.engine import Engine\nclass Horn: ...",
    # Shared code may import the main app's.
    "ropes": "from app.berths.ship import Ship\nclass Rope: ...",
    # Wiring may import both: a package that hands on each side's names, and a module.
    "quay/__init__": "from app.gauges.tide import Tide\nfrom app.berths.ship import Ship",
    "pier": (
        "from app.gauges.wind import Wind\nfrom app.berths.crew import Crew\n"
        "from app.tugs.engine import Engine"
    ),
}
GAUGES = ["app.gauges", "app.gauges.*"]
TUGS = ["app.tugs", "app.tugs.*"]
HORN = ["app.tugs.horn"]
SHARED = ["app.ropes"]
WIRING = ["app", "app.quay", "app.pier"]

TIDE_FROM_CREW = "app.berths.crew -> app.gauges.tide"
SHIP_FROM_WIND = "app.gauges.wind -> app.berths.ship"
TIDE_FROM_ROPES = "app.ropes -> app.gauges.tide"


def _harbour(
    root: Path,
    code: dict[str, str] | None = None,
    *,
    dashboard: list[str] = GAUGES,
    shared: list[str] = SHARED,
    main_imports: list[str] | None = None,
    dashboard_imports: list[str] | None = None,
    shared_imports: list[str] | None = None,
    outside_imports: list[str] | None = None,
) -> Path:
    for name, source in {**HARBOUR, **(code or {})}.items():
        path = root / "app" / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)

    def entries(names: list[str] | None) -> str:
        return "".join(f'\n    "{name}",' for name in names or []) + "\n"

    (root / "crossings.toml").write_text(
        f"dashboard = [{entries(dashboard)}]\n"
        f"shared = [{entries(shared)}]\n"
        f"wiring = [{entries(WIRING)}]\n"
        "[exceptions]\n"
        f"main_imports_dashboard = [{entries(main_imports)}]\n"
        f"dashboard_imports_main = [{entries(dashboard_imports)}]\n"
        f"shared_imports_dashboard = [{entries(shared_imports)}]\n"
    )
    (root / "crossings-agents.toml").write_text(
        f"agents = [{entries(TUGS)}]\n"
        f"calls = [{entries(HORN)}]\n"
        f"shared = [{entries(SHARED)}]\n"
        f"wiring = [{entries(WIRING)}]\n"
        "[exceptions]\n"
        f"outside_imports_agents = [{entries(outside_imports)}]\n"
    )
    return root


def _refused(
    root: Path, capsys: pytest.CaptureFixture[str], line: Line = DASHBOARD
) -> list[str]:
    assert main(root, [line]) == 1
    return capsys.readouterr().out.splitlines()


def test_the_repos_own_code_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main() == 0, capsys.readouterr().out


def test_wiring_and_shared_code_import_the_main_app_freely(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_harbour(tmp_path)) == 0
    assert capsys.readouterr().out == (
        "crossings.toml: no crossing but the 0 exceptions. Modules: 6 the main app's, "
        "3 the dashboard's, 1 shared by the two, 3 wiring.\n"
        "crossings-agents.toml: no crossing but the 0 exceptions. Modules: 6 outside "
        "Agents' side, 2 Agents', 1 Agents' calls, 1 shared by the two, 3 wiring.\n"
    )


def test_a_crossing_of_either_line_is_refused_beside_the_others(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = {
        "berths/crew": "from app.gauges.tide import Tide",
        "berths/ship": "from app.tugs.engine import Engine",
    }
    assert main(_harbour(tmp_path, code)) == 1
    of_the_gauges, of_the_tugs = capsys.readouterr().out.splitlines()
    assert of_the_gauges.startswith("app/berths/crew.py:1: ")
    assert of_the_tugs.startswith("app/berths/ship.py:1: ")

    assert main(_harbour(tmp_path, {**code, "berths/ship": ""})) == 1
    assert capsys.readouterr().out.splitlines()[0] == of_the_gauges
    assert main(_harbour(tmp_path, {**code, "berths/crew": ""})) == 1
    assert capsys.readouterr().out.splitlines()[1] == of_the_tugs


@pytest.mark.parametrize(
    ("importer", "source", "line", "crossing"),
    [
        pytest.param(
            "berths/crew",
            "import os\nfrom app.gauges.tide import Tide",
            2,
            "app.berths.crew (the main app's) imports app.gauges.tide (the dashboard's)",
            id="the main app's to the dashboard's",
        ),
        pytest.param(
            "gauges/wind",
            "from app.berths.ship import Ship",
            1,
            "app.gauges.wind (the dashboard's) imports app.berths.ship (the main app's)",
            id="the dashboard's to the main app's",
        ),
        pytest.param(
            "ropes",
            "from app.gauges.tide import Tide",
            1,
            "app.ropes (shared by the two) imports app.gauges.tide (the dashboard's)",
            id="shared to the dashboard's",
        ),
    ],
)
def test_a_crossing_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    importer: str,
    source: str,
    line: int,
    crossing: str,
) -> None:
    [fault] = _refused(_harbour(tmp_path, {importer: source}), capsys)
    assert fault.startswith(f"app/{importer}.py:{line}: {crossing}. ")
    assert "do not import each other" in fault
    assert "say whose it is in crossings.toml" in fault
    assert "a new crossing is not added" in fault


@pytest.mark.parametrize(
    ("source", "line"),
    [
        pytest.param("import app.gauges.tide", 1, id="a module whole"),
        pytest.param("from app.gauges import tide", 1, id="a module of a package"),
        pytest.param("from app.gauges.tide import *", 1, id="a star"),
        pytest.param("from ..gauges.tide import Tide", 1, id="relative"),
        pytest.param("from ..gauges import tide", 1, id="relative, a module"),
        pytest.param(
            "def sail():\n    from app.gauges.tide import Tide", 2, id="in a function"
        ),
        pytest.param(
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n    from app.gauges.tide import Tide",
            3,
            id="under TYPE_CHECKING",
        ),
        pytest.param("from app.quay import Tide", 1, id="a name a package hands on"),
        pytest.param("from app.quay import Tide as T", 1, id="under a name of its own"),
        pytest.param("from app.quay import *", 1, id="a star from a package"),
        pytest.param(
            "from app import quay\nquay.Tide", 2, id="a name read off a package"
        ),
        pytest.param(
            "import app.quay\napp.quay.Tide", 2, id="read off a package by its path"
        ),
        pytest.param(
            "import app.quay as q\nq.Tide", 2, id="read off a package renamed"
        ),
    ],
)
def test_an_import_is_seen_however_it_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str, line: int
) -> None:
    [fault] = _refused(_harbour(tmp_path, {"berths/crew": source}), capsys)
    assert fault.startswith(
        f"app/berths/crew.py:{line}: app.berths.crew (the main app's) imports "
        "app.gauges.tide (the dashboard's)."
    )


@pytest.mark.parametrize(
    "handing_on",
    [
        pytest.param("from app.quay import Tide", id="by its name"),
        pytest.param("from app.gauges.tide import *", id="by a star"),
    ],
)
def test_a_name_is_followed_through_package_after_package(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], handing_on: str
) -> None:
    code = {
        "berths/__init__": handing_on,
        "berths/crew": "from app.berths import Tide",
    }
    listed = ["app.berths -> app.gauges.tide"]
    [fault] = _refused(_harbour(tmp_path, code, main_imports=listed), capsys)
    assert fault.startswith("app/berths/crew.py:1: app.berths.crew ")


def test_a_package_hands_on_a_sides_name_to_that_side(tmp_path: Path) -> None:
    code = {
        "berths/crew": "from app import quay\nfrom app.quay import Ship\nquay.Ship",
        "gauges/wind": "from app.quay import Tide",
    }
    assert main(_harbour(tmp_path, code)) == 0


def test_a_listed_crossing_is_let_be(tmp_path: Path) -> None:
    code = {
        "berths/crew": "from app.gauges.tide import Tide",
        "gauges/wind": "from app.berths.ship import Ship",
        "ropes": "from app.gauges.tide import Tide",
    }
    root = _harbour(
        tmp_path,
        code,
        main_imports=[TIDE_FROM_CREW],
        dashboard_imports=[SHIP_FROM_WIND],
        shared_imports=[TIDE_FROM_ROPES],
    )
    assert main(root) == 0


@pytest.mark.parametrize(
    ("lists", "fault"),
    [
        pytest.param(
            {"main_imports": [TIDE_FROM_CREW], "dashboard_imports": [SHIP_FROM_WIND]},
            f'crossings.toml:18: "{SHIP_FROM_WIND}" is no crossing of the code under '
            "`dashboard_imports_main`. Take the exception out.",
            id="an exception whose import is gone",
        ),
        pytest.param(
            {
                "main_imports": [
                    TIDE_FROM_CREW,
                    "app.berths.crew -> app.berths.ship",
                ]
            },
            'crossings.toml:16: "app.berths.crew -> app.berths.ship" is no crossing of '
            "the code under `main_imports_dashboard`. Take the exception out.",
            id="an exception for an import on one side",
        ),
        pytest.param(
            {"main_imports": [TIDE_FROM_CREW], "shared_imports": [TIDE_FROM_CREW]},
            f'crossings.toml:20: "{TIDE_FROM_CREW}" is no crossing of the code under '
            "`shared_imports_dashboard`. Take the exception out.",
            id="an exception in another direction's list",
        ),
        pytest.param(
            {"main_imports": [TIDE_FROM_CREW, TIDE_FROM_CREW]},
            f'crossings.toml:16: "{TIDE_FROM_CREW}" is listed 2 times under '
            "`main_imports_dashboard`. Leave it there once.",
            id="an exception listed twice",
        ),
        pytest.param(
            {"dashboard": [*GAUGES, "app.buoy*"]},
            'crossings.toml:4: "app.buoy*" under `dashboard` matches no module of app/. '
            "Correct it or take it out.",
            id="a name that matches no module",
        ),
        pytest.param(
            {"shared": [*SHARED, "app.gauges.wind"]},
            "crossings.toml:7: app.gauges.wind is claimed by more than one list, "
            "`dashboard` and `shared`. A module is in one list.",
            id="a module two lists claim",
        ),
    ],
)
def test_a_list_that_does_not_fit_the_code_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    lists: dict[str, list[str]],
    fault: str,
) -> None:
    code = {
        "berths/crew": "from app.berths.ship import Ship\nfrom app.gauges.tide import Tide"
    }
    assert _refused(_harbour(tmp_path, code, **lists), capsys) == [fault]


@pytest.mark.parametrize(
    ("importer", "source", "crossing"),
    [
        pytest.param(
            "berths/crew",
            "from app.tugs.engine import Engine",
            "app.berths.crew (outside Agents' side) imports app.tugs.engine (Agents')",
            id="the main app's to Agents'",
        ),
        pytest.param(
            "gauges/wind",
            "from app.tugs.engine import Engine",
            "app.gauges.wind (outside Agents' side) imports app.tugs.engine (Agents')",
            id="the dashboard's to Agents'",
        ),
        pytest.param(
            "tugs/engine",
            "from app.berths.ship import Ship",
            "app.tugs.engine (Agents') imports app.berths.ship (outside Agents' side)",
            id="Agents' to the main app's",
        ),
        pytest.param(
            "tugs/engine",
            "from app.gauges.tide import Tide",
            "app.tugs.engine (Agents') imports app.gauges.tide (outside Agents' side)",
            id="Agents' to the dashboard's",
        ),
        pytest.param(
            "tugs/engine",
            "from app.quay import Ship",
            "app.tugs.engine (Agents') imports app.berths.ship (outside Agents' side)",
            id="Agents' to a name that wiring hands on",
        ),
        pytest.param(
            "tugs/horn",
            "from app.berths.ship import Ship",
            "app.tugs.horn (Agents' calls) imports app.berths.ship (outside Agents' "
            "side)",
            id="Agents' calls to the main app's",
        ),
        pytest.param(
            "ropes",
            "from app.tugs.engine import Engine\nclass Rope: ...",
            "app.ropes (shared by the two) imports app.tugs.engine (Agents')",
            id="shared to Agents'",
        ),
        pytest.param(
            "ropes",
            "from app.tugs.horn import Horn\nclass Rope: ...",
            "app.ropes (shared by the two) imports app.tugs.horn (Agents' calls)",
            id="shared to Agents' calls",
        ),
    ],
)
def test_a_crossing_of_agents_line_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    importer: str,
    source: str,
    crossing: str,
) -> None:
    root = _harbour(tmp_path, {importer: source})
    [fault] = _refused(root, capsys, AGENTS)
    assert fault.startswith(f"app/{importer}.py:1: {crossing}. ")
    assert "imports nothing of it but its calls" in fault
    assert "say whose it is in crossings-agents.toml" in fault
    assert "a new crossing is not added" in fault


def test_the_rest_imports_agents_calls_freely(tmp_path: Path) -> None:
    code = {
        "berths/crew": "from app.tugs.horn import Horn",
        "gauges/wind": "from app.tugs import horn\nhorn.Horn",
    }
    assert main(_harbour(tmp_path, code), [AGENTS]) == 0


def test_a_listed_crossing_of_agents_line_is_let_be_and_goes_with_its_import(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listed = ["app.berths.crew -> app.tugs.engine"]
    code = {"berths/crew": "from app.tugs.engine import Engine"}
    assert main(_harbour(tmp_path, code, outside_imports=listed), [AGENTS]) == 0

    root = _harbour(tmp_path, {"berths/crew": ""}, outside_imports=listed)
    capsys.readouterr()
    assert _refused(root, capsys, AGENTS) == [
        f'crossings-agents.toml:18: "{listed[0]}" is no crossing of the code under '
        "`outside_imports_agents`. Take the exception out."
    ]
