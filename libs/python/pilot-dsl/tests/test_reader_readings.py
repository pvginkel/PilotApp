"""The block DSL's reader: validate, and a parsed document's body, words, readings and sections."""

import threading
from datetime import UTC, datetime
from typing import Any

import pytest

import pilot_dsl as dsl
from pilot_dsl import (
    DocumentKind,
    Facts,
    Fault,
    ParsedDocument,
    Prose,
    Section,
    Span,
    parse,
    reader,
    slug_problem,
    validate,
)

FACTS = Facts(
    document=DocumentKind.WORKER_VERSION,
    handles={"agent", "ada", "ben"},
    plan_task_ids={"build", "verify"},
    removed_task_ids={"spike"},
    confirmation_reasons=(
        "auto-pilot-off",
        "rider",
        "irreversible",
        "product-hold",
        "self-approval",
    ),
    taken_slugs={"harbour"},
    published_to={},
)


def _facts(**overrides: Any) -> Facts:
    values = {name: getattr(FACTS, name) for name in Facts.__dataclass_fields__}
    values.update(overrides)
    return Facts(**values)


def _messages(text: str, facts: Facts = FACTS) -> list[str]:
    return [fault.message for fault in validate(parse(text), facts)]


class TestBody:
    """What a display draws of a text (decision 32, DB 223)."""

    def test_prose_and_blocks_in_order(self) -> None:
        text = (
            "Before.\n\n"
            "```decision id=D1\noptions:\n  - Dome\n```\n\n"
            "Between,\nover two lines.\n\n"
            "```question id=Q1\n```\n\n"
            "After.\n"
        )

        parts = dsl.body(text)

        assert [
            part.markdown if isinstance(part, Prose) else part.local_id
            for part in parts
        ] == [
            "Before.",
            "D1",
            "Between,\nover two lines.",
            "Q1",
            "After.",
        ]
        assert parts[1] == parse(text).blocks[0]

    def test_the_front_matter_is_left_out(self) -> None:
        assert dsl.body("---\ntitle: Tent\nurgent: true\n---\nThe dome.\n") == (
            Prose("The dome."),
        )

    def test_a_heading_matching_the_front_matter_title_is_left_out(self) -> None:
        text = "---\ntitle: Which tent?\n---\n\n# Which tent?\n\nThe dome.\n"

        assert dsl.body(text) == (Prose("The dome."),)

    def test_a_heading_that_is_the_title_is_left_out(self) -> None:
        assert dsl.body("# Which tent?\n\nThe dome.\n") == (Prose("The dome."),)

    def test_a_heading_other_than_the_front_matter_title_stays(self) -> None:
        text = "---\ntitle: Which tent?\n---\n# Camping\n\nThe dome.\n"

        assert dsl.body(text) == (Prose("# Camping\n\nThe dome."),)

    def test_only_the_first_heading_is_left_out(self) -> None:
        text = "# Which tent?\n\n## Which tent?\n"

        assert dsl.body(text) == (Prose("## Which tent?"),)

    def test_a_code_fence_stays_in_the_prose(self) -> None:
        text = "Run:\n\n```sh\nmake tent\n```\n"

        assert dsl.body(text) == (Prose("Run:\n\n```sh\nmake tent\n```"),)

    def test_carriage_returns_are_left_out(self) -> None:
        assert dsl.body("One.\r\n\r\nTwo.\r\n") == (Prose("One.\n\nTwo."),)

    def test_the_prose_splits_at_a_section_s_edges_and_names_its_block(
        self,
    ) -> None:
        text = (
            "# Camp\n\n"
            "Shared context.\n\n"
            "## Which tent?\n\nThe dome is quick.\n\n"
            "```decision id=D1\noptions:\n  - Dome\n```\n\n"
            "Pitched by noon.\n\n"
            "## Which stove?\n\nGas or wood.\n"
        )

        parts = dsl.body(text)

        assert parts == (
            Prose("Shared context."),
            Prose("## Which tent?\n\nThe dome is quick.", "D1"),
            parse(text).blocks[0],
            Prose("Pitched by noon.", "D1"),
            Prose("## Which stove?\n\nGas or wood."),
        )

    def test_a_section_s_heading_alone_is_its_first_part(self) -> None:
        text = "# Camp\n## Which tent?\n```question id=Q1\n```\n"

        heading, block = dsl.body(text)

        assert heading == Prose("## Which tent?", "Q1")
        assert isinstance(block, dsl.Block)
        assert block.section == Section("Which tent?", Span(2, 4))

    def test_a_section_s_sub_heading_stays_in_its_parts(self) -> None:
        text = (
            "# Camp\n## Which tent?\n```question id=Q1\n```\n### Why\nRain.\n## Next\n"
        )

        parts = dsl.body(text)

        assert parts[2:] == (Prose("### Why\nRain.", "Q1"), Prose("## Next"))

    def test_the_prose_around_blocks_without_a_section_is_unmarked(self) -> None:
        text = (
            "# Camp\n## Two asks\n\n```question id=Q1\n```\n\nBetween.\n\n"
            "```question id=Q2\n```\n"
        )

        parts = dsl.body(text)

        assert [part for part in parts if isinstance(part, Prose)] == [
            Prose("## Two asks"),
            Prose("Between."),
        ]

    def test_blank_prose_is_left_out(self) -> None:
        text = "---\ntitle: T\n---\n\n```question id=Q1\n```\n\n"

        (part,) = dsl.body(text)

        assert isinstance(part, dsl.Block)
        assert part.local_id == "Q1"

    def test_an_empty_text_has_no_parts(self) -> None:
        assert dsl.body("") == ()


class TestWords:
    """A document's own count (F24.1)."""

    def test_the_words_past_the_front_matter(self) -> None:
        text = (
            "---\ntitle: Tent\nsummary: Which tent we take.\n---\n# Tent\n\nThe dome.\n"
        )

        assert dsl.words(text) == 4

    def test_every_blocks_fence_and_body_count_but_its_answer_lines(self) -> None:
        text = (
            "## Which stove?\n\n"
            "```decision id=D1\noptions:\n  - Gas\n  - Wood\n"
            "answer: Gas\nby: agent\n```\n"
        )

        assert dsl.words(text) == 3 + 2 + 1 + 2 + 2 + 1

    def test_an_answer_written_done_or_undone_leaves_the_count(self) -> None:
        text = (
            "# Camp\n\n"
            "```decision id=D1\noptions:\n  - Gas\n  - Wood\nrecommend: Gas\n```\n\n"
            "```question id=Q1\ndefault: Two nights\n```\n\n"
            "```action id=A1\ncheck: The car is packed.\n```\n"
        )
        at = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
        answered = dsl.write_answer(
            text,
            "Q1",
            answer="Three nights, since the forecast is dry until Sunday",
            by="ada",
            at=at,
            via=dsl.AnswerChannel.CHAT,
            note="Ask Ben.\nHe knows the site.",
        )
        done = dsl.write_done(answered, "A1", by="ada", at=at, note="Packed.")
        recommended = dsl.write_recommended(done, by="ada", at=at)
        undone = dsl.clear_answer(recommended, "Q1")

        assert [dsl.words(t) for t in (answered, done, recommended, undone)] == [
            dsl.words(text)
        ] * 4

    def test_any_whitespace_parts_two_words(self) -> None:
        assert dsl.words("One\ttwo\r\nthree  four\u00a0five\n") == 5

    def test_an_unclosed_front_matter_is_text(self) -> None:
        assert dsl.words("---\ntitle: Tent\n") == 3

    def test_an_empty_text_and_a_front_matter_alone_have_none(self) -> None:
        assert (dsl.words(""), dsl.words("---\ntitle: Tent\n---\n")) == (0, 0)


def _parsed(monkeypatch: pytest.MonkeyPatch, limit: int = reader._KEPT) -> list[str]:
    """Each text parsed from here on, with no reading kept from before."""
    texts: list[str] = []
    parse = reader._parse

    def counted(text: str) -> ParsedDocument:
        texts.append(text)
        return parse(text)

    monkeypatch.setattr(reader, "_parse", counted)
    monkeypatch.setattr(reader, "_readings", reader._Readings(limit))
    return texts


class TestReadings:
    """A text read once while its reading is kept."""

    TEXT = (
        "---\ntitle: Camp\n---\n# Camp\n\nWhich stove?\n\n"
        "```decision id=D1\noptions:\n  - Gas\n  - Wood\nanswer: Gas\nby: ada\n```\n"
    )

    def test_a_text_is_parsed_once_for_its_parse_its_body_and_its_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        parsed = _parsed(monkeypatch)

        document, parts, count = (
            parse(self.TEXT),
            dsl.body(self.TEXT),
            dsl.words(self.TEXT),
        )
        again = (parse(self.TEXT), dsl.body(self.TEXT), dsl.words(self.TEXT))

        assert parsed == [self.TEXT]
        assert again[0] is document and again[1] is parts and again[2] == count
        assert parts[-1] is document.blocks[0]

    def test_what_is_read_is_what_a_text_read_alone_gives(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        alone = (parse(self.TEXT), dsl.body(self.TEXT), dsl.words(self.TEXT))
        _parsed(monkeypatch)
        dsl.words(self.TEXT)

        assert (parse(self.TEXT), dsl.body(self.TEXT), dsl.words(self.TEXT)) == alone

    def test_past_the_limit_the_text_read_least_recently_is_parsed_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        parsed = _parsed(monkeypatch, limit=12)
        tent, stove, boots = "Tent.\n", "Stove\n", "Boots\n"

        first = parse(tent)
        parse(stove)
        assert parse(tent) is first
        parse(boots)
        parse(tent)
        parse(stove)

        assert parsed == [tent, stove, boots, stove]

    def test_a_text_longer_than_the_limit_is_parsed_at_every_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        parsed = _parsed(monkeypatch, limit=5)
        parse("Short\n")
        parse("Tent.")

        assert parse("Short\n") == parse("Short\n")
        assert parse("Tent.") is parse("Tent.")
        assert parsed == ["Short\n", "Tent.", "Short\n", "Short\n"]

    def test_threads_reading_one_text_at_once_are_handed_one_reading(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        both = threading.Barrier(2)
        parse = reader._parse

        def together(text: str) -> ParsedDocument:
            both.wait(timeout=10)
            return parse(text)

        monkeypatch.setattr(reader, "_parse", together)
        monkeypatch.setattr(reader, "_readings", reader._Readings(reader._KEPT))
        read: list[ParsedDocument] = []
        threads = [
            threading.Thread(target=lambda: read.append(dsl.parse(self.TEXT)))
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        assert len(read) == 2 and read[0] is read[1]
        assert dsl.parse(self.TEXT) is read[0]


class TestSection:
    """A block's own section (F30.9), read from the headings as the title is."""

    @staticmethod
    def _sections(text: str) -> dict[str, Section | None]:
        return {block.local_id: block.section for block in parse(text).blocks}

    def test_the_nearest_heading_before_a_block_opens_its_section(self) -> None:
        text = (
            "# Camp\nIntro.\n\n## Which tent?\n\nThe dome.\n\n"
            "```question id=Q1\n```\n\nAfter.\n\n## Next\n"
        )

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(4, 12))}

    def test_a_section_runs_to_the_text_s_end_without_a_later_heading(
        self,
    ) -> None:
        text = "# Camp\n## Which tent?\n```question id=Q1\n```\nAfter.\n\n"

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(2, 6))}

    def test_a_heading_of_a_higher_level_ends_a_section(self) -> None:
        text = "# Camp\n### Which tent?\n```question id=Q1\n```\n# Next\n"

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(2, 4))}

    def test_a_heading_of_a_lower_level_does_not_end_a_section(self) -> None:
        text = (
            "# Camp\n## Which tent?\n```question id=Q1\n```\n### Why\nRain.\n## Next\n"
        )

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(2, 6))}

    @pytest.mark.parametrize(
        ("line", "heading"),
        [
            ("## Closed ##", "Closed"),
            ("   ## Indented", "Indented"),
            ("##\tTabbed", "Tabbed"),
            ("## A *styled* ask", "A *styled* ask"),
        ],
    )
    def test_the_heading_s_text_is_read_as_the_title_s(
        self, line: str, heading: str
    ) -> None:
        text = f"# Title\n{line}\n```question id=Q1\n```\n"

        assert self._sections(text) == {"Q1": Section(heading, Span(2, 4))}

    @pytest.mark.parametrize(
        "line",
        ["#Hashtag", "####### Seven", "    ## Indented four", "##", "Setext\n---"],
    )
    def test_a_line_that_is_no_heading_neither_opens_nor_ends_a_section(
        self, line: str
    ) -> None:
        text = f"# Title\n## Which tent?\n{line}\n```question id=Q1\n```\n{line}\n"
        last = len(text.split("\n")) - 1

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(2, last))}
        assert parse(text).faults == ()

    def test_a_heading_inside_a_fence_is_no_heading(self) -> None:
        text = (
            "# Camp\n## Which tent?\n```sh\n# a comment\n```\n"
            "```question id=Q1\n```\n~~~\n## quoted\n~~~\n"
        )

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(2, 10))}

    def test_the_title_s_own_heading_gives_no_section(self) -> None:
        assert self._sections("# Which tent?\n\n```question id=Q1\n```\n") == {
            "Q1": None
        }

    def test_a_first_heading_that_is_not_the_title_opens_a_section(self) -> None:
        text = "---\ntitle: Camp\n---\n# Which tent?\n```question id=Q1\n```\n"

        assert self._sections(text) == {"Q1": Section("Which tent?", Span(4, 6))}

    def test_a_block_without_a_heading_before_it_has_no_section(self) -> None:
        text = "# Camp\nIntro.\n```question id=Q1\n```\n## Later\n"

        assert self._sections(text) == {"Q1": None}

    def test_a_section_holding_two_blocks_is_neither_s(self) -> None:
        text = "# Camp\n## Two asks\n```question id=Q1\n```\n```question id=Q2\n```\n"

        assert self._sections(text) == {"Q1": None, "Q2": None}

    def test_a_block_under_a_sub_heading_counts_in_the_enclosing_section(
        self,
    ) -> None:
        text = (
            "# Camp\n## Group\n```question id=Q1\n```\n"
            "### Detail\n```question id=Q2\n```\n"
        )

        assert self._sections(text) == {
            "Q1": None,
            "Q2": Section("Detail", Span(5, 7)),
        }

    def test_the_nearest_heading_is_taken_and_none_further_out(self) -> None:
        text = "# Camp\n## Which tent?\nContext.\n### Detail\nMore.\n```question id=Q1\n```\n"

        assert self._sections(text) == {"Q1": Section("Detail", Span(4, 7))}

    def test_every_block_has_its_own_section(self) -> None:
        text = (
            "# Camp\nShared.\n"
            "## Which tent?\n```question id=Q1\n```\n"
            "## Which stove?\n```question id=Q2\n```\n"
        )

        assert self._sections(text) == {
            "Q1": Section("Which tent?", Span(3, 5)),
            "Q2": Section("Which stove?", Span(6, 8)),
        }

    def test_a_section_is_never_a_fault(self) -> None:
        text = "# Camp\n## Two asks\n```question id=Q1\n```\n```question id=Q2\n```\n"

        assert validate(parse(text), FACTS) == []


class TestValidate:
    def test_a_clean_document_has_no_faults(self) -> None:
        text = (
            "---\ntitle: T\nstep: build\nfor: ben\n---\n"
            "```decision id=D1\noptions:\n  - a\nanswer: deferred\nby: ada\nto: verify\n```\n"
        )

        assert validate(parse(text), FACTS) == []

    def test_the_text_s_own_faults_are_among_the_save_s(self) -> None:
        document = parse("```question id=Q1\nproposal: x\n```\n")

        assert validate(document, FACTS) == list(document.faults)

    def test_step_may_name_a_task_removed_from_the_plan(self) -> None:
        assert _messages("---\nstep: spike\n---\n") == []

    def test_step_naming_no_task_is_a_fault(self) -> None:
        assert validate(parse("---\nstep: deploy\n---\n"), FACTS) == [
            Fault(2, "front matter: `step: deploy` names no task of the project")
        ]

    def test_for_naming_no_handle_is_a_fault(self) -> None:
        assert validate(parse("---\nfor: carol\n---\n"), FACTS) == [
            Fault(2, "front matter: `for: carol` names no handle")
        ]

    @pytest.mark.parametrize(
        ("slug", "problem"),
        [
            ("Crumb", "is not lower-case letters, digits and hyphens"),
            ("crumb_app", "is not lower-case letters, digits and hyphens"),
            ("draft-7", "starts with `draft-`"),
            ("chat", "is the address of one of Pilot's own screens"),
            ("harbour", "is taken by another project"),
        ],
    )
    def test_the_draft_s_invalid_or_taken_slug_is_a_fault(
        self, slug: str, problem: str
    ) -> None:
        facts = _facts(document=DocumentKind.DRAFT)

        assert validate(parse(f"---\nslug: {slug}\n---\n"), facts) == [
            Fault(2, f"front matter: `slug: {slug}` {problem}")
        ]

    def test_the_draft_s_valid_slug_is_no_fault(self) -> None:
        facts = _facts(document=DocumentKind.DRAFT)

        assert _messages("---\nslug: crumb-2\n---\n", facts) == []

    def test_a_slug_outside_the_draft_is_not_read(self) -> None:
        assert _messages("---\nslug: Not A Slug\n---\n") == []

    @pytest.mark.parametrize(
        "document", [DocumentKind.OWN_ITEM, DocumentKind.REGISTERED_ITEM]
    )
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("", id="empty"),
            pytest.param("Prose.\n", id="prose"),
            pytest.param("```question id=Q1\n```\n", id="one-block"),
            pytest.param(
                "```question id=Q1\n```\n```question id=Q2\n```\n", id="two-blocks"
            ),
            pytest.param("---\nsummary: S\n---\nProse.\n", id="front-matter"),
        ],
    )
    def test_a_save_pilot_makes_of_any_shape_needs_a_title(
        self, document: DocumentKind, text: str
    ) -> None:
        assert validate(parse(text), _facts(document=document)) == [
            Fault(
                None,
                "the item has no title: give it `title` in the front matter or a first heading",
            )
        ]

    @pytest.mark.parametrize(
        "document", [DocumentKind.OWN_ITEM, DocumentKind.REGISTERED_ITEM]
    )
    @pytest.mark.parametrize(
        "text",
        [
            "---\ntitle: T\n---\n```question id=Q1\n```\n",
            "# T\n```question id=Q1\n```\n",
            "---\ntitle: T\n---\n",
            "Prose.\n\n## T\n",
        ],
    )
    def test_either_title_source_satisfies_the_rule(
        self, document: DocumentKind, text: str
    ) -> None:
        assert _messages(text, _facts(document=document)) == []

    @pytest.mark.parametrize(
        "document",
        [
            DocumentKind.DRAFT,
            DocumentKind.HANDBOOK,
            DocumentKind.OPENING,
            DocumentKind.WORKER_VERSION,
        ],
    )
    def test_no_other_document_needs_a_title(self, document: DocumentKind) -> None:
        assert _messages("```question id=Q1\n```\n", _facts(document=document)) == []

    def test_an_unknown_because_prints_the_reasons_in_their_order(self) -> None:
        facts = _facts(confirmation_reasons=("rider", "irreversible"))
        text = "```decision id=C1\ntype: confirmation\nproposal: Ship it\nbecause: hunch\n```\n"

        assert validate(parse(text), facts) == [
            Fault(
                4,
                "block C1: `because: hunch` is not a confirmation reason (rider,"
                " irreversible); the reasons are in `reference.json`",
            )
        ]

    def test_by_naming_no_handle_is_a_fault(self) -> None:
        assert _messages("```question id=Q1\nanswer: a\nby: carol\n```\n") == [
            "block Q1: `by: carol` names no handle"
        ]

    @pytest.mark.parametrize("to", ["plan", "build", "verify"])
    def test_a_written_to_naming_the_plan_or_a_task_in_it_is_no_fault(
        self, to: str
    ) -> None:
        assert (
            _messages(
                f"```question id=Q1\nanswer: deferred\nby: agent\nto: {to}\n```\n"
            )
            == []
        )

    @pytest.mark.parametrize("to", ["spike", "deploy"])
    def test_a_written_to_naming_a_removed_or_unknown_task_is_a_fault(
        self, to: str
    ) -> None:
        assert _messages(
            f"```question id=Q1\nanswer: deferred\nby: agent\nto: {to}\n```\n"
        ) == [f"block Q1: `to: {to}` names neither `plan` nor a task in the plan"]

    def test_a_to_carried_unchanged_is_not_checked_again(self) -> None:
        facts = _facts(published_to={"Q1": "spike"})

        assert (
            _messages(
                "```question id=Q1\nanswer: deferred\nby: ada\nto: spike\n```\n", facts
            )
            == []
        )

    def test_a_changed_to_is_checked(self) -> None:
        facts = _facts(published_to={"Q1": "build"})

        assert _messages(
            "```question id=Q1\nanswer: deferred\nby: agent\nto: spike\n```\n", facts
        ) == ["block Q1: `to: spike` names neither `plan` nor a task in the plan"]

    def test_a_to_carried_by_another_block_is_checked(self) -> None:
        facts = _facts(published_to={"Q2": "spike"})

        assert _messages(
            "```question id=Q1\nanswer: deferred\nby: agent\nto: spike\n```\n", facts
        ) == ["block Q1: `to: spike` names neither `plan` nor a task in the plan"]

    def test_a_to_without_deferred_is_faulted_once(self) -> None:
        assert _messages(
            "```question id=Q1\nanswer: a\nby: ada\nto: deploy\n```\n"
        ) == ["block Q1: `to` without `answer: deferred`"]


class TestValidateWithUnknownFacts:
    """A caller without the record, on the store's tree, knows neither the
    handles nor the removed tasks."""

    TEXT = (
        "---\nstep: deploy\nfor: carol\n---\n"
        "```question id=Q1\nproposal: x\nanswer: deferred\nby: carol\nto: deploy\n```\n"
        "```decision id=C1\ntype: confirmation\nproposal: Ship it\nbecause: hunch\n```\n"
    )
    STEP = "front matter: `step: deploy` names no task of the project"
    FOR = "front matter: `for: carol` names no handle"
    BY = "block Q1: `by: carol` names no handle"

    @pytest.mark.parametrize(
        ("unknown", "skipped"),
        [
            pytest.param({"handles": None}, {FOR, BY}, id="handles"),
            pytest.param({"removed_task_ids": None}, {STEP}, id="removed-tasks"),
            pytest.param(
                {"handles": None, "removed_task_ids": None},
                {STEP, FOR, BY},
                id="both",
            ),
        ],
    )
    def test_an_unknown_fact_skips_only_the_rules_resting_on_it(
        self, unknown: dict[str, None], skipped: set[str]
    ) -> None:
        known = _messages(self.TEXT, _facts(document=DocumentKind.OWN_ITEM))

        assert skipped <= set(known)
        assert _messages(
            self.TEXT, _facts(document=DocumentKind.OWN_ITEM, **unknown)
        ) == [message for message in known if message not in skipped]

    def test_every_other_rule_judges_as_with_the_facts(self) -> None:
        facts = _facts(
            document=DocumentKind.OWN_ITEM, handles=None, removed_task_ids=None
        )

        assert _messages(self.TEXT, facts) == [
            "block Q1: a question takes no `proposal`",
            "block Q1: `to: deploy` names neither `plan` nor a task in the plan",
            "block C1: `because: hunch` is not a confirmation reason (auto-pilot-off,"
            " rider, irreversible, product-hold, self-approval); the reasons are in"
            " `reference.json`",
            "the item has no title: give it `title` in the front matter"
            " or a first heading",
        ]

    def test_a_to_carried_unchanged_still_passes(self) -> None:
        facts = _facts(
            handles=None, removed_task_ids=None, published_to={"Q1": "spike"}
        )

        assert (
            _messages(
                "```question id=Q1\nanswer: deferred\nby: ada\nto: spike\n```\n",
                facts,
            )
            == []
        )


class TestSlugProblem:
    """The draft's slug rule, which Create project checks again on its own."""

    @pytest.mark.parametrize(
        ("slug", "problem"),
        [
            ("crumb-2", None),
            ("Crumb", "is not lower-case letters, digits and hyphens"),
            ("", "is not lower-case letters, digits and hyphens"),
            ("draft-7", "starts with `draft-`"),
            ("chat", "is the address of one of Pilot's own screens"),
            ("dashboard", "is the address of one of Pilot's own screens"),
            ("chat-2", None),
            ("dashboards", None),
            ("harbour", "is taken by another project"),
        ],
    )
    def test_a_slug_is_judged_as_the_draft_s_rule_judges_it(
        self, slug: str, problem: str | None
    ) -> None:
        assert slug_problem(slug, {"harbour"}) == problem
