"""The store's tree as the record sees it (design 1 §5.1, §5.2): what each
path names, the bytes it must hold, and their tree hash."""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, exists, or_, select
from sqlalchemy.orm import Session

from app.engine.attachments import AttachmentStore
from app.engine.paths import (
    CHAT,
    DRAFT_FOLDER,
    DRAFT_NUMBER_MAX,
    PLAN,
    REFERENCE,
    TIMELINE,
    attachment_path,
    brief_path,
    sha256_hex,
    tree_path,
)
from app.engine.plan import PlanService
from app.engine.views import Rendering, ViewService
from app.exceptions import RecordNotFoundException
from app.models import Attachment, Document, Item, Project, SaveError, Work
from app.models.reference import ErrorKind

_ATTACHMENT = re.compile(r"attachments/(?P<batch>[1-9][0-9]*)/(?P<filename>.+)")
"""An attachment's path; a folder's filename keeps its slashes (DB decision
39)."""
_BRIEF = re.compile(r"briefs/(?P<seq>[1-9][0-9]{0,8})[-.].*")
"""A brief's path, `briefs/<seq>-<slug>.md` or `briefs/<seq>.md`, its `seq`
within a PostgreSQL `integer`'s range (F74)."""
_SYNCING = Project.archived.is_(False)
"""The projects whose folders the store syncs (design 1 §5.5)."""
_HAS_TEXT = Document.published_hash.is_not(None)
"""The documents with a file in the tree: all but a registered one before
its text arrives."""


@dataclass(frozen=True)
class TreeFile:
    """The bytes a path must hold, and their hash."""

    content: bytes
    hash: str


@dataclass(frozen=True)
class TreeDocument:
    """A path that is a Document of a project's folder; `item` is its Prose
    Item, none for a Project Document."""

    project: Project
    document: Document
    item: Item | None


@dataclass(frozen=True)
class ManifestEntry:
    """A path the store syncs, with its tree hash and whether it is a
    read-only view (design 1 §5.5, §8)."""

    path: str
    hash: str
    readonly: bool


@dataclass(frozen=True)
class TreePlan:
    """A project's `plan.json`, rendered from its rows and parsed back into
    them (design 1 §6.2)."""

    project: Project


class TreeService:
    """What the store's tree must hold, path by path.

    A path's `parse` Save Errors are the store's: its tree is the one the
    engine ingests from (design 1 §5.1), so a path is held whatever
    Environment holds the error. A registered document has no file while it
    has no text (TD §4.4).
    """

    def __init__(
        self,
        db: Session,
        view_service: ViewService,
        plan_service: PlanService,
        attachment_store: AttachmentStore,
    ) -> None:
        self.db = db
        self.view_service = view_service
        self.plan_service = plan_service
        self.attachment_store = attachment_store

    def resolve(self, path: str) -> TreeDocument | TreePlan | TreeFile:
        """What `path`, from the tree's root, names among the paths the store
        syncs: a Document, a project's plan, or a read-only path with its
        projection. Refused
        for any other path: a stray file's, a folder no project has, an
        archived project's (design 1 §5.3 step 1, §5.5)."""
        if path == REFERENCE:
            return _file(self.view_service.reference())
        folder, _, rest = path.partition("/")
        project = self.project_in(folder)
        if project is not None:
            if rest == TIMELINE:
                return _file(self.view_service.timeline(project))
            if rest == CHAT:
                return _file(self.view_service.chat(project))
            if rest == PLAN:
                return TreePlan(project)
            attachment = _ATTACHMENT.fullmatch(rest)
            if attachment is not None:
                copy = self.db.scalars(
                    select(Attachment).where(
                        Attachment.project_id == project.id,
                        Attachment.batch == int(attachment["batch"]),
                        Attachment.filename == attachment["filename"],
                    )
                ).one_or_none()
                if copy is not None:
                    return TreeFile(self.attachment_store.get(copy), copy.sha256)
            brief = _BRIEF.fullmatch(rest)
            if brief is not None:
                for brief_file, text in self._briefs(
                    project, Item.seq == int(brief["seq"])
                ):
                    if brief_file == rest:
                        return TreeFile(text.encode(), sha256_hex(text))
            found = self.db.execute(
                select(Document, Item)
                .outerjoin(Item, Item.id == Document.id)
                .where(
                    Document.path == rest,
                    _HAS_TEXT,
                    or_(
                        Document.project_id == project.id,
                        Item.project_id == project.id,
                    ),
                )
            ).one_or_none()
            if found is not None:
                return TreeDocument(project, found[0], found[1])
        raise RecordNotFoundException("Path", path)

    def project_of(self, path: str) -> Project | None:
        """The syncing project whose folder holds `path`, from the tree's
        root: the `<slug>/` or `draft-<number>/` it starts with. None for a
        path at the tree's root and for one under a folder no syncing project
        has, an archived project's included (design 1 §5.6 step 3)."""
        folder, slash, _ = path.partition("/")
        return self.project_in(folder) if slash else None

    def read(self, path: str) -> TreeFile:
        """The bytes `path` must hold in the tree, and their tree hash."""
        resolved = self.resolve(path)
        if isinstance(resolved, TreeFile):
            return resolved
        if isinstance(resolved, TreePlan):
            return _file(self.plan_service.render(resolved.project))
        document = resolved.document
        held = self.held(resolved.project, document)
        text = document.ingested_text if held else document.published_text
        # A path resolves to a document with a text, and a held save has its
        # ingest.
        assert text is not None
        return TreeFile(text.encode(), _tree_hash(document, held))

    def held(self, project: Project, document: Document) -> bool:
        """Whether the document's latest save is held."""
        return self.held_path(tree_path(project, document.path))

    def held_path(self, path: str) -> bool:
        """Whether the latest save of `path`, from the tree's root, is held:
        a `parse` Save Error stands on it."""
        return bool(
            self.db.scalar(
                select(
                    exists().where(
                        SaveError.path == path,
                        SaveError.kind_code == ErrorKind.PARSE,
                    )
                )
            )
        )

    def hash(self, project: Project, document: Document) -> str:
        """A document's tree hash: its published hash, or its ingested hash
        while the path's latest save is held."""
        return _tree_hash(document, self.held(project, document))

    def hashes(self, project: Project) -> dict[str, str]:
        """Every path of the project's folder with its tree hash, the paths
        from the tree's root."""
        return {entry.path: entry.hash for entry in self._folder(project)}

    def manifest(self) -> list[ManifestEntry]:
        """Every path the store syncs, in path order: `reference.json` at the
        tree's root, and every path of every syncing project's folder
        (design 1 §5.5)."""
        entries = [ManifestEntry(REFERENCE, self.view_service.reference().hash, True)]
        for project in self.db.scalars(select(Project).where(_SYNCING)).all():
            entries.extend(self._folder(project))
        return sorted(entries, key=lambda entry: entry.path)

    def paths(self) -> list[str]:
        """Every path the store syncs, in path order: the manifest's paths,
        read without the hashes, so that no view is rendered for them."""
        paths = [REFERENCE]
        for project in self.db.scalars(select(Project).where(_SYNCING)).all():
            paths.extend(
                tree_path(project, path)
                for path in (
                    TIMELINE,
                    CHAT,
                    PLAN,
                    *self.db.scalars(select(Document.path).where(_filed(project))),
                    *(
                        attachment_path(attachment)
                        for attachment in self.db.scalars(
                            select(Attachment).where(
                                Attachment.project_id == project.id
                            )
                        )
                    ),
                    *(
                        brief_path(item)
                        for item in self.db.scalars(
                            select(Item)
                            .join(Work, Work.id == Item.id)
                            .where(
                                Item.project_id == project.id, Work.brief.is_not(None)
                            )
                        )
                    ),
                )
            )
        return sorted(paths)

    def _folder(self, project: Project) -> list[ManifestEntry]:
        """Every path of the project's folder, from the tree's root, in path
        order; its `timeline.json`, `chat.md`, attachments and briefs are
        read-only."""
        documents = {
            tree_path(project, document.path): document
            for document in self.db.scalars(select(Document).where(_filed(project)))
        }
        held = set(
            self.db.scalars(
                select(SaveError.path).where(
                    SaveError.kind_code == ErrorKind.PARSE,
                    SaveError.path.in_(documents),
                )
            )
        )
        entries = [
            ManifestEntry(path, _tree_hash(document, path in held), False)
            for path, document in documents.items()
        ]
        entries.append(
            ManifestEntry(
                tree_path(project, TIMELINE),
                self.view_service.timeline(project).hash,
                True,
            )
        )
        entries.append(
            ManifestEntry(
                tree_path(project, CHAT), self.view_service.chat(project).hash, True
            )
        )
        entries.append(
            ManifestEntry(
                tree_path(project, PLAN), self.plan_service.render(project).hash, False
            )
        )
        entries.extend(
            ManifestEntry(
                tree_path(project, attachment_path(attachment)),
                attachment.sha256,
                True,
            )
            for attachment in self.db.scalars(
                select(Attachment).where(Attachment.project_id == project.id)
            )
        )
        entries.extend(
            ManifestEntry(tree_path(project, path), sha256_hex(text), True)
            for path, text in self._briefs(project)
        )
        return sorted(entries, key=lambda entry: entry.path)

    def _briefs(
        self, project: Project, *where: ColumnElement[bool]
    ) -> Iterator[tuple[str, str]]:
        """The brief files of the project's folder that `where` keeps, each
        path within the folder with its text: one per worker's run that keeps
        a brief (DB 652)."""
        for item, brief in self.db.execute(
            select(Item, Work.brief)
            .join(Work, Work.id == Item.id)
            .where(Item.project_id == project.id, Work.brief.is_not(None), *where)
        ):
            # Selected for its brief.
            assert brief is not None
            yield brief_path(item), brief

    def project_in(self, folder: str) -> Project | None:
        """The syncing project whose folder is `folder`, a name at the tree's
        root (DB decision 1); none when no syncing project's is."""
        draft = DRAFT_FOLDER.fullmatch(folder)
        if draft is None:
            named = Project.slug == folder
        else:
            digits = draft["number"]
            # Past the column's range a draft's name is no project's, and
            # comparing the column to it raises.
            held = (
                len(digits) <= len(str(DRAFT_NUMBER_MAX))
                and int(digits) <= DRAFT_NUMBER_MAX
            )
            if not held:
                return None
            named = (Project.number == int(digits)) & Project.slug.is_(None)
        return self.db.scalars(select(Project).where(named, _SYNCING)).one_or_none()


def _filed(project: Project) -> ColumnElement[bool]:
    """The documents with a file in the project's folder: its Project
    Documents' and its items'."""
    return and_(
        _HAS_TEXT,
        or_(
            Document.project_id == project.id,
            Document.id.in_(select(Item.id).where(Item.project_id == project.id)),
        ),
    )


def _file(rendering: Rendering) -> TreeFile:
    return TreeFile(rendering.text.encode(), rendering.hash)


def _tree_hash(document: Document, held: bool) -> str:
    tree_hash = document.ingested_hash if held else document.published_hash
    # A document with no text, a registered one before its read, has no file
    # in the tree, and a held save has its ingest.
    assert tree_hash is not None
    return tree_hash
