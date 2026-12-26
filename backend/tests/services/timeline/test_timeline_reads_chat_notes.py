"""Pilot's job on each item it follows from (F59.1); where a block's answer given in the chat was recorded, which *In the chat* goes to (F42.3; DB Effect), and Pilot's notes on a document's blocks."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Block,
    Document,
    Environment,
    Item,
    PilotNote,
    Project,
    SessionRecord,
    Turn,
    User,
)
from app.models.reference import (
    AnswerChannel,
    ChatKind,
    DocumentRole,
    EffectKind,
    RecordKind,
    SessionState,
    TurnCause,
)
from app.schemas.timeline_parts import (
    AwaitedAskSchema,
    BlockPartSchema,
    PilotNoteSchema,
    SendAlertSchema,
)
from app.services.container import ServiceContainer
from app.services.effect_service import Change, EffectLine
from app.services.pilot_store_brain import Brain
from app.services.session_record_service import read_records
from tests.services.timeline.support import (
    _SURVEY,
    DECISION,
    _bear,
    _blocks,
    _document,
    _entry,
    _items,
    _make,
    _read,
    _run,
)
from tests.support.chats import ChatWriter, open_chat
from tests.support.pilot_notes import a_turn, alerted, block_of, noted
from tests.support.working_on import Camp

KIT = """# Camp kit

```decision id=D1
options:
  - Dome
  - Tunnel
```

```decision id=D2
options:
  - Gas
  - Wood
```
"""


def _answered_in_chat(
    container: ServiceContainer,
    run: models.Session,
    document: Document,
    local_id: str,
    person: User,
    value: str,
) -> SessionRecord:
    """`person`'s answer `value` to the block, recorded as the brain's
    `answer` records it in the Turn of `run` in flight: through the chat,
    its Effect placed by a `server` record of `run`'s."""
    container.record_service().answer(
        document, local_id, person, value, via=AnswerChannel.CHAT, note="Said so."
    )
    block = (
        container.db_session()
        .scalars(
            select(Block).where(
                Block.document_id == document.id, Block.local_id == local_id
            )
        )
        .one()
    )
    record = container.effect_service().record(
        run.id,
        f"toolu-{uuid.uuid4().hex}",
        EffectLine("Answered", f"{local_id} · {value}"),
        [Change(EffectKind.ANSWERED, block_id=block.id)],
    )
    assert record is not None
    return record


class TestJobsOnItems:
    """Pilot's job on each item it follows from, and the job after a worker's
    run's turn, with the job's session as its own line shows it (F59.1), as
    the reading places them (`working_on.jobs_on`)."""

    @pytest.fixture
    def camp(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> Camp:
        return Camp(container, session)

    def test_a_documents_entry_carries_its_pass_and_its_runs_the_job_after_its_turn(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        survey = camp.registered(run, _SURVEY)
        camp.ended(run)
        job = camp.job_after(run, SessionState.FAILED)

        entries = {entry["id"]: entry for entry in _items(camp.container, camp.project)}

        own = entries[str(job.id)]
        assert own["work"]["state"] == "failed"
        shown = {"id": str(job.id), "title": "Pre-ruling", "work": own["work"]}
        document, line = entries[str(survey.id)], entries[str(run.id)]
        assert (document["job"], document["after_turn"]) == (shown, None)
        assert (line["job"], line["after_turn"]) == (None, shown)
        assert (own["job"], own["after_turn"]) == (None, None)

    def test_a_runs_entry_that_registered_nothing_carries_its_job_both_ways(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        camp.ended(run)
        job = camp.job_after(run, SessionState.FAILED)
        retry = camp.retried(job, SessionState.RUNNING)

        entry = _entry(camp, camp.line(run))

        shown = {
            "id": str(retry.id),
            "title": "Pre-ruling",
            "work": _entry(camp, camp.line(retry))["work"],
        }
        assert shown["work"]["state"] == "running"
        assert (entry["job"], entry["after_turn"]) == (shown, shown)

    def test_a_document_read_on_its_own_carries_the_job_on_it(self, camp: Camp) -> None:
        run = camp.worker()
        survey = camp.registered(run, _SURVEY)
        camp.ended(run)
        camp.job_after(run, SessionState.HELD)

        shown = _read(camp.container, survey)["job"]
        assert shown is not None
        assert shown == _entry(camp, survey)["job"]


@pytest.mark.usefixtures("person")
class TestInTheChat:
    """Where a block's answer given in the chat was recorded, which *In the
    chat* goes to (F42.3; DB Effect)."""

    def test_a_block_answered_in_the_chat_has_the_record_of_its_latest_answer(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        item = _bear(
            container,
            project,
            _run(session, project, environment),
            "document",
            "Camp kit",
            KIT,
        )
        chat = open_chat(session, project)
        writer = ChatWriter(session, container.session_record_service(), chat)
        writer.message(person, "Dome.")
        _answered_in_chat(
            container, chat, _document(session, item), "D1", person, "Dome"
        )
        writer.message(person, "Tunnel after all.")
        latest = _answered_in_chat(
            container, chat, _document(session, item), "D1", person, "Tunnel"
        )
        container.record_service().answer(_document(session, item), "D2", person, "Gas")

        blocks = _blocks(_items(container, project)[1])

        assert blocks["D1"]["via"] == "chat"
        assert blocks["D1"]["in_chat"] == {"chat": str(chat.id), "seq": latest.seq}
        assert (blocks["D2"]["via"], blocks["D2"]["in_chat"]) == ("app", None)

    def test_an_answer_from_the_app_after_the_chats_has_no_place_in_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        item = _bear(
            container,
            project,
            _run(session, project, environment),
            "document",
            "Camp kit",
            KIT,
        )
        chat = open_chat(session, project)
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "Dome."
        )
        _answered_in_chat(
            container, chat, _document(session, item), "D1", person, "Dome"
        )
        container.record_service().answer(
            _document(session, item), "D1", person, "Tunnel"
        )

        block = _blocks(_items(container, project)[1])["D1"]

        assert (block["answer"], block["via"], block["in_chat"]) == (
            "Tunnel",
            "app",
            None,
        )

    def test_an_answer_whose_latest_effect_ran_in_no_chat_has_no_place_in_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        item = _bear(
            container,
            project,
            _run(session, project, environment),
            "document",
            "Camp kit",
            KIT,
        )
        chat = open_chat(session, project)
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "Dome."
        )
        _answered_in_chat(
            container, chat, _document(session, item), "D1", person, "Dome"
        )
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash=uuid.uuid4().hex * 2,
            state_code=SessionState.RUNNING,
        )
        session.add(job)
        session.flush()
        session.add(
            Turn(
                session_id=job.id,
                seq=1,
                message="Settle.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()
        _answered_in_chat(
            container, job, _document(session, item), "D1", person, "Tunnel"
        )

        block = _blocks(_items(container, project)[1])["D1"]

        assert (block["answer"], block["via"], block["in_chat"]) == (
            "Tunnel",
            "chat",
            None,
        )

    def test_the_item_document_carries_it_too(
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
        item = _bear(
            container,
            project,
            _run(session, project, environment),
            "decision",
            "Which tent?",
            DECISION,
        )
        chat = open_chat(session, project)
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "Tunnel."
        )
        record = _answered_in_chat(
            container, chat, _document(session, item), "D1", person, "Tunnel"
        )

        (block,) = _blocks(_read(container, item)).values()

        assert block["in_chat"] == {"chat": str(chat.id), "seq": record.seq}

    def test_an_action_done_in_the_chat_has_its_place_as_an_answer_has(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        item = _bear(
            container,
            project,
            _run(session, project, environment),
            "document",
            "Camp chores",
            "```action id=A1\n```\n\n```action id=A2\n```\n",
        )
        document = _document(session, item)
        chat = open_chat(session, project)
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "The tent is up."
        )
        container.pilot_store_service().mark(
            Brain(chat.id, project.id, "chat"),
            None,
            "done",
            "ada",
            "toolu_01",
            block_id=f"{item.id}/A1",
            note="The tent is up.",
        )
        container.record_service().done_action(document, "A2", person)

        blocks = _blocks(_read(container, item))

        [record] = [
            stored.record
            for stored in read_records(session, chat.id, limit=10)
            if stored.record.kind_code is RecordKind.SERVER
        ]
        assert blocks["A1"]["done"] is not None
        assert blocks["A1"]["in_chat"] == {"chat": str(chat.id), "seq": record.seq}
        assert (blocks["A2"]["via"], blocks["A2"]["in_chat"]) == ("app", None)

    def test_a_drafts_block_answered_in_its_definition_chat_has_its_place(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = _make(container, state="draft", name="Camp")
        draft = session.scalars(
            select(Document).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        ).one()
        container.document_service().publish(draft, KIT)
        chat = open_chat(session, project, kind=ChatKind.DEFINITION)
        ChatWriter(session, container.session_record_service(), chat).message(
            person, "Tunnel."
        )
        record = _answered_in_chat(container, chat, draft, "D1", person, "Tunnel")

        body = container.timeline_service().project_document(
            project.id, DocumentRole.DRAFT
        )

        blocks = _blocks(body.model_dump(mode="json"))
        assert blocks["D1"]["in_chat"] == {"chat": str(chat.id), "seq": record.seq}
        assert blocks["D2"]["in_chat"] is None


NOTED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```question id=Q1
default: By the lake
```

```action id=A1
```
"""


SITE = """---
title: Where do we camp?
---

```question id=Q1
default: By the lake
```

```question id=Q2
default: Two nights
```
"""


def _notes(
    container: ServiceContainer, project: Project, item: Item
) -> dict[str | None, PilotNoteSchema | None]:
    """The notes the item's entry on the timeline carries: on each block by
    its local id, and on the item as a whole under none."""
    (entry,) = [
        entry
        for entry in container.timeline_service().timeline(project.id).items
        if entry.id == item.id
    ]
    assert entry.body is not None
    return {
        None: entry.pilots_note,
        **{
            part.block.id: part.block.pilots_note
            for part in entry.body
            if isinstance(part, BlockPartSchema)
        },
    }


def _note_read(
    note: PilotNote, *, differs: bool = False, late: bool = False
) -> PilotNoteSchema:
    return PilotNoteSchema(
        id=note.id,
        text=note.text,
        suggested_answer=note.suggested_answer,
        suggested_note=note.suggested_note,
        offer=note.offer,
        offer_taken=note.offer_taken_at is not None,
        differs=differs,
        late=late,
        at=note.created_at,
    )


@pytest.mark.usefixtures("person")
class TestPilotsNotes:
    def test_each_block_carries_its_standing_note_and_whether_it_differs(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", NOTED)
        turn = a_turn(session, run)
        on_d1 = noted(
            session,
            item,
            "D1",
            turn,
            text="You ruled one tent last week.",
            suggested_answer="Tunnel",
            suggested_note="One tent, as ruled",
        )
        on_q1 = noted(session, item, "Q1", turn, suggested_answer="By the lake")
        on_a1 = noted(
            session,
            item,
            "A1",
            turn,
            offer="Grow the volume",
            offer_taken_at=datetime.now(UTC),
            offer_taken_by_user_id=person.id,
        )
        session.refresh(on_d1)
        session.refresh(on_q1)
        session.refresh(on_a1)

        assert _notes(container, project, item) == {
            None: None,
            "D1": _note_read(on_d1, differs=True),
            "Q1": _note_read(on_q1),
            "A1": _note_read(on_a1),
        }
        assert _note_read(on_a1).offer_taken is True
        read = container.timeline_service().item_document(item.id)
        assert read.body is not None
        assert [
            part.block.pilots_note
            for part in read.body
            if isinstance(part, BlockPartSchema)
        ] == [
            _note_read(on_d1, differs=True),
            _note_read(on_q1),
            _note_read(on_a1),
        ]

    def test_a_note_written_after_its_place_came_to_a_person_is_late(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        item = _bear(container, project, run, "document", "Camp plan", NOTED)
        turn = a_turn(session, run)
        on_d1 = noted(session, item, "D1", turn, text="The site moved.")
        on_q1 = noted(session, item, "Q1", turn, text="The lake froze.")
        whole = noted(session, item, None, turn, text="Read the survey first.")
        session.refresh(on_d1)
        session.refresh(on_q1)
        session.refresh(whole)
        hour = timedelta(hours=1)
        block_of(session, item, "D1").handed_at = on_d1.created_at - hour
        block_of(session, item, "Q1").handed_at = on_q1.created_at + hour
        session.flush()

        assert _notes(container, project, item) == {
            None: _note_read(whole),
            "D1": _note_read(on_d1, late=True),
            "Q1": _note_read(on_q1),
            "A1": None,
        }

        block_of(session, item, "Q1").handed_at = None
        session.flush()

        assert _notes(container, project, item)[None] == _note_read(whole, late=True)

    def test_an_alert_shows_while_its_item_and_the_awaited_asks_item_are_open(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        camp = _bear(container, project, run, "document", "Camp plan", NOTED)
        site = _bear(container, project, run, "document", "Where?", SITE)
        turn = a_turn(session, run)
        alerted(session, camp, site, "Q1", turn, "Pick the site first.")

        def alerts() -> dict[uuid.UUID, SendAlertSchema | None]:
            return {
                entry.id: entry.send_alert
                for entry in container.timeline_service().timeline(project.id).items
                if entry.id in (camp.id, site.id)
            }

        shown = SendAlertSchema(
            text="Pick the site first.",
            awaits=AwaitedAskSchema(
                item=site.id, title="Where do we camp?", block="Q1"
            ),
        )
        assert alerts() == {camp.id: shown, site.id: None}
        assert container.timeline_service().item_document(camp.id).send_alert == shown

        container.record_service().done(site, person)
        alerted(session, site, camp, "D1", turn, "Pick the tent first.")

        assert alerts() == {camp.id: None, site.id: None}
