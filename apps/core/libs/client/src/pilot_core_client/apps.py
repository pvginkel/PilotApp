"""How Pilot's apps are, as each last told Core of itself. Core hands it on and draws no
conclusion from it. It is for an app that gives events out: by it the old ones go
(`pilot_platform.events.clean_up`)."""

from datetime import datetime

from pydantic import BaseModel, Field


class AppTellingSchema(BaseModel):
    """What an app tells of itself, once a minute while it is without trouble."""

    without_trouble_seconds: int = Field(
        ge=0,
        description="For how long it has been without trouble, by its own clock",
        examples=[720],
    )


class AppToldSchema(AppTellingSchema):
    """What an app last told of itself, and when that was."""

    at: datetime = Field(description="When it told so, by Core's clock")


class AppSchema(BaseModel):
    """An app that has a backend."""

    name: str = Field(description="Its name in Core's list", examples=["projects"])
    told: AppToldSchema | None = Field(
        description="What it last told, and nothing where it never told anything"
    )


class AppsSchema(BaseModel):
    """How the apps are."""

    apps: list[AppSchema] = Field(description="Every app that has a backend")
