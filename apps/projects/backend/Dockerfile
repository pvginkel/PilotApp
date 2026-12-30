# The pilot image: the backend, and Pilot's MCP server. Its build context is the
# repository's root, not this folder, so that it can take the libraries of its own app
# and of those that this one depends on (apps/dependencies.toml), and those of the
# top-level libs/.
# Each one gets a COPY here and its lines in Dockerfile.dockerignore.

# The build image (DockerImages, modern-app-backend-build) carries Python 3.13,
# uv, the -dev packages wheels compile against, and uv's settings: the image's
# own Python, never a downloaded one, and copy mode.
FROM registry:5000/modern-app-backend-build AS build

# The environment is built where the runtime image holds it: its scripts name
# their interpreter by that path.
ENV UV_PROJECT_ENVIRONMENT=/app/.venv

# The backend's place in the repository, so that the path to a library in its
# pyproject.toml and its lock leads to the same place here.
WORKDIR /src/apps/projects/backend

# Core's client package, the top-level libraries, the block DSL, pilot-platform and
# the scenario, this app's own client package, and the backend's one package, the
# collection's shapes.
COPY apps/core/libs/client /src/apps/core/libs/client
COPY libs/python/pilot-dsl /src/libs/python/pilot-dsl
COPY libs/python/pilot-platform /src/libs/python/pilot-platform
COPY libs/python/pilot-scenario /src/libs/python/pilot-scenario
COPY apps/projects/libs/client /src/apps/projects/libs/client
COPY apps/projects/backend/packages ./packages
# The lock names the collector by path, the dev group's, so `uv sync --locked` reads
# its pyproject.toml and does not install it.
COPY apps/projects/collector/pyproject.toml /src/apps/projects/collector/pyproject.toml
COPY apps/projects/backend/pyproject.toml apps/projects/backend/uv.lock ./

# --no-editable: a package is installed whole into the environment, where an
# editable install links back into /src, which the runtime image does not hold.
RUN uv sync --locked --no-dev --no-editable --no-install-project

# The runtime image (DockerImages, modern-app-backend) carries tini, netcat and
# the shared libraries: libmagic, the image codecs and libpq.
FROM registry:5000/modern-app-backend

EXPOSE 3501

WORKDIR /app

COPY --from=build /app/.venv /app/.venv
COPY apps/projects/backend/run.py apps/projects/backend/alembic.ini /app/
COPY apps/projects/backend/alembic /app/alembic
COPY apps/projects/backend/app /app/app
COPY apps/projects/backend/pilot_mcp /app/pilot_mcp

ENV PATH="/app/.venv/bin:${PATH}" \
    DATA_PATH=/app/data \
    FLASK_ENV=production

# Fails the build where the image cannot load one of its two processes: a package left
# out of the environment, or linked into the build stage's tree.
RUN python -c "import run, pilot_mcp.__main__"

ENTRYPOINT ["tini", "--"]

# The API. Pilot's MCP server is the image's second entry point:
# `python -m pilot_mcp`.
CMD ["python","run.py"]
