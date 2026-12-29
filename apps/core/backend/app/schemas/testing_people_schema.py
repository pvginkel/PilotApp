"""Schemas of the testing endpoints that make people."""

from pydantic import BaseModel, ConfigDict, Field


class InventedPersonCreateSchema(BaseModel):
    """A person as the handle step makes one, who never signs in."""

    handle: str = Field(description="The person's handle")
    name: str | None = Field(
        None, description="The full name. Without one they are called by their handle"
    )


class InventedPersonSchema(BaseModel):
    """The person that was made."""

    model_config = ConfigDict(from_attributes=True)

    handle: str
    name: str
    avatar_slot: int = Field(description="The place in the colours that they took")


class ServiceUserSchema(BaseModel):
    """A service user as `create-service-user` makes one."""

    model_config = ConfigDict(from_attributes=True)

    handle: str = Field(
        description="Its handle: lower-case letters, digits and hyphens"
    )
    name: str = Field(description="Its name")
    subject: str = Field(
        description="The `sub` of its client's tokens: the client's service account"
    )
