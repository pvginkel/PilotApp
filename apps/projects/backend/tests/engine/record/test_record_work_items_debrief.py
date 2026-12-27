"""The debrief's notice a work item's done places (DB decision 82)."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Environment, Item, Project, User, Work
from app.models.reference import ProjectState, SessionState, WorkTrigger
from app.services.container import ServiceContainer
from tests.engine.record.support import (
    DECISION,
    _agent,
    _done,
    _notices,
    _pass_ends,
    _registered,
    _task,
    _work_session,
)
from tests.support.debriefs import pass_after
from tests.support.statements import sent


def _debriefed_run(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    title: str,
    *,
    subject: str | None = None,
    completes: bool | None = True,
    task: str | None = None,
) -> models.Session:
    """A worker's run placed as `title` on `task`, its debrief given with
    `subject` and whether it `completes` it; `completes` None for a debrief
    given before the two were taken (DB 609)."""
    run = _work_session(session, project, environment)
    container.record_service().place_work(project, run, title, task)
    work = session.get_one(Work, run.id)
    work.debrief = f"How {title.lower()} went."
    work.debrief_subject = subject
    work.debrief_completes = completes
    session.flush()
    return run


class TestRecordServiceDebriefNotice:
    """The debrief's notice the end of the pass after a work item's turn
    places, and its close for good (DB 609 to 611)."""

    AT = datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC)
    SUBJECT = "Slice 4 · The tent list"

    def test_the_passs_end_places_a_completing_debriefs_notice_its_runs_done_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 609, 611: once the pass after its turn has ended, after the
        Items that turn registered and the pass's own; titled by its work
        item, it naming no subject."""
        _task(session, project, "build")
        run = _debriefed_run(
            session, container, project, environment, "Renaming", task="build"
        )
        registered, _ = _registered(session, container, project, run, DECISION)

        container.record_service().work_done(run.id, self.AT)

        assert _notices(session, project) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

        job = _pass_ends(session, container, project, run, self.AT)

        ((notice, carried),) = _notices(session, project)
        assert carried == {run.id}
        assert (job.seq, notice.seq) == (registered.seq + 1, registered.seq + 2)
        assert (notice.title, notice.plan_task_id, notice.urgent) == (
            "Debrief · Renaming",
            "build",
            False,
        )
        assert (notice.for_user_id, notice.created_by_session_id) == (None, None)
        assert notice.created_by_user_id == _agent(session).id
        assert _done(notice) == (None, None, None)
        assert session.get(Document, notice.id) is None
        work = session.get_one(Work, run.id)
        assert (work.debrief_notice_id, work.debrief_notice_kind_code) == (
            notice.id,
            "debrief_notice",
        )

    def test_it_carries_every_earlier_debrief_of_its_subject_that_no_notice_carries(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 609, 610: a slice planned twice carries both plannings; a
        subject's debrief carried once is carried by no later notice; another
        subject's, an open one's and one that completes, its pass ended in a
        finished project, stay as they are."""
        records = container.record_service()

        def done(title: str, **debrief: object) -> models.Session:
            run = _debriefed_run(
                session, container, project, environment, title, **debrief
            )
            records.work_done(run.id, self.AT)
            _pass_ends(session, container, project, run, self.AT)
            return run

        first = done("Planning", subject=self.SUBJECT, completes=False)
        second = done("Planning again", subject=self.SUBJECT, completes=False)
        other = done("Planning the stove", subject="Slice 5", completes=False)
        open_one = _debriefed_run(
            session,
            container,
            project,
            environment,
            "Planning, still",
            subject=self.SUBJECT,
            completes=False,
        )
        project.slug, project.state_code = "camp", ProjectState.FINISHED
        unplaced = done("Running, finished", subject=self.SUBJECT)
        project.state_code = ProjectState.OPEN
        assert _notices(session, project) == []

        run = done("Running", subject=self.SUBJECT)

        ((notice, carried),) = _notices(session, project)
        assert notice.title == f"Debrief · {self.SUBJECT}"
        assert carried == {first.id, second.id, run.id}
        replanned = done("Planning once more", subject=self.SUBJECT, completes=False)
        rerun = done("Running again", subject=self.SUBJECT)
        assert [carried for _, carried in _notices(session, project)] == [
            {first.id, second.id, run.id},
            {replanned.id, rerun.id},
        ]
        for left in (other, open_one, unplaced):
            assert session.get_one(Work, left.id).debrief_notice_id is None

    def test_it_carries_no_debrief_of_another_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 610: every Work a notice carries is of its own project; another
        project's planning of the same subject stays for its own run's."""
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        records = container.record_service()
        elsewhere = _debriefed_run(
            session,
            container,
            other,
            environment,
            "Planning",
            subject=self.SUBJECT,
            completes=False,
        )
        records.work_done(elsewhere.id, self.AT)
        _pass_ends(session, container, other, elsewhere, self.AT)
        run = _debriefed_run(
            session, container, project, environment, "Running", subject=self.SUBJECT
        )
        records.work_done(run.id, self.AT)

        _pass_ends(session, container, project, run, self.AT)

        ((_, carried),) = _notices(session, project)
        assert carried == {run.id}
        assert _notices(session, other) == []
        assert session.get_one(Work, elsewhere.id).debrief_notice_id is None

    @pytest.mark.parametrize(
        "debrief",
        [
            {"subject": "Slice 4", "completes": False},
            {"completes": None},
            None,
        ],
        ids=["it does not complete", "given before its completion", "none"],
    )
    def test_a_debrief_that_does_not_complete_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        debrief: dict[str, object] | None,
    ) -> None:
        if debrief is None:
            run = _work_session(session, project, environment)
            container.record_service().place_work(project, run, "Renaming")
        else:
            run = _debriefed_run(
                session, container, project, environment, "Renaming", **debrief
            )
        container.record_service().work_done(run.id, self.AT)

        _pass_ends(session, container, project, run, self.AT)

        assert _notices(session, project) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

    @pytest.mark.parametrize("closed", ["finished", "archived"])
    def test_a_project_finished_or_archived_before_its_pass_ended_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        closed: str,
    ) -> None:
        """DB 609, 613: a Finish leaves nothing open, and an archived
        project's timeline takes nothing new, the run done before either."""
        run = _debriefed_run(session, container, project, environment, "Renaming")
        container.record_service().work_done(run.id, self.AT)
        if closed == "finished":
            project.slug, project.state_code = "camp", ProjectState.FINISHED
        else:
            project.archived = True
        session.flush()

        _pass_ends(session, container, project, run, self.AT)

        assert _notices(session, project) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

    @pytest.mark.parametrize(
        "trigger", [WorkTrigger.ITEM_DONE, WorkTrigger.WAIT_FIRED, WorkTrigger.SETUP]
    )
    def test_the_end_of_a_job_that_is_no_pass_places_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        trigger: WorkTrigger,
    ) -> None:
        """A job names its trigger Item whatever its trigger: only the job
        after a worker's turn ends as that run's pass."""
        run = _debriefed_run(session, container, project, environment, "Renaming")
        records = container.record_service()
        records.work_done(run.id, self.AT)
        job = pass_after(session, container, project, run)
        work = session.get_one(Work, job.id)
        work.trigger_code = trigger
        if trigger is WorkTrigger.SETUP:
            work.trigger_item_id = None
        session.flush()
        records.work_done(job.id, self.AT)

        records.debrief_notice_after_pass(project, work)

        assert _notices(session, project) == []

    @pytest.mark.parametrize("first", ["a failed pass", "the run's done"])
    def test_a_work_its_notice_carries_already_is_skipped(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
        first: str,
    ) -> None:
        """DB 607: once per Work. A person's Retry of the pass whose failure
        placed it ends as a job after the same run, and a pass in flight when
        this rule landed follows a run whose done had placed it: neither
        places a second, and neither moves the timeline."""
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
            records = container.record_service()
            records.work_done(run.id, self.AT)
            if first == "a failed pass":
                _pass_ends(session, container, project, run, self.AT)
            else:
                records.place_debrief_notice(project, session.get_one(Item, run.id))
            job = pass_after(session, container, project, run)
            ((notice, _),) = _notices(session, project)
            placed = notice.id
        engine_events.clear()

        with scoped_session(container):
            container.record_service().debrief_notice_after_pass(
                project, session.get_one(Work, job.id)
            )

        assert [each.id for each, _ in _notices(session, project)] == [placed]
        assert engine_events == []

    @pytest.mark.parametrize("by", ["person", "Pilot"])
    def test_the_close_for_good_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
        by: str,
    ) -> None:
        """DB 609: a person's Close and Pilot's `stop_work` alike, at the
        close, which no pass follows."""
        planning = _debriefed_run(
            session,
            container,
            project,
            environment,
            "Planning",
            subject=self.SUBJECT,
            completes=False,
        )
        records = container.record_service()
        records.work_done(planning.id, self.AT)
        run = _debriefed_run(
            session, container, project, environment, "Running", subject=self.SUBJECT
        )
        run.state_code = SessionState.STOPPED

        records.close_work(
            project,
            run.id,
            person if by == "person" else _agent(session),
            "close Running",
            note=None if by == "person" else "Replaced",
        )

        ((notice, carried),) = _notices(session, project)
        assert notice.seq == session.get_one(Item, run.id).seq + 1
        assert carried == {planning.id, run.id}

    def test_its_placement_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
            records = container.record_service()
            records.work_done(run.id, self.AT)
            job = pass_after(session, container, project, run)
            records.work_done(job.id, self.AT)
        engine_events.clear()

        with scoped_session(container):
            container.record_service().debrief_notice_after_pass(
                project, session.get_one(Work, job.id)
            )

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json",
                container.view_service().timeline(project).hash,
            ),
            ProjectChanged(project.id),
        ]
        timeline = json.loads(container.view_service().timeline(project).text)
        assert [(item["kind"], item["title"]) for item in timeline["items"]] == [
            ("work", "Renaming"),
            ("work", "Pre-ruling"),
            ("debrief_notice", "Debrief · Renaming"),
        ]


class TestRecordServiceWriteNotable:
    """Pilot's lines on a Work's debrief (DB 636), and the notice's row that
    moves with them (DB 611)."""

    AT = datetime(2026, 11, 19, 9, 30, 0, tzinfo=UTC)
    LINES = "Its first stop: the suite lock was held for forty minutes."

    def test_the_first_lines_are_written_and_later_ones_replace_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed_run(session, container, project, environment, "Renaming")
        records = container.record_service()

        assert records.write_notable(run.id, self.LINES) is False
        assert session.get_one(Work, run.id).debrief_notable == self.LINES

        assert records.write_notable(run.id, "Nothing else.") is True
        assert session.get_one(Work, run.id).debrief_notable == "Nothing else."

    def test_they_touch_nothing_else_of_the_debrief(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _debriefed_run(
            session, container, project, environment, "Renaming", subject="Slice 4"
        )
        other = _debriefed_run(session, container, project, environment, "Planning")
        session.get_one(Work, run.id).debrief_figures = "Phases: 3."
        session.flush()

        container.record_service().write_notable(run.id, self.LINES)

        session.expire_all()
        work = session.get_one(Work, run.id)
        assert (work.debrief, work.debrief_subject, work.debrief_completes) == (
            "How renaming went.",
            "Slice 4",
            True,
        )
        assert (work.debrief_figures, work.debrief_notice_id) == ("Phases: 3.", None)
        assert session.get_one(Work, other.id).debrief_notable is None

    def test_no_work_of_the_id_is_not_found(
        self, container: ServiceContainer, project: Project
    ) -> None:
        missing = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as refused:
            container.record_service().write_notable(missing, self.LINES)

        assert refused.value.message == f"Work item {missing} was not found"

    def test_a_work_that_gave_no_debrief_is_refused_and_keeps_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _work_session(session, project, environment)
        container.record_service().place_work(project, run, "Renaming")

        with pytest.raises(InvalidOperationException) as refused:
            container.record_service().write_notable(run.id, self.LINES)

        assert refused.value.message == (
            f"Cannot write Pilot's lines on the debrief of work item {run.id}"
            " because it gave no debrief"
        )
        assert session.get_one(Work, run.id).debrief_notable is None

    def test_the_projects_row_is_held_before_the_work_is_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """The placement of the Work's notice takes the same row for the
        notice's `seq`, so a write that waited on it reads the notice it
        placed."""
        run = _debriefed_run(session, container, project, environment, "Renaming")

        with sent(session) as each:
            container.record_service().write_notable(run.id, self.LINES)

        held = next(
            index
            for index, text in enumerate(each.texts)
            if "FROM projects" in text and text.rstrip().endswith("FOR UPDATE")
        )
        written = next(
            index
            for index, text in enumerate(each.texts)
            if text.startswith("UPDATE work SET debrief_notable")
        )
        assert held < written
        assert all("debrief_notable" not in text for text in each.texts[:held]), (
            "the Work's lines are read under the project's row"
        )

    def test_lines_on_a_work_no_notice_carries_move_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 611: the tree holds the lines in their notice's row alone."""
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
        engine_events.clear()
        before = container.view_service().timeline(project).hash

        with scoped_session(container):
            container.record_service().write_notable(run.id, self.LINES)

        assert engine_events == []
        assert container.view_service().timeline(project).hash == before

    def test_lines_on_a_work_its_notice_carries_move_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """F26.12: a Retry after a failed pass writes them once the notice
        stands; its row in `timeline.json` and its box show them."""
        with scoped_session(container):
            run = _debriefed_run(session, container, project, environment, "Renaming")
            container.record_service().work_done(run.id, self.AT)
            _pass_ends(session, container, project, run, self.AT)
        engine_events.clear()
        before = container.view_service().timeline(project).hash

        with scoped_session(container):
            container.record_service().write_notable(run.id, self.LINES)

        timeline = container.view_service().timeline(project)
        assert timeline.hash != before
        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/timeline.json", timeline.hash),
            ProjectChanged(project.id),
        ]
        assert json.loads(timeline.text)["items"][-1]["notable"] == [self.LINES]
