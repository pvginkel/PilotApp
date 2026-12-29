"""The testing endpoints that make a person or a service user, for whom nobody signs in or
runs a command.

They answer on every STAGE but prd, whatever FLASK_ENV says, since the checks on the dev
stage make their people by them. So they are not behind the guard of the suites' other
endpoints (`testing_guard.py`), and ask for the sign-in of a person who is let in, as the
screen's do.
"""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request

from app.config import Settings
from app.exceptions import RouteNotAvailableException
from app.schemas.testing_people_schema import (
    InventedPersonCreateSchema,
    InventedPersonSchema,
    ServiceUserSchema,
)
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService
from app.services.test_data_service import TestDataService
from app.utils.auth import authenticate_person, public
from app.utils.flask_error_handlers import build_error_response

testing_people_bp = Blueprint("testing_people", __name__, url_prefix="/testing")


# The gate of the API would ask for a service's token here, so each endpoint is @public.
@testing_people_bp.before_request
@inject
def let_a_person_in_but_on_prd(
    auth_service: AuthService = Provide[ServiceContainer.auth_service],
    config: Settings = Provide[ServiceContainer.config],
) -> Any:
    """Refuse everybody on prd, which an unset STAGE is too outside testing and
    development, and elsewhere whoever isn't signed in with the role that lets them in."""
    if config.stage == "prd":
        exception = RouteNotAvailableException(
            "The testing endpoints that make people are not available on prd"
        )
        return build_error_response(
            exception.message,
            {"message": "They require a STAGE other than prd"},
            code=exception.error_code,
            status_code=400,
        )
    authenticate_person(auth_service, config)
    return None


@testing_people_bp.route("/people", methods=["POST"])
@public
@inject
def create_person(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Make a person as the handle step does, by a subject that nobody signs in with.

    Returns:
        201: The person, with the place in the colours that they took
        400: The handle is not lower-case letters, digits and hyphens
        409: The handle is Pilot's or somebody else's
    """
    asked = InventedPersonCreateSchema.model_validate(request.get_json())
    person = test_data_service.person(asked.handle, asked.name)
    return InventedPersonSchema.model_validate(person).model_dump(), 201


@testing_people_bp.route("/service-users", methods=["POST"])
@public
@inject
def create_service_user(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Make a service user as `create-service-user` does.

    Returns:
        201: The service user
        400: The handle is not lower-case letters, digits and hyphens, or the name or the
            subject is blank
        409: The handle is Pilot's or a User's, or the subject is a User's
    """
    asked = ServiceUserSchema.model_validate(request.get_json())
    made = people_service.make_service_user(asked.handle, asked.name, asked.subject)
    return ServiceUserSchema.model_validate(made).model_dump(), 201
