"""The server as a process: `python -m pilot_tools`."""

import logging

import uvicorn

from pilot_tools.calls import Apps
from pilot_tools.server import build_app
from pilot_tools.settings import Settings


def main() -> None:
    settings = Settings()
    logging.basicConfig(
        level=settings.PILOT_TOOLS_LOG_LEVEL,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    apps = Apps(
        core_url=str(settings.PILOT_TOOLS_CORE_URL),
        projects_url=str(settings.PILOT_TOOLS_PROJECTS_URL),
        client_id=settings.PILOT_TOOLS_CLIENT_ID,
        client_secret=settings.PILOT_TOOLS_CLIENT_SECRET.get_secret_value(),
    )
    uvicorn.run(
        build_app(settings.PILOT_TOOLS_TOKEN.get_secret_value(), apps),
        host=settings.PILOT_TOOLS_HOST,
        port=settings.PILOT_TOOLS_PORT,
        log_level=settings.PILOT_TOOLS_LOG_LEVEL.lower(),
    )


if __name__ == "__main__":
    main()
