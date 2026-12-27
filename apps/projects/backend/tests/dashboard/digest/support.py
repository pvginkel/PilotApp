"""The helpers the digest's tests share."""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import ComponentVersion, Project, User
from app.models.reference import SessionState
from tests.support import transcripts
from tests.support.dashboard import Labelled, Record
from tests.support.labels import COURSE, work_unit
from tests.support.transcripts import STARTED

ZONE = ZoneInfo("Europe/Amsterdam")


QUESTION = "# Which stock?\n\n```question id=Q1\n```\n"


def _at(minutes: float) -> datetime:
    return STARTED + timedelta(minutes=minutes)


def _in_zone(minutes: float) -> datetime:
    return _at(minutes).astimezone(ZONE)


def _course(
    session: DbSession,
    worked: Record,
    kitchen: Labelled,
    title: str,
    costs: tuple[str, ...],
    minutes: tuple[float, ...],
    *,
    ran_in: models.Session | None = None,
    ended: bool = True,
    role: str = "cook",
) -> models.WorkUnit:
    """A course of the menu, of `role`, whose Calls cost `costs` at
    `minutes` past the start, in a thread of their own that `ran_in` ran,
    the record's work item's where none is given."""
    unit = work_unit(
        session,
        f"kitchen|Dinner|{title}",
        COURSE,
        part_of=kitchen.menu,
        role=role,
        ended_at=_at(max(minutes)) if ended else None,
    )
    version = session.get_one(ComponentVersion, worked.thread.read_under_id)
    thread = transcripts.transcript(
        session,
        version,
        session_id=str(uuid.uuid4()),
        first_call_at=_at(min(minutes)),
        last_call_at=_at(max(minutes)),
    )
    start = transcripts.launch(
        session,
        thread,
        session_id=(ran_in or worked.work).id,
        work_unit_id=unit.id,
    )
    for position, (cost, minute) in enumerate(zip(costs, minutes, strict=True), 1):
        transcripts.call(
            session,
            thread,
            position,
            launch_id=start.id,
            completed_at=_at(minute),
            cost=Decimal(cost),
            rewind=False,
            cache_miss=False,
            past_ttl=False,
        )
    return unit


def _elsewhere(
    session: DbSession, person: User, environment: models.Environment
) -> models.Session:
    """A work Session of another project, Bakery."""
    bakery = Project(created_by_user_id=person.id, name="Bakery")
    session.add(bakery)
    session.flush()
    run = models.Session(
        project_id=bakery.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Bakery",
        token_hash="3" * 64,
        state_code=SessionState.ENDED,
    )
    session.add(run)
    session.flush()
    return run
