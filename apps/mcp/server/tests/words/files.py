"""The words of the tools on the projects' files."""

from tests.words.fields import LIMIT_HIT, OFFSET, TOTAL_COUNT

FILES = {
    "list_files": (
        {
            "properties": {
                "path": {
                    "default": "",
                    "description": (
                        "The folder's path from the root of the projects' files (e.g."
                        " `draft-7/items`). Default: the root."
                    ),
                    "title": "Path",
                    "type": "string",
                },
                "offset": OFFSET,
                "limit": {
                    "default": 100,
                    "description": (
                        "Maximum entries to return. Default: 100, max: 1000 — a larger"
                        " ask is clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "title": "list_filesArguments",
            "type": "object",
        },
        {
            "$defs": {
                "FileEntry": {
                    "description": "A file or a folder of a folder.",
                    "properties": {
                        "path": {
                            "description": (
                                "Its path from the root, which the other file tools"
                                " take; a folder's ends with `/`"
                            ),
                            "title": "Path",
                            "type": "string",
                        },
                        "isDirectory": {
                            "description": "Whether it is a folder",
                            "title": "Isdirectory",
                            "type": "boolean",
                        },
                    },
                    "required": ["path", "isDirectory"],
                    "title": "FileEntry",
                    "type": "object",
                }
            },
            "description": "A page of what a folder holds.",
            "properties": {
                "files": {
                    "description": "Its folders first, then its files",
                    "items": {"$ref": "#/$defs/FileEntry"},
                    "title": "Files",
                    "type": "array",
                },
                "totalCount": TOTAL_COUNT,
                "limitHit": LIMIT_HIT,
            },
            "required": ["files", "totalCount", "limitHit"],
            "title": "FileListing",
            "type": "object",
        },
        "List the files and folders in a folder of the projects Pilot manages, by its"
        " path from the root of their files: the root holds `reference.json` and the"
        " folder of every project, whatever its state, an archived one's included; a"
        " draft's and an adopted project's folder is `draft-<number>`. Folders come"
        " first, then files. Returns `{files: [{path, isDirectory}], totalCount,"
        " limitHit}`: every `path` runs from the root, so it passes straight to the"
        " other file tools, and a folder's ends with `/`; `totalCount` counts every"
        " entry and `limitHit` says whether more remain past this page (page on with"
        " `offset`). A path that is not a folder is a `not-a-directory` error, and one"
        " that starts with `/` or climbs above the root a `path-outside-projects`"
        " error.",
    ),
    "read_file": (
        {
            "properties": {
                "path": {
                    "description": (
                        "The file's path from the root of the projects' files (e.g."
                        " `draft-7/timeline.json`): a project's folder, then the path"
                        " in it; or a link of Pilot's, for the file that holds what it"
                        " names. A path that starts with `/` or climbs above the root"
                        " is a `path-outside-projects` error."
                    ),
                    "minLength": 1,
                    "title": "Path",
                    "type": "string",
                },
                "start_line": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": "1-based starting line. Omit to start from line 1.",
                    "title": "Start Line",
                },
                "end_line": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "1-based ending line (inclusive). Omit to read to end of file."
                    ),
                    "title": "End Line",
                },
                "tail_lines": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "Read the last N lines of the file. Not with"
                        " `start_line`/`end_line`."
                    ),
                    "title": "Tail Lines",
                },
            },
            "required": ["path"],
            "title": "read_fileArguments",
            "type": "object",
        },
        {
            "description": "A text file as it was read.",
            "properties": {
                "content": {
                    "description": "The lines read, each under its number in the file: `N: line`",
                    "title": "Content",
                    "type": "string",
                },
                "sha256": {
                    "description": "The hash of the whole file's bytes",
                    "title": "Sha256",
                    "type": "string",
                },
                "totalCount": {
                    "description": "The count of the file's lines",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether a range or a tail was cut at 2,000 lines or 128 KB",
                    "title": "Limithit",
                    "type": "boolean",
                },
                "lineCut": {
                    "description": (
                        "Whether the content is one line cut short, over 128 KB on its"
                        " own"
                    ),
                    "title": "Linecut",
                    "type": "boolean",
                },
            },
            "required": ["content", "sha256", "totalCount", "limitHit", "lineCut"],
            "title": "FileText",
            "type": "object",
        },
        "Read a text file of the projects Pilot manages, by its path from the root of"
        " their files. Returns `{content, sha256, totalCount, limitHit, lineCut}`:"
        " `content` has the file's own line numbers prefixed (e.g. `\"1: line\\n2:"
        " line\\n\"`), 1-indexed; `sha256` is the hash of the whole file's bytes,"
        " whatever was read; `totalCount` counts the file's lines. A link of Pilot's,"
        " `https://<stage>/projects/<folder>/<path>`, given as `path` reads the file"
        " that holds what it names: the file `<folder>/<path>.md`; an item's file by"
        " the item's number, whichever folder it is in; a block's document;"
        " `<folder>/plan.json` for a plan task or a note; an attachment. A draft's"
        " folder in a link goes on naming its project after Create project. A link that"
        " names nothing is a `not-found` error, and one that names what no file holds,"
        " a project, an item with no file, a removed task, a struck note or an ask the"
        " draft dropped, a `not-a-file` error saying what it names. A read that names"
        " no range returns the whole file, however many lines, up to 128 KB; a larger"
        " file is a `file-too-large` error giving its line count. A line range"
        " (`start_line`..`end_line`) or a tail (`tail_lines`, the last N lines) reads a"
        " file of any size, and its answer holds at most 2,000 lines and 128 KB of"
        " `content`. Past either limit it is cut there and `limitHit` is true: a range"
        " keeps its start, so page on from the line after the last one returned, and a"
        " tail keeps the file's end. A line over 128 KB on its own comes back cut, as"
        " the answer's only line, with `lineCut` true: its start for a range, its end"
        " for a tail. `tail_lines` together with a range is an error. A file that is"
        " not UTF-8 text, as an attachment may be, is a `not-text` error. A folder is a"
        " `not-a-file` error.",
    ),
    "find_files": (
        {
            "properties": {
                "path_pattern": {
                    "description": (
                        "Glob matched against the files' paths from the root of the"
                        " projects' files (e.g. `**/timeline.json`,"
                        " `draft-7/items/*.md`, `**/{project.md,plan.json}`). Supports"
                        " *, **, ?, {a,b}. A pattern that starts with `/`, where no"
                        " path does, is a `path-outside-projects` error."
                    ),
                    "minLength": 1,
                    "title": "Path Pattern",
                    "type": "string",
                },
                "offset": OFFSET,
                "limit": {
                    "default": 50,
                    "description": (
                        "Maximum files to return. Default: 50, max: 200 — a larger ask"
                        " is clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "required": ["path_pattern"],
            "title": "find_filesArguments",
            "type": "object",
        },
        {
            "description": "A page of the files a glob matches.",
            "properties": {
                "pattern": {
                    "description": "The glob that was matched",
                    "title": "Pattern",
                    "type": "string",
                },
                "files": {
                    "description": "The matching files' paths from the root, in path order",
                    "items": {"type": "string"},
                    "title": "Files",
                    "type": "array",
                },
                "totalCount": TOTAL_COUNT,
                "limitHit": LIMIT_HIT,
            },
            "required": ["pattern", "files", "totalCount", "limitHit"],
            "title": "FoundFiles",
            "type": "object",
        },
        "Find the files of the projects Pilot manages whose path matches a glob, the"
        " path taken from the root of their files. Use it to discover files by path or"
        " name; it does not search file contents. `*` matches any characters except"
        " `/`, `**` any path segments, `?` a single character, `{a,b}` either"
        " alternative (`*`, `**`, `?` work inside; no nesting). Other glob syntax"
        " (`[...]` classes, `\\` escapes, nested or unbalanced braces) is a"
        " `validation-error` naming it, not zero results. Returns `{pattern, files,"
        " totalCount, limitHit}`: `files` are the matching paths in path order,"
        " `totalCount` counts every match and `limitHit` says whether more remain past"
        " this page (page on with `offset`).",
    ),
}
