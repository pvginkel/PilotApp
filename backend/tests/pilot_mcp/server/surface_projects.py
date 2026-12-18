"""`pilot-projects`' surface (F150.1 to F150.4), pinned with its words: each
tool's parameters, its result and its description, as a session anywhere in the
fleet reads them (F150.3 to F150.11, F150.16 to F150.23), its instructions, and
`list_projects` to `read_file`; the other tools' parts are the
`surface_projects_*` modules."""

from tests.pilot_mcp.server.fields import _FOLDER, _ID, _NAME, _PROJECT, _STATE, _STATUS
from tests.pilot_mcp.server.surface_projects_conversations import PROJECTS_CONVERSATIONS
from tests.pilot_mcp.server.surface_projects_data import PROJECTS_DATA
from tests.pilot_mcp.server.surface_projects_start import PROJECTS_START
from tests.pilot_mcp.server.surface_projects_view import PROJECTS_VIEW
from tests.pilot_mcp.server.surface_projects_work import PROJECTS_WORK

_PROJECTS_READ = {
    "list_projects": (
        {
            "properties": {
                "archived": {
                    "default": False,
                    "description": (
                        "True for the archived projects; false, the default, for"
                        " every other"
                    ),
                    "title": "Archived",
                    "type": "boolean",
                }
            },
            "title": "list_projectsArguments",
            "type": "object",
        },
        {
            "$defs": {
                "ListedProject": {
                    "description": "A project Pilot manages, as the list shows it.",
                    "properties": {
                        "id": _ID,
                        "folder": _FOLDER,
                        "name": _NAME,
                        "state": _STATE,
                        "status": _STATUS,
                    },
                    "required": ["id", "folder", "name", "state", "status"],
                    "title": "ListedProject",
                    "type": "object",
                }
            },
            "description": "The projects Pilot manages, of one list.",
            "properties": {
                "projects": {
                    "description": "A row per project, in the order they were started",
                    "items": {"$ref": "#/$defs/ListedProject"},
                    "title": "Projects",
                    "type": "array",
                }
            },
            "required": ["projects"],
            "title": "Projects",
            "type": "object",
        },
        "List the projects Pilot manages, drafts included, in the order they were"
        " started: each one's id, folder, name, state and status. Without"
        " `archived` it lists every project that is not archived; with it, the"
        " archived ones alone. A project's `id` or `folder` is what every other"
        " tool takes as `project`.",
    ),
    "get_project": (
        {
            "properties": {"project": _PROJECT},
            "required": ["project"],
            "title": "get_projectArguments",
            "type": "object",
        },
        {
            "$defs": {
                "PlanProgress": {
                    "description": "Where the project's plan stands.",
                    "properties": {
                        "done": {
                            "description": "The plan's steps done",
                            "title": "Done",
                            "type": "integer",
                        },
                        "total": {
                            "description": "The plan's steps",
                            "title": "Total",
                            "type": "integer",
                        },
                        "in_progress": {
                            "description": (
                                "The titles of the steps in progress, in the plan's"
                                " order"
                            ),
                            "items": {"type": "string"},
                            "title": "In Progress",
                            "type": "array",
                        },
                    },
                    "required": ["done", "total", "in_progress"],
                    "title": "PlanProgress",
                    "type": "object",
                },
                "RunningWork": {
                    "description": (
                        "A work item of the project that runs or waits to start."
                    ),
                    "properties": {
                        "seq": {
                            "description": "Its number among the project's items",
                            "title": "Seq",
                            "type": "integer",
                        },
                        "title": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its title",
                            "title": "Title",
                        },
                        "environment": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The name of the environment it runs in; none while"
                                " it waits to start"
                            ),
                            "title": "Environment",
                        },
                        "in_progress": {
                            "description": (
                                "The labels of the steps in progress its run"
                                " published, in its list's order"
                            ),
                            "items": {"type": "string"},
                            "title": "In Progress",
                            "type": "array",
                        },
                        "eta": {
                            "anyOf": [{"$ref": "#/$defs/Eta"}, {"type": "null"}],
                            "description": (
                                "The time it still takes, as its badge in Pilot's"
                                " app shows it; none where the app shows none, as no"
                                " tool estimates"
                            ),
                        },
                    },
                    "required": [
                        "seq",
                        "title",
                        "environment",
                        "in_progress",
                        "eta",
                    ],
                    "title": "RunningWork",
                    "type": "object",
                },
                "Eta": {
                    "description": (
                        "The time a work item still takes, as its badge in Pilot's"
                        " app shows it."
                    ),
                    "properties": {
                        "line": {
                            "description": (
                                "The badge in words: the time left, or that the step"
                                " runs longer than such work usually takes, or that"
                                " its run marks it as in trouble, after the time left"
                                " where the badge keeps it"
                            ),
                            "title": "Line",
                            "type": "string",
                        },
                        "kind": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The kind of the running step, as its run published"
                                " it, the first of several; none where it has none"
                            ),
                            "title": "Kind",
                        },
                    },
                    "required": ["line", "kind"],
                    "title": "Eta",
                    "type": "object",
                },
            },
            "description": "The head of a project Pilot manages.",
            "properties": {
                "id": _ID,
                "folder": _FOLDER,
                "name": _NAME,
                "state": _STATE,
                "archived": {
                    "description": "Whether it is archived",
                    "title": "Archived",
                    "type": "boolean",
                },
                "status": _STATUS,
                "autopilot": {
                    "description": (
                        "Whether auto pilot is on; on a finished project, whether it"
                        " was on at its finish"
                    ),
                    "title": "Autopilot",
                    "type": "boolean",
                },
                "unattended": {
                    "description": (
                        "Whether it is unattended: Pilot creates, finishes and"
                        " archives it itself; on a finished project, whether it was"
                        " at its finish"
                    ),
                    "title": "Unattended",
                    "type": "boolean",
                },
                "members": {
                    "description": "Its members' handles, in the order they joined",
                    "items": {"type": "string"},
                    "title": "Members",
                    "type": "array",
                },
                "progress": {"$ref": "#/$defs/PlanProgress"},
                "running_work": {
                    "description": (
                        "Its work items that run or wait to start, in their order"
                    ),
                    "items": {"$ref": "#/$defs/RunningWork"},
                    "title": "Running Work",
                    "type": "array",
                },
                "open_items": {
                    "description": (
                        "The count of its open items, `running_work` not counted"
                    ),
                    "title": "Open Items",
                    "type": "integer",
                },
                "url": {
                    "description": "Its page in Pilot's app",
                    "title": "Url",
                    "type": "string",
                },
            },
            "required": [
                "id",
                "folder",
                "name",
                "state",
                "archived",
                "status",
                "autopilot",
                "unattended",
                "members",
                "progress",
                "running_work",
                "open_items",
                "url",
            ],
            "title": "ProjectHead",
            "type": "object",
        },
        "Read the head of a project Pilot manages, by its id, its folder or a link: its"
        " state and status, whether auto pilot is on, whether it is unattended, Pilot"
        " creating, finishing and archiving it itself, both as they stood at its finish"
        " once it is finished, its members' handles, where its plan stands, its work"
        " items that run, each with its number, title and environment, its steps in"
        " progress and the time it still takes as Pilot's app shows it, the count of"
        " its open items and its page in Pilot's app. It answers no step or note of the"
        " plan and no file's content. A project no id, folder or link names is refused.",
    ),
    "list_items": (
        {
            "properties": {
                "project": _PROJECT,
                "open": {
                    "default": True,
                    "description": (
                        "True, the default, for the open items alone; false for every item,"
                        " the done ones included"
                    ),
                    "title": "Open",
                    "type": "boolean",
                },
                "kind": {
                    "anyOf": [
                        {
                            "enum": [
                                "opening",
                                "decision",
                                "confirmation",
                                "question",
                                "action",
                                "notice",
                                "document",
                                "review",
                                "archive_question",
                                "work",
                                "card_wait",
                                "timed_wait",
                                "debrief_notice",
                            ],
                            "type": "string",
                        },
                        {
                            "type": "null",
                        },
                    ],
                    "default": None,
                    "description": "The one kind of item to list. Omit for every kind.",
                    "title": "Kind",
                },
                "offset": {
                    "default": 0,
                    "description": "Results to skip for pagination. Default: 0.",
                    "minimum": 0,
                    "title": "Offset",
                    "type": "integer",
                },
                "limit": {
                    "default": 100,
                    "description": (
                        "Maximum items to return. Default: 100, max: 1000 — a larger ask is"
                        " clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "required": [
                "project",
            ],
            "title": "list_itemsArguments",
            "type": "object",
        },
        {
            "$defs": {
                "ListedItem": {
                    "description": (
                        "An item of a project; a field with nothing to say is left out."
                    ),
                    "properties": {
                        "seq": {
                            "description": "Its number among the project's items",
                            "title": "Seq",
                            "type": "integer",
                        },
                        "kind": {
                            "description": "Its kind, a code of `reference.json`'s `item_kinds`",
                            "title": "Kind",
                            "type": "string",
                        },
                        "title": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": "Its title",
                            "title": "Title",
                        },
                        "path": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": (
                                "Its file, a path `read_file` takes; left out for an item"
                                " with no file, a work item and a wait among them"
                            ),
                            "title": "Path",
                        },
                        "created_at": {
                            "description": "When it was added, in UTC",
                            "title": "Created At",
                            "type": "string",
                        },
                        "done_cause": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": (
                                "How it came to be done: `answered`, `marked`, `settled`,"
                                " `turn_ended`, `finished`, `cancelled` or `withdrawn`; left out"
                                " while it is open"
                            ),
                            "title": "Done Cause",
                        },
                        "for": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": (
                                "The handle of the person it is for; left out for one for no one"
                            ),
                            "title": "For",
                        },
                        "urgent": {
                            "default": False,
                            "description": "True for an urgent item; left out otherwise",
                            "title": "Urgent",
                            "type": "boolean",
                        },
                    },
                    "required": [
                        "seq",
                        "kind",
                        "created_at",
                    ],
                    "title": "ListedItem",
                    "type": "object",
                },
            },
            "description": "A page of a project's items.",
            "properties": {
                "items": {
                    "description": "A row per item, in the order they were added",
                    "items": {
                        "$ref": "#/$defs/ListedItem",
                    },
                    "title": "Items",
                    "type": "array",
                },
                "totalCount": {
                    "description": "The count of every entry, on any page",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether more remain past this page: page on with `offset`",
                    "title": "Limithit",
                    "type": "boolean",
                },
            },
            "required": [
                "items",
                "totalCount",
                "limitHit",
            ],
            "title": "Items",
            "type": "object",
        },
        (
            "List the items of a project Pilot manages, by its id, its folder or"
            " a link, in the order they were added: the index of its"
            " `timeline.json`. It lists the open items alone unless `open` is"
            " false. Returns `{items, totalCount, limitHit}`: an item has its"
            " `seq`, its number among the project's items, its `kind`, its"
            " `title`, its `path`, the file `read_file` takes, `created_at`,"
            " `done_cause`, `for` and `urgent`, and a field with nothing to say"
            " is left out: an open item has no `done_cause`, an item with no"
            " file no `path`. `totalCount` counts every item the call lists and"
            " `limitHit` says whether more remain past this page (page on with"
            " `offset`). A project no id, folder or link names is refused."
        ),
    ),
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
                "offset": {
                    "default": 0,
                    "description": "Results to skip for pagination. Default: 0.",
                    "minimum": 0,
                    "title": "Offset",
                    "type": "integer",
                },
                "limit": {
                    "default": 100,
                    "description": (
                        "Maximum entries to return. Default: 100, max: 1000 — a larger ask"
                        " is clamped to the max."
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
                                "Its path from the root, which the other file tools take; a"
                                " folder's ends with `/`"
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
                    "required": [
                        "path",
                        "isDirectory",
                    ],
                    "title": "FileEntry",
                    "type": "object",
                },
            },
            "description": "A page of what a folder holds.",
            "properties": {
                "files": {
                    "description": "Its folders first, then its files",
                    "items": {
                        "$ref": "#/$defs/FileEntry",
                    },
                    "title": "Files",
                    "type": "array",
                },
                "totalCount": {
                    "description": "The count of every entry, on any page",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether more remain past this page: page on with `offset`",
                    "title": "Limithit",
                    "type": "boolean",
                },
            },
            "required": [
                "files",
                "totalCount",
                "limitHit",
            ],
            "title": "FileListing",
            "type": "object",
        },
        (
            "List the files and folders in a folder of the projects Pilot"
            " manages, by its path from the root of their files: the root holds"
            " `reference.json` and the folder of every project, whatever its"
            " state, an archived one's included; a draft's and an adopted"
            " project's folder is `draft-<number>`. Folders come first, then"
            " files. Returns `{files: [{path,"
            " isDirectory}], totalCount, limitHit}`: every `path` runs from the"
            " root, so it passes straight to the other file tools, and a"
            " folder's ends with `/`; `totalCount` counts every entry and"
            " `limitHit` says whether more remain past this page (page on with"
            " `offset`). A path that is not a folder is a `not-a-directory`"
            " error, and one that starts with `/` or climbs above the root a"
            " `path-outside-projects` error."
        ),
    ),
    "read_file": (
        {
            "properties": {
                "path": {
                    "description": (
                        "The file's path from the root of the projects' files (e.g."
                        " `draft-7/timeline.json`): a project's folder, then the path in it;"
                        " or a link of Pilot's, for the file that holds what it names. A"
                        " path that starts with `/` or climbs above the root is a"
                        " `path-outside-projects` error."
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
                        {
                            "type": "null",
                        },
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
                        {
                            "type": "null",
                        },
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
                        {
                            "type": "null",
                        },
                    ],
                    "default": None,
                    "description": (
                        "Read the last N lines of the file. Not with"
                        " `start_line`/`end_line`."
                    ),
                    "title": "Tail Lines",
                },
            },
            "required": [
                "path",
            ],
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
                        "Whether the content is one line cut short, over 128 KB on its own"
                    ),
                    "title": "Linecut",
                    "type": "boolean",
                },
            },
            "required": [
                "content",
                "sha256",
                "totalCount",
                "limitHit",
                "lineCut",
            ],
            "title": "FileText",
            "type": "object",
        },
        (
            "Read a text file of the projects Pilot manages, by its path from"
            " the root of their files. Returns `{content, sha256, totalCount,"
            " limitHit, lineCut}`: `content` has the file's own line numbers"
            ' prefixed (e.g. `"1: line\\n2: line\\n"`), 1-indexed; `sha256` is the'
            " hash of the whole file's bytes, whatever was read; `totalCount`"
            " counts the file's lines. A link of Pilot's,"
            " `https://<stage>/projects/<folder>/<path>`, given as `path` reads the"
            " file that holds what it names: the file `<folder>/<path>.md`; an"
            " item's file by the item's number, whichever folder it is in; a"
            " block's document; `<folder>/plan.json` for a plan task or a note; an"
            " attachment. A draft's folder in a link goes on naming its project"
            " after Create project. A link that names nothing is a `not-found`"
            " error, and one that names what no file holds, a project, an item"
            " with no file, a removed task, a struck note or an ask the draft"
            " dropped, a `not-a-file` error saying what it names. A read that"
            " names no range returns the"
            " whole file, however many lines, up to 128 KB; a larger file is a"
            " `file-too-large` error giving its line count. A line range"
            " (`start_line`..`end_line`) or a tail (`tail_lines`, the last N"
            " lines) reads a file of any size, and its answer holds at most"
            " 2,000 lines and 128 KB of `content`. Past either limit it is cut"
            " there and `limitHit` is true: a range keeps its start, so page on"
            " from the line after the last one returned, and a tail keeps the"
            " file's end. A line over 128 KB on its own comes back cut, as the"
            " answer's only line, with `lineCut` true: its start for a range,"
            " its end for a tail. `tail_lines` together with a range is an"
            " error. A file that is not UTF-8 text, as an attachment may be, is"
            " a `not-text` error. A folder is a `not-a-file` error."
        ),
    ),
}


# Each tool: its parameters, its result and its description, the words as a
# session anywhere in the fleet reads them (F150.3 to F150.11, F150.16 to
# F150.23).
PROJECTS_SURFACE = {
    **_PROJECTS_READ,
    **PROJECTS_START,
    **PROJECTS_CONVERSATIONS,
    **PROJECTS_WORK,
    **PROJECTS_VIEW,
    **PROJECTS_DATA,
}


PROJECTS_INSTRUCTIONS = (
    "Pilot, the project manager, and its projects. These tools read a project"
    " Pilot manages, its documents and its items, what the projects' work cost"
    " and how it went, and the index of where each repository of the fleet"
    " sits, start a project, and talk to Pilot about one. Load the skill"
    " `kubecoder:pilot-usage` before you use them: it maps a project's files"
    " and says which of them answers which question. A link of"
    " Pilot's, `https://<stage>/projects/<folder>/<path>`, names a project by its"
    " folder and a thing of it by its path: hand it to any tool that asks for a"
    " project, and to `read_file` for the file that holds the thing."
)
