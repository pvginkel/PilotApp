"""The transport of the controller's client, its failures, its probe and its readiness, against the fake over real HTTP (design 2 §12, §14)."""

import json
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from app.agents.controller_fleet_stream import SessionsFrame
from app.core_exceptions import ExternalServiceException
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import (
    ControllerProblem,
    ControllerUnreachable,
)
from app.services.health_service import CheckStatus, HealthService
from tests.support.controller_answers import ENV, problem, scripted
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ControllerClient,
    ServedFakeController,
    client_at,
)
from tests.support.serving import Serving
from tests.support.tls import InventedCa, invent_ca


class TestControllerTransport:
    # -- What the controller answers that no fake does ------------------------

    def test_a_problem_no_caller_switches_on_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        outage = ControllerOutage()
        with scripted(*problem(500, "internal")) as url:
            client = client_at(url, "t", health_service, outage)
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.list_environments()

        assert not isinstance(caught.value, ControllerProblem | ControllerUnreachable)
        assert (
            caught.value.cause
            == "the controller answered 500 internal: a scripted problem"
        )
        # The controller answered, about the call (review O2).
        assert not outage.holds

    @pytest.mark.parametrize(
        ("status", "problem_type"),
        [(502, "worker-unreachable"), (503, "environment-unreadable")],
    )
    def test_a_5xx_carrying_the_controllers_own_problem_turns_no_outage_on(
        self, health_service: HealthService, status: int, problem_type: str
    ) -> None:
        outage = ControllerOutage()
        with scripted(*problem(status, problem_type)) as url:
            client = client_at(url, "t", health_service, outage)
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.list_sessions(ENV)

        assert not isinstance(caught.value, ControllerUnreachable)
        assert not outage.holds

    @pytest.mark.parametrize(
        ("status", "content_type"),
        [
            ("502 Bad Gateway", "text/html"),
            ("503 Service Unavailable", "text/html"),
            ("504 Gateway Timeout", "text/plain"),
        ],
    )
    def test_an_ingress_5xx_is_the_controller_not_answering(
        self, health_service: HealthService, status: str, content_type: str
    ) -> None:
        outage = ControllerOutage()
        body = [b"<html><body><h1>Bad Gateway</h1></body></html>"]
        with scripted(status, [("Content-Type", content_type)], body) as url:
            client = client_at(url, "t", health_service, outage)
            with pytest.raises(ControllerUnreachable) as caught:
                client.environments.start_environment(ENV)

        assert caught.value.cause == (
            f"the controller did not answer: {status}, not the controller's own"
        )
        assert outage.holds

    def test_a_problem_type_under_another_status_is_not_switched_on(
        self, health_service: HealthService
    ) -> None:
        with scripted(*problem(500, "not-found")) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.get_environment(ENV)

        assert not isinstance(caught.value, ControllerProblem)

    def test_a_routers_404_is_not_an_unknown_environment(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"detail":"Not Found"}']
        with scripted(
            "404 Not Found", [("Content-Type", "application/json")], body
        ) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.get_environment(ENV)

        assert not isinstance(caught.value, ControllerProblem)
        assert caught.value.cause == "the controller answered 404: Not Found"

    def test_an_unexpected_success_status_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        with scripted("200 OK", [("Content-Type", "application/json")], [b"{}"]) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.sessions.send_message(ENV, "claude-1", "Check the badge.")

        assert caught.value.cause.startswith("the controller answered 200")

    def test_a_problem_no_caller_switches_on_carries_its_detail(
        self, health_service: HealthService
    ) -> None:
        body = json.dumps(
            {"type": "internal", "title": "a fault", "detail": "the log holds it"}
        )
        with scripted(
            "500 Internal Server Error",
            [("Content-Type", "application/problem+json")],
            [body.encode()],
        ) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.read_file(ENV, "/work/a.md")

        assert caught.value.cause == (
            "the controller answered 500 internal: a fault; the log holds it"
        )

    def test_an_answer_that_does_not_parse_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"items": [{"envId": "x"}], "unprojectable": []}']
        with scripted("200 OK", [("Content-Type", "application/json")], body) as url:
            client = client_at(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.environments.list_environments()

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_a_controller_that_does_not_answer_is_unreachable(
        self, health_service: HealthService
    ) -> None:
        outage = ControllerOutage()
        client = client_at("http://127.0.0.1:9", "t", health_service, outage)

        with pytest.raises(ControllerUnreachable) as caught:
            client.environments.list_environments()

        assert caught.value.cause.startswith("the controller did not answer")
        assert outage.holds

    def test_a_call_that_times_out_is_the_controller_not_answering(
        self, health_service: HealthService
    ) -> None:
        def silent(environ: Any, start_response: Callable[..., Any]) -> Iterable[bytes]:
            time.sleep(3)
            start_response("200 OK", [("Content-Type", "application/json")])
            return [b"{}"]

        outage = ControllerOutage()
        serving = Serving(silent)
        try:
            client = client_at(serving.url, "t", health_service, outage)
            # The probe waits 2 s for its answer.
            with pytest.raises(ControllerUnreachable) as caught:
                client.transport.probe()
        finally:
            serving.close()

        assert "timed out" in caught.value.cause
        assert outage.holds

    @pytest.mark.parametrize("answer", ["none", "ingress"])
    def test_a_controller_out_as_a_whole_is_unreachable(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        answer: str,
    ) -> None:
        fake_controller.outage(answer=answer)

        with pytest.raises(ControllerUnreachable) as caught:
            controller_client.environments.list_environments()

        assert caught.value.cause.startswith("the controller did not answer")
        assert controller_outage.holds

    def test_a_response_stream_that_drops_once_answered_turns_no_outage_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        session_name: str,
    ) -> None:
        controller_client.sessions.send_message(ENV, session_name, "Check the badge.")
        stream = controller_client.sessions.open_response_stream(ENV, session_name, 0)
        threading.Timer(0.3, running.drop_streams).start()

        with stream, pytest.raises(ExternalServiceException) as caught:
            list(stream)

        assert not isinstance(caught.value, ControllerUnreachable)
        assert not controller_outage.holds

    def test_the_probe_returns_once_the_controller_answers(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_client.transport.probe()

        assert not controller_outage.holds

    def test_the_probe_of_a_controller_out_is_unreachable(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
    ) -> None:
        fake_controller.outage(answer="ingress")

        with pytest.raises(ControllerUnreachable):
            controller_client.transport.probe()

        assert controller_outage.holds

    # -- Readiness ----------------------------------------------------------

    @pytest.mark.usefixtures("ample_checks")
    def test_its_readiness_check_reports_the_controller(
        self,
        app: Flask,
        fake_controller: ServedFakeController,
        health_service: HealthService,
    ) -> None:
        client_at(
            fake_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
        )

        with app.app_context():
            body, status = health_service.check_readyz()

        assert status == 200
        assert body["checks"]["controller"]["status"] == "ok"

    def test_a_controller_down_degrades_readiness_without_failing_it(
        self, app: Flask, health_service: HealthService
    ) -> None:
        client_at("http://127.0.0.1:9", "t", health_service, ControllerOutage())

        with app.app_context():
            body, status = health_service.check_readyz()

        assert status == 200
        assert body["status"] == "degraded"
        assert body["checks"]["controller"]["status"] == "error"

    def test_check_readiness_reads_the_controllers_own_readyz(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"status":"not-ready","checks":{}}']
        with scripted(
            "503 Unavailable", [("Content-Type", "application/json")], body
        ) as url:
            result = client_at(
                url, "t", health_service, ControllerOutage()
            ).transport.check_readiness()

        assert result.status is CheckStatus.ERROR
        assert result.detail == "the controller answered 503"


class TestControllerTls:
    """The controller's certificate is verified against `ca_file`: the homelab's
    authority signs `kubecoder.home`'s, and no public root does."""

    @pytest.fixture
    def authority(self, tmp_path: Path) -> InventedCa:
        return invent_ca(tmp_path)

    @pytest.fixture
    def tls_controller(self, authority: InventedCa) -> Iterator[ServedFakeController]:
        fake = ServedFakeController(keepalive_seconds=0.2, tls=authority)
        try:
            yield fake
        finally:
            fake.close()

    @pytest.mark.usefixtures("ample_checks")
    def test_a_controller_its_ca_file_vouches_for_is_reached(
        self,
        app: Flask,
        authority: InventedCa,
        tls_controller: ServedFakeController,
        health_service: HealthService,
    ) -> None:
        tls_controller.add_environment(ENV, name="Example", status="running")
        client = client_at(
            tls_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
            ca_file=authority.ca_file,
        )

        environments = client.environments.list_environments().items
        with client.environments.open_fleet_stream() as stream:
            frames = iter(stream)
            next(frames)
            seed = next(frames)
        with app.app_context():
            body, _ = health_service.check_readyz()

        assert [environment.env_id for environment in environments] == [ENV]
        assert seed == SessionsFrame(env_id=ENV, sessions=())
        assert body["checks"]["controller"]["status"] == "ok"

    @pytest.mark.parametrize(
        "ca_file", ["none", "another-authority"], ids=["default-trust", "another-ca"]
    )
    def test_a_certificate_its_ca_file_does_not_vouch_for_is_refused(
        self,
        tmp_path: Path,
        tls_controller: ServedFakeController,
        health_service: HealthService,
        ca_file: str,
    ) -> None:
        other = None
        if ca_file == "another-authority":
            directory = tmp_path / "other"
            directory.mkdir()
            other = invent_ca(directory).ca_file
        client = client_at(
            tls_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
            ca_file=other,
        )

        with pytest.raises(ExternalServiceException) as caught:
            client.environments.list_environments()

        assert "CERTIFICATE_VERIFY_FAILED" in caught.value.cause
