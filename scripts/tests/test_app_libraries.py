"""Which libraries an app uses, as `scripts/app_libraries.py` reads it from the files
of an invented repository's projects, with lock files that uv makes."""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from scripts.tests.planted import lock, plant, python, typescript
from scripts.tests.support import load

TOP_LEVEL = {
    "libs/python/ropes",
    "libs/python/threads",
    "libs/react/canvas",
    "libs/react/sails",
}
OF_THE_HARBOUR = {"apps/harbour/libs/python/tides", "apps/harbour/libs/react/flags"}


@pytest.fixture
def libraries(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load("app_libraries", monkeypatch)


@pytest.fixture
def used(libraries: ModuleType, tmp_path: Path) -> Callable[..., set[str]]:
    """The libraries that an app of the invented repository uses."""

    def read(app: str, files: dict[str, str] | None = None, *locks: str) -> set[str]:
        root = plant(tmp_path, files)
        for project in locks:
            lock(root, project)
        found: set[str] = libraries.Repository(root).libraries_used(app)
        return found

    return read


def test_the_apps_and_the_libraries_are_known_by_their_folders(
    libraries: ModuleType, tmp_path: Path
) -> None:
    inside = "libs/react/sails/examples/package.json"
    repository = libraries.Repository(plant(tmp_path, {inside: typescript("race")}))

    # A package in a backend is the backend's, and one in a library the library's.
    assert repository.apps == ["harbour", "market"]
    assert set(repository.libraries) == TOP_LEVEL | OF_THE_HARBOUR | {
        "libs/python/lanterns",
        "libs/react/buoys",
    }
    assert repository.library_of(inside) == "libs/react/sails"


def test_an_app_uses_what_its_projects_name_and_what_those_libraries_name(
    used: Callable[..., set[str]],
) -> None:
    locks = ("apps/market/backend",)

    # From another app's libs/ and from the top-level ones, in Python and in React.
    assert used("market", {}, *locks) == TOP_LEVEL | OF_THE_HARBOUR


def test_an_apps_own_libraries_are_among_its_projects(
    used: Callable[..., set[str]],
) -> None:
    # Neither its backend nor its frontend uses the twine that its own library does.
    twine = "../../../../../libs/python/twine"
    files = {
        "libs/python/twine/pyproject.toml": python("twine"),
        "apps/harbour/libs/python/tides/pyproject.toml": python(
            "tides", {"twine": twine}
        ),
    }

    assert used("harbour", files) == TOP_LEVEL | {"libs/python/twine"}


@pytest.mark.parametrize("locks", [(), ("apps/market/backend",)])
def test_what_only_a_librarys_own_development_takes_is_not_used_with_it(
    used: Callable[..., set[str]], locks: tuple[str, ...]
) -> None:
    taken = used("market", {}, *locks)

    assert not taken & {"libs/python/lanterns", "libs/react/buoys"}


def test_what_an_apps_own_development_takes_is_used(
    used: Callable[..., set[str]],
) -> None:
    files = {
        "apps/harbour/watch/pyproject.toml": python(
            "harbour-watch", {}, {"lanterns": "../../../libs/python/lanterns"}
        ),
        "apps/harbour/frontend/package.json": typescript(
            "harbour", {}, {"buoys": "file:../../../libs/react/buoys"}
        ),
    }

    assert {"libs/python/lanterns", "libs/react/buoys"} <= used("harbour", files)


def test_the_lock_file_says_where_a_library_is_that_another_one_leads_to(
    libraries: ModuleType, tmp_path: Path
) -> None:
    manifest = "apps/harbour/backend/pyproject.toml"
    ropes = "../../../libs/python/ropes"
    root = plant(
        tmp_path, {manifest: python("harbour", {"ropes": ropes, "Threads": ""})}
    )
    before = libraries.Repository(root).dependencies(manifest)
    lock(root, "apps/harbour/backend")

    after = libraries.Repository(root).dependencies(manifest)

    assert before == [("ropes", "libs/python/ropes")]
    assert after == [*before, ("threads", "libs/python/threads")]


def test_a_library_that_the_lock_file_alone_has_is_used(
    used: Callable[..., set[str]], tmp_path: Path
) -> None:
    manifest = "libs/python/ropes/pyproject.toml"
    used("market", {}, "apps/market/backend")
    without = {manifest: python("ropes")}

    # Its lock file has threads through ropes, which no longer names it.
    assert "libs/python/threads" in used("market", without)
    (tmp_path / "apps/market/backend/uv.lock").unlink()
    assert "libs/python/threads" not in used("market", without)


@pytest.mark.parametrize(
    "path",
    ["file:../../../libs/react/buoys", "link:../../../libs/react/buoys"]
    + ["portal:../../../libs/react/buoys", "../../../libs/react/buoys"],
)
def test_a_react_library_is_named_by_any_kind_of_path(
    used: Callable[..., set[str]], path: str
) -> None:
    manifest = typescript("market", {"buoys": path})

    assert "libs/react/buoys" in used(
        "market", {"apps/market/frontend/package.json": manifest}
    )


def test_a_file_that_git_ignores_is_no_project(
    libraries: ModuleType, tmp_path: Path
) -> None:
    installed = "apps/market/frontend/node_modules/sails/package.json"
    root = plant(tmp_path, {installed: "{}", ".gitignore": "node_modules/\n"})

    assert installed not in libraries.Repository(root).manifests
