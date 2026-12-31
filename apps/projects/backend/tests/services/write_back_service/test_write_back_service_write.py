"""The write-back (TD §4.4, FM §5; F65.1, F89; V10; slice 030 V01 to V03, V10, V17): a closed registered document's text, the answers in it, written to its file through the fake controller once the close commits, or the write refused and said why. The write's run is called on the test's session as its loop calls it."""

import time
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.controller_shapes import EnvironmentStatus
from app.models import Document, Environment, Project, User
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerUnreachable
from app.services.write_back_service import WriteBackService
from tests.services.write_back_service.support import (
    DECISION,
    ENV,
    OTHER,
    OWN,
    PATH,
    REVIEW,
    WAIT,
    _answer,
    _document,
    _kept_open,
    _refused,
    _registered,
    _servers,
    _service,
    _Stopped,
    _write_back,
    _write_of,
    _writes,
    _WriteWatched,
)
from tests.support.agents import no_answer, unanswered
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import Supervise

PLAN = """# The camp plan

```decision id=D1
options:
  - The lake
  - The hill
recommend: The lake
```

```question id=Q1
default: Friday
```
"""


def _record_has(db: DbSession, status: EnvironmentStatus) -> None:
    """Pilot's record has the environment at `status`, as the fleet stream
    reports it."""
    db.get_one(Environment, ENV).last_state = status
    db.flush()


class TestWriteBackServiceWriteBack:
    def test_done_writes_the_text_with_its_answers_back_to_its_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run, PLAN)
        container.record_service().done(item, person)
        before = datetime.now(UTC)

        _write_back(write_backs, run.id)

        document = _document(session, item)
        assert document.published_text is not None
        assert "answer: The lake" in document.published_text
        assert "answer: Friday" in document.published_text
        assert "via: recommended" in document.published_text
        assert fake_controller.file_text(ENV, PATH) == document.published_text
        assert _writes(fake_controller) == [_write_of(PATH)]
        assert document.written_back_at is not None
        assert before <= document.written_back_at <= datetime.now(UTC)
        assert _servers(session, run.id) == []

    def test_the_answer_that_closes_a_one_ask_item_writes_it_back(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")

        _write_back(write_backs, run.id)

        text = fake_controller.file_text(ENV, PATH)
        assert text == _document(session, item).published_text
        assert text is not None and "answer: The hill\nby: ada" in text
        assert _document(session, item).written_back_at is not None

    def test_reviewed_writes_a_review_back_as_it_reads(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run, REVIEW)
        container.record_service().reviewed(item, person)

        _write_back(write_backs, run.id)

        assert fake_controller.file_text(ENV, PATH) == REVIEW
        assert _document(session, item).written_back_at is not None

    def test_a_stopped_environments_file_is_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        # F89: the controller writes the environment's share, never its pod.
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake_controller.set_status(ENV, "stopped")

        _write_back(write_backs, run.id)

        assert fake_controller.file_text(ENV, PATH) == (
            _document(session, item).published_text
        )

    def test_the_documents_are_written_in_the_order_registered(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        first = _registered(session, container, project, run)
        second = _registered(session, container, project, run, REVIEW, OTHER)
        container.record_service().reviewed(second, person)
        _answer(session, container, first, person, "The hill")

        _write_back(write_backs, run.id)

        assert _writes(fake_controller) == [_write_of(PATH), _write_of(OTHER)]
        assert fake_controller.file_text(ENV, OTHER) == REVIEW

    @pytest.mark.parametrize(
        "state", ["open", "finished", "its-read-failed"], ids=lambda state: state
    )
    def test_a_document_that_owes_no_write_back_is_not_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
        state: str,
    ) -> None:
        records = container.record_service()
        if state == "its-read-failed":
            # Its file was moved before the read: it has no text to write.
            documents = container.document_service()
            item = documents.register(project, run, PATH).item
            documents.fail_read(session.get_one(Document, item.id))
            records.reviewed(item, person)
        else:
            item = _registered(session, container, project, run)
        if state == "finished":
            records.close_unanswered(project, person, datetime.now(UTC))

        _write_back(write_backs, run.id)

        assert _writes(fake_controller) == []
        assert fake_controller.file_text(ENV, PATH) == DECISION
        assert _document(session, item).written_back_at is None

    def test_a_document_written_back_is_not_written_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        _write_back(write_backs, run.id)
        written_at = _document(session, item).written_back_at
        fake_controller.calls.clear()

        _write_back(write_backs, run.id)

        assert _writes(fake_controller) == []
        assert _document(session, item).written_back_at == written_at

    def test_after_an_undo_its_next_close_writes_it_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run)
        _kept_open(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        _write_back(write_backs, run.id)
        container.record_service().undo(item)
        _answer(session, container, item, person, "The lake")

        _write_back(write_backs, run.id)

        text = fake_controller.file_text(ENV, PATH)
        assert text is not None and "answer: The lake" in text
        assert _writes(fake_controller) == [_write_of(PATH), _write_of(PATH)]
        assert _document(session, item).written_back_at is not None


class TestWriteBackServiceRefused:
    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            pytest.param(
                lambda fake: fake.remove_environment(ENV),
                "the controller answered 404 not-found",
                id="its-environment-gone",
            ),
            pytest.param(
                lambda fake: (
                    fake.remove_file(ENV, PATH),
                    fake.put_file(ENV, f"{PATH}/notes.md", b"Notes.\n"),
                ),
                "the controller answered 409 not-a-file",
                id="a-folder-now",
            ),
            pytest.param(
                lambda fake: (
                    fake.remove_file(ENV, PATH),
                    fake.put_file(ENV, "/work/Example/docs", b"Notes.\n"),
                ),
                "the controller answered 409 not-a-directory",
                id="under-a-file-now",
            ),
        ],
    )
    def test_a_write_the_controller_refuses_is_not_made_again_and_said_why(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
        change: Callable[[ServedFakeController], object],
        reason: str,
    ) -> None:
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        change(fake_controller)

        _write_back(write_backs, run.id)

        document = _document(session, item)
        assert document.written_back_at is None
        assert document.write_back_refused_at is not None
        [(turn, payload)] = _servers(session, run.id)
        assert turn is None
        assert isinstance(payload, dict)
        assert payload["reason"].startswith(reason)
        assert payload == _refused(item, PATH, payload["reason"])
        fake_controller.calls.clear()
        _write_back(write_backs, run.id)
        assert _writes(fake_controller) == []
        assert len(_servers(session, run.id)) == 1

    def test_a_path_outside_work_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        # Registered through the engine: the tool refuses such a path.
        item = _registered(session, container, project, run, path="/etc/notes.md")
        _answer(session, container, item, person, "The hill")

        _write_back(write_backs, run.id)

        assert _servers(session, run.id) == [
            (
                None,
                _refused(
                    item,
                    "/etc/notes.md",
                    "the controller answered 403 path-outside-work: the path is"
                    " outside the environment's /work; '/etc/notes.md' leaves"
                    " /work; only absolute paths under /work are reachable",
                ),
            )
        ]

    def test_after_an_undo_its_next_close_writes_it_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run)
        _kept_open(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake_controller.remove_file(ENV, PATH)
        fake_controller.put_file(ENV, f"{PATH}/notes.md", b"Notes.\n")
        _write_back(write_backs, run.id)
        fake_controller.remove_file(ENV, f"{PATH}/notes.md")
        container.record_service().undo(item)
        _answer(session, container, item, person, "The lake")

        _write_back(write_backs, run.id)

        text = fake_controller.file_text(ENV, PATH)
        assert text is not None and "answer: The lake" in text
        document = _document(session, item)
        assert document.written_back_at is not None
        assert document.write_back_refused_at is None


class TestWriteBackServiceRetried:
    def test_a_write_the_controller_does_not_answer_raises_and_takes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            _write_back(write_backs, run.id)

        assert controller_outage.holds
        document = _document(session, item)
        assert (document.written_back_at, document.write_back_refused_at) == (
            None,
            None,
        )
        assert _servers(session, run.id) == []

    @no_answer
    def test_a_write_that_agents_does_not_answer_raises_and_is_made_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        write_backs: WriteBackService,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
        project: Project,
        person: User,
        run: models.Session,
        arrived: bool,
    ) -> None:
        item = _registered(session, container, project, run)
        before = fake_controller.file_text(ENV, PATH)
        _answer(session, container, item, person, "The hill")

        with (
            unanswered(container, "write_file", arrived=arrived) as asked,
            pytest.raises(ControllerUnreachable),
        ):
            _write_back(write_backs, run.id)

        assert [call[:2] for call in asked] == [(ENV, PATH)]
        assert controller_outage.holds
        written = fake_controller.file_text(ENV, PATH)
        assert (written != before) is arrived
        document = _document(session, item)
        assert (document.written_back_at, document.write_back_refused_at) == (
            None,
            None,
        )
        assert _servers(session, run.id) == []
        # The loop's run after the one that raised.
        _write_back(write_backs, run.id)
        text = fake_controller.file_text(ENV, PATH)
        assert text is not None and "answer: The hill" in text
        assert _document(session, item).written_back_at is not None

    def test_a_write_the_controller_does_not_answer_counts_toward_no_wait(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        person: User,
        watched: tuple["_WriteWatched", models.Session],
    ) -> None:
        fake, run = watched
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake.refusal = OWN
        write_backs = _service(container, supervise)[0]
        with pytest.raises(ControllerUnreachable):
            _write_back(write_backs, run.id, lambda waits: fake.outage())
        time.sleep(WAIT + 0.05)
        fake.outage(on=False)
        handles: list[int] = []

        def first_round_only(waits: int) -> None:
            handles.append(waits)
            raise _Stopped

        # The wait of the run the outage ended went with it: the next run's
        # first refusal starts its own, and is refused at none.
        with pytest.raises(_Stopped):
            _write_back(write_backs, run.id, first_round_only)

        assert handles == [1]
        assert _servers(session, run.id) == []
        assert _document(session, item).write_back_refused_at is None

    @pytest.mark.usefixtures("controller_client")
    @pytest.mark.parametrize("status", ["provisioning", "starting", "deleting"])
    def test_the_controllers_own_work_on_the_tree_is_waited_out_until_it_settles(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
        status: EnvironmentStatus,
    ) -> None:
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake_controller.set_status(ENV, status)
        _record_has(session, status)

        def between(waits: int) -> None:
            assert _servers(session, run.id) == []
            if waits == 3:
                fake_controller.set_status(ENV, "running")
                _record_has(session, "running")

        # A wait of none: no refusal met while it settles counts toward one.
        _write_back(_service(container, supervise, wait=0.0)[0], run.id, between)

        assert _writes(fake_controller) == [_write_of(PATH)] * 4
        document = _document(session, item)
        assert document.written_back_at is not None
        assert document.write_back_refused_at is None
        assert _servers(session, run.id) == []

    @pytest.mark.usefixtures("controller_client")
    def test_a_refusal_once_the_record_has_it_settled_starts_the_wait(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
        run: models.Session,
    ) -> None:
        item = _registered(session, container, project, run)
        _answer(session, container, item, person, "The hill")
        fake_controller.set_status(ENV, "starting")
        _record_has(session, "starting")

        def between(waits: int) -> None:
            if waits == 2:
                # The controller still refuses: a bring-up stuck at its end.
                _record_has(session, "running")

        _write_back(_service(container, supervise, wait=0.0)[0], run.id, between)

        assert _writes(fake_controller) == [_write_of(PATH)] * 3
        [(_, payload)] = _servers(session, run.id)
        assert isinstance(payload, dict)
        assert payload["reason"].startswith(
            "the controller answered 409 conflict: the controller is building or"
            " removing the environment's /work"
        )
        assert payload == _refused(item, PATH, payload["reason"])
        assert _document(session, item).write_back_refused_at is not None
