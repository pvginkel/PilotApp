"""The server's settings, each read from the environment variable of its name. The
process doesn't start without one that has no default, and says which it is."""

from typing import Literal

from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # An error in one names no value: two of them are secrets.
    model_config = SettingsConfigDict(
        case_sensitive=True, extra="ignore", hide_input_in_errors=True
    )

    PILOT_TOOLS_TOKEN: SecretStr = Field(
        min_length=1,
        description="The one token that every session of the fleet calls the tools with",
    )
    PILOT_TOOLS_CORE_URL: HttpUrl = Field(
        description="Where Core answers, which gives this server the token for its calls",
    )
    PILOT_TOOLS_PROJECTS_URL: HttpUrl = Field(description="Where Projects answers")
    PILOT_TOOLS_CLIENT_ID: str = Field(
        min_length=1, description="The name that this server signs in to Core with"
    )
    PILOT_TOOLS_CLIENT_SECRET: SecretStr = Field(
        min_length=1, description="The secret that goes with that name"
    )

    PILOT_TOOLS_HOST: str = Field(
        default="0.0.0.0", description="The address that the server listens at"
    )
    PILOT_TOOLS_PORT: int = Field(
        default=3506, ge=0, le=65_535, description="The port that it listens on"
    )
    PILOT_TOOLS_LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO", description="The least that it logs"
    )
