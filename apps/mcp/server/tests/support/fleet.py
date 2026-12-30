"""What there is in Pilot for the tools to read: the invented fleet, and what a test makes
beside it. All of it is made over HTTP, by Projects' own testing addresses."""

from typing import Any, NamedTuple

import httpx

from tests.support.pair import RunningProjects

STORE = "the-store-5d2c1b"
"""The environment that Pilot's own sessions run in."""

_BOTH = {"recipe-box": "Recipe box", "bike-log": "Bike log"}

SCENARIOS = {
    "supper": {"recipe-box": "Recipe box"},
    "tally": _BOTH,
    "weeks": _BOTH,
}
"""The parts of the invented fleet, each with the projects that Pilot's own work in it is
on, by what the part calls them and by their names here."""

_TESTING = "/api/projects/testing"


class MadeProject(NamedTuple):
    id: str
    folder: str


class Fleet:
    """Projects with the invented fleet in it. A test makes projects of its own here, and
    leaves the others as they are."""

    def __init__(self, projects: RunningProjects) -> None:
        self._ada = projects.as_person("ada")
        self._fake("add-environment", env_id=STORE, status="running")
        self._make("environments", id=STORE, name="The store", store=True)
        for scenario, its_own in SCENARIOS.items():
            on = {
                called: self.project(name=name).id for called, name in its_own.items()
            }
            self._make("scenarios", scenario=scenario, projects=on)
        self._make("walks")

    def close(self) -> None:
        self._ada.close()

    def project(self, **given: Any) -> MadeProject:
        """A project, open and Ada's but for what is given."""
        made = self._make("projects", **{"members": ["ada"]} | given)
        return MadeProject(made["id"], made["folder"])

    def _make(self, what: str, **given: Any) -> dict[str, Any]:
        answer = self._post(f"{_TESTING}/{what}", given)
        made: dict[str, Any] = answer.json()
        return made

    def _fake(self, verb: str, **given: Any) -> None:
        """Has the KubeCoder that Projects serves itself do something."""
        self._post(f"{_TESTING}/controller/fake/{verb}", given)

    def _post(self, address: str, given: dict[str, Any]) -> httpx.Response:
        answer = self._ada.post(address, json=given)
        assert answer.is_success, f"{address}: {answer.status_code} {answer.text}"
        return answer
