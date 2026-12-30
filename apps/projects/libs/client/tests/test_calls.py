"""What a call says of itself. What becomes of one is proven on Projects' own routes, in
its backend's suite."""

import pytest

from pilot_projects_client.calls import Call

TOKEN = "the-ferrys-token"


class TestCall:
    def test_it_says_who_calls_and_where_from(self) -> None:
        call = Call(TOKEN, environment="example-harbour-1a2b3c", session="tides")

        assert call.headers() == {
            "Authorization": "Bearer the-ferrys-token",
            "X-Pilot-Environment": "example-harbour-1a2b3c",
            "X-Pilot-Session": "tides",
        }

    @pytest.mark.parametrize("unknown", [None, ""])
    def test_it_does_not_say_what_it_does_not_know(self, unknown: str | None) -> None:
        assert Call(unknown, environment=unknown, session=unknown).headers() == {}

    def test_it_does_not_show_its_token(self) -> None:
        call = Call(TOKEN)

        assert TOKEN not in f"{call} {call!r}"

    def test_it_waits_as_long_as_its_caller_asks_for(self) -> None:
        most, less, least = (
            Call(TOKEN),
            Call(TOKEN, seconds=20),
            Call(TOKEN, seconds=1),
        )

        assert [
            (each.timeout().read, each.timeout().connect)
            for each in (most, less, least)
        ] == [(300, 5), (20, 5), (1, 1)]
