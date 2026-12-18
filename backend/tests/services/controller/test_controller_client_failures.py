"""The controller's client's failures, its probe and readiness, against the fake over real HTTP (design 2 §12, §14)."""

import json
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from werkzeug.serving import make_server

from app.core_exceptions import ExternalServiceException
from app.services.controller_client import ControllerClient
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
    HeadlessCreateRequest,
)
from app.services.controller_stream import SessionsFrame
from app.services.health_service import CheckStatus, HealthService
from tests.services.controller.support import ENV, _problem, _scripted
from tests.support.fake_controller import FAKE_CONTROLLER_TOKEN, ServedFakeController
from tests.support.tls import InventedCa, invent_ca


class TestControllerClient:
    @pytest.fixture
    def boxed_name(
        self, running: ServedFakeController, controller_client: ControllerClient
    ) -> str:
        """A boxed session in ``ENV``, idle: ``/work/Example`` its read-only
        cwd and ``/work/Projects/acme`` its one writable folder."""
        running.put_file(ENV, "/work/Example/notes.md", b"Notes.")
        running.put_file(ENV, "/work/Projects/acme/notes.md", b"Notes.")
        request = HeadlessCreateRequest(
            cwd="Example",
            sandbox_read_only_cwd=True,
            sandbox_writable_dirs=["/work/Projects/acme"],
        )
        return controller_client.create_headless_session(ENV, request).name

    @pytest.mark.parametrize(
        "call",
        [
            lambda client: client.read_file(ENV, "/work/a.md"),
            lambda client: client.write_file(ENV, "/work/a.md", b"a"),
            lambda client: client.delete_file(ENV, "/work/a.md"),
            lambda client: client.list_folder_files(ENV, "/work"),
        ],
        ids=["read", "write", "delete", "list"],
    )
    def test_a_file_route_of_an_unreadable_environment_turns_no_outage_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        call: Callable[[ControllerClient], Any],
    ) -> None:
        running.unreadable(ENV)

        with pytest.raises(ControllerProblem) as caught:
            call(controller_client)

        assert caught.value.problem_type is ControllerProblemType.ENVIRONMENT_UNREADABLE
        assert not controller_outage.holds

    @pytest.mark.parametrize(
        "call",
        [
            lambda client: client.read_file(ENV, "/work/a.md"),
            lambda client: client.write_file(ENV, "/work/a.md", b"a"),
            lambda client: client.delete_file(ENV, "/work/a.md"),
            lambda client: client.list_folder_files(ENV, "/work"),
        ],
        ids=["read", "write", "delete", "list"],
    )
    def test_a_file_route_of_a_controller_out_is_unreachable(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        call: Callable[[ControllerClient], Any],
    ) -> None:
        running.outage()

        with pytest.raises(ControllerUnreachable):
            call(controller_client)

        assert controller_outage.holds

    # -- What the controller answers that no fake does ------------------------

    def test_a_problem_no_caller_switches_on_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        outage = ControllerOutage()
        with _scripted(*_problem(500, "internal")) as url:
            client = ControllerClient(url, "t", health_service, outage)
            with pytest.raises(ExternalServiceException) as caught:
                client.list_environments()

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
        with _scripted(*_problem(status, problem_type)) as url:
            client = ControllerClient(url, "t", health_service, outage)
            with pytest.raises(ExternalServiceException) as caught:
                client.list_sessions(ENV)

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
        with _scripted(status, [("Content-Type", content_type)], body) as url:
            client = ControllerClient(url, "t", health_service, outage)
            with pytest.raises(ControllerUnreachable) as caught:
                client.start_environment(ENV)

        assert caught.value.cause == (
            f"the controller did not answer: {status}, not the controller's own"
        )
        assert outage.holds

    def test_a_problem_type_under_another_status_is_not_switched_on(
        self, health_service: HealthService
    ) -> None:
        with _scripted(*_problem(500, "not-found")) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.get_environment(ENV)

        assert not isinstance(caught.value, ControllerProblem)

    def test_a_routers_404_is_not_an_unknown_environment(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"detail":"Not Found"}']
        with _scripted(
            "404 Not Found", [("Content-Type", "application/json")], body
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.get_environment(ENV)

        assert not isinstance(caught.value, ControllerProblem)
        assert caught.value.cause == "the controller answered 404: Not Found"

    def test_an_unexpected_success_status_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        with _scripted(
            "200 OK", [("Content-Type", "application/json")], [b"{}"]
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.send_message(ENV, "claude-1", "Check the badge.")

        assert caught.value.cause.startswith("the controller answered 200")

    def test_a_problem_no_caller_switches_on_carries_its_detail(
        self, health_service: HealthService
    ) -> None:
        body = json.dumps(
            {"type": "internal", "title": "a fault", "detail": "the log holds it"}
        )
        with _scripted(
            "500 Internal Server Error",
            [("Content-Type", "application/problem+json")],
            [body.encode()],
        ) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.read_file(ENV, "/work/a.md")

        assert caught.value.cause == (
            "the controller answered 500 internal: a fault; the log holds it"
        )

    def test_an_answer_that_does_not_parse_is_a_failing_upstream(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"items": [{"envId": "x"}], "unprojectable": []}']
        with _scripted("200 OK", [("Content-Type", "application/json")], body) as url:
            client = ControllerClient(url, "t", health_service, ControllerOutage())
            with pytest.raises(ExternalServiceException) as caught:
                client.list_environments()

        assert caught.value.cause.startswith("the controller's answer does not parse")

    def test_a_controller_that_does_not_answer_is_unreachable(
        self, health_service: HealthService
    ) -> None:
        outage = ControllerOutage()
        client = ControllerClient("http://127.0.0.1:9", "t", health_service, outage)

        with pytest.raises(ControllerUnreachable) as caught:
            client.list_environments()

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
        server = make_server("127.0.0.1", 0, silent, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = ControllerClient(
                f"http://127.0.0.1:{server.server_port}", "t", health_service, outage
            )
            # The probe waits 2 s for its answer.
            with pytest.raises(ControllerUnreachable) as caught:
                client.probe()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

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
            controller_client.list_environments()

        assert caught.value.cause.startswith("the controller did not answer")
        assert controller_outage.holds

    def test_a_response_stream_that_drops_once_answered_turns_no_outage_on(
        self,
        running: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
        session_name: str,
    ) -> None:
        controller_client.send_message(ENV, session_name, "Check the badge.")
        stream = controller_client.open_response_stream(ENV, session_name, 0)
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
        controller_client.probe()

        assert not controller_outage.holds

    def test_the_probe_of_a_controller_out_is_unreachable(
        self,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_outage: ControllerOutage,
    ) -> None:
        fake_controller.outage(answer="ingress")

        with pytest.raises(ControllerUnreachable):
            controller_client.probe()

        assert controller_outage.holds

    # -- Readiness ----------------------------------------------------------

    def test_its_readiness_check_reports_the_controller(
        self,
        app: Flask,
        fake_controller: ServedFakeController,
        health_service: HealthService,
    ) -> None:
        ControllerClient(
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
        ControllerClient("http://127.0.0.1:9", "t", health_service, ControllerOutage())

        with app.app_context():
            body, status = health_service.check_readyz()

        assert status == 200
        assert body["status"] == "degraded"
        assert body["checks"]["controller"]["status"] == "error"

    def test_check_readiness_reads_the_controllers_own_readyz(
        self, health_service: HealthService
    ) -> None:
        body = [b'{"status":"not-ready","checks":{}}']
        with _scripted(
            "503 Unavailable", [("Content-Type", "application/json")], body
        ) as url:
            result = ControllerClient(
                url, "t", health_service, ControllerOutage()
            ).check_readiness()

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

    def test_a_controller_its_ca_file_vouches_for_is_reached(
        self,
        app: Flask,
        authority: InventedCa,
        tls_controller: ServedFakeController,
        health_service: HealthService,
    ) -> None:
        tls_controller.add_environment(ENV, name="Example", status="running")
        client = ControllerClient(
            tls_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
            ca_file=authority.ca_file,
        )

        environments = client.list_environments().items
        with client.open_fleet_stream() as stream:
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
        client = ControllerClient(
            tls_controller.url,
            FAKE_CONTROLLER_TOKEN,
            health_service,
            ControllerOutage(),
            ca_file=other,
        )

        with pytest.raises(ExternalServiceException) as caught:
            client.list_environments()

        assert "CERTIFICATE_VERIFY_FAILED" in caught.value.cause
