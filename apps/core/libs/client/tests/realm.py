"""A realm of the sign-in provider's as this suite has one: keys that it makes itself,
the tokens that it signs with them, and what Core gives an app to check those with.
Every name in it is invented."""

import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.types import PublicKeyTypes
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from pilot_core_client.sign_in import SignInCheckSchema

ISSUER = "https://sign-in.example.com/realms/lake"
AUDIENCE = "boats"
CLIENT = "boats"
ROLE = "rower"
KEY = "the-first-key"

type Json = dict[str, Any]


class Realm:
    def __init__(self) -> None:
        self.keys = {KEY: new_key()}

    def given(self, **other: Any) -> Json:
        """What Core answers, with `other` in place of what it says there."""
        said: Json = {
            "issuer": ISSUER,
            "audience": AUDIENCE,
            "client": CLIENT,
            "role": ROLE,
            "role_claims": [
                ["realm_access", "roles"],
                ["resource_access", AUDIENCE, "roles"],
            ],
            "algorithms": ["RS256", "RS384", "RS512"],
            "keys": [
                published(name, key.public_key()) for name, key in self.keys.items()
            ],
        }
        return said | other

    def check_with(self, **other: Any) -> SignInCheckSchema:
        return SignInCheckSchema.model_validate(self.given(**other))

    def token(
        self,
        *,
        key: rsa.RSAPrivateKey | None = None,
        named: str | None = KEY,
        algorithm: str = "RS256",
        ends_in: float = 300,
        without: tuple[str, ...] = (),
        **claims: Any,
    ) -> str:
        """A person's token, good in all it says but for what is given here. `key`
        signs it in place of the realm's own, and `named` is the key that its header
        names."""
        now = time.time()
        said: Json = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "azp": CLIENT,
            "sub": "a-rowers-subject",
            "name": "Rosa Rower",
            "email": "rosa@example.com",
            "iat": int(now) - 60,
            "exp": now + ends_in,
            "realm_access": {"roles": [ROLE]},
        }
        said |= claims
        return jwt.encode(
            {name: value for name, value in said.items() if name not in without},
            key or self.keys[KEY],
            algorithm=algorithm,
            headers=None if named is None else {"kid": named},
        )


def new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def published(name: str, key: PublicKeyTypes, **other: Any) -> Json:
    """A key as the provider publishes it."""
    if isinstance(key, rsa.RSAPublicKey):
        made: Json = RSAAlgorithm.to_jwk(key, as_dict=True) | {"alg": "RS256"}
        del made["key_ops"]
    else:
        assert isinstance(key, ec.EllipticCurvePublicKey)
        made = ECAlgorithm.to_jwk(key, as_dict=True) | {"alg": "ES256"}
    return made | {"kid": name, "use": "sig"} | other
