"""Core, as another app's backend calls it."""

from typing import Any

import httpx
from pydantic import BaseModel, RootModel, ValidationError

from pilot_core_client.app_token import (
    AppTokenRequestSchema,
    AppTokenSchema,
    TokenRefusalSchema,
)
from pilot_core_client.apps import AppSchema, AppsSchema, AppTellingSchema
from pilot_core_client.errors import RefusedError, UnavailableError
from pilot_core_client.lists import BadgesSchema, ConditionsSchema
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
    """Why Core refuses a call."""

    error: str
    code: str


def core_refuses(status: int, answer: bytes) -> RefusedError:
    """The refusal that an answer of Core's is, by its status and its body.

    Raises:
        ValidationError: it isn't in Core's words.
    """
    refusal = _RefusalSchema.model_validate_json(answer)
    return RefusedError(status, refusal.code, refusal.error)


class _WrongFieldSchema(BaseModel):
    """What is wrong with one field of what Core was sent."""

    loc: list[str | int]
    msg: str


class _ListRefusalSchema(RootModel[_RefusalSchema | list[_WrongFieldSchema]]):
    """Why Core refuses a list: by its rules, or since it isn't in the form of one."""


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

    def apps(self, token: str | None) -> list[AppSchema]:
        """Every app that has a backend, with what it last told of itself.

        Raises:
            RefusedError: the app that asks isn't let in with the token.
            UnavailableError: Core didn't answer.
        """
        try:
            answer = self._call("GET", "/api/core/apps", token)
            return AppsSchema.model_validate_json(answer.content).apps
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(
                f"Core didn't say how the apps are: {error!r}"
            ) from error

    def tell(self, app: str, without_trouble_seconds: float, token: str | None) -> None:
        """Tell for how long an app has been without trouble. It calls this once a minute,
        and not while it has any or is about to stop. `app` is its name in Core's list.

        Raises:
            RefusedError: the token isn't that app's own, or it isn't let in with it.
            UnavailableError: Core didn't answer, or has no app of that name.
        """
        telling = AppTellingSchema(without_trouble_seconds=int(without_trouble_seconds))
        try:
            self._call("PUT", f"/api/core/apps/{app}", token, json=telling.model_dump())
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(
                f"Core didn't take how the app is: {error!r}"
            ) from error

    def channels_url(self, app: str) -> str:
        """Where the web socket is on which an app sends its events to the pages, which is
        opened with the app's token. `ChannelSender` holds it. `app` is the app's name in
        Core's list."""
        address = self._http.base_url.join(f"/api/core/apps/{app}/channels")
        return str(address.copy_with(scheme=address.scheme.replace("http", "ws")))

    def send_badges(self, app: str, badges: BadgesSchema, token: str | None) -> None:
        """Send all the badges that a source of the app's has now, or all that it has for
        one person. `badges_sender` calls it when it is time to. `app` is the app's name in
        Core's list.

        Raises:
            RefusedError: the list is no good, and Core goes on with the one it had: it
                says why. Or the token isn't that app's own, or it isn't let in with it.
            UnavailableError: Core didn't answer, or has no app of that name.
        """
        self._send_list(app, "badges", badges, token)

    def send_conditions(
        self, app: str, conditions: ConditionsSchema, token: str | None
    ) -> None:
        """Send all the conditions that a source of the app's has now. `conditions_sender`
        calls it when it is time to. `app` is the app's name in Core's list.

        Raises:
            RefusedError: the list is no good, and Core goes on with the one it had: it
                says why. Or the token isn't that app's own, or it isn't let in with it.
            UnavailableError: Core didn't answer, or has no app of that name.
        """
        self._send_list(app, "conditions", conditions, token)

    def _send_list(
        self,
        app: str,
        what: str,
        listed: BadgesSchema | ConditionsSchema,
        token: str | None,
    ) -> None:
        try:
            try:
                self._call(
                    "PUT",
                    f"/api/core/apps/{app}/{what}",
                    token,
                    json=listed.model_dump(mode="json"),
                )
            except httpx.HTTPStatusError as error:
                if error.response.status_code != httpx.codes.BAD_REQUEST:
                    raise
                raise _refused_list(error.response) from error
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(
                f"Core didn't take the {what} of {listed.source}: {error!r}"
            ) from error

    def _users(self, asked: UsersQuerySchema, token: str | None) -> UsersSchema:
        try:
            answer = self._call(
                "GET",
                "/api/core/people",
                token,
                params=asked.model_dump(exclude_none=True),
            )
            return UsersSchema.model_validate_json(answer.content)
        except (httpx.HTTPError, ValidationError) as error:
            raise UnavailableError(f"Core didn't give the Users: {error!r}") from error

    def _call(
        self, method: str, address: str, token: str | None, **sent: Any
    ) -> httpx.Response:
        """The good answer to a call that an app makes as itself."""
        answer = self._http.request(
            method,
            address,
            headers={} if token is None else {"Authorization": f"Bearer {token}"},
            **sent,
        )
        if answer.status_code in _NOT_LET_IN:
            raise core_refuses(answer.status_code, answer.content)
        return answer.raise_for_status()


def _refused_list(answer: httpx.Response) -> RefusedError:
    why = _ListRefusalSchema.model_validate_json(answer.content).root
    if isinstance(why, _RefusalSchema):
        return RefusedError(answer.status_code, why.code, why.error)
    wrong = "; ".join(f"{'.'.join(map(str, each.loc))}: {each.msg}" for each in why)
    return RefusedError(answer.status_code, "VALIDATION_FAILED", wrong)
