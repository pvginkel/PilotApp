"""The suites' endpoints are there in testing mode alone, and never on prd. The two that
make people have a rule of their own: they are refused here on prd, and what they answer
elsewhere is in `test_testing_people.py`."""

import re
from collections.abc import Callable
from typing import Any

import pytest

from app.config import Stage
from tests.support.signing_core import SigningCore

PEOPLE = {"POST /api/core/testing/people", "POST /api/core/testing/service-users"}


@pytest.mark.parametrize(
    "other",
    [
        {"flask_env": "production", "oidc_cookie_secure": True},
        {"flask_env": "development"},
        {"stage": Stage("prd")},
    ],
)
def test_each_is_refused_outside_it(
    make_signing_core: Callable[..., SigningCore], other: dict[str, Any]
) -> None:
    core = make_signing_core(**other)
    browser = core.browser()

    answers = {
        f"{method} {rule.rule}": browser.open(rule.rule, method=method)
        for rule in core.app.url_map.iter_rules()
        if re.match("/api/core/testing/", rule.rule)
        for method in (rule.methods or set()) - {"HEAD", "OPTIONS"}
    }

    assert PEOPLE < answers.keys()
    if core.settings.stage != "prd":
        answers = {each: answers[each] for each in answers.keys() - PEOPLE}
    assert len(answers) > 10
    assert {
        (answer.status_code, answer.get_json()["code"]) for answer in answers.values()
    } == {(400, "ROUTE_NOT_AVAILABLE")}
