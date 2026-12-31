"""The brief a brain session's first Turn carries, per kind, the server's
trailer on a worker's, and the follow-up turn, against invented records
(design 3 §5.1 to §5.4; F46.1, F57.4, F79, F129.5, F5.5; DB assertion 251;
V03, V08, V12, V13, V21)."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    ClarificationRun,
    Document,
    Environment,
    Item,
    Project,
    SaveError,
    Turn,
    User,
)
from app.models.reference import ErrorKind, SessionState, TurnCause, WorkTrigger
from app.services.brief_service import (
    FOLLOW_UP_END,
    RESTARTED,
    BriefService,
    is_follow_up,
    is_restarted,
    switch_grants,
    topic_branch,
)
from app.services.container import ServiceContainer
from tests.services.brief.support import ENDED, LINK, WORKER_ENV, _task, _worker_run
from tests.support.environments import environment_rows
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import GRANTS_OFF, GRANTS_ON, granted, grants_file


def _fault(
    db: DbSession,
    path: str,
    line: int | None,
    message: str,
    kind: ErrorKind = ErrorKind.PARSE,
) -> None:
    db.add(
        SaveError(
            environment_id=STORE_ENVIRONMENT_ID,
            path=path,
            kind_code=kind,
            line=line,
            message=message,
        )
    )
    db.flush()


class TestFollowUp:
    def test_each_held_path_is_named_with_its_faults_as_the_check_prints_them(
        self, session: DbSession, briefs: BriefService, environment: Environment
    ) -> None:
        item = "soup-club/items/7-soup.md"
        handbook = "soup-club/handbook.md"
        _fault(session, item, 12, "block D1: recommend: Rack names no option")
        _fault(session, handbook, None, "front matter: not YAML")
        _fault(session, item, None, "the text has no title")
        _fault(session, item, 3, "a reverted save", ErrorKind.REVERTED)
        _fault(session, "soup-club/items/8-other.md", 1, "not held by this turn")

        follow_up = briefs.follow_up([handbook, item])

        assert follow_up == (
            f"Your save of `{handbook}` is held:"
            f" `{handbook}: front matter: not YAML`.\n"
            f"Your save of `{item}` is held:"
            f" `{item}:12: block D1: recommend: Rack names no option`,"
            f" `{item}: the text has no title`.\n"
            "Fix it and end your turn."
        )

    def test_it_is_known_by_its_last_line_on_a_turn_with_no_author(
        self, person: User, project_session: models.Session
    ) -> None:
        def turn(message: str, author: User | None = None) -> Turn:
            return Turn(
                session_id=project_session.id,
                seq=2,
                message=message,
                author_user_id=None if author is None else author.id,
                cause_code=TurnCause.FOLLOW_UP if author is None else TurnCause.PERSON,
            )

        assert is_follow_up(
            turn(f"Your save of `a.md` is held: `a.md: x`.\n{FOLLOW_UP_END}")
        )
        assert not is_follow_up(turn("continue"))
        assert not is_follow_up(turn(f"Quoting you: {FOLLOW_UP_END}", person))


RUN_BRIEF = (
    "/dev:plan-slice 012\n\nPlan the stock's slice.\n\nFrom Pilot:\n"
    "- Auto pilot is off, and these grants hold for this session:\n"
    f"{granted(GRANTS_OFF, 'pilot/soup-club/t3')}"
)


"""A worker's brief as its first Turn carries it, its stage's command first."""


SOUP = "5b0e7c2a-9d41-4f36-8a1e-3c7d6f2b9e10"


"""The worker's run's conversation."""


def _briefed(db: DbSession, run: models.Session, message: str) -> None:
    """The run's first Turn, `message`, on the run's conversation."""
    run.conversation_id = SOUP
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message=message,
            started_at=ENDED,
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()


def _registered(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> tuple[Document, Document, Document, Document]:
    """Four documents the run registered: one not read yet, one whose read
    failed, one published and open, and one closed with its answers written
    back."""
    documents = container.document_service()
    unread, failed, published, closed = (
        db.get_one(
            Document, documents.register(project, run, f"/work/Soup/{name}.md").item.id
        )
        for name in ("stock", "suppliers", "prices", "rota")
    )
    documents.fail_read(failed)
    documents.publish_read(published, "# Prices\n\nThey hold.\n", run.id)
    documents.publish_read(closed, "# Rota\n\nTwo cooks.\n", run.id)
    item = db.get_one(Item, closed.id)
    item.done_at = ENDED
    item.done_cause_code = "marked"
    documents.wrote_back(closed)
    return unread, failed, published, closed


class TestRestarted:
    """The server's turn that carries on a work item its environment's
    restart cut (§9.6; F71)."""

    def test_it_names_each_document_where_it_stands_then_gives_the_brief_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)
        unread, failed, published, closed = _registered(
            session, container, project, run
        )

        restarted = briefs.restarted(run)

        line, brief = restarted.split("\n\n", 1)
        assert line == (
            f"{RESTARTED} The documents you registered:"
            f" {unread.path} ({unread.id}) — registered, not read yet;"
            f" {failed.path} ({failed.id}) — open, its read failed;"
            f" {published.path} ({published.id}) — published, open;"
            f" {closed.path} ({closed.id}) — closed and written back in place."
            " Your brief again, whole:"
        )
        assert brief == RUN_BRIEF

    def test_a_run_that_registered_nothing_says_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)

        assert briefs.restarted(run) == (
            f"{RESTARTED} You registered no documents. Your brief again, whole:"
            f"\n\n{RUN_BRIEF}"
        )

    def test_a_continuation_gives_its_runs_brief_and_names_the_runs_documents(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        """A continuation's own first Turn is no brief: the one its run's
        first work item was sent is, and the documents of every work item on
        the conversation are named, in the order registered."""
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)
        documents = container.document_service()
        answered = session.get_one(
            Document, documents.register(project, run, "/work/Soup/stock.md").item.id
        )
        documents.publish_read(answered, "# Stock\n\nLow.\n", run.id)
        item = session.get_one(Item, answered.id)
        item.done_at = ENDED
        item.done_cause_code = "marked"
        container.record_service().work_done(run.id, ENDED)
        continuation = models.Session(
            project_id=project.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            token_hash="8" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(continuation)
        session.flush()
        container.record_service().place_work(
            project, continuation, "Fixing the stock", repo="example/Soup"
        )
        _briefed(
            session,
            continuation,
            f"Your documents were answered and written back in place: {answered.path}.",
        )
        unread = session.get_one(
            Document,
            documents.register(project, continuation, "/work/Soup/order.md").item.id,
        )

        line, brief = briefs.restarted(continuation).split("\n\n", 1)

        assert line == (
            f"{RESTARTED} The documents you registered:"
            f" {answered.path} ({answered.id}) — closed;"
            f" {unread.path} ({unread.id}) — registered, not read yet."
            " Your brief again, whole:"
        )
        assert brief == RUN_BRIEF

    def test_a_clarification_run_gives_its_own_questions_as_its_brief(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        project: Project,
    ) -> None:
        """A clarification run's first Turn is the questions its pass asked,
        the brief it was placed with (DB 254); its run's documents are named
        as any work item's."""
        run = _worker_run(session, container, project, None)
        _briefed(session, run, RUN_BRIEF)
        documents = container.document_service()
        asked = session.get_one(
            Document, documents.register(project, run, "/work/Soup/stock.md").item.id
        )
        documents.publish_read(asked, "# Stock\n\nLow.\n", run.id)
        container.record_service().work_done(run.id, ENDED)
        job = models.Session(
            project_id=project.id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        session.add_all([*environment_rows(STORE_ENVIRONMENT_ID, "Store-1"), job])
        session.flush()
        container.record_service().place_work(
            project,
            job,
            "Pre-ruling stock.md",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        clarifying = models.Session(
            project_id=project.id,
            environment_id=WORKER_ENV,
            kind_code="work",
            cwd="/work/Soup",
            controller_session="claude-8",
            token_hash="8" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(clarifying)
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify stock.md", repo="example/Soup"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=job.id))
        questions = "Pilot asks about stock.md:\n- Q1: Low by how much?"
        _briefed(session, clarifying, questions)

        assert briefs.restarted(clarifying) == (
            f"{RESTARTED} The documents you registered:"
            f" {asked.path} ({asked.id}) — published, open."
            f" Your brief again, whole:\n\n{questions}"
        )

    def test_it_is_known_by_its_first_words_on_a_turn_with_no_author(
        self, person: User, project_session: models.Session
    ) -> None:
        def turn(message: str, author: User | None = None) -> Turn:
            return Turn(
                session_id=project_session.id,
                seq=2,
                message=message,
                author_user_id=None if author is None else author.id,
                cause_code=TurnCause.CARRY_ON if author is None else TurnCause.PERSON,
            )

        assert is_restarted(turn(f"{RESTARTED} You registered no documents."))
        assert not is_restarted(turn("continue"))
        assert not is_restarted(turn(RUN_BRIEF))
        assert not is_restarted(turn(RESTARTED, person))


class TestWorkItem:
    def test_the_brief_is_followed_by_the_trailer_every_line_that_holds(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
    ) -> None:
        opened.autopilot = True
        container.document_service().bear_handbook(
            opened, "# Soup club\n\nThe stock is the club's own.\n"
        )

        assert briefs.work_item(
            opened,
            "Plan the stock.\n\n",
            _task(session, opened),
            GRANTS_ON,
            "pilot/soup-club/t3",
        ) == (
            "Plan the stock.\n\n"
            "From Pilot:\n"
            '- This work item serves plan task t3 "Plan slice 003": write `step: t3`'
            " into the front matter of every document you register.\n"
            "- Auto pilot is on, and these grants hold for this session:\n"
            "Yours without asking: reads, commits, a push to this work's topic"
            " branch,\n"
            "`pilot/soup-club/t3`, and a push that deploys.\n"
            "Never on your own say: emptying the pantry.\n"
            f"- {LINK}\n"
            "- The project's handbook:\n"
            "# Soup club\n\nThe stock is the club's own.\n"
        )

    def test_with_no_task_and_auto_pilot_off_the_switch_and_its_grants_stand_alone(
        self, briefs: BriefService, opened: Project
    ) -> None:
        assert briefs.work_item(
            opened, "Rename the badge.", None, GRANTS_OFF, "pilot/soup-club/the-badge"
        ) == (
            "Rename the badge.\n\n"
            "From Pilot:\n"
            "- Auto pilot is off, and these grants hold for this session:\n"
            "Yours without asking: reads, commits, a push to this work's topic"
            " branch,\n"
            "`pilot/soup-club/the-badge`.\n"
            "Asked first: a push that deploys. Never on your own say: emptying the"
            " pantry.\n"
            f"- {LINK}"
        )

    def test_the_branch_is_written_wherever_the_text_names_it(
        self, briefs: BriefService, opened: Project
    ) -> None:
        text = "Push to `pilot/<project>/<task>`.\nName pilot/<project>/<task> last."

        assert briefs.work_item(
            opened, "Rename the badge.", None, text, "pilot/soup-club/t3"
        ).endswith(
            f"\nPush to `pilot/soup-club/t3`.\nName pilot/soup-club/t3 last.\n- {LINK}"
        )

    @pytest.mark.parametrize("handbook", ["", "\n  \n"])
    def test_a_blank_handbook_is_left_out(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        handbook: str,
    ) -> None:
        container.document_service().bear_handbook(opened, handbook)

        assert briefs.work_item(
            opened, "Rename the badge.", None, GRANTS_OFF, "pilot/soup-club/t3"
        ).endswith(f"{granted(GRANTS_OFF, 'pilot/soup-club/t3')}\n- {LINK}")


class TestSwitchGrants:
    def test_each_positions_block_is_read_from_the_workers_section(self) -> None:
        assert switch_grants(grants_file()) == {True: GRANTS_ON, False: GRANTS_OFF}

    def test_a_file_without_the_section_has_none(self) -> None:
        assert switch_grants("# The grants\n\n## The table\n\n- reads\n") is None
        assert switch_grants("") is None

    def test_a_block_outside_the_section_is_not_the_workers(self) -> None:
        before = "## The table\n\nAuto pilot on:\n\n```text\nThe table's own.\n```\n\n"
        after = "\n## After it\n\nAuto pilot off:\n\n```text\nA later one.\n```\n"
        section = "## In a worker's brief\n\nNothing yet.\n"

        assert switch_grants(f"{before}{section}{after}") == {}

    def test_a_longer_heading_is_not_the_section(self) -> None:
        assert (
            switch_grants(
                "## In a worker's brief, once\n\nAuto pilot on:\n\n```text\nOn.\n```\n"
            )
            is None
        )

    @pytest.mark.parametrize(
        ("on", "off", "held"),
        [
            (GRANTS_ON, None, {True: GRANTS_ON}),
            (None, GRANTS_OFF, {False: GRANTS_OFF}),
            (None, None, {}),
        ],
    )
    def test_a_position_with_no_block_is_left_out(
        self, on: str | None, off: str | None, held: dict[bool, str]
    ) -> None:
        assert switch_grants(grants_file(on, off)) == held

    def test_an_empty_block_is_no_block_and_takes_nothing_of_the_next(self) -> None:
        source = (
            "## In a worker's brief\n\n"
            "Auto pilot on:\n\n```text\n```\n\n"
            "Auto pilot off:\n\n```text\nOff.\n```\n"
        )

        assert switch_grants(source) == {False: "Off."}

    def test_a_label_with_no_block_right_under_it_has_none(self) -> None:
        source = (
            "## In a worker's brief\n\n"
            "Auto pilot on:\n\nAs the table has it.\n\n```text\nOn.\n```\n"
        )

        assert switch_grants(source) == {}

    def test_the_section_runs_to_the_files_end_and_a_block_keeps_its_lines(
        self,
    ) -> None:
        source = (
            "## In a worker's brief\n"
            "Auto pilot on:\n```\nOne.\n\n  Two.\n```\n"
            "### A part of it\n\n"
            "Auto pilot off:\n\n\n```text\nOff.\n```"
        )

        assert switch_grants(source) == {True: "One.\n\n  Two.", False: "Off."}

    def test_the_first_block_of_a_position_is_the_one(self) -> None:
        source = (
            "## In a worker's brief\n\n"
            "Auto pilot on:\n\n```text\nFirst.\n```\n\n"
            "Auto pilot on:\n\n```text\nSecond.\n```\n"
        )

        assert switch_grants(source) == {True: "First."}


class TestTopicBranch:
    def test_a_work_item_that_serves_a_task_is_named_by_the_tasks_id(
        self, session: DbSession, opened: Project
    ) -> None:
        assert (
            topic_branch(opened, _task(session, opened), "Planning the stock")
            == "pilot/soup-club/t3"
        )

    @pytest.mark.parametrize(
        ("title", "name"),
        [
            ("Renaming the badge", "renaming-the-badge"),
            (
                "  Fix: the CI_token's 2nd rotation (v4)!  ",
                "fix-the-ci-token-s-2nd-rotation-v4",
            ),
            ("Crème brûlée", "crème-brûlée"),
        ],
    )
    def test_one_that_serves_none_is_named_by_its_title_in_kebab_case(
        self, opened: Project, title: str, name: str
    ) -> None:
        assert topic_branch(opened, None, title) == f"pilot/soup-club/{name}"

    @pytest.mark.parametrize("title", ["?!", "— _ —"])
    def test_a_title_with_no_letter_or_digit_names_no_branch(
        self, opened: Project, title: str
    ) -> None:
        assert topic_branch(opened, None, title) is None

    def test_a_task_names_the_branch_whatever_the_title(
        self, session: DbSession, opened: Project
    ) -> None:
        assert (
            topic_branch(opened, _task(session, opened), "?!") == "pilot/soup-club/t3"
        )
