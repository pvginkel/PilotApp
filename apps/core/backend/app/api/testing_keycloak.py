"""The fake Keycloak (`app/services/fake_keycloak.py`), for the suites.

A Core whose OIDC_ISSUER_URL is its own `/api/core/testing/keycloak` signs people in by
it with no process added. What stands under `/protocol/` and `/.well-known/` is
Keycloak's own, by its addresses; the rest is what a test has it do.
"""

from typing import Any
from urllib.parse import urlencode

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, Response, redirect, request

from app.schemas.testing_schema import KeycloakOutageSchema, KeycloakServiceSchema
from app.services.container import ServiceContainer
from app.services.fake_keycloak import FakeKeycloak, Person, Refusal

testing_keycloak_bp = Blueprint("keycloak", __name__, url_prefix="/keycloak")

# Keycloak's own part, which an outage takes away.
protocol_bp = Blueprint("protocol", __name__)

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title></head>
<body><h1>{title}</h1><form method="post">{fields}
<button type="submit">{title}</button></form></body></html>
"""

_FIELDS = "".join(
    f'<p><label>{label} <input name="{name}"{more}></label></p>'
    for name, label, more in (
        ("subject", "Subject", " required"),
        ("name", "Name", ""),
        ("email", "Email", ""),
        ("roles", "Roles", ' value="editor"'),
    )
)


@protocol_bp.before_request
@inject
def answer_nothing_while_away(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> Any:
    if not fake_keycloak.answers():
        return Response("Service Unavailable", 503, content_type="text/plain")
    return None


@protocol_bp.errorhandler(Refusal)
def answer_a_refusal(refusal: Refusal) -> tuple[dict[str, str], int]:
    return refusal.answer, refusal.status


@protocol_bp.route("/.well-known/openid-configuration", methods=["GET"])
@inject
def get_description(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> Any:
    return fake_keycloak.description()


@protocol_bp.route("/protocol/openid-connect/certs", methods=["GET"])
@inject
def get_keys(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> Any:
    return fake_keycloak.published_keys()


@protocol_bp.route("/protocol/openid-connect/auth", methods=["GET", "POST"])
@inject
def sign_in(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> Any:
    """The form of a sign-in, and what it leads to once it is filled in: the way back,
    with a code. Several roles have a space between them."""
    asked = request.args.to_dict()
    fake_keycloak.check_sign_in_request(asked)
    if request.method == "GET":
        return _PAGE.format(title="Sign in", fields=_FIELDS)
    person = Person(
        request.form["subject"],
        request.form.get("name") or None,
        request.form.get("email") or None,
        request.form.get("roles", "").split(),
    )
    code = fake_keycloak.fill_in(person, asked)
    back = urlencode({"state": asked.get("state", ""), "code": code})
    return redirect(f"{asked['redirect_uri']}?{back}")


@protocol_bp.route("/protocol/openid-connect/token", methods=["POST"])
@inject
def give_tokens(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> Any:
    return fake_keycloak.token(request.form.to_dict())


@protocol_bp.route("/protocol/openid-connect/logout", methods=["GET", "POST"])
@inject
def sign_out(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> Any:
    """The sign-out: at once where the hint says whose, and else by a form that asks."""
    hint = request.args.get("id_token_hint")
    if hint:
        fake_keycloak.sign_out(hint)
    elif request.method == "GET":
        return _PAGE.format(title="Sign out", fields="")
    return redirect(request.args["post_logout_redirect_uri"])


@testing_keycloak_bp.route("/outage", methods=["POST"])
@inject
def start_outage(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> tuple[str, int]:
    """Have Keycloak away until the DELETE of this address.

    Returns:
        204: It answers every call with an error, or silent, none
    """
    outage = KeycloakOutageSchema.model_validate(request.get_json())
    fake_keycloak.start_outage(silent=outage.silent)
    return "", 204


@testing_keycloak_bp.route("/outage", methods=["DELETE"])
@inject
def end_outage(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> tuple[str, int]:
    """Have Keycloak back, which answers those that still wait.

    Returns:
        204: It is
    """
    fake_keycloak.end_outage()
    return "", 204


@testing_keycloak_bp.route("/sign-ins", methods=["DELETE"])
@inject
def end_sign_ins(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> tuple[str, int]:
    """End every sign-in at Keycloak, so that it refuses to renew any.

    Returns:
        204: They are over. An access token is still good until its end
    """
    fake_keycloak.end_sign_ins()
    return "", 204


@testing_keycloak_bp.route("/key", methods=["POST"])
@inject
def change_key(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> tuple[str, int]:
    """Have Keycloak sign with a new key.

    Returns:
        204: It does from here on, and still publishes the old one
    """
    fake_keycloak.change_key()
    return "", 204


@testing_keycloak_bp.route("/services", methods=["POST"])
@inject
def add_service(
    fake_keycloak: FakeKeycloak = Provide[ServiceContainer.fake_keycloak],
) -> tuple[str, int]:
    """Give Keycloak a client that a service signs in as itself with.

    Returns:
        204: It has it, in place of one of the same name
    """
    service = KeycloakServiceSchema.model_validate(request.get_json())
    fake_keycloak.add_service(
        service.client_id, service.client_secret, service.roles, service.expires_in
    )
    return "", 204


testing_keycloak_bp.register_blueprint(protocol_bp)
