"""A run's tree from its start to its done: whatever becomes of the run on the way, no
other start gets its environment for as long as it may go on there, since that one would
reset it (R11; DB 240). Each thing that holds an environment takes the place of another in
one commit and in one list."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.lease_rows import take_list
from app.agents.lease_rules import is_free
from app.agents.models import Environment
from app.models import Document, Project, User
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.lease_sender import HOLDER
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import REPO, _env, _read, _Recording, _run
from tests.services.session_start.support import _usage as _usage_read
from tests.services.session_start.support_runs import (
    REFINEMENT,
    REFINEMENT_TEXT,
    SURVEY,
    SURVEY_TEXT,
    _clarifying,
    _continuation,
    _ended_run,
    _failed_before_its_first_line,
    _halted_end,
    _named,
    _nudge,
    _pass,
    _read_at_its_end,
    _released,
    _running,
    _stopped_item,
    _turn_ends,
    _walled_end,
)
from tests.support.leases import RESERVED, leased_as

pytestmark = pytest.mark.usefixtures("store")


class _Run:
    """What a way takes: the starts on the fake, and a project with its person."""

    def __init__(
        self,
        starts: SessionStartService,
        fake: _Recording,
        db: DbSession,
        project: Project,
        person: User,
    ) -> None:
        self.starts = starts
        self.container: ServiceContainer = starts._container
        self.fake = fake
        self.db = db
        self.project = project
        self.person = person
        self.given: list[str] = []
        """The environments that another start could have had, at any moment."""
        self.asked = 0

    def commits(self) -> None:
        """What was written so far is saved, as at a request's end."""
        self.db.commit()
        clear_after_commit_callbacks()

    def goes_on(self, run: models.Session) -> models.Session:
        """The Session's start, run to its send."""
        self.commits()
        _run(self.starts, _read(self.db, run.id))
        clear_after_commit_callbacks()
        run = _read(self.db, run.id)
        assert run.state_code == SessionState.RUNNING
        return run

    @contextmanager
    def watched(self) -> Iterator[None]:
        """Another start asks behind each commit: by the last list that Agents has,
        and again behind the list of that commit, which another process sends."""
        connection = self.db.connection()

        def behind_a_commit(committed: DbSession) -> None:
            if committed.in_nested_transaction():
                return
            with DbSession(
                connection, join_transaction_mode="create_savepoint"
            ) as other:
                self._asks(other)
                listed = self.container.lease_registrations().step(other)
                arm = self.container.environment_service().arm
                take_list(other, HOLDER, listed.number, listed.leases, arm)
                self._asks(other)
                other.commit()

        event.listen(self.db, "after_commit", behind_a_commit)
        try:
            yield
            self.commits()
        finally:
            event.remove(self.db, "after_commit", behind_a_commit)

    def _asks(self, db: DbSession) -> None:
        self.asked += 1
        self.given += db.scalars(
            select(Environment.id).where(Environment.repo == REPO, *is_free())
        )


@pytest.fixture
def run(
    continues: SessionStartService,
    fake: _Recording,
    session: DbSession,
    project: Project,
    person: User,
) -> _Run:
    return _Run(continues, fake, session, project, person)


def _stopped_and_resumed(run: _Run) -> None:
    stopped = _stopped_item(run.starts, run.fake, run.db, run.project, run.person)
    run.goes_on(run.starts.resume(run.db, stopped.id))


def _failed_and_resumed(run: _Run) -> None:
    """With no conversation yet, in a tree made anew."""
    failed = _failed_before_its_first_line(run.starts, run.fake, run.db, run.project)
    run.goes_on(run.starts.resume(run.db, failed.id))
    assert run.fake.environment(_env(run.db, failed.id)).resets == 1


def _halted_and_nudged(run: _Run) -> None:
    halted = _halted_end(run.starts, run.fake, run.db, run.project)
    run.commits()
    _usage_read(run.db, week=0.1, five_hour=0.1)
    _nudge(run.starts)
    run.goes_on(halted)


def _ended_at_the_wall(run: _Run) -> None:
    _walled_end(run.starts, run.fake, run.db, run.project, week=0.95)


def _stopped_under_its_turn(run: _Run) -> None:
    """Somebody stopped its environment."""
    running = _running(run.starts, run.db, run.project)
    run.fake.set_status(_env(run.db, running.id), "stopped")
    run.starts._relays.relay(running.id, LoopHandle(f"relay:{running.id}"))
    assert _read(run.db, running.id).state_code == SessionState.STOPPED


def _ended_with_a_document_open(run: _Run) -> None:
    running = _running(run.starts, run.db, run.project)
    _named(run.fake, running)
    env_id = _env(run.db, running.id)
    run.fake.put_file(env_id, SURVEY, SURVEY_TEXT.encode())
    run.container.document_service().register(run.project, running, SURVEY)
    _turn_ends(run.starts, run.fake, running, "success", "Read the survey.")
    assert _read(run.db, running.id).state_code == SessionState.IDLE


EVERY_WAY = pytest.mark.parametrize(
    "way",
    [
        _stopped_and_resumed,
        _failed_and_resumed,
        _halted_and_nudged,
        _ended_at_the_wall,
        _stopped_under_its_turn,
        _ended_with_a_document_open,
    ],
    ids=lambda way: way.__name__.strip("_").replace("_", "-"),
)


class TestFromItsStart:
    @EVERY_WAY
    def test_no_other_start_ever_gets_its_environment(
        self, run: _Run, way: Callable[[_Run], None]
    ) -> None:
        with run.watched():
            way(run)

        assert run.given == []
        assert run.asked > 10

    def test_once_it_is_done_another_gets_it(self, run: _Run) -> None:
        with run.watched():
            running = _running(run.starts, run.db, run.project)
            assert run.given == []
            _turn_ends(run.starts, run.fake, running, "success", "Done.")

        assert set(run.given) == {_env(run.db, running.id)}

    def test_the_next_start_gets_what_its_turns_end_has_just_freed(
        self, run: _Run
    ) -> None:
        """Its own list is the first behind the turn's end, and it creates none."""
        ended = _running(run.starts, run.db, run.project)
        _turn_ends(run.starts, run.fake, ended, "success", "Done.")
        env_id = _env(run.db, ended.id)
        # As the fleet's stream has reported it by then.
        row = run.db.get_one(Environment, env_id)
        row.last_state = "running"
        run.commits()

        following = _running(run.starts, run.db, run.project)

        assert following.environment_id == env_id
        assert run.fake.created == [env_id]


class TestWithDocumentsOpen:
    """A run that has ended with two of them open."""

    @pytest.fixture
    def ended(self, run: _Run) -> tuple[models.Session, list[models.Item]]:
        ended = _ended_run(run.db, run.container, run.fake, run.project)
        documents = [
            _read_at_its_end(
                run.db, run.container, run.fake, run.project, ended, path, words
            )
            for path, words in ((REFINEMENT, REFINEMENT_TEXT), (SURVEY, SURVEY_TEXT))
        ]
        listed = run.container.lease_sender().send()
        assert list(listed.leases.values()) == [ended.environment_id]
        clear_after_commit_callbacks()
        return ended, documents

    def test_the_last_ones_close_hands_it_to_the_runs_continuation(
        self, run: _Run, ended: tuple[models.Session, list[models.Item]]
    ) -> None:
        its_run, (refinement, survey) = ended
        records = run.container.record_service()
        with run.watched():
            document = run.db.get_one(Document, refinement.id)
            records.answer(document, "D1", run.person, "The lake")
            run.commits()
            assert leased_as(run.db, _env(run.db, its_run.id)) == [RESERVED]
            records.reviewed(survey, run.person)
            run.commits()
            continuation = run.goes_on(_continuation(run.db, its_run))

        assert run.given == []
        assert continuation.environment_id == its_run.environment_id

    def test_a_clarification_run_holds_it_beside_them_and_behind_them(
        self, run: _Run, ended: tuple[models.Session, list[models.Item]]
    ) -> None:
        its_run, (refinement, survey) = ended
        records = run.container.record_service()
        with run.watched():
            asking = _pass(
                run.db,
                run.container,
                run.project,
                its_run,
                (refinement, "D1", "Which?"),
            )
            run.container.clarification_service().pass_ended(asking)
            clarifying = run.goes_on(_clarifying(run.db, asking))
            document = run.db.get_one(Document, refinement.id)
            records.answer(document, "D1", run.person, "The lake")
            records.reviewed(survey, run.person)
            run.commits()
            # The continuation waits for the turn of the one that is asked.
            assert _released(run.db, survey).state_code == SessionState.HELD
            _turn_ends(run.starts, run.fake, clarifying, "success", "## D1\n\nThe lake")

        assert run.given == []
        assert clarifying.environment_id == its_run.environment_id
