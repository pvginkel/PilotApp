"""The items waiting on a person, which a tab's badge counts (F1.4)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Block, ClaimAssignment, Environment, Item, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.timeline_status import Badge, waiting_on_a_member, work_status
from app.services.working_on_reading import Reading
from tests.services.timeline.support import (
    ACTION,
    CLAIM,
    CLAIMED_AND_OPEN,
    CONFIRMATION,
    DECISION,
    HALTS,
    NOTICE,
    QUESTION,
    REPLIED,
    SLOTS,
    TWO_ASKS,
    _bear,
    _ben,
    _debriefed,
    _document,
    _halted_end,
    _hard_stopped,
    _job,
    _make,
    _pass_ended,
    _registered,
    _retried,
    _run,
    _wait,
    _work,
)
from tests.support.estimates import ESTIMATES

CLAIMED_ONLY = f"""```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```

```action id=A1
{CLAIM}```

```action id=A2
{CLAIM}```
"""


SETTLED_BY_PILOT = """```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```
"""


@pytest.mark.usefixtures("person")
class TestBadges:
    def _badges(
        self, container: ServiceContainer, person: User | None, *projects: Project
    ) -> dict[uuid.UUID, Badge]:
        return container.timeline_service().badges(
            person,
            [project.id for project in projects],
            Reading(container.db_session()),
        )

    def test_an_open_debrief_notice_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """F26.14, DB 225: the badge leaves it out, and so do the members'
        set, which the project's status and the phone's notification read."""
        project = _make(container)
        run = _work(session, project, environment, SessionState.IDLE)
        _debriefed(
            session, run, {"section": "Test", "role": "test-agent"}, completes=True
        )
        container.record_service().work_done(run.id, REPLIED)
        _pass_ended(session, container, project, run, REPLIED)
        notice = session.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "debrief_notice"
            )
        ).one()
        assert notice.done_at is None

        assert self._badges(container, person, project) == {}
        assert (
            session.scalars(
                select(Item.id).where(
                    Item.project_id == project.id,
                    waiting_on_a_member(Reading(session)),
                )
            ).all()
            == []
        )

    def test_the_open_prose_items_but_the_opening_wait(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(
            container,
            tasks=[{"id": "build", "title": "Build the camp", "status": "pending"}],
        )
        run = _run(session, project, environment)
        _bear(container, project, run, "decision", "Which tent?", DECISION)
        _bear(container, project, run, "question", "Where?", QUESTION)
        _bear(container, project, run, "action", "Pack the stove", ACTION)
        _bear(container, project, run, "decision", "Book the site", CONFIRMATION)
        _bear(container, project, run, "document", "Camp plan", TWO_ASKS)
        _bear(container, project, run, "review", "Refinement", "Read me.\n")

        assert self._badges(container, person, project) == {
            project.id: Badge(6, False, 0)
        }

    def test_a_registered_document_waits_only_once_every_read_of_its_run_is_made(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        # None takes a close before its turn-end read (review 7), and the
        # pass over them all is placed with the run's last.
        project = _make(container)
        run = _run(session, project, environment)
        documents = container.document_service()
        awaiting, read, failed = (
            documents.register(project, run, f"/work/Camp/docs/{name}.md").item
            for name in ("awaiting", "read", "failed")
        )
        assert self._badges(container, person, project) == {}

        documents.publish_read(_document(session, read), "Read me.\n", run.id)
        documents.fail_read(_document(session, failed))

        assert self._badges(container, person, project) == {}

        documents.publish_read(_document(session, awaiting), "Read me.\n", run.id)

        assert self._badges(container, person, project) == {
            project.id: Badge(3, False, 0)
        }

    def test_a_done_item_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "question", "Where?", QUESTION)
        container.record_service().answer(
            _document(session, item), "Q1", person, "The hill"
        )

        assert self._badges(container, person, project) == {}

    def test_a_notice_waits_only_when_it_is_urgent(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        _bear(container, project, run, "notice", "Opens in May", NOTICE)
        assert self._badges(container, person, project) == {}

        _bear(
            container,
            project,
            run,
            "notice",
            "Storm",
            "---\ntitle: Storm\nurgent: true\n---\n\nA storm comes.\n",
        )

        assert self._badges(container, person, project) == {
            project.id: Badge(1, True, 0)
        }

    def test_an_item_for_another_person_waits_on_them_alone(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        ben = _ben(container)
        project = _make(container)
        run = _run(session, project, environment)
        _bear(
            container,
            project,
            run,
            "question",
            "Your boots?",
            "---\ntitle: Your boots?\nfor: ben\n---\n```question id=Q1\n```\n",
        )
        _bear(
            container,
            project,
            run,
            "question",
            "Your tent?",
            "---\ntitle: Your tent?\nfor: ada\n---\n```question id=Q1\n```\n",
        )

        assert self._badges(container, person, project) == {
            project.id: Badge(1, False, 0)
        }
        assert self._badges(container, ben, project) == {project.id: Badge(1, False, 0)}

    def test_before_the_handle_an_item_for_anyone_waits_on_others(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        _bear(container, project, run, "question", "Where?", QUESTION)
        _bear(
            container,
            project,
            run,
            "question",
            "Your tent?",
            "---\ntitle: Your tent?\nfor: ada\n---\n```question id=Q1\n```\n",
        )

        assert self._badges(container, None, project) == {
            project.id: Badge(1, False, 0)
        }

    def test_a_stopped_or_failed_work_item_waits_and_a_running_or_held_one_does_not(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        _work(session, project, environment, SessionState.STOPPED, urgent=True)
        _work(session, project, environment, SessionState.FAILED)
        for state in (
            SessionState.RUNNING,
            SessionState.IDLE,
            SessionState.STARTING,
            # A held start waits on nobody (UC; F141.5).
            SessionState.HELD,
        ):
            _work(session, project, environment, state)
        _work(
            session,
            project,
            environment,
            SessionState.STOPPED,
            done_at=datetime.now(UTC),
            done_cause_code="finished",
        )

        assert self._badges(container, person, project) == {
            project.id: Badge(2, True, 0)
        }

    def test_a_work_item_the_hard_stop_stopped_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 225, 269: its nudge resumes it; one Pilot stopped through its
        tool, no nudge owed, waits."""
        project = _make(container)
        _hard_stopped(session, project, environment)
        assert self._badges(container, person, project) == {}

        tooled = _hard_stopped(session, project, environment)
        session.get_one(models.Session, tooled.id).nudge_owed_at = None
        session.flush()
        assert self._badges(container, person, project) == {
            project.id: Badge(1, False, 0)
        }

    def test_a_work_item_or_a_job_dead_at_the_quota_wall_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 225, 232 (V25): while its nudge is owed; once a reading decides
        the wall missed, it waits on the person as any failed one."""
        project = _make(container)
        walled = [
            _work(session, project, environment, SessionState.FAILED),
            _job(session, project, environment, SessionState.FAILED),
        ]
        for item in walled:
            session.get_one(models.Session, item.id).nudge_owed_at = datetime(
                2026, 10, 30, 9, 5, tzinfo=UTC
            )
        session.flush()
        assert self._badges(container, person, project) == {}
        assert [
            work.nudge_owed
            for work in work_status(
                session,
                [item.id for item in walled],
                unreachable=False,
                halts=HALTS,
                slots=SLOTS,
                estimates=ESTIMATES,
                uses=container.session_uses(),
            ).values()
        ] == [True, True]

        for item in walled:
            session.get_one(models.Session, item.id).nudge_owed_at = None
        session.flush()
        assert self._badges(container, person, project) == {
            project.id: Badge(2, False, 0)
        }

    def test_a_work_item_ended_under_a_halt_or_the_pause_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 232: open, its nudge carries it on once nothing holds it."""
        project = _make(container)
        project.paused = True
        _halted_end(session, project, environment)

        assert self._badges(container, person, project) == {}

    def test_a_failed_or_stopped_job_waits_until_it_is_retried(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """D2: the badge counts the job until its Retry, so a stall shows;
        then its retry, once it fails in turn."""
        project = _make(container)
        failed = _job(session, project, environment, SessionState.FAILED)
        _job(session, project, environment, SessionState.STOPPED)
        assert self._badges(container, person, project) == {
            project.id: Badge(2, False, 0)
        }

        retry = _job(session, project, environment, SessionState.HELD)
        _retried(session, failed, retry)
        assert self._badges(container, person, project) == {
            project.id: Badge(1, False, 0)
        }

        session.get_one(models.Session, retry.id).state_code = SessionState.FAILED
        session.flush()
        assert self._badges(container, person, project) == {
            project.id: Badge(2, False, 0)
        }

    def test_a_wait_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        _wait(session, project, _run(session, project, environment))

        assert self._badges(container, person, project) == {}

    def test_a_document_waits_unless_a_run_holds_its_every_open_block(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """A claim is the person's but while a run holds it (DB 262, 296):
        `held` counts no document whose open blocks are all held, and every
        other, a claim no work item is named for among them (P-106)."""
        project = _make(container)
        run = _run(session, project, environment)
        held = _registered(container, session, project, run, "held", CLAIMED_ONLY)
        _registered(container, session, project, run, "claimed", CLAIMED_ONLY)
        another = _registered(
            container, session, project, run, "another", CLAIMED_AND_OPEN
        )
        _registered(container, session, project, run, "settled", SETTLED_BY_PILOT)
        doing = _work(session, project, environment, SessionState.RUNNING)
        session.add_all(
            ClaimAssignment(work_id=doing.id, block_id=block.id)
            for block in session.scalars(
                select(Block).where(
                    Block.document_id.in_([held.id, another.id]),
                    Block.local_id.in_(["A1", "A2"]),
                )
            )
        )
        session.flush()

        assert self._badges(container, person, project) == {
            project.id: Badge(3, False, 0)
        }

    def test_each_project_counts_its_own(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        camp = _make(container)
        hike = _make(container, name="Hike")
        quiet = _make(container, name="Quiet")
        run = _run(session, camp, environment)
        _bear(container, camp, run, "question", "Where?", QUESTION)
        _bear(container, camp, run, "action", "Pack the stove", ACTION)
        _bear(
            container,
            hike,
            _run(session, hike, environment),
            "question",
            "Which trail?",
            "---\ntitle: Which trail?\nurgent: true\n---\n```question id=Q1\n```\n",
        )

        assert self._badges(container, person, camp, hike, quiet) == {
            camp.id: Badge(2, False, 0),
            hike.id: Badge(1, True, 0),
        }

    def test_it_has_how_many_of_the_items_it_counts_are_folded(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """F1.4, F12.3: the ring's; a folded item it does not count, a calm
        notice, is none of them."""
        project = _make(container)
        run = _run(session, project, environment)
        where = _bear(container, project, run, "question", "Where?", QUESTION)
        stove = _bear(container, project, run, "action", "Pack the stove", ACTION)
        news = _bear(container, project, run, "notice", "Opens in May", NOTICE)
        records = container.record_service()
        records.fold(project, where, True)
        records.fold(project, news, True)

        assert self._badges(container, person, project) == {
            project.id: Badge(2, False, 1)
        }

        records.fold(project, stove, True)

        assert self._badges(container, person, project) == {
            project.id: Badge(2, False, 2)
        }

        records.fold(project, where, False)

        assert self._badges(container, person, project) == {
            project.id: Badge(2, False, 1)
        }
