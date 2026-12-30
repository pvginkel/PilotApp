"""What the package brings along to an app that takes it."""

from importlib.metadata import distributions


def test_it_brings_no_web_framework_along() -> None:
    # The suite's environment has what the package names, and what that names in turn.
    installed = {each.name.lower() for each in distributions()}

    assert {
        "httpx",
        "pilot-core-client",
        "pydantic",
        "pyjwt",
        "websockets",
    } <= installed
    assert not installed & {"django", "fastapi", "flask", "starlette", "werkzeug"}
