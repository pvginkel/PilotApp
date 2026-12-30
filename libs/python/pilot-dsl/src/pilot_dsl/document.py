"""What the block DSL reads out of a document's text (FM §4, design 1 §6.1).

Every line number is the file's, counted from 1.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

AGENT = "agent"
"""Pilot's handle (decision 18): a `by: agent` line is the agent's own."""

CLAIM = "Pilot does it"
"""The answer by which the pre-ruling pass claims an action Pilot may run under
the grants (F21.6): the action stays open and Pilot's until its `done`."""


class BlockKind(StrEnum):
    """The grammar's block kinds; their values are Block Kind's (DB Blocks)."""

    DECISION = "decision"
    QUESTION = "question"
    ACTION = "action"


class AnswerChannel(StrEnum):
    """How a person's answer reached the record (DB Answer Channel); `app` is
    written as no `via` line."""

    APP = "app"
    CHAT = "chat"
    RECOMMENDED = "recommended"
    AUTOPILOT = "autopilot"


@dataclass(frozen=True)
class Span:
    """The lines from `first` to `last`, both included."""

    first: int
    last: int


@dataclass(frozen=True)
class Fault:
    """One fault of a save, worded as the hook prints it; `line` is none for a
    fault of the document as a whole."""

    line: int | None
    message: str


@dataclass(frozen=True)
class Option:
    label: str
    text: str | None
    recommended: bool
    line: int


@dataclass(frozen=True)
class Section:
    """A block's own section (F30.9): its heading's text, and the lines from
    the heading to the section's end."""

    heading: str
    span: Span


@dataclass(frozen=True)
class Block:
    """A fence whose info string names a block kind and its `id`.

    `lines` holds the span of every key of the body, by key. A value the
    grammar refuses is read as none, and its fault is the document's.
    `section` is the block's own section, none where it has none.
    """

    local_id: str
    kind: BlockKind
    fence: Span
    lines: Mapping[str, Span]
    confirmation: bool = False
    because: str | None = None
    proposal: str | None = None
    default: str | None = None
    check: str | None = None
    options: tuple[Option, ...] = ()
    answer: str | None = None
    by: str | None = None
    at: datetime | None = None
    note: str | None = None
    via: str | None = None
    to: str | None = None
    done: datetime | None = None
    section: Section | None = None

    @property
    def claimed(self) -> bool:
        """An action Pilot claimed, `answer: Pilot does it`, `by: agent`, and
        has not done (DB 262)."""
        return (
            self.kind is BlockKind.ACTION
            and self.answer == CLAIM
            and self.by == AGENT
            and self.done is None
        )

    @property
    def answered(self) -> bool:
        """An `answer`, `deferred` included, or `done`; a claim only once it is
        done (DB 154)."""
        return self.done is not None or (self.answer is not None and not self.claimed)


@dataclass(frozen=True)
class Prose:
    """Markdown as a display draws it, between blocks and section edges;
    `section` is the local id of the block whose own section holds it."""

    markdown: str
    section: str | None = None


@dataclass(frozen=True)
class FrontMatter:
    """The front matter's keys the record reads; `span` covers both `---`
    lines, and is none for a document without front matter."""

    span: Span | None = None
    lines: Mapping[str, Span] = field(default_factory=dict)
    title: str | None = None
    summary: str | None = None
    step: str | None = None
    urgent: bool = False
    addressee: str | None = None
    slug: str | None = None


@dataclass(frozen=True)
class ParsedDocument:
    """A document's front matter, title and blocks, and the faults its text
    holds on its own: those that need the record are `validate()`'s.

    `title_heading_line` is the line of the first heading where that heading
    is the title, the front matter giving none or the same words, which a
    display strips from the body (decision 32, DB 223).
    """

    front_matter: FrontMatter
    title: str | None
    title_heading_line: int | None
    blocks: tuple[Block, ...]
    faults: tuple[Fault, ...]
