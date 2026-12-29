"""A testing endpoint that sets the dashboard engine's timeout (F154.5) on
the running app, so that a spec meets the engine's refusal of a read: outside
the tests only its environment sets it, at boot (TEST-6). It also holds By's
counts after their first statement, so that a spec sees the task between
its progress and its end; holds a series' events strip or refuses it alone,
its series answered (F164.6); and sets the answers' limits, a series' points
and dots, a list's items and the reader's calls and batch, so that a spec
reads what the page says past each on a few rows (F154.1, F165.1, F165.7)."""

from dataclasses import asdict
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.app_config import AppSettings
from app.dashboard.bounds import Bounds, Holdable
from app.dashboard.limits import Limits
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.testing_dashboard_bounds import DashboardBoundsSchema
from app.services.container import ServiceContainer
from app.utils.spectree_config import api

testing_dashboard_bounds_bp = Blueprint(
    "testing_dashboard_bounds",
    __name__,
    url_prefix="/api/projects/testing/dashboard-bounds",
)


@testing_dashboard_bounds_bp.before_request
def check_testing_mode() -> Any:
    """Reject requests when the server is not running in testing mode."""
    from app.api.testing_guard import reject_if_not_testing

    return reject_if_not_testing()


@testing_dashboard_bounds_bp.route("", methods=["PUT"])
@api.validate(
    json=DashboardBoundsSchema,
    resp=SpectreeResponse(
        HTTP_200=DashboardBoundsSchema,
        HTTP_400=ApiErrorResponseSchema,
    ),
)
@inject
def put_dashboard_bounds(
    app_config: AppSettings = Provide[ServiceContainer.app_config],
    bounds: Bounds = Provide[ServiceContainer.dashboard_bounds],
    limits: Limits = Provide[ServiceContainer.dashboard_limits],
) -> Any:
    """Set the engine's timeout and its answers' limits; each left out, the
    one the app booted with. The reads that start from here on take them. And
    its holds: held, By's counts wait after their first statement, and a
    series' events strip before its one, until the next PUT; the strip refused,
    its read is, one that was held among them; left out, none waits and none
    is refused.

    Returns:
        200: What the app now holds: the timeout, the holds and the limits
        400: A timeout that is not above zero, a hold not true or false, a
            strip neither held nor refused, or a limit below one
    """
    data = DashboardBoundsSchema.model_validate(request.get_json())
    bounds.timeout_seconds = (
        data.timeout_seconds or app_config.dashboard_statement_timeout_seconds
    )
    # The refusal first: a strip let go of its hold then meets it.
    refused: list[Holdable] = ["strip"] if data.strip == "refused" else []
    bounds.refuse(*refused)
    held: list[Holdable] = []
    if data.hold:
        held.append("counts")
    if data.strip == "held":
        held.append("strip")
    bounds.hold(*held)
    limits.points = data.points or Limits.points
    limits.dots = data.dots or Limits.dots
    limits.items = data.items or Limits.items
    limits.calls = data.calls or Limits.calls
    limits.batch = data.batch or Limits.batch
    return DashboardBoundsSchema(
        timeout_seconds=bounds.timeout_seconds,
        hold=data.hold,
        strip=data.strip,
        **asdict(limits),
    ).model_dump()
