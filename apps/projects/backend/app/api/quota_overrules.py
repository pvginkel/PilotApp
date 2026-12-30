"""A person's overrule of the week's usage halt (F135.2, F135.11; DB Quota
Overrule): the gold bar's button, which today's page presses with a body and a page
of Core's conditions without one, and the usage ring's popover's, which make one
ahead of its halt and take it back."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.models.reference import OverruleKind
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.quota_overrules import (
    QuotaOverruleDoneSchema,
    QuotaOverruleRequestSchema,
    QuotaOverruleSchema,
)
from app.services.condition_words import overrule_words
from app.services.container import ServiceContainer
from app.services.quota_overrule_service import QuotaOverruleService
from app.utils.spectree_config import api

quota_overrules_bp = Blueprint(
    "quota_overrules", __name__, url_prefix="/quota-overrules"
)


@quota_overrules_bp.route("", methods=["POST"])
@api.validate(
    json=QuotaOverruleRequestSchema,
    resp=SpectreeResponse(
        HTTP_201=QuotaOverruleSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def make_quota_overrule(
    quota_overrule_service: QuotaOverruleService = Provide[
        ServiceContainer.quota_overrule_service
    ],
) -> Any:
    """Overrule the week's usage halt, as the signed-in person, now or, with
    `ahead_of`, ahead of the next one, a pre-approval.

    The allowance's target is the latest reading's week share plus the
    allowance, at most the second limit; run-out's is the wall. The overrule
    holds until a reading reaches its target or shows the share lower than
    the one before, or a stale reading's week is a minute past its reset;
    meanwhile the week's halt holds no work item, and every person's
    connections hear the conditions once it is made.

    Made ahead, its target counts from the share its halt would come at, in
    place of the latest reading's. It waits, in the place of the one that
    waits, if one does, until the reading that would bring its halt, where it
    takes hold and the halt does not; until then it ends as one that holds
    does, or is taken back.

    Returns:
        201: The overrule, as made
        400: The kind is not an overrule's
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle, an overrule holds already,
            the week's halt does not hold, or it offers the other kind; or,
            made ahead, the week's halt holds, the quota is being run out, no
            reading shows the week's share as it stands, the next halt is
            another, or it takes run-out alone
    """
    body = QuotaOverruleRequestSchema.model_validate(request.get_json())
    made = (
        quota_overrule_service.make(caller(), body.kind)
        if body.ahead_of is None
        else quota_overrule_service.make_ahead(caller(), body.kind, body.ahead_of)
    )
    return QuotaOverruleSchema(
        id=made.id, kind=made.kind_code, target=made.target, made_at=made.made_at
    ).model_dump(mode="json"), 201


@quota_overrules_bp.route("/<any(allowance, run_out):kind>", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_201=QuotaOverruleDoneSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def press_quota_overrule(
    kind: str,
    quota_overrule_service: QuotaOverruleService = Provide[
        ServiceContainer.quota_overrule_service
    ],
) -> Any:
    """Overrule the week's usage halt that holds now, as the signed-in person, by a
    press that has no body: the button of the week's halt among Core's conditions.
    The overrule is made as by the call with a body.

    Returns:
        201: What the press did
        401: No one is signed in
        403: The caller lacks the editor role
        409: The caller has not chosen a handle, an overrule holds already,
            the week's halt does not hold, or it offers the other kind or none
    """
    made = quota_overrule_service.make(caller(), OverruleKind(kind))
    return QuotaOverruleDoneSchema(
        done=overrule_words(made.kind_code, made.target).does
    ).model_dump(), 201


@quota_overrules_bp.route("/<int:overrule_id>/take-back", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def take_back_quota_overrule(
    overrule_id: int,
    quota_overrule_service: QuotaOverruleService = Provide[
        ServiceContainer.quota_overrule_service
    ],
) -> tuple[str, int]:
    """Take back an overrule made ahead of its halt, whoever made it, as the
    signed-in person, while it waits: it ends unused, and the next halt holds
    unless another is made.

    Returns:
        204: The overrule is taken back
        401: No one is signed in
        403: The caller lacks the editor role
        404: No overrule has the id
        409: The caller has not chosen a handle, or the overrule waits no
            longer: it took hold, or it ended
    """
    quota_overrule_service.take_back(caller(), overrule_id)
    return "", 204
