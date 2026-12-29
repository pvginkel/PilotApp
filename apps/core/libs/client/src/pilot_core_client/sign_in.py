"""What a sign-in is checked with: Core's answer to an app that checks one by itself."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(min_length=1)]


class SigningKeySchema(BaseModel):
    """A key as the sign-in provider publishes it, a JSON Web Key (RFC 7517). What
    a key of another kind than RSA has beside these is passed on as it is."""

    model_config = ConfigDict(extra="allow")

    kty: str = Field(description="Its kind", examples=["RSA"])
    kid: str | None = Field(
        default=None, description="Its id, which a token names in its header"
    )
    use: str | None = Field(
        default=None,
        description="What it is for. One with another use than sig signs no token",
        examples=["sig"],
    )
    alg: str | None = Field(
        default=None, description="The algorithm it is for", examples=["RS256"]
    )
    n: str | None = Field(default=None, description="An RSA key's modulus")
    e: str | None = Field(default=None, description="An RSA key's exponent")


class SignInCheckSchema(BaseModel):
    """All that a token has to say to be a valid sign-in, and what its signature is
    checked with. Its `keys` make it a JSON Web Key Set (RFC 7517) too."""

    issuer: Name = Field(
        description="Who issued it, as the token's iss",
        examples=["https://auth.example.com/realms/example"],
    )
    audience: Name = Field(
        description="Whom it is for, one of the token's aud", examples=["example-app"]
    )
    client: Name = Field(
        description=(
            "The sign-in's own client. A token that was given to it, by the token's"
            " azp, is a person's, and any other a service's"
        ),
        examples=["example-app"],
    )
    role: Name = Field(
        description="The role that lets somebody in", examples=["editor"]
    )
    role_claims: list[Annotated[list[Name], Field(min_length=1)]] = Field(
        min_length=1,
        description=(
            "Where a token has the roles that count, each place as the names that lead"
            " to a list of roles from the top of the token. A role in any one counts"
        ),
        examples=[
            [["realm_access", "roles"], ["resource_access", "example-app", "roles"]]
        ],
    )
    algorithms: list[Name] = Field(
        min_length=1,
        description="The signature algorithms that count",
        examples=[["RS256", "RS384", "RS512"]],
    )
    keys: list[SigningKeySchema] = Field(
        min_length=1, description="The keys that a token may be signed with"
    )
