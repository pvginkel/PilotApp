"""What Core asks Keycloak for: its description of itself with the keys that it signs
with, the way to its sign-in form, a sign-in's tokens and their renewal, the sign-out,
and the token of an app that signs in as itself."""

import base64
import hashlib
import logging
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from pilot_core_client.app_token import (
    AppTokenRequestSchema,
    AppTokenSchema,
    TokenRefusalSchema,
)
from pilot_core_client.errors import UnavailableError
from pilot_core_client.sign_in import SignInCheckSchema, SigningKeySchema
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import Settings
from app.exceptions import (
    AuthenticationException,
    SignInUnavailableException,
    TokenRefusedException,
)
from app.services.health_service import CheckResult, CheckStatus, HealthService

# OIDC metrics, their status one of success, refused and unavailable
OIDC_TOKEN_EXCHANGE_TOTAL = Counter(
    "oidc_token_exchange_total",
    "Total authorization code exchange outcomes",
    ["status"],
)
AUTH_TOKEN_REFRESH_TOTAL = Counter(
    "auth_token_refresh_total",
    "Total token refresh outcomes",
    ["status"],
)
AUTH_APP_TOKEN_TOTAL = Counter(
    "auth_app_token_total",
    "Total outcomes of the calls for an app's own token",
    ["status"],
)

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(10.0, connect=5.0)

# The signature algorithms that count.
_ALGORITHMS = ["RS256", "RS384", "RS512"]

# How Keycloak refuses a call for tokens (RFC 6749, 5.2). Any other error is one of its
# own, or of whatever stands before it, and says nothing of what it was asked with.
_REFUSALS = (400, 401)

# What Keycloak calls its refusal of a code or of a refresh token (RFC 6749, 5.2).
# Any other refusal is of what Core said or of Core itself, and none of the person's.
_INVALID_GRANT = "invalid_grant"


class OidcEndpoints(BaseModel):
    """Where Keycloak answers, by its description of itself."""

    authorization_endpoint: str
    token_endpoint: str
    end_session_endpoint: str | None = None
    jwks_uri: str


class _PublishedKeys(BaseModel):
    keys: list[SigningKeySchema]


class TokenResponse(BaseModel):
    """The tokens of a sign-in, as Keycloak gives them."""

    # An error in one names no value of it: the values are the tokens.
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: str
    id_token: str | None = None  # ID token for logout
    refresh_token: str | None = None
    expires_in: int


@dataclass(frozen=True)
class AuthState:
    """State for OIDC authorization flow with PKCE."""

    code_verifier: str  # PKCE code verifier
    redirect_url: str  # Path on the app's origin to redirect to after login
    # The origin (scheme://host) the login came in on. The callback builds
    # the same redirect_uri from it.
    origin: str


class _Refused(Exception):
    """Keycloak refused a call for tokens, by an error of its protocol."""

    def __init__(self, status_code: int, refusal: TokenRefusalSchema) -> None:
        self.status_code = status_code
        self.refusal = refusal
        super().__init__(f"{refusal.error}: {refusal.error_description}")


def callback_uri(origin: str) -> str:
    """Return the OAuth ``redirect_uri`` for an origin (scheme://host).

    The IdP must have it registered for every hostname the app is served on.
    """
    return f"{origin}/api/core/public/auth/callback"


class OidcClientService:
    """Keycloak, as Core calls it. It is asked for its description by
    ``read_sign_in_check``, which ``AuthService`` calls now and then, and until that was
    answered once nobody can sign in."""

    def __init__(
        self, config: Settings, role: str, health_service: HealthService
    ) -> None:
        """``role`` is the one that lets somebody in."""
        self.config = config
        self._role = role
        self._http = httpx.Client(timeout=_TIMEOUT)
        self._endpoints: OidcEndpoints | None = None
        # Not critical: who is signed in stays so while Keycloak is away, and Core's
        # pod is the door to all of Pilot.
        health_service.register_check("keycloak", self.check_readiness, critical=False)

    @property
    def _discovery_url(self) -> str:
        return f"{self.config.oidc_issuer_url}/.well-known/openid-configuration"

    def check_readiness(self) -> CheckResult:
        """Readiness check: Keycloak gives its description of itself."""
        if not self.config.oidc_enabled:
            return CheckResult(CheckStatus.DISABLED)
        answer = self._http.get(self._discovery_url, timeout=2.0)
        if answer.status_code != 200:
            return CheckResult(
                CheckStatus.ERROR, f"Keycloak answered {answer.status_code}"
            )
        return CheckResult(CheckStatus.OK)

    def read_sign_in_check(self) -> SignInCheckSchema:
        """What a sign-in is checked with, by Keycloak at this moment, and where
        Keycloak answers from here on.

        Raises:
            UnavailableError: Keycloak gave none, or not all of it.
        """
        try:
            described = self._http.get(self._discovery_url)
            described.raise_for_status()
            endpoints = OidcEndpoints.model_validate_json(described.content)
            published = self._http.get(endpoints.jwks_uri)
            published.raise_for_status()
            given = SignInCheckSchema.model_validate(
                {
                    "issuer": self.config.oidc_issuer_url,
                    "audience": self.config.oidc_audience,
                    "client": self.config.oidc_client_id,
                    "role": self._role,
                    "role_claims": [
                        ["realm_access", "roles"],
                        ["resource_access", self.config.oidc_audience, "roles"],
                    ],
                    "algorithms": _ALGORITHMS,
                    "keys": _PublishedKeys.model_validate_json(published.content).keys,
                }
            )
        except (httpx.HTTPError, ValidationError) as e:
            raise UnavailableError(_why_unavailable(e)) from e
        self._endpoints = endpoints
        return given

    def _known_endpoints(self, operation: str) -> OidcEndpoints:
        if self._endpoints is None:
            raise SignInUnavailableException(
                operation, "Keycloak hasn't answered since Core started"
            )
        return self._endpoints

    @property
    def end_session_endpoint(self) -> str | None:
        """Where Keycloak ends a sign-in, and None where it named no such address
        or none of its addresses are known yet."""
        return self._endpoints.end_session_endpoint if self._endpoints else None

    def create_auth_state(self, redirect_url: str, origin: str) -> AuthState:
        """Create PKCE auth state for a new login flow.

        The caller is responsible for persisting the returned state (e.g. by
        encrypting it into the OAuth ``state`` parameter).

        Args:
            redirect_url: Path to redirect to after successful authentication
            origin: The origin (scheme://host) the login came in on
        """
        return AuthState(
            code_verifier=secrets.token_urlsafe(32),
            redirect_url=redirect_url,
            origin=origin,
        )

    def build_authorization_url(self, auth_state: AuthState, state_value: str) -> str:
        """Build the OIDC authorization URL for the given auth state.

        Args:
            auth_state: The state of the login, whose origin the ``redirect_uri`` is on
            state_value: Value for the OAuth ``state`` query parameter
                (typically the encrypted auth state blob)

        Raises:
            SignInUnavailableException: Keycloak's addresses aren't known yet
        """
        endpoint = self._known_endpoints("sign in").authorization_endpoint
        params = {
            "client_id": self.config.oidc_client_id,
            "response_type": "code",
            "redirect_uri": callback_uri(auth_state.origin),
            "scope": self.config.oidc_scopes,
            "state": state_value,
            "code_challenge": pkce_challenge(auth_state.code_verifier),
            "code_challenge_method": "S256",
        }
        return f"{endpoint}?{urlencode(params)}"

    def exchange_code_for_tokens(
        self, code: str, auth_state: AuthState
    ) -> TokenResponse:
        """Exchange authorization code for tokens.

        Args:
            code: Authorization code from callback
            auth_state: The state of the login that the code is of

        Raises:
            AuthenticationException: Keycloak refuses the code
            SignInUnavailableException: Keycloak gives no tokens for another reason
        """
        operation = "finish the sign-in"
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": callback_uri(auth_state.origin),
            "code_verifier": auth_state.code_verifier,
        }
        return self._sign_ins_tokens(operation, form, OIDC_TOKEN_EXCHANGE_TOTAL)

    def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        """The tokens that go on where those of the refresh token end.

        Raises:
            AuthenticationException: Keycloak says that this sign-in is over
            SignInUnavailableException: Keycloak gives no tokens for another reason
        """
        operation = "renew the sign-in"
        form = {"grant_type": "refresh_token", "refresh_token": refresh_token}
        return self._sign_ins_tokens(operation, form, AUTH_TOKEN_REFRESH_TOTAL)

    def app_token(self, client_id: str, client_secret: str) -> AppTokenSchema:
        """The token of the app that has this name and this secret, a client of its own
        at Keycloak.

        Raises:
            TokenRefusedException: Keycloak refuses the name or the secret
            SignInUnavailableException: Keycloak gives no token for another reason
        """
        asked = AppTokenRequestSchema(
            grant_type="client_credentials",
            client_id=client_id,
            client_secret=client_secret,
        )
        try:
            return self._tokens(
                "give an app its token",
                asked.model_dump(),
                AppTokenSchema,
                AUTH_APP_TOKEN_TOTAL,
            )
        except _Refused as e:
            AUTH_APP_TOKEN_TOTAL.labels(status="refused").inc()
            raise TokenRefusedException(client_id, e.refusal, e.status_code) from e

    def _sign_ins_tokens(
        self, operation: str, form: dict[str, str], outcomes: Counter
    ) -> TokenResponse:
        """The tokens for the form of a sign-in, with Core's own client in it."""
        client = {
            "client_id": self.config.oidc_client_id,
            "client_secret": self.config.oidc_client_secret,
        }
        try:
            return self._tokens(operation, {**form, **client}, TokenResponse, outcomes)
        except _Refused as e:
            if e.refusal.error == _INVALID_GRANT:
                outcomes.labels(status="refused").inc()
                raise AuthenticationException(
                    f"Cannot {operation} because Keycloak refuses it: {e}"
                ) from e
            outcomes.labels(status="unavailable").inc()
            raise SignInUnavailableException(
                operation, f"Keycloak refuses Core's own call: {e}"
            ) from e

    def _tokens[Given: BaseModel](
        self,
        operation: str,
        form: dict[str, str | None],
        shape: type[Given],
        outcomes: Counter,
    ) -> Given:
        """What Keycloak gives for the form, and the count of its outcome but for a
        refusal, which is the caller's to tell.

        Raises:
            _Refused: Keycloak refuses what the form says
            SignInUnavailableException: Keycloak gives nothing for another reason
        """
        endpoint = self._known_endpoints(operation).token_endpoint
        try:
            answer = self._http.post(endpoint, data=form)
            if answer.status_code in _REFUSALS:
                refusal = TokenRefusalSchema.model_validate_json(answer.content)
                raise _Refused(answer.status_code, refusal)
            answer.raise_for_status()
            given = shape.model_validate_json(answer.content)
        except (httpx.HTTPError, ValidationError) as e:
            outcomes.labels(status="unavailable").inc()
            raise SignInUnavailableException(operation, _why_unavailable(e)) from e
        outcomes.labels(status="success").inc()
        return given


def _why_unavailable(error: httpx.HTTPError | ValidationError) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"Keycloak answered {error.response.status_code}"
    if isinstance(error, httpx.HTTPError):
        return f"Keycloak didn't answer ({type(error).__name__})"
    return "Keycloak's answer can't be read"


def pkce_challenge(code_verifier: str) -> str:
    """The PKCE code challenge of a verifier: its SHA-256, Base64-URL without padding."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
