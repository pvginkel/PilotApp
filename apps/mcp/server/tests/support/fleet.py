"""What there is in Pilot for the tools to read: the invented fleet, and what a test makes
beside it. All of it is made over HTTP, by Projects' own testing addresses."""

import base64
import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

import httpx

from tests.support.pair import CONTROLLER_TOKEN, RunningProjects
from tests.support.serving import wait_until

STORE = "the-store-5d2c1b"
"""The environment that Pilot's own sessions run in."""

HARBOUR = "example-harbour-7f3e2d"
"""The environment of a project's own session, where a project is made with one. That
session adds its items and their attachments."""

WORKSHOP = "The workshop"
"""What each environment is called that a work item of a test's runs in."""

_BOTH = {"recipe-box": "Recipe box", "bike-log": "Bike log"}

SCENARIOS = {
    "supper": {"recipe-box": "Recipe box"},
    "tally": _BOTH,
    "weeks": _BOTH,
}
"""The parts of the invented fleet, each with the projects that Pilot's own work in it is
on, by what the part calls them and by their names here."""

_TESTING = "/api/projects/testing"
_SCREENS = "/api/projects/ui"


class MadeProject(NamedTuple):
    id: str
    folder: str


class ClaudeSession:
    """A session of Claude Code's that Pilot runs, by its environment and its name there."""

    def __init__(self, fleet: "Fleet", environment: str, name: str) -> None:
        self._fleet = fleet
        self.environment = environment
        self.name = name
        self._conversation = str(uuid.uuid4())

    def was_told(self) -> list[str]:
        """Every message that it got, in order."""
        told: list[str] = self._fleet.fake(
            "session-prompts", env_id=self.environment, name=self.name
        )
        return told

    def writes(self, text: str) -> None:
        """It writes a text in its turn."""
        content = [{"type": "text", "text": text}]
        self._prints(
            type="assistant", message={"role": "assistant", "content": content}
        )

    def finishes(self, says: str = "", outcome: str = "success") -> None:
        """Its turn is over."""
        self._fleet.fake(
            "finish",
            env_id=self.environment,
            name=self.name,
            outcome=outcome,
            result=says,
        )

    def _prints(self, **line: Any) -> None:
        """Its `claude` prints a line."""
        line |= {"session_id": self._conversation, "uuid": str(uuid.uuid4())}
        self._fleet.fake(
            "play",
            env_id=self.environment,
            name=self.name,
            lines=[json.dumps(line)],
        )


class Run(ClaudeSession):
    """A work item of a test's, in an environment of its own, and what its session does
    there."""

    def __init__(self, fleet: "Fleet", project: MadeProject, title: str) -> None:
        super().__init__(fleet, f"example-{uuid.uuid4().hex[:8]}", "claude-1")
        self._project = project
        fleet.environment(self.environment, WORKSHOP)
        self.id: str = fleet.make(
            f"projects/{project.id}/work",
            environment=self.environment,
            title=title,
            brief="Do it, and say how it went.",
            cwd="/work/Example",
        )["id"]

    @property
    def number(self) -> int:
        number: int = self._line()["seq"]
        return number

    def status(self) -> dict[str, Any]:
        """How it stands, as Ada's screen has it."""
        status: dict[str, Any] = self._line()["work"]
        return status

    def begun(self) -> "Run":
        """It, once its session works on its brief."""
        wait_until(lambda: self.status()["state"] == "running", "it runs")
        return self

    def cut_off(self) -> "Run":
        """It, once its turn stopped halfway and Pilot is to carry it on."""
        wait_until(lambda: self.status()["nudge_owed"], "Pilot is to carry it on")
        return self

    def takes(self, *steps: dict[str, Any]) -> None:
        """Lists its steps, in place of those that it listed before. The time that a step
        still takes comes from all the steps of its kind, those of other tests too: so a
        test that gives one a kind gives it one that no other test has."""
        self._fleet.make(f"items/{self.id}/progress", steps=list(steps))

    def hands_in(self, text: str) -> None:
        """Registers a document that it wrote."""
        path = f"/work/Example/docs/{uuid.uuid4().hex[:8]}.md"
        self._fleet.fake("put-file", env_id=self.environment, path=path, content=text)
        self._fleet.make(f"items/{self.id}/registrations", path=path)

    def ends(self, says: str = "It is done.", outcome: str = "success") -> None:
        """Its turn ends with these last words."""
        # What it hands in is never read without a line of its conversation.
        self.writes(says)
        self.finishes(says, outcome)

    def is_refused_by_claude(self) -> None:
        """Its turn dies, since the subscription's quota is used up."""
        says = "You've hit your weekly limit"
        self._prints(type="result", is_error=True, api_error_status=429, result=says)
        self.finishes(says, "error")

    def _line(self) -> dict[str, Any]:
        """It, as the timeline of its project has it."""
        [line] = [
            each
            for each in self._fleet.timeline(self._project)
            if each["id"] == self.id
        ]
        return line


class Fleet:
    """Projects with the invented fleet in it. A test makes projects of its own here, and
    leaves the others as they are."""

    def __init__(self, projects: RunningProjects) -> None:
        self._ada = projects.as_person("ada")
        self.fake("add-environment", env_id=STORE, status="running")
        self._store_has("/work/PilotProjects/CLAUDE.md")
        self.make("environments", id=STORE, name="The store", store=True)
        self.environment(HARBOUR, "The harbour")
        self.scenarios = {
            scenario: {called: self.project(name=name) for called, name in on.items()}
            for scenario, on in SCENARIOS.items()
        }
        """The projects of each part of the invented fleet, by what the part calls
        them."""
        for scenario, theirs in self.scenarios.items():
            ids = {called: project.id for called, project in theirs.items()}
            self.make("scenarios", scenario=scenario, projects=ids)
        self.make("walks")

    def close(self) -> None:
        self._ada.close()

    def project(self, **given: Any) -> MadeProject:
        """A project, open and Ada's but for what is given."""
        made = self.make("projects", **{"members": ["ada"]} | given)
        return MadeProject(made["id"], made["folder"])

    def project_in_store(self, **given: Any) -> MadeProject:
        """One that Pilot's own sessions can work on."""
        project = self.project(**given)
        self.store_has_folder_of(project)
        return project

    def store_has_folder_of(self, project: MadeProject) -> None:
        """Puts a project's folder into the store. No session of Pilot's own begins on the
        project before that."""
        self._store_has(f"/work/Projects/{project.folder}/project.md")

    def folder_of(self, files: dict[str, bytes]) -> str:
        """A folder that has these files, by its path from the root of the projects'
        files: attachments of a project of its own."""
        project = self.project(open_items=1, environment_id=HARBOUR)
        item = self.timeline(project)[-1]["id"]
        attached = [
            {
                "filename": name,
                "title": name,
                "content_type": "application/octet-stream",
                "content": base64.b64encode(content).decode(),
            }
            for name, content in files.items()
        ]
        batch = self.make(f"items/{item}/attachments", files=attached)["batch"]
        return f"{project.folder}/attachments/{batch}"

    def work(self, project: MadeProject, title: str) -> Run:
        """A work item of a project's, which begins as soon as Pilot lets it."""
        return Run(self, project, title)

    def environment(self, its_id: str, name: str) -> None:
        """An environment that is up, by the name that Pilot calls it."""
        self.fake("add-environment", env_id=its_id, name=name, status="running")
        self.make("environments", id=its_id, name=name)

    def pilot_reads_what_is_handed_in(self, project: MadeProject) -> None:
        """Pilot's own session in the store goes over what a run of the project's handed
        in, which is a person's from then on. The run has to be over."""
        self.store_has_folder_of(project)
        self.pilot_on(project).finishes()

    def pilot_on(self, project: MadeProject) -> ClaudeSession:
        """Pilot's own session in the store that is at work on a project, once there is
        one."""

        def at_it() -> list[ClaudeSession]:
            return [
                session
                for session in self._at_work_in_store()
                if any(project.folder in message for message in session.was_told())
            ]

        wait_until(lambda: at_it() != [], "Pilot is at work on it")
        [session] = at_it()
        return session

    @contextmanager
    def store_out_of_reach(self) -> Iterator[None]:
        """For the block KubeCoder doesn't get through to the store, so that no message
        gets to a session there."""
        self.fake("unreachable", env_id=STORE)
        try:
            yield
        finally:
            self.fake("unreachable", env_id=STORE, on=False)

    @contextmanager
    def kubecoder_out_of_reach(self) -> Iterator[None]:
        """For the block KubeCoder answers nobody."""
        self.fake("outage", answer="ingress")
        try:
            yield
        finally:
            self.fake("outage", on=False)

    def timeline(self, project: MadeProject) -> list[dict[str, Any]]:
        """A project's items, as Ada's screen has them."""
        answer = self._ada.get(f"{_SCREENS}/projects/{project.id}/timeline")
        items: list[dict[str, Any]] = answer.raise_for_status().json()["items"]
        return items

    def stop(self, run: Run) -> None:
        """Ada stops a work item."""
        self._post(f"{_SCREENS}/sessions/{run.id}/stop", {})

    def read(self, notice: str) -> None:
        """Ada says that she has read a notice, by its id."""
        self._post(f"{_SCREENS}/items/{notice}/read", {})

    def _store_has(self, path: str) -> None:
        self.fake("put-file", env_id=STORE, path=path, content="# Invented\n")

    def _at_work_in_store(self) -> list[ClaudeSession]:
        """Pilot's own sessions that are at work."""
        answer = self._ada.get(
            f"{_TESTING}/controller/environments/{STORE}/sessions",
            headers={"Authorization": f"Bearer {CONTROLLER_TOKEN}"},
        )
        sessions = answer.raise_for_status().json()["sessions"]
        return [
            ClaudeSession(self, STORE, each["name"])
            for each in sessions
            if each["working"]
        ]

    def make(self, what: str, **given: Any) -> dict[str, Any]:
        answer = self._post(f"{_TESTING}/{what}", given)
        made: dict[str, Any] = answer.json()
        return made

    def fake(self, verb: str, **given: Any) -> Any:
        """Has the KubeCoder that Projects serves itself do something, and gives what it
        answers, if anything."""
        answer = self._post(f"{_TESTING}/controller/fake/{verb}", given)
        return answer.json() if answer.content else None

    def _post(self, address: str, given: dict[str, Any]) -> httpx.Response:
        answer = self._ada.post(address, json=given)
        assert answer.is_success, f"{address}: {answer.status_code} {answer.text}"
        return answer
