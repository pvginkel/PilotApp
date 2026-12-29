"""The sign-in's way out and its way back: the address it hands Keycloak to come
back to, and what it leaves in the browser."""

from http.cookies import Morsel, SimpleCookie
from typing import Any
from urllib.parse import parse_qs, urlsplit

from flask.testing import FlaskClient

LOGIN = "/api/projects/ui/auth/login"
LOGOUT = "/api/projects/ui/auth/logout"
SELF = "/api/projects/ui/auth/self"

COOKIES = ("access_token", "refresh_token", "id_token")
"""What a sign-in leaves in the browser."""


def _cookies(headers: list[str]) -> dict[str, Morsel[str]]:
    """Each cookie of the `Set-Cookie` headers, by its name."""
    return {
        name: cookie
        for header in headers
        for name, cookie in SimpleCookie(header).items()
    }


class TestLogin:
    def test_keycloak_is_handed_an_address_that_the_backend_answers_as_the_way_back(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(LOGIN, query_string={"redirect": "/"})

        assert response.status_code == 302
        [handed] = parse_qs(urlsplit(response.location).query)["redirect_uri"]
        origin = urlsplit(handed)
        assert (origin.scheme, origin.netloc) == ("http", "localhost")
        # Keycloak's code is missing, which only the way back asks for.
        answer = oidc_client.get(origin.path)
        assert answer.status_code == 400
        assert "Missing 'code' parameter in callback" in answer.get_data(as_text=True)


class TestGetCurrentUser:
    def test_it_is_who_signed_in_by_the_cookie_that_the_sign_in_left(
        self, oidc_client: FlaskClient, generate_test_jwt: Any
    ) -> None:
        assert oidc_client.get(SELF).status_code == 401
        token = generate_test_jwt(subject="subject-ada", roles=["editor"])
        oidc_client.set_cookie("access_token", token, path="/")

        response = oidc_client.get(SELF)

        assert response.status_code == 200
        assert response.get_json()["subject"] == "subject-ada"


class TestLogout:
    def test_it_clears_the_three_cookies_that_a_sign_in_leaves_for_the_whole_host(
        self, oidc_client: FlaskClient
    ) -> None:
        for name in COOKIES:
            oidc_client.set_cookie(name, "left-by-a-sign-in", path="/")

        response = oidc_client.get(LOGOUT)

        assert response.status_code == 302
        cleared = _cookies(response.headers.getlist("Set-Cookie"))
        # A sign-in sets them by the same settings (`get_cookie_kwargs`): no
        # `Domain`, so for the host alone, and the path of all its addresses.
        assert {
            name: (cookie.value, cookie["path"], cookie["domain"], cookie["max-age"])
            for name, cookie in cleared.items()
        } == dict.fromkeys(COOKIES, ("", "/", "", "0"))
        assert [oidc_client.get_cookie(name) for name in COOKIES] == [None] * 3
