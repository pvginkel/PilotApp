"""The server that a stage runs. That a route can take a web socket there is in
`test_web_socket.py`."""

import http.client
from collections.abc import Iterator
from typing import Any

import httpx
from werkzeug import Request, Response

from tests.support.servers import on_the_stages_server, until


class TestMakeProductionServer:
    def test_a_stream_hears_at_once_that_its_page_is_gone(self) -> None:
        gone: list[bool] = []

        @Request.application
        def app(request: Request) -> Response:
            is_gone = request.environ["waitress.client_disconnected"]

            def said() -> Iterator[str]:
                yield "ready"
                until(is_gone, "the word that the page is gone")
                gone.append(True)

            return Response(said())

        with on_the_stages_server(app) as url:
            with httpx.stream("GET", url, timeout=10) as answer:
                assert next(answer.iter_text()) == "ready"
                assert gone == []
            until(lambda: gone == [True], "the end of the stream")

    def test_the_page_server_says_who_calls_and_at_which_address(self) -> None:
        def app(environ: Any, start_response: Any) -> list[bytes]:
            start_response("200 OK", [("Content-Type", "text/plain")])
            said = ("REMOTE_ADDR", "wsgi.url_scheme", "HTTP_HOST")
            return [" ".join(environ[each] for each in said).encode()]

        with on_the_stages_server(app) as url:
            answer = httpx.get(
                url,
                headers={
                    "X-Forwarded-For": "192.0.2.7",
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-Host": "pilot.example.com",
                },
            )

        assert answer.text == "192.0.2.7 https pilot.example.com"

    def test_a_line_goes_on_behind_a_web_socket_that_was_refused(self) -> None:
        @Request.application
        def app(request: Request) -> Response:
            return Response(request.path, 401 if request.path == "/refused" else 200)

        with on_the_stages_server(app) as url:
            address = httpx.URL(url)
            line = http.client.HTTPConnection(address.host, address.port, timeout=10)
            line.request(
                "GET",
                "/refused",
                headers={"Connection": "Upgrade", "Upgrade": "websocket"},
            )
            refused = line.getresponse()
            assert (refused.status, refused.read()) == (401, b"/refused")
            its_socket = line.sock

            line.request("GET", "/next")

            assert line.getresponse().read() == b"/next"
            assert line.sock is its_socket
            line.close()
