"""The helpers the fake controller's tests share."""

import json

from werkzeug.test import Client, TestResponse

TOKEN = "fake-token"


BEARER = {"Authorization": f"Bearer {TOKEN}"}


def _create(http: Client, body: object) -> TestResponse:
    return http.post("/environments", json=body, headers=BEARER)


def _state(frame: bytes) -> dict[str, object]:
    text = frame.decode()
    assert text.startswith("event: state\ndata: ")
    state: dict[str, object] = json.loads(text.removeprefix("event: state\ndata: "))
    return state
