"""The helpers the sync routes' tests share."""

import uuid

from dependency_injector import providers
from prometheus_client.metrics import MetricWrapperBase
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import Project, SaveError
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.session_scope import STORE_REPO
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID

ANSWERED = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: ada
at: 2026-10-12T09:40:00Z
```
"""


BROKEN = ANSWERED + "\n```question id=Q1\n"


MISSPELT_PLAN = '{"tickets": "MD-9"}\n'


HASH = "a" * 64


EVENTS = "/api/projects/sync/events"


def _sample(metric: MetricWrapperBase, name: str) -> float:
    for family in metric.collect():
        for sample in family.samples:
            if sample.name == name:
                return sample.value
    return 0.0


def _configure(container: ServiceContainer, **changes: object) -> None:
    """The app settings with `changes`, for this test."""
    settings = container.app_config().model_copy(update=changes)
    container.app_config.override(providers.Object(settings))


def _bear_item(
    container: ServiceContainer, project: Project, session: models.Session, text: str
) -> str:
    with scoped_session(container):
        container.document_service().bear_item(
            project, "decision", "Which tent?", session, text
        )
    return f"draft-{project.number}/items/1-which-tent.md"


def _brain(session: DbSession, project: Project, kind: str) -> models.Session:
    """A brain session of `project`, a chat's or a job's, in the store."""
    brain = models.Session(
        project_id=project.id,
        environment_id=STORE_ENVIRONMENT_ID,
        kind_code=kind,
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.RUNNING,
    )
    session.add(brain)
    session.flush()
    return brain


def _told(session: DbSession, path: str) -> str:
    """What the hook tells the agent of `path`'s Save Errors, in order."""
    return "".join(
        f"{path}:{error.line}: {error.message}\n"
        for error in session.scalars(
            select(SaveError).where(SaveError.path == path).order_by(SaveError.id)
        )
    )
