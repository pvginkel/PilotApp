"""The person who is signed in, as the page asks for them: who they are, the handle that
they choose at their first sign-in, and their alarms."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.models import User, UserKind
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.people_schema import (
    AlarmsSwitchSchema,
    HandleChoiceSchema,
    SelfResponseSchema,
)
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService, token_name
from app.utils.names import handle_prefill, initials
from app.utils.spectree_config import api

people_self_bp = Blueprint("people_self", __name__, url_prefix="/people/self")


def _as_shown(user: User) -> SelfResponseSchema:
    return SelfResponseSchema(
        handle=user.handle,
        handle_prefill=None,
        name=user.name,
        initials=initials(user.name),
        avatar_slot=user.avatar_slot,
        alarms=user.alarms if user.kind_code is UserKind.PERSON else None,
    )


@people_self_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=SelfResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_self(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Read who is signed in, which records the sign-in.

    A person's name, unless their token has none, their email and when they were last seen
    become what the token says now. Whoever has no handle yet is at their first sign-in:
    nothing is written of them, and the answer has what the handle step begins with. Of a
    service user nothing is written either.

    Returns:
        200: Who is signed in
        401: Nobody is
        403: Whoever is lacks the role editor
        503: No token can be checked yet
    """
    signed_in = caller()
    user = people_service.record_sign_in(signed_in)
    if user is not None:
        return _as_shown(user).model_dump()
    name = token_name(signed_in)
    return SelfResponseSchema(
        handle=None,
        handle_prefill=handle_prefill(name),
        name=name,
        initials=None if name is None else initials(name),
        avatar_slot=None,
        alarms=None,
    ).model_dump()


@people_self_bp.route("/handle", methods=["POST"])
@api.validate(
    json=HandleChoiceSchema,
    resp=SpectreeResponse(
        HTTP_201=SelfResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    ),
)
@inject
def choose_handle(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Choose the handle of the person who is signed in, which makes them a User.

    Returns:
        201: The person, with their handle and their place in the colours
        400: The handle is not lower-case letters, digits and hyphens
        401: Nobody is signed in
        403: Whoever is lacks the role editor
        409: The handle is Pilot's or somebody else's, or the caller has one already or is
            a service
        503: No token can be checked yet
    """
    choice = HandleChoiceSchema.model_validate(request.get_json())
    person = people_service.choose_handle(caller(), choice.handle)
    return _as_shown(person).model_dump(), 201


@people_self_bp.route("/alarms", methods=["PUT"])
@api.validate(
    json=AlarmsSwitchSchema,
    resp=SpectreeResponse(
        HTTP_200=SelfResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    ),
)
@inject
def switch_alarms(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Turn the alarms of the person who is signed in on or off.

    Off, no alarm is pushed to them. On again, they get one for the next condition that
    comes to hold.

    Returns:
        200: The person, with their alarms as turned
        400: The switch is not true or false
        401: Nobody is signed in
        403: Whoever is lacks the role editor
        409: The caller has not chosen a handle, or is a service user
        503: No token can be checked yet
    """
    choice = AlarmsSwitchSchema.model_validate(request.get_json())
    person = people_service.switch_alarms(caller(), choice.alarms)
    return _as_shown(person).model_dump()
