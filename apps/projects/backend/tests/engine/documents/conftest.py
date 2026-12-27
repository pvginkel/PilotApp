"""The fixtures the documents' tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import PlanTask, Project
from app.models.reference import TaskStatus


@pytest.fixture
def build_task(session: DbSession, project: Project) -> PlanTask:
    """The task `build` of ``project``'s plan."""
    task = PlanTask(
        project_id=project.id,
        task_id="build",
        position=1,
        title="Build the camp",
        status_code=TaskStatus.PENDING,
    )
    session.add(task)
    session.flush()
    return task
