"""The tree's paths and the protocol's hash."""

import hashlib
import uuid
from datetime import UTC, datetime

from app.engine.paths import (
    attachment_path,
    folder,
    item_file,
    sha256_hex,
    slug_of,
    tree_path,
)
from app.models import Attachment, Project
from app.models.reference import AttachmentSource


class TestPaths:
    def test_a_draft_projects_folder_is_its_number(self) -> None:
        project = Project(number=7, slug=None)

        assert folder(project) == "draft-7"
        assert tree_path(project, "project.md") == "draft-7/project.md"

    def test_an_opened_projects_folder_is_its_slug_of(self) -> None:
        project = Project(number=7, slug="badge-colours")

        assert folder(project) == "badge-colours"
        assert tree_path(project, "items/12-x.md") == "badge-colours/items/12-x.md"

    def test_an_attachment_is_under_its_batch(self) -> None:
        attachment = Attachment(
            id=uuid.uuid4(),
            batch=3,
            filename="notes/survey.md",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        )

        assert attachment_path(attachment) == "attachments/3/notes/survey.md"

    def test_the_hash_is_of_the_utf8_bytes(self) -> None:
        text = "Groen — of blauw?\r\n"

        assert sha256_hex(text) == hashlib.sha256(text.encode("utf-8")).hexdigest()
        assert sha256_hex("") == (
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )

    def test_a_slug_is_the_names_ascii_words_lower_case_joined_by_hyphens(
        self,
    ) -> None:
        assert slug_of("Café — Which *tent* for Ostrava?", 60) == (
            "cafe-which-tent-for-ostrava"
        )
        assert slug_of("¿¡!", 60) == ""

    def test_a_long_slug_is_cut_at_a_hyphen(self) -> None:
        assert (
            slug_of("Who the tide tables are for, and how", 20) == "who-the-tide-tables"
        )
        assert slug_of("abcdefghijklmnopqrstuvwxyz", 10) == "abcdefghij"

    def test_an_items_file_takes_the_slug_of_its_name_at_most_60(self) -> None:
        name = "The store's update, its order and the promotion that follows it"

        assert item_file("items", 4, name) == (
            "items/4-the-store-s-update-its-order-and-the-promotion-that-follows.md"
        )
        assert item_file("inbox", 4, "!!") == "inbox/4.md"
