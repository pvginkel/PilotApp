"""A Core that signs people in, as one does on a stage but for its Keycloak: the fake
that it serves itself in testing mode, over a port of its own."""

import threading
from collections.abc import Callable, Iterable
from http.cookies import Morsel, SimpleCookie
from typing import Any

import httpx
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.serving import BaseWSGIServer, make_server
from werkzeug.test import TestResponse

from app.config import Settings
from app.services.container import ServiceContainer
from app.services.fake_keycloak import FakeKeycloak

CLIENT = "example-app"
SECRET = "the-secret-of-the-example-app"

PROJECTS = "example-projects"
"""The client that Projects signs in with as itself."""

AWAY = ("there is none", "it is silent", "it answers an error")
"""How Keycloak is away: no connection, no answer in time, or an error of its own."""

type Json = dict[str, Any]


class SigningCore:
    """Core with sign-in on, answering at `url` too, from where it is asked by its own
    calls to Keycloak and by the client package. A test calls it by `browser()`."""

    def __init__(
        self,
        build: Callable[[dict[str, Any]], Flask],
        *,
        in_place_of: "SigningCore | None" = None,
        **other: Any,
    ) -> None:
        """`build` makes the app with these settings, and `other` in place of one. A Core
        that comes `in_place_of` another one, which is stopped, has its address and its
        Keycloak."""
        self._server = _server(
            0 if in_place_of is None else in_place_of._server.port, _nothing_yet
        )
        self.url = f"http://127.0.0.1:{self._server.port}"
        self.app = build(
            {
                "oidc_enabled": True,
                "oidc_issuer_url": f"{self.url}/api/core/testing/keycloak",
                "oidc_client_id": CLIENT,
                "oidc_client_secret": SECRET,
                "oidc_audience": CLIENT,
                **other,
            }
        )
        if in_place_of is not None:
            self.container.fake_keycloak.override(in_place_of.keycloak)
        # As Core does on its start, which the suite leaves out: of two calls that need one
        # at the same moment, each would make its own.
        self.container.auth_service()
        self.container.channels_service()
        self._server.app = self.app
        self._listen()

    @property
    def container(self) -> ServiceContainer:
        container: ServiceContainer = self.app.container  # type: ignore[attr-defined]
        return container

    @property
    def settings(self) -> Settings:
        return self.container.config()

    @property
    def keycloak(self) -> FakeKeycloak:
        return self.container.fake_keycloak()

    def browser(self) -> FlaskClient:
        """A browser of nobody's, with its own cookies."""
        return self.app.test_client()

    def signed_in(self, **person: Any) -> FlaskClient:
        """The browser of someone who is signed in, by default with the role that lets
        them in."""
        browser = self.browser()
        asked = {"subject": "subject-ada", "roles": ["editor"], **person}
        answer = browser.post("/api/core/testing/auth/session", json=asked)
        assert answer.status_code == 201, answer.get_data(as_text=True)
        return browser

    def services_token(
        self, roles: Iterable[str] = ("editor",), client: str = "the-ferry"
    ) -> str:
        """The token of a program that calls as itself, by default with the role that lets
        it in, and one that is none of Pilot's apps."""
        self.keycloak.add_service(client, "its-secret", list(roles))
        token: str = self.keycloak.token(
            {
                "grant_type": "client_credentials",
                "client_id": client,
                "client_secret": "its-secret",
            }
        )["access_token"]
        return token

    def take_keycloak_away(self, how: str) -> None:
        """`how` is one of `AWAY`."""
        if how == "there is none":
            self.stop()
            return
        self.keycloak.start_outage(silent=how == "it is silent")
        # What is no answer in time comes sooner than on a stage.
        self.container.oidc_client_service()._http.timeout = httpx.Timeout(0.5)

    def bring_keycloak_back(self) -> None:
        self.keycloak.end_outage()
        if self._stopped:
            self.start_again()

    def stop(self) -> None:
        """Nothing answers at `url` from here on."""
        self._server.shutdown()
        self._thread.join()
        self._server.server_close()
        self._stopped = True

    def start_again(self) -> None:
        self._server = _server(self._server.port, self.app)
        self._listen()

    def _listen(self) -> None:
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(0.01,), daemon=True
        )
        self._thread.start()
        self._stopped = False


def _server(port: int, app: Any) -> BaseWSGIServer:
    return make_server("127.0.0.1", port, app, threaded=True)


def _nothing_yet(environ: Any, start_response: Any) -> Iterable[bytes]:
    raise AssertionError("called before its app was built")


def bearer(token: str) -> dict[str, str]:
    """The header that a token goes in where another app or program calls."""
    return {"Authorization": f"Bearer {token}"}


def persons_token(browser: FlaskClient) -> str:
    """The token of whoever is signed in there."""
    cookie = browser.get_cookie("access_token")
    assert cookie is not None
    return cookie.value


def cookies_set(answer: TestResponse) -> dict[str, Morsel[str]]:
    """Each cookie that the answer sets, by its name."""
    return {
        name: cookie
        for header in answer.headers.getlist("Set-Cookie")
        for name, cookie in SimpleCookie(header).items()
    }
