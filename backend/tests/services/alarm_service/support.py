"""The helpers the alarm service's tests share."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import ANY

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import AppPage, User
from app.schemas.conditions import ConditionCode
from app.services.alarm_service import ALARM_JOB, AlarmService
from app.services.condition_service import ConditionService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_push_service import FakePush, FakeSubscription
from app.services.push_subscription_service import PushSubscriptionService
from app.services.supervisor import LoopHandle, Supervisor
from app.services.web_push import WebPushService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.fake_push_service import ServedFakePushService
from tests.support.supervisor import LogWaiter, Supervise

LOGGER = "app.services.alarm_service"


SUPERVISOR_LOGGER = "app.services.supervisor"


LONG_AGO = timedelta(hours=1)


OUTAGE = "The controller has been unreachable"


WEEK = "The week's usage halt"


TEXTS = {ConditionCode.OUTAGE: OUTAGE, ConditionCode.WEEK_HALT: WEEK}


QUESTION = "```question id=Q1\n```\n"


TAGS = {ConditionCode.OUTAGE: "outage", ConditionCode.WEEK_HALT: "week_halt"}


"""Each alarm's `tag`, the condition's code: what a device closes it by."""


@dataclass(frozen=True)
class _Built:
    service: AlarmService
    outage: ControllerOutage
    supervisor: Supervisor
    coordinator: LifecycleCoordinator


def _service(
    container: ServiceContainer,
    supervise: Supervise,
    web_push_service: WebPushService,
    *,
    outage_after_seconds: float = 300.0,
) -> _Built:
    """The alarms on a supervisor of their own, hearing a conditions service
    on an outage of its own."""
    supervisor, coordinator = supervise(container, controller_configured=False)
    outage = ControllerOutage()
    service = AlarmService(
        container=container,
        supervisor=supervisor,
        condition_service=ConditionService(
            container,
            supervisor,
            outage,
            container.usage_halts(),
            container.sse_connection_manager(),
        ),
        web_push_service=web_push_service,
        base_url=container.config().baseurl,
        outage_after_seconds=outage_after_seconds,
    )
    return _Built(service, outage, supervisor, coordinator)


def _started(built: _Built, log: LogWaiter) -> None:
    """STARTUP fired, and its reconcile ended, so that the loops asked for
    start."""
    built.coordinator.fire_startup()
    log.wait_for(rf"Loop {ALARM_JOB} ended")


def _reconcile(
    service: AlarmService, holding: Mapping[ConditionCode, datetime]
) -> None:
    service.reconcile_holding(holding, LoopHandle("test"))


def _now() -> datetime:
    return datetime.now(UTC)


def _person(db: Session, handle: str) -> User:
    return db.scalars(select(User).where(User.handle == handle)).one()


def _subscribe(
    container: ServiceContainer,
    fake: ServedFakePushService,
    web_push_service: WebPushService,
    handle: str,
) -> FakeSubscription:
    """A browser of the person's, subscribed as their switch subscribes it."""
    browser = fake.browser(web_push_service.public_key or "")
    with scoped_session(container) as db:
        PushSubscriptionService(db).subscribe(
            _person(db, handle),
            browser.endpoint,
            browser.keys.p256dh,
            browser.keys.auth,
        )
    return browser


def _switch(container: ServiceContainer, handle: str, *, on: bool) -> None:
    """The person's alarms switch turned, as their profile turns it."""
    with scoped_session(container) as db:
        container.notification_settings_service().switch_alarms(_person(db, handle), on)


def _online(container: ServiceContainer, handle: str, *, beat_at: datetime) -> None:
    """A page of the person's, its beat `beat_at`, committed."""
    with scoped_session(container) as db:
        db.add(AppPage(user_id=_person(db, handle).id, beat_at=beat_at))


def _seen_at(container: ServiceContainer, handle: str) -> datetime | None:
    with scoped_session(container) as db:
        return _person(db, handle).alarm_seen_at


def _seen(container: ServiceContainer) -> dict[str, datetime]:
    """Each User's `alarm_seen_at`, by handle, of those that have one."""
    with scoped_session(container) as db:
        return {
            handle: seen
            for handle, seen in db.execute(
                select(User.handle, User.alarm_seen_at).where(
                    User.alarm_seen_at.is_not(None)
                )
            )
            if seen is not None
        }


def _alarm(container: ServiceContainer, condition: ConditionCode) -> FakePush:
    """The alarm push of `condition`, as the browser decrypts it, with
    whatever list of what may stand (`TestAlarmServiceStanding` reads it)."""
    return FakePush(
        title="Pilot",
        body=TEXTS[condition],
        tag=TAGS[condition],
        url=f"{container.config().baseurl}/",
        renotify=True,
        urgency="high",
        ttl=86400,
        read_at=ANY,
        standing=ANY,
    )


def _pushes(fake: ServedFakePushService, browser: FakeSubscription) -> list[FakePush]:
    return fake.pushes(browser.endpoint)
