"""The signed-in person: who they are on the record, the handle they choose
at their first sign-in (F137), on their profile their alarms switch (F142.1)
and their switch *Join projects started on my behalf* (F134.2), a browser's
notifications, its subscription turned on and off there (F146), and what of
their notifications may stand on a device of theirs (F94.3)."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.people import (
    AlarmsSwitchSchema,
    HandleChoiceSchema,
    JoinCallsSwitchSchema,
    SelfResponseSchema,
)
from app.schemas.web_push import (
    PushEndpointQuerySchema,
    PushSubscriptionSchema,
    StandingNotificationsSchema,
)
from app.services.container import ServiceContainer
from app.services.notification_settings_service import NotificationSettingsService
from app.services.people_service import (
    PeopleService,
    handle_prefill,
    initials,
    self_response,
    token_name,
)
from app.services.push_subscription_service import PushSubscriptionService
from app.services.standing_notification_service import StandingNotificationService
from app.utils.spectree_config import api

people_bp = Blueprint("people", __name__, url_prefix="/people")


@people_bp.route("/self", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=SelfResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    )
)
@inject
def get_self(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Read the signed-in person, recording the sign-in on their row.

    A person with a row has its name (unless the token carries none), email
    and last seen refreshed. One without is at their first sign-in: the
    answer has no handle and no slot, and the prefill for the handle step. A
    service user's row is read and never written: its handle and its name,
    with no slot and neither switch.

    Returns:
        200: The signed-in person
        401: No one is signed in
        403: The caller lacks the editor role
    """
    auth = caller()
    person = people_service.record_sign_in(auth)
    if person is not None:
        return self_response(person).model_dump()
    name = token_name(auth)
    return SelfResponseSchema(
        handle=None,
        handle_prefill=handle_prefill(name),
        name=name,
        initials=None if name is None else initials(name),
        avatar_slot=None,
        alarms=None,
        join_calls=None,
    ).model_dump()


@people_bp.route("/self/handle", methods=["POST"])
@api.validate(
    json=HandleChoiceSchema,
    resp=SpectreeResponse(
        HTTP_201=SelfResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def choose_handle(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Choose the signed-in person's handle, which puts them on the record.

    Returns:
        201: The person, with their handle and avatar slot
        400: The handle is not lower-case letters, digits and hyphens
        401: No one is signed in
        403: The caller lacks the editor role
        409: The handle is Pilot's or another person's, or the caller has
            one, a service user's included
    """
    choice = HandleChoiceSchema.model_validate(request.get_json())
    person = people_service.choose_handle(caller(), choice.handle)
    return self_response(person).model_dump(), 201


@people_bp.route("/self/push-subscriptions", methods=["POST"])
@api.validate(
    json=PushSubscriptionSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def subscribe_browser(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    push_subscription_service: PushSubscriptionService = Provide[
        ServiceContainer.push_subscription_service
    ],
) -> Any:
    """Turn the signed-in person's notifications on in a browser: its
    subscription, written for them (F146.1, F146.2; DB 311). An endpoint
    another person held is theirs from now on.

    Returns:
        204: The browser's subscription is the person's
        400: The subscription is not a browser's: an endpoint that is no
            http(s) address, or keys that are not a P-256 key and a 16-octet
            secret in base64url
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle
    """
    body = PushSubscriptionSchema.model_validate(request.get_json())
    person = people_service.require_person(
        caller(), "turn your notifications on in this browser"
    )
    push_subscription_service.subscribe(
        person, body.endpoint, body.keys.p256dh, body.keys.auth
    )
    return "", 204


@people_bp.route("/self/push-subscriptions", methods=["DELETE"])
@api.validate(
    query=PushEndpointQuerySchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def unsubscribe_browser(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    push_subscription_service: PushSubscriptionService = Provide[
        ServiceContainer.push_subscription_service
    ],
) -> Any:
    """Turn the signed-in person's notifications off in a browser, or sign it
    out: their subscription of the endpoint deleted (F146.1, F146.3; DB 311).
    Another person's of it stays; one they do not hold is nothing to delete.

    Returns:
        204: The person holds no subscription of the endpoint
        400: The endpoint is missing, or no http(s) address
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle
    """
    query = PushEndpointQuerySchema.model_validate(request.args.to_dict())
    person = people_service.require_person(
        caller(), "turn your notifications off in this browser"
    )
    push_subscription_service.unsubscribe(person, query.endpoint)
    return "", 204


@people_bp.route("/self/standing-notifications", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=StandingNotificationsSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def get_standing_notifications(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    standing_notification_service: StandingNotificationService = Provide[
        ServiceContainer.standing_notification_service
    ],
) -> Any:
    """Read what may stand on a device of the signed-in person's, and when it
    was read (F94.3; DB 642): the device closes every other notification of
    Pilot's pushed before then.

    Returns:
        200: The tags that may stand, and when they were read
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle
    """
    person = people_service.require_person(
        caller(), "read which notifications may stand on your devices"
    )
    standing = standing_notification_service.may_stand(person.id)
    return StandingNotificationsSchema(
        tags=list(standing.tags), read_at=standing.read_at
    ).model_dump(mode="json")


@people_bp.route("/self/alarms", methods=["PUT"])
@api.validate(
    json=AlarmsSwitchSchema,
    resp=SpectreeResponse(
        HTTP_200=SelfResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def switch_alarms(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    notification_settings_service: NotificationSettingsService = Provide[
        ServiceContainer.notification_settings_service
    ],
) -> Any:
    """Turn the signed-in person's alarms switch (F142.1).

    Off pushes them no alarm, and on alarms on the next condition that comes
    to hold: the outage once it has held its time (five minutes by default),
    or the week's usage halt.

    Returns:
        200: The person, with the switch as turned
        400: The switch is not true or false
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle
    """
    choice = AlarmsSwitchSchema.model_validate(request.get_json())
    person = people_service.require_person(caller(), "turn your alarms switch")
    notification_settings_service.switch_alarms(person, choice.alarms)
    return self_response(person).model_dump()


@people_bp.route("/self/join-calls", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=JoinCallsSwitchSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_join_calls(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Read where the signed-in person's switch *Join projects started on my
    behalf* stands (F134.2), which is this app's own: Core, which has the
    rest of the person, knows nothing of it.

    Returns:
        200: The switch
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle
        503: Core does not say who the caller is
    """
    person = people_service.require_person(
        caller(), "read your switch for projects started on your behalf"
    )
    return JoinCallsSwitchSchema(join_calls=person.join_calls).model_dump()


@people_bp.route("/self/join-calls", methods=["PUT"])
@api.validate(
    json=JoinCallsSwitchSchema,
    resp=SpectreeResponse(
        HTTP_200=JoinCallsSwitchSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    ),
)
@inject
def switch_join_calls(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Turn the signed-in person's switch *Join projects started on my
    behalf* (F134.2).

    On makes them a member of every project a call starts from now on; off
    keeps them out of those, but for one whose call names them. A project a
    call started before the turn keeps its members.

    Returns:
        200: The switch as turned
        400: The switch is not true or false
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle
        503: Core does not say who the caller is
    """
    choice = JoinCallsSwitchSchema.model_validate(request.get_json())
    person = people_service.require_person(
        caller(), "turn your switch for projects started on your behalf"
    )
    people_service.switch_join_calls(person, choice.join_calls)
    return choice.model_dump()
