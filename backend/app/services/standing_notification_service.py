"""The notifications each member of a project should see (F94.1, F94.2, F94.5;
DB 224 to 226): one for each item that waits on them, derived from the
record, carrying what its push does, which the reconcile pushes to the member
until a browser of theirs took it (`NotificationReconcileService`).
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.paths import folder
from app.models import Item, ItemKind, Project, ProjectMember
from app.services.timeline_service import waiting
from app.services.web_push import Push
from app.services.working_on import Reading

_UNTITLED = "New project"
"""A draft's title before its draft names it, as its tab reads it."""

_MAX_TITLE = 250
"""The most of a title: a push's payload is cut in its body alone
(`Push.payload`), which the title leaves room for."""
_CUT = "…"


@dataclass(frozen=True)
class StandingNotification:
    """An item's notification as a member should see it (DB 226)."""

    item_id: uuid.UUID
    """The item that waits on the member, whose id is the `tag` a device
    shows it under."""
    title: str
    """The project's name."""
    body: str
    """The item's title, or its kind's name where it has none; plain text."""
    url: str
    """The item's permalink."""

    def push(self) -> Push:
        """The notification as a push, under the item's id."""
        return Push(
            title=self.title, body=self.body, tag=str(self.item_id), url=self.url
        )


@dataclass(frozen=True)
class _Waiting:
    id: uuid.UUID
    kind: str
    title: str | None
    for_user_id: uuid.UUID | None


class StandingNotificationService:
    def __init__(self, db: Session, base_url: str) -> None:
        self.db = db
        self.base_url = base_url

    def should_see(
        self, project: Project, memberships: Collection[ProjectMember]
    ) -> dict[int, tuple[StandingNotification, ...]]:
        """What each of `memberships`, every one of `project`, should see, by
        the membership's id, in the order the items were placed: one for each
        item that waits on its person while the project is unarchived and the
        membership open, else none (DB 224); a draft and a finished project
        are unarchived (F94)."""
        receiving = {
            membership.id
            for membership in memberships
            if not project.archived and membership.left_at is None
        }
        items = self._waiting(project) if receiving else []
        return {
            membership.id: (
                self._notifications(project, items, membership.user_id)
                if membership.id in receiving
                else ()
            )
            for membership in memberships
        }

    def _notifications(
        self, project: Project, items: list[_Waiting], person_id: uuid.UUID
    ) -> tuple[StandingNotification, ...]:
        """F94.1's notification of each item that waits on the person: an
        item `for` nobody or for them waits on them, one `for` another is not
        theirs (DB 225). The `url` names the project by its address, the name
        its pages' URLs take."""
        title = _cut(project.name or _UNTITLED, _MAX_TITLE)
        timeline = f"{self.base_url}/projects/{folder(project)}"
        return tuple(
            StandingNotification(
                item_id=item.id,
                title=title,
                body=item.kind if item.title is None else item.title,
                url=f"{timeline}/items/{item.id}",
            )
            for item in items
            if item.for_user_id is None or item.for_user_id == person_id
        )

    def _waiting(self, project: Project) -> list[_Waiting]:
        """F94.5's set, in the order placed."""
        return [
            _Waiting(row.id, row.name, row.title, row.for_user_id)
            for row in self.db.execute(
                select(Item.id, ItemKind.name, Item.title, Item.for_user_id)
                .join(ItemKind, ItemKind.code == Item.kind_code)
                .where(Item.project_id == project.id, waiting(Reading(self.db)))
                .order_by(Item.seq)
            )
        ]


def _cut(text: str, limit: int) -> str:
    """`text`, cut to `limit` characters and ending in "…" when longer."""
    return text if len(text) <= limit else text[: limit - len(_CUT)] + _CUT
