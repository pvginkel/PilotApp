"""The usage endpoint's answers as KubeCoder's reading carries them, invented:
their models, products, shares and times are no real account's (F135.10)."""

from typing import Any


def usage_answer(week: float = 40, **other: Any) -> dict[str, Any]:
    """An answer whose week stands at `week` percent, no five-hour window open:
    the plan's limits, one of them a model's own, and the week by product.
    `other` adds or replaces keys of its own."""
    resets_at = "2031-03-13T06:00:00.250000+00:00"
    return {
        "five_hour": None,
        "seven_day": {"utilization": week, "resets_at": resets_at},
        "limits": [
            {
                "kind": "weekly_all",
                "group": "weekly",
                "percent": week,
                "severity": "normal",
                "resets_at": resets_at,
                "scope": None,
                "is_active": True,
            },
            {
                "kind": "weekly_scoped",
                "group": "weekly",
                "percent": 12.5,
                "severity": "normal",
                "resets_at": resets_at,
                "scope": {"model": {"display_name": "Heron"}},
                "is_active": False,
            },
        ],
        "seven_day_breakdown": {
            "as_of": "2031-03-09T18:20:00+00:00",
            "window_started_at": "2031-03-06T06:00:00+00:00",
            "rows": [
                {
                    "key": "workbench",
                    "display_name": "Workbench",
                    "percent": 70,
                    "percent_of_limit": week * 0.7,
                },
                {
                    "key": "sketchpad",
                    "display_name": "Sketchpad",
                    "percent": 30,
                    "percent_of_limit": week * 0.3,
                },
            ],
        },
        **other,
    }
