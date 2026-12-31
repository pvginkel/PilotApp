# The image of Pilot's MCP server, pilot-tools: one process, `python -m pilot_tools`.
# Its build context is the repository's root, not this folder, since the app takes the
# client packages of Core and of Projects by path. Each library that it takes gets a
# COPY here and its lines in Dockerfile.dockerignore.

# The build and runtime images the apps' backends are built on (DockerImages,
# modern-app-backend-build and modern-app-backend): one Python in both, uv, and tini.
FROM registry:5000/modern-app-backend-build AS build

# The environment is built where the runtime image holds it: its scripts name their
# interpreter by that path.
ENV UV_PROJECT_ENVIRONMENT=/app/.venv

# The app's place in the repository, so that the path to a library in its
# pyproject.toml and its lock leads to the same place here.
WORKDIR /src/apps/mcp/server

COPY apps/core/libs/client /src/apps/core/libs/client
COPY apps/projects/libs/client /src/apps/projects/libs/client
COPY apps/mcp/server/pyproject.toml apps/mcp/server/uv.lock ./

RUN uv sync --locked --no-dev --no-editable --no-install-project

COPY apps/mcp/server/src ./src

# --no-editable: the app and its libraries are installed whole into the environment,
# where an editable install links back into /src, which the runtime image does not hold.
RUN uv sync --locked --no-dev --no-editable

FROM registry:5000/modern-app-backend

# PILOT_TOOLS_PORT's default.
EXPOSE 3506

WORKDIR /app

COPY --from=build /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:${PATH}"

# It writes no file and reads none but its own, so it needs no root.
USER 1000:1000

# Fails the build where the image, as that user, cannot load the process: a library left
# out of the environment, or linked into the build stage's tree.
RUN python -c "import pilot_tools.__main__"

ENTRYPOINT ["tini", "--"]

CMD ["python", "-m", "pilot_tools"]
