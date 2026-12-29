"""Core, as another app's backend calls it."""

import httpx
from pydantic import ValidationError

from pilot_core_client.errors import UnavailableError
from pilot_core_client.sign_in import SignInCheckSchema

_TIMEOUT = httpx.Timeout(5.0)


class Core:
    """The calls of Core's API, at the address of its backend or of Pilot's site,
    `https://pilot.example.com`. It may be called from any thread."""

    def __init__(self, url: str) -> None:
        self._http = httpx.Client(base_url=url, timeout=_TIMEOUT)

    def sign_in_check(self) -> SignInCheckSchema:
        """What a sign-in is checked with, by Core at this moment. `KeptCheck` calls
        it, and an app checks its tokens by that.

        Raises:
            UnavailableError: Core didn't answer, or has nothing to give yet.
        """
        try:
            answer = self._http.get("/api/core/public/sign-in")
            answer.raise_for_status()
            return SignInCheckSchema.model_validate_json(answer.content)
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(
                f"Core didn't say what a sign-in is checked with: {error!r}"
            ) from error
