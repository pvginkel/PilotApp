"""What more than one tool stands on."""

from datetime import datetime

import pytest

from pilot_tools.tools.shared import in_utc, page_of


class TestPageOf:
    @pytest.mark.parametrize(
        ("offset", "limit", "page", "more"),
        [
            (0, 2, [1, 2], True),
            (1, 2, [2, 3], True),
            (3, 2, [4, 5], False),
            (4, 2, [5], False),
            (5, 2, [], False),
            (9, 2, [], False),
            (0, 3, [1, 2, 3], True),
            # A larger ask gets no more than the most.
            (0, 4, [1, 2, 3], True),
            (0, 99, [1, 2, 3], True),
            (2, 99, [3, 4, 5], False),
        ],
    )
    def test_it_is_the_limit_from_the_offset_on_and_says_whether_more_remain(
        self, offset: int, limit: int, page: list[int], more: bool
    ) -> None:
        assert page_of([1, 2, 3, 4, 5], offset, limit, most=3) == (page, more)


class TestInUtc:
    @pytest.mark.parametrize(
        "moment",
        [
            "2026-12-24T09:30:00Z",
            "2026-12-24T09:30:00.987654+00:00",
            "2026-12-24T10:30:00+01:00",
        ],
    )
    def test_a_time_is_said_in_utc_to_the_second(self, moment: str) -> None:
        assert in_utc(datetime.fromisoformat(moment)) == "2026-12-24T09:30:00Z"
