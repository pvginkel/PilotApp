# The image of Core's backend, pilot-core. Its build context is the repository's
# root, not this folder, so that it can take Core's own libraries and those of the
# top-level libs/. Each one gets a COPY here and its lines in
# Dockerfile.dockerignore.

# The build image (DockerImages, modern-app-backend-build) carries Python 3.13,
# uv, the -dev packages wheels compile against, and uv's settings: the image's
# own Python, never a downloaded one, and copy mode.
FROM registry:5000/modern-app-backend-build AS build

# The environment is built where the runtime image holds it: its scripts name
# their interpreter by that path.
ENV UV_PROJECT_ENVIRONMENT=/app/.venv

# The backend's place in the repository, so that the path to a library in its
# pyproject.toml and its lock leads to the same place here.
WORKDIR /src/apps/core/backend

COPY apps/core/libs/client /src/apps/core/libs/client
COPY libs/python/pilot-platform /src/libs/python/pilot-platform
COPY apps/core/backend/pyproject.toml apps/core/backend/uv.lock ./

# --no-editable: a library is installed whole into the environment, where an
# editable install links back into /src, which the runtime image does not hold.
RUN uv sync --locked --no-dev --no-editable --no-install-project

# The runtime image (DockerImages, modern-app-backend) carries tini, netcat and
# the shared libraries: libmagic, the image codecs and libpq.
FROM registry:5000/modern-app-backend

EXPOSE 3521

WORKDIR /app

COPY --from=build /app/.venv /app/.venv
COPY apps/core/backend/run.py apps/core/backend/alembic.ini /app/
COPY apps/core/backend/alembic /app/alembic
COPY apps/core/backend/app /app/app

# The list of the apps, which stands with Core's page: beside the backend's folder, as in
# the repository, since the server looks for it there.
COPY apps/core/frontend/other-apps/apps.json /frontend/other-apps/apps.json

ENV PATH="/app/.venv/bin:${PATH}" \
    DATA_PATH=/app/data \
    FLASK_ENV=production

# Fails the build where the image cannot load the server: a library left out of the
# environment, or linked into the build stage's tree, or the list of the apps left out.
RUN python -c "import run"

ENTRYPOINT ["tini", "--"]

CMD ["python","run.py"]
