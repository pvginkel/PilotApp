"""The check of a token, a person's or a service's, by what Core gave for it. It
calls nothing: whoever has it reads that from Core and hands it over."""

from dataclasses import dataclass
from typing import Any

import jwt

from pilot_core_client.sign_in import SignInCheckSchema, SigningKeySchema

LEEWAY_SECONDS = 30
"""How far the clocks of who issued a token and of who checks it may be apart."""


class TokenExpiredError(Exception):
    """The token was good and has run out."""


class TokenInvalidError(Exception):
    """The token is no good."""


class UnknownKeyError(TokenInvalidError):
    """No key of the check's is the one that the token names. Core may have a newer
    one."""


class CannotCheckYetError(Exception):
    """Nothing can be said of any token, since there is nothing yet to check one
    with."""


@dataclass(frozen=True)
class Caller:
    """Who a good token is of."""

    subject: str
    name: str | None
    email: str | None
    roles: frozenset[str]
    let_in: bool
    """Whether the role that lets somebody in is among the roles."""
    app: str | None
    """The client of the app that is calling, and None for a person."""


@dataclass(frozen=True)
class _Held:
    given: SignInCheckSchema
    keys: dict[str, jwt.PyJWK]


class TokenCheck:
    """Tells who a token is of, by what it was last given to check with."""

    def __init__(self) -> None:
        self._held: _Held | None = None

    def use(self, given: SignInCheckSchema) -> None:
        """Checks with this from now on."""
        self._held = _Held(given, _signing_keys(given.keys))

    def check(self, token: str) -> Caller:
        """Who the token is of. One without the role that lets somebody in is good
        too, and says so in `let_in`.

        Raises:
            TokenExpiredError: the token has run out.
            TokenInvalidError: it is no good, an UnknownKeyError where that is for its
                key alone.
            CannotCheckYetError: `use` was not called yet.
        """
        held = self._held
        if held is None:
            raise CannotCheckYetError("There is nothing yet to check a token with")
        claims = _claims(token, held)
        subject = claims.get("sub")
        if not subject:
            raise TokenInvalidError("Token missing 'sub' claim")
        roles = _roles(claims, held.given.role_claims)
        client = claims.get("azp")
        return Caller(
            subject=subject,
            name=claims.get("name"),
            email=claims.get("email"),
            roles=roles,
            let_in=held.given.role in roles,
            app=None if client == held.given.client else client,
        )


def _signing_keys(given: list[SigningKeySchema]) -> dict[str, jwt.PyJWK]:
    """The keys that a token can be signed with, by their ids: the first of an id,
    and none of a kind that isn't known here."""
    keys: dict[str, jwt.PyJWK] = {}
    for each in given:
        if not each.kid or each.use not in ("sig", None):
            continue
        try:
            key = jwt.PyJWK(each.model_dump(exclude_none=True))
        except jwt.PyJWTError:
            continue
        keys.setdefault(each.kid, key)
    return keys


def _claims(token: str, held: _Held) -> dict[str, Any]:
    try:
        named = jwt.get_unverified_header(token).get("kid")
        if named is None:
            raise TokenInvalidError("Invalid token: it names no key")
        key = held.keys.get(named)
        if key is None:
            raise UnknownKeyError(f'Invalid token: no key is known by the id "{named}"')
        return jwt.decode(
            token,
            key.key,
            algorithms=held.given.algorithms,
            issuer=held.given.issuer,
            audience=held.given.audience,
            leeway=LEEWAY_SECONDS,
            options={"require": ["exp"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise TokenExpiredError("Token has expired") from error
    except jwt.InvalidSignatureError as error:
        raise TokenInvalidError("Invalid token signature") from error
    except (jwt.InvalidIssuerError, jwt.InvalidAudienceError) as error:
        raise TokenInvalidError(
            "Token issuer or audience does not match expected values"
        ) from error
    # A TypeError is for a token that names an algorithm of another kind than its key.
    except (jwt.PyJWTError, TypeError) as error:
        raise TokenInvalidError(f"Invalid token: {error}") from error


def _roles(claims: dict[str, Any], places: list[list[str]]) -> frozenset[str]:
    roles: set[str] = set()
    for place in places:
        found: Any = claims
        for name in place:
            found = found.get(name) if isinstance(found, dict) else None
        if isinstance(found, list):
            roles.update(str(role) for role in found)
    return frozenset(roles)
