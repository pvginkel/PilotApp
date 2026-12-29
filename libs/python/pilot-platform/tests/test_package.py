"""What the package brings along to an app that takes it."""

import re
from importlib.metadata import requires


def test_it_brings_neither_a_driver_nor_a_server_nor_any_app() -> None:
    needed = [
        re.split(r"[^\w-]", each, maxsplit=1)[0]
        for each in requires("pilot-platform") or []
    ]

    assert sorted(needed) == ["httpx", "prometheus-client", "sqlalchemy", "werkzeug"]
