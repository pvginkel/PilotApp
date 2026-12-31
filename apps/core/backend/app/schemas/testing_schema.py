"""Schemas of the suites' endpoints."""

from pydantic import BaseModel, Field

from app.services.fake_keycloak import ACCESS_TOKEN_SECONDS


class TestSessionCreateSchema(BaseModel):
    """Request schema for signing a test person in."""

    subject: str = Field(description="User subject identifier (sub claim)")
    name: str | None = Field(None, description="User display name")
    email: str | None = Field(None, description="User email address")
    roles: list[str] = Field(default_factory=list, description="User roles")
    expires_in: int = Field(
        ACCESS_TOKEN_SECONDS,
        description="Seconds until the access token runs out, below zero for one that has",
    )


class TestSessionResponseSchema(BaseModel):
    """Response schema for a test person signed in: the tokens that the cookies hold,
    for a caller that has no use for a cookie."""

    access_token: str = Field(description="The access cookie's")
    refresh_token: str = Field(description="The refresh cookie's")


class ForceErrorQuerySchema(BaseModel):
    """Query parameters for force-error endpoint."""

    status: int = Field(
        description="HTTP status code to return on next /api/core/ui/auth/self request"
    )


class KeycloakOutageSchema(BaseModel):
    """How the fake Keycloak is away."""

    silent: bool = Field(
        False,
        description="Whether a call waits for the end of the outage. Else it gets an error",
    )


class KeycloakServiceSchema(BaseModel):
    """A client that a service signs in as itself with."""

    client_id: str = Field(description="The service's name")
    client_secret: str = Field(description="Its secret")
    roles: list[str] = Field(default_factory=list, description="Its roles")
    expires_in: int = Field(
        ACCESS_TOKEN_SECONDS, description="Seconds until its tokens run out"
    )


class StreamsOutageSchema(BaseModel):
    """How the pages' streams are out."""

    silent: bool = Field(
        False,
        description="Whether the open ones stay and say nothing more. Else they end",
    )
