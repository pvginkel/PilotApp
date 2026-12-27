"""The helpers the dashboard store service's tests share."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.dashboard.views import SystemView
from app.models import SavedView, User, ViewStar

EARLIER = datetime(2026, 11, 1, 9, tzinfo=UTC)


NOW = datetime(2026, 11, 22, 9, tzinfo=UTC)


STATE = "t=qw&by=project&m=cost.sum&col=none"


OTHER_STATE = "t=d7&by=model&m=cost.sum&col=none"


PANTRY = SystemView("pantry", "Pantry", STATE, "What the pantry's runs cost")


LARDER = SystemView("larder", "Larder", OTHER_STATE)


def _star(db: DbSession, user: User, view: SavedView) -> None:
    db.add(ViewStar(user_id=user.id, saved_view_id=view.id, starred_at=EARLIER))
    db.flush()


def _stars(db: DbSession) -> list[tuple[str | None, str]]:
    return [
        (key, name)
        for key, name in db.execute(
            select(SavedView.key, SavedView.name)
            .join(ViewStar, ViewStar.saved_view_id == SavedView.id)
            .order_by(SavedView.key)
        )
    ]
