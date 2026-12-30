"""The app's two OpenAPI descriptions, each of the routes that its own instance validates,
and how the external API's refuses a request."""

from typing import Any

import pytest
from flask import Flask
from pydantic import BaseModel, field_validator, model_validator
from spectree import Response

from app.utils import spectree_config
from app.utils.flask_error_handlers import register_business_error_handlers

DOCS = "/api/projects/docs"


class ShipSchema(BaseModel):
    name: str
    masts: int = 1

    @field_validator("name")
    @classmethod
    def _one_word(cls, name: str) -> str:
        if " " in name:
            raise ValueError("a ship's name is one word")
        return name

    @model_validator(mode="after")
    def _the_raft_has_no_mast(self) -> "ShipSchema":
        if self.name == "Raft" and self.masts:
            raise ValueError("a raft has no mast")
        return self


class BadgeSchema(BaseModel):
    text: str


@pytest.fixture
def app_of_ships(monkeypatch: pytest.MonkeyPatch) -> Flask:
    """An app of the test's own, with a route by each of the two."""
    # What the modules of the API validate with stays as it was.
    for name in ("api", "external_api"):
        monkeypatch.setattr(spectree_config, name, getattr(spectree_config, name))
    app = Flask(__name__)
    register_business_error_handlers(app)
    spectree_config.configure_spectree(app)

    @app.post("/api/projects/ships")
    @spectree_config.external_api.validate(resp=Response(HTTP_200=ShipSchema))
    def ships(json: ShipSchema) -> Any:
        return json

    @app.get("/api/projects/badges")
    @spectree_config.api.validate(resp=Response(HTTP_200=BadgeSchema))
    def badges() -> Any:
        return BadgeSchema(text="Ahoy")

    @app.get("/health/readyz")
    def probe() -> str:
        return "ready"

    return app


def _description(app: Flask, docs: str) -> dict[str, Any]:
    document: dict[str, Any] = app.test_client().get(f"{docs}/openapi.json").get_json()
    return document


class TestTheDescriptions:
    def test_the_external_apis_has_the_routes_that_it_validates_alone(
        self, app_of_ships: Flask
    ) -> None:
        document = _description(app_of_ships, f"{DOCS}/external")

        assert document["info"]["title"] == "pilot API for services"
        assert set(document["paths"]) == {"/api/projects/ships"}

    def test_the_other_has_every_other_route(self, app_of_ships: Flask) -> None:
        document = _description(app_of_ships, DOCS)

        assert document["info"]["title"] == "pilot API"
        assert {
            path for path in document["paths"] if not path.startswith("/static")
        } == {"/api/projects/badges", "/health/readyz"}

    def test_the_external_apis_asks_for_a_token_at_every_call(
        self, app_of_ships: Flask
    ) -> None:
        document = _description(app_of_ships, f"{DOCS}/external")

        assert document["security"] == [{"BearerAuth": []}]
        assert document["components"]["securitySchemes"] == {
            "BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
        }

    def test_it_says_in_which_words_a_wrong_request_is_refused(
        self, app_of_ships: Flask
    ) -> None:
        paths = _description(app_of_ships, f"{DOCS}/external")["paths"]
        refusal = paths["/api/projects/ships"]["post"]["responses"]["400"]

        shape = refusal["content"]["application/json"]["schema"]["$ref"]
        assert "/ApiErrorResponseSchema." in shape

    @pytest.mark.parametrize("docs", [DOCS, f"{DOCS}/external"])
    def test_each_has_its_pages_beside_it(self, app_of_ships: Flask, docs: str) -> None:
        client = app_of_ships.test_client()

        for address in (docs, f"{docs}/"):
            sent_on = client.get(address)
            assert (sent_on.status_code, sent_on.location) == (302, f"{docs}/swagger/")
        page = client.get(f"{docs}/swagger/")
        assert page.status_code == 200
        assert f"{docs}/openapi.json" in page.get_data(as_text=True)


class TestARefusalOfTheExternalApi:
    """In the app's envelope and in words, whatever is wrong with the request."""

    def test_a_good_request_goes_through(self, app_of_ships: Flask) -> None:
        answer = app_of_ships.test_client().post(
            "/api/projects/ships", json={"name": "Ada", "rowers": 4}
        )

        assert (answer.status_code, answer.get_json()) == (
            200,
            {"name": "Ada", "masts": 1},
        )

    @pytest.mark.parametrize(
        ("body", "words"),
        [
            ({}, "name: Field required"),
            ({"name": "The Ada"}, "name: a ship's name is one word"),
            ({"name": "Raft"}, "a raft has no mast"),
            (
                {"name": 3, "masts": "two"},
                "name: Input should be a valid string; masts: Input should be a valid"
                " integer, unable to parse string as an integer",
            ),
        ],
        ids=["a value missing", "a wrong one", "two that don't fit", "two wrong ones"],
    )
    def test_it_says_which_value_is_wrong_and_why(
        self, app_of_ships: Flask, body: dict[str, Any], words: str
    ) -> None:
        answer = app_of_ships.test_client().post("/api/projects/ships", json=body)

        assert answer.status_code == 400
        assert answer.get_json() == {
            "error": words,
            "details": {"message": "The request contains invalid data"},
            "code": "VALIDATION_FAILED",
        }

    @pytest.mark.parametrize(
        "sent",
        [
            {"data": "{", "content_type": "application/json"},
            {"data": "[1]", "content_type": "application/json"},
            {"data": '{"name": "Ada"}', "content_type": "text/plain"},
            {"data": {"name": "Ada"}},
        ],
        ids=["broken", "a list", "said to be text", "a form"],
    )
    def test_it_says_that_a_body_is_no_json_object(
        self, app_of_ships: Flask, sent: dict[str, Any]
    ) -> None:
        answer = app_of_ships.test_client().post("/api/projects/ships", **sent)

        assert answer.status_code == 400
        assert (
            answer.get_json()["error"] == "The body of the request is not a JSON object"
        )
