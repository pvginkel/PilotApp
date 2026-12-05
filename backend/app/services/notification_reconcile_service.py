"""A member's notifications of a project (F94, F147; DB 157, 224 to 226, 307
to 315, 633; DB decisions 74 and 88): one push for each item that waits on
them, under the item's id, to every browser of theirs, online or not, alerting
once. What they were alerted of is their membership's Item Sightings.

The reconcile of one member reads what waits on them
(`StandingNotificationService`) and their sightings, in their turn:

- the sightings of their closed memberships go, and those of an item that no
  longer waits on them (D157), so that an item that comes to wait again
  alerts again; with the project archived, their membership closed or
  nothing waiting on them, every one goes and nothing is pushed, since
  nothing is pushed to close a notification: so the last item answered,
  Archive and Leave push nothing;
- with a browser subscribed, each item that waits with no sighting is pushed,
  a push each, every push carrying what may stand on their devices, read
  after the compare (DB 314, 642), and a push some browser of theirs took
  writes that item's sighting (`WebPushService.push`); one that none took
  writes none, so that their next reconcile pushes it again.

Nothing else writes a sighting, and no page of theirs is read. Each push
writes a line to the log once the push services have answered it (F94.4).
Nothing is retried: a push service's failure is logged and counted where the
push is sent.

The loop `notification:<project id>` reconciles each member of the project.
The engine bus's `ProjectChanged` asks for it once its commit is in: a commit
that touches the project's items, a work item's state, its membership or its
transitions. `WorkMoved` alone is not heard: it moves a work item's line,
which no notification shows, and a move of its state carries `ProjectChanged`
(`work_status.work_moved`). STARTUP's reconcile asks for it for every project
with an open membership of the project unarchived, or with a sighting, so
that a change no after-commit reconcile reached is found then.

A member's pushes in one project go out at most once in `spacing_seconds`,
two by default (F94.4; DB 226), from their last pushes, taken or not, as their
memberships' `notification_sent_at` record it, so that it holds across the two
processes of a roll. Pushes due inside it are compared again at its end, the
run waiting with no turn and no database connection held: the items that
came to wait inside the window go out at its end, a push each, and one that
stopped waiting inside it pushes nothing. A run told to stop pushes nothing
more; what it held stays unsighted in the record, for the member's next
reconcile.

A member's turn is one transaction under an advisory lock (`advisory_turn`),
from before the record is read until what the pushes came to is written, so
that two processes push them once. The compare, the pushes' own reads and
deletes, and the write run in it, so that a turn holds one connection and
never waits on the pool for another. Before the push services' calls, what
the compare did is rolled back to a savepoint, the write doing again what the
compare deleted: across them the transaction holds its lock alone, no row or
table locked, and no request or commit waits on them.

The publish that turns an item urgent deletes its sightings outside any turn
(DB 633, `DocumentService.publish`). So the write records the sightings of
the items it pushed alone: one the compare read sighted that such a publish
deleted while the pushes were out stays deleted, and the next reconcile
alerts for it.
"""

import logging
import uuid
from collections.abc import Callable, Collection, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import and_, delete, exists, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.database import scoped_session
from app.engine.bus import EngineBus, EngineEvent, ProjectChanged
from app.models import ItemSighting, Project, ProjectMember, PushSubscription
from app.services.advisory_turn import advisory_turn, let_go, turn_key
from app.services.standing_notification_service import StandingNotification
from app.services.supervisor import LoopHandle, Supervisor
from app.services.web_push import WebPushService

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

NOTIFICATION_JOB = "notification"

NOTIFICATION_SPACING_SECONDS = 2.0
"""The least time between two of a member's pushes in one project (F94.4)."""

NOTIFICATION_LOCK = 224
"""The first key of a member's turn (`advisory_turn`); the second is drawn
from the person's and the project's ids."""

type _Member = tuple[uuid.UUID, uuid.UUID]
"""A project's id and a person's, a member to reconcile."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class _Due:
    """A member's pushes the compare found wanting, and what it read."""

    membership_ids: tuple[int, ...]
    """Every membership of the person's in the project."""
    holder_id: int
    """The open membership, whose pushes they are."""
    waiting: frozenset[uuid.UUID]
    """Every item that waits on the member."""
    unsighted: tuple[StandingNotification, ...]
    """The notifications of the items that wait with no sighting, in the
    order placed, a push each."""
    last_push: datetime | None
    """When the person's last pushes in the project went out; none before
    their first."""


class NotificationReconcileService:
    """Pushes each member a notification of each item that waits on them, as
    what waits and their sightings say."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        engine_bus: EngineBus,
        web_push_service: WebPushService,
        spacing_seconds: float = NOTIFICATION_SPACING_SECONDS,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        """Register the `notification` job, whose reconcile runs at STARTUP,
        and hear the engine's bus; where the deployment pushes nothing,
        neither.

        Args:
            container: Gives each transaction its database session, and the
                notifications each member should see
            supervisor: Runs the reconciles
            engine_bus: Tells of each commit that moves what a project's
                screens show
            web_push_service: Pushes to a person's browsers; with no key,
                nothing is pushed
            spacing_seconds: The least time between two of a member's pushes
                in one project
            clock: The time the window is measured on and a push is stamped
                with; a test sets it, so that a window does not depend on
                how long the test took
        """
        self._clock = clock
        self._container = container
        self._supervisor = supervisor
        self._web_push = web_push_service
        self._spacing = timedelta(seconds=spacing_seconds)
        if web_push_service.public_key is None:
            return
        supervisor.register_job(
            NOTIFICATION_JOB, needs_controller=False, reconcile=self._reconcile_all
        )
        engine_bus.subscribe(self._heard)

    def reconcile(self, project_id: uuid.UUID, handle: LoopHandle) -> None:
        """The loop `notification:<project id>`'s run: each person with a
        membership of the project open or with a sighting, compared in their
        turn and pushed when due. One whose last pushes in the project are not
        yet `spacing_seconds` old is compared again once they are, the run
        waiting with no turn and no database connection held. Returns once
        each is, or when the loop is told to stop, pushing nothing more."""
        with scoped_session(self._container) as db:
            people = db.scalars(
                select(ProjectMember.user_id)
                .where(ProjectMember.project_id == project_id, _looked_at())
                .distinct()
                .order_by(ProjectMember.user_id)
            ).all()
        members: Sequence[_Member] = [(project_id, person) for person in people]
        while members:
            spaced: list[tuple[_Member, datetime]] = []
            for member in members:
                if handle.stopping:
                    return
                after = self._reconcile_member(*member)
                if after is not None:
                    spaced.append((member, after))
            if not spaced:
                return
            members = [member for member, _ in spaced]
            wake = min(at for _, at in spaced)
            if handle.wait(max((wake - self._clock()).total_seconds(), 0.0)):
                for project, person in members:
                    logger.info(
                        "The pushes of project %s's items to %s are left to "
                        "their next reconcile: the run stopped inside its window",
                        project,
                        person,
                    )
                return

    def _heard(self, event: EngineEvent) -> None:
        if isinstance(event, ProjectChanged):
            self._start(event.project_id)

    def _reconcile_all(self, db: Session) -> None:
        """At STARTUP: the reconcile of every project with an open membership
        of the project unarchived, or with a sighting, archived projects' and
        closed memberships' among them."""
        projects = db.scalars(
            select(ProjectMember.project_id)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(
                or_(
                    and_(ProjectMember.left_at.is_(None), Project.archived.is_(False)),
                    _sighted(),
                )
            )
            .distinct()
            .order_by(ProjectMember.project_id)
        ).all()
        for project_id in projects:
            self._start(project_id)

    def _start(self, project_id: uuid.UUID) -> None:
        # Again: a commit after the run's last read is reconciled by a run
        # after it.
        self._supervisor.start_loop(
            NOTIFICATION_JOB,
            partial(self.reconcile, project_id),
            key=str(project_id),
            again=True,
        )

    def _reconcile_member(
        self, project_id: uuid.UUID, person_id: uuid.UUID
    ) -> datetime | None:
        """The member's compare and pushes, in their turn; with their last
        pushes not yet `spacing_seconds` old, nothing pushed, and the time
        they are."""
        with self._turn(person_id, project_id) as db:
            compare = db.begin_nested()
            due = self._compare(db, project_id, person_id)
            if due is None:
                return None
            # What the compare deleted the write deletes again; a compare at
            # the window's end reads it as it was.
            compare.rollback()
            if due.last_push is not None:
                after = due.last_push + self._spacing
                if after > self._clock():
                    return after
            # Read after the compare saw each item it pushes waiting: a list
            # that misses one of them was read before these pushes' `read_at`,
            # so a device closes none of them by it.
            with let_go(db):
                standing = self._container.standing_notification_service(
                    db=db
                ).may_stand(person_id)
            deliveries = self._web_push.push(
                person_id,
                [notification.push(standing) for notification in due.unsighted],
                db,
            )
            for notification, delivery in zip(due.unsighted, deliveries, strict=True):
                logger.info(
                    "Pushed item %s of project %s to user %s: %s",
                    notification.item_id,
                    project_id,
                    person_id,
                    delivery.line(),
                )
            took = [
                notification.item_id
                for notification, delivery in zip(
                    due.unsighted, deliveries, strict=True
                )
                if delivery.took
            ]
            db.execute(
                update(ProjectMember)
                .where(ProjectMember.id == due.holder_id)
                .values(notification_sent_at=self._clock())
            )
            _forget(db, due.membership_ids, due.holder_id, due.waiting)
            db.add_all(
                ItemSighting(member_id=due.holder_id, item_id=item) for item in took
            )
        return None

    def _compare(
        self, db: Session, project_id: uuid.UUID, person_id: uuid.UUID
    ) -> _Due | None:
        """In `db`'s transaction, the member's sightings of what no longer
        waits deleted; the pushes due, if any are."""
        memberships = db.scalars(
            select(ProjectMember)
            .where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == person_id,
            )
            .order_by(ProjectMember.joined_at, ProjectMember.id)
        ).all()
        membership_ids = tuple(membership.id for membership in memberships)
        holder = next((m for m in memberships if m.left_at is None), None)
        if holder is None:
            _forget(db, membership_ids, None, frozenset())
            return None
        notifications = self._container.standing_notification_service(db=db).should_see(
            db.get_one(Project, project_id), [holder]
        )[holder.id]
        waiting = frozenset(notification.item_id for notification in notifications)
        # A closed membership's sightings go, Leave forgetting, and so does
        # that of an item that no longer waits.
        _forget(db, membership_ids, holder.id, waiting)
        sighted = set(
            db.scalars(
                select(ItemSighting.item_id).where(ItemSighting.member_id == holder.id)
            )
        )
        unsighted = tuple(
            notification
            for notification in notifications
            if notification.item_id not in sighted
        )
        if not unsighted:
            return None
        if not db.scalar(select(exists().where(PushSubscription.user_id == person_id))):
            return None
        return _Due(
            membership_ids=membership_ids,
            holder_id=holder.id,
            waiting=waiting,
            unsighted=unsighted,
            last_push=max(
                (m.notification_sent_at for m in memberships if m.notification_sent_at),
                default=None,
            ),
        )

    def _turn(
        self, person_id: uuid.UUID, project_id: uuid.UUID
    ) -> AbstractContextManager[Session]:
        """The member's turn to be pushed, until the block ends."""
        return advisory_turn(
            self._container.session_maker(),
            NOTIFICATION_LOCK,
            turn_key(person_id.bytes, project_id.bytes),
        )


def _sighted() -> ColumnElement[bool]:
    return exists().where(ItemSighting.member_id == ProjectMember.id)


def _looked_at() -> ColumnElement[bool]:
    """A membership that may be pushed, an open one, or that has sightings to
    forget."""
    return or_(ProjectMember.left_at.is_(None), _sighted())


def _forget(
    db: Session,
    membership_ids: Collection[int],
    holder_id: int | None,
    waiting: frozenset[uuid.UUID],
) -> None:
    """The person's sightings in the project, on any of `membership_ids`,
    deleted but for the holder's of `waiting`, the items that wait on them:
    every other membership's, and the holder's of an item not among
    `waiting`. With no holder, every one."""
    others = [member for member in membership_ids if member != holder_id]
    if others:
        db.execute(delete(ItemSighting).where(ItemSighting.member_id.in_(others)))
    if holder_id is None:
        return
    db.execute(
        delete(ItemSighting).where(
            ItemSighting.member_id == holder_id, ItemSighting.item_id.not_in(waiting)
        )
    )
