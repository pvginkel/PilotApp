"""Core's events, for the apps that follow it."""

import warnings
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from pilot_core_client.events import EventsQuerySchema
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.event_stream_service import EventStreamService
from app.utils.spectree_config import api

events_bp = Blueprint("events", __name__, url_prefix="/events")

# The call is described and not validated: Spectree would read an answer to its end to
# validate it, and a stream has none. It warns that such an endpoint gets no argument by
# its annotation, which this one has none of.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    _described = api.validate(
        query=EventsQuerySchema,
        resp=SpectreeResponse(
            HTTP_200=(
                None,
                "The stream, as text/event-stream. An event has three fields: id, its"
                " number, event, its kind, and data, its data as JSON. A comment is a"
                " sign of life",
            ),
            HTTP_400=ApiErrorResponseSchema,
            HTTP_401=ApiErrorResponseSchema,
            HTTP_403=ApiErrorResponseSchema,
            HTTP_409=(
                ApiErrorResponseSchema,
                "Core never gave the number out, EVENT_NEVER_GIVEN_OUT: its database was"
                " made anew or set back, and the caller starts again with the whole",
            ),
            HTTP_503=ApiErrorResponseSchema,
        ),
        skip_validation=True,
    )


@events_bp.route("", methods=["GET"])
@_described
@inject
def follow_events(
    event_stream_service: EventStreamService = Provide[
        ServiceContainer.event_stream_service
    ],
) -> Any:
    """Every event after a number, in order, and then each new one as it comes.

    The stream has no end. One that breaks off is asked for again, with the number of the
    last event that was handled. It says something every 15 seconds, a sign of life where
    there is no event, and ends where Core stops.

    There is one kind, person_changed: a User is new, or has another name, email or
    setting for the alarms. Its data is the User whole, in the shape that the call for the
    Users gives one in. A kind that the caller doesn't know is to be passed over.
    """
    asked = EventsQuerySchema.model_validate(request.args.to_dict())
    answer = event_stream_service.answer(asked.after)
    # Its status goes beside it, since Spectree makes a 200 of any other. It would read the
    # body of a Flask response to its end, and leaves that of this one alone.
    return answer, answer.status_code
