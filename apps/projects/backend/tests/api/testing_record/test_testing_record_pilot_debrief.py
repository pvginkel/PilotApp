"""/api/projects/testing: the debrief a work item gives, with Pilot's lines on that
debrief (TEST-6)."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import DebriefEntry, Environment, Item, Project, Work
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.api.testing_record.support import (
    WORK_REPO,
    _count,
    _debrief_path,
    _notable_path,
)
from tests.support.debriefs import FIGURES, pass_ended

DEBRIEF = {
    "debrief": "It went well, if slowly.",
    "entries": [
        {
            "section": "P1 · The client",
            "round": 1,
            "role": "code-writer",
            "duration": 540,
            "words": "Fine.",
        },
        {
            "section": "P1 · The client",
            "round": 2,
            "role": "code-reviewer",
            "duration": 0,
            "why": "The downgrade left the column",
        },
        {
            "section": "Completion check",
            "round": 1,
            "role": "sweep",
            "duration": 600,
            "passed": False,
        },
    ],
}


"""A stage session's debrief, invented, as its call gives it."""


@pytest.mark.usefixtures("person")
class TestCreateDebrief:
    @pytest.fixture
    def work_item(
        self,
        session: Session,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo=WORK_REPO
        )
        return run

    def test_it_stores_the_debrief_as_the_worker_does_and_answers_its_count(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        response = client.post(_debrief_path(work_item.id), json=DEBRIEF)

        assert (response.status_code, response.get_json()) == (201, {"entries": 3})
        work = session.get_one(Work, work_item.id)
        assert (work.debrief, work.debrief_subject, work.debrief_completes) == (
            DEBRIEF["debrief"],
            None,
            True,
        )
        assert [
            (
                entry.position,
                entry.section,
                entry.round,
                entry.role,
                entry.duration,
                entry.words,
                entry.passed,
                entry.why,
            )
            for entry in session.scalars(
                select(DebriefEntry)
                .where(DebriefEntry.work_id == work_item.id)
                .order_by(DebriefEntry.position)
            )
        ] == [
            (1, "P1 · The client", 1, "code-writer", 540, "Fine.", None, None),
            (
                2,
                "P1 · The client",
                2,
                "code-reviewer",
                0,
                None,
                None,
                "The downgrade left the column",
            ),
            (3, "Completion check", 1, "sweep", 600, None, False, None),
        ]

    def test_it_stores_its_subject_and_whether_it_completes_it(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        """DB 608, as the worker's call stores them."""
        response = client.post(
            _debrief_path(work_item.id),
            json=DEBRIEF
            | {"subject": "Slice 058 · The search page", "completes": False},
        )

        assert response.status_code == 201
        work = session.get_one(Work, work_item.id)
        assert (work.debrief_subject, work.debrief_completes) == (
            "Slice 058 · The search page",
            False,
        )
        assert work.debrief_figures is None

    def test_it_stores_the_loops_figures(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        """DB 635, as the worker's call stores them."""
        response = client.post(
            _debrief_path(work_item.id), json=DEBRIEF | {"figures": FIGURES}
        )

        assert response.status_code == 201
        assert session.get_one(Work, work_item.id).debrief_figures == FIGURES

    def test_a_second_conflicts_and_changes_nothing(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        client.post(_debrief_path(work_item.id), json=DEBRIEF)

        response = client.post(
            _debrief_path(work_item.id),
            json={"debrief": "Again.", "entries": DEBRIEF["entries"][:1]},
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot register the debrief of work item {work_item.id} because it"
            " has its debrief already"
        )
        assert session.get_one(Work, work_item.id).debrief == DEBRIEF["debrief"]
        assert _count(session, DebriefEntry) == 3

    def test_an_item_that_is_no_work_item_is_not_found(
        self, client: FlaskClient, item: Item
    ) -> None:
        for item_id in (item.id, uuid.uuid4()):
            response = client.post(_debrief_path(item_id), json=DEBRIEF)

            assert response.status_code == 404

    def test_a_session_with_no_turn_running_is_refused(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        work_item.state_code = SessionState.IDLE
        session.flush()

        response = client.post(_debrief_path(work_item.id), json=DEBRIEF)

        assert response.status_code == 403
        assert _count(session, DebriefEntry) == 0

    def test_a_work_item_whose_start_gave_it_no_environment_conflicts(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        work_item.environment_id = None
        session.flush()

        response = client.post(_debrief_path(work_item.id), json=DEBRIEF)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot register the debrief of work item {work_item.id} because"
            f" work item {work_item.id} has no environment yet"
        )

    @pytest.mark.parametrize(
        "body",
        [
            {"debrief": "", "entries": DEBRIEF["entries"]},
            {"debrief": "  ", "entries": DEBRIEF["entries"]},
            {"debrief": "Fine.", "entries": []},
            {"debrief": "Fine.", "entries": [{**DEBRIEF["entries"][0], "round": 0}]},
            {
                "debrief": "Fine.",
                "entries": [{**DEBRIEF["entries"][0], "passed": True}],
            },
            {
                "debrief": "Fine.",
                "entries": [{**DEBRIEF["entries"][0], "step": "P1.code"}],
            },
            {"debrief": "Fine.", "entries": DEBRIEF["entries"], "subject": " "},
            {"debrief": "Fine.", "entries": DEBRIEF["entries"], "completes": False},
            {"debrief": "Fine.", "entries": DEBRIEF["entries"], "figures": " "},
            {"debrief": "Fine.", "entries": DEBRIEF["entries"], "figures": "f" * 8_001},
        ],
        ids=[
            "an empty debrief",
            "a blank debrief",
            "no entries",
            "a round of 0",
            "words and passed",
            "a field it does not know",
            "a blank subject",
            "not completing without a subject",
            "blank figures",
            "long figures",
        ],
    )
    def test_a_body_the_worker_s_call_refuses_is_invalid(
        self,
        client: FlaskClient,
        session: Session,
        work_item: models.Session,
        body: dict[str, Any],
    ) -> None:
        response = client.post(_debrief_path(work_item.id), json=body)

        assert response.status_code == 400
        assert session.get_one(Work, work_item.id).debrief is None
        assert _count(session, DebriefEntry) == 0


@pytest.mark.usefixtures("person")
class TestWriteNotable:
    """`POST /api/projects/testing/items/<id>/notable`: Pilot's lines on a work item's
    debrief, as the pass's `write_notable` writes them (DB 636)."""

    @pytest.fixture
    def work_item(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running, its debrief given."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo=WORK_REPO
        )
        assert client.post(_debrief_path(run.id), json=DEBRIEF).status_code == 201
        return run

    def test_it_writes_the_lines_and_a_later_call_replaces_them(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        first = client.post(
            _notable_path(work_item.id), json={"text": "Its first stop."}
        )

        assert (first.status_code, first.get_json()) == (200, {"outcome": "written"})
        assert session.get_one(Work, work_item.id).debrief_notable == "Its first stop."

        second = client.post(
            _notable_path(work_item.id), json={"text": "- A second stop."}
        )

        assert (second.status_code, second.get_json()) == (
            200,
            {"outcome": "replaced"},
        )
        session.expire_all()
        assert session.get_one(Work, work_item.id).debrief_notable == "- A second stop."

    def test_lines_on_a_work_its_notice_carries_show_in_its_row_of_the_tree(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        project: Project,
        work_item: models.Session,
    ) -> None:
        """DB 611: written after the notice stands, as a Retry's pass writes
        them."""
        container.record_service().work_done(work_item.id, datetime.now(UTC))
        pass_ended(session, container, project, work_item)

        response = client.post(
            _notable_path(work_item.id), json={"text": "Its first stop."}
        )

        assert response.status_code == 200
        timeline = json.loads(container.view_service().timeline(project).text)
        assert [(row["kind"], row.get("notable")) for row in timeline["items"]][
            -2:
        ] == [("work", None), ("debrief_notice", ["Its first stop."])]
        assert [row["title"] for row in timeline["items"]][-2] == "Pre-ruling"

    def test_no_work_item_of_the_id_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(_notable_path(uuid.uuid4()), json={"text": "Hi"})

        assert response.status_code == 404

    def test_a_work_item_that_gave_no_debrief_conflicts(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="3" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(project, run, "Building the camp")
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(_notable_path(run.id), json={"text": "Hi"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot write Pilot's lines on the debrief of work item {run.id}"
            " because it gave no debrief"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    @pytest.mark.parametrize(
        "body",
        [{}, {"text": ""}, {"text": " \n"}, {"text": "n" * 16_001}],
        ids=["no text", "empty", "blank", "long"],
    )
    def test_a_body_the_pass_s_call_refuses_is_invalid(
        self,
        client: FlaskClient,
        session: Session,
        work_item: models.Session,
        body: dict[str, Any],
    ) -> None:
        response = client.post(_notable_path(work_item.id), json=body)

        assert response.status_code == 400
        assert session.get_one(Work, work_item.id).debrief_notable is None
