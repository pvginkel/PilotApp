"""Application-specific configuration.

This module implements app-specific configuration that is separate from the
infrastructure configuration in config.py.
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import dump_config_for_logging
from app.exceptions import ConfigurationError

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

CORE = "core"
"""Core itself among the apps."""

_APPS = {CORE: None, "projects": "PROJECTS_CLIENT_ID"}
"""The list of the apps: each one that has a backend, by its name, with the setting that
says which client it signs in to Core with on the stage. Core calls nobody and has none.
This list and those settings are all that Core's backend says of another app."""


class AppEnvironment(BaseSettings):
    """Raw environment variable loading for app-specific settings."""

    model_config = SettingsConfigDict(
        env_file=_PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECTS_CLIENT_ID: str = Field(
        default="",
        description="The client that Projects signs in with as itself, required in production",
    )


class AppSettings(BaseModel):
    """Application-specific settings.

    Annotate every field that holds a secret ``Annotated[str, Sensitive]``
    (``from app.config import Sensitive``): run.py logs these settings at boot.
    """

    model_config = ConfigDict(from_attributes=True)

    app_clients: dict[str, str | None] = dict.fromkeys(_APPS)
    """The apps that have a backend, in the order of the list, each with its client: None
    for Core, and for one whose client isn't set."""

    def require_every_client(self) -> None:
        """Refuse a stage that doesn't say which client an app signs in with: whatever that
        app told would be refused, and no event of Core's would ever be cleaned up.

        Raises:
            ConfigurationError: A client isn't set
        """
        missing = [
            setting
            for app, setting in _APPS.items()
            if setting is not None and self.app_clients[app] is None
        ]
        if missing:
            raise ConfigurationError(f"{', '.join(missing)} must be set in production")

    def dump_for_logging(self) -> dict[str, str]:
        """Every setting, for the boot log, with the Sensitive ones as ``***``."""
        return dump_config_for_logging(self)

    @classmethod
    def load(
        cls, env: "AppEnvironment | None" = None, flask_env: str = "development"
    ) -> "AppSettings":
        """Load app settings from environment variables."""
        if env is None:
            env = AppEnvironment()
        return cls(
            app_clients={
                app: setting and (getattr(env, setting) or None)
                for app, setting in _APPS.items()
            }
        )
