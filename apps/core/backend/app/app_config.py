"""Application-specific configuration.

This module implements app-specific configuration that is separate from the
infrastructure configuration in config.py.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, TypeAdapter

from app.config import dump_config_for_logging
from app.exceptions import ConfigurationError

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

CORE = "core"
"""Core itself among the apps. It is no entry of their list."""

_LIST = _PROJECT_ROOT.parent / "frontend" / "other-apps" / "apps.json"
"""The list of the apps, which Core's page goes by too. No setting names another one. The
image has it at the same place beside the backend's folder."""


class _ListedApp(BaseModel):
    """An app of the list, by what Core's backend takes of it. What else stands there is the
    page's."""

    name: str
    """The first part of its addresses."""
    client_setting: str | None = None
    """The setting that says which client it signs in to Core with on the stage. An app with
    no backend has none."""


def apps_with_a_backend(the_list: Path) -> dict[str, str]:
    """Each app of a list that has a backend, in the list's order, with the setting that
    says which client it signs in to Core with on the stage."""
    listed = TypeAdapter(list[_ListedApp]).validate_json(the_list.read_bytes())
    return {
        app.name: app.client_setting for app in listed if app.client_setting is not None
    }


_APPS = apps_with_a_backend(_LIST)
"""Read as this module loads, by which the build of an image without the list fails."""


class AppSettings(BaseModel):
    """Application-specific settings.

    Annotate every field that holds a secret ``Annotated[str, Sensitive]``
    (``from app.config import Sensitive``): run.py logs these settings at boot.
    """

    model_config = ConfigDict(from_attributes=True)

    client_settings: dict[str, str] = _APPS
    """The other apps that have a backend, each with the setting that names its client."""

    app_clients: dict[str, str | None] = {CORE: None, **dict.fromkeys(_APPS)}
    """The apps that have a backend, Core first and then in the order of the list, each with
    its client: None for Core, which calls nobody, and for one whose client isn't set."""

    def require_every_client(self) -> None:
        """Refuse a stage that doesn't say which client an app signs in with: whatever that
        app told would be refused, and no event of Core's would ever be cleaned up.

        Raises:
            ConfigurationError: A client isn't set
        """
        missing = [
            setting
            for app, setting in self.client_settings.items()
            if self.app_clients[app] is None
        ]
        if missing:
            raise ConfigurationError(f"{', '.join(missing)} must be set in production")

    def dump_for_logging(self) -> dict[str, str]:
        """Every setting, for the boot log, with the Sensitive ones as ``***``."""
        return dump_config_for_logging(self)

    @classmethod
    def load(
        cls,
        env: Mapping[str, str | None] | None = None,
        flask_env: str = "development",
        apps: Mapping[str, str] = _APPS,
    ) -> "AppSettings":
        """Load app settings from environment variables, by default the process's own over
        those of ``.env``. `apps` are the other apps that have a backend, each with the
        setting that names its client."""
        if env is None:
            env = {**dotenv_values(_PROJECT_ROOT / ".env"), **os.environ}
        clients = {app: env.get(setting) or None for app, setting in apps.items()}
        return cls(client_settings=dict(apps), app_clients={CORE: None, **clients})
