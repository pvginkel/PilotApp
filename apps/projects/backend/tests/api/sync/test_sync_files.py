"""The sync routes (design 1 §5.1), pinned beside the protocol's version: the gate, and the store's tree path by path."""

import json
import logging
import uuid

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.test import TestResponse

from app import models
from app.engine.paths import sha256_hex
from app.models import (
    Document,
    DocumentVersion,
    Environment,
    Project,
    SaveError,
    Turn,
    User,
)
from app.models.reference import ErrorKind, VersionCause
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_service import GONE
from app.services.start_gate import CHAT_KIND, JOB_KIND, WORK_KIND
from app.services.sync_service import SYNC_PROTOCOL_MAX, SYNC_PROTOCOL_MIN
from tests.api.sync.support import (
    ANSWERED,
    BROKEN,
    EVENTS,
    HASH,
    _bear_item,
    _brain,
    _configure,
    _told,
)
from tests.support.environments import names_the_store
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import (
    STORE_ENVIRONMENT_ID,
    SYNC_TOKEN,
    FakeSidecar,
    sync_headers,
)
from tests.support.turns import end_turns, turn_in_flight

pytestmark = pytest.mark.usefixtures("store")


SETTING_STORE = "example-store-2"


"""The store `STORE_ENVIRONMENT_ID` names, the record naming none."""


COMPACT_PLAN = json.dumps(
    {
        "ticket": "MD-8",
        "repo": "pvginkel/MyDownloads",
        "tasks": [
            {
                "id": "fix",
                "title": "Fix the client for v4",
                "status": "in_progress",
                "notes": [],
            }
        ],
        "notes": [],
        "highest_note_number": 0,
        "highest_task_number": 0,
    }
)


ROUTES = [
    ("PUT", "/api/projects/sync/files/reference.json"),
    ("GET", "/api/projects/sync/files/reference.json"),
    ("POST", "/api/projects/sync/manifest"),
    ("GET", EVENTS),
    ("POST", "/api/projects/sync/check"),
]


"""Each sync route, at a path that resolves; `_call`'s body is valid for
each."""


def _pilot_headers(response: object) -> dict[str, str]:
    headers = response.headers  # type: ignore[attr-defined]
    return {name: value for name, value in headers if name.startswith("X-Pilot-")}


def _setting_headers() -> dict[str, str]:
    """The headers of a call from the store `STORE_ENVIRONMENT_ID` names."""
    return {**sync_headers(), "X-Pilot-Environment": SETTING_STORE}


def _call(
    client: FlaskClient, method: str, url: str, headers: dict[str, str]
) -> TestResponse:
    return client.open(
        url,
        method=method,
        headers={**headers, "X-Pilot-Base-Hash": "none"},
        json={
            "tree": {},
            "shadow": {},
            "folder": "example",
            "wait_seconds": 0.0,
        },
    )


def _versions(
    session: DbSession, document: Document
) -> list[tuple[VersionCause, str | None, uuid.UUID | None]]:
    return [
        (version.cause_code, version.text, version.session_id)
        for version in session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        )
    ]


class TestSyncProtocolVersion:
    def test_the_shapes_pinned_here_are_the_accepted_range(self) -> None:
        # A change to a shape these tests pin bumps SYNC_PROTOCOL_MAX and the
        # sidecar's own version in one commit, and SYNC_PROTOCOL_MIN with it
        # when the server cannot serve the old sidecar (design 1 §5.1).
        assert (SYNC_PROTOCOL_MIN, SYNC_PROTOCOL_MAX) == (2, 2)


class TestSyncGate:
    """The gate every sync route passes (design 1 §5.1)."""

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_a_call_without_the_bearer_is_401(
        self, client: FlaskClient, method: str, url: str
    ) -> None:
        headers = {**sync_headers()}
        del headers["Authorization"]

        response = _call(client, method, url, headers)

        assert response.status_code == 401
        assert response.json["code"] == "AUTHENTICATION_REQUIRED"

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_a_call_with_another_bearer_is_401(
        self, client: FlaskClient, method: str, url: str
    ) -> None:
        headers = {**sync_headers(), "Authorization": "Bearer another-token"}

        response = _call(client, method, url, headers)

        assert response.status_code == 401

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_every_call_is_401_while_the_token_is_empty(
        self,
        container: ServiceContainer,
        client: FlaskClient,
        method: str,
        url: str,
    ) -> None:
        _configure(container, sync_token="")

        for bearer in (f"Bearer {SYNC_TOKEN}", "Bearer ", "Bearer"):
            headers = {**sync_headers(), "Authorization": bearer}
            assert _call(client, method, url, headers).status_code == 401

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_a_call_from_another_environment_is_403_and_logged(
        self,
        session: DbSession,
        client: FlaskClient,
        caplog: pytest.LogCaptureFixture,
        method: str,
        url: str,
    ) -> None:
        headers = {**sync_headers(), "X-Pilot-Environment": "example-env-2"}

        with caplog.at_level(logging.WARNING):
            response = _call(client, method, url, headers)

        assert response.status_code == 403
        assert response.json["code"] == "AUTHORIZATION_FAILED"
        assert "'example-env-2'" in caplog.text
        assert session.get(Environment, "example-env-2") is None

    def test_a_call_naming_no_environment_is_403(self, client: FlaskClient) -> None:
        headers = {**sync_headers()}
        del headers["X-Pilot-Environment"]

        assert _call(client, *ROUTES[1], headers).status_code == 403

    def test_every_call_is_403_while_there_is_no_store(
        self, session: DbSession, client: FlaskClient, store: Environment
    ) -> None:
        store.last_state = GONE
        session.flush()

        for environment in (STORE_ENVIRONMENT_ID, ""):
            headers = {**sync_headers(), "X-Pilot-Environment": environment}
            assert _call(client, *ROUTES[1], headers).status_code == 403

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    @pytest.mark.parametrize("version", ["1", "3", "one", "+2", ""])
    def test_a_version_outside_the_range_is_426_with_the_range(
        self,
        client: FlaskClient,
        method: str,
        url: str,
        version: str,
    ) -> None:
        headers = {**sync_headers(), "X-Pilot-Sync-Protocol": version}

        response = _call(client, method, url, headers)

        assert response.status_code == 426
        assert response.json == {"min": SYNC_PROTOCOL_MIN, "max": SYNC_PROTOCOL_MAX}

    def test_a_call_naming_no_version_is_426(self, client: FlaskClient) -> None:
        headers = {**sync_headers()}
        del headers["X-Pilot-Sync-Protocol"]

        response = _call(client, *ROUTES[0], headers)

        assert response.status_code == 426
        assert response.json == {"min": 2, "max": 2}

    def test_a_refused_put_acts_on_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        fake_sidecar.drain()
        document = session.scalars(select(Document)).one()
        _configure(container, sync_token="")

        response = fake_sidecar.put(path, b"# Another tent\n", None)

        assert response.status_code == 401
        session.refresh(document)
        assert document.ingested_text is None
        assert document.published_text == ANSWERED

    def test_a_call_leaves_the_stores_environment_as_it_is(
        self, session: DbSession, client: FlaskClient, environment: Environment
    ) -> None:
        assert _call(client, *ROUTES[1], sync_headers()).status_code == 200

        session.refresh(environment)
        assert (environment.name, environment.exempt) == ("Example-1", False)

    def test_the_routes_are_outside_the_oidc_gate(
        self, coreless_app: Flask, coreless_client: FlaskClient
    ) -> None:
        assert coreless_app.container.auth_service().enabled

        response = coreless_client.get(ROUTES[1][1], headers=sync_headers())

        assert response.status_code == 200

    def test_the_settings_store_is_403_while_the_record_names_one(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        names_the_store(container, SETTING_STORE)
        headers = {**sync_headers(), "X-Pilot-Environment": SETTING_STORE}

        assert _call(client, *ROUTES[1], sync_headers()).status_code == 200
        assert _call(client, *ROUTES[1], headers).status_code == 403


class TestSyncGateBySetting:
    """The gate while the record names no store: the store is the one
    `STORE_ENVIRONMENT_ID` names, the hand-made store before the switch, its
    row made at its first call (F170.2)."""

    @pytest.fixture(autouse=True)
    def by_setting(
        self, session: DbSession, container: ServiceContainer, store: Environment
    ) -> None:
        store.last_state = GONE
        session.flush()
        names_the_store(container, SETTING_STORE)

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_the_first_call_through_makes_the_stores_environment(
        self, session: DbSession, client: FlaskClient, method: str, url: str
    ) -> None:
        with _call(client, method, url, _setting_headers()) as response:
            assert response.status_code == 200

        store = session.get_one(Environment, SETTING_STORE)
        assert (store.name, store.exempt, store.use_code) == (
            SETTING_STORE,
            False,
            None,
        )

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_with_a_controller_the_first_call_takes_the_store_from_its_report(
        self,
        session: DbSession,
        client: FlaskClient,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        method: str,
        url: str,
    ) -> None:
        _configure(container, controller_url=fake_controller.url)
        fake_controller.add_environment(SETTING_STORE, name="Store", exempt=True)

        with _call(client, method, url, _setting_headers()) as response:
            assert response.status_code == 200

        store = session.get_one(Environment, SETTING_STORE)
        assert (store.name, store.exempt) == ("Store", True)

    @pytest.mark.parametrize(("method", "url"), ROUTES)
    def test_a_first_call_the_controller_does_not_report_is_502(
        self,
        session: DbSession,
        client: FlaskClient,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        method: str,
        url: str,
    ) -> None:
        _configure(container, controller_url=fake_controller.url)

        response = _call(client, method, url, _setting_headers())

        assert response.status_code == 502
        assert session.get(Environment, SETTING_STORE) is None

    @pytest.mark.parametrize(
        "refused",
        [{"Authorization": "Bearer another-token"}, {"X-Pilot-Sync-Protocol": "3"}],
        ids=["401", "426"],
    )
    def test_a_refused_call_makes_no_row(
        self, session: DbSession, client: FlaskClient, refused: dict[str, str]
    ) -> None:
        response = _call(client, *ROUTES[1], {**_setting_headers(), **refused})

        assert response.status_code in (401, 426)
        assert session.get(Environment, SETTING_STORE) is None

    def test_the_records_store_gone_is_403(self, client: FlaskClient) -> None:
        assert _call(client, *ROUTES[1], sync_headers()).status_code == 403


class TestPutFile:
    """`PUT /api/projects/sync/files/<path>` (design 1 §5.1, §5.3)."""

    def test_a_save_that_needs_no_change_is_204_with_its_hash(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        edited = ANSWERED.replace("# Which tent?", "# Which tent for the lake?")

        response = fake_sidecar.put(path, edited.encode(), sha256_hex(ANSWERED))

        assert response.status_code == 204
        assert response.get_data() == b""
        assert _pilot_headers(response) == {
            "X-Pilot-Hash": sha256_hex(edited),
            "X-Pilot-Faults": "0",
        }

    def test_a_save_the_file_must_change_for_is_200_with_its_bytes(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        save = ANSWERED.replace("by: ada", "by: agent")

        response = fake_sidecar.put(path, save.encode(), sha256_hex(ANSWERED))

        assert response.status_code == 200
        assert response.mimetype == "application/octet-stream"
        assert response.get_data() == ANSWERED.encode()
        assert _pilot_headers(response) == {
            "X-Pilot-Hash": sha256_hex(ANSWERED),
            "X-Pilot-Faults": "1",
        }
        assert [
            (error.environment_id, error.path, error.kind_code, error.line)
            for error in session.scalars(select(SaveError))
        ] == [(STORE_ENVIRONMENT_ID, path, ErrorKind.REVERTED, 5)]

    def test_a_held_save_is_204_with_its_own_hash_and_faults(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        broken = ANSWERED + "\n```question id=Q1\n"

        response = fake_sidecar.put(path, broken.encode(), sha256_hex(ANSWERED))

        errors = list(session.scalars(select(SaveError)))
        assert response.status_code == 204
        assert _pilot_headers(response) == {
            "X-Pilot-Hash": sha256_hex(broken),
            "X-Pilot-Faults": str(len(errors)),
        }
        assert errors
        assert {(error.environment_id, error.kind_code) for error in errors} == {
            (STORE_ENVIRONMENT_ID, ErrorKind.PARSE)
        }

    @pytest.mark.parametrize("base", [HASH, None])
    def test_a_base_that_is_not_the_tree_hash_is_stale_never_refused(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        base: str | None,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        edited = ANSWERED.replace("# Which tent?", "# Which tent for the lake?")

        response = fake_sidecar.put(path, edited.encode(), base)

        assert response.status_code == 204
        assert _pilot_headers(response) == {
            "X-Pilot-Hash": sha256_hex(edited),
            "X-Pilot-Faults": "0",
            "X-Pilot-Stale": "true",
        }

    def test_a_read_only_path_is_200_with_its_projection(
        self, container: ServiceContainer, fake_sidecar: FakeSidecar, project: Project
    ) -> None:
        path = f"draft-{project.number}/timeline.json"
        timeline = container.view_service().timeline(project)

        response = fake_sidecar.put(path, b"{}\n", timeline.hash)

        assert response.status_code == 200
        assert response.get_data() == timeline.text.encode()
        assert _pilot_headers(response) == {
            "X-Pilot-Hash": timeline.hash,
            "X-Pilot-Faults": "0",
        }

    def test_a_plan_in_another_formatting_is_200_canonical(
        self, container: ServiceContainer, fake_sidecar: FakeSidecar, project: Project
    ) -> None:
        path = f"draft-{project.number}/plan.json"

        response = fake_sidecar.put(path, COMPACT_PLAN.encode(), None)

        canonical = container.plan_service().render(project)
        assert response.status_code == 200
        assert response.get_data() == canonical.text.encode()
        assert json.loads(canonical.text) == json.loads(COMPACT_PLAN)
        assert _pilot_headers(response) == {
            "X-Pilot-Hash": canonical.hash,
            "X-Pilot-Faults": "0",
            "X-Pilot-Stale": "true",
        }

    @pytest.mark.parametrize(
        "path",
        [
            "example/notes.md",
            "draft-1/../reference.json",
            "draft-1/items/9-nothing.md",
        ],
    )
    def test_a_path_of_no_syncing_project_is_404(
        self, session: DbSession, fake_sidecar: FakeSidecar, path: str
    ) -> None:
        response = fake_sidecar.put(path, b"# Stray\n", None)

        assert response.status_code == 404
        assert response.json["code"] == "RECORD_NOT_FOUND"
        assert list(session.scalars(select(SaveError))) == []

    def test_a_body_over_the_limit_is_413(
        self, container: ServiceContainer, fake_sidecar: FakeSidecar, project: Project
    ) -> None:
        _configure(container, sync_put_max_bytes=16)
        path = f"draft-{project.number}/timeline.json"

        assert fake_sidecar.put(path, b"x" * 16, None).status_code == 200
        response = fake_sidecar.put(path, b"x" * 17, None)

        assert response.status_code == 413
        assert response.json["error"] == "Request Entity Too Large"

    @pytest.mark.parametrize("base", [None, "", "NONE", HASH.upper(), HASH[1:]])
    def test_a_base_hash_that_is_neither_a_hash_nor_none_is_400(
        self, client: FlaskClient, base: str | None
    ) -> None:
        headers = {**sync_headers()}
        if base is not None:
            headers["X-Pilot-Base-Hash"] = base

        response = client.put(
            "/api/projects/sync/files/reference.json", headers=headers, data=b"{}\n"
        )

        assert response.status_code == 400

    @pytest.mark.parametrize("kind", [CHAT_KIND, JOB_KIND])
    def test_a_save_a_brain_session_of_its_project_held_is_that_sessions(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        kind: str,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        brain = _brain(session, project, kind)
        turn_in_flight(session, brain)
        edited = ANSWERED.replace("title: Which tent?", "title: Which tent now?")

        response = fake_sidecar.put(
            path, edited.encode(), sha256_hex(ANSWERED), str(brain.id)
        )

        assert response.status_code == 204
        document = session.scalars(select(Document)).one()
        session.refresh(document)
        assert (document.ingested_session_id, document.writing_session_id) == (
            brain.id,
            brain.id,
        )

    @pytest.mark.parametrize("kind", [CHAT_KIND, JOB_KIND])
    def test_a_save_after_its_brain_sessions_turn_ended_is_cut_at_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        kind: str,
    ) -> None:
        """A save that reaches the server once its session's turn ended, as an
        upload pilot-sync sends up again does: that session's still, its
        `turn` Version cut at once, and the document written by no session."""
        path = _bear_item(container, project, project_session, ANSWERED)
        brain = _brain(session, project, kind)
        turn_in_flight(session, brain)
        end_turns(session, brain)
        edited = ANSWERED.replace("title: Which tent?", "title: Which tent now?")

        response = fake_sidecar.put(
            path, edited.encode(), sha256_hex(ANSWERED), str(brain.id)
        )

        assert response.status_code == 204
        document = session.scalars(select(Document)).one()
        session.refresh(document)
        assert (document.ingested_session_id, document.writing_session_id) == (
            brain.id,
            None,
        )
        assert _versions(session, document) == [
            (VersionCause.BORN, ANSWERED, project_session.id),
            (VersionCause.TURN, edited, brain.id),
        ]

    def test_a_held_save_after_its_turn_ended_is_followed_up_by_no_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """It cuts nothing, and no turn's end is left to follow it up (F79):
        its errors stand for the next session of the project to meet."""
        path = _bear_item(container, project, project_session, ANSWERED)
        brain = _brain(session, project, CHAT_KIND)
        turn_in_flight(session, brain)
        end_turns(session, brain)

        response = fake_sidecar.put(
            path, BROKEN.encode(), sha256_hex(ANSWERED), str(brain.id)
        )

        assert response.status_code == 204
        assert int(response.headers["X-Pilot-Faults"]) > 0
        document = session.scalars(select(Document)).one()
        session.refresh(document)
        assert (document.ingested_session_id, document.writing_session_id) == (
            brain.id,
            None,
        )
        assert _versions(session, document) == [
            (VersionCause.BORN, ANSWERED, project_session.id)
        ]
        assert _told(session, path)
        (turn,) = session.scalars(select(Turn).where(Turn.session_id == brain.id))
        assert turn.ended_at is not None

    def test_a_save_no_session_held_is_no_sessions(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        edited = ANSWERED.replace("title: Which tent?", "title: Which tent now?")

        with caplog.at_level(logging.WARNING):
            response = fake_sidecar.put(path, edited.encode(), sha256_hex(ANSWERED))

        assert response.status_code == 204
        document = session.scalars(select(Document)).one()
        session.refresh(document)
        assert (document.ingested_session_id, document.writing_session_id) == (
            None,
            None,
        )
        assert caplog.text == ""

    @pytest.mark.parametrize(
        "writer", ["a work session", "another project's chat", "unknown", "garbled"]
    )
    def test_a_save_credited_to_anything_else_is_no_sessions_and_logged(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
        caplog: pytest.LogCaptureFixture,
        writer: str,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        credited = {
            "a work session": str(project_session.id),
            "another project's chat": str(_brain(session, other, CHAT_KIND).id),
            "unknown": str(uuid.uuid4()),
            "garbled": "not-a-session",
        }[writer]
        assert project_session.kind_code == WORK_KIND
        edited = ANSWERED.replace("title: Which tent?", "title: Which tent now?")

        with caplog.at_level(logging.WARNING):
            response = fake_sidecar.put(
                path, edited.encode(), sha256_hex(ANSWERED), credited
            )

        assert response.status_code == 204
        document = session.scalars(select(Document)).one()
        session.refresh(document)
        assert (document.ingested_session_id, document.writing_session_id) == (
            None,
            None,
        )
        assert document.published_text == edited
        assert (
            f"Sync PUT of {path}: the store's sidecar credits it to {credited!r}"
            in (caplog.text)
        )


class TestGetFile:
    """`GET /api/projects/sync/files/<path>` (design 1 §5.1)."""

    def test_a_document_is_its_bytes_and_hash(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)

        response = fake_sidecar.get(path)

        assert response.status_code == 200
        assert response.mimetype == "application/octet-stream"
        assert response.get_data() == ANSWERED.encode()
        assert _pilot_headers(response) == {"X-Pilot-Hash": sha256_hex(ANSWERED)}

    def test_a_held_document_is_its_ingest(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        broken = ANSWERED + "\n```question id=Q1\n"
        fake_sidecar.save(path, broken)

        response = fake_sidecar.get(path)

        assert response.get_data() == broken.encode()
        assert _pilot_headers(response) == {"X-Pilot-Hash": sha256_hex(broken)}

    def test_a_view_is_its_projection(
        self, container: ServiceContainer, fake_sidecar: FakeSidecar
    ) -> None:
        reference = container.view_service().reference()

        response = fake_sidecar.get("reference.json")

        assert response.status_code == 200
        assert response.get_data() == reference.text.encode()
        assert _pilot_headers(response) == {"X-Pilot-Hash": reference.hash}

    def test_a_path_of_no_syncing_project_is_404(
        self, fake_sidecar: FakeSidecar
    ) -> None:
        response = fake_sidecar.get("example/notes.md")

        assert response.status_code == 404
        assert response.json["code"] == "RECORD_NOT_FOUND"
