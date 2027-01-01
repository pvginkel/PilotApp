"""Revision 0084: a start that is under way as the revision runs goes on with the tree that
was made for it, and one whose reset is still to come has that made. Its way down gives back
what was there."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.models import Environment
from app.models import Hold, Project, Turn
from app.models.reference import HoldKind, RecordKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.relay_send import SESSION_GONE
from app.services.session_record_service import SessionRecordService
from app.services.session_start_environment import _try
from tests.services.session_start.support import _Recording, _run, _services, _verbs
from tests.support.environments import environment_row
from tests.support.fake_controller import client_of
from tests.support.leases import (
    KEPT_IDLE,
    KEPT_RUNNING,
    Record,
    lease_of,
    leases,
    send_leases,
)
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences
from tests.support.supervisor import Supervise

type Claim = tuple[Any, Any, Any]


class _Starts:
    """Starts as the app before the revision left them, each in an environment of the pool
    of its own, which has its title for its id."""

    def __init__(
        self, db: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        self.db = db
        self.container = container
        self.record = Record(db, container, project)
        self.claimed: set[str] = set()

    def written(
        self,
        title: str,
        state: SessionState = SessionState.STARTING,
        *,
        claimed: bool = True,
        hold: HoldKind | None = None,
        conversation: str | None = None,
    ) -> models.Session:
        """`claimed` where its environment was created for it, or reset."""
        run = self.record.work(
            title,
            state,
            KEPT_IDLE if hold is HoldKind.PAUSE else KEPT_RUNNING,
            hold=hold,
        )
        run.conversation_id = conversation
        run.turns = 1
        self.db.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Rename the badge.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        if claimed:
            self.claimed.add(title)
        self.db.flush()
        return run

    def as_the_app_before_left_them(self) -> None:
        """Agents has their leases, and the claims are those that the app before had."""
        send_leases(self.container)
        run_revision(self.db, "0084", "downgrade")
        for env_id in self.record.pooled:
            row = self.db.get_one(Environment, env_id, populate_existing=True)
            row.server_started_at = row.started_pod_at = row.stop_due_at = None
            if env_id in self.claimed:
                row.server_started_at = datetime.now(UTC)
        self.db.flush()

    def made_anew(self) -> None:
        self.as_the_app_before_left_them()
        run_revision(self.db, "0084", "upgrade")

    def fresh_for(self, run: models.Session) -> str | None:
        [lease] = [
            each for each in leases(self.db) if each.id == lease_of(self.db, run.id)
        ]
        return lease.fresh_for

    def claim(self, run: models.Session) -> Claim:
        assert run.environment_id is not None
        row = environment_row(self.db, run.environment_id)
        assert row is not None
        return (row.server_started_at, row.started_pod_at, row.stop_due_at)


@pytest.fixture
def starts(
    session: DbSession, container: ServiceContainer, project: Project
) -> _Starts:
    return _Starts(session, container, project)


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Recording]:
    served = _Recording(keepalive_seconds=0.2)
    client_of(container, served)
    try:
        yield served
    finally:
        served.close()


def _ended_hold(starts: _Starts, run: models.Session) -> None:
    now = datetime.now(UTC)
    starts.db.add(
        Hold(
            session_id=run.id,
            kind_code=HoldKind.WEEK_HALT,
            started_at=now,
            ended_at=now,
        )
    )


def _gone_session(starts: _Starts, run: models.Session) -> None:
    SessionRecordService(
        starts.db,
        starts.container.session_stream_service(),
        starts.container.session_uses(),
    ).append(
        run.id, RecordKind.SERVER, payload={"type": SESSION_GONE, "reason": "Gone"}
    )


class TestRevision0084:
    def test_its_way_up_adds_what_the_model_has(self, session: DbSession) -> None:
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0084", "upgrade")

        assert schema_differences(session) == []

    @pytest.mark.parametrize(
        "happened", [None, _ended_hold, _gone_session], ids=["new", "halted", "lost"]
    )
    def test_a_start_whose_tree_was_made_has_the_try_that_the_app_works_out(
        self,
        starts: _Starts,
        session: DbSession,
        happened: Callable[[_Starts, models.Session], None] | None,
    ) -> None:
        run = starts.written("coming-up")
        held = starts.written("held", SessionState.HELD, hold=HoldKind.OUTAGE)
        if happened is not None:
            happened(starts, run)

        starts.made_anew()

        assert starts.fresh_for(run) == _try(session, run.id)
        assert starts.fresh_for(held) == _try(session, held.id)

    def test_one_that_is_to_be_reset_has_none_and_a_claim(
        self, starts: _Starts
    ) -> None:
        run = starts.written("taken", claimed=False)

        starts.made_anew()

        assert starts.fresh_for(run) is None
        claimed, pod, due = starts.claim(run)
        assert claimed is not None and (pod, due) == (None, None)

    def test_one_that_a_pause_holds_is_reset_whatever_was_made(
        self, starts: _Starts
    ) -> None:
        run = starts.written("paused", SessionState.HELD, hold=HoldKind.PAUSE)

        starts.made_anew()

        assert starts.fresh_for(run) is None

    def test_one_on_a_conversation_is_never_made_afresh(self, starts: _Starts) -> None:
        run = starts.written("goes-on", claimed=False, conversation="conv-1")

        starts.made_anew()

        assert starts.fresh_for(run) is None
        assert starts.claim(run) == (None, None, None)

    def test_its_way_down_gives_back_what_was_there(self, starts: _Starts) -> None:
        """The claim alone told the app before it whether the reset was made."""
        runs = [
            starts.written("coming-up"),
            starts.written("taken", claimed=False),
            starts.written("held", SessionState.HELD, hold=HoldKind.SLOT),
            starts.written("paused", SessionState.HELD, hold=HoldKind.PAUSE),
            starts.written("goes-on", conversation="conv-1"),
        ]
        starts.as_the_app_before_left_them()
        before = [starts.claim(run) for run in runs]
        assert before[1] == (None, None, None)
        assert all(claim[0] is not None for claim in before[:1] + before[2:])

        run_revision(starts.db, "0084", "upgrade")
        run_revision(starts.db, "0084", "downgrade")

        assert [starts.claim(run) for run in runs] == before
        run_revision(starts.db, "0084", "upgrade")


class TestTheStartBehindIt:
    """A start that the release cut goes on."""

    @pytest.mark.parametrize("claimed", [True, False], ids=["made", "still-to-make"])
    def test_it_is_reset_only_where_that_is_still_to_come(
        self,
        starts: _Starts,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        claimed: bool,
    ) -> None:
        run = starts.written("badge", claimed=claimed)
        fake.add_environment("badge", name="badge", status="running")
        service = _services(container, supervise)[0]
        starts.made_anew()

        _run(service, run)

        assert run.state_code == SessionState.RUNNING
        assert run.environment_id == "badge"
        assert _verbs(fake, "badge") == ([] if claimed else ["rename", "stop", "reset"])
