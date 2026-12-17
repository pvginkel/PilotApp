"""What a link of Pilot's names (F185, F186; DB decision 98, 694 to 697): the
project its folder names, then the thing its path names there by its ids
alone, as the record stands at the read, with what a link is drawn as and
lands on: its kind, its name and title, its first words, whether it is gone,
and its full, current link. Many links are read at once, each kind in one
query for them all. Nothing is stored: a link's slug, name and words are
read from the rows (697), and no text a link stands in is rewritten."""

import re
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

import pilot_dsl as dsl
from sqlalchemy import LargeBinary, func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.engine.documents import DOCUMENT, PROSE
from app.engine.paths import PLAN as PLAN_FILE
from app.engine.paths import attachment_path
from app.engine.permalinks import (
    ROLE_PATHS,
    UNTITLED,
    addressed,
    as_id,
    attachment_link_path,
    block_path,
    item_path,
    keys,
    links_in,
    note_path,
    on_stage,
    project_link,
    read,
    task_path,
)
from app.engine.record_work_items import WORK
from app.models import (
    Attachment,
    Document,
    Item,
    ItemKind,
    PlanNote,
    PlanTask,
    Project,
    Work,
)
from app.models.reference import BlockKind, DocumentRole
from app.schemas.permalinks import ThingKind
from app.services.attachment_service import PLAIN_TEXT, served_inline

EXCERPT_WORDS = 43
"""The most words of a thing's own text a link's popover shows (F186.4)."""
_CUT = "…"
_NAME_END = re.compile(r"[\s.,;:!?'\"“”‘’()\[\]\-–—·…]+$")
"""What a cut name's end drops before its "…": spaces and punctuation."""

ATTACHMENT_PREFIX = 8 * 1024
"""The bytes of a text attachment read for its first words: a prefix, never
the whole file."""

_ROLES = {path: role for role, path in ROLE_PATHS.items()}
_ROLE_NAMES = {DocumentRole.HANDBOOK: "Handbook", DocumentRole.JOURNAL: "Journal"}
"""A Project Document's name where its text gives no title; the draft's is
its project's (DB decision 98's table)."""
_MARKDOWN = "text/markdown"
_ASKS = (dsl.BlockKind.DECISION, dsl.BlockKind.QUESTION, dsl.BlockKind.ACTION)
"""The asks a document's icon is drawn by, in the order a tie goes to
(F12.1)."""

_SEQ = re.compile(r"(?P<seq>[1-9][0-9]{0,8})(?:-.*)?", re.DOTALL)
"""An item's segment: its number, within a PostgreSQL `integer`'s range,
then any words."""
_BATCH = re.compile(r"[1-9][0-9]{0,8}")
_ID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)
"""An id as an address by id writes it."""

_FENCE_LINE = re.compile(r"^ {0,3}(?:`{3,}|~{3,}).*$", re.MULTILINE)
_LINE_MARK = re.compile(
    r"^ {0,3}(?:#{1,6}[ \t]+|>[ \t]?|[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|\d+[.)][ \t]+)",
    re.MULTILINE,
)
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_QUOTE_TAG = re.compile(r"</?quoted_(?:item|block|path)\b[^>]*>")
_EMPHASIS = re.compile(r"[*`]+|~~|(?<!\w)_+|_+(?!\w)")


@dataclass(frozen=True)
class LinkedBlock:
    """A block a link names: its local id, and its kind and whether it is a
    confirmation, none for a block the draft dropped."""

    local_id: str
    kind: BlockKind | None
    confirmation: bool


@dataclass(frozen=True)
class Thing:
    """A thing a link names, as the record stands at the read.

    `name` is the words a link to it is drawn as, uncut (F186.3); `title`
    and `excerpt` are the popover's, the excerpt its first `EXCERPT_WORDS`
    words of its own text, none where it has none (F186.4). `gone` is a
    removed task, a struck note or a block the draft dropped (F185.6).
    `link` is its full, current link. What else it carries is what its icon
    and its landing read: the item of an item and of a block of its
    document, and the kind that item's icon is drawn by (`item_icon`); the
    block's facts; the task; the note; the role of a Project Document and of
    the draft a block is of; the attachment. `file` is the file of its
    project's folder that holds it, its path in the folder, which a link to
    it names (F185.5): none for a project, an item with no file, and what
    is gone.
    """

    kind: ThingKind
    link: str
    name: str
    title: str
    excerpt: str | None
    gone: bool = False
    item: Item | None = None
    item_icon: str | None = None
    block: LinkedBlock | None = None
    task: PlanTask | None = None
    note: PlanNote | None = None
    role: DocumentRole | None = None
    attachment: Attachment | None = None
    file: str | None = None


@dataclass(frozen=True)
class Named:
    """A link as read: whether it is on the stage, a link of Pilot's own,
    which opens in the page where any other opens in a new tab (F186.6); the
    project its folder names; the thing its path names in that project, none
    where it names nothing (694)."""

    link: str
    own: bool
    project: Project | None
    thing: Thing | None


@dataclass(frozen=True)
class _ItemAt:
    key: int | uuid.UUID
    """Its number, or its id, as the addresses before decision 98 named it."""


@dataclass(frozen=True)
class _BlockAt:
    item: _ItemAt | None
    """None for a block of the draft, `project/blocks/<id>`."""
    segment: str


@dataclass(frozen=True)
class _TaskAt:
    segment: str


@dataclass(frozen=True)
class _NoteAt:
    segment: str


@dataclass(frozen=True)
class _DocumentAt:
    role: DocumentRole


@dataclass(frozen=True)
class _AttachmentAt:
    key: tuple[int, str] | uuid.UUID
    """Its batch and filename, or its id, as the addresses before decision
    98 named it."""


@dataclass(frozen=True)
class _ProjectAt:
    pass


_At = _ProjectAt | _ItemAt | _BlockAt | _TaskAt | _NoteAt | _DocumentAt | _AttachmentAt


@dataclass(frozen=True)
class _ItemRow:
    item: Item
    document: Document | None
    form: str
    kind_name: str
    brief: str | None


class PermalinkService:
    def __init__(self, db: Session, base_url: str) -> None:
        """`base_url` is the stage's address, without a trailing slash: a
        link on it is Pilot's own, and every link handed out is on it."""
        self.db = db
        self.base_url = base_url

    def named(self, links: Sequence[str]) -> list[Named]:
        """What each of `links` names, in their order. A link names its
        folder's project's thing whatever project the text it stands in is
        of (695), and every person signed in reads every project."""
        own = {link for link in links if on_stage(link, self.base_url)}
        addresses = {link: read(link, self.base_url) for link in own}
        projects = self._projects(
            {address.folder for address in addresses.values() if address is not None}
        )
        asked: dict[str, tuple[Project, _At | None]] = {}
        for link, address in addresses.items():
            if address is None:
                continue
            project = projects[address.folder]
            if project is not None:
                asked[link] = (project, _asked(address.segments))
        found = _Found(self.db, self.base_url, list(asked.values()))
        return [
            Named(
                link=link,
                own=link in own,
                project=asked[link][0] if link in asked else None,
                thing=found.thing(*asked[link]) if link in asked else None,
            )
            for link in links
        ]

    def worded(self, texts: Sequence[str], most: int) -> list[str]:
        """Each of `texts` as plain words outside the page (F186.1): each link
        of the stage's in it that names a thing written as the thing's name,
        cut at `most` characters (`cut_name`), the links of every text read
        at once; a link to what is gone or to nothing, and any other link, as
        written."""
        found = [links_in(text) for text in texts]
        links = list(
            dict.fromkeys(
                link
                for spans in found
                for _, link in spans
                if on_stage(link, self.base_url)
            )
        )
        if not links:
            return list(texts)
        names = {
            named.link: cut_name(named.thing.name, most)
            for named in self.named(links)
            if named.thing is not None and not named.thing.gone
        }
        return [
            _worded(text, spans, names)
            for text, spans in zip(texts, found, strict=True)
        ]

    def _projects(self, folders: Iterable[str]) -> dict[str, Project | None]:
        """The project each folder names, a link's few folders read one by
        one."""
        return {
            each: self.db.scalars(select(Project).where(addressed(each))).one_or_none()
            for each in folders
        }


def cut_name(name: str, most: int) -> str:
    """`name` as a link to its thing is drawn, cut by the app at a count, never
    by its reader (F186.3): whole within `most` characters, else its first
    `most`, its trailing spaces and punctuation dropped, then "…"."""
    if len(name) <= most:
        return name
    return _NAME_END.sub("", name[:most]) + _CUT


def _worded(text: str, spans: list[tuple[int, str]], names: dict[str, str]) -> str:
    """`text` with each of its links, at its start in `spans`, that `names`
    holds written as its name."""
    worded, last = [], 0
    for start, link in spans:
        name = names.get(link)
        if name is None:
            continue
        worded.extend([text[last:start], name])
        last = start + len(link)
    worded.append(text[last:])
    return "".join(worded)


def _asked(segments: tuple[str, ...]) -> _At | None:
    """What a link's path asks for, read from its segments alone; none where
    no path of the record's has their shape (694)."""
    match segments:
        case ():
            return _ProjectAt()
        case ("items" | "inbox", key):
            return _item_at(key)
        case ("items" | "inbox", key, "blocks", block):
            item = _item_at(key)
            return None if item is None else _BlockAt(item, block)
        case ("project", "blocks", block):
            return _BlockAt(None, block)
        case ("plan", "notes", note):
            return _NoteAt(note)
        case ("plan", task):
            return _TaskAt(task)
        case (role,) if role in _ROLES:
            return _DocumentAt(_ROLES[role])
        case ("project-document",):
            return _DocumentAt(DocumentRole.DRAFT)
        case ("documents", key) | ("documents", key, "clarification"):
            # A document's box names its document.
            item_id = as_id(key)
            return None if item_id is None else _ItemAt(item_id)
        case ("attachments", key):
            attachment_id = as_id(key)
            return None if attachment_id is None else _AttachmentAt(attachment_id)
        case ("attachments", batch, *rest) if _BATCH.fullmatch(batch):
            return _AttachmentAt((int(batch), "/".join(rest)))
        case ("items" | "documents", item_key, "attachments", key):
            attachment_id = as_id(key)
            if as_id(item_key) is None or attachment_id is None:
                return None
            return _AttachmentAt(attachment_id)
    return None


def _item_at(key: str) -> _ItemAt | None:
    """An item's segment read: its id, as the API writes one, else its
    number then any words. The id first: one whose first part is digits
    reads as a number too."""
    if _ID.fullmatch(key):
        return _ItemAt(uuid.UUID(key))
    seq = _SEQ.fullmatch(key)
    return None if seq is None else _ItemAt(int(seq["seq"]))


class _Found:
    """The rows a read's links ask for, each kind in one query for all of
    them, and the thing each link names in them."""

    def __init__(
        self,
        db: Session,
        base_url: str,
        asked: list[tuple[Project, _At | None]],
    ) -> None:
        self.db = db
        self.base_url = base_url
        items: set[tuple[uuid.UUID, _ItemAt]] = set()
        roles: set[tuple[uuid.UUID, DocumentRole]] = set()
        for project, at in asked:
            if isinstance(at, _ItemAt):
                items.add((project.id, at))
            elif isinstance(at, _BlockAt) and at.item is not None:
                items.add((project.id, at.item))
            elif isinstance(at, _BlockAt):
                roles.add((project.id, DocumentRole.DRAFT))
            elif isinstance(at, _DocumentAt):
                roles.add((project.id, at.role))
        self.items = self._items(items)
        self.documents = self._documents(roles)
        self.tasks = self._tasks(
            {
                (project.id, key)
                for project, at in asked
                if isinstance(at, _TaskAt)
                for key in keys(at.segment)
            }
        )
        self.notes = self._notes(
            {
                (project.id, key)
                for project, at in asked
                if isinstance(at, _NoteAt)
                for key in keys(at.segment)
            }
        )
        self.task_notes = self._task_notes(self.tasks.values())
        self.attachments, self.prefixes = self._attachments(
            {
                (project.id, at.key)
                for project, at in asked
                if isinstance(at, _AttachmentAt)
            }
        )

    def thing(self, project: Project, at: _At | None) -> Thing | None:
        """What `at` names in `project`; none where it names nothing."""
        base = project_link(self.base_url, project)
        match at:
            case _ProjectAt():
                name = project.name or UNTITLED
                return Thing(ThingKind.PROJECT, base, name, name, None)
            case _ItemAt():
                row = self.items.get((project.id, at.key))
                return None if row is None else _item(base, row)
            case _BlockAt(item=None):
                return self._draft_block(base, project, at.segment)
            case _BlockAt(item=_ItemAt() as item):
                row = self.items.get((project.id, item.key))
                return None if row is None else _item_block(base, row, at.segment)
            case _TaskAt():
                task = _first(self.tasks, project, at.segment)
                if task is None:
                    return None
                return _task(
                    base, task, self.task_notes.get((project.id, task.task_id), [])
                )
            case _NoteAt():
                note = _first(self.notes, project, at.segment)
                return None if note is None else _note(base, note)
            case _DocumentAt():
                document = self.documents.get((project.id, at.role))
                return (
                    None
                    if document is None
                    else _document(base, project, document, at.role)
                )
            case _AttachmentAt():
                attachment = self.attachments.get((project.id, at.key))
                if attachment is None:
                    return None
                return _attachment(base, attachment, self.prefixes.get(attachment.id))
        return None

    def _draft_block(self, base: str, project: Project, segment: str) -> Thing | None:
        """A block of the draft, `project/blocks/<id>`: the block that holds
        the id at the read, else one the draft dropped, which is gone (DB
        696)."""
        document = self.documents.get((project.id, DocumentRole.DRAFT))
        if document is None:
            return None
        text = _published(document)
        title = project.name or UNTITLED
        path = ROLE_PATHS[DocumentRole.DRAFT]
        found = _block_in(text, segment)
        if found is None:
            local_id = keys(segment)[-1]
            return Thing(
                ThingKind.BLOCK,
                f"{base}/{block_path(path, local_id, None)}",
                local_id,
                local_id,
                None,
                gone=True,
                block=LinkedBlock(local_id, None, False),
                role=DocumentRole.DRAFT,
            )
        return _block(
            base, path, text, found, title, document.path, role=DocumentRole.DRAFT
        )

    def _items(
        self, asked: set[tuple[uuid.UUID, _ItemAt]]
    ) -> dict[tuple[uuid.UUID, int | uuid.UUID], _ItemRow]:
        """Each asked item by its project and the key it was asked by; an id
        names an item of the link's own project alone."""
        if not asked:
            return {}
        seqs = [
            (project_id, at.key) for project_id, at in asked if isinstance(at.key, int)
        ]
        ids = [at.key for _, at in asked if isinstance(at.key, uuid.UUID)]
        rows = self.db.execute(
            select(Item, Document, ItemKind.form, ItemKind.name, Work.brief)
            .join(ItemKind, ItemKind.code == Item.kind_code)
            .outerjoin(Document, Document.id == Item.id)
            .outerjoin(Work, Work.id == Item.id)
            .where(
                or_(
                    tuple_(Item.project_id, Item.seq).in_(seqs),
                    Item.id.in_(ids),
                )
            )
        ).all()
        found: dict[tuple[uuid.UUID, int | uuid.UUID], _ItemRow] = {}
        for item, document, form, kind_name, brief in rows:
            row = _ItemRow(item, document, form, kind_name, brief)
            found[(item.project_id, item.seq)] = row
            found[(item.project_id, item.id)] = row
        return found

    def _documents(
        self, asked: set[tuple[uuid.UUID, DocumentRole]]
    ) -> dict[tuple[uuid.UUID, DocumentRole], Document]:
        if not asked:
            return {}
        documents = self.db.scalars(
            select(Document).where(
                tuple_(Document.project_id, Document.role_code).in_(list(asked))
            )
        )
        return {
            (document.project_id, document.role_code): document
            for document in documents
            if document.project_id is not None and document.role_code is not None
        }

    def _tasks(
        self, asked: set[tuple[uuid.UUID, str]]
    ) -> dict[tuple[uuid.UUID, str], PlanTask]:
        if not asked:
            return {}
        tasks = self.db.scalars(
            select(PlanTask).where(
                tuple_(PlanTask.project_id, PlanTask.task_id).in_(list(asked))
            )
        )
        return {(task.project_id, task.task_id): task for task in tasks}

    def _notes(
        self, asked: set[tuple[uuid.UUID, str]]
    ) -> dict[tuple[uuid.UUID, str], PlanNote]:
        """Each asked note by its project and its id: of two saved under one
        id before decision 98, the open one, else the latest struck (691)."""
        if not asked:
            return {}
        notes = self.db.scalars(
            select(PlanNote)
            .where(tuple_(PlanNote.project_id, PlanNote.note_id).in_(list(asked)))
            .order_by(
                PlanNote.deleted_at.is_(None),
                PlanNote.deleted_at.nulls_last(),
                PlanNote.id,
            )
        )
        # The last of a key's rows in that order is the one its link names.
        return {(note.project_id, note.note_id): note for note in notes}

    def _task_notes(
        self, tasks: Iterable[PlanTask]
    ) -> dict[tuple[uuid.UUID, str], list[PlanNote]]:
        """The open notes on each task, in the order they were made: its
        popover's words (F186.4)."""
        asked = [(task.project_id, task.task_id) for task in tasks]
        if not asked:
            return {}
        notes: dict[tuple[uuid.UUID, str], list[PlanNote]] = {}
        for note in self.db.scalars(
            select(PlanNote)
            .where(
                tuple_(PlanNote.project_id, PlanNote.plan_task_id).in_(asked),
                PlanNote.deleted_at.is_(None),
            )
            .order_by(PlanNote.created_at, PlanNote.id)
        ):
            assert note.plan_task_id is not None
            notes.setdefault((note.project_id, note.plan_task_id), []).append(note)
        return notes

    def _attachments(
        self, asked: set[tuple[uuid.UUID, tuple[int, str] | uuid.UUID]]
    ) -> tuple[
        dict[tuple[uuid.UUID, tuple[int, str] | uuid.UUID], Attachment],
        dict[uuid.UUID, bytes],
    ]:
        """Each asked attachment by its project and the key it was asked by,
        and the first bytes of each text one's; an id names an attachment
        of the link's own project alone."""
        if not asked:
            return {}, {}
        files = [
            (project_id, key[0], key[1])
            for project_id, key in asked
            if isinstance(key, tuple)
        ]
        ids = [key for _, key in asked if isinstance(key, uuid.UUID)]
        attachments = list(
            self.db.scalars(
                select(Attachment).where(
                    or_(
                        tuple_(
                            Attachment.project_id, Attachment.batch, Attachment.filename
                        ).in_(files),
                        Attachment.id.in_(ids),
                    )
                )
            )
        )
        found: dict[tuple[uuid.UUID, tuple[int, str] | uuid.UUID], Attachment] = {}
        for attachment in attachments:
            found[(attachment.project_id, (attachment.batch, attachment.filename))] = (
                attachment
            )
            found[(attachment.project_id, attachment.id)] = attachment
        texts = [
            attachment.id
            for attachment in attachments
            if served_inline(attachment.content_type) == PLAIN_TEXT
        ]
        prefixes: dict[uuid.UUID, bytes] = {}
        if texts:
            prefix = func.substring(
                Attachment.content, 1, ATTACHMENT_PREFIX, type_=LargeBinary
            )
            prefixes = dict(
                self.db.execute(
                    select(Attachment.id, prefix).where(Attachment.id.in_(texts))
                ).all()
            )
        return found, prefixes


def _first[T](
    rows: dict[tuple[uuid.UUID, str], T], project: Project, segment: str
) -> T | None:
    """The row the longest of the segment's ids names (694)."""
    return next(
        (rows[(project.id, key)] for key in keys(segment) if (project.id, key) in rows),
        None,
    )


def _item(base: str, row: _ItemRow) -> Thing:
    item, document = row.item, row.document
    name = _item_name(row)
    path = item_path(item.seq, item.title, None if document is None else document.path)
    return Thing(
        ThingKind.ITEM,
        f"{base}/{path}",
        name,
        name,
        _item_words(row),
        item=item,
        item_icon=_item_icon(row),
        file=_item_file(document),
    )


def _item_icon(row: _ItemRow) -> str:
    """The kind an item's icon is drawn by, as the timeline draws it (F186.3,
    F12.1): a document's most common ask's, the first of a tie in `_ASKS`'s
    order and a confirmation counted as the decision it is, else the page's,
    `document`, where its published text holds none; any other item's own
    kind."""
    item, document = row.item, row.document
    if item.kind_code != DOCUMENT:
        return item.kind_code
    text = None if document is None else document.published_text
    blocks = [] if text is None else dsl.parse(text).blocks
    counts = Counter(block.kind for block in blocks)
    top = max(_ASKS, key=lambda kind: counts[kind])
    return top.value if counts[top] else DOCUMENT


def _item_file(document: Document | None) -> str | None:
    """The file of an item's document; none for an item with no document,
    and for a registered one before its text arrives (TD §4.4)."""
    if document is None or document.published_hash is None:
        return None
    return document.path


def _item_name(row: _ItemRow) -> str:
    """An item's title; a registered document still untitled, its file's
    name (F35); an item of no title else, its kind's name."""
    if row.item.title is not None:
        return row.item.title
    if row.document is not None and row.document.source_path is not None:
        return PurePosixPath(row.document.source_path).name
    return row.kind_name


def _item_words(row: _ItemRow) -> str | None:
    """A prose item's published text after its front matter and title, a
    work item's brief; nothing of a wait or a debrief's notice (DB decision
    98's table)."""
    if row.form == PROSE:
        text = None if row.document is None else row.document.published_text
        return None if text is None else _excerpt(_prose(text))
    if row.form == WORK:
        return None if row.brief is None else _excerpt(row.brief)
    return None


def _item_block(base: str, row: _ItemRow, segment: str) -> Thing | None:
    """A block of an item's document; none where the item has no document,
    or none of its blocks has the id, its blocks never dropped (DB 696)."""
    document = row.document
    if document is None or document.published_text is None:
        return None
    found = _block_in(document.published_text, segment)
    if found is None:
        return None
    path = item_path(row.item.seq, row.item.title, document.path)
    return _block(
        base,
        path,
        document.published_text,
        found,
        _item_name(row),
        document.path,
        item=row.item,
        item_icon=_item_icon(row),
    )


def _block_in(text: str, segment: str) -> dsl.Block | None:
    """The block of the text the longest of the segment's ids names."""
    blocks = {block.local_id: block for block in dsl.parse(text).blocks}
    return next((blocks[key] for key in keys(segment) if key in blocks), None)


def _block(
    base: str,
    document_path: str,
    text: str,
    block: dsl.Block,
    document_title: str,
    file: str,
    *,
    item: Item | None = None,
    item_icon: str | None = None,
    role: DocumentRole | None = None,
) -> Thing:
    """A block: titled by its own section's heading, else its document's
    title, and named by the heading, else that title and its id (F186.3; DB
    697); its words its section's text after the heading, else its
    proposal."""
    heading = None if block.section is None else block.section.heading
    title = heading or document_title
    section = [
        part.markdown
        for part in dsl.body(text)
        if isinstance(part, dsl.Prose) and part.section == block.local_id
    ]
    words = (
        _excerpt("\n".join(section).partition("\n")[2])
        if heading is not None and section
        else None
    )
    return Thing(
        ThingKind.BLOCK,
        f"{base}/{block_path(document_path, block.local_id, title)}",
        heading or f"{document_title} · {block.local_id}",
        title,
        words or (None if block.proposal is None else _excerpt(block.proposal)),
        block=LinkedBlock(
            block.local_id, BlockKind(block.kind.value), block.confirmation
        ),
        item=item,
        item_icon=item_icon,
        role=role,
        file=file,
    )


def _task(base: str, task: PlanTask, notes: list[PlanNote]) -> Thing:
    """A plan task, removed or not: its words its open notes', each its
    summary then its content (F186.4)."""
    words = " ".join(f"{_sentence(note.summary)} {note.content}" for note in notes)
    return Thing(
        ThingKind.TASK,
        f"{base}/{task_path(task.task_id, task.title)}",
        task.title,
        task.title,
        _excerpt(words),
        gone=task.removed_at is not None,
        task=task,
        file=None if task.removed_at is not None else PLAN_FILE,
    )


def _note(base: str, note: PlanNote) -> Thing:
    return Thing(
        ThingKind.NOTE,
        f"{base}/{note_path(note.note_id, note.summary)}",
        note.summary,
        note.summary,
        _excerpt(note.content),
        gone=note.deleted_at is not None,
        note=note,
        file=None if note.deleted_at is not None else PLAN_FILE,
    )


def _document(
    base: str, project: Project, document: Document, role: DocumentRole
) -> Thing:
    """One of the project's own documents: the draft titled by its project's
    name, the others by their text's title (decision 32), else their role's
    name."""
    text = _published(document)
    title = (
        project.name or UNTITLED
        if role is DocumentRole.DRAFT
        else dsl.parse(text).title or _ROLE_NAMES[role]
    )
    return Thing(
        ThingKind.DOCUMENT,
        f"{base}/{ROLE_PATHS[role]}",
        title,
        title,
        _excerpt(_prose(text)),
        role=role,
        file=document.path,
    )


def _attachment(base: str, attachment: Attachment, prefix: bytes | None) -> Thing:
    """An attachment: its words its text's, for one served as text, read from
    its first bytes; none for any other."""
    words = None
    if prefix is not None:
        text = prefix.decode(errors="ignore")
        words = _excerpt(
            _prose(text) if attachment.content_type.startswith(_MARKDOWN) else text
        )
    return Thing(
        ThingKind.ATTACHMENT,
        f"{base}/{attachment_link_path(attachment.batch, attachment.filename)}",
        attachment.title,
        attachment.title,
        words,
        attachment=attachment,
        file=attachment_path(attachment),
    )


def _published(document: Document) -> str:
    # A Project Document is born published (DB 150).
    assert document.published_text is not None
    return document.published_text


def _prose(text: str) -> str:
    """A text's prose as a display draws it, its front matter, its title and
    its blocks left out (decision 32)."""
    return "\n".join(
        part.markdown for part in dsl.body(text) if isinstance(part, dsl.Prose)
    )


def _sentence(words: str) -> str:
    """`words` ending a sentence, a full stop added where they end in none."""
    return words if words.endswith((".", "!", "?", "…", ":")) else f"{words}."


def _excerpt(markdown: str) -> str | None:
    """The first `EXCERPT_WORDS` words of `markdown` read as plain text, its
    marks dropped, "…" after them where it runs on; none where it has no
    words."""
    text = _FENCE_LINE.sub("", markdown)
    text = _LINE_MARK.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _QUOTE_TAG.sub(" ", text)
    words = _EMPHASIS.sub("", text).split()
    if not words:
        return None
    if len(words) <= EXCERPT_WORDS:
        return " ".join(words)
    return " ".join(words[:EXCERPT_WORDS]) + _CUT
