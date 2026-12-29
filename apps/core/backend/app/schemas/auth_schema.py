"""Schemas of the sign-in's calls."""

from pydantic import BaseModel, Field


class RenewalSchema(BaseModel):
    """When the page is to renew its sign-in next."""

    renew_in: int | None = Field(
        description=(
            "Seconds until the page is to renew its sign-in, a while before it runs"
            " out. None where it doesn't run out, since sign-in is off"
        ),
        examples=[240],
    )


class UserInfoResponseSchema(RenewalSchema):
    """Response schema for current user information."""

    subject: str = Field(description="User subject (sub claim from JWT)")
    email: str | None = Field(description="User email address")
    name: str | None = Field(description="User display name")
    roles: list[str] = Field(description="User roles")
