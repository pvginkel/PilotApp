"""A project's timeline as a screen draws it (F8, F12, F13, F18, F31, F78): a registered document's read, its documents' clarifications, texts, counts, edits and attachments."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.paths import tree_path
from app.engine.permalinks import project_link
from app.models import (
    Attachment,
    Block,
    ClarificationRun,
    Document,
    DocumentVersion,
    Environment,
    Item,
    ItemAttachment,
    Project,
    Turn,
    User,
    WriterQuestion,
)
from app.models.reference import (
    AttachmentSource,
    SessionState,
    TurnCause,
    VersionCause,
    WorkTrigger,
)
from app.schemas.timeline_parts import AttachmentSchema
from app.services.container import ServiceContainer
from tests.services.timeline.support import (
    ASKED,
    CAMP_KIT,
    NOTICE,
    NOTICE_LATER,
    QUESTION,
    REPLIED,
    TWO_ASKS,
    _bear,
    _document,
    _file,
    _items,
    _make,
    _read,
    _run,
    _save,
    _versions,
    _wait,
    _work,
)
from tests.support.turns import end_turns, turn_in_flight


def _causes(session: DbSession, item: Item) -> list[VersionCause]:
    return list(
        session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == item.id)
            .order_by(DocumentVersion.number)
        )
    )


def _session_of(session: DbSession, project: Project) -> models.Session:
    return session.scalars(
        select(models.Session).where(models.Session.project_id == project.id)
    ).one()


def _attachment(
    base: str,
    attachment: Attachment,
    content_type: str,
    size: int,
    batch: int,
    source: str,
) -> AttachmentSchema:
    """What the timeline says of `attachment`, a file `_file` made, copied from
    the folder `source` names, its link under its project's link `base`."""
    return AttachmentSchema(
        id=attachment.id,
        link=f"{base}/attachments/{batch}/{attachment.filename}",
        title=attachment.filename.split(".")[0].capitalize(),
        filename=attachment.filename,
        content_type=content_type,
        size=size,
        batch=batch,
        copied_at=attachment.copied_at,
        source=f"{source}/{attachment.filename}",
    )


@pytest.mark.usefixtures("person")
class TestTimeline:
    def test_a_registered_document_without_a_title_shows_its_file_name(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        item = _bear(
            container,
            project,
            _run(session, project, environment),
            "review",
            "refinement",
            "",
        )
        document = _document(session, item)
        document.source_environment_id = environment.id
        document.source_path = "/work/Camp/docs/refinement.md"
        container.document_service().publish(document, "The camp's refinement.\n")

        _opening, line = _items(container, project)

        assert (line["title"], line["file_name"]) == (None, "refinement.md")
        assert line["body"] == [
            {"type": "prose", "markdown": "The camp's refinement.", "section": None}
        ]

    def test_a_registered_document_awaiting_its_read_has_no_text_and_says_so(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        work = _work(session, project, environment, SessionState.RUNNING)
        container.document_service().register(
            project,
            session.get_one(models.Session, work.id),
            "/work/Camp/docs/refinement.md",
        )

        _opening, _work_item, line = _items(container, project)

        assert (line["kind"], line["title"], line["file_name"]) == (
            "review",
            None,
            "refinement.md",
        )
        assert line["awaiting_read"] is True
        facts = ("body", "summary", "word_count", "read_minutes", "edited_at")
        assert [line[key] for key in facts] == [None] * 5
        assert (line["done"], line["concept"], line["writing"]) == (None, False, False)

    def _questioned(
        self, container: ServiceContainer, db: DbSession, environment: Environment
    ) -> tuple[Project, Item, models.Session]:
        """A registered document whose writer a pass asked about Q3 and then
        Q1, Q2 left unasked."""
        project = _make(container)
        run = _run(db, project, environment)
        container.record_service().place_work(project, run, "Writing the refinement")
        documents = container.document_service()
        item = documents.register(project, run, "/work/Camp/docs/refinement.md").item
        documents.publish_read(
            db.get_one(Document, item.id),
            "```question id=Q1\n```\n\n```question id=Q2\n```\n\n"
            "```question id=Q3\n```\n",
            run.id,
        )
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.IDLE,
        )
        db.add(job)
        db.flush()
        container.record_service().place_work(
            project,
            job,
            "Pre-ruling docs/2",
            trigger=WorkTrigger.WORKER_TURN_ENDED,
            trigger_item_id=run.id,
        )
        turn = Turn(
            session_id=job.id,
            seq=1,
            message="Pre-rule.",
            started_at=ASKED,
            cause_code=TurnCause.BRIEF,
        )
        db.add(turn)
        db.flush()
        for local_id, question, at in (
            ("Q3", "Which lake?", ASKED),
            ("Q1", "Which site?", datetime(2026, 9, 24, 14, 3, tzinfo=UTC)),
        ):
            db.add(
                WriterQuestion(
                    turn_id=turn.id,
                    block_id=db.scalars(
                        select(Block.id).where(
                            Block.document_id == item.id, Block.local_id == local_id
                        )
                    ).one(),
                    question=question,
                    asked_at=at,
                )
            )
        db.flush()
        return project, item, job

    def _replied(
        self,
        container: ServiceContainer,
        db: DbSession,
        project: Project,
        environment: Environment,
        job: models.Session,
        reply: str,
    ) -> None:
        clarifying = _run(db, project, environment)
        container.record_service().place_work(
            project, clarifying, "Clarify refinement.md"
        )
        db.add(
            ClarificationRun(
                id=clarifying.id, pass_id=job.id, reply=reply, replied_at=REPLIED
            )
        )
        db.flush()

    def test_before_the_reply_its_clarification_holds_the_questions(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """From the asking on, the document's clarification holds the
        questions, and each asked block says its writer was asked (DB 257)."""
        project, item, _ = self._questioned(container, session, environment)

        line = next(
            each for each in _items(container, project) if each["id"] == str(item.id)
        )

        assert line["clarifications"] == [
            {
                "asked_at": "2026-09-24T14:02:00Z",
                "questions": [
                    {
                        "block": "Q1",
                        "question": "Which site?",
                        "asked_at": "2026-09-24T14:03:00Z",
                        "heading": "## Q1",
                        "reply": None,
                    },
                    {
                        "block": "Q3",
                        "question": "Which lake?",
                        "asked_at": "2026-09-24T14:02:00Z",
                        "heading": "## Q3",
                        "reply": None,
                    },
                ],
                "reply": None,
                "replied_at": None,
                "split": False,
            }
        ]
        assert [
            (part["block"]["id"], part["block"]["writer_asked"])
            for part in line["body"]
            if part["type"] == "block"
        ] == [("Q1", True), ("Q2", False), ("Q3", True)]

    def test_a_reply_that_kept_the_headings_splits_per_block(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project, item, job = self._questioned(container, session, environment)
        reply = "## Q1\nThe north shore.\n\n## Q3\nLake Ilm."
        self._replied(container, session, project, environment, job, reply)

        line = next(
            each for each in _items(container, project) if each["id"] == str(item.id)
        )

        [clarification] = line["clarifications"]
        assert [each["reply"] for each in clarification["questions"]] == [
            "The north shore.",
            "Lake Ilm.",
        ]
        assert (
            clarification["reply"],
            clarification["replied_at"],
            clarification["split"],
        ) == (reply, "2026-09-24T14:21:00Z", True)
        document = container.timeline_service().item_document(item.id)
        assert (
            document.model_dump(mode="json")["clarifications"] == line["clarifications"]
        )

    def test_a_reply_that_did_not_keep_them_shows_whole(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project, item, job = self._questioned(container, session, environment)
        reply = "## Q1\nThe north shore, and the lake is Ilm."
        self._replied(container, session, project, environment, job, reply)

        line = next(
            each for each in _items(container, project) if each["id"] == str(item.id)
        )

        [clarification] = line["clarifications"]
        assert [each["reply"] for each in clarification["questions"]] == [
            "The north shore, and the lake is Ilm.",
            None,
        ]
        assert (clarification["reply"], clarification["split"]) == (reply, False)

    def test_an_item_whose_writer_was_asked_nothing_has_no_clarification(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        documents = container.document_service()
        item = documents.register(project, run, "/work/Camp/docs/survey.md").item
        documents.publish_read(
            session.get_one(Document, item.id), "```question id=Q1\n```\n", run.id
        )

        lines = _items(container, project)

        assert [line["clarifications"] for line in lines] == [[], []]
        [part] = [part for part in lines[1]["body"] if part["type"] == "block"]
        assert part["block"]["writer_asked"] is False

    def test_a_registered_document_whose_read_failed_has_no_text_and_awaits_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        # Ruling D1: its line keeps its file's name, and Reviewed closes it.
        project = _make(container)
        run = _run(session, project, environment)
        documents = container.document_service()
        item = documents.register(project, run, "/work/Camp/docs/refinement.md").item
        documents.fail_read(session.get_one(Document, item.id))

        _opening, line = _items(container, project)

        assert (line["kind"], line["title"], line["file_name"]) == (
            "review",
            None,
            "refinement.md",
        )
        assert (line["awaiting_read"], line["body"], line["done"]) == (
            False,
            None,
            None,
        )
        read = _read(container, item)
        assert (read["body"], read["awaiting_read"]) == (None, False)

    def test_no_item_but_a_registered_document_awaiting_its_read_awaits_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        person = session.scalars(select(User).where(User.handle == "ada")).one()
        documents = container.document_service()
        documents.bear_item(project, "notice", "Palette", run, "Blue.\n")
        closed = documents.register(project, run, "/work/Camp/docs/closed.md").item
        container.record_service().close_unanswered(project, person, datetime.now(UTC))
        _work(session, project, environment, SessionState.RUNNING)

        items = _items(container, project)

        assert [item["awaiting_read"] for item in items] == [False] * 4
        assert items[2]["id"] == str(closed.id)

    def test_the_opening_work_and_waits_say_nothing_of_a_text(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        _work(session, project, environment, SessionState.RUNNING)
        _wait(session, project, run)

        items = _items(container, project)

        facts = ("summary", "word_count", "read_minutes", "writing", "edited_at")
        assert [
            ([item[key] for key in facts], item["attachments"]) for item in items
        ] == [([None, None, None, False, None], [])] * 3

    def test_a_documents_summary_and_its_own_count(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        _bear(
            container,
            project,
            _run(session, project, environment),
            "document",
            "Camp kit",
            CAMP_KIT,
        )

        _opening, item = _items(container, project)

        assert (item["summary"], item["word_count"], item["read_minutes"]) == (
            "What we bring, and the stove.",
            17,
            1,
        )
        assert item["body"][2]["block"]["section"] == {"heading": "Which stove?"}

    def test_a_persons_answers_and_done_leave_its_own_count(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", TWO_ASKS)
        _opening, born = _items(container, project)
        container.record_service().answer(
            _document(session, item),
            "Q1",
            person,
            "Three nights, since the forecast is dry until Sunday evening",
            note="Ben agrees.",
        )
        _opening, answered = _items(container, project)
        container.record_service().done(item, person)

        _opening, done = _items(container, project)

        assert [line["word_count"] for line in (answered, done)] == [
            born["word_count"]
        ] * 2

    @pytest.mark.parametrize(
        ("words", "minutes"),
        [(0, 1), (1, 1), (344, 1), (345, 2), (574, 2), (575, 3)],
    )
    def test_a_reviews_reading_time_is_its_words_at_230_a_minute_half_up(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        words: int,
        minutes: int,
    ) -> None:
        project = _make(container)
        _bear(
            container,
            project,
            _run(session, project, environment),
            "review",
            "Long read",
            "---\ntitle: Long read\n---\n\n" + " ".join(["word"] * words) + "\n",
        )

        _opening, item = _items(container, project)

        assert (item["word_count"], item["read_minutes"]) == (words, minutes)

    def test_pilot_writes_a_document_from_its_save_to_its_turns_end(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "notice", "Opens in May", NOTICE)
        born = _items(container, project)[1]["writing"]

        _save(container, session, project, item, environment, run, NOTICE_LATER)
        saved = _items(container, project)[1]["writing"]
        container.document_service().turn_ended(run)
        ended = _items(container, project)[1]["writing"]

        assert (born, saved, ended) == (False, True, False)

    def test_a_save_after_its_turn_ended_is_edited_at_once_and_written_by_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        """Its own `turn` Version, cut at the save, gives the document its
        Edited time, and it shows no dots (P-103's ruling)."""
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "notice", "Opens in May", NOTICE)
        turn_in_flight(session, run)
        end_turns(session, run)
        document = _document(session, item)

        container.ingest_service().ingest(
            tree_path(project, document.path),
            NOTICE_LATER.encode(),
            container.tree_service().hash(project, document),
            environment,
            run,
        )

        line = _items(container, project)[1]
        (turn,) = _versions(session, item, VersionCause.TURN)
        assert turn.session_id == run.id
        assert (line["writing"], datetime.fromisoformat(line["edited_at"])) == (
            False,
            turn.created_at,
        )

    def test_a_document_only_born_or_changed_by_no_turn_is_not_edited(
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
            _document(session, item), "Q1", person, "By the hill"
        )

        _opening, line = _items(container, project)

        assert line["edited_at"] is None

    def test_edited_is_the_latest_turn_to_change_the_text_after_its_first(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", TWO_ASKS)
        documents = container.document_service()
        for note in ("Pack light.", "Pack lighter."):
            _save(
                container,
                session,
                project,
                item,
                environment,
                run,
                TWO_ASKS.replace("```question", f"{note}\n\n```question"),
            )
            documents.turn_ended(run)
        container.record_service().done(item, person)
        first, second = _versions(session, item, VersionCause.TURN)
        first.created_at = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
        second.created_at = datetime(2026, 10, 12, 10, 0, tzinfo=UTC)
        (done,) = _versions(session, item, VersionCause.DONE)
        done.created_at = datetime(2026, 10, 12, 11, 0, tzinfo=UTC)
        session.flush()

        _opening, line = _items(container, project)

        assert datetime.fromisoformat(line["edited_at"]) == second.created_at

    def test_a_document_born_without_text_is_edited_from_its_second_turn(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "notice", "Opens in May", "")
        documents = container.document_service()
        _save(container, session, project, item, environment, run, NOTICE)
        documents.turn_ended(run)
        first = _items(container, project)[1]["edited_at"]

        _save(container, session, project, item, environment, run, NOTICE_LATER)
        documents.turn_ended(run)
        second = _items(container, project)[1]["edited_at"]

        (_, turn) = _versions(session, item, VersionCause.TURN)
        assert _causes(session, item) == [
            VersionCause.BORN,
            VersionCause.TURN,
            VersionCause.TURN,
        ]
        assert first is None
        assert datetime.fromisoformat(second) == turn.created_at

    def test_an_item_carries_its_attachments_in_their_order_work_included(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container, environment_id=environment.id)
        source = f"{environment.id}:{_session_of(session, project).cwd}"
        base = project_link(container.config().baseurl, project)
        data = container.test_data_service()
        notice = data.item(project.id, "notice", "Opens in May", NOTICE)
        work = _work(session, project, environment, SessionState.RUNNING)
        sketch, photo = data.attach(
            notice.id,
            [_file("sketch.md", b"# Sketch\n"), _file("map.png", b"PNG", "image/png")],
        )
        (notes,) = data.attach(
            notice.id, [_file("notes.txt", b"Bring boots.", "text/plain")]
        )
        (log,) = data.attach(work.id, [_file("build.log", b"ok", "text/plain")])

        timeline = container.timeline_service().timeline(project.id)

        assert [item.attachments for item in timeline.items] == [
            [],
            [
                _attachment(base, sketch, "text/markdown", 9, 1, source),
                _attachment(base, photo, "image/png", 3, 1, source),
                _attachment(base, notes, "text/plain", 12, 2, source),
            ],
            [_attachment(base, log, "text/plain", 2, 3, source)],
        ]
        assert timeline.unhung_attachments == []

    def test_a_drafts_material_hangs_on_no_item_by_batch_and_file_name(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container, state="draft", environment_id=environment.id)
        source = f"{environment.id}:{_session_of(session, project).cwd}"
        base = project_link(container.config().baseurl, project)
        data = container.test_data_service()
        sketch, notes = data.attach_to_draft(
            project.id,
            [_file("sketch.md", b"# Sketch\n"), _file("notes.txt", b"Bring boots.")],
        )
        (photo,) = data.attach_to_draft(
            project.id, [_file("map.png", b"PNG", "image/png")]
        )

        timeline = container.timeline_service().timeline(project.id)

        assert timeline.items == []
        assert timeline.unhung_attachments == [
            _attachment(base, notes, "text/markdown", 12, 1, source),
            _attachment(base, sketch, "text/markdown", 9, 1, source),
            _attachment(base, photo, "image/png", 3, 2, source),
        ]

    def test_an_items_attachments_go_by_their_position_not_the_order_they_were_hung_in(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container, environment_id=environment.id)
        source = f"{environment.id}:{_session_of(session, project).cwd}"
        base = project_link(container.config().baseurl, project)
        data = container.test_data_service()
        notice = data.item(project.id, "notice", "Opens in May", NOTICE)
        sketch, photo = data.attach(
            notice.id,
            [_file("sketch.md", b"# Sketch\n"), _file("map.png", b"PNG", "image/png")],
        )
        (notes,) = data.attach(
            notice.id, [_file("notes.txt", b"Bring boots.", "text/plain")]
        )
        session.flush()
        # The file hung last moves to the front, its row written last of the
        # three: only the order by position puts it first.
        session.execute(
            update(ItemAttachment)
            .where(
                ItemAttachment.item_id == notice.id,
                ItemAttachment.attachment_id == notes.id,
            )
            .values(position=0)
        )

        timeline = container.timeline_service().timeline(project.id)

        assert [item.attachments for item in timeline.items] == [
            [],
            [
                _attachment(base, notes, "text/plain", 12, 2, source),
                _attachment(base, sketch, "text/markdown", 9, 1, source),
                _attachment(base, photo, "image/png", 3, 1, source),
            ],
        ]

    def test_the_copy_of_the_draft_has_no_source(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        project = _make(container)
        opening = session.scalars(
            select(Item).where(Item.project_id == project.id)
        ).one()
        copy = Attachment(
            project_id=project.id,
            batch=1,
            title="Camp",
            filename="project.md",
            content_type="text/markdown",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime(2026, 10, 12, 9, 0, tzinfo=UTC),
        )
        container.attachment_store().put(copy, b"# Camp\n")
        session.add(
            ItemAttachment(
                item_id=opening.id,
                attachment_id=copy.id,
                position=1,
                attached_at=copy.copied_at,
            )
        )
        session.flush()

        (line,) = container.timeline_service().timeline(project.id).items

        assert [(a.id, a.source) for a in line.attachments] == [(copy.id, None)]
