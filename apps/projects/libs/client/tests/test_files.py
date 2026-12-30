"""The projects' files as an app reads them. Projects can be the newer of the two."""

from typing import Any

import pytest
from pydantic import ValidationError

from pilot_projects_client.files import (
    FileQuerySchema,
    FilesQuerySchema,
    FilesSchema,
    FileTextSchema,
    FolderQuerySchema,
    FolderSchema,
)

PALETTE: dict[str, Any] = {
    "lines": ["# The palette", "", "Navy or sky."],
    "first_line": 4,
    "total_lines": 6,
    "sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    "cut": False,
    "line_cut": False,
}


class TestWhatIsAnswered:
    def test_what_a_newer_projects_adds_leaves_the_rest_as_it_was(self) -> None:
        entry = {"path": "recipe-box/items/", "is_folder": True}

        assert FolderSchema.model_validate(
            {"entries": [{**entry, "legs": 4}], "of": 1}
        ) == FolderSchema.model_validate({"entries": [entry]})
        assert FilesSchema.model_validate({"paths": ["a.md"], "of": 1}).paths == [
            "a.md"
        ]
        assert FileTextSchema.model_validate(
            {**PALETTE, "legs": 4}
        ) == FileTextSchema.model_validate(PALETTE)

    def test_each_line_has_its_number_in_the_file(self) -> None:
        text = FileTextSchema.model_validate(PALETTE)

        assert list(enumerate(text.lines, text.first_line)) == [
            (4, "# The palette"),
            (5, ""),
            (6, "Navy or sky."),
        ]


class TestWhatIsAsked:
    def test_a_folder_is_the_root_unless_one_is_named(self) -> None:
        assert FolderQuerySchema().model_dump() == {"path": ""}

    def test_a_file_is_read_whole_unless_lines_are_asked_for(self) -> None:
        assert FileQuerySchema(path="a.md").model_dump(exclude_none=True) == {
            "path": "a.md"
        }

    @pytest.mark.parametrize(
        "asked",
        [
            {"path": ""},
            *(
                {"path": "a.md", name: 0}
                for name in ("start_line", "end_line", "tail_lines")
            ),
        ],
    )
    def test_a_file_has_a_path_and_its_lines_count_from_one(
        self, asked: dict[str, Any]
    ) -> None:
        with pytest.raises(ValidationError):
            FileQuerySchema(**asked)

    def test_a_pattern_is_given(self) -> None:
        with pytest.raises(ValidationError, match="pattern"):
            FilesQuerySchema(pattern="")
