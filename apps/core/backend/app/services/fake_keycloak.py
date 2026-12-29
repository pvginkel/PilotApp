"""A fake of Keycloak, for the suites: the one part of a sign-in that is outside Pilot.

Core in testing mode serves it to itself, and to the browser, under
`/api/core/testing/keycloak` (`app/api/testing_keycloak.py`), and is told so by its
OIDC_ISSUER_URL alone. It has what Core asks Keycloak for, at Keycloak's own addresses
below that and in its answers' shapes: its description of itself and its keys, the form
of a sign-in and the way back, the tokens of a code, of a refresh token and of a
service's name and secret, and the sign-out. It signs with a key that it makes as it
starts, so whoever checks its tokens does what they do on a stage.

A test has it refuse, not answer, sign with another key, or give a token with an end of
the test's choice, by the methods that the protocol doesn't have.

Simplifications of the real one: whoever fills in the form is who they say, with the
roles that they say, and is asked at every sign-in, since no session of Keycloak's own
stays in the browser; a sign-in ends when a test or a sign-out ends it, or by its
refresh token's end, which each renewal moves on; a refresh token can be used again; a
role is always one of the client's and never the realm's; a new key leaves the old ones
published; and a service's name is its token's subject.
"""

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from app.services.oidc_client_service import pkce_challenge

ACCESS_TOKEN_SECONDS = 300
REFRESH_TOKEN_SECONDS = 1800

# The longest that a silent outage holds a call: past any timeout of Core's.
_SILENCE_SECONDS = 60.0

type Json = dict[str, Any]


class Refusal(Exception):
    """An error of the protocol, as Keycloak answers it (RFC 6749, 5.2)."""

    def __init__(self, error: str, description: str, status: int = 400) -> None:
        self.status = status
        self.answer = {"error": error, "error_description": description}
        super().__init__(description)


@dataclass(frozen=True)
class Person:
    subject: str
    name: str | None = None
    email: str | None = None
    roles: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Service:
    secret: str
    roles: list[str]
    expires_in: int


@dataclass(frozen=True)
class _Code:
    session: str
    redirect_uri: str
    challenge: str


class FakeKeycloak:
    def __init__(
        self, issuer: str, audience: str, client_id: str, client_secret: str
    ) -> None:
        """The client is the sign-in's own."""
        self._issuer = issuer
        self._audience = audience
        self._client_id = client_id
        self.client_secret = client_secret
        self.expires_in = ACCESS_TOKEN_SECONDS
        """How long an access token lives that a code or a renewal gives."""
        self.asked: list[str] = []
        """The kind of each call for tokens, in their order."""
        self._lock = threading.Lock()
        self._keys: dict[str, rsa.RSAPrivateKey] = {}
        self._refresh_secret = secrets.token_hex(64)
        self._people: dict[str, Person] = {}
        self._codes: dict[str, _Code] = {}
        self._services: dict[str, _Service] = {}
        self._away = False
        self._answers = threading.Event()
        self._answers.set()
        self.change_key()

    # ── What a test has it do ─────────────────────────────────────────

    def sign_in(self, person: Person, expires_in: int = ACCESS_TOKEN_SECONDS) -> Json:
        """The tokens of a new sign-in, with no form and no way back. `expires_in` is
        its access token's, below zero for one that has run out, and says nothing of
        those that its renewals give."""
        return self._tokens(self._begin(person), expires_in)

    def end_sign_ins(self) -> None:
        """Ends every sign-in: from here on it refuses to renew them."""
        with self._lock:
            self._people.clear()

    def change_key(self) -> None:
        """Signs with a new key from here on, and publishes it beside the old ones."""
        with self._lock:
            self._key_id = secrets.token_urlsafe(16)
            self._keys[self._key_id] = rsa.generate_private_key(
                public_exponent=65537, key_size=2048
            )

    def start_outage(self, *, silent: bool = False) -> None:
        """Answers every call with an error until `end_outage()`, or, silent, not at
        all: a call waits for the end, and is then answered as any other."""
        self._away = not silent
        if silent:
            self._answers.clear()
        else:
            self._answers.set()

    def end_outage(self) -> None:
        self._away = False
        self._answers.set()

    def add_service(
        self,
        client_id: str,
        client_secret: str,
        roles: list[str],
        expires_in: int = ACCESS_TOKEN_SECONDS,
    ) -> None:
        """A client that a service signs in as itself with."""
        with self._lock:
            self._services[client_id] = _Service(client_secret, roles, expires_in)

    # ── What Keycloak does ────────────────────────────────────────────

    def answers(self) -> bool:
        """Whether a call is answered, which a silent outage keeps waiting for."""
        return self._answers.wait(_SILENCE_SECONDS) and not self._away

    def description(self) -> Json:
        protocol = f"{self._issuer}/protocol/openid-connect"
        return {
            "issuer": self._issuer,
            "authorization_endpoint": f"{protocol}/auth",
            "token_endpoint": f"{protocol}/token",
            "end_session_endpoint": f"{protocol}/logout",
            "jwks_uri": f"{protocol}/certs",
        }

    def published_keys(self) -> Json:
        with self._lock:
            keys = dict(self._keys)
        return {
            "keys": [
                {
                    "kid": key_id,
                    "kty": "RSA",
                    "alg": "RS256",
                    "use": "sig",
                    "n": public["n"],
                    "e": public["e"],
                }
                for key_id, key in keys.items()
                for public in [RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)]
            ]
        }

    def check_sign_in_request(self, asked: dict[str, str]) -> None:
        """Raises a Refusal for a way to the form that Keycloak would refuse."""
        expected = {
            "client_id": self._client_id,
            "response_type": "code",
            "code_challenge_method": "S256",
        }
        for name, value in expected.items():
            if asked.get(name) != value:
                raise Refusal("invalid_request", f"Invalid parameter: {name}")
        for name in ("redirect_uri", "code_challenge"):
            if not asked.get(name):
                raise Refusal("invalid_request", f"Missing parameter: {name}")
        if "openid" not in asked.get("scope", "").split():
            raise Refusal("invalid_scope", "Invalid scopes")

    def fill_in(self, person: Person, asked: dict[str, str]) -> str:
        """The form filled in: the code that the way back brings."""
        code = secrets.token_urlsafe(24)
        session = self._begin(person)
        with self._lock:
            self._codes[code] = _Code(
                session, asked["redirect_uri"], asked["code_challenge"]
            )
        return code

    def token(self, form: dict[str, str]) -> Json:
        """The answer to a call for tokens.

        Raises:
            Refusal: It gets none.
        """
        kind = form.get("grant_type", "")
        self.asked.append(kind)
        if kind == "client_credentials":
            return self._services_token(form)
        if (form.get("client_id"), form.get("client_secret")) != (
            self._client_id,
            self.client_secret,
        ):
            raise _unknown_client()
        if kind == "authorization_code":
            return self._tokens(self._session_of_code(form), self.expires_in)
        if kind == "refresh_token":
            return self._tokens(self._session_of_refresh(form), self.expires_in)
        raise Refusal("unsupported_grant_type", "Unsupported grant_type")

    def sign_out(self, id_token_hint: str) -> None:
        """Ends the sign-in that the hint is of."""
        said = jwt.decode(id_token_hint, options={"verify_signature": False})
        with self._lock:
            self._people.pop(said["sid"], None)

    def _begin(self, person: Person) -> str:
        session = secrets.token_urlsafe(16)
        with self._lock:
            self._people[session] = person
        return session

    def _session_of_code(self, form: dict[str, str]) -> str:
        with self._lock:
            code = self._codes.pop(form.get("code", ""), None)
        if code is None:
            raise Refusal("invalid_grant", "Code not valid")
        if form.get("redirect_uri") != code.redirect_uri:
            raise Refusal("invalid_grant", "Incorrect redirect_uri")
        if pkce_challenge(form.get("code_verifier", "")) != code.challenge:
            raise Refusal("invalid_grant", "PKCE verification failed")
        return code.session

    def _session_of_refresh(self, form: dict[str, str]) -> str:
        try:
            said = jwt.decode(
                form.get("refresh_token", ""),
                self._refresh_secret,
                algorithms=["HS512"],
                options={"verify_aud": False},
            )
        except jwt.ExpiredSignatureError as e:
            raise Refusal("invalid_grant", "Token is not active") from e
        except jwt.PyJWTError as e:
            raise Refusal("invalid_grant", "Invalid refresh token") from e
        session: str = said["sid"]
        return session

    def _services_token(self, form: dict[str, str]) -> Json:
        name = form.get("client_id", "")
        with self._lock:
            service = self._services.get(name)
        if service is None or form.get("client_secret") != service.secret:
            raise _unknown_client()
        said = self._said_of_access(name, service.roles) | {"azp": name}
        return {
            "access_token": self._signed(said, service.expires_in),
            "expires_in": service.expires_in,
            "token_type": "Bearer",
        }

    def _tokens(self, session: str, expires_in: int) -> Json:
        with self._lock:
            person = self._people.get(session)
        if person is None:
            raise Refusal("invalid_grant", "Session not active")
        who: Json = {"sub": person.subject, "sid": session, "azp": self._client_id}
        if person.name is not None:
            who["name"] = person.name
        if person.email is not None:
            who["email"] = person.email
        access = self._said_of_access(person.subject, person.roles) | who
        now = int(time.time())
        return {
            "access_token": self._signed(access, expires_in),
            "expires_in": expires_in,
            "refresh_token": jwt.encode(
                {
                    "iss": self._issuer,
                    "aud": self._issuer,
                    "typ": "Refresh",
                    "iat": now,
                    "exp": now + REFRESH_TOKEN_SECONDS,
                    "jti": secrets.token_urlsafe(8),
                    **who,
                },
                self._refresh_secret,
                algorithm="HS512",
            ),
            "refresh_expires_in": REFRESH_TOKEN_SECONDS,
            "id_token": self._signed(
                {"typ": "ID", "aud": self._client_id, **who}, expires_in
            ),
            "token_type": "Bearer",
        }

    def _said_of_access(self, subject: str, roles: list[str]) -> Json:
        return {
            "typ": "Bearer",
            "sub": subject,
            "aud": self._audience,
            "resource_access": {self._audience: {"roles": roles}},
        }

    def _signed(self, said: Json, expires_in: int) -> str:
        now = int(time.time())
        with self._lock:
            key_id, key = self._key_id, self._keys[self._key_id]
        return jwt.encode(
            {
                "iss": self._issuer,
                "iat": now,
                "exp": now + expires_in,
                "jti": secrets.token_urlsafe(8),
                **said,
            },
            key,
            algorithm="RS256",
            headers={"kid": key_id},
        )


def _unknown_client() -> Refusal:
    return Refusal(
        "invalid_client", "Invalid client or Invalid client credentials", 401
    )
