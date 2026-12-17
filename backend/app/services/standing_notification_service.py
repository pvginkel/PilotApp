"""The notifications each member of a project should see (F94.1, F94.2, F94.5;
DB 224 to 226): one for each item that waits on them, derived from the
record, carrying what its push does, which the reconcile pushes to the member
until a browser of theirs took it (`NotificationReconcileService`); a link of
Pilot's in its title or its text written as the thing's name (F186.1). And
what may stand on a device of a person's (F94.3; DB 642), which every push
carries and a page of theirs reads.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.engine.permalinks import UNTITLED, item_path, project_link
from app.models import Document, Item, ItemKind, Project, ProjectMember, User
from app.schemas.conditions import ConditionCode
from app.services.permalink_service import PermalinkService
from app.services.timeline_service import waiting, waiting_on
from app.services.usage_halts import UsageHalts
from app.services.web_push import Push, Standing
from app.services.working_on_reading import Reading

_MAX_TITLE = 250
"""The most of a title: a push's payload is cut in its body alone
(`Push.payload`), which the title leaves room for."""
_CUT = "…"
NAME_LENGTH = 80
"""The most characters of a thing's name a link in a push is written as, as
an item's title draws it (F186.3)."""


@dataclass(frozen=True)
class StandingNotification:
    """An item's notification as a member should see it (DB 226)."""

    item_id: uuid.UUID
    """The item that waits on the member, whose id is the `tag` a device
    shows it under."""
    title: str
    """The project's name."""
    body: str
    """The item's title, or its kind's name where it has none; plain text,
    a link of Pilot's in either written as its thing's name."""
    url: str
    """The item's full link (F94.2, F185.1)."""

    def push(self, standing: Standing) -> Push:
        """The notification as a push, under the item's id, carrying
        `standing`."""
        return Push(
            title=self.title,
            body=self.body,
            tag=str(self.item_id),
            url=self.url,
            standing=standing,
        )


@dataclass(frozen=True)
class _Waiting:
    id: uuid.UUID
    seq: int
    kind: str
    title: str | None
    for_user_id: uuid.UUID | None
    path: str | None
    """Its document's file, none for an item with no document."""

    @property
    def body(self) -> str:
        """Its title, or its kind's name where it has none."""
        return self.kind if self.title is None else self.title


class StandingNotificationService:
    def __init__(self, db: Session, base_url: str, usage_halts: UsageHalts) -> None:
        self.db = db
        self.base_url = base_url
        self.usage_halts = usage_halts
        self.permalinks = PermalinkService(db, base_url)

    def may_stand(self, person_id: uuid.UUID) -> Standing:
        """What may stand on a device of the person's (DB 642), and when it
        was read: the ids of the items that wait on them (DB 225) in their
        open memberships of unarchived projects (DB 224), by project and in
        the order placed; the week's halt's code unless an overrule was made
        after the latest week's halt began (`UsageHalts.week_halt_stands`);
        the outage's code, always, since only a swipe closes its
        notification. Nothing else, a `tag` from before decision 88 among
        it.

        `read_at` is the database's clock before the first read, which sees
        every commit made by then."""
        read_at = self.db.scalar(select(func.clock_timestamp()))
        assert read_at is not None
        items = self.db.scalars(
            select(Item.id)
            .join(Project, Project.id == Item.project_id)
            .join(
                ProjectMember,
                and_(
                    ProjectMember.project_id == Item.project_id,
                    ProjectMember.user_id == person_id,
                    ProjectMember.left_at.is_(None),
                ),
            )
            .where(
                Project.archived.is_(False),
                waiting_on(self.db.get_one(User, person_id), Reading(self.db)),
            )
            .order_by(Item.project_id, Item.seq)
        )
        tags = [str(item) for item in items]
        if self.usage_halts.week_halt_stands(self.db):
            tags.append(ConditionCode.WEEK_HALT.value)
        tags.append(ConditionCode.OUTAGE.value)
        return Standing(tuple(tags), read_at.astimezone(UTC))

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
        # One read for the links of every push the project's members get.
        title, *bodies = self.permalinks.worded(
            [project.name or UNTITLED, *(item.body for item in items)], NAME_LENGTH
        )
        worded = list(zip(items, bodies, strict=True))
        return {
            membership.id: (
                self._notifications(
                    project, _cut(title, _MAX_TITLE), worded, membership.user_id
                )
                if membership.id in receiving
                else ()
            )
            for membership in memberships
        }

    def _notifications(
        self,
        project: Project,
        title: str,
        items: list[tuple[_Waiting, str]],
        person_id: uuid.UUID,
    ) -> tuple[StandingNotification, ...]:
        """F94.1's notification of each item that waits on the person, under
        `title`, each with its body as the push words it: an item `for`
        nobody or for them waits on them, one `for` another is not theirs (DB
        225). The `url` is the item's full link (F94.2)."""
        base = project_link(self.base_url, project)
        return tuple(
            StandingNotification(
                item_id=item.id,
                title=title,
                body=body,
                url=f"{base}/{item_path(item.seq, item.title, item.path)}",
            )
            for item, body in items
            if item.for_user_id is None or item.for_user_id == person_id
        )

    def _waiting(self, project: Project) -> list[_Waiting]:
        """F94.5's set, in the order placed."""
        return [
            _Waiting(row.id, row.seq, row.name, row.title, row.for_user_id, row.path)
            for row in self.db.execute(
                select(
                    Item.id,
                    Item.seq,
                    ItemKind.name,
                    Item.title,
                    Item.for_user_id,
                    Document.path,
                )
                .join(ItemKind, ItemKind.code == Item.kind_code)
                .outerjoin(Document, Document.id == Item.id)
                .where(Item.project_id == project.id, waiting(Reading(self.db)))
                .order_by(Item.seq)
            )
        ]


def _cut(text: str, limit: int) -> str:
    """`text`, cut to `limit` characters and ending in "…" when longer."""
    return text if len(text) <= limit else text[: limit - len(_CUT)] + _CUT
