"""Core, as another app's backend calls it."""

import httpx
from pydantic import BaseModel, ValidationError

from pilot_core_client.app_token import (
    AppTokenRequestSchema,
    AppTokenSchema,
    TokenRefusalSchema,
)
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.people import UserSchema, UsersQuerySchema, UsersSchema
from pilot_core_client.sign_in import SignInCheckSchema

_TIMEOUT = httpx.Timeout(5.0)

# Core asks the sign-in provider in turn, and gives it ten seconds.
_TOKEN_TIMEOUT = httpx.Timeout(15.0, connect=5.0)

# How a call for a token is refused (RFC 6749, 5.2). Any other error says nothing of who
# asks.
_REFUSALS = (400, 401)

# How Core refuses whoever calls: the token is no good, or isn't of a service that is let
# in.
_NOT_LET_IN = (401, 403)


class _RefusalSchema(BaseModel):
    """Why Core refuses whoever calls."""

    error: str
    code: str


class Core:
    """The calls of Core's API, at the address of its backend or of Pilot's site,
    `https://pilot.example.com`. It may be called from any thread.

    A `token` is the calling app's own, which `KeptToken` gives. It is None where nobody
    signs in, as in the dev stack."""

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

    def app_token(self, client_id: str, client_secret: str) -> AppTokenSchema:
        """A new token of the app that has this name and this secret, to call another
        app with. `KeptToken` calls it, and keeps the token for the calls after it.

        Raises:
            RefusedError: the name or the secret is no good.
            UnavailableError: Core didn't answer, or gets none at this moment.
        """
        asked = AppTokenRequestSchema(
            grant_type="client_credentials",
            client_id=client_id,
            client_secret=client_secret,
        )
        try:
            answer = self._http.post(
                "/api/core/token", data=asked.model_dump(), timeout=_TOKEN_TIMEOUT
            )
            if answer.status_code in _REFUSALS:
                refusal = TokenRefusalSchema.model_validate_json(answer.content)
                raise RefusedError(
                    answer.status_code, refusal.error, refusal.error_description
                )
            answer.raise_for_status()
            return AppTokenSchema.model_validate_json(answer.content)
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(f"Core gave the app no token: {error!r}") from error

    def users(self, token: str | None) -> UsersSchema:
        """Every User, and the number of the event up to which they are current.

        Raises:
            RefusedError: the app isn't let in with the token.
            UnavailableError: Core didn't answer.
        """
        return self._users(UsersQuerySchema(), token)

    def user(self, subject: str, token: str | None) -> UserSchema | None:
        """The User who signs in with this, and None where there is none: a person who has
        not chosen a handle yet, or a program that is no service user.

        Raises:
            RefusedError: the app isn't let in with the token.
            UnavailableError: Core didn't answer.
        """
        found = self._users(UsersQuerySchema(subject=subject), token).users
        return found[0] if found else None

    @property
    def events_url(self) -> str:
        """Where Core's events are, for whoever follows them: they are asked for with an
        `EventsQuerySchema`, and with the app's token."""
        return str(self._http.base_url.join("/api/core/events"))

    def _users(self, asked: UsersQuerySchema, token: str | None) -> UsersSchema:
        try:
            answer = self._http.get(
                "/api/core/people",
                params=asked.model_dump(exclude_none=True),
                headers={} if token is None else {"Authorization": f"Bearer {token}"},
            )
            if answer.status_code in _NOT_LET_IN:
                refusal = _RefusalSchema.model_validate_json(answer.content)
                raise RefusedError(answer.status_code, refusal.code, refusal.error)
            answer.raise_for_status()
            return UsersSchema.model_validate_json(answer.content)
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(f"Core didn't give the Users: {error!r}") from error
