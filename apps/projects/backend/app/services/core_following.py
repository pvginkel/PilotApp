"""The following of Core: a job that keeps the copy of its Users by the events in which
Core tells of each change.

It begins with all of them, and goes on from the event up to which these are current. What
goes wrong with it is a problem in the app's health, `core_connection` or `core_event`,
and leaves the app ready. How an app follows another one is pilot-platform's
(`pilot_platform.events.following`), and what fits the copy is `PeopleCopy`'s.
"""

import logging
from functools import partial
from typing import TYPE_CHECKING, Any

from pilot_core_client.events import PERSON_CHANGED
from pilot_core_client.people import UserSchema
from pilot_platform.events.following import (
    FIRST_PAUSE_SECONDS,
    LONGEST_PAUSE_SECONDS,
    Follower,
    Whole,
)
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import FOLLOWED_APPS
from app.services.core_service import CoreService
from app.services.health_service import HealthService
from app.services.people_copy import PeopleCopy
from app.services.supervisor import LoopHandle, Supervisor
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

CORE = "core"
"""Core among the apps that this one follows, and the job that follows it."""


class CoreFollowing:
    """Follows Core, where there is one."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        core_service: CoreService,
        health_service: HealthService,
        first_pause: float = FIRST_PAUSE_SECONDS,
        longest_pause: float = LONGEST_PAUSE_SECONDS,
    ) -> None:
        """Register the job, whose reconcile starts its loop.

        Args:
            container: Gives each transaction its database session
            supervisor: Runs the loop from STARTUP
            core_service: Core
            health_service: Is told of what goes wrong, and that it is over
            first_pause: How long after a try that failed the next one is, twice as
                long each time
            longest_pause: How long it is at most
        """
        if not core_service.there_is_one:
            return
        self._supervisor = supervisor
        self._core = core_service
        self._follower = Follower(
            CORE,
            core_service.events_url,
            followed_apps=FOLLOWED_APPS,
            transaction=partial(scoped_session, container),
            ask_for_all=self._ask_for_all,
            take_all=self._take_all,
            handle={PERSON_CHANGED: self._person_changed},
            report_problem=health_service.report_problem,
            end_problem=health_service.end_problem,
            token=core_service.token,
            first_pause=first_pause,
            longest_pause=longest_pause,
        )
        supervisor.register_job(CORE, needs_controller=False, reconcile=self._start)

    def _start(self, db: Session) -> None:
        self._supervisor.start_loop(CORE, self._follow)

    def _follow(self, handle: LoopHandle) -> None:
        with handle.holding(self._follower) as follower:
            follower.run()

    def _ask_for_all(self) -> Whole[list[UserSchema]]:
        given = self._core.users()
        return Whole(given.up_to, given.users)

    def _take_all(self, db: Session, whole: Whole[list[UserSchema]]) -> None:
        PeopleCopy(db).take_all(whole.content)
        after_commit(
            partial(
                logger.info,
                "Took Core's %d Users, current up to event %d",
                len(whole.content),
                whole.up_to,
            )
        )

    def _person_changed(self, db: Session, data: dict[str, Any]) -> None:
        PeopleCopy(db).take(UserSchema.model_validate(data))
