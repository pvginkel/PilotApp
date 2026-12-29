"""The Users, for the apps that keep a copy of them."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_core_client.people import UsersQuerySchema, UsersSchema
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService
from app.utils.spectree_config import api

people_bp = Blueprint("people", __name__, url_prefix="/people")


@people_bp.route("", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=UsersSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def get_users(
    query: UsersQuerySchema,
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Every User of Pilot, or the one who signs in with a subject.

    An app starts its copy with all of them, and follows Core's events from the number on
    that is given with them. It asks for one where somebody signs in whom its copy
    doesn't have yet. That one is not there where the list is empty: a person who has not
    chosen a handle yet, or a program that is no service user.
    """
    return people_service.users(query.subject)
