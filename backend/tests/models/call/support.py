"""The helpers the call model's tests share."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession


def _count(db: DbSession, entity: type) -> int:
    return db.scalar(select(func.count()).select_from(entity)) or 0
