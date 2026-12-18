"""The helpers the dev seed's tests share."""

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Block, Item, Project, ProjectMember, ProjectTransition, User
from app.models.reference import TransitionKind
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer


def _user(session: DbSession, handle: str) -> User:
    return session.scalars(select(User).where(User.handle == handle)).one()


def _items(session: DbSession, project: Project) -> list[Item]:
    return list(
        session.scalars(
            select(Item).where(Item.project_id == project.id).order_by(Item.seq)
        )
    )


def _block(session: DbSession, item: Item, local_id: str) -> Block:
    return session.scalars(
        select(Block).where(Block.document_id == item.id, Block.local_id == local_id)
    ).one()


def _transitions(
    session: DbSession, project: Project
) -> list[tuple[TransitionKind, uuid.UUID]]:
    return [
        (transition.kind_code, transition.by_user_id)
        for transition in session.scalars(
            select(ProjectTransition)
            .where(ProjectTransition.project_id == project.id)
            .order_by(ProjectTransition.at, ProjectTransition.id)
        )
    ]


def _members(session: DbSession, project: Project) -> list[uuid.UUID]:
    """The open memberships' people, in the order they joined."""
    return list(
        session.scalars(
            select(ProjectMember.user_id)
            .where(
                ProjectMember.project_id == project.id, ProjectMember.left_at.is_(None)
            )
            .order_by(ProjectMember.joined_at, ProjectMember.id)
        )
    )


def _plan(container: ServiceContainer, project: Project) -> dict[str, Any]:
    plan: dict[str, Any] = json.loads(container.plan_service().render(project).text)
    return plan


DECISION_TEXT = """```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


def _spec(**spec: Any) -> InventedProjectCreateSchema:
    spec.setdefault("members", ["ada"])
    return InventedProjectCreateSchema.model_validate(spec)


def _session_of(session: DbSession, project: Project) -> models.Session:
    return session.scalars(
        select(models.Session).where(models.Session.project_id == project.id)
    ).one()
