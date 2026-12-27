# The image of Core's backend, pilot-core. Its build context is the repository's
# root, not this folder, so that it can take a library of the top-level libs/.
# Such a library gets a COPY here and a line in Dockerfile.dockerignore.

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

ENV PATH="/app/.venv/bin:${PATH}" \
    DATA_PATH=/app/data \
    FLASK_ENV=production

ENTRYPOINT ["tini", "--"]

CMD ["python","run.py"]
