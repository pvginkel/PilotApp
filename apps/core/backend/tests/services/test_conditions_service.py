"""How Core takes a list of conditions, and in which order they stand. When the pages are
told is in `tests/api/test_conditions.py`, and whose a source is in
`test_sources_service.py`."""

from collections.abc import Iterator
from typing import Any

import pytest
from pilot_core_client.lists import ConditionIcon, ConditionsSchema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import ValidationException
from app.models import Condition, Source
from app.services.auth_service import LOCAL_ADMIN
from app.services.conditions_service import ConditionsService, as_given
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.lists import TODAYS, Json, a_condition

WEATHER = "projects/weather"
HARBOUR = "projects/harbour"

BUTTON = {
    "words": "Sail all the same",
    "does": "The ships sail by radar.",
    "address": "/api/projects/ui/radar",
}


@pytest.fixture
def conditions_service(container: ServiceContainer) -> Iterator[ConditionsService]:
    yield container.conditions_service()
    clear_after_commit_callbacks()


def _take(service: ConditionsService, *listed: Json, source: str = WEATHER) -> None:
    given = ConditionsSchema.model_validate({"source": source, "conditions": listed})
    service.take(given, "projects", LOCAL_ADMIN)
    service.db.flush()
    # What is read behind it is what the database has.
    service.db.expire_all()


def _standing(session: Session, source: str = WEATHER) -> dict[str, Condition]:
    asked = select(Condition).join(Source).where(Source.name == source)
    return {condition.key: condition for condition in session.scalars(asked)}


class TestTake:
    def test_what_is_new_is_there_and_what_is_gone_is_gone(
        self, conditions_service: ConditionsService, session: Session
    ) -> None:
        _take(conditions_service, a_condition("fog"), a_condition("ice"))
        before = _standing(session)["ice"].id

        _take(conditions_service, a_condition("storm"), a_condition("ice"))

        after = _standing(session)
        assert after.keys() == {"storm", "ice"}
        assert after["ice"].id == before

    @pytest.mark.parametrize(
        "other",
        [
            {"weight": 11},
            {"icon": "server-off"},
            {"words": "Thick fog"},
            {"title": "There has been thick fog"},
            {"detail": ["No ship sails as of ", {"at": "2026-12-30T14:20:00+01:00"}]},
            {"since": "2026-12-30T09:12:00.000001+01:00"},
            {"button": BUTTON},
        ],
        ids=lambda other: next(iter(other)),
    )
    def test_what_differs_is_written_over_and_it_stays_the_same_one(
        self, conditions_service: ConditionsService, session: Session, other: Json
    ) -> None:
        for listed in (a_condition(), a_condition(**other), a_condition()):
            _take(conditions_service, listed)

            condition = _standing(session)["fog"]
            [expected] = ConditionsSchema.model_validate(
                {"source": WEATHER, "conditions": [listed]}
            ).conditions
            assert as_given(condition) == expected
        assert session.scalars(select(Condition.id)).all() == [condition.id]

    def test_an_empty_list_takes_all_of_the_source_and_none_of_another(
        self, conditions_service: ConditionsService, session: Session
    ) -> None:
        for source in (WEATHER, HARBOUR):
            _take(conditions_service, a_condition(), source=source)

        _take(conditions_service)

        assert _standing(session) == {}
        assert _standing(session, HARBOUR).keys() == {"fog"}

    def test_every_icon_can_be_given(
        self, conditions_service: ConditionsService, session: Session
    ) -> None:
        _take(
            conditions_service,
            *(a_condition(icon.name, icon=icon.value) for icon in ConditionIcon),
        )

        standing = _standing(session)
        assert {key: each.icon_code for key, each in standing.items()} == {
            icon.name: icon for icon in ConditionIcon
        }


class TestAListThatIsRefused:
    def _why(self, service: ConditionsService, *listed: Json) -> str:
        """Core's words, where the list changed nothing."""
        _take(service, a_condition("ice"))
        with pytest.raises(ValidationException) as refused:
            _take(service, *listed)
        assert _standing(service.db).keys() == {"ice"}
        begin = f"Cannot take the conditions of the source '{WEATHER}' because "
        assert refused.value.message.startswith(begin)
        return refused.value.message.removeprefix(begin)

    def test_one_with_the_same_condition_twice(
        self, conditions_service: ConditionsService
    ) -> None:
        listed = [a_condition("fog"), a_condition("storm"), a_condition("fog")]

        assert self._why(conditions_service, *listed) == (
            "it has the same one twice: 'fog'"
        )

    @pytest.mark.parametrize(
        "address",
        [
            "/api/core/ui/people/self/alarms",
            "/api/projects-old/ui/radar",
            "/api/projects",
            "api/projects/ui/radar",
            "//ships.example.com/api/projects/ui/radar",
            "https://ships.example.com/api/projects/ui/radar",
            "/api/projects/../core/ui/radar",
            "/api/projects/ui/%2E%2e/../core/ui/radar",
            "/api/projects/..%2Fcore/ui/radar",
            "/api/projects/..?of=1",
            "/api/projects/..#of",
            "/api/projects/..\\core/ui/radar",
            "/api/projects/.\t./core/ui/radar",
        ],
    )
    def test_one_with_a_button_that_calls_somewhere_else(
        self, conditions_service: ConditionsService, address: str
    ) -> None:
        listed = a_condition(button={**BUTTON, "address": address})

        assert self._why(conditions_service, listed) == (
            f"the button of 'fog' calls {address!r}, which isn't in the app's own API,"
            " /api/projects/"
        )

    @pytest.mark.parametrize(
        "address",
        [
            "/api/projects/ui/usage/overrule",
            "/api/projects/ui/ships/7/sail?by=radar&to=../harbour",
            "/api/projects/ui/a..b/...",
        ],
    )
    def test_the_apps_own_api_is_good_as_far_as_it_goes(
        self, conditions_service: ConditionsService, session: Session, address: str
    ) -> None:
        _take(conditions_service, a_condition(button={**BUTTON, "address": address}))

        assert _standing(session)["fog"].button_address == address


class TestConditions:
    def test_the_heaviest_is_first_and_of_two_alike_the_one_that_stands_longest(
        self, conditions_service: ConditionsService
    ) -> None:
        def on_the(day: int, key: str, weight: int) -> dict[str, Any]:
            since = f"2026-12-{day:02}T09:00:00+01:00"
            return a_condition(key, weight=weight, since=since)

        _take(
            conditions_service,
            on_the(28, "later", 20),
            on_the(30, "heaviest", 21),
            on_the(1, "lightest", -1),
        )
        _take(
            conditions_service,
            on_the(27, "longest", 20),
            on_the(29, "latest", 20),
            source=HARBOUR,
        )

        for _ in range(2):
            assert [each.key for each in conditions_service.conditions()] == [
                "heaviest",
                "longest",
                "later",
                "latest",
                "lightest",
            ]
            # In another order, as their app lists them.
            _take(
                conditions_service,
                on_the(1, "lightest", -1),
                on_the(28, "later", 20),
                on_the(30, "heaviest", 21),
            )

    def test_two_that_are_alike_in_both_are_always_in_one_order(
        self, conditions_service: ConditionsService
    ) -> None:
        listed = [a_condition(key) for key in ("fog", "ice", "storm")]
        _take(conditions_service, *listed)
        before = [each.key for each in conditions_service.conditions()]

        # A row that is written over moves in the table.
        _take(conditions_service, {**listed[0], "words": "Thick fog"}, *listed[1:])

        assert [each.key for each in conditions_service.conditions()] == before

    def test_todays_four_stand_in_their_order(
        self, conditions_service: ConditionsService
    ) -> None:
        _take(conditions_service, *TODAYS)

        assert [each.key for each in conditions_service.conditions()] == [
            "outage",
            "store_update",
            "week_halt",
            "five_hour_halt",
        ]
