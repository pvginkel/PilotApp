"""The block DSL's writer: the merge by ownership."""

import pytest
from dsl_writer_support import AT

from pilot_dsl import (
    AnswerChannel,
    DocumentKind,
    Fault,
    Merge,
    clear_answer,
    merge,
    parse,
    write_answer,
    write_done,
    write_recommended,
)

ANSWERED = (
    "# Tent\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nanswer: Tunnel\n"
    "by: ada\nat: 2026-10-12T09:40:00Z\n```\n"
)


FROZEN = "block D1 reverted: answered by a person"


PROSE = "the body prose reverted: a person has answered in the document"


TENT = "# Tent\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nrecommend: Dome\n```\n"


SEND = (
    "# Send\n\n```decision id=C1\ntype: confirmation\nbecause: auto-pilot-off\n"
    "proposal: Post the invitations today.\n```\n"
)


DRILL = "# Drill\n\n```action id=A1\ncheck: the receipt shows it returned\n```\n"


REGISTERED = (
    "---\ntitle: Tent\n---\n\nRain on the second night.\n\n```decision id=D1\n"
    "options:\n  - Dome\n  - Tunnel\nanswer: Tunnel\nby: ada\n"
    "at: 2026-10-12T09:40:00Z\n```\n"
)


class TestMerge:
    def test_a_save_equal_to_the_published_text_is_kept(self) -> None:
        assert merge(ANSWERED, ANSWERED, DocumentKind.HANDBOOK) == Merge(ANSWERED, ())

    def test_a_person_s_lines_reordered_revert_the_block(self) -> None:
        save = ANSWERED.replace(
            "by: ada\nat: 2026-10-12T09:40:00Z\n", "at: 2026-10-12T09:40:00Z\nby: ada\n"
        )

        assert merge(ANSWERED, save, DocumentKind.HANDBOOK) == Merge(
            ANSWERED, (Fault(3, FROZEN),)
        )

    def test_in_the_draft_a_person_s_lines_reordered_unchanged_are_kept(
        self,
    ) -> None:
        save = ANSWERED.replace(
            "by: ada\nat: 2026-10-12T09:40:00Z\n", "at: 2026-10-12T09:40:00Z\nby: ada\n"
        )

        assert merge(ANSWERED, save, DocumentKind.DRAFT) == Merge(save, ())

    def test_a_person_s_lines_kept_in_a_save_with_crlf_are_kept(self) -> None:
        save = ANSWERED.replace("\n", "\r\n")

        assert merge(ANSWERED, save, DocumentKind.HANDBOOK) == Merge(save, ())

    def test_a_block_the_save_emptied_gets_its_fence_back(self) -> None:
        save = "# Tent\n\n```decision id=D1\n```\n"

        assert merge(ANSWERED, save, DocumentKind.HANDBOOK) == Merge(
            ANSWERED, (Fault(3, FROZEN),)
        )

    def test_in_the_draft_a_block_the_save_emptied_gets_the_record_s_lines_back(
        self,
    ) -> None:
        save = "# Tent\n\n```decision id=D1\n```\n"

        merged = merge(ANSWERED, save, DocumentKind.DRAFT)

        assert merged.text == (
            "# Tent\n\n```decision id=D1\nanswer: Tunnel\nby: ada\n"
            "at: 2026-10-12T09:40:00Z\n```\n"
        )
        assert [fault.line for fault in merged.reverted] == [4, 5, 6]

    def test_a_renamed_block_is_restored_beside_the_new_one(self) -> None:
        save = ANSWERED.replace("id=D1", "id=D2").replace(
            "answer: Tunnel\nby: ada\nat: 2026-10-12T09:40:00Z\n", ""
        )

        merged = merge(ANSWERED, save, DocumentKind.HANDBOOK)

        assert [block.local_id for block in parse(merged.text).blocks] == ["D2", "D1"]
        assert merged.reverted == (
            Fault(9, "block D1: only the draft's blocks may be removed; restored"),
        )

    def test_an_empty_save_gets_every_block_back(self) -> None:
        published = ANSWERED + "\n```question id=Q1\n```\n"

        merged = merge(published, "", DocumentKind.HANDBOOK)

        assert merged == Merge(
            published.removeprefix("# Tent\n\n"),
            (
                Fault(1, "block D1: only the draft's blocks may be removed; restored"),
                Fault(10, "block Q1: only the draft's blocks may be removed; restored"),
            ),
        )

    def test_a_new_block_with_a_person_s_answer_loses_it(self) -> None:
        save = ANSWERED + "\n```question id=Q1\nanswer: Oak\nby: ben\n```\n"

        merged = merge(ANSWERED, save, DocumentKind.HANDBOOK)

        assert merged.text == ANSWERED + "\n```question id=Q1\n```\n"
        assert merged.reverted == (
            Fault(
                13,
                "block Q1: `answer:` is ben's answer, which the record does not hold; dropped",
            ),
            Fault(
                13,
                "block Q1: `by:` is ben's answer, which the record does not hold; dropped",
            ),
        )

    @pytest.mark.parametrize("by", ["by: agent\n", ""])
    def test_pilot_s_or_an_unowned_answer_is_the_agent_s_to_change(
        self, by: str
    ) -> None:
        published = f"```question id=Q1\nanswer: Oak\n{by}```\n"
        save = "```question id=Q1\nanswer: Pine\nby: agent\n```\n"

        assert merge(published, save, DocumentKind.HANDBOOK) == Merge(save, ())

    def test_the_faults_are_in_line_order(self) -> None:
        published = ANSWERED + "\n```question id=Q1\n```\n"
        save = (
            "# Tent\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n"
            "answer: Dome\nby: ada\nat: 2026-10-12T09:40:00Z\n```\n"
        )

        merged = merge(published, save, DocumentKind.HANDBOOK)

        assert [fault.line for fault in merged.reverted] == [3, 12]

    def test_the_opening_saved_as_published_is_kept(self) -> None:
        text = "# Shed\n\nThe roof leaks.\n"

        assert merge(text, text, DocumentKind.OPENING) == Merge(text, ())

    def test_an_opening_save_that_only_adds_lines_names_no_line(self) -> None:
        text = "# Shed\n\nThe roof leaks.\n"

        merged = merge(text, text + "And the door.\n", DocumentKind.OPENING)

        assert merged == Merge(
            text, (Fault(None, "the opening is the record's: the save is reverted"),)
        )

    def test_an_opening_save_that_drops_lines_names_the_first(self) -> None:
        text = "# Shed\n\nThe roof leaks.\n"

        merged = merge(text, "# Shed\n", DocumentKind.OPENING)

        assert merged.reverted == (
            Fault(2, "the opening is the record's: the save is reverted"),
        )

    @pytest.mark.parametrize(
        ("published", "old", "new"),
        [
            (
                write_answer(
                    TENT, "D1", answer="Tunnel", by="ada", at=AT, via=AnswerChannel.APP
                ),
                "  - Tunnel\n",
                "  - Tunnel: in the rain\n",
            ),
            (
                write_answer(
                    TENT, "D1", answer="Tunnel", by="ada", at=AT, via=AnswerChannel.CHAT
                ),
                "recommend: Dome\n",
                "recommend: Tunnel\n",
            ),
            (
                write_answer(
                    TENT,
                    "D1",
                    answer="deferred",
                    by="ada",
                    at=AT,
                    via=AnswerChannel.CHAT,
                    to="build",
                ),
                "  - Dome\n",
                "  - Dome: four people\n",
            ),
            (
                write_answer(
                    SEND,
                    "C1",
                    answer="Yes",
                    by="ada",
                    at=AT,
                    via=AnswerChannel.AUTOPILOT,
                ),
                "today.",
                "next week.",
            ),
            (
                write_done(DRILL, "A1", by="ada", at=AT),
                "it returned",
                "it paid",
            ),
            (write_recommended(TENT, by="ada", at=AT), "  - Tunnel\n", ""),
        ],
        ids=["page", "chat", "deferred", "switch", "done", "recommended"],
    )
    def test_a_person_s_answer_freezes_the_block(
        self, published: str, old: str, new: str
    ) -> None:
        [block] = parse(published).blocks
        save = published.replace(old, new)

        merged = merge(published, save, DocumentKind.OWN_ITEM)

        assert merged == Merge(
            published,
            (Fault(3, f"block {block.local_id} reverted: answered by a person"),),
        )

    def test_a_person_replacing_pilot_s_answer_freezes_the_block(self) -> None:
        pilot_s = "```question id=Q1\ndefault: Oak\nanswer: Pine\nby: agent\n```\n"
        answered = write_answer(
            pilot_s, "Q1", answer="Elm", by="ada", at=AT, via=AnswerChannel.APP
        )

        assert merge(
            pilot_s, pilot_s.replace("Oak", "Ash"), DocumentKind.OWN_ITEM
        ) == Merge(pilot_s.replace("Oak", "Ash"), ())
        assert merge(
            answered, answered.replace("Oak", "Ash"), DocumentKind.OWN_ITEM
        ) == Merge(answered, (Fault(1, "block Q1 reverted: answered by a person"),))

    def test_undo_unfreezes_the_block(self) -> None:
        published = clear_answer(ANSWERED, "D1")
        save = published.replace("  - Tunnel\n", "  - Tunnel: in the rain\n")

        assert merge(published, save, DocumentKind.HANDBOOK) == Merge(save, ())

    def test_a_block_a_person_answered_moved_whole_stays_where_the_save_put_it(
        self,
    ) -> None:
        published = ANSWERED + "\n```question id=Q1\n```\n"
        save = "# Tent\n\n```question id=Q1\n```\n\n" + ANSWERED.removeprefix(
            "# Tent\n\n"
        )

        assert merge(published, save, DocumentKind.OWN_ITEM) == Merge(save, ())

    def test_a_frozen_body_with_prose_added_at_its_end_names_no_line(self) -> None:
        save = REGISTERED + "\nPack the tarp.\n"

        merged = merge(REGISTERED, save, DocumentKind.REGISTERED_ITEM)

        assert merged == Merge(REGISTERED, (Fault(None, PROSE),))

    def test_a_frozen_body_with_prose_dropped_names_the_first_line_restored(
        self,
    ) -> None:
        save = REGISTERED.replace("Rain on the second night.\n\n", "")

        merged = merge(REGISTERED, save, DocumentKind.REGISTERED_ITEM)

        assert merged == Merge(REGISTERED, (Fault(5, PROSE),))

    def test_a_block_moved_in_a_frozen_body_goes_back(self) -> None:
        published = REGISTERED + "\n```question id=Q1\n```\n"
        save = REGISTERED.replace(
            "```decision id=D1", "```question id=Q1\n```\n\n```decision id=D1"
        )

        merged = merge(published, save, DocumentKind.REGISTERED_ITEM)

        assert merged == Merge(published, (Fault(7, PROSE),))

    @pytest.mark.parametrize(
        ("save", "expected", "line"),
        [
            (REGISTERED.replace("---\ntitle: Tent\n---\n", "# Tent\n"), REGISTERED, 4),
            (
                REGISTERED.replace("title: Tent", "summary: Which tent").replace(
                    "\n\nRain", "\n\n# Shelter\n\nRain"
                ),
                REGISTERED.replace(
                    "title: Tent", "title: Shelter\nsummary: Which tent"
                ),
                6,
            ),
            (
                REGISTERED.replace("title: Tent\n---\n", "title:\n---\n# Tent\n"),
                REGISTERED,
                4,
            ),
            (
                REGISTERED.replace("title: Tent\n---\n", "title: ''\n---\n# Tent\n"),
                REGISTERED,
                4,
            ),
        ],
        ids=[
            "no-front-matter",
            "front-matter-without-title",
            "blank-title",
            "empty-title",
        ],
    )
    def test_a_title_the_reverted_body_took_is_written_into_the_front_matter(
        self, save: str, expected: str, line: int
    ) -> None:
        merged = merge(REGISTERED, save, DocumentKind.REGISTERED_ITEM)

        assert merged == Merge(expected, (Fault(line, PROSE),))

    def test_a_reverted_body_takes_the_save_s_line_endings(self) -> None:
        save = REGISTERED.replace("Rain", "Sun").replace("\n", "\r\n")

        merged = merge(REGISTERED, save, DocumentKind.REGISTERED_ITEM)

        assert merged == Merge(REGISTERED.replace("\n", "\r\n"), (Fault(5, PROSE),))

    def test_a_reverted_body_keeps_each_block_s_faults(self) -> None:
        save = (
            REGISTERED.replace("Rain", "Sun").replace("answer: Tunnel", "answer: Dome")
            + "\n```question id=Q2\nanswer: Oak\nby: ben\n```\n"
        )

        merged = merge(REGISTERED, save, DocumentKind.REGISTERED_ITEM)

        assert merged == Merge(
            REGISTERED + "\n```question id=Q2\n```\n",
            (
                Fault(5, PROSE),
                Fault(7, FROZEN),
                Fault(
                    17,
                    "block Q2: `answer:` is ben's answer, which the record does not"
                    " hold; dropped",
                ),
                Fault(
                    17,
                    "block Q2: `by:` is ben's answer, which the record does not hold;"
                    " dropped",
                ),
            ),
        )

    def test_undo_unfreezes_the_body(self) -> None:
        published = clear_answer(REGISTERED, "D1")
        save = published.replace("Rain", "Sun")

        assert merge(published, save, DocumentKind.REGISTERED_ITEM) == Merge(save, ())

    @pytest.mark.parametrize(
        "document", [DocumentKind.OWN_ITEM, DocumentKind.HANDBOOK, DocumentKind.DRAFT]
    )
    def test_only_a_registered_document_s_body_freezes(
        self, document: DocumentKind
    ) -> None:
        save = REGISTERED.replace("Rain", "Sun")

        assert merge(REGISTERED, save, document) == Merge(save, ())
