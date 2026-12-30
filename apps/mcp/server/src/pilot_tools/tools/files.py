"""The tools on the projects' files, each project's in a folder of its own."""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.shared import PAGED, LimitHit, Offset, TotalCount, page_of

_LISTED = 100
_LISTED_MOST = 1000
_FOUND = 50
_FOUND_MOST = 200


class FileEntry(BaseModel):
    """A file or a folder of a folder."""

    model_config = PAGED

    path: str = Field(
        description=(
            "Its path from the root, which the other file tools take; a"
            " folder's ends with `/`"
        )
    )
    is_directory: bool = Field(description="Whether it is a folder")


class FileListing(BaseModel):
    """A page of what a folder holds."""

    model_config = PAGED

    files: list[FileEntry] = Field(description="Its folders first, then its files")
    total_count: TotalCount
    limit_hit: LimitHit


class FoundFiles(BaseModel):
    """A page of the files a glob matches."""

    model_config = PAGED

    pattern: str = Field(description="The glob that was matched")
    files: list[str] = Field(
        description="The matching files' paths from the root, in path order"
    )
    total_count: TotalCount
    limit_hit: LimitHit


class FileText(BaseModel):
    """A text file as it was read."""

    model_config = PAGED

    content: str = Field(
        description="The lines read, each under its number in the file: `N: line`"
    )
    sha256: str = Field(description="The hash of the whole file's bytes")
    total_count: int = Field(description="The count of the file's lines")
    limit_hit: bool = Field(
        description="Whether a range or a tail was cut at 2,000 lines or 128 KB"
    )
    line_cut: bool = Field(
        description="Whether the content is one line cut short, over 128 KB on its own"
    )


def register_files(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def list_files(
        ctx: ToolCall,
        path: Annotated[
            str,
            Field(
                description=(
                    "The folder's path from the root of the projects' files (e.g."
                    " `draft-7/items`). Default: the root."
                )
            ),
        ] = "",
        offset: Offset = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    f"Maximum entries to return. Default: {_LISTED}, max:"
                    f" {_LISTED_MOST} — a larger ask is clamped to the max."
                ),
            ),
        ] = _LISTED,
    ) -> FileListing:
        """List the files and folders in a folder of the projects Pilot
        manages, by its path from the root of their files: the root holds
        `reference.json` and the folder of every project, whatever its state,
        an archived one's included; a draft's and an adopted project's folder
        is `draft-<number>`. Folders come first, then files. Returns `{files: [{path,
        isDirectory}], totalCount, limitHit}`: every `path` runs from the
        root, so it passes straight to the other file tools, and a folder's
        ends with `/`; `totalCount` counts every entry and `limitHit` says
        whether more remain past this page (page on with `offset`). A path
        that is not a folder is a `not-a-directory` error, and one that starts
        with `/` or climbs above the root a `path-outside-projects` error."""
        folder = await apps.answer(ctx, lambda call: apps.projects.folder(call, path))
        page, more = page_of(folder.entries, offset, limit, _LISTED_MOST)
        return FileListing(
            files=[
                FileEntry(path=entry.path, is_directory=entry.is_folder)
                for entry in page
            ],
            total_count=len(folder.entries),
            limit_hit=more,
        )

    @server.tool()
    async def read_file(
        ctx: ToolCall,
        path: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The file's path from the root of the projects' files (e.g."
                    " `draft-7/timeline.json`): a project's folder, then the path in it;"
                    " or a link of Pilot's, for the file that holds what it names. A path"
                    " that starts with `/` or climbs above the root is a"
                    " `path-outside-projects` error."
                ),
            ),
        ],
        start_line: Annotated[
            int | None,
            Field(
                ge=1, description="1-based starting line. Omit to start from line 1."
            ),
        ] = None,
        end_line: Annotated[
            int | None,
            Field(
                ge=1,
                description=(
                    "1-based ending line (inclusive). Omit to read to end of file."
                ),
            ),
        ] = None,
        tail_lines: Annotated[
            int | None,
            Field(
                ge=1,
                description=(
                    "Read the last N lines of the file. Not with"
                    " `start_line`/`end_line`."
                ),
            ),
        ] = None,
    ) -> FileText:
        r"""Read a text file of the projects Pilot manages, by its path from
        the root of their files. Returns `{content, sha256, totalCount,
        limitHit, lineCut}`: `content` has the file's own line numbers
        prefixed (e.g. `"1: line\n2: line\n"`), 1-indexed; `sha256` is the
        hash of the whole file's bytes, whatever was read; `totalCount` counts
        the file's lines.

        A link of Pilot's, `https://<stage>/projects/<folder>/<path>`, given
        as `path` reads the file that holds what it names: the file
        `<folder>/<path>.md`; an item's file by the item's number, whichever
        folder it is in; a block's document; `<folder>/plan.json` for a plan
        task or a note; an attachment. A draft's folder in a link goes on
        naming its project after Create project. A link that names nothing is
        a `not-found` error, and one that names what no file holds, a project,
        an item with no file, a removed task, a struck note or an ask the
        draft dropped, a `not-a-file` error saying what it names.

        A read that names no range returns the whole file, however many lines,
        up to 128 KB; a larger file is a `file-too-large` error giving its
        line count.

        A line range (`start_line`..`end_line`) or a tail (`tail_lines`, the
        last N lines) reads a file of any size, and its answer holds at most
        2,000 lines and 128 KB of `content`. Past either limit it is cut there
        and `limitHit` is true: a range keeps its start, so page on from the
        line after the last one returned, and a tail keeps the file's end. A
        line over 128 KB on its own comes back cut, as the answer's only line,
        with `lineCut` true: its start for a range, its end for a tail.
        `tail_lines` together with a range is an error.

        A file that is not UTF-8 text, as an attachment may be, is a
        `not-text` error. A folder is a `not-a-file` error."""
        text = await apps.answer(
            ctx,
            lambda call: apps.projects.file_text(
                call,
                path,
                start_line=start_line,
                end_line=end_line,
                tail_lines=tail_lines,
            ),
        )
        return FileText(
            content="".join(
                f"{number}: {line}\n"
                for number, line in enumerate(text.lines, text.first_line)
            ),
            sha256=text.sha256,
            total_count=text.total_lines,
            limit_hit=text.cut,
            line_cut=text.line_cut,
        )

    @server.tool()
    async def find_files(
        ctx: ToolCall,
        path_pattern: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "Glob matched against the files' paths from the root of the"
                    " projects' files (e.g. `**/timeline.json`,"
                    " `draft-7/items/*.md`, `**/{project.md,plan.json}`). Supports"
                    " *, **, ?, {a,b}. A pattern that starts with `/`, where no"
                    " path does, is a `path-outside-projects` error."
                ),
            ),
        ],
        offset: Offset = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    f"Maximum files to return. Default: {_FOUND}, max:"
                    f" {_FOUND_MOST} — a larger ask is clamped to the max."
                ),
            ),
        ] = _FOUND,
    ) -> FoundFiles:
        """Find the files of the projects Pilot manages whose path matches a
        glob, the path taken from the root of their files. Use it to discover
        files by path or name; it does not search file contents. `*` matches
        any characters except `/`, `**` any path segments, `?` a single
        character, `{a,b}` either alternative (`*`, `**`, `?` work inside; no
        nesting). Other glob syntax (`[...]` classes, `\\` escapes, nested or
        unbalanced braces) is a `validation-error` naming it, not zero
        results. Returns `{pattern, files, totalCount, limitHit}`: `files` are
        the matching paths in path order, `totalCount` counts every match and
        `limitHit` says whether more remain past this page (page on with
        `offset`)."""
        found = await apps.answer(
            ctx, lambda call: apps.projects.matching_files(call, path_pattern)
        )
        page, more = page_of(found.paths, offset, limit, _FOUND_MOST)
        return FoundFiles(
            pattern=path_pattern,
            files=page,
            total_count=len(found.paths),
            limit_hit=more,
        )
