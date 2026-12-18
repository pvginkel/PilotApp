"""Work and Clarification Run: what a row must hold."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import (
    ClarificationRun,
    Environment,
    Item,
    PilotNote,
    Project,
    Session,
    User,
    Work,
)
from app.models.reference import WorkTrigger
from app.services.container import ServiceContainer
from tests.models.work.support import _entry, _job, _run, _work
from tests.support.database import violated_constraint
from tests.support.pilot_notes import a_turn, noted


@pytest.fixture
def other_project(session: DbSession, person: User) -> Project:
    """A second draft of ``person``'s."""
    draft = Project(created_by_user_id=person.id)
    session.add(draft)
    session.flush()
    return draft


class TestWork:
    def test_a_workers_run_is_one_item_and_one_session(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id),
            ]
        )
        session.flush()

        work = session.get_one(Work, work_id)
        assert work.trigger_code is None
        assert work.trigger_item_id is None
        assert session.get_one(Item, work_id).project_id == project.id
        assert session.get_one(Session, work_id).project_id == project.id

    def test_a_workers_run_keeps_its_brief(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id, brief="Fix the client for v4."),
            ]
        )
        session.flush()
        session.expire_all()

        assert session.get_one(Work, work_id).brief == "Fix the client for v4."

    def test_only_a_workers_run_has_a_brief(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        """DB 652: a job's brief is the server's composition, kept nowhere."""
        job = _job(session, project, environment, project_session, seq=3)
        session.get_one(Work, job).brief = "Set the project up."

        assert violated_constraint(session) == "ck_work_brief"

    def test_a_workers_run_is_placed_in_a_repository(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id, repo="pvginkel/Example"),
            ]
        )
        session.flush()
        session.expire_all()

        assert session.get_one(Work, work_id).repo == "pvginkel/Example"

    def test_a_job_has_its_trigger_and_the_item_that_triggered_it(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        item: Item,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id, kind_code="job"),
                _work(
                    project,
                    work_id,
                    session_kind_code="job",
                    trigger_code=WorkTrigger.ITEM_DONE,
                    trigger_item_id=item.id,
                    autopilot=True,
                ),
            ]
        )
        session.flush()
        session.expire_all()

        work = session.get_one(Work, work_id)
        assert work.trigger_code == WorkTrigger.ITEM_DONE
        assert work.trigger_item_id == item.id
        assert work.autopilot is True

    def test_a_workers_resume_names_the_item_whose_done_resumed_it(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        item: Item,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id, trigger_item_id=item.id),
            ]
        )
        session.flush()

        assert session.get_one(Work, work_id).trigger_item_id == item.id

    def test_a_work_is_an_item(
        self, session: DbSession, project: Project, environment: Environment
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all([_run(project, environment, work_id), _work(project, work_id)])

        assert violated_constraint(session) == "work_project_id_id_fkey"

    def test_a_work_is_a_session(
        self, session: DbSession, project: Project, project_session: Session
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [_entry(project, project_session, work_id, seq=2), _work(project, work_id)]
        )

        assert (
            violated_constraint(session) == "work_project_id_id_session_kind_code_fkey"
        )

    def test_its_item_and_its_session_are_of_one_project(
        self,
        session: DbSession,
        project: Project,
        other_project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(other_project, environment, work_id),
                _work(project, work_id),
            ]
        )

        assert (
            violated_constraint(session) == "work_project_id_id_session_kind_code_fkey"
        )

    def test_its_session_kind_is_its_sessions(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(
                    project,
                    work_id,
                    session_kind_code="job",
                    trigger_code=WorkTrigger.SETUP,
                ),
            ]
        )

        assert (
            violated_constraint(session) == "work_project_id_id_session_kind_code_fkey"
        )

    def test_a_chat_is_never_a_work(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id, kind_code="chat"),
                _work(project, work_id, session_kind_code="chat"),
            ]
        )

        assert violated_constraint(session) == "ck_work_session_kind"

    def test_a_job_has_a_trigger(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id, kind_code="job"),
                _work(project, work_id, session_kind_code="job"),
            ]
        )

        assert violated_constraint(session) == "ck_work_trigger"

    def test_a_workers_run_has_no_trigger(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id, trigger_code=WorkTrigger.WORKER_TURN_ENDED),
            ]
        )

        assert violated_constraint(session) == "ck_work_trigger"

    def test_its_trigger_item_is_of_its_project(
        self,
        session: DbSession,
        project: Project,
        other_project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        elsewhere = _entry(other_project, project_session, uuid.uuid4(), seq=1)
        work_id = uuid.uuid4()
        session.add_all(
            [
                elsewhere,
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id, trigger_item_id=elsewhere.id),
            ]
        )

        assert violated_constraint(session) == "work_project_id_trigger_item_id_fkey"

    def test_its_trigger_item_is_another_item(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id),
                _work(project, work_id, trigger_item_id=work_id),
            ]
        )

        assert violated_constraint(session) == "ck_work_trigger_item"

    def test_a_job_is_placed_in_no_repository(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=2),
                _run(project, environment, work_id, kind_code="job"),
                _work(
                    project,
                    work_id,
                    session_kind_code="job",
                    trigger_code=WorkTrigger.SETUP,
                    repo="pvginkel/Example",
                ),
            ]
        )

        assert violated_constraint(session) == "ck_work_repo"


OFFERED = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


@pytest.fixture
def offered(
    session: DbSession, container: ServiceContainer, project_session: Session
) -> PilotNote:
    """Pilot's note on an action, offering work."""
    project = session.get_one(Project, project_session.project_id)
    item = container.document_service().bear_item(
        project, "action", "Put the key into OpenBao", project_session, OFFERED
    )
    return noted(
        session,
        item,
        "A1",
        a_turn(session, project_session),
        offer="I can store the key myself",
    )


class TestTriggerNote:
    """An offer's job names its Pilot Note and no trigger Item, and only an
    offer's job names one (DB 630)."""

    def _offers_job(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        creator: Session,
        **overrides: object,
    ) -> Work:
        work_id = uuid.uuid4()
        values: dict[str, object] = {
            "session_kind_code": "job",
            "trigger_code": WorkTrigger.OFFER_TAKEN,
        }
        values.update(overrides)
        work = _work(project, work_id, **values)
        session.add_all(
            [
                _entry(project, creator, work_id, seq=5),
                _run(project, environment, work_id, kind_code="job"),
                work,
            ]
        )
        return work

    def test_an_offers_job_names_its_note(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        offered: PilotNote,
    ) -> None:
        work = self._offers_job(
            session, project, environment, project_session, trigger_note_id=offered.id
        )
        session.flush()

        assert (work.trigger_note_id, work.trigger_item_id) == (offered.id, None)

    def test_an_offers_job_without_its_note_is_refused(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        self._offers_job(session, project, environment, project_session)

        assert violated_constraint(session) == "ck_work_trigger_note"

    def test_an_offers_job_names_no_trigger_item(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        offered: PilotNote,
    ) -> None:
        self._offers_job(
            session,
            project,
            environment,
            project_session,
            trigger_note_id=offered.id,
            trigger_item_id=offered.item_id,
        )

        assert violated_constraint(session) == "ck_work_trigger_note"

    @pytest.mark.parametrize("trigger", [WorkTrigger.ITEM_DONE, WorkTrigger.SETUP])
    def test_another_jobs_names_no_note(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        offered: PilotNote,
        trigger: WorkTrigger,
    ) -> None:
        self._offers_job(
            session,
            project,
            environment,
            project_session,
            trigger_code=trigger,
            trigger_note_id=offered.id,
        )

        assert violated_constraint(session) == "ck_work_trigger_note"

    def test_a_workers_run_names_no_note(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        offered: PilotNote,
    ) -> None:
        work_id = uuid.uuid4()
        session.add_all(
            [
                _entry(project, project_session, work_id, seq=5),
                _run(project, environment, work_id),
                _work(project, work_id, trigger_note_id=offered.id),
            ]
        )

        assert violated_constraint(session) == "ck_work_trigger_note"


class TestRetriedBy:
    """A person's Retry of a failed or stopped job: the job retried names the
    job the Retry placed, a recursive list (DB Work)."""

    def test_a_job_is_retried_by_another_job_of_its_project(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        failed = _job(session, project, environment, project_session, seq=2)
        retry = _job(session, project, environment, project_session, seq=3)

        session.get_one(Work, failed).retried_by_id = retry
        session.flush()
        session.expire_all()

        assert session.get_one(Work, failed).retried_by_id == retry
        assert session.get_one(Work, retry).retried_by_id is None

    def test_its_retry_is_of_its_project(
        self,
        session: DbSession,
        project: Project,
        other_project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        failed = _job(session, project, environment, project_session, seq=2)
        elsewhere = _job(session, other_project, environment, project_session, seq=1)

        session.get_one(Work, failed).retried_by_id = elsewhere

        assert (
            violated_constraint(session)
            == "work_project_id_retried_by_id_session_kind_code_fkey"
        )

    def test_its_retry_is_a_job(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        failed = _job(session, project, environment, project_session, seq=2)
        run = _job(
            session, project, environment, project_session, seq=3, kind_code="work"
        )

        session.get_one(Work, failed).retried_by_id = run

        assert (
            violated_constraint(session)
            == "work_project_id_retried_by_id_session_kind_code_fkey"
        )

    def test_a_workers_run_is_never_retried(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        first = _job(
            session, project, environment, project_session, seq=2, kind_code="work"
        )
        second = _job(
            session, project, environment, project_session, seq=3, kind_code="work"
        )

        session.get_one(Work, first).retried_by_id = second

        assert violated_constraint(session) == "ck_work_retried_by"

    def test_a_job_is_not_its_own_retry(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        failed = _job(session, project, environment, project_session, seq=2)

        session.get_one(Work, failed).retried_by_id = failed

        assert violated_constraint(session) == "ck_work_retried_by"

    def test_a_retry_retries_one_job(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        first = _job(session, project, environment, project_session, seq=2)
        second = _job(session, project, environment, project_session, seq=3)
        retry = _job(session, project, environment, project_session, seq=4)
        session.get_one(Work, first).retried_by_id = retry
        session.flush()

        session.get_one(Work, second).retried_by_id = retry

        assert violated_constraint(session) == "uq_work_retried_by_id"


class TestClarificationRun:
    """The role of a worker's run that puts a pass's questions to the writer,
    naming the pass and holding the reply (DB decision 63; 252, 253, 255)."""

    def test_a_run_clarifies_a_pass_and_holds_the_reply_with_its_time(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        passed = _job(session, project, environment, project_session, seq=2)
        run = _job(
            session, project, environment, project_session, seq=3, kind_code="work"
        )
        at = datetime(2026, 9, 24, 14, 21, tzinfo=UTC)
        session.add(
            ClarificationRun(
                id=run, pass_id=passed, reply="## D1\nThe lake.", replied_at=at
            )
        )
        session.flush()
        session.expire_all()

        clarification = session.get_one(ClarificationRun, run)
        assert (
            clarification.pass_id,
            clarification.reply,
            clarification.replied_at,
        ) == (
            passed,
            "## D1\nThe lake.",
            at,
        )

    @pytest.mark.parametrize(
        ("reply", "replied_at"),
        [("## D1\nThe lake.", None), (None, datetime(2026, 9, 24, tzinfo=UTC))],
    )
    def test_its_reply_and_its_time_are_written_together(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
        reply: str | None,
        replied_at: datetime | None,
    ) -> None:
        passed = _job(session, project, environment, project_session, seq=2)
        run = _job(
            session, project, environment, project_session, seq=3, kind_code="work"
        )
        session.add(
            ClarificationRun(id=run, pass_id=passed, reply=reply, replied_at=replied_at)
        )

        assert violated_constraint(session) == "ck_clarification_runs_reply"

    def test_a_run_never_clarifies_itself(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        run = _job(
            session, project, environment, project_session, seq=2, kind_code="work"
        )
        session.add(ClarificationRun(id=run, pass_id=run))

        assert violated_constraint(session) == "ck_clarification_runs_pass"

    def test_a_pass_is_clarified_once(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        passed = _job(session, project, environment, project_session, seq=2)
        first = _job(
            session, project, environment, project_session, seq=3, kind_code="work"
        )
        second = _job(
            session, project, environment, project_session, seq=4, kind_code="work"
        )
        session.add(ClarificationRun(id=first, pass_id=passed))
        session.flush()
        session.add(ClarificationRun(id=second, pass_id=passed))

        assert violated_constraint(session) == "uq_clarification_runs_pass_id"

    def test_it_is_a_works_role(
        self,
        session: DbSession,
        project: Project,
        environment: Environment,
        project_session: Session,
    ) -> None:
        passed = _job(session, project, environment, project_session, seq=2)
        session.add(ClarificationRun(id=uuid.uuid4(), pass_id=passed))

        assert violated_constraint(session) == "clarification_runs_id_fkey"
