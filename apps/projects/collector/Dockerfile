# The pilot-collector image: the collector's walk and its readings, one process,
# `python -m pilot_collector`. Its build context is the repository's root, not
# collector/: of what the collector takes by path, pilot-collection lies in
# apps/projects/backend/packages and pilot-scenario in the top-level libs/. The
# Dockerfile.dockerignore beside this file keeps the context to what it copies.

# The build and runtime images the backend's image is built on (DockerImages,
# modern-app-backend-build and modern-app-backend): one Python in both, uv, and
# tini.
FROM registry:5000/modern-app-backend-build AS build

# The environment is built where the runtime image holds it: its scripts name
# their interpreter by that path.
ENV UV_PROJECT_ENVIRONMENT=/app/.venv

# The collector's place in the repository, so that the path to a package in its
# pyproject.toml and its lock leads to the same place here.
WORKDIR /src/apps/projects/collector

# The lock names both packages by path, so `uv sync --locked` reads each one's
# pyproject.toml: pilot-collection's, which it installs, and pilot-scenario's,
# the dev group's, which it does not.
COPY apps/projects/backend/packages/pilot-collection /src/apps/projects/backend/packages/pilot-collection
COPY libs/python/pilot-scenario/pyproject.toml /src/libs/python/pilot-scenario/pyproject.toml
COPY apps/projects/collector/pyproject.toml apps/projects/collector/uv.lock ./

RUN uv sync --locked --no-dev --no-install-project

COPY apps/projects/collector/src ./src

# --no-editable: the collector and pilot-collection are installed whole into the
# environment, where an editable install links back into /src, which the
# runtime image does not hold.
RUN uv sync --locked --no-dev --no-editable

FROM registry:5000/modern-app-backend

# git, which the clones of the mirror are made, fetched and read with
# (pilot_collector.mirror).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# The readings' port, COLLECTOR_PORT's default.
EXPOSE 3503

WORKDIR /app

COPY --from=build /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:${PATH}"

# The fleet's home is its environments' user's, uid 1000, and a transcript there
# is that user's alone to read (mode 600).
USER 1000:1000

# Fails the build where the image, as that user, cannot load the process: a
# package left out of the environment, or linked into the build stage's tree.
RUN python -c "import pilot_collector.__main__"

ENTRYPOINT ["tini", "--"]

CMD ["python", "-m", "pilot_collector"]
