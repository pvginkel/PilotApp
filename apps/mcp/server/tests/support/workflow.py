"""An invented file of the workflow's: the views and the ratios that it has in the
dashboard, in the words of the invented fleet."""

from typing import Any

PER_SERVING = {
    "key": "per_serving",
    "name": "Cost per serving",
    "numerator": "cost.sum",
    "denominator": "calls.count",
    "note": "What a serving of the stew cost",
}

PER_RIDE = {
    "key": "per_ride",
    "name": "Cost per ride",
    "numerator": "cost.sum",
    "denominator": "turns.count",
}

ERRANDS = {
    "key": "errands",
    "name": "Errands",
    "state": "t=l8&by=project&m=cost.sum&m=r:per_serving&col=model",
    "note": "What each project's errands cost, and per serving",
}

RIDES = {
    "key": "rides",
    "name": "Rides",
    "state": "#dash/by=day&t=d7&m=cost.sum&m=r:per_ride&col=source",
}


def a_file(
    views: tuple[dict[str, Any], ...] = (ERRANDS, RIDES),
    ratios: tuple[dict[str, Any], ...] = (PER_SERVING, PER_RIDE),
) -> dict[str, Any]:
    return {"views": list(views), "ratios": list(ratios)}


NOTHING = a_file((), ())
"""A file with nothing in it, which takes whatever is there out of the dashboard."""
