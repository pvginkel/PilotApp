"""One work item as a service reads it."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app import models
from app.database import scoped_session
from app.models import Environment, ProgressStep, Project, SessionRecord, Turn, User
from app.models.reference import ProgressState, RecordKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.step_estimate import WorkEstimate
from tests.api.projects.support import BASE_URL, _make, _running
from tests.conftest_infrastructure import wait_for_the_sign_in_check
from tests.support.core import OwnCore, RunningCore
from tests.support.estimates import listed, timed
from tests.support.people import put_person
from tests.support.working_on import AT, Camp

WORK_ITEM = "/api/projects/work-item"

BRIEF = "Pitch it by the lake, and mind the reeds."

DECISION = """---
title: Which tent?
for: ada
---

# Which tent?

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


def _asked(client: FlaskClient, **asked: Any) -> dict[str, Any]:
    answer = client.get(WORK_ITEM, query_string=asked)
    assert answer.status_code == 200, answer.get_json()
    said: dict[str, Any] = answer.get_json()
    return said


def _refused(client: FlaskClient, **asked: Any) -> tuple[int, str, str]:
    answer = client.get(WORK_ITEM, query_string=asked)
    body = answer.get_json()
    return answer.status_code, body["code"], body["error"]


@pytest.fixture
def camp(container: ServiceContainer, session: Session, person: User) -> Camp:
    return Camp(container, session)


@pytest.fixture
def running(camp: Camp) -> models.Session:
    """A work item that runs since a while."""
    run = camp.worker()
    run.started_at = AT
    camp.session.get_one(models.Work, run.id).brief = BRIEF
    camp.session.commit()
    return run


@pytest.fixture
def page(camp: Camp) -> str:
    """The project's."""
    return f"{BASE_URL}/projects/{camp.project.slug}"


class TestGetWorkItem:
    def test_one_that_runs(
        self, client: FlaskClient, camp: Camp, running: models.Session, page: str
    ) -> None:
        camp.session.add_all(
            ProgressStep(
                work_id=running.id,
                code=code,
                label=label,
                position=position,
                state_code=state,
                started_at=None if state is ProgressState.PENDING else AT,
                ended_at=AT if state is ProgressState.DONE else None,
                why=why,
            )
            for position, (code, label, state, why) in enumerate(
                (
                    ("P1", "The poles", ProgressState.DONE, None),
                    ("P2", "The ropes", ProgressState.ACTIVE, "The second knot"),
                    ("P3", "The pegs", ProgressState.PENDING, None),
                ),
                start=1,
            )
        )
        camp.session.commit()
        number = camp.line(running).seq

        said = _asked(client, link=f"{page}/items/{number}")

        assert said == {
            "id": str(running.id),
            "link": f"{page}/items/{number}-building-the-camp",
            "number": number,
            "title": "Building the camp",
            "project": {"id": str(camp.project.id), "link": page, "name": "Camp"},
            "environment": {"id": "camp-env-1", "name": "Camp-1"},
            "pilots_own": False,
            "state": "running",
            "since": "2026-11-02T09:00:00Z",
            "why": None,
            "until": None,
            "carried_on": False,
            "steps": [
                {"code": "P1", "label": "The poles", "state": "done", "why": None},
                {
                    "code": "P2",
                    "label": "The ropes",
                    "state": "active",
                    "why": "The second knot",
                },
                {"code": "P3", "label": "The pegs", "state": "pending", "why": None},
            ],
            "time_left": None,
            "documents": [],
        }

    def test_one_that_waits_on_a_person(
        self, client: FlaskClient, camp: Camp, page: str
    ) -> None:
        run = camp.worker(conversation="conv-1")
        document = camp.registered(run, DECISION)
        camp.ended(run)
        run.turn_ended_at = AT
        camp.session.commit()

        said = _asked(client, link=f"/projects/{camp.project.slug}/sessions/{run.id}")

        assert (said["state"], said["since"], said["why"]) == (
            "waiting_on_person",
            "2026-11-02T09:00:00Z",
            None,
        )
        link = f"{page}/inbox/{document.seq}-1"
        assert said["documents"] == [
            {
                "id": str(document.id),
                "link": link,
                "title": "Which tent?",
                "person": "ada",
                "pilots": False,
                "asks": [
                    {
                        "id": f"{document.id}/D1",
                        "link": f"{link}/blocks/D1-which-tent",
                        "kind": "decision",
                        "title": "Which tent?",
                        "holder": "person",
                        "person": "ada",
                        "since": "2026-11-02T09:00:00Z",
                    }
                ],
            }
        ]

    def test_one_that_waits_for_a_slot(self, client: FlaskClient, camp: Camp) -> None:
        for _ in range(3):
            camp.worker()
        run = camp.worker(SessionState.HELD)
        run.environment_id = None
        camp.session.commit()

        said = _asked(client, project=camp.project.slug, number=camp.line(run).seq)

        assert (said["state"], said["why"], said["environment"]) == (
            "queued",
            {"code": "slot", "running": 3, "by": None, "error": None},
            None,
        )

    def test_one_that_waits_for_a_limits_reset(
        self, client: FlaskClient, camp: Camp
    ) -> None:
        run = camp.worker(SessionState.IDLE)
        ended = datetime.now(UTC).replace(microsecond=0)
        reset = ended + timedelta(hours=2)
        turn = Turn(
            session_id=run.id,
            seq=1,
            message=BRIEF,
            started_at=ended,
            ended_at=ended,
            cause_code=TurnCause.BRIEF,
        )
        camp.session.add(turn)
        camp.session.flush()
        camp.session.add(
            SessionRecord(
                session_id=run.id,
                seq=1,
                turn_id=turn.id,
                kind_code=RecordKind.RESULT,
                payload={
                    "outcome": "success",
                    "isError": False,
                    "result": "halted: P3 — the account's usage limit, resets"
                    f" {reset.isoformat()}: You've hit your limit",
                },
                raw_offset=1,
                controller_session="claude-1",
            )
        )
        run.nudge_owed_at = run.turn_ended_at = ended
        camp.session.commit()

        said = _asked(client, project=camp.project.id, number=camp.line(run).seq)

        assert (said["state"], said["carried_on"]) == ("held", True)
        assert said["why"]["code"] == "usage_limit"
        assert said["until"] == {
            "at": reset.isoformat().replace("+00:00", "Z"),
            "kind": "reset",
        }
        assert said["since"] == ended.isoformat().replace("+00:00", "Z")

    def test_one_that_a_person_stopped_and_one_that_failed(
        self, client: FlaskClient, camp: Camp, person: User
    ) -> None:
        stopped, failed = camp.worker(), camp.job_after(camp.worker())
        camp.stopped(stopped, by=person)
        failed.state_code, failed.error = SessionState.FAILED, "No room for a tent"
        camp.session.commit()

        said = [
            _asked(client, project=camp.project.slug, number=camp.line(run).seq)
            for run in (stopped, failed)
        ]

        assert [(each["state"], each["why"], each["pilots_own"]) for each in said] == [
            (
                "stopped",
                {
                    "code": "stopped_by_person",
                    "running": None,
                    "by": "ada",
                    "error": None,
                },
                False,
            ),
            (
                "failed",
                {
                    "code": "error",
                    "running": None,
                    "by": None,
                    "error": "No room for a tent",
                },
                True,
            ),
        ]

    @pytest.mark.parametrize(
        ("minutes", "marked", "time_left"),
        [
            (5, None, {"minutes": 45, "longer_than_usual": None, "marked": False}),
            (5, True, {"minutes": 45, "longer_than_usual": "marked", "marked": True}),
            (
                90,
                None,
                {"minutes": None, "longer_than_usual": "outrun", "marked": False},
            ),
            (
                90,
                True,
                {"minutes": None, "longer_than_usual": "outrun", "marked": True},
            ),
        ],
    )
    def test_the_time_left_and_todays_sentence_from_it(
        self,
        client: FlaskClient,
        camp: Camp,
        running: models.Session,
        minutes: int,
        marked: bool | None,
        time_left: dict[str, Any],
    ) -> None:
        timed(camp.session, running.id, "build", 25)
        listed(
            camp.session, running.id, "build", running=minutes, pending=1, marked=marked
        )
        camp.session.commit()

        said = _asked(client, project=camp.project.slug, number=camp.line(running).seq)

        assert said["time_left"] == {**time_left, "kind": "build"}
        (today,) = (
            camp.container.step_estimates()
            .of(camp.session, [running.id], datetime.now(UTC))
            .values()
        )
        assert _sentence(said["time_left"], today) == today.line

    def test_nothing_of_its_brief_is_in_it(
        self, client: FlaskClient, camp: Camp, running: models.Session
    ) -> None:
        answer = client.get(
            WORK_ITEM,
            query_string={
                "project": camp.project.slug,
                "number": camp.line(running).seq,
            },
        )

        assert "lake" not in answer.get_data(as_text=True)

    def test_what_it_gives_names_things_to_the_next_call(
        self, client: FlaskClient, camp: Camp, page: str
    ) -> None:
        run = camp.worker(conversation="conv-1")
        document = camp.registered(run, DECISION)
        camp.ended(run)
        camp.session.commit()

        said = _asked(client, project=page, number=camp.line(run).seq)

        project, (handed_in,) = said["project"], said["documents"]
        for asked in (
            {"link": said["link"]},
            {"link": f"{project['link']}/sessions/{said['id']}"},
            {"project": project["id"], "number": said["number"]},
            {"project": project["link"], "number": said["number"]},
        ):
            assert _asked(client, **asked) == said
        links = [handed_in["link"], handed_in["asks"][0]["link"]]
        named = camp.container.permalink_service().named(links)
        assert [
            each.thing and (each.thing.item, each.thing.link) for each in named
        ] == [(document, link) for link in links]


def _sentence(time_left: dict[str, Any], today: WorkEstimate) -> str:
    """The sentence that the old set's tool hands on (`WorkEstimate.line`), of the new
    answer's facts alone."""
    return WorkEstimate(
        work_id=today.work_id,
        seconds=None if time_left["minutes"] is None else time_left["minutes"] * 60.0,
        longer_than_usual=time_left["longer_than_usual"],
        marked=time_left["marked"],
        kind=time_left["kind"],
        ran_seconds=0,
        step_figures=(),
        run_figures=None,
    ).line


class TestWhatIsRefused:
    @pytest.mark.parametrize(
        ("asked", "words"),
        [
            ({}, "Give a link alone, or a project and a number"),
            ({"project": "camp"}, "Give a link alone, or a project and a number"),
            ({"number": 3}, "Give a link alone, or a project and a number"),
            (
                {"link": "/projects/camp/items/3", "number": 3},
                "Give a link alone, or a project and a number",
            ),
            (
                {"link": "/projects/camp/items/3", "project": "camp"},
                "Give a link alone, or a project and a number",
            ),
            (
                {"project": "camp", "number": 0},
                "number: Input should be greater than or equal to 1",
            ),
            (
                {"project": "camp", "number": "three"},
                "number: Input should be a valid integer, unable to parse string as an"
                " integer",
            ),
            (
                {"link": "https://pilot.example.com/projects/camp/items/3"},
                "'https://pilot.example.com/projects/camp/items/3' is no link of"
                " Pilot's: those start with http://localhost:3500/projects/",
            ),
        ],
    )
    def test_what_is_wrong_in_itself(
        self, client: FlaskClient, asked: dict[str, Any], words: str
    ) -> None:
        assert _refused(client, **asked) == (400, "VALIDATION_FAILED", words)

    def test_what_is_not_there(
        self, client: FlaskClient, camp: Camp, page: str
    ) -> None:
        camp.session.commit()

        assert _refused(client, link=f"{page}/items/99") == (
            404,
            "RECORD_NOT_FOUND",
            f"Link '{page}/items/99' was not found",
        )
        assert _refused(client, project="harbour", number=1) == (
            404,
            "RECORD_NOT_FOUND",
            "Project harbour was not found",
        )

    def test_what_is_no_work_item(
        self, client: FlaskClient, camp: Camp, page: str
    ) -> None:
        camp.session.commit()

        assert _refused(client, link=page) == (
            409,
            "INVALID_OPERATION",
            f"Cannot read {page!r} as a work item because it names the project"
            f" `{camp.project.slug}`, 'Camp'",
        )


class TestWhoAsks:
    def test_two_services_get_the_same(
        self,
        oidc_client: FlaskClient,
        core: RunningCore,
        camp: Camp,
        running: models.Session,
        service_user: User,
    ) -> None:
        """One of them with no User that stands for it."""
        camp.session.commit()

        fleets, ferrys = (
            oidc_client.get(
                WORK_ITEM,
                query_string={
                    "project": camp.project.slug,
                    "number": camp.line(running).seq,
                },
                headers={"Authorization": f"Bearer {core.service_token(service)}"},
            )
            for service in ("subject-fleet", "the-ferry")
        )

        assert fleets.status_code == 200
        assert fleets.get_json() == ferrys.get_json()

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
            environment = Environment(id="env-1", name="Env-1", exempt=False)
            db.add(environment)
            db.flush()
            run = _running(app.container, db, made, environment, "Scale the recipes")
            work_id, slug = run.id, db.get_one(Project, made).slug
        token = core.service_token("the-ferry")
        own_core.stop()

        answer = app.test_client().get(
            WORK_ITEM,
            query_string={"link": f"/projects/{slug}/sessions/{work_id}"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert (answer.status_code, answer.get_json()["id"]) == (200, str(work_id))
