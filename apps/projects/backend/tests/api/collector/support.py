"""The helpers the collector's routes' tests share."""

from typing import Any

from flask.testing import FlaskClient
from pilot_collection.publication import PublicationSchema
from werkzeug.test import TestResponse

from tests.support.publications import (
    call,
    collector_headers,
    launch,
    prompt,
    tool_call,
    whole,
)

URL = "/api/projects/collector/publications"


INVENTORY = "/api/projects/collector/inventory"


def _body(publication: PublicationSchema) -> dict[str, Any]:
    return publication.model_dump(mode="json")


def _camp(calls: int = 2) -> PublicationSchema:
    """The main thread's publication: a Launch with its Prompt, and `calls`
    Calls on one chain, the first with a Tool Call."""
    return whole(
        launches=[launch(prompts=[prompt()])],
        calls=[
            call(1, prompt=1, tool_calls=[tool_call(1)]),
            *(
                call(place, predecessor=f"msg_{place - 1:04}")
                for place in range(2, calls + 1)
            ),
        ],
    )


def _post(
    client: FlaskClient,
    body: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> TestResponse:
    return client.post(
        URL, json=body, headers=collector_headers() if headers is None else headers
    )
