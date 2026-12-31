"""The reference entities: the enum types, and the five tables' rows the revisions write."""

from typing import get_args

import pilot_dsl
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.dashboard.catalogue import Format
from app.models import (
    ConfirmationReason,
    DoneCause,
    ItemKind,
    SessionKind,
    TokenKind,
)
from app.models.reference import (
    ENUM_TYPES,
    AnswerChannel,
    BlockKind,
    ModelFamily,
    NumberFormat,
    ReasoningEffort,
    StandaloneChatKind,
)
from app.schemas.dashboard import Format as WrittenFormat
from tests.support.database import violated_constraint


class TestEnumTypes:
    def test_the_database_holds_the_models_enums(self, session: Session) -> None:
        """Every enum type, and its values in order, is the revisions' and the models'."""
        rows = session.execute(
            text(
                "SELECT t.typname, array_agg(e.enumlabel ORDER BY e.enumsortorder)"
                " FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid"
                " WHERE t.typnamespace = 'public'::regnamespace"
                " GROUP BY t.typname"
            )
        ).all()

        assert dict(rows) == {enum.name: list(enum.enums) for enum in ENUM_TYPES}

    def test_the_enums_are_thirty(self) -> None:
        """Twenty-one of the reference entities outside the analysis
        dashboard's, five more being tables, and Turn Cause, Hold Kind,
        Favourite Menu, Origin and Number Format, Pilot's own of the analysis
        dashboard's (`design/database/physical-appendix.md`, Enum or table);
        Store Update Act, the store update's act (decision 89, point 3); and
        Standalone Chat Kind, Model Family and Reasoning Effort, Chat's
        (decision 93); and Lease Strength, a Lease Registration's."""
        assert {enum.name for enum in ENUM_TYPES} == {
            "user_kind",
            "overrule_kind",
            "project_state",
            "transition_kind",
            "document_role",
            "version_cause",
            "error_kind",
            "block_kind",
            "answer_channel",
            "work_trigger",
            "firing_cause",
            "attachment_source",
            "session_state",
            "record_kind",
            "chat_kind",
            "close_cause",
            "effect_kind",
            "task_status",
            "usage_window",
            "progress_state",
            "turn_cause",
            "hold_kind",
            "favourite_menu",
            "origin",
            "number_format",
            "store_update_act",
            "standalone_chat_kind",
            "model_family",
            "reasoning_effort",
            "lease_strength",
        }

    def test_a_chats_model_and_effort_are_the_records(self) -> None:
        """DB Turns: the families by the alias `claude --model` takes, the
        efforts in Claude Code's own order."""
        assert (list(ModelFamily), list(ReasoningEffort)) == (
            ["sonnet", "opus", "fable"],
            ["low", "medium", "high", "xhigh", "max"],
        )

    def test_a_standalone_chats_kinds_are_the_records(self) -> None:
        assert list(StandaloneChatKind) == ["environment", "pilot"]

    def test_the_number_formats_are_the_catalogues(self) -> None:
        """Decision 86: a person picks a Custom Ratio's from the formats the
        catalogue writes its figures and ratios in, and the write route
        takes the same list it converts to NumberFormat."""
        assert [str(one) for one in NumberFormat] == list(get_args(Format))
        assert [str(one) for one in NumberFormat] == list(get_args(WrittenFormat))


class TestTheBlockDsl:
    def test_its_answer_channels_are_the_record_s(self) -> None:
        assert {str(channel) for channel in pilot_dsl.AnswerChannel} == {
            str(channel) for channel in AnswerChannel
        }

    def test_its_block_kinds_are_the_record_s(self) -> None:
        assert {str(kind) for kind in pilot_dsl.BlockKind} == {
            str(kind) for kind in BlockKind
        }


class TestItemKind:
    def test_the_revisions_write_the_kinds(self, session: Session) -> None:
        rows = session.execute(
            select(ItemKind.code, ItemKind.name, ItemKind.form, ItemKind.icon)
        ).all()

        assert set(rows) == {
            ("opening", "Opening", "prose", "message"),
            ("decision", "Decision", "prose", "ask"),
            ("confirmation", "Confirmation", "prose", "shield"),
            ("question", "Question", "prose", "ask"),
            ("action", "Action", "prose", "hand"),
            ("notice", "Notice", "prose", "info"),
            ("document", "Document", "prose", "file"),
            ("review", "Review", "prose", "book"),
            ("archive_question", "Archive question", "prose", "archive"),
            ("work", "Work", "work", "terminal"),
            ("card_wait", "Card wait", "wait", "ticket"),
            ("timed_wait", "Timed wait", "wait", "hourglass"),
            ("debrief_notice", "Debrief notice", "debrief_notice", "notebook"),
        }

    def test_form_is_prose_work_wait_or_debrief_notice(self, session: Session) -> None:
        session.add(ItemKind(code="other", name="Other", form="other", icon="ask"))

        assert violated_constraint(session) == "ck_item_kinds_form"


class TestDoneCause:
    def test_the_revisions_write_the_causes(self, session: Session) -> None:
        rows = session.execute(
            select(DoneCause.code, DoneCause.name, DoneCause.undo_offered)
        ).all()

        assert set(rows) == {
            ("answered", "Answered", True),
            ("marked", "Marked", True),
            ("settled", "Settled", True),
            ("turn_ended", "Turn ended", False),
            ("finished", "Finished", False),
            ("cancelled", "Cancelled", False),
            ("withdrawn", "Withdrawn", False),
        }


class TestConfirmationReason:
    def test_the_revisions_write_the_reasons(self, session: Session) -> None:
        reasons = session.scalars(select(ConfirmationReason)).all()

        assert {
            (reason.code, reason.name, reason.asks_under_autopilot)
            for reason in reasons
        } == {
            ("auto-pilot-off", "Auto pilot off", False),
            ("rider", "Rider", False),
            ("irreversible", "Irreversible", True),
            ("product-hold", "Product hold", True),
            ("self-approval", "Self-approval", True),
            ("standing-grant", "Standing grant", True),
        }

    def test_every_reason_says_when_to_use_it_in_one_line(
        self, session: Session
    ) -> None:
        descriptions = session.scalars(select(ConfirmationReason.description)).all()

        assert len(descriptions) == 6
        assert all(
            description and "\n" not in description for description in descriptions
        )


class TestSessionKind:
    def test_the_revisions_write_the_kinds(self, session: Session) -> None:
        rows = session.execute(
            select(
                SessionKind.code,
                SessionKind.name,
                SessionKind.surface,
                SessionKind.on_timeline,
            )
        ).all()

        assert set(rows) == {
            ("chat", "Chat", "pilot-store", False),
            ("work", "Work", "pilot-work", True),
            ("job", "Job", "pilot-store", True),
            ("conversation", "Conversation", "pilot-store", True),
            ("standalone", "Standalone chat", None, False),
        }

    def test_surface_is_pilot_store_or_pilot_work(self, session: Session) -> None:
        session.add(
            SessionKind(
                code="other", name="Other", surface="pilot-other", on_timeline=False
            )
        )

        assert violated_constraint(session) == "ck_session_kinds_surface"


class TestTokenKind:
    def test_the_revisions_write_the_kinds(self, session: Session) -> None:
        """A cache write's two lifetimes are within `cache_write` (DB 425,
        426)."""
        rows = session.execute(
            select(TokenKind.code, TokenKind.name, TokenKind.within_code)
        ).all()

        assert set(rows) == {
            ("input", "Input", None),
            ("cache_write", "Cache write", None),
            ("cache_read", "Cache read", None),
            ("output", "Output", None),
            ("cache_write_5m", "Cache write, five minutes", "cache_write"),
            ("cache_write_1h", "Cache write, one hour", "cache_write"),
        }

    def test_a_kind_is_within_a_token_kind(self, session: Session) -> None:
        session.add(TokenKind(code="other", name="Other", within_code="cache"))

        assert violated_constraint(session) == "token_kinds_within_code_fkey"

    def test_a_kind_is_not_within_itself(self, session: Session) -> None:
        session.add(TokenKind(code="other", name="Other", within_code="other"))

        assert violated_constraint(session) == "ck_token_kinds_within"
