"""The SSE stream, the browser's at GET /api/projects/ui/sse/stream and another
program's at GET /api/projects/sse/stream, admits only Pilot's `editor`.

The stream itself (401 for a missing or invalid token, the request id, the
testing hook, heartbeats, disconnects, the local admin) is the template's and
tested there. These are Pilot's role cases: the app reads and writes as
`editor` alone, so a caller without it is refused 403 before the connection is
registered, and a refused stream never receives an event. Every answer is a
`200` stream: an accepted one starts with `ready`, a refused one carries one
`rejected` event and ends. The token is the access-token cookie, as an
`EventSource` sends it, or the bearer a client outside the browser calls the
API with, which the stream takes as the API's gate does, a service user's
among them; Flask's test client reads the stream a frame at a time
(`buffered=False`).

The frames the browser times its stream by are Pilot's too (F149): `ready`
names the heartbeat's cadence, and an idle stream sends a `heartbeat` event,
which a browser sees, where the template's comment reached no page.
"""

import json
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch

import jwt
import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app.config import Environment, Settings
from app.database import scoped_session
from app.engine.bus import ProjectChanged, WorkMoved
from app.models import Project, Session, User
from app.services.project_event_service import ProjectEventService
from app.services.sse_connection_manager import SSEConnectionManager
from app.utils.after_commit import clear_after_commit_callbacks

HEARTBEAT = "event: heartbeat\ndata:\n\n"
REJECTED = {
    401: 'event: rejected\ndata: {"status":401,"message":"UNAUTHORIZED"}\n\n',
    403: 'event: rejected\ndata: {"status":403,"message":"FORBIDDEN"}\n\n',
}


SCREENS = "/api/projects/ui/sse/stream"
EXTERNAL = "/api/projects/sse/stream"


class _Streams:
    """The app under test, its connection manager, a spy on `on_connect` and the
    address its streams are opened at."""

    def __init__(self, app: Flask, on_connect: MagicMock, address: str) -> None:
        self.app = app
        self.address = address
        self.client = app.test_client()
        self.on_connect = on_connect
        self.manager: SSEConnectionManager = app.container.sse_connection_manager()
        self.heartbeat: int = app.container.config().sse_heartbeat_interval
        self.ready = f'event: ready\ndata: {{"heartbeat":{self.heartbeat}}}\n\n'

    @contextmanager
    def open(
        self, request_id: str, token: str | None = None, *, bearer: str | None = None
    ) -> Iterator[Iterator[str]]:
        """Open a stream as the token, the access-token cookie, and the bearer,
        the Authorization header; closing it on exit is the browser going."""
        self.client.set_cookie("theme", "dark")
        if token is not None:
            self.client.set_cookie("access_token", token)
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
        response = self.client.get(
            f"{self.address}?request_id={request_id}",
            headers=headers,
            buffered=False,
        )
        assert response.status_code == 200
        assert response.mimetype == "text/event-stream"
        try:
            yield (chunk.decode() for chunk in response.response)
        finally:
            response.close()

    def session_token(self, roles: list[str], subject: str = "session-user") -> str:
        return str(
            self.app.container.testing_service().create_session(subject, roles=roles)
        )

    def subject_of(
        self, request_id: str, token: str | None = None, *, bearer: str | None = None
    ) -> str | None:
        """Connect as the token: the subject the connection is bound to."""
        with self.open(request_id, token, bearer=bearer) as frames:
            assert next(frames) == self.ready
            info = self.manager.get_connection_info(request_id)
            assert info is not None
            return info.subject

    def assert_refused(
        self,
        request_id: str,
        token: str | None = None,
        *,
        bearer: str | None = None,
        status: int = 403,
    ) -> None:
        """Refused in-stream, 403 unless told otherwise, and never registered."""
        with self.open(request_id, token, bearer=bearer) as frames:
            assert next(frames) == REJECTED[status]
            assert next(frames, None) is None
        self.on_connect.assert_not_called()
        assert not self.manager.has_connection(request_id)


def _streams(app: Flask, address: str = SCREENS) -> Generator[_Streams]:
    testing_service = app.container.testing_service()
    manager = app.container.sse_connection_manager()
    # The forced-error hook is class-level state: drain it around each test.
    testing_service.consume_forced_sse_connect_error()
    with patch.object(manager, "on_connect", wraps=manager.on_connect) as on_connect:
        yield _Streams(app, on_connect, address)
    testing_service.consume_forced_sse_connect_error()


@pytest.fixture
def oidc(oidc_app: Flask) -> Generator[_Streams]:
    yield from _streams(oidc_app)


@pytest.fixture
def local(app: Flask) -> Generator[_Streams]:
    yield from _streams(app)


class TestWithOidc:
    @pytest.mark.parametrize("roles", [[], ["admin"], ["reader"]])
    def test_token_without_editor_is_refused_403(
        self, oidc: _Streams, generate_test_jwt: Any, roles: list[str]
    ) -> None:
        oidc.assert_refused("req-role", generate_test_jwt(roles=roles))

    def test_editor_token_is_accepted_and_bound(
        self, oidc: _Streams, generate_test_jwt: Any
    ) -> None:
        token = generate_test_jwt(subject="editor-user", roles=["editor"])

        assert oidc.subject_of("req-ok", token) == "editor-user"
        oidc.on_connect.assert_called_once()

    def test_test_session_without_editor_is_refused_403(self, oidc: _Streams) -> None:
        oidc.assert_refused("req-ts", oidc.session_token(roles=["admin"]))

    def test_test_session_with_editor_is_accepted_and_bound(
        self, oidc: _Streams
    ) -> None:
        token = oidc.session_token(roles=["editor"], subject="session-editor")

        assert oidc.subject_of("req-ts-ok", token) == "session-editor"


def _client_credentials_token(
    settings: Settings, generate_test_jwt: Any, subject: str, roles: list[str]
) -> str:
    """A client-credentials token of a service user's client: the app's
    audience, its client roles, and no name or email."""
    now = int(time.time())
    return jwt.encode(
        {
            "sub": subject,
            "iss": settings.oidc_issuer_url,
            "aud": settings.oidc_audience,
            "iat": now,
            "exp": now + 3600,
            "resource_access": {settings.oidc_audience: {"roles": roles}},
        },
        generate_test_jwt.private_key,
        algorithm="RS256",
        headers={"kid": "test-key-id"},
    )


class TestABearer:
    """A client outside the browser opens the stream with the bearer it calls
    the API with: the stream takes it as the API's gate does, and refuses it
    as it refuses the cookie's token, in-stream and never registered. It does so
    at both its addresses, by one handler."""

    @pytest.fixture(params=[EXTERNAL, SCREENS], ids=["external", "the-screens"])
    def oidc(
        self, request: pytest.FixtureRequest, oidc_app: Flask
    ) -> Generator[_Streams]:
        yield from _streams(oidc_app, request.param)

    @pytest.fixture
    def fleet(
        self, test_settings: Settings, generate_test_jwt: Any, service_user: User
    ) -> str:
        assert service_user.subject is not None
        return _client_credentials_token(
            test_settings, generate_test_jwt, service_user.subject, ["editor"]
        )

    def test_a_service_users_token_is_accepted_and_bound(
        self, oidc: _Streams, fleet: str, service_user: User
    ) -> None:
        assert oidc.subject_of("req-fleet", bearer=fleet) == service_user.subject
        oidc.on_connect.assert_called_once()

    def test_a_persons_token_is_accepted_and_bound(
        self, oidc: _Streams, generate_test_jwt: Any
    ) -> None:
        token = generate_test_jwt(subject="editor-user", roles=["editor"])

        assert oidc.subject_of("req-person", bearer=token) == "editor-user"

    def test_a_test_session_is_accepted_and_bound(self, oidc: _Streams) -> None:
        token = oidc.session_token(roles=["editor"], subject="session-editor")

        assert oidc.subject_of("req-ts", bearer=token) == "session-editor"

    @pytest.mark.parametrize(
        "flaw", ["expired", "invalid_signature", "invalid_issuer", "invalid_audience"]
    )
    def test_a_token_the_api_would_not_authenticate_is_refused_401(
        self, oidc: _Streams, generate_test_jwt: Any, flaw: str
    ) -> None:
        token = generate_test_jwt(roles=["editor"], **{flaw: True})

        oidc.assert_refused("req-401", bearer=token, status=401)

    def test_a_service_users_token_without_editor_is_refused_403(
        self,
        oidc: _Streams,
        test_settings: Settings,
        generate_test_jwt: Any,
        service_user: User,
    ) -> None:
        assert service_user.subject is not None
        token = _client_credentials_token(
            test_settings, generate_test_jwt, service_user.subject, ["reader"]
        )

        oidc.assert_refused("req-403", bearer=token)

    @pytest.mark.parametrize("roles", [[], ["admin"], ["reader"]])
    def test_a_token_without_editor_is_refused_403(
        self, oidc: _Streams, generate_test_jwt: Any, roles: list[str]
    ) -> None:
        oidc.assert_refused("req-role", bearer=generate_test_jwt(roles=roles))

    def test_the_cookie_comes_before_the_bearer(
        self, oidc: _Streams, generate_test_jwt: Any, fleet: str
    ) -> None:
        cookie = generate_test_jwt(subject="cookie-user", roles=["editor"])

        assert oidc.subject_of("req-both", cookie, bearer=fleet) == "cookie-user"

    def test_a_service_users_stream_hears_every_projects_change_and_move(
        self,
        oidc: _Streams,
        fleet: str,
        session: DbSession,
        person: User,
        project: Project,
        project_session: Session,
    ) -> None:
        """The project's two events reach the service user's stream on every
        project, though it is a member of none."""
        container = oidc.app.container
        container.record_service().place_work(project, project_session, "Camp")
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        clear_after_commit_callbacks()
        bus = container.engine_bus()
        events = ProjectEventService(container, bus, oidc.manager)
        try:
            with oidc.open("req-fleet", bearer=fleet) as frames:
                assert next(frames) == oidc.ready
                with scoped_session(container):
                    bus.emit(ProjectChanged(project.id))
                    bus.emit(ProjectChanged(other.id))
                    bus.emit(WorkMoved(project.id, project_session.id))
                # Queued before the read, so no heartbeat comes between them
                read = [next(frames) for _ in range(3)]
        finally:
            bus.unsubscribe(events.deliver)

        assert HEARTBEAT not in read
        heard = [json.loads(frame.removeprefix("data: ")) for frame in read]
        assert [(event["type"], event["payload"]["project_id"]) for event in heard] == [
            ("project_changed", str(project.id)),
            ("project_changed", str(other.id)),
            ("work_moved", str(project.id)),
        ]
        assert heard[2]["payload"]["item_id"] == str(project_session.id)


class TestWithoutOidc:
    def test_test_session_without_editor_is_refused_403(self, local: _Streams) -> None:
        local.assert_refused("req-ts", local.session_token(roles=["admin"]))

    def test_test_session_with_editor_is_accepted_and_bound(
        self, local: _Streams
    ) -> None:
        token = local.session_token(roles=["editor"], subject="session-editor")

        assert local.subject_of("req-ts-ok", token) == "session-editor"


class TestTheFramesTheBrowserTimes:
    def test_ready_names_the_heartbeat_s_cadence(self, local: _Streams) -> None:
        with local.open("req-ready", local.session_token(roles=["editor"])) as frames:
            event, data, _, _ = next(frames).split("\n")

        assert event == "event: ready"
        assert json.loads(data.removeprefix("data: ")) == {"heartbeat": local.heartbeat}

    def test_an_idle_stream_sends_a_heartbeat_event_each_cadence(
        self, local: _Streams
    ) -> None:
        with local.open("req-idle", local.session_token(roles=["editor"])) as frames:
            assert next(frames) == local.ready
            started = time.perf_counter()

            assert next(frames) == HEARTBEAT
            assert time.perf_counter() - started >= local.heartbeat
            assert next(frames) == HEARTBEAT

    def test_a_production_backend_beats_every_five_seconds(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("SSE_HEARTBEAT_INTERVAL", raising=False)

        settings = Settings.load(Environment(FLASK_ENV="production", _env_file=None))

        assert settings.sse_heartbeat_interval == 5

    def test_a_cadence_that_is_not_positive_is_refused(self) -> None:
        with pytest.raises(ValueError):
            Environment(SSE_HEARTBEAT_INTERVAL=0, _env_file=None)
