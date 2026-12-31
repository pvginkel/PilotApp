"""The calls to Projects that its client package doesn't have, since what they ask for
leaves Projects: where the repositories sit, and the dashboard's."""

from collections.abc import Mapping, Sequence
from typing import Literal

import httpx
from pilot_projects_client.calls import Call
from pilot_projects_client.errors import NotLetInError, RefusedError, UnavailableError
from pydantic import BaseModel, ValidationError

Query = Mapping[str, str | int | Sequence[str] | None]
"""What a call asks, by name. A list is sent a value at a time, and none isn't sent."""


class _Refusal(BaseModel):
    """The words that Projects says no in."""

    error: str
    code: str | None = None


class UnpackagedCalls:
    """Projects at its address. A call is made with a `Call` of its client package, and what
    goes wrong is that package's errors, told apart as it tells them. It may be made from
    any thread, and it blocks."""

    def __init__(self, url: str) -> None:
        self._http = httpx.Client(base_url=url)

    def ask[Answer: BaseModel](
        self,
        call: Call,
        method: Literal["GET", "PUT"],
        address: str,
        shape: type[Answer],
        *,
        query: Query | None = None,
        body: object = None,
    ) -> Answer:
        """The good answer to a call, in its shape.

        Raises:
            NotLetInError: the server isn't let in with the token.
            RefusedError: Projects refuses what it is asked, and says why.
            UnavailableError: Projects gave no answer that is of any use.
        """
        given = (query or {}).items()
        try:
            answer = self._http.request(
                method,
                address,
                params={name: value for name, value in given if value is not None},
                json=body,
                headers=call.headers(),
                timeout=call.timeout(),
            )
        except httpx.HTTPError as error:
            raise UnavailableError(f"Projects didn't answer: {error!r}") from error
        if not answer.is_success:
            raise _said_no(answer)
        try:
            return shape.model_validate_json(answer.content)
        except ValidationError as error:
            raise UnavailableError(
                f"Projects' answer at {address} can't be read: {error}"
            ) from error


def _said_no(answer: httpx.Response) -> Exception:
    """What an answer is that isn't a good one: a refusal where Projects has a code for it,
    or where it doesn't let the server in, for which it has none at these addresses."""
    try:
        said = _Refusal.model_validate_json(answer.content)
    except ValidationError:
        return UnavailableError(f"Projects answered {answer.status_code}")
    if answer.status_code in (401, 403):
        return NotLetInError(answer.status_code, said.code or "", said.error)
    if said.code is None or answer.is_server_error:
        return UnavailableError(f"Projects answered {answer.status_code}: {said.error}")
    return RefusedError(answer.status_code, said.code, said.error)
