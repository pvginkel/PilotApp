"""Standalone Chat, Standalone Chat Run and Standalone Chat Read (DB Standalone
chats): Chat's chats, on no project (DB decisions 93 and 94).

`standalone_chat_runs` is the extension table keyed by its Session's id
(`design/database/physical-appendix.md`, Subtypes).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.reference import (
    MODEL_FAMILY,
    REASONING_EFFORT,
    STANDALONE_CHAT_KIND,
    ModelFamily,
    ReasoningEffort,
    StandaloneChatKind,
)


class StandaloneChat(db.Model):  # type: ignore[name-defined]
    """A chat started on the Chat screen, everyone's and on no project: a
    chat in an environment, a Claude Code session in a folder of one of the
    fleet's environments, or a Pilot chat, with Pilot's brain in the store.

    It runs through one or more Standalone Chat Runs, one open at a time,
    and keeps its id, its address, through them all (DB 666, 672). Its kind,
    `cwd`, model, effort and `created_at` are set at its first Send and never
    changed, its `conversation_id` once its first run comes up (DB 673). Its
    binding, its title and `last_message_at` are current state.
    `last_message_at` caches the latest `created_at` of its runs' Turns with
    an author, refreshed at each send (DB 682).
    """

    __tablename__ = "standalone_chats"
    __table_args__ = (
        # A chat in an environment is bound to one and has a folder; a Pilot
        # chat has neither (DB 670).
        CheckConstraint(
            "(kind_code = 'environment') = (environment_id IS NOT NULL)"
            " AND (kind_code = 'environment') = (cwd IS NOT NULL)",
            name="ck_standalone_chats_binding",
        ),
        # The list's pages, newest first.
        Index("ix_standalone_chats_last_message_at", "last_message_at", "id"),
        # The store's switch rebinds the chats of the store it replaces, and a
        # gone environment's chats are found by it (DB 647, 670).
        Index("ix_standalone_chats_environment_id", "environment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind_code: Mapped[StandaloneChatKind] = mapped_column(STANDALONE_CHAT_KIND)
    environment_id: Mapped[str | None] = mapped_column(ForeignKey("environments.id"))
    cwd: Mapped[str | None] = mapped_column(Text)
    model_code: Mapped[ModelFamily] = mapped_column(MODEL_FAMILY)
    reasoning_effort_code: Mapped[ReasoningEffort] = mapped_column(REASONING_EFFORT)
    conversation_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StandaloneChatRun(db.Model):  # type: ignore[name-defined]
    """A Session that holds one run of a Standalone Chat, from the Turn that
    started it until it closes, once (DB 667, 675).

    `session_kind_code` is its Session's, carried so that the key reaches a
    `standalone` Session, which has no Project for the key the other extension
    tables use (`design/database/physical-appendix.md`, Subtypes).
    """

    __tablename__ = "standalone_chat_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "session_kind_code"], ["sessions.id", "sessions.kind_code"]
        ),
        CheckConstraint(
            "session_kind_code = 'standalone'",
            name="ck_standalone_chat_runs_session_kind",
        ),
        # A chat has at most one open run (DB 672).
        Index(
            "uq_standalone_chat_runs_open",
            "standalone_chat_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        # A chat's runs, for its transcript.
        Index("ix_standalone_chat_runs_standalone_chat_id", "standalone_chat_id", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    session_kind_code: Mapped[str] = mapped_column(Text)
    standalone_chat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("standalone_chats.id")
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StandaloneChatRead(db.Model):  # type: ignore[name-defined]
    """One person's position in one Standalone Chat: when they last saw it
    to its end, on whichever device (DB 668 to 680). Per chat, not per run,
    so that a close and a resume keep it. That its User is a person is the
    server's to keep, as a Chat Read's is."""

    __tablename__ = "standalone_chat_reads"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    standalone_chat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("standalone_chats.id"), primary_key=True
    )
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
