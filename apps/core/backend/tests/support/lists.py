"""Lists of what stands now, as an app sends them, and today's four conditions among them
in the words of today's page."""

from collections.abc import Iterable
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pilot_core_client.lists import (
    BadgeSchema,
    BadgesSchema,
    ConditionSchema,
    MomentSchema,
)

type Json = dict[str, Any]


def badges(
    source: str, *listed: tuple[UUID, str], of: UUID | None = None
) -> BadgesSchema:
    """The list of a source with a badge for each person and entry, or `of` one person."""
    return BadgesSchema(
        source=source,
        user_id=of,
        badges=[BadgeSchema(user_id=user_id, entry=entry) for user_id, entry in listed],
    )


def a_condition(key: str = "fog", **other: Any) -> Json:
    """One without a button, but for what is given."""
    return {
        "key": key,
        "weight": 10,
        "icon": "hourglass",
        "words": "Fog",
        "title": "There has been fog",
        "detail": ["No ship sails."],
        "since": "2026-12-30T09:12:00+01:00",
        "button": None,
        **other,
    }


GO_ON = "chats and Pilot’s own jobs go on."

TODAYS = [
    {
        "key": "five_hour_halt",
        "weight": 10,
        "icon": "hourglass",
        "words": "Halted at the five-hour limit",
        "title": "Work items have been halted at the five-hour usage limit",
        "detail": [
            "100% of the five-hour window’s quota is used. Pilot has stopped every running"
            " work item, and none starts until a reading puts it under the limit; "
            + GO_ON
        ],
        "since": "2026-12-30T11:05:00+01:00",
        "button": None,
    },
    {
        "key": "week_halt",
        "weight": 20,
        "icon": "octagon-pause",
        "words": "Halted at the week’s limit",
        "title": "Work items have been halted at the week’s usage limit",
        "detail": [
            "92% of the week’s quota is used, as of ",
            {"at": "2026-12-30T14:20:31.250000+01:00"},
            ". No work item starts until a reading puts it under the limit; " + GO_ON,
        ],
        "since": "2026-12-28T14:00:00+01:00",
        "button": {
            "words": "Go on to 97%",
            "does": "Work items go on until 97% of the week’s quota is used.",
            "address": "/api/projects/ui/usage/overrule?kind=allowance",
        },
    },
    {
        "key": "store_update",
        "weight": 30,
        "icon": "refresh-cw",
        "words": "Pilot is updating",
        "title": "Pilot is updating its store",
        "detail": [
            "No chat answers and no job of Pilot’s starts until it is done; work items go"
            " on."
        ],
        "since": "2026-12-30T10:40:00+01:00",
        "button": None,
    },
    {
        "key": "outage",
        "weight": 40,
        "icon": "server-off",
        "words": "Controller unreachable",
        "title": "The controller has been unreachable",
        "detail": ["Nothing starts until it answers."],
        "since": "2026-12-30T09:12:00+01:00",
        "button": None,
    },
]
"""Those that the gold bar of today's page can show, as today's backend would send them. The
halt at the week's limit has figures that are old, and its button."""


def as_written(given: Json) -> Json:
    """What a page writes of a condition that it read, for somebody in Amsterdam: the words
    of its badge, its whole line and its button's."""
    condition = ConditionSchema.model_validate(given)
    since = _clock([MomentSchema(at=condition.since)])
    button = condition.button
    return {
        "icon": condition.icon.value,
        "badge": f"{condition.words} since {since}",
        "line": f"{condition.title} since {since}. {_clock(condition.detail)}",
        "button": button and (button.words, button.does),
    }


def _clock(parts: Iterable[str | MomentSchema]) -> str:
    """The parts one behind the other, with each moment as the clock shows it there."""
    return "".join(
        part
        if isinstance(part, str)
        else f"{part.at.astimezone(ZoneInfo('Europe/Amsterdam')):%-d %b %H:%M}"
        for part in parts
    )
