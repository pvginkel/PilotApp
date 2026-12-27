"""Paths of the store's tree, and the hash the sync protocol speaks (design 1
§5.1, §5.2)."""

import hashlib
import re
import unicodedata

from app.models import Attachment, Item, Project

DRAFT = "project.md"
HANDBOOK = "handbook.md"
JOURNAL = "journal.md"
PLAN = "plan.json"
TIMELINE = "timeline.json"
CHAT = "chat.md"
BRIEFS = "briefs"
"""The folder of a project's worker's runs' briefs (F74; DB 652)."""
REFERENCE = "reference.json"
"""At the tree's root, beside the projects' folders (DB decision 34)."""
DRAFT_FOLDER = re.compile(r"draft-(?P<number>[1-9][0-9]*)")
"""A draft's folder, `draft-<number>`; no slug starts `draft-`
(`ck_projects_slug`)."""
DRAFT_NUMBER_MAX = 2**31 - 1
"""The largest `projects.number`, a PostgreSQL `integer`: a draft's name past
it is no project's, and comparing the column to it raises."""
FILE_SLUG_LENGTH = 60
"""The longest slug an item's file name takes, cut at a hyphen."""


def folder(project: Project) -> str:
    """The project's folder: `draft-<number>` until Create project takes its
    slug (DB decision 1)."""
    if project.slug is None:
        return draft_folder(project)
    return project.slug


def draft_folder(project: Project) -> str:
    """The project's folder while it is a draft, `draft-<number>`."""
    return f"draft-{project.number}"


def tree_path(project: Project, path: str) -> str:
    """A path of the project's folder, from the tree's root."""
    return f"{folder(project)}/{path}"


def attachment_path(attachment: Attachment) -> str:
    """Where an attachment is in its project's folder (DB decision 39)."""
    return f"attachments/{attachment.batch}/{attachment.filename}"


def slug_of(name: str, most: int) -> str:
    """`name`'s ASCII letters and digits, lower case, joined by hyphens, cut
    at a hyphen to at most `most` characters; empty where it has none."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if len(slug) <= most:
        return slug
    cut = slug[: most + 1]
    return cut.rsplit("-", 1)[0] if "-" in cut else slug[:most]


def item_file(folder: str, seq: int, name: str) -> str:
    """`<folder>/<seq>-<slug>.md`, the number as written (DB decision 35), the
    slug `name`'s: `items/` by the title Pilot's own was added with, `inbox/`
    by a registered document's file name, `briefs/` by the title of the work
    item whose brief it holds."""
    named = slug_of(name, FILE_SLUG_LENGTH)
    return f"{folder}/{seq}-{named}.md" if named else f"{folder}/{seq}.md"


def brief_path(item: Item) -> str:
    """Where the brief of the work item `item` is in its project's folder,
    named as an item's file is, by its `seq` and its title (F74)."""
    # A work item is placed with its title (`RecordService.place_work`).
    assert item.title is not None
    return item_file(BRIEFS, item.seq, item.title)


def sha256_hex(text: str) -> str:
    """The sha256 of a text's UTF-8 bytes, hex
    (`design/database/physical-appendix.md`, Conventions)."""
    return hashlib.sha256(text.encode()).hexdigest()
