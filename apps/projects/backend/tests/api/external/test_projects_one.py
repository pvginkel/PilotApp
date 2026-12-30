"""One project as a service reads it, beside what the old routes and the old set of tools
say of the same record."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app import models
from app.database import scoped_session
from app.models import Environment, Item, ProgressStep, Project, Turn, User
from app.models.reference import (
    ProgressState,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from pilot_mcp.api import PilotProjectsApi
from pilot_mcp.api_projects import Eta, PlanProgress, ProjectHead, RunningWork
from tests.api.external.support import (
    NOBODY,
    answer_of,
    answered,
    old_tools,
    refused,
    sentence,
)
from tests.api.projects.support import BASE_URL, _adopted, _make, _running
from tests.conftest_infrastructure import wait_for_the_sign_in_check
from tests.support.core import OwnCore, RunningCore
from tests.support.estimates import listed, timed
from tests.support.people import put_person
from tests.support.working_on import AT, Camp

PROJECT = "/api/projects/project"
WORK_ITEM = "/api/projects/work-item"

OLD_HEAD = "/api/projects/projects/head"

ADA = AuthContext(subject="subject-ada", roles={"editor"})
"""The `person` fixture, signed in."""

PLAN = [
    {"id": "poles", "title": "Buy the poles", "status": "done"},
    {
        "id": "ropes",
        "title": "Tie the ropes",
        "status": "in_progress",
        "notes": [
            {
                "id": "knots",
                "summary": "Reef knots alone",
                "content": "Ben has seen a granny knot slip.",
            }
        ],
    },
    {"id": "pegs", "title": "Drive the pegs", "status": "pending"},
]


def _project(client: FlaskClient, project: Any) -> dict[str, Any]:
    return answered(client, PROJECT, project=project)


def _head(client: FlaskClient, project: Any) -> dict[str, Any]:
    """The answer of the old route."""
    answer = client.get(OLD_HEAD, query_string={"address": project})
    assert answer.status_code == 200, answer.get_json()
    head: dict[str, Any] = answer.get_json()
    return head


@pytest.fixture
def camp(container: ServiceContainer, session: Session, person: User) -> Camp:
    return Camp(container, session)


ENDED = (SessionState.IDLE, SessionState.STOPPED, SessionState.FAILED)
"""The states in which a run's turn is over."""


@pytest.fixture
def work(camp: Camp, person: User) -> dict[str, models.Session]:
    """An open work item in each of the ways that one can stand."""
    ways = {
        "runs": camp.worker(),
        "a job runs": camp.job_after(camp.worker(SessionState.STOPPED)),
        "starts": camp.worker(SessionState.STARTING),
        "waits for a slot": camp.worker(SessionState.HELD),
        "is between two turns": camp.worker(SessionState.IDLE),
        "was cut off at a limit": camp.worker(SessionState.IDLE),
        "was stopped": camp.worker(),
        "was stopped at a halt": camp.worker(),
        "failed": camp.worker(SessionState.FAILED),
        "failed at the quota wall": camp.worker(SessionState.FAILED),
    }
    camp.stopped(ways["was stopped"], by=person)
    camp.stopped(ways["was stopped at a halt"], by=camp.pilot())
    for way in (
        "was cut off at a limit",
        "was stopped at a halt",
        "failed at the quota wall",
    ):
        ways[way].nudge_owed_at = AT
    camp.session.add_all(
        Turn(
            session_id=run.id,
            seq=1,
            message="Pitch it by the lake.",
            started_at=AT,
            ended_at=AT if run.state_code in ENDED else None,
            cause_code=TurnCause.BRIEF,
        )
        for run in ways.values()
    )
    camp.session.commit()
    return ways


CARRIED_ON = {
    "was cut off at a limit",
    "was stopped at a halt",
    "failed at the quota wall",
}


def _todays_running_work(project: dict[str, Any]) -> list[dict[str, Any]]:
    """What today's `running_work` is, told from the new answer."""
    return [
        work
        for work in project["work"]
        if work["state"] in ("queued", "running")
        or (work["state"] == "held" and not work["carried_on"])
    ]


def _todays_stopped_work(project: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        work
        for work in project["work"]
        if work["state"] in ("stopped", "failed") and not work["carried_on"]
    ]


class TestGetProject:
    def test_a_project_with_all_that_there_is_to_say_of_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        put_person(container, "ben", "Ben Example")
        made = _make(
            container,
            name="Recipe box",
            members=["ada", "ben"],
            autopilot=True,
            tasks=PLAN,
            open_items=2,
            environment_id=environment.id,
        )
        run = _running(container, session, made, environment, "Scale the recipes")
        run.started_at = AT
        session.commit()
        folder = session.get_one(Project, made).slug
        page = f"{BASE_URL}/projects/{folder}"

        assert _project(client, made) == {
            "id": str(made),
            "link": page,
            "folder": folder,
            "name": "Recipe box",
            "state": "open",
            "status": "running",
            "archived": False,
            "autopilot": True,
            "unattended": False,
            "members": ["ada", "ben"],
            "plan": {"done": 1, "total": 3, "in_progress": ["Tie the ropes"]},
            "work": [
                {
                    "id": str(run.id),
                    "link": f"{page}/items/4-scale-the-recipes",
                    "number": 4,
                    "title": "Scale the recipes",
                    "project": {"id": str(made), "link": page, "name": "Recipe box"},
                    "environment": {"id": environment.id, "name": "Example-1"},
                    "pilots_own": False,
                    "state": "running",
                    "since": "2026-11-02T09:00:00Z",
                    "why": None,
                    "until": None,
                    "carried_on": False,
                    "steps": [],
                    "time_left": None,
                }
            ],
            # The two notices.
            "open_items": 2,
        }

    def test_every_open_work_item_as_the_call_on_that_one_says_it(
        self, client: FlaskClient, camp: Camp, work: dict[str, models.Session]
    ) -> None:
        done = camp.worker()
        camp.ended(done)
        camp.session.commit()

        project = _project(client, camp.project.slug)

        numbers = [each["number"] for each in project["work"]]
        assert numbers == sorted(numbers)
        said = {each["id"]: each for each in project["work"]}
        # And the run whose job runs, which was stopped.
        assert {str(run.id) for run in work.values()} < said.keys()
        assert len(said) == len(work) + 1
        assert str(done.id) not in said
        for each in project["work"]:
            alone = answered(client, WORK_ITEM, link=each["link"])
            assert alone.pop("documents") == []
            assert each == alone

    def test_todays_two_lists_can_be_told_from_it_and_what_is_in_neither_is_there(
        self, client: FlaskClient, camp: Camp, work: dict[str, models.Session]
    ) -> None:
        old = _head(client, camp.project.slug)

        project = _project(client, camp.project.slug)

        by_id = {str(run.id): way for way, run in work.items()}
        in_neither = {by_id.get(each["id"], "") for each in project["work"]} - {
            by_id.get(each["id"], "")
            for each in old["running_work"] + old["stopped_work"]
        }
        assert in_neither == CARRIED_ON | {"is between two turns"}
        # Work between two turns goes on, though today's list leaves it out for as long.
        between = str(work["is between two turns"].id)
        running = [each["id"] for each in _todays_running_work(project)]
        assert [each for each in running if each != between] == [
            each["id"] for each in old["running_work"]
        ]
        assert between in running
        assert [each["id"] for each in _todays_stopped_work(project)] == [
            each["id"] for each in old["stopped_work"]
        ]
        assert {
            by_id[each["id"]] for each in project["work"] if each["carried_on"]
        } == CARRIED_ON
        assert project["open_items"] == old["open_items"]

    def test_nothing_of_a_text_is_in_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        made = _make(container, name="Camp", tasks=PLAN)
        run = _running(container, session, made, environment, "Pitch the tent")
        session.get_one(models.Work, run.id).brief = "Mind the reeds by the lake."
        container.document_service().bear_item(
            session.get_one(Project, made),
            "notice",
            "The lake",
            run,
            "# The lake\n\nIt froze over.\n",
        )
        session.commit()

        answer = client.get(PROJECT, query_string={"project": str(made)})

        assert answer.status_code == 200
        for text in ("reeds", "froze", "Reef knots", "granny", "The lake"):
            assert text not in answer.get_data(as_text=True)

    @pytest.mark.parametrize("by_a_person", [True, False], ids=["person", "pilot"])
    def test_a_finished_projects_switches_are_those_it_finished_with(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        person: User,
        by_a_person: bool,
    ) -> None:
        made = _make(container, name="Fair stand", autopilot=True, unattended=True)
        service = container.project_service()
        if by_a_person:
            service.transition(ADA, made, TransitionKind.FINISHED)
        else:
            pilot = session.query(User).filter_by(kind_code=UserKind.AGENT).one()
            service.transition_as(pilot, made, TransitionKind.FINISHED)
        session.commit()
        # Its finish switched the one off, and a person's the other too.
        old = _head(client, made)
        assert (old["autopilot"], old["unattended"]) == (False, not by_a_person)

        project = _project(client, made)

        assert (project["state"], project["autopilot"], project["unattended"]) == (
            "finished",
            True,
            True,
        )

    def test_what_names_a_project_and_what_the_answer_names_to_the_next_call(
        self, client: FlaskClient, camp: Camp, work: dict[str, models.Session]
    ) -> None:
        project = _project(client, camp.project.id)

        names = [
            project["id"],
            project["folder"],
            project["link"],
            f"draft-{camp.project.number}",
            *(each["link"] for each in project["work"]),
            *(each["project"]["link"] for each in project["work"]),
        ]
        for name in names:
            assert _project(client, name)["id"] == project["id"]
        for each in project["work"]:
            by_number = answered(
                client,
                WORK_ITEM,
                project=each["project"]["id"],
                number=each["number"],
            )
            assert by_number["id"] == each["id"]


class TestWhatTheOldToolSays:
    """Each fact that `get_project` takes from its route is in the new answer, or
    follows from it."""

    @pytest.fixture
    def old(self, client: FlaskClient, core: RunningCore) -> PilotProjectsApi:
        return old_tools(client, core)

    @staticmethod
    def _expect_the_same(
        client: FlaskClient, old: PilotProjectsApi, project: uuid.UUID
    ) -> ProjectHead:
        todays = answer_of(old.get_project(NOBODY, str(project)))

        new = _project(client, project)

        told = ProjectHead(
            id=new["id"],
            folder=new["folder"],
            name=new["name"],
            state=new["state"],
            archived=new["archived"],
            status=new["status"],
            autopilot=new["autopilot"],
            unattended=new["unattended"],
            members=new["members"],
            progress=PlanProgress(**new["plan"]),
            running_work=[
                RunningWork(
                    seq=work["number"],
                    title=work["title"],
                    environment=work["environment"] and work["environment"]["name"],
                    in_progress=[
                        step["label"]
                        for step in work["steps"]
                        if step["state"] == "active"
                    ],
                    eta=work["time_left"]
                    and Eta(
                        line=sentence(work["time_left"]),
                        kind=work["time_left"]["kind"],
                    ),
                )
                for work in _todays_running_work(new)
            ],
            open_items=new["open_items"],
            url=new["link"],
        )
        assert told == todays
        return todays

    def test_of_a_project_with_work_that_runs_and_work_that_waits(
        self,
        client: FlaskClient,
        old: PilotProjectsApi,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        put_person(container, "ben", "Ben Example")
        made = _make(
            container,
            name="Recipe box",
            members=["ada", "ben"],
            unattended=True,
            tasks=PLAN,
            open_items=2,
            environment_id=environment.id,
        )
        runs = [
            _running(container, session, made, environment, title)
            for title in ("Scale it", "Halve it", "Stew it", "Weigh it", "Taste it")
        ]
        on_time, in_trouble, outrun, waits, failed = runs
        timed(session, on_time.id, "build", 25)
        listed(session, on_time.id, "build", running=5, pending=1)
        listed(session, in_trouble.id, "build", running=5, pending=1, marked=True)
        listed(session, outrun.id, "build", running=90, pending=1)
        session.add(
            ProgressStep(
                work_id=on_time.id,
                code="beside",
                label="The one beside it",
                position=7,
                state_code=ProgressState.ACTIVE,
                started_at=datetime.now(UTC),
                kind_code="build",
                listed_ahead=True,
            )
        )
        waits.state_code, waits.environment_id = SessionState.HELD, None
        failed.state_code = SessionState.FAILED
        session.commit()

        todays = self._expect_the_same(client, old, made)

        assert [
            (work.title, work.environment, len(work.in_progress), work.eta is not None)
            for work in todays.running_work
        ] == [
            ("Scale it", "Example-1", 2, True),
            ("Halve it", "Example-1", 1, True),
            ("Stew it", "Example-1", 1, True),
            ("Weigh it", None, 0, False),
        ]
        assert len({work.eta and work.eta.line for work in todays.running_work}) == 4
        assert todays.open_items == 3

    def test_of_a_paused_project_whose_work_is_held(
        self,
        client: FlaskClient,
        old: PilotProjectsApi,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        made = _make(container, name="Bike log", paused=True)
        run = _running(container, session, made, environment, "Oil the chain")
        run.state_code = SessionState.HELD
        session.commit()

        todays = self._expect_the_same(client, old, made)

        assert (todays.status, len(todays.running_work)) == ("paused", 1)
        assert _project(client, made)["work"][0]["state"] == "held"

    @pytest.mark.parametrize(
        "spec",
        [
            {"state": "draft"},
            {"name": "Fair stand", "state": "finished", "archived": True},
            {"name": "Photo album", "archived": True, "tasks": PLAN[:1]},
        ],
        ids=["draft", "finished and archived", "archived"],
    )
    def test_of_one_in_each_other_state(
        self,
        client: FlaskClient,
        old: PilotProjectsApi,
        container: ServiceContainer,
        session: Session,
        person: User,
        spec: dict[str, Any],
    ) -> None:
        made = _make(container, **spec)
        session.commit()

        self._expect_the_same(client, old, made)

    def test_of_an_adopted_one(
        self,
        client: FlaskClient,
        old: PilotProjectsApi,
        container: ServiceContainer,
        session: Session,
        service_user: User,
    ) -> None:
        made = _adopted(container)
        session.commit()

        assert self._expect_the_same(client, old, made).members == []

    def test_of_one_that_finished_with_its_switches_on(
        self,
        client: FlaskClient,
        old: PilotProjectsApi,
        container: ServiceContainer,
        session: Session,
        person: User,
    ) -> None:
        made = _make(container, name="Fair stand", autopilot=True, unattended=True)
        container.project_service().transition(ADA, made, TransitionKind.FINISHED)
        session.commit()

        todays = self._expect_the_same(client, old, made)

        assert (todays.autopilot, todays.unattended) == (True, True)


class TestWhatIsRefused:
    def test_a_project_that_is_not_there(self, client: FlaskClient) -> None:
        assert refused(client, PROJECT, project="harbour") == (
            404,
            "RECORD_NOT_FOUND",
            "Project harbour was not found",
        )

    @pytest.mark.parametrize(
        ("asked", "words"),
        [
            ({}, "project: Field required"),
            ({"project": ""}, "project: String should have at least 1 character"),
        ],
    )
    def test_none_at_all(
        self, client: FlaskClient, asked: dict[str, str], words: str
    ) -> None:
        assert refused(client, PROJECT, **asked) == (400, "VALIDATION_FAILED", words)


class TestWhoAsks:
    def test_two_services_get_the_same_and_hear_nothing_of_themselves(
        self,
        oidc_client: FlaskClient,
        core: RunningCore,
        camp: Camp,
        work: dict[str, models.Session],
        service_user: User,
    ) -> None:
        """One of them with no User that stands for it."""
        camp.session.commit()

        fleets, ferrys = (
            oidc_client.get(
                PROJECT,
                query_string={"project": camp.project.slug},
                headers={"Authorization": f"Bearer {core.service_token(service)}"},
            )
            for service in ("subject-fleet", "the-ferry")
        )

        assert fleets.status_code == 200
        assert fleets.get_json() == ferrys.get_json()
        assert "member" not in fleets.get_json()

    def test_core_is_asked_nothing_about_them(
        self, own_core: OwnCore, app_of_own_core: Flask
    ) -> None:
        core = own_core.start(own_core.database())
        app = app_of_own_core
        app.container.auth_service().startup()
        wait_for_the_sign_in_check(app.container.auth_service())
        with scoped_session(app.container) as db:
            put_person(app.container, "ada", "Ada Example")
            made = _make(app.container, name="Recipe box")
            opening = db.query(Item).filter_by(project_id=made).one().id
        token = core.service_token("the-ferry")
        own_core.stop()

        project, items = (
            app.test_client().get(
                address,
                query_string={"project": str(made)},
                headers={"Authorization": f"Bearer {token}"},
            )
            for address in (PROJECT, "/api/projects/project-items")
        )

        assert (project.status_code, project.get_json()["id"]) == (200, str(made))
        assert (items.status_code, items.get_json()["items"][0]["id"]) == (
            200,
            str(opening),
        )
