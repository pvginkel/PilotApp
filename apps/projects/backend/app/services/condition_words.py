"""The words of the conditions that hold all work, and of the week's halt's overrule, as Core
is told them and a press is answered.

They are to the letter those that today's page writes by itself
(`frontend/src/lib/utils/status-labels.ts`). A moment is left to the page, which writes it in
the clock of whoever reads.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from pilot_core_client import lists

from app.app_config import HaltSetting
from app.models.reference import OverruleKind
from app.schemas.conditions import ConditionCode, ConditionSchema

OVERRULES_ADDRESS = "/api/projects/ui/quota-overrules"
"""Where a press on the week's halt's button goes, with the overrule's kind behind it
(`app/api/quota_overrules.py`)."""


@dataclass(frozen=True)
class _Said:
    """What is the same about a condition whenever it holds."""

    weight: int
    icon: lists.ConditionIcon
    words: str
    title: str


_SAID = {
    ConditionCode.OUTAGE: _Said(
        40,
        lists.ConditionIcon.SERVER_OFF,
        "Controller unreachable",
        "The controller has been unreachable",
    ),
    ConditionCode.STORE_UPDATE: _Said(
        30,
        lists.ConditionIcon.REFRESH_CW,
        "Pilot is updating",
        "Pilot is updating its store",
    ),
    ConditionCode.WEEK_HALT: _Said(
        20,
        lists.ConditionIcon.OCTAGON_PAUSE,
        "Halted at the week’s limit",
        "Work items have been halted at the week’s usage limit",
    ),
    ConditionCode.FIVE_HOUR_HALT: _Said(
        10,
        lists.ConditionIcon.HOURGLASS,
        "Halted at the five-hour limit",
        "Work items have been halted at the five-hour usage limit",
    ),
}
"""Their weights keep the order of the gold bar."""

_GOES_ON = "chats and Pilot’s own jobs go on."

_HALT_DOES = {
    HaltSetting.NO_NEW_WORK: (
        f"No work item starts until a reading puts it under the limit; {_GOES_ON}"
    ),
    HaltSetting.COOPERATIVE_STOP: (
        "The running work items are asked to stop at their next step, and none starts"
        f" until a reading puts it under the limit; {_GOES_ON}"
    ),
    HaltSetting.HARD_STOP: (
        "Pilot has stopped every running work item, and none starts until a reading puts"
        f" it under the limit; {_GOES_ON}"
    ),
}
"""What a halt does to the work items, by its window's halt setting (F135.6)."""


@dataclass(frozen=True)
class OverruleWords:
    """An overrule of the week's halt (F135.2)."""

    label: str
    """The button's words."""
    does: str
    """What it does: the button's tooltip, and what is said of one that was made."""


def overrule_words(kind: OverruleKind, target: float | None) -> OverruleWords:
    """The words of the overrule of `kind`: the allowance up to its target, a fraction, or
    run-out, which has none."""
    match kind:
        case OverruleKind.ALLOWANCE:
            assert target is not None, "an allowance has a target"
            to = _percent(target)
            return OverruleWords(
                f"Go on to {to}",
                f"Work items go on until {to} of the week’s quota is used.",
            )
        case OverruleKind.RUN_OUT:
            return OverruleWords(
                "Run it out", "Work items go on until the week’s quota runs out."
            )


def condition_at_core(condition: ConditionSchema) -> lists.ConditionSchema:
    """A condition as Core takes it, in finished words."""
    said = _SAID[condition.code]
    return lists.ConditionSchema(
        key=condition.code.value,
        weight=said.weight,
        icon=said.icon,
        words=said.words,
        title=said.title,
        detail=_detail(condition),
        since=condition.since,
        button=_button(condition),
    )


def _detail(condition: ConditionSchema) -> list[str | lists.MomentSchema]:
    match condition.code:
        case ConditionCode.OUTAGE:
            return ["Nothing starts until it answers."]
        case ConditionCode.STORE_UPDATE:
            return [
                "No chat answers and no job of Pilot’s starts until it is done; work items"
                " go on."
            ]
        case ConditionCode.WEEK_HALT:
            return _halted(condition, "the week’s quota")
        case ConditionCode.FIVE_HOUR_HALT:
            return _halted(condition, "the five-hour window’s quota")


def _halted(condition: ConditionSchema, quota: str) -> list[str | lists.MomentSchema]:
    """A halt's share of its window's quota, with the age of its figures while they are
    stale (D102), and what it does. A fresh reading is current to within the poll, whatever
    its `taken_at`."""
    assert condition.share is not None and condition.setting is not None, "it is a halt"
    used = f"{_percent(condition.share)} of {quota} is used"
    does = _HALT_DOES[condition.setting]
    if not condition.stale:
        return [f"{used}. {does}"]
    assert condition.taken_at is not None, "it is a halt"
    return [f"{used}, as of ", lists.MomentSchema(at=condition.taken_at), f". {does}"]


def _button(condition: ConditionSchema) -> lists.ConditionButtonSchema | None:
    """The overrule that a condition offers now, None where it offers none."""
    if condition.offer is None:
        return None
    words = overrule_words(condition.offer, condition.target)
    return lists.ConditionButtonSchema(
        words=words.label,
        does=words.does,
        address=f"{OVERRULES_ADDRESS}/{condition.offer.value}",
    )


def _percent(share: float) -> str:
    """A share in whole percents, as the page's `Intl.NumberFormat` writes it: a half goes
    up, by the digits of the share as it is written, so that 0.905 is 91%."""
    percents = (Decimal(repr(share)) * 100).quantize(Decimal(1), ROUND_HALF_UP)
    return f"{percents:,}%"
