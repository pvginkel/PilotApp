"""/api/projects/testing/{people,environments,projects,items}: the record's states the
UI cannot make (TEST-6), on every stage but prd, behind the API's sign-in
(D027): among them every project the list shows archived at once by its flag
alone and brought back so, the handbook an open project is born with, an agent's
saves of the project's draft and handbook, Pilot's Done, a work item placed by
repository, started in an environment of Pilot's own the stage's own
controller creates, or by name in an environment of that controller's, its
worker's registrations and attachments with their
effects and the list of steps it publishes, a pre-ruling pass's questions to a registered document's
writer, the store's update and its lift, as `update-store` makes and asks
them, and the brain's waits, a card's transition past the endpoint's token,
the waits' timer's tick, a wait's run and its close, and the invented
scenario's load."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from queue import Empty
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models
from app.config import STAGES, Settings, Stage, default_stage
from app.config import Environment as SettingsEnvironment
from app.models import (
    Call,
    Environment,
    Project,
    StandaloneChatRun,
    StoreUpdate,
    Transcript,
    User,
    Walk,
)
from app.models.reference import ProjectState, SessionState, UserKind
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from app.services.sse_connection_manager import SSEConnection
from app.services.store_update_service import unlifted, utc_time
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.testing_record.support import (
    ARCHIVE,
    BRING_BACK,
    DUE,
    ENVIRONMENTS,
    FLEET,
    NO_ROW,
    PEOPLE,
    PROJECTS,
    SCENARIOS,
    SERVICE_USERS,
    STORE_UPDATE,
    TRACKER_EVENTS,
    WALKS,
    WORK,
    _alerts_path,
    _attachments_path,
    _chat_answers_path,
    _chat_cancellations_path,
    _chat_finish_path,
    _chat_stops_path,
    _clarification_path,
    _count,
    _debrief_path,
    _document_saves_path,
    _done_path,
    _draft_attachments_path,
    _file,
    _items_path,
    _notable_path,
    _notes_path,
    _progress_path,
    _registrations_path,
    _saves_path,
    _standalone_close_path,
    _turn_ends_path,
    _wait_close_path,
    _wait_run_path,
    _waits_path,
    _work_path,
    _worker_attachments_path,
    _writer_questions_path,
)
from tests.support.core import RunningCore
from tests.support.environments import chat_run, store_environment
from tests.support.store_updates import hold, lift
from tests.support.youtrack import youtrack_delivery

ENDPOINTS = [
    (PEOPLE, {"handle": "ben"}),
    (SERVICE_USERS, FLEET),
    (ENVIRONMENTS, {"id": "example-env-2", "name": "Example-2"}),
    (PROJECTS, {"members": ["ada"]}),
    (ARCHIVE, {}),
    (BRING_BACK, {"projects": [str(NO_ROW)]}),
    (_items_path(NO_ROW), {"kind": "notice", "title": "Camp", "text": "Hi"}),
    (_saves_path(NO_ROW), {"text": "Hi"}),
    (_attachments_path(NO_ROW), {"files": [_file("a.md", b"Hi")]}),
    (_draft_attachments_path(NO_ROW), {"files": [_file("a.md", b"Hi")]}),
    (_turn_ends_path(NO_ROW), {}),
    (_document_saves_path(NO_ROW, "draft"), {"text": "Hi"}),
    (_document_saves_path(NO_ROW, "handbook"), {"text": "Hi"}),
    (_done_path(NO_ROW), {}),
    (_work_path(NO_ROW), WORK),
    (_registrations_path(NO_ROW), {"path": "/work/Camp/notes.md"}),
    (_worker_attachments_path(NO_ROW), {"path": "/work/Camp/notes.md"}),
    (_progress_path(NO_ROW), {"steps": []}),
    (
        _debrief_path(NO_ROW),
        {
            "debrief": "Hi",
            "entries": [{"section": "S", "round": 1, "role": "r", "duration": 0}],
        },
    ),
    (_notable_path(NO_ROW), {"text": "Its first stop."}),
    (
        _writer_questions_path(NO_ROW),
        {"questions": [{"block": "Q1", "question": "Which?"}]},
    ),
    (_clarification_path(NO_ROW), {"reply": "Lake Ilm."}),
    (_notes_path(NO_ROW), {"text": "Why."}),
    (_alerts_path(NO_ROW), {"text": "First.", "awaits": f"{NO_ROW}/D1"}),
    (
        _chat_answers_path(NO_ROW),
        {"block": f"{NO_ROW}/D1", "value": "Yes", "for": "ada"},
    ),
    (_chat_cancellations_path(NO_ROW), {"item": str(NO_ROW), "for": "ada"}),
    (_chat_stops_path(NO_ROW), {"item": str(NO_ROW), "reason": "Replaced"}),
    (_chat_finish_path(NO_ROW), {"archive": True}),
    (STORE_UPDATE, {}),
    (_waits_path(NO_ROW), {"kind": "card_wait", "title": "SR-4", "cards": ["SR-4"]}),
    (f"{TRACKER_EVENTS}/youtrack", youtrack_delivery()),
    (DUE, {}),
    (_wait_run_path(NO_ROW), {}),
    (_wait_close_path(NO_ROW), {"note": "Read"}),
    (SCENARIOS, {"scenario": "supper", "projects": {"recipe-box": str(NO_ROW)}}),
    (WALKS, {}),
    (_standalone_close_path(NO_ROW), {}),
]


def _at(value: str) -> datetime:
    return datetime.fromisoformat(value)


class TestCloseStandaloneChat:
    """A chat's open run closed as its timeout closes it, which the stage's
    checks cannot wait out (F180.2; DB 675)."""

    @pytest.fixture(autouse=True)
    def _no_callbacks(self) -> Iterator[None]:
        clear_after_commit_callbacks()
        yield
        clear_after_commit_callbacks()

    def test_it_closes_the_open_run_with_its_closes_record(
        self, client: FlaskClient, session: Session
    ) -> None:
        run = chat_run(session, SessionState.IDLE)
        chat_id = session.get_one(StandaloneChatRun, run.id).standalone_chat_id

        response = client.post(_standalone_close_path(chat_id))

        assert response.status_code == 204
        closed = session.get_one(StandaloneChatRun, run.id, populate_existing=True)
        assert closed.closed_at is not None
        last = read_records(session, run.id, limit=1, newest_first=True)[0]
        assert last.record.payload == {"type": "closed", "cause": "timeout"}

    def test_a_chat_with_a_turn_in_flight_is_refused(
        self, client: FlaskClient, session: Session
    ) -> None:
        run = chat_run(session, SessionState.RUNNING)
        chat_id = session.get_one(StandaloneChatRun, run.id).standalone_chat_id
        # The refused request rolls back to here.
        session.commit()

        response = client.post(_standalone_close_path(chat_id))

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot close the chat because a turn is in flight"
        )
        assert session.get_one(StandaloneChatRun, run.id).closed_at is None

    def test_a_stopped_chat_is_refused(
        self, client: FlaskClient, session: Session
    ) -> None:
        run = chat_run(session, SessionState.IDLE)
        chat_id = session.get_one(StandaloneChatRun, run.id).standalone_chat_id
        assert client.post(_standalone_close_path(chat_id)).status_code == 204

        response = client.post(_standalone_close_path(chat_id))

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot close the chat because it is stopped"
        )

    def test_no_chat_has_the_id_404(self, client: FlaskClient) -> None:
        response = client.post(_standalone_close_path(NO_ROW))

        assert response.status_code == 404


class TestCreateStoreUpdate:
    """The store's update as `update-store` makes it and asks its lift
    (F144.5): the row alone, which the server takes up from the record."""

    @pytest.mark.parametrize(("recorded", "act"), [(True, "reset"), (False, "create")])
    def test_an_update_is_made_its_hold_standing(
        self, client: FlaskClient, session: Session, recorded: bool, act: str
    ) -> None:
        """A reset of the store the record names, or the store's create where
        it names none (DB 647)."""
        if recorded:
            store_environment(session)
        before = datetime.now(UTC)

        response = client.post(STORE_UPDATE, json={})

        assert response.status_code == 201
        body = response.get_json()
        made = unlifted(session)
        assert made is not None
        assert before <= made.made_at <= datetime.now(UTC)
        assert {**body, "made_at": _at(body["made_at"])} == {
            "id": made.id,
            "act": act,
            "made_at": made.made_at,
            "stopped_at": None,
            "acted_at": None,
            "reconciled_at": None,
            "lift_requested_at": None,
            "lifted_at": None,
            "error": None,
        }

    def test_a_second_while_one_is_unlifted_conflicts(
        self, client: FlaskClient, session: Session
    ) -> None:
        standing = hold(session)
        # The refused request rolls back to here.
        session.commit()

        response = client.post(STORE_UPDATE, json={"lift": False})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot update the store because an update is under way since "
            f"{utc_time(standing.made_at)}"
        )
        assert _count(session, StoreUpdate) == 1

    def test_the_lift_is_asked_of_the_unlifted_update(
        self, client: FlaskClient, session: Session
    ) -> None:
        standing = hold(session)
        before = datetime.now(UTC)

        response = client.post(STORE_UPDATE, json={"lift": True})

        assert response.status_code == 200
        body = response.get_json()
        session.refresh(standing)
        assert standing.lift_requested_at is not None
        assert before <= standing.lift_requested_at <= datetime.now(UTC)
        assert standing.lifted_at is None
        assert (
            body["id"],
            body["act"],
            _at(body["made_at"]),
            _at(body["lift_requested_at"]),
            body["lifted_at"],
        ) == (
            standing.id,
            "reset",
            standing.made_at,
            standing.lift_requested_at,
            None,
        )

    def test_a_lift_with_no_update_under_way_conflicts(
        self, client: FlaskClient, session: Session
    ) -> None:
        lift(session, hold(session))
        session.commit()

        response = client.post(STORE_UPDATE, json={"lift": True})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot lift the store's update because no update is under way"
        )
        assert _count(session, StoreUpdate) == 1
        assert unlifted(session) is None

    def test_a_body_that_is_not_one_is_invalid(
        self, client: FlaskClient, session: Session
    ) -> None:
        response = client.post(STORE_UPDATE, json={"lift": "maybe"})

        assert response.status_code == 400
        assert _count(session, StoreUpdate) == 0


@pytest.mark.usefixtures("service_user")
class TestCreateScenario:
    def test_the_scenario(
        self, client: FlaskClient, session: Session, project: Project
    ) -> None:
        response = client.post(
            SCENARIOS,
            json={"scenario": "supper", "projects": {"recipe-box": str(project.id)}},
        )

        assert response.status_code == 201
        halving, counting, gears = response.get_json()["transcripts"]
        assert [set(thread) for thread in (halving, counting, gears)] == [
            {"id", "session_id", "agent_id", "adopted_by"}
        ] * 3
        assert {
            str(thread.id): thread.session_id
            for thread in session.scalars(select(Transcript))
        } == {
            thread["id"]: thread["session_id"] for thread in (halving, counting, gears)
        }
        assert (halving["agent_id"], gears["agent_id"]) == (None, None)
        assert counting["session_id"] == halving["session_id"]
        assert counting["agent_id"] is not None
        assert session.execute(
            select(Transcript.session_id, Transcript.agent_id).order_by(
                Transcript.file_modified_at
            )
        ).all() == [
            (counting["session_id"], counting["agent_id"]),
            (halving["session_id"], None),
            (gears["session_id"], None),
        ]
        run = session.scalars(
            select(models.Session).where(
                models.Session.conversation_id == halving["session_id"]
            )
        ).one()
        assert run.project_id == project.id

    def test_the_tally_on_its_two_projects_all_of_it_pilots(
        self, client: FlaskClient, session: Session, project: Project, person: User
    ) -> None:
        bikes = Project(
            slug="bikes", state_code=ProjectState.OPEN, created_by_user_id=person.id
        )
        ben = User(
            kind_code=UserKind.PERSON,
            subject="subject-ben",
            handle="ben",
            name="Ben Example",
            avatar_slot=2,
        )
        session.add_all([bikes, ben])
        session.flush()

        response = client.post(
            SCENARIOS,
            json={
                "scenario": "tally",
                "projects": {"recipe-box": str(project.id), "bike-log": str(bikes.id)},
            },
        )

        assert response.status_code == 201
        threads = response.get_json()["transcripts"]
        assert [thread["agent_id"] is None for thread in threads] == [
            True,
            False,
            True,
            True,
        ]
        assert [thread["adopted_by"] for thread in threads] == [None] * 4
        assert sorted(
            (run.kind_code, run.project_id == project.id)
            for run in session.scalars(select(models.Session))
        ) == [("chat", True), ("job", False), ("work", True)]

    @pytest.mark.parametrize(
        ("scenario", "threads", "calls"), [("weeks", 48, 408), ("long", 5, 1_136)]
    )
    def test_the_weeks_on_a_project_and_the_long_conversation_on_none(
        self,
        client: FlaskClient,
        session: Session,
        project: Project,
        ben: User,
        scenario: str,
        threads: int,
        calls: int,
    ) -> None:
        on = {"recipe-box": str(project.id), "bike-log": str(project.id)}

        response = client.post(
            SCENARIOS,
            json={"scenario": scenario, "projects": on if scenario == "weeks" else {}},
        )

        assert response.status_code == 201
        found = response.get_json()["transcripts"]
        assert len(found) == threads
        mains = [thread["id"] for thread in found if thread["agent_id"] is None]
        assert (
            session.scalar(
                select(func.count())
                .select_from(Call)
                .where(Call.transcript_id.in_(mains))
            )
            == calls
        )

    def test_a_turn_by_a_person_the_record_has_not_is_not_found(
        self, client: FlaskClient, session: Session, project: Project
    ) -> None:
        response = client.post(
            SCENARIOS,
            json={
                "scenario": "tally",
                "projects": {
                    "recipe-box": str(project.id),
                    "bike-log": str(project.id),
                },
            },
        )

        assert response.status_code == 404
        assert response.get_json()["error"] == "Person ben was not found"
        assert _count(session, Transcript) == 0

    def test_the_conversation_of_the_scenarios_group_is_adopted_by_its_project(
        self, client: FlaskClient, session: Session, project: Project
    ) -> None:
        """F152.8: what a spec finds the group's project in the Archived list
        by."""
        response = client.post(
            SCENARIOS,
            json={"scenario": "supper", "projects": {"recipe-box": str(project.id)}},
        )

        halving, counting, gears = response.get_json()["transcripts"]
        adopted = session.scalars(
            select(Project).where(Project.adopted_group == "bike-log-first-rides")
        ).one()
        assert gears["adopted_by"] == {
            "id": str(adopted.id),
            "name": "Bike log: the first rides",
        }
        assert (halving["adopted_by"], counting["adopted_by"]) == (None, None)
        assert (adopted.state_code, adopted.archived) == (ProjectState.ADOPTED, True)

    def test_a_stage_with_no_service_user_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        project: Project,
        service_user: User,
    ) -> None:
        service_user.kind_code = UserKind.PERSON
        service_user.avatar_slot = 3
        session.flush()

        response = client.post(
            SCENARIOS,
            json={"scenario": "supper", "projects": {"recipe-box": str(project.id)}},
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "NO_SERVICE_USER"
        assert response.get_json()["error"] == (
            "Cannot make the adopted project of the group 'bike-log-first-rides'"
            " because the stage has no service user to make it"
        )

    def test_a_second_load_replaces_the_first(
        self, client: FlaskClient, session: Session, project: Project
    ) -> None:
        body = {"scenario": "supper", "projects": {"recipe-box": str(project.id)}}

        first = client.post(SCENARIOS, json=body)
        second = client.post(SCENARIOS, json=body)

        assert second.status_code == 201
        assert second.get_json() == first.get_json()
        assert _count(session, Transcript) == 3

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({"scenario": "supper"}, id="no projects"),
            pytest.param({"projects": {"recipe-box": str(NO_ROW)}}, id="no scenario"),
            pytest.param(
                {"scenario": "stew", "projects": {"recipe-box": str(NO_ROW)}},
                id="no scenario of the name",
            ),
            pytest.param(
                {"scenario": "supper", "projects": {"recipe-box": "camp"}}, id="no id"
            ),
        ],
    )
    def test_a_request_out_of_shape_is_refused(
        self, client: FlaskClient, session: Session, body: dict[str, Any]
    ) -> None:
        assert client.post(SCENARIOS, json=body).status_code == 400
        assert _count(session, Transcript) == 0

    def test_a_project_the_scenario_has_no_turn_on_is_refused(
        self, client: FlaskClient, session: Session, project: Project
    ) -> None:
        response = client.post(
            SCENARIOS,
            json={"scenario": "supper", "projects": {"bike-log": str(project.id)}},
        )

        assert response.status_code == 400
        assert response.get_json()["error"] == (
            "Cannot load the scenario because `projects` gives a project for "
            "`bike-log`, and the scenario's Sessions of Pilot's are on `recipe-box`"
        )
        assert _count(session, Transcript) == 0

    def test_an_unknown_project_is_not_found(
        self, client: FlaskClient, session: Session
    ) -> None:
        response = client.post(
            SCENARIOS,
            json={"scenario": "supper", "projects": {"recipe-box": str(NO_ROW)}},
        )

        assert response.status_code == 404
        assert _count(session, Transcript) == 0


class TestCreateWalk:
    @pytest.fixture
    def ada(self, container: ServiceContainer, person: User) -> Iterator[SSEConnection]:
        """A connection of the person's."""
        manager = container.sse_connection_manager()
        connection = manager.on_connect("ada-1", person.subject)
        yield connection
        manager.on_disconnect(connection)

    @staticmethod
    def _events(connection: SSEConnection) -> list[dict[str, Any]]:
        queued = []
        while True:
            try:
                frame = connection.next_frame(timeout=0)
            except Empty:
                return queued
            assert frame is not None
            queued.append(json.loads(frame.removeprefix("data: ")))

    def test_a_walk_is_ended_as_a_collector_tells_its_end(
        self, client: FlaskClient, session: Session, ada: SSEConnection
    ) -> None:
        response = client.post(WALKS)

        assert response.status_code == 201
        [ended_at] = session.scalars(select(Walk.ended_at)).all()
        assert response.get_json() == {
            "ended_at": ended_at.isoformat().replace("+00:00", "Z"),
            "announced": False,
        }
        assert self._events(ada) == []

    @pytest.mark.usefixtures("service_user")
    def test_the_walk_after_a_scenarios_load_raises_the_event_and_the_next_none(
        self, client: FlaskClient, project: Project, ada: SSEConnection
    ) -> None:
        """F152.14: what a spec that loaded a scenario sees the event by."""
        loaded = client.post(
            SCENARIOS,
            json={"scenario": "supper", "projects": {"recipe-box": str(project.id)}},
        )
        assert loaded.status_code == 201
        assert self._events(ada) == []

        first = client.post(WALKS).get_json()

        assert first["announced"] is True
        assert self._events(ada) == [
            {"type": "collection_changed", "payload": {"as_of": first["ended_at"]}}
        ]

        second = client.post(WALKS).get_json()

        assert second["announced"] is False
        assert self._events(ada) == []


@pytest.mark.usefixtures("person")
class TestTheStage:
    @pytest.mark.parametrize(
        ("flask_env", "stage"),
        [
            pytest.param("testing", "prd", id="prd"),
            pytest.param(
                "production",
                default_stage("production"),
                id="unset outside testing and development",
            ),
        ],
    )
    @pytest.mark.parametrize(("path", "body"), ENDPOINTS)
    def test_every_endpoint_is_refused_on_prd(
        self,
        app: Flask,
        client: FlaskClient,
        session: Session,
        monkeypatch: pytest.MonkeyPatch,
        flask_env: str,
        stage: str,
        path: str,
        body: dict[str, Any],
    ) -> None:
        monkeypatch.setattr(app.container.config(), "flask_env", flask_env)
        monkeypatch.setattr(app.container.config(), "stage", Stage(stage))
        counted = (User, Environment, Project, StoreUpdate)
        before = [_count(session, model) for model in counted]

        response = client.post(path, json=body)

        assert response.status_code == 400
        assert response.get_json()["error"] == (
            "The record's testing endpoints are not available on prd"
        )
        assert [_count(session, model) for model in counted] == before

    def test_a_deployment_that_forgets_stage_loads_as_prd(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("STAGE", raising=False)

        settings = Settings.load(
            SettingsEnvironment(_env_file=None, FLASK_ENV="production")
        )

        assert settings.stage.value == "prd"

    @pytest.mark.parametrize("stage", [stage for stage in STAGES if stage != "prd"])
    def test_every_other_stage_answers_outside_testing_mode(
        self,
        app: Flask,
        client: FlaskClient,
        session: Session,
        monkeypatch: pytest.MonkeyPatch,
        stage: str,
    ) -> None:
        monkeypatch.setattr(app.container.config(), "flask_env", "production")
        monkeypatch.setattr(app.container.config(), "stage", Stage(stage))

        response = client.post(PROJECTS, json={"members": ["ada"]})

        assert response.status_code == 201
        assert (
            session.get_one(Project, uuid.UUID(response.get_json()["id"])).state_code
            is ProjectState.OPEN
        )

    @pytest.mark.parametrize(
        ("method", "path", "body"),
        [
            ("POST", "/api/projects/testing/auth/session", {"subject": "subject-ada"}),
            ("POST", "/api/projects/testing/sync/manifest", None),
            ("PUT", "/api/projects/testing/links", {}),
        ],
    )
    def test_every_other_testing_endpoint_stays_behind_testing_mode(
        self,
        app: Flask,
        client: FlaskClient,
        monkeypatch: pytest.MonkeyPatch,
        method: str,
        path: str,
        body: dict[str, Any] | None,
    ) -> None:
        monkeypatch.setattr(app.container.config(), "flask_env", "production")
        monkeypatch.setattr(app.container.config(), "stage", Stage("dev"))

        response = client.open(path, method=method, json=body)

        assert response.status_code == 400
        assert response.get_json()["error"] == (
            "This endpoint is only available when the server is running in testing mode"
        )


class TestTheSignIn:
    @pytest.fixture(autouse=True)
    def deployed(self, oidc_app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
        """The dev stage as deployed: production mode, sign-in on."""
        monkeypatch.setattr(oidc_app.container.config(), "flask_env", "production")
        monkeypatch.setattr(oidc_app.container.config(), "stage", Stage("dev"))

    @pytest.mark.parametrize(("path", "body"), ENDPOINTS)
    def test_without_a_token_every_endpoint_is_unauthenticated(
        self, oidc_client: FlaskClient, path: str, body: dict[str, Any]
    ) -> None:
        assert oidc_client.post(path, json=body).status_code == 401

    @pytest.mark.parametrize(("path", "body"), ENDPOINTS)
    def test_without_editor_every_endpoint_is_refused(
        self,
        oidc_client: FlaskClient,
        core: RunningCore,
        path: str,
        body: dict[str, Any],
    ) -> None:
        token = core.token(roles=["reader"])

        response = oidc_client.post(
            path, json=body, headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == 403

    def test_an_editor_is_answered(
        self, oidc_client: FlaskClient, core: RunningCore, session: Session
    ) -> None:
        token = core.token(roles=["editor"])

        response = oidc_client.post(
            PEOPLE,
            json={"handle": "ben", "name": "Ben Example"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 201
        assert session.scalars(select(User).where(User.handle == "ben")).one()
