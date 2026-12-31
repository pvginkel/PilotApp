"""The fake controller served over real HTTP, as the client meets the real one."""

import json
from dataclasses import dataclass
from pathlib import Path

from dependency_injector import providers
from werkzeug.wrappers import Request, Response

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import EnvironmentStatus
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_sessions import ControllerSessions
from app.services.controller_transport import ControllerTransport
from app.services.fake_controller import FakeController
from app.services.health_service import HealthService
from tests.support.serving import Serving
from tests.support.tls import InventedCa

FAKE_CONTROLLER_TOKEN = "fake-controller-token"

_RAW = Path(__file__).resolve().parent.parent / "fixtures" / "raw"


def raw_turn(name: str) -> list[str]:
    """The lines of `tests/fixtures/raw/<name>.jsonl`, an invented turn in the
    shapes of `claude`'s stream-json."""
    return (_RAW / f"{name}.jsonl").read_text().splitlines()


class ServedFakeController(FakeController):
    """The fake, served on a free port of 127.0.0.1 by a thread of its own;
    `url` is its base URL. With `tls` it serves HTTPS under that authority's
    certificate."""

    def __init__(self, keepalive_seconds: float, tls: InventedCa | None = None) -> None:
        super().__init__(FAKE_CONTROLLER_TOKEN, keepalive_seconds)
        ssl_context = None
        if tls is not None:
            ssl_context = (str(tls.cert_file), str(tls.key_file))
        self._serving = Serving(self, ssl_context)
        self.url = self._serving.url

    def close(self) -> None:
        super().close()
        self._serving.close()


class SlowStop(ServedFakeController):
    """The fake, whose stop leaves the environment `stopping` until a settled
    `GET` finds it `stop_settles_to`; `stopping` there answers as a wait run
    out does."""

    def __init__(self, stop_settles_to: EnvironmentStatus = "stopped") -> None:
        super().__init__(keepalive_seconds=0.2)
        self.stop_settles_to = stop_settles_to

    def _stop(self, request: Request, env_id: str) -> Response:
        response = super()._stop(request, env_id)
        if response.status_code == 202:
            self.set_status(env_id, "stopping")
        return response

    def _get_environment(self, request: Request, env_id: str) -> Response:
        stopping = self.environment(env_id).status == "stopping"
        if stopping and request.args.get("wait") == "settled":
            if self.stop_settles_to == "stopping":
                return Response(
                    json.dumps(self.environment(env_id).to_json()),
                    status=200,
                    content_type="application/json",
                )
            self.set_status(env_id, self.stop_settles_to)
        return super()._get_environment(request, env_id)


@dataclass(frozen=True)
class ControllerClient:
    """The real client of the controller, whole: its two halves and the transport
    that they stand on."""

    transport: ControllerTransport
    environments: ControllerEnvironments
    """Agents' half, on environments and the files in them."""
    sessions: ControllerSessions


def client_at(
    base_url: str,
    token: str,
    health_service: HealthService,
    outage: ControllerOutage,
    ca_file: Path | None = None,
) -> ControllerClient:
    """The real client on the controller at ``base_url``, no container's."""
    transport = ControllerTransport(base_url, token, health_service, outage, ca_file)
    return ControllerClient(
        transport, ControllerEnvironments(transport), ControllerSessions(transport)
    )


def client_of(
    container: ServiceContainer, fake_controller: ServedFakeController
) -> ControllerClient:
    """The real client on ``fake_controller``, made ``container``'s client. Its
    readiness check is on a health service of its own."""
    client = client_at(
        fake_controller.url,
        FAKE_CONTROLLER_TOKEN,
        HealthService(
            lifecycle_coordinator=container.lifecycle_coordinator(),
            settings=container.config(),
        ),
        container.controller_outage(),
    )
    give_client(container, client)
    return client


def give_client(container: ServiceContainer, client: ControllerClient) -> None:
    """``client`` made ``container``'s."""
    container.controller_transport.override(providers.Object(client.transport))
    container.controller_environments.override(providers.Object(client.environments))
    container.controller_sessions.override(providers.Object(client.sessions))


def client_in(container: ServiceContainer) -> ControllerClient:
    """The client ``container`` has now."""
    return ControllerClient(
        container.controller_transport(),
        container.controller_environments(),
        container.controller_sessions(),
    )
