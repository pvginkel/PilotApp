"""What the usage ring's popover draws of the usage endpoint's answer: the plan's
limits and the week by product (F196.4; design 4 §3, `limits` and
`seven_day_breakdown`).

The endpoint is undocumented and its answer grows, so any part of it may be
missing or of another shape. Each part is read by itself: a limit without its
share is left out, and so is a product without its name or its share. A limit
Pilot has no words for is kept, under the endpoint's own name for it: nothing
else would show that one is missing.
"""

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from app.schemas.usage import UsageLimitKind, UsageLimitSchema, UsageProductSchema

_KINDS = {
    ("weekly_all", ()): UsageLimitKind.WEEK,
    ("weekly_scoped", ("model",)): UsageLimitKind.WEEK_MODEL,
    ("session", ()): UsageLimitKind.FIVE_HOUR,
}
"""The limits Pilot has words for, each by its `kind` and what its `scope`
narrows it to."""


def plan_limits(answer: Mapping[str, Any]) -> list[UsageLimitSchema]:
    """Each limit `answer` lists with a share, in its order."""
    limits = []
    for limit in _objects(answer.get("limits")):
        share = _share(limit.get("percent"))
        if share is None:
            continue
        name, scope = _text(limit.get("kind")), limit.get("scope")
        model = _text(_at(scope, "model", "display_name"))
        kind = _KINDS.get((name or "", _narrowed_to(scope)), UsageLimitKind.OTHER)
        if kind is UsageLimitKind.WEEK_MODEL and model is None:
            kind = UsageLimitKind.OTHER
        limits.append(
            UsageLimitSchema(
                kind=kind,
                name=name if kind is UsageLimitKind.OTHER else None,
                model=model,
                share=share,
                resets_at=_instant(limit.get("resets_at")),
            )
        )
    return limits


def week_by_product(answer: Mapping[str, Any]) -> list[UsageProductSchema]:
    """Each product `answer` lists with its name and its share of the week, in
    its order."""
    products = []
    for row in _objects(_at(answer, "seven_day_breakdown", "rows")):
        name, share = _text(row.get("display_name")), _share(row.get("percent"))
        if name is not None and share is not None:
            products.append(UsageProductSchema(name=name, share=share))
    return products


def _at(value: Any, *keys: str) -> Any:
    """What stands in `value` under `keys`, one in the other; None where an
    object on the way is missing or is none."""
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _objects(value: Any) -> list[dict[str, Any]]:
    """The objects of the list `value`; none where it is no list."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _narrowed_to(scope: Any) -> tuple[str, ...]:
    """What a limit's `scope` narrows it to, the names of the parts it gives;
    nothing where it is null or gives none."""
    if scope is None:
        return ()
    if not isinstance(scope, dict):
        return ("",)
    return tuple(sorted(key for key, part in scope.items() if part is not None))


def _share(percent: Any) -> float | None:
    """The fraction of `percent`; None where it is no number a share can be."""
    if isinstance(percent, bool) or not isinstance(percent, int | float):
        return None
    try:
        share = percent / 100
    except OverflowError:
        return None
    return share if 0 <= share < math.inf else None


def _text(value: Any) -> str | None:
    """`value` where it is a string that says something."""
    return value if isinstance(value, str) and value.strip() else None


def _instant(value: Any) -> datetime | None:
    """The instant of the ISO time `value`, in UTC; None where it is none, one
    without its offset among them."""
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value)
        return None if at.tzinfo is None else at.astimezone(UTC)
    except (ValueError, OverflowError):
        return None
