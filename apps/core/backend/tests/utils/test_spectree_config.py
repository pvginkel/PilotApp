"""The two OpenAPI descriptions, made of one app's routes: each has those of its
own API alone, with the shapes that they use and no other."""

from typing import Any

import pytest
from flask import Flask
from pydantic import BaseModel
from spectree import Response

from app.utils import spectree_config


class HarbourSchema(BaseModel):
    name: str


class ShipSchema(BaseModel):
    harbour: HarbourSchema


class BadgeSchema(BaseModel):
    text: str


class ProbeSchema(BaseModel):
    status: str


@pytest.fixture
def app_of_ships(monkeypatch: pytest.MonkeyPatch) -> Flask:
    """An app of the test's own with a route at each kind of address."""
    # What the modules of the API validate with stays as it was.
    monkeypatch.setattr(spectree_config, "api", spectree_config.api)
    app = Flask(__name__)
    api = spectree_config.configure_spectree(app)

    def answers(rule: str, schema: type[BaseModel], **options: Any) -> None:
        def view() -> Any:
            return {}

        app.add_url_rule(
            rule,
            endpoint=rule.strip("/").replace("/", "_"),
            view_func=api.validate(resp=Response(HTTP_200=schema))(view),
            **options,
        )

    answers("/api/core/ships", ShipSchema)
    answers("/api/core/public/harbours", HarbourSchema)
    answers("/api/core/ui/badges", BadgeSchema)
    answers("/api/core/testing/badges", BadgeSchema)
    answers("/health/readyz", ProbeSchema)
    answers("/api/core/ships/calls", HarbourSchema, websocket=True)
    answers("/health/calls", ProbeSchema, websocket=True)
    return app


def _description(app: Flask, address: str) -> dict[str, Any]:
    answer = app.test_client().get(address)
    assert answer.status_code == 200
    document: dict[str, Any] = answer.get_json()
    return document


def _shapes(document: dict[str, Any]) -> set[str]:
    """The names of the document's schemas, without the hash of their module's."""
    return {
        ".".join(part for i, part in enumerate(name.split(".")) if i != 1)
        for name in document["components"]["schemas"]
    }


class TestConfigureSpectree:
    def test_the_external_one_has_what_a_service_and_anyone_calls(
        self, app_of_ships: Flask
    ) -> None:
        document = _description(app_of_ships, "/api/core/docs/openapi.json")

        assert document["info"]["title"] == "pilot-core API"
        assert set(document["paths"]) == {
            "/api/core/ships",
            # A web socket's, which is asked for by a call too.
            "/api/core/ships/calls",
            "/api/core/public/harbours",
        }
        assert _shapes(document) == {
            "ShipSchema",
            "ShipSchema.HarbourSchema",
            "HarbourSchema",
            "ValidationError",
            "ValidationError.ValidationErrorElement",
        }

    def test_the_internal_one_has_what_the_screen_calls(
        self, app_of_ships: Flask
    ) -> None:
        document = _description(app_of_ships, "/api/core/ui/docs/openapi.json")

        assert document["info"]["title"] == "pilot-core UI API"
        assert set(document["paths"]) == {"/api/core/ui/badges"}
        assert _shapes(document) == {
            "BadgeSchema",
            "ValidationError",
            "ValidationError.ValidationErrorElement",
        }

    @pytest.mark.parametrize("docs", ["/api/core/docs", "/api/core/ui/docs"])
    def test_both_say_how_a_token_is_carried(
        self, app_of_ships: Flask, docs: str
    ) -> None:
        document = _description(app_of_ships, f"{docs}/openapi.json")

        assert document["components"]["securitySchemes"] == {
            "BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
        }
