"""The files of the projects, each project's in a folder of its own: a folder's entries,
the files that a pattern matches, and one file's text."""

from pydantic import BaseModel, Field

_FROM_THE_ROOT = (
    "from the root of the projects' files, as `recipe-box/items/3-the-palette.md` is, and"
    " never from `/`"
)


class FolderQuerySchema(BaseModel):
    """Which folder is asked for."""

    path: str = Field(
        default="",
        description=f"Its path {_FROM_THE_ROOT}; the root itself without one",
        examples=["recipe-box/items"],
    )


class EntrySchema(BaseModel):
    """A file or a folder that is in a folder."""

    path: str = Field(
        description=(
            f"Its path {_FROM_THE_ROOT}, by which the next call takes it. A folder's"
            " ends with `/`"
        ),
        examples=["recipe-box/items/"],
    )
    is_folder: bool = Field(description="Whether it is a folder")


class FolderSchema(BaseModel):
    """What a folder has in it, all of it."""

    entries: list[EntrySchema] = Field(
        description=(
            "Its folders and then its files, each in the order of their names, whatever"
            " their case"
        )
    )


class FilesQuerySchema(BaseModel):
    """Which files are asked for."""

    pattern: str = Field(
        min_length=1,
        description=(
            "A pattern that a file's path matches as a whole: `*` is any characters but"
            " `/`, `**` any folders, `?` one character, and `{a,b}` either of the two"
        ),
        examples=["**/timeline.json", "recipe-box/items/*.md"],
    )


class FilesSchema(BaseModel):
    """The files that match, all of them."""

    paths: list[str] = Field(
        description=(
            f"Each one's path {_FROM_THE_ROOT}, by which the next call takes it, in the"
            " order of the paths"
        ),
        examples=[["bike-log/timeline.json", "recipe-box/timeline.json"]],
    )


class FileQuerySchema(BaseModel):
    """Which file is asked for, and which lines of it: every one, those of a range, or the
    last."""

    path: str = Field(
        min_length=1,
        description=(
            f"Its path {_FROM_THE_ROOT}, or a link to a thing of a project, which names"
            " the file that has it"
        ),
        examples=[
            "recipe-box/timeline.json",
            "https://pilot.example.com/projects/recipe-box/items/3-the-palette",
        ],
    )
    start_line: int | None = Field(
        default=None,
        ge=1,
        description="The number of a range's first line, and the file's first without it",
        examples=[20],
    )
    end_line: int | None = Field(
        default=None,
        ge=1,
        description="The number of a range's last line, and the file's last without it",
        examples=[60],
    )
    tail_lines: int | None = Field(
        default=None,
        ge=1,
        description="How many of the file's last lines are asked for. Not beside a range",
        examples=[50],
    )


class FileTextSchema(BaseModel):
    """The lines of a file that were asked for.

    A whole file has at most 128 KB, and a longer one is refused. A range and the last
    lines are cut at 2,000 lines and at 128 KB, which are counted with each line's number,
    a colon, a space and a newline to it. A range keeps its start, and the last lines
    keep their end.
    """

    lines: list[str] = Field(
        description="Each as it stands in the file, without the newline that ends it",
        examples=[["# The palette", "", "Navy or sky."]],
    )
    first_line: int = Field(
        description=(
            "The number in the file of the first of them, from 1. Where there are none, it"
            " is where they would begin"
        ),
        examples=[1],
    )
    total_lines: int = Field(description="How many lines the file has", examples=[3])
    sha256: str = Field(
        description="The SHA-256 of the whole file, in hex",
        examples=["9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"],
    )
    cut: bool = Field(
        description="Whether there are fewer lines here than were asked for, by a limit"
    )
    line_cut: bool = Field(
        description=(
            "Whether the one line here is only a part of itself, since it is over 128 KB"
            " alone: its start, or its end where the last lines were asked for"
        )
    )
