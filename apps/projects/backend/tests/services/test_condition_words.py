"""The words that Core is told of the conditions, and that a press is answered: to the letter
those of today's page, `frontend/src/lib/utils/status-labels.ts`."""

from datetime import UTC, datetime
from typing import Any

import pytest

from app.app_config import HaltSetting
from app.models.reference import OverruleKind
from app.schemas.conditions import ConditionCode, ConditionSchema
from app.services.condition_words import condition_at_core, overrule_words

SINCE = datetime(2026, 10, 20, 9, 20, tzinfo=UTC)

TAKEN_AT = datetime(2026, 10, 20, 14, 20, tzinfo=UTC)

NO_NEW_WORK = (
    "No work item starts until a reading puts it under the limit; chats and Pilot’s own"
    " jobs go on."
)


def _condition(code: ConditionCode, **facts: Any) -> ConditionSchema:
    nothing = dict.fromkeys(ConditionSchema.model_fields)
    return ConditionSchema.model_validate(
        {**nothing, "code": code, "since": SINCE, **facts}
    )


def _halt(code: ConditionCode, **facts: Any) -> ConditionSchema:
    """A halt at 92% by a fresh reading, which lets no new work start."""
    return _condition(
        code,
        **{
            "share": 0.92,
            "taken_at": TAKEN_AT,
            "stale": False,
            "setting": HaltSetting.NO_NEW_WORK,
            **facts,
        },
    )


class TestAConditionAtCore:
    def test_the_outage(self) -> None:
        told = condition_at_core(_condition(ConditionCode.OUTAGE))

        assert told.model_dump() == {
            "key": "outage",
            "weight": 40,
            "icon": "server-off",
            "words": "Controller unreachable",
            "title": "The controller has been unreachable",
            "detail": ["Nothing starts until it answers."],
            "since": SINCE,
            "button": None,
        }

    def test_the_stores_update(self) -> None:
        told = condition_at_core(_condition(ConditionCode.STORE_UPDATE))

        assert told.model_dump() == {
            "key": "store_update",
            "weight": 30,
            "icon": "refresh-cw",
            "words": "Pilot is updating",
            "title": "Pilot is updating its store",
            "detail": [
                "No chat answers and no job of Pilot’s starts until it is done; work"
                " items go on."
            ],
            "since": SINCE,
            "button": None,
        }

    def test_the_weeks_halt(self) -> None:
        told = condition_at_core(
            _halt(ConditionCode.WEEK_HALT, offer=OverruleKind.ALLOWANCE, target=0.97)
        )

        assert told.model_dump() == {
            "key": "week_halt",
            "weight": 20,
            "icon": "octagon-pause",
            "words": "Halted at the week’s limit",
            "title": "Work items have been halted at the week’s usage limit",
            "detail": [f"92% of the week’s quota is used. {NO_NEW_WORK}"],
            "since": SINCE,
            "button": {
                "words": "Go on to 97%",
                "does": "Work items go on until 97% of the week’s quota is used.",
                "address": "/api/projects/ui/quota-overrules/allowance",
            },
        }

    def test_the_five_hour_halt(self) -> None:
        told = condition_at_core(_halt(ConditionCode.FIVE_HOUR_HALT, share=0.8))

        assert told.model_dump() == {
            "key": "five_hour_halt",
            "weight": 10,
            "icon": "hourglass",
            "words": "Halted at the five-hour limit",
            "title": "Work items have been halted at the five-hour usage limit",
            "detail": [f"80% of the five-hour window’s quota is used. {NO_NEW_WORK}"],
            "since": SINCE,
            "button": None,
        }

    @pytest.mark.parametrize(
        ("setting", "does"),
        [
            (HaltSetting.NO_NEW_WORK, NO_NEW_WORK),
            (
                HaltSetting.COOPERATIVE_STOP,
                "The running work items are asked to stop at their next step, and none"
                " starts until a reading puts it under the limit; chats and Pilot’s own"
                " jobs go on.",
            ),
            (
                HaltSetting.HARD_STOP,
                "Pilot has stopped every running work item, and none starts until a"
                " reading puts it under the limit; chats and Pilot’s own jobs go on.",
            ),
        ],
    )
    @pytest.mark.parametrize(
        ("code", "quota"),
        [
            (ConditionCode.WEEK_HALT, "the week’s quota"),
            (ConditionCode.FIVE_HOUR_HALT, "the five-hour window’s quota"),
        ],
    )
    def test_a_halt_says_what_its_setting_does_and_how_old_a_stale_figure_is(
        self, code: ConditionCode, quota: str, setting: HaltSetting, does: str
    ) -> None:
        fresh = condition_at_core(_halt(code, setting=setting))
        stale = condition_at_core(_halt(code, setting=setting, stale=True))

        assert fresh.detail == [f"92% of {quota} is used. {does}"]
        assert stale.model_dump()["detail"] == [
            f"92% of {quota} is used, as of ",
            {"at": TAKEN_AT},
            f". {does}",
        ]

    def test_the_weeks_halt_has_the_button_of_what_it_offers_now(self) -> None:
        at_the_second_limit = condition_at_core(
            _halt(ConditionCode.WEEK_HALT, share=0.98, offer=OverruleKind.RUN_OUT)
        )
        at_the_wall = condition_at_core(_halt(ConditionCode.WEEK_HALT, share=1.0))

        assert at_the_second_limit.button is not None
        assert at_the_second_limit.button.model_dump() == {
            "words": "Run it out",
            "does": "Work items go on until the week’s quota runs out.",
            "address": "/api/projects/ui/quota-overrules/run_out",
        }
        assert at_the_wall.button is None
        assert at_the_wall.detail == [
            f"100% of the week’s quota is used. {NO_NEW_WORK}"
        ]


@pytest.mark.parametrize(
    ("share", "written"),
    [
        (0.97, "97%"),
        # A half goes up, where a float's own format has the even one, and by the digits
        # that are written, where 1.005 * 100 is under the half.
        (0.905, "91%"),
        (0.625, "63%"),
        (1.005, "101%"),
        (0.9049, "90%"),
    ],
)
def test_a_percentage_is_rounded_as_the_page_rounds_it(
    share: float, written: str
) -> None:
    words = overrule_words(OverruleKind.ALLOWANCE, share)
    halt = condition_at_core(_halt(ConditionCode.WEEK_HALT, share=share))

    assert (words.label, words.does) == (
        f"Go on to {written}",
        f"Work items go on until {written} of the week’s quota is used.",
    )
    assert halt.detail == [f"{written} of the week’s quota is used. {NO_NEW_WORK}"]
