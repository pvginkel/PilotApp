"""The gate's bearer on a ``@public`` endpoint: the SSE stream alone reads one
(``@reads_bearer``), so that a client outside the browser follows the stream
with the token it calls the API with. Every other public endpoint leaves the
Authorization header unread, so that one checking a bearer of its own, the
store's sync, the collector's routes and Pilot's own work, keeps it to itself.

The rest of the gate is the template's and tested there."""

from typing import Any

import pytest
from flask import Flask, g
from flask.testing import FlaskClient

from app.utils.auth import authenticate_request, public, reads_bearer


@public
def _public_view() -> None:
    """A public endpoint."""


@public
@reads_bearer
def _bearer_view() -> None:
    """A public endpoint that reads a bearer."""


class TestReadsBearer:
    def test_the_stream_alone_of_the_public_endpoints_reads_a_bearer_at_both_addresses(
        self, app: Flask
    ) -> None:
        reading = {
            name
            for name, view in app.view_functions.items()
            if getattr(view, "is_public", False)
            and getattr(view, "reads_bearer", False)
        }

        assert reading == {"api.sse.stream", "api.ui.sse.stream"}

    @pytest.mark.parametrize(
        ("view", "subject"), [(_bearer_view, "editor-user"), (_public_view, None)]
    )
    def test_the_tolerant_gate_reads_the_bearer_for_it_alone(
        self, oidc_app: Flask, generate_test_jwt: Any, view: Any, subject: str | None
    ) -> None:
        token = generate_test_jwt(subject="editor-user", roles=["editor"])
        container = oidc_app.container

        with oidc_app.test_request_context(
            headers={"Authorization": f"Bearer {token}"}
        ):
            authenticate_request(
                container.auth_service(),
                container.config(),
                "GET",
                container.oidc_client_service(),
                view,
                throw_on_error=False,
                testing_service=container.testing_service(),
            )
            context = getattr(g, "auth_context", None)

        assert (context.subject if context else None) == subject

    def test_another_public_route_leaves_a_bearer_unread(
        self, oidc_client: FlaskClient, generate_test_jwt: Any
    ) -> None:
        """The self read answers 401 to a caller it resolved no one for, and
        200 to the same token as the cookie."""
        token = generate_test_jwt(subject="editor-user", roles=["editor"])

        by_bearer = oidc_client.get(
            "/api/projects/ui/auth/self", headers={"Authorization": f"Bearer {token}"}
        )
        oidc_client.set_cookie("access_token", token)
        by_cookie = oidc_client.get("/api/projects/ui/auth/self")

        assert by_bearer.status_code == 401
        assert by_cookie.status_code == 200
        assert by_cookie.get_json()["subject"] == "editor-user"
