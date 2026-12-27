"""What the usage ring's popover draws of the usage endpoint's answer (F196.4): the plan's limits and
the week by product, each part read by itself, whatever the shape of the rest. The answers are
invented (`tests/support/usage_answers.py`)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from app.schemas.usage import UsageLimitKind, UsageLimitSchema, UsageProductSchema
from app.services.usage_answer import plan_limits, week_by_product
from tests.support.usage_answers import usage_answer

RESETS_AT = datetime(2031, 3, 13, 6, 0, 0, 250000, tzinfo=UTC)

HERON = {"model": {"id": None, "display_name": "Heron"}, "surface": None}


def _limit(kind: Any = "weekly_all", **other: Any) -> dict[str, Any]:
    """A limit as the endpoint lists one, `other` its parts in place of these."""
    return {
        "kind": kind,
        "group": "weekly",
        "percent": 41,
        "severity": "normal",
        "resets_at": "2031-03-13T06:00:00.250000+00:00",
        "scope": None,
        "is_active": True,
        **other,
    }


def _without(part: str, whole: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in whole.items() if name != part}


def _limits(*listed: Any) -> list[UsageLimitSchema]:
    return plan_limits(usage_answer(limits=list(listed)))


def _named(limit: UsageLimitSchema) -> tuple[str, str | None, str | None]:
    return limit.kind.value, limit.name, limit.model


NOT_A_SHARE = [None, "41", True, [41], {"value": 41}, -1, 10**400]
"""What a `percent` may be that says no share."""


def _id(value: Any) -> str:
    return repr(value)[:80]


class TestPlanLimits:
    def test_each_as_the_endpoint_lists_it(self) -> None:
        assert _limits(
            _limit(
                "session", group="session", percent=8, resets_at="2031-03-09T19:00Z"
            ),
            _limit(),
            _limit("weekly_scoped", percent=12.5, scope=HERON, is_active=False),
        ) == [
            UsageLimitSchema(
                kind=UsageLimitKind.FIVE_HOUR,
                name=None,
                model=None,
                share=0.08,
                resets_at=datetime(2031, 3, 9, 19, tzinfo=UTC),
            ),
            UsageLimitSchema(
                kind=UsageLimitKind.WEEK,
                name=None,
                model=None,
                share=0.41,
                resets_at=RESETS_AT,
            ),
            UsageLimitSchema(
                kind=UsageLimitKind.WEEK_MODEL,
                name=None,
                model="Heron",
                share=0.125,
                resets_at=RESETS_AT,
            ),
        ]

    @pytest.mark.parametrize(
        ("limit", "named"),
        [
            pytest.param(
                _limit("monthly_all"), ("other", "monthly_all", None), id="its kind new"
            ),
            pytest.param(
                _limit("monthly_scoped", scope=HERON),
                ("other", "monthly_scoped", "Heron"),
                id="its kind new, a model's",
            ),
            pytest.param(
                _limit("weekly_scoped", scope={"model": None, "surface": "loom"}),
                ("other", "weekly_scoped", None),
                id="its scope no model's",
            ),
            pytest.param(
                _limit("weekly_scoped", scope={**HERON, "surface": "loom"}),
                ("other", "weekly_scoped", "Heron"),
                id="its scope a model's and more",
            ),
            pytest.param(
                _limit("weekly_scoped"),
                ("other", "weekly_scoped", None),
                id="scoped to nothing",
            ),
            pytest.param(
                _limit("weekly_scoped", scope={"model": {"id": "heron-2"}}),
                ("other", "weekly_scoped", None),
                id="its model without a name",
            ),
            pytest.param(
                _limit("weekly_scoped", scope={"model": "Heron"}),
                ("other", "weekly_scoped", None),
                id="its model misshapen",
            ),
            pytest.param(
                _limit(scope=HERON), ("other", "weekly_all", "Heron"), id="week, scoped"
            ),
            pytest.param(
                _limit("session", scope="Heron"),
                ("other", "session", None),
                id="its scope misshapen",
            ),
            pytest.param(
                _limit(["weekly_all"]), ("other", None, None), id="its kind misshapen"
            ),
            pytest.param(_limit(" "), ("other", None, None), id="its kind blank"),
            pytest.param(
                _without("kind", _limit()), ("other", None, None), id="without a kind"
            ),
        ],
    )
    def test_one_pilot_has_no_words_for_is_there_under_the_endpoints_name(
        self, limit: dict[str, Any], named: tuple[str, str | None, str | None]
    ) -> None:
        listed = _limits(_limit(), limit)

        assert [_named(one) for one in listed] == [("week", None, None), named]
        assert [one.share for one in listed] == [0.41, 0.41]

    @pytest.mark.parametrize("scope", [{}, {"model": None, "surface": None}])
    def test_a_scope_that_narrows_to_nothing_is_none(self, scope: Any) -> None:
        assert [_named(one) for one in _limits(_limit(scope=scope))] == [
            ("week", None, None)
        ]

    @pytest.mark.parametrize(
        "limit",
        [
            _without("percent", _limit("weekly_scoped", scope=HERON)),
            *(_limit("weekly_scoped", scope=HERON, percent=p) for p in NOT_A_SHARE),
            None,
            "weekly_scoped",
            [_limit()],
        ],
        ids=_id,
    )
    def test_one_without_its_share_is_left_out(self, limit: Any) -> None:
        assert [_named(one) for one in _limits(limit, _limit())] == [
            ("week", None, None)
        ]

    @pytest.mark.parametrize(
        "limit",
        [
            _without("resets_at", _limit()),
            *(
                _limit(resets_at=resets_at)
                for resets_at in (
                    None,
                    "",
                    "next week",
                    1930975200,
                    {"at": "2031-03-13T06:00:00Z"},
                    # Without its offset it names no instant.
                    "2031-03-13T06:00:00",
                    "0001-01-01T00:00:00+14:00",
                )
            ),
        ],
        ids=lambda limit: repr(limit.get("resets_at", "missing")),
    )
    def test_one_that_gives_no_reset_is_kept_without_one(
        self, limit: dict[str, Any]
    ) -> None:
        [week] = _limits(limit)

        assert (week.kind, week.share, week.resets_at) == ("week", 0.41, None)

    def test_a_share_past_the_limit_is_no_less(self) -> None:
        assert [one.share for one in _limits(_limit(percent=104))] == [1.04]

    @pytest.mark.parametrize(
        "answer",
        [
            {},
            _without("limits", usage_answer()),
            *(usage_answer(limits=limits) for limits in (None, [], "none", 3, {})),
        ],
        ids=lambda answer: repr(answer.get("limits", "missing")),
    )
    def test_an_answer_that_lists_none_has_none(self, answer: dict[str, Any]) -> None:
        assert plan_limits(answer) == []


class TestWeekByProduct:
    def test_each_by_its_percent_of_the_week(self) -> None:
        """Not by its `percent_of_limit`, which the answer gives beside it."""
        assert week_by_product(usage_answer(40)) == [
            UsageProductSchema(name="Workbench", share=0.7),
            UsageProductSchema(name="Sketchpad", share=0.3),
        ]

    @pytest.mark.parametrize(
        "row",
        [
            {"key": "loom", "percent": 12},
            {"key": "loom", "display_name": None, "percent": 12},
            {"key": "loom", "display_name": "", "percent": 12},
            {"key": "loom", "display_name": 12, "percent": 12},
            {"key": "loom", "display_name": "Loom", "percent_of_limit": 12},
            *({"display_name": "Loom", "percent": percent} for percent in NOT_A_SHARE),
            None,
            "Loom",
            ["Loom", 12],
        ],
        ids=_id,
    )
    def test_one_without_its_name_or_its_share_is_left_out(self, row: Any) -> None:
        workbench = {"key": "workbench", "display_name": "Workbench", "percent": 88}

        assert week_by_product(
            usage_answer(seven_day_breakdown={"rows": [row, workbench]})
        ) == [UsageProductSchema(name="Workbench", share=0.88)]

    @pytest.mark.parametrize(
        "answer",
        [
            {},
            *(
                usage_answer(seven_day_breakdown=breakdown)
                for breakdown in (None, [], "none", {}, {"rows": None}, {"rows": {}})
            ),
        ],
        ids=lambda answer: repr(answer.get("seven_day_breakdown", "missing")),
    )
    def test_an_answer_without_the_breakdown_has_none(
        self, answer: dict[str, Any]
    ) -> None:
        assert week_by_product(answer) == []
