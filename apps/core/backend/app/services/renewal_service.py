"""The renewal of a sign-in, once for all who ask at about the same moment: a browser's
tabs share its cookies, and each finds by itself that the sign-in has run out."""

import math
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field

from app.exceptions import AuthenticationException, SignInUnavailableException
from app.services.auth_service import AuthService
from app.services.oidc_client_service import OidcClientService, TokenResponse

REMEMBERED_SECONDS = 10.0
"""How long a renewal's answer is given again to who asks for the same sign-in."""


@dataclass
class _Renewal:
    """One under way, and then its answer until `over_at`."""

    answer: Future[TokenResponse] = field(default_factory=Future)
    over_at: float = math.inf


class RenewalService:
    """Renews the sign-in of a refresh token. The memory of the last few seconds is this
    process's alone: without it Keycloak is asked once more."""

    def __init__(
        self,
        oidc_client_service: OidcClientService,
        auth_service: AuthService,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._oidc_client_service = oidc_client_service
        self._auth_service = auth_service
        self._clock = clock
        self._lock = threading.Lock()
        # By the refresh token it is asked for with, and by the one that it gave, which
        # a tab has that asks a moment later. A token is known here by its whole text
        # alone: what one says of itself nobody has checked.
        self._renewals: dict[str, _Renewal] = {}

    def renew(self, refresh_token: str) -> TokenResponse:
        """The tokens that go on where those of the refresh token end.

        Raises:
            AuthenticationException: Keycloak says that this sign-in is over
            SignInUnavailableException: Nobody can say so at this moment
        """
        with self._lock:
            self._forget()
            under_way = self._renewals.get(refresh_token)
            if under_way is None:
                renewal = self._renewals[refresh_token] = _Renewal()
        if under_way is not None:
            return under_way.answer.result()
        try:
            tokens = self._ask(refresh_token)
        except BaseException as e:
            with self._lock:
                del self._renewals[refresh_token]
            renewal.answer.set_exception(e)
            raise
        with self._lock:
            # No longer than its token is good for a while yet: one that ran out since
            # would be no answer.
            renewal.over_at = self._clock() + min(
                REMEMBERED_SECONDS, tokens.expires_in / 2
            )
            if tokens.refresh_token is not None:
                self._renewals[tokens.refresh_token] = renewal
        renewal.answer.set_result(tokens)
        return tokens

    def _ask(self, refresh_token: str) -> TokenResponse:
        tokens = self._oidc_client_service.refresh_access_token(refresh_token)
        try:
            # By it Core reads Keycloak's keys again where the token names a new one, so
            # that it has that key by the time an app meets the token and asks for it.
            self._auth_service.check(tokens.access_token)
        except AuthenticationException as e:
            raise SignInUnavailableException(
                "renew the sign-in", f"Keycloak gave a token that is no good: {e}"
            ) from e
        return tokens

    def _forget(self) -> None:
        now = self._clock()
        self._renewals = {
            token: renewal
            for token, renewal in self._renewals.items()
            if renewal.over_at > now
        }
