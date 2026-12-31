"""What the line guard finds, for Playwright (app/utils/line_guard.py): a backend
under LINE_GUARD keeps each statement and each transaction with tables of both
sides of the line between Agents' side and the rest, and each spec's teardown
takes them (frontend/tests/support/fixtures.ts) and fails on any; and one made
for a spec of the guard. Guarded by reject_if_not_testing(): FLASK_ENV=testing on a
stage other than prd.
"""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException
from app.extensions import db
from app.services.container import ServiceContainer
from app.utils.line_guard import LineGuard

PREFIX = "/api/projects/testing/line-guard"

testing_line_guard_bp = Blueprint("testing_line_guard", __name__, url_prefix=PREFIX)


@testing_line_guard_bp.before_request
def check_testing_mode() -> Any:
    """Reject requests when the server is not running in testing mode."""
    from app.api.testing_guard import reject_if_not_testing

    return reject_if_not_testing()


@testing_line_guard_bp.route("/take", methods=["POST"])
@inject
def take_crossings(
    line_guard: LineGuard = Provide[ServiceContainer.line_guard],
) -> Any:
    """What crossed the line since the last take, each told with its statements,
    their tables and where they were sent, the guard keeping none.

    Refused where the guard is not installed, so that a backend without LINE_GUARD
    fails the spec rather than passing it unwatched.
    """
    if not line_guard.installed:
        raise InvalidOperationException(
            "take what the line guard found", "LINE_GUARD is not set"
        )
    return {"crossings": [crossing.describe() for crossing in line_guard.drain()]}


@testing_line_guard_bp.route("/cross", methods=["POST"])
@inject
def cross_the_line(
    db_session: Session = Provide[ServiceContainer.db_session],
) -> Any:
    """Read a table of each side in the request's transaction, for a spec of the
    guard: no route of the app's does.

    Returns:
        204: Crossed
    """
    of_each_side = {table.schema: table for table in db.metadata.sorted_tables}
    for table in of_each_side.values():
        db_session.execute(select(func.count()).select_from(table)).all()
    return "", 204
