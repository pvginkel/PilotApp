"""One work item, as Pilot's other apps and the tools read it: found by a link
or by its project and its number, how it stands now (`WorkNowService`), and the
open documents of its run with the asks that are open in them, each with who
has it and since when."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.paths import folder
from app.engine.permalinks import (
    ITEMS,
    as_id,
    block_path,
    on_stage,
    project_link,
    read,
    stage_link,
)
from app.engine.record_work_items import WORK, latest_of_its_conversation
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Block, Conversation, Document, Item, Project, User, Work
from app.models import Session as AgentSession
from app.models.reference import BlockKind
from app.schemas.permalinks import ThingKind
from app.services.permalink_service import PermalinkService, Thing
from app.services.project_service import ProjectService
from app.services.work_now import WorkNow, WorkNowService
from app.services.working_on import run_documents
from app.services.working_on_reading import Reading, unanswered

_THINGS = {
    ThingKind.BLOCK: "the block",
    ThingKind.TASK: "the plan task",
    ThingKind.NOTE: "the plan note",
    ThingKind.DOCUMENT: "the document",
    ThingKind.ATTACHMENT: "the attachment",
}
"""What a link names, as a refusal says it: a thing of a project's that is no
item."""


class Holder(StrEnum):
    """Who has an ask."""

    PILOT = "pilot"
    PERSON = "person"
    """The one its document is for."""
    MEMBER = "member"
    """Any member of the project, where its document is for nobody."""


@dataclass(frozen=True)
class OpenAsk:
    """A block to answer, of an open document."""

    id: str
    """Its document's id and its own in there, as every surface addresses it."""
    link: str
    kind: BlockKind
    title: str
    """Its section's heading, else its document's title."""
    holder: Holder
    person: str | None
    """The handle of the person who has it; none for the other two."""
    since: datetime | None
    """Since when a person has it; none while Pilot has it."""


@dataclass(frozen=True)
class OpenDocument:
    """An open document that a run registered."""

    id: uuid.UUID
    link: str
    title: str
    person: str | None
    """The handle of the person it is for; none where any member is."""
    pilots: bool
    """Whether Pilot has it now."""
    asks: tuple[OpenAsk, ...]


@dataclass(frozen=True)
class WorkItem:
    now: WorkNow
    documents: tuple[OpenDocument, ...]


class WorkItemService:
    def __init__(
        self,
        db: Session,
        project_service: ProjectService,
        permalink_service: PermalinkService,
        work_now_service: WorkNowService,
        base_url: str,
    ) -> None:
        """`base_url` is the stage's address, which every link is on."""
        self.db = db
        self.project_service = project_service
        self.permalink_service = permalink_service
        self.work_now_service = work_now_service
        self.base_url = base_url

    def linked(self, link: str) -> WorkItem:
        """The work item that `link` names: by its own link, or by its session
        log's page, `/projects/<folder>/sessions/<id>`, whose id is the work
        item's; each in full, or as its path alone, as the data tools hand one
        out.

        Raises:
            ValidationException: it is no link of the stage's.
            RecordNotFoundException: it names nothing.
            InvalidOperationException: it names something else.
        """
        full = f"{self.base_url}{link}" if link.startswith("/") else link
        if not on_stage(full, self.base_url):
            raise ValidationException(
                f"{link!r} is no link of Pilot's: those start with"
                f" {stage_link(self.base_url)}"
            )
        operation = f"read {link!r} as a work item"
        address = read(full, self.base_url)
        match () if address is None else address.segments:
            case ("sessions" | "conversations" as page, key):
                return self._read(self._of_page(link, full, page, key, operation))
        (named,) = self.permalink_service.named([full])
        if named.project is None or named.thing is None:
            raise RecordNotFoundException("Link", repr(link))
        return self._read(_work_item(named.project, named.thing, operation))

    def numbered(self, address: str, number: int) -> WorkItem:
        """The work item `number` of the project at `address`
        (`ProjectService.at_address`).

        Raises:
            RecordNotFoundException: no project is at the address, or it has no
                item of the number.
            InvalidOperationException: the item is no work item.
        """
        project = self.project_service.at_address(address)
        at = f"{number} of `{folder(project)}`"
        (named,) = self.permalink_service.named([self._item_link(project, number)])
        if named.thing is None:
            raise RecordNotFoundException("Item", at)
        return self._read(
            _work_item(project, named.thing, f"read item {at} as a work item")
        )

    def _item_link(self, project: Project, number: int) -> str:
        return f"{project_link(self.base_url, project)}/{ITEMS}/{number}"

    def _of_page(
        self, link: str, full: str, page: str, key: str, operation: str
    ) -> uuid.UUID:
        """The work item whose session log is at the page `page`, `sessions` or
        `conversations`, of the Session `key` in the project of `link`."""
        project = self.project_service.at_address(full)
        session_id = as_id(key)
        session = None if session_id is None else self.db.get(AgentSession, session_id)
        if session is None or session.project_id != project.id:
            raise RecordNotFoundException("Link", repr(link))
        if page == "sessions" and self.db.get(Work, session.id) is not None:
            return session.id
        if page == "conversations" and self.db.get(Conversation, session.id) is None:
            raise RecordNotFoundException("Link", repr(link))
        raise InvalidOperationException(
            operation,
            f"it names a session of `{folder(project)}` that runs no work item: a"
            f" {session.kind_code}'s",
        )

    def _read(self, item_id: uuid.UUID) -> WorkItem:
        reading = Reading(self.db)
        now = self.work_now_service.of([item_id], reading)[item_id]
        return WorkItem(now, self._documents(now, reading))

    def _documents(self, now: WorkNow, reading: Reading) -> tuple[OpenDocument, ...]:
        """The open documents that the work item's run registered, in timeline
        order, with the asks that are open in each, as `reading` reads whose
        they are: its own, and for the last run on a conversation those of the
        runs before it too, as the app has it where work waits on its documents
        (`waiting_on_documents`)."""
        ids = (
            run_documents(self.db, now.item.id)
            if latest_of_its_conversation(self.db, now.item.id)
            else self._registered(now.item.id)
        )
        if not ids:
            return ()
        rows = self.db.execute(
            select(Item, User.handle, AgentSession.turn_ended_at)
            .join(AgentSession, AgentSession.id == Item.created_by_session_id)
            .outerjoin(User, User.id == Item.for_user_id)
            .where(Item.id.in_(ids))
            .order_by(Item.seq)
        ).all()
        asks: dict[uuid.UUID, list[Block]] = {}
        for block in self.db.scalars(
            select(Block)
            .where(Block.document_id.in_(ids), unanswered())
            .order_by(Block.document_id, Block.position)
        ):
            asks.setdefault(block.document_id, []).append(block)
        links = {item.id: self._item_link(now.project, item.seq) for item, _, _ in rows}
        blocks = {
            block.id: block_path(links[block.document_id], block.local_id, None)
            for each in asks.values()
            for block in each
        }
        things = {
            named.link: named.thing
            for named in self.permalink_service.named(
                [*links.values(), *blocks.values()]
            )
        }

        def thing(link: str) -> Thing:
            """A registered document stays, and so does each of its blocks (DB
            696)."""
            found = things[link]
            assert found is not None
            return found

        def ask(block: Block, person: str | None, ended: datetime | None) -> OpenAsk:
            """The open `block` of a document for `person`, whose run's turn
            `ended` then. One that was never Pilot's is a person's since that
            end, at which their document was read."""
            named = thing(blocks[block.id])
            pilots = block.document_id in reading.found or block.id in reading.held_ids
            holder = Holder.MEMBER if person is None else Holder.PERSON
            if pilots:
                holder = Holder.PILOT
            return OpenAsk(
                id=f"{block.document_id}/{block.local_id}",
                link=named.link,
                kind=block.kind_code,
                title=named.title,
                holder=holder,
                person=person if holder is Holder.PERSON else None,
                since=None if pilots else block.handed_at or ended,
            )

        return tuple(
            OpenDocument(
                id=item.id,
                link=thing(links[item.id]).link,
                title=thing(links[item.id]).title,
                person=person,
                pilots=item.id in reading.found,
                asks=tuple(
                    ask(block, person, ended) for block in asks.get(item.id, [])
                ),
            )
            for item, person, ended in rows
        )

    def _registered(self, work_id: uuid.UUID) -> list[uuid.UUID]:
        """The open documents that the work item's own Session registered."""
        return list(
            self.db.scalars(
                select(Item.id)
                .join(Document, Document.id == Item.id)
                .where(
                    Item.created_by_session_id == work_id,
                    Item.done_at.is_(None),
                    Document.source_path.is_not(None),
                )
            )
        )


def _work_item(project: Project, thing: Thing, operation: str) -> uuid.UUID:
    """The work item that `thing` of `project` is.

    Raises:
        InvalidOperationException: it is something else, which the refusal says.
    """
    at = folder(project)
    item = thing.item
    if thing.kind is ThingKind.PROJECT:
        raise InvalidOperationException(
            operation, f"it names the project `{at}`, {thing.name!r}"
        )
    if thing.kind is not ThingKind.ITEM or item is None:
        raise InvalidOperationException(
            operation, f"it names {_THINGS[thing.kind]} {thing.name!r} of `{at}`"
        )
    if item.kind_code != WORK:
        raise InvalidOperationException(
            operation,
            f"it names item {item.seq} of `{at}`, {thing.name!r}, whose kind is"
            f" `{item.kind_code}`",
        )
    return item.id
