"""A link of Pilot's composed, found in text and read back (F185.1, F185.2;
DB 694)."""

import uuid

from app.engine.permalinks import (
    Address,
    attachment_link_path,
    block_path,
    conversation_link,
    item_path,
    keys,
    links_in,
    note_path,
    on_stage,
    project_link,
    read,
    stage_link,
    task_path,
    with_slug,
)
from app.models import Project

STAGE = "https://pilot.example.com"


class TestComposing:
    def test_the_stages_address_is_what_a_projects_folder_goes_after(self) -> None:
        assert stage_link(STAGE) == "https://pilot.example.com/projects/"

    def test_a_projects_link_is_its_folder_under_the_stage(self) -> None:
        assert project_link(STAGE, Project(number=7, slug=None)) == (
            "https://pilot.example.com/projects/draft-7"
        )
        assert project_link(STAGE, Project(number=7, slug="tide-tables")) == (
            "https://pilot.example.com/projects/tide-tables"
        )

    def test_a_conversations_is_its_page_under_its_projects_by_its_id(self) -> None:
        conversation = uuid.UUID("5e0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10")

        assert (
            conversation_link(
                STAGE, Project(number=7, slug="tide-tables"), conversation
            )
            == f"https://pilot.example.com/projects/tide-tables/conversations/{conversation}"
        )

    def test_an_id_takes_the_slug_of_its_title_at_most_40(self) -> None:
        assert with_slug("t5", "Print the tide tables") == "t5-print-the-tide-tables"
        assert with_slug("D2", "Which font for the tide times, and at what size?") == (
            "D2-which-font-for-the-tide-times-and-at"
        )

    def test_an_id_whose_title_gives_no_slug_stands_alone(self) -> None:
        assert with_slug("n3", "¿?") == "n3"
        assert with_slug("n3", None) == "n3"

    def test_an_id_is_percent_encoded(self) -> None:
        assert with_slug("a b/c", "Spike") == "a%20b%2Fc-spike"

    def test_an_items_path_is_its_documents_file_without_md(self) -> None:
        assert item_path(4, "Card layout", "items/4-card-layout.md") == (
            "items/4-card-layout"
        )
        assert item_path(14, None, "inbox/14-close-out.md") == "inbox/14-close-out"

    def test_an_item_with_no_document_takes_the_path_items_would_give_it(
        self,
    ) -> None:
        title = "Run slice 033: the store's update, then its promotion on production"

        assert item_path(12, title, None) == (
            "items/12-run-slice-033-the-store-s-update-then-its-promotion-on"
        )
        assert item_path(12, None, None) == "items/12"

    def test_the_other_things_paths(self) -> None:
        assert block_path("items/4-card-layout", "D2", "Which font?") == (
            "items/4-card-layout/blocks/D2-which-font"
        )
        assert block_path("project", "D1", "Who the tables are for") == (
            "project/blocks/D1-who-the-tables-are-for"
        )
        assert task_path("t5", "Print the tide tables") == (
            "plan/t5-print-the-tide-tables"
        )
        assert note_path("n64", "The print shop needs PDF") == (
            "plan/notes/n64-the-print-shop-needs-pdf"
        )

    def test_an_attachments_path_keeps_its_folders_slashes(self) -> None:
        assert attachment_link_path(2, "charts/tide chart.pdf") == (
            "attachments/2/charts/tide%20chart.pdf"
        )


class TestReading:
    def test_a_link_on_the_stage_is_its_own(self) -> None:
        assert on_stage("https://pilot.example.com/projects/x/items/4", STAGE)
        assert on_stage("HTTPS://Pilot.Example.com/profile", STAGE)
        assert on_stage("https://pilot.example.com", STAGE)

    def test_another_sites_or_another_stages_link_is_not(self) -> None:
        assert not on_stage("https://pilot-dev.example.com/projects/x", STAGE)
        assert not on_stage("http://pilot.example.com/projects/x", STAGE)
        assert not on_stage("https://example.org/projects/x", STAGE)
        assert not on_stage("http://[unclosed/projects/x", STAGE)

    def test_a_stage_under_a_path_owns_that_path_alone(self) -> None:
        stage = "https://example.com/pilot"

        assert on_stage("https://example.com/pilot/projects/x", stage)
        assert not on_stage("https://example.com/pilots/projects/x", stage)
        assert read("https://example.com/pilot/projects/x/plan/t5", stage) == Address(
            "x", ("plan", "t5")
        )

    def test_a_link_reads_as_its_folder_and_its_decoded_segments(self) -> None:
        link = (
            "https://pilot.example.com/projects/tide-tables/attachments/2/"
            "charts/tide%20chart.pdf?x=1#top"
        )

        assert read(link, STAGE) == Address(
            "tide-tables", ("attachments", "2", "charts", "tide chart.pdf")
        )

    def test_the_projects_own_link_has_no_segments(self) -> None:
        assert read("https://pilot.example.com/projects/tide-tables/", STAGE) == (
            Address("tide-tables", ())
        )

    def test_a_link_that_names_no_folder_reads_as_none(self) -> None:
        assert read("https://pilot.example.com/projects/", STAGE) is None
        assert read("https://pilot.example.com/profile", STAGE) is None

    def test_a_projects_old_address_by_its_id_reads_as_its_folder(self) -> None:
        project_id = uuid.uuid4()

        assert read(f"{STAGE}/projects/{project_id}/items/{project_id}", STAGE) == (
            Address(str(project_id), ("items", str(project_id)))
        )


class TestLinksInText:
    def test_each_link_is_found_in_its_order_with_where_it_starts(self) -> None:
        text = "See https://a.example/x and http://b.example/y"

        assert links_in(text) == [
            (4, "https://a.example/x"),
            (28, "http://b.example/y"),
        ]

    def test_a_link_ends_at_a_space_a_bracket_or_a_quote(self) -> None:
        text = (
            "[the tent](https://a.example/items/4) <https://a.example/plan/t5>"
            ' "https://a.example/handbook"\nhttps://a.example/journal`'
        )

        assert [link for _, link in links_in(text)] == [
            "https://a.example/items/4",
            "https://a.example/plan/t5",
            "https://a.example/handbook",
            "https://a.example/journal",
        ]

    def test_the_stop_of_the_sentence_it_ends_and_its_marks_are_no_part_of_it(
        self,
    ) -> None:
        text = "Is it https://a.example/items/4? Yes: **https://a.example/items/5**."

        assert [link for _, link in links_in(text)] == [
            "https://a.example/items/4",
            "https://a.example/items/5",
        ]

    def test_text_with_no_link_has_none(self) -> None:
        assert links_in("items/271, t5 and n64 are no links") == []


class TestKeys:
    def test_the_ids_a_segment_may_hold_are_the_longest_first(self) -> None:
        assert keys("tvmaze-spike-check-it") == [
            "tvmaze-spike-check-it",
            "tvmaze-spike-check",
            "tvmaze-spike",
            "tvmaze",
        ]
        assert keys("D2") == ["D2"]
