"""A link of Pilot's, the permalink (F185.1, F185.2; DB decision 98, 694): the
stage's address, `/projects/`, the project's folder, then the thing's path in
that folder as the store has it, `.md` dropped, each id followed by a hyphen
and the slug of its title. What is here composes a thing's link, finds the
links written in a text and reads a link back into its folder and its path;
what the path names is the record's (`PermalinkService`)."""

import re
import uuid
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

from sqlalchemy import ColumnElement, false

from app.engine.paths import DRAFT_FOLDER, DRAFT_NUMBER_MAX, folder, item_file, slug_of
from app.models import Project
from app.models.reference import DocumentRole

UNTITLED = "New project"
"""A project's name before its draft names it, as its tab reads it."""

LINK_SLUG_LENGTH = 40
"""The longest slug a block's, a task's and a note's id takes, cut at a
hyphen, so that a block's link stays near one line; an item's is its file's
(F185.1)."""

PROJECTS = "projects"

ITEMS = "items"
BLOCKS = "blocks"
PLAN = "plan"
NOTES = "notes"
ATTACHMENTS = "attachments"
CONVERSATIONS = "conversations"

ROLE_PATHS = {
    DocumentRole.DRAFT: "project",
    DocumentRole.HANDBOOK: "handbook",
    DocumentRole.JOURNAL: "journal",
}
"""A Project Document's path, its file's with `.md` dropped (DB 694)."""


_LINK_IN_TEXT = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
"""A link written in text: up to a space, a bracket or a quote."""
_SENTENCE_STOP = re.compile(r"[.,;:!?*_~]+$")
"""The stop of the sentence a link in text ends, and the marks around it,
which are no part of it."""


@dataclass(frozen=True)
class Address:
    """A link of the stage read back: the folder that names its project, and
    its path's segments in that folder, each percent-decoded; none for the
    project's own link."""

    folder: str
    segments: tuple[str, ...]


def stage_link(base_url: str) -> str:
    """The stage's address that a link puts its project's folder after."""
    return f"{base_url}/{PROJECTS}/"


def project_link(base_url: str, project: Project) -> str:
    """The project's link, its folder under the stage's address."""
    return f"{stage_link(base_url)}{folder(project)}"


def conversation_link(
    base_url: str, project: Project, conversation_id: uuid.UUID
) -> str:
    """The full link to a conversation's page, under its project's by its id.
    It is no permalink: it names nothing that a link is drawn as (694)."""
    return f"{project_link(base_url, project)}/{CONVERSATIONS}/{conversation_id}"


def with_slug(key: str, title: str | None) -> str:
    """`key`, percent-encoded, then a hyphen and the slug of `title`; the key
    alone where the title gives no slug."""
    named = "" if title is None else slug_of(title, LINK_SLUG_LENGTH)
    encoded = quote(key, safe="")
    return f"{encoded}-{named}" if named else encoded


def item_path(seq: int, title: str | None, document_path: str | None) -> str:
    """An item's path: its document's file, `.md` dropped, so that the link
    and the file match; for an item with no document, the file `items/`
    would give it by its title."""
    if document_path is None:
        document_path = item_file(ITEMS, seq, title or "")
    return document_path.removesuffix(".md")


def block_path(document_path: str, local_id: str, title: str | None) -> str:
    """A block's path, under its document's: its item's, or `project` for
    the draft's."""
    return f"{document_path}/{BLOCKS}/{with_slug(local_id, title)}"


def task_path(task_id: str, title: str) -> str:
    return f"{PLAN}/{with_slug(task_id, title)}"


def note_path(note_id: str, summary: str) -> str:
    return f"{PLAN}/{NOTES}/{with_slug(note_id, summary)}"


def attachment_link_path(batch: int, filename: str) -> str:
    """An attachment's path, its file's under its batch, a folder's filename
    keeping its slashes (DB decision 39)."""
    return f"{ATTACHMENTS}/{batch}/{quote(filename, safe='/')}"


def on_stage(link: str, base_url: str) -> bool:
    """Whether `link` is on the stage at `base_url`, a link of Pilot's own,
    which opens in the page; any other, another site's or another stage's,
    is an ordinary link (F186.6)."""
    try:
        parsed = urlsplit(link)
    except ValueError:
        # A netloc no URL holds, an unclosed `[` among them: no link at all.
        return False
    stage = urlsplit(base_url)
    return (parsed.scheme.lower(), parsed.netloc.lower()) == (
        stage.scheme.lower(),
        stage.netloc.lower(),
    ) and f"{parsed.path}/".startswith(f"{stage.path.rstrip('/')}/")


def links_in(text: str) -> list[tuple[int, str]]:
    """Each link written in `text`, in their order, with where it starts:
    the stop of the sentence it ends left off, as the app reads one."""
    found = []
    for match in _LINK_IN_TEXT.finditer(text):
        link = _SENTENCE_STOP.sub("", match[0])
        found.append((match.start(), link))
    return found


def read(link: str, base_url: str) -> Address | None:
    """`link`, one on the stage at `base_url`, read back: the folder under
    `/projects/` and its path's segments there, the query and the fragment
    read for nothing; none where it names no folder."""
    under = f"{urlsplit(base_url).path.rstrip('/')}/{PROJECTS}/"
    path = urlsplit(link).path
    if not path.startswith(under):
        return None
    segments = [unquote(each) for each in path[len(under) :].split("/") if each]
    if not segments:
        return None
    return Address(segments[0], tuple(segments[1:]))


def addressed(address: str) -> ColumnElement[bool]:
    """The condition on `Project` that keeps the project at `address`, the
    name its pages' URLs and a link's folder take: its id, else a draft's
    folder, `draft-<number>`, which goes on naming the project once Create
    project gives it its slug, else its slug. No slug starts `draft-`
    (`ck_projects_slug`), and Create project takes none that reads as an
    id."""
    project_id = as_id(address)
    if project_id is not None:
        return Project.id == project_id
    draft = DRAFT_FOLDER.fullmatch(address)
    if draft is None:
        return Project.slug == address
    digits = draft["number"]
    # Past the column's range a draft's name is no project's, and comparing
    # the column to it raises.
    held = len(digits) <= len(str(DRAFT_NUMBER_MAX)) and int(digits) <= DRAFT_NUMBER_MAX
    return Project.number == int(digits) if held else false()


def as_id(text: str) -> uuid.UUID | None:
    """The id `text` reads as, none when it reads as no uuid."""
    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def keys(segment: str) -> list[str]:
    """The ids a path's segment may hold, the longest first: the segment
    whole, then each part of it before a hyphen. The longest that names a
    row is the id, the words after it read for nothing (DB 694)."""
    parts = segment.split("-")
    return ["-".join(parts[:count]) for count in range(len(parts), 0, -1)]
