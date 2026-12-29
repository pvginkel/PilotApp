"""Who calls an endpoint behind the gate.

`app.api` is imported inside the tests: importing the package registers its endpoints on
the spectree instance that the `app` fixture configures.
"""

import pytest
from flask import Flask, g

from app.exceptions import AuthenticationException
from tests.support.people import a_caller


class TestCaller:
    def test_it_is_who_the_gate_let_in(self, app: Flask) -> None:
        from app.api.caller import caller

        ada = a_caller("ada")

        with app.test_request_context():
            g.auth_context = ada

            assert caller() is ada

    def test_where_nobody_checked_it_is_not_signed_in(self, app: Flask) -> None:
        from app.api.caller import caller

        with app.test_request_context(), pytest.raises(AuthenticationException):
            caller()
