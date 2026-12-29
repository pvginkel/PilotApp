"""A token that an app has as itself, to call another app with. Core gives it for the
app's own name and secret, in the form and with the answers that the sign-in provider
has for it (OAuth 2.0's client credentials, RFC 6749), so that a program which knows
that grant changes an address and no code."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AppTokenRequestSchema(BaseModel):
    """What an app asks its token with, sent as a form."""

    grant_type: Literal["client_credentials"] = Field(
        description="The kind of the token: one of the app's own"
    )
    client_id: str = Field(description="The app's name", examples=["example-service"])
    client_secret: str = Field(repr=False, description="The app's secret")


class AppTokenSchema(BaseModel):
    """An app's token, and how long it is good."""

    # An error in one names no value of it: the token is one of them.
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: str = Field(
        repr=False,
        description="The token, for the Authorization header of a call to another app",
    )
    expires_in: int = Field(description="Seconds until it ends", examples=[300])
    token_type: str = Field(
        default="Bearer", description="How it is sent", examples=["Bearer"]
    )


class TokenRefusalSchema(BaseModel):
    """Why there is no token, nor would be by asking again (RFC 6749, 5.2)."""

    error: str = Field(
        description="The kind of the refusal, as RFC 6749 names it",
        examples=["invalid_client"],
    )
    error_description: str = Field(
        default="",
        description="The refusal in words",
        examples=["Invalid client or Invalid client credentials"],
    )
