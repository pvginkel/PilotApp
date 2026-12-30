"""The session that a call about its conversations comes from, as the request says it.

`app.api` is imported inside the tests, as in `test_caller.py`.
"""

import pytest
from flask import Flask, g

from app.models import User
from app.services.auth_service import AuthContext
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)

FLEET = AuthContext(subject="subject-fleet", roles={"editor"})


class TestCallingSession:
    @pytest.mark.parametrize(
        ("headers", "told"),
        [
            (
                {
                    CALLER_ENVIRONMENT_HEADER: "example-1",
                    CALLER_SESSION_HEADER: "tides",
                },
                ("example-1", "tides"),
            ),
            ({CALLER_ENVIRONMENT_HEADER: "", CALLER_SESSION_HEADER: ""}, (None, None)),
            ({}, (None, None)),
        ],
    )
    def test_it_is_what_the_two_headers_say(
        self, app: Flask, headers: dict[str, str], told: tuple[str | None, str | None]
    ) -> None:
        from app.api.calling_session import calling_session

        with app.test_request_context(headers=headers):
            g.auth_context = FLEET
            calling = calling_session(lambda auth, operation: User())

        assert (calling.environment_id, calling.name) == told

    def test_its_user_is_the_callers_for_what_is_asked(self, app: Flask) -> None:
        from app.api.calling_session import calling_session

        user = User()
        asked = []

        def who(auth: AuthContext, operation: str) -> User:
            asked.append((auth, operation))
            return user

        with app.test_request_context():
            g.auth_context = FLEET
            calling = calling_session(who)

        assert calling.service_user("read it") is user
        assert asked == [(FLEET, "read it")]
