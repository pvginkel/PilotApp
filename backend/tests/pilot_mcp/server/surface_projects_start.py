"""`pilot-projects`' surface pinned with its words (F150.3 to F150.11):
`find_files`, `find_repositories`, `start_project` and `load_workflow_views`."""

from tests.pilot_mcp.server.fields import _ID

PROJECTS_START = {
    "find_files": (
        {
            "properties": {
                "path_pattern": {
                    "description": (
                        "Glob matched against the files' paths from the root of the"
                        " projects' files (e.g. `**/timeline.json`, `draft-7/items/*.md`,"
                        " `**/{project.md,plan.json}`). Supports *, **, ?, {a,b}. A pattern"
                        " that starts with `/`, where no path does, is a"
                        " `path-outside-projects` error."
                    ),
                    "minLength": 1,
                    "title": "Path Pattern",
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
                    "default": 50,
                    "description": (
                        "Maximum files to return. Default: 50, max: 200 — a larger ask is"
                        " clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "required": [
                "path_pattern",
            ],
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
                    "items": {
                        "type": "string",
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
                "pattern",
                "files",
                "totalCount",
                "limitHit",
            ],
            "title": "FoundFiles",
            "type": "object",
        },
        (
            "Find the files of the projects Pilot manages whose path matches a"
            " glob, the path taken from the root of their files. Use it to"
            " discover files by path or name; it does not search file contents."
            " `*` matches any characters except `/`, `**` any path segments, `?`"
            " a single character, `{a,b}` either alternative (`*`, `**`, `?`"
            " work inside; no nesting). Other glob syntax (`[...]` classes, `\\`"
            " escapes, nested or unbalanced braces) is a `validation-error`"
            " naming it, not zero results. Returns `{pattern, files, totalCount,"
            " limitHit}`: `files` are the matching paths in path order,"
            " `totalCount` counts every match and `limitHit` says whether more"
            " remain past this page (page on with `offset`)."
        ),
    ),
    "find_repositories": (
        {
            "properties": {
                "text": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "A text the repository's `owner/Name` holds, case-blind,"
                        " the slash included (e.g. `recipe`, `example/recipebox`)."
                        " Omit for every repository."
                    ),
                    "title": "Text",
                }
            },
            "title": "find_repositoriesArguments",
            "type": "object",
        },
        {
            "$defs": {
                "HolderGroup": {
                    "description": (
                        "The environments of one repository that hold the repository."
                    ),
                    "properties": {
                        "repo": {
                            "description": "Their own repository, `owner/Name`",
                            "title": "Repo",
                            "type": "string",
                        },
                        "own": {
                            "description": (
                                "Whether the repository they hold is their own"
                            ),
                            "title": "Own",
                            "type": "boolean",
                        },
                        "environments": {
                            "description": "In KubeCoder's order",
                            "items": {"$ref": "#/$defs/RepositoryHolder"},
                            "title": "Environments",
                            "type": "array",
                        },
                    },
                    "required": ["repo", "own", "environments"],
                    "title": "HolderGroup",
                    "type": "object",
                },
                "IndexedRepository": {
                    "description": (
                        "A repository an environment holds, its own or one it"
                        " clones beside it."
                    ),
                    "properties": {
                        "repo": {
                            "description": (
                                "`owner/Name`, in the case of the environment that"
                                " has it as its own, else of the first that holds"
                                " it; a URL that is not GitHub's, as written"
                            ),
                            "title": "Repo",
                            "type": "string",
                        },
                        "holders": {
                            "description": (
                                "The environments that hold it, by their own"
                                " repository: the group whose own it is first,"
                                " where it has one, then the others by"
                                " repository, case-blind"
                            ),
                            "items": {"$ref": "#/$defs/HolderGroup"},
                            "title": "Holders",
                            "type": "array",
                        },
                    },
                    "required": ["repo", "holders"],
                    "title": "IndexedRepository",
                    "type": "object",
                },
                "RepositoryHolder": {
                    "description": (
                        "An environment holding a repository, and its checkout of it."
                    ),
                    "properties": {
                        "env_id": {
                            "description": "Its id, which KubeCoder's tools take",
                            "title": "Env Id",
                            "type": "string",
                        },
                        "name": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its name; none where it has none",
                            "title": "Name",
                        },
                        "status": {
                            "description": (
                                "Its status in KubeCoder's words, one Pilot does"
                                " not know included"
                            ),
                            "title": "Status",
                            "type": "string",
                        },
                        "managed_by": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The client that manages it, such as `pilot`;"
                                " none where none does"
                            ),
                            "title": "Managed By",
                        },
                        "dir": {
                            "description": (
                                "The checkout's folder in it, an absolute path"
                            ),
                            "title": "Dir",
                            "type": "string",
                        },
                        "shared": {
                            "description": (
                                "Whether the clone is shared, one checkout for all"
                                " of a repository's environments"
                            ),
                            "title": "Shared",
                            "type": "boolean",
                        },
                    },
                    "required": [
                        "env_id",
                        "name",
                        "status",
                        "managed_by",
                        "dir",
                        "shared",
                    ],
                    "title": "RepositoryHolder",
                    "type": "object",
                },
            },
            "description": (
                "Where each repository of the fleet sits, read from KubeCoder now."
            ),
            "properties": {
                "repositories": {
                    "description": (
                        "By name, case-blind; none where a text matches nothing"
                    ),
                    "items": {"$ref": "#/$defs/IndexedRepository"},
                    "title": "Repositories",
                    "type": "array",
                },
                "unprojectable": {
                    "description": (
                        "The ids of the environments KubeCoder could not read: a"
                        " repository not answered may sit in one of them"
                    ),
                    "items": {"type": "string"},
                    "title": "Unprojectable",
                    "type": "array",
                },
            },
            "required": ["repositories", "unprojectable"],
            "title": "RepositoryIndex",
            "type": "object",
        },
        "Find where the fleet's repositories sit, in KubeCoder's environments:"
        " every repository an environment holds, its own or one its"
        " `.kubecoder/config.yaml` clones beside it, once by `owner/Name`,"
        " compared case-blind, in name order. Use it to learn which environments"
        " hold a repository and at which folder, rather than from memory: where"
        " to place work on it, or where to read it. Returns `{repositories,"
        " unprojectable}`: a repository's `holders` are the environments that"
        " hold it, grouped by their own repository, the group whose own it is"
        " first, its `own` true, then the others by name; each environment, in"
        " KubeCoder's order, has its `env_id`, its `name`, its `status` in"
        " KubeCoder's words, `managed_by`, the client that manages it, `dir`, the"
        " checkout's folder there, and `shared`, whether the clone is shared."
        " With `text`, the repositories whose `owner/Name` holds it, case-blind,"
        " each with all its holders; a text that matches nothing answers none."
        " `unprojectable` lists the ids of the environments KubeCoder could not"
        " read, in every answer: a repository not answered may sit in one of"
        " them. Each call reads KubeCoder's environments then and keeps nothing:"
        " a stopped environment is listed, a deleted one is gone. When KubeCoder"
        " does not answer, the call fails with the reason and nothing old is"
        " answered; a Pilot with no KubeCoder configured refuses the same way.",
    ),
    "start_project": (
        {
            "properties": {
                "brief": {
                    "description": (
                        "The project's brief, in your own words: what it is for"
                        " and what it is to do. Pilot reads it verbatim, as the"
                        " first message of the draft's chat"
                    ),
                    "pattern": "\\S",
                    "title": "Brief",
                    "type": "string",
                },
                "title": {
                    "anyOf": [
                        {"pattern": "^[^\\r\\n]*\\S[^\\r\\n]*$", "type": "string"},
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "A title for the draft, one line, which names the project"
                        " until Pilot writes its own. Omit to leave the draft"
                        " untitled"
                    ),
                    "title": "Title",
                },
                "for": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The handle of the person the project is started for, a"
                        " member of it from its start. Omit when it is for no one"
                        " person"
                    ),
                    "title": "For",
                },
                "autopilot": {
                    "default": False,
                    "description": (
                        "True to turn auto pilot on from the draft's start, so that"
                        " Pilot goes ahead where it would otherwise ask a member to"
                        " confirm; false, the default, leaves it off"
                    ),
                    "title": "Autopilot",
                    "type": "boolean",
                },
                "unattended": {
                    "default": False,
                    "description": (
                        "True to start the project unattended: Pilot creates,"
                        " finishes and archives it itself, and reaches its members"
                        " only with what needs them; false, the default, leaves"
                        " all three to a person"
                    ),
                    "title": "Unattended",
                    "type": "boolean",
                },
            },
            "required": ["brief"],
            "title": "start_projectArguments",
            "type": "object",
        },
        {
            "description": "The draft a call started.",
            "properties": {
                "id": _ID,
                "folder": {
                    "description": (
                        "Its folder, the first segment of its files' paths:"
                        " `draft-<number>` until Create project gives the project"
                        " its slug"
                    ),
                    "title": "Folder",
                    "type": "string",
                },
                "url": {
                    "description": "Its page in Pilot's app",
                    "title": "Url",
                    "type": "string",
                },
            },
            "required": ["id", "folder", "url"],
            "title": "StartedProject",
            "type": "object",
        },
        "Start a project Pilot manages, as a draft: Pilot takes `brief` as the"
        " first message of the draft's chat and writes the draft from it."
        " Attended, the default, Pilot asks in the draft what it still has to"
        " know, and a draft runs no work: a person reads it in Pilot's app,"
        " answers what it asks and presses Create project, and the project's"
        " Finish and Archive are theirs too. With `unattended`, Pilot carries the"
        " project through its lifecycle itself: it writes the draft from the"
        " brief alone and creates the project, finishes it once its plan is done"
        " and archives it with that Finish, its members reached only by the asks"
        " that need them. You fire and forget: no tool creates, finishes or"
        " archives a project. With `autopilot`, auto pilot is on from the draft's"
        " start. Its members are the person `for` names and every person who"
        " joins the projects started on their behalf; with neither, an attended"
        " draft has none and waits in Pilot's project list, and an unattended"
        " start is refused, nobody to reach: start it attended or name someone."
        " Answers `{id, folder, url}`: hold the draft by"
        " its `id`, which `get_project` takes, and read what Pilot wrote of it"
        " with `read_file`, at `<folder>/project.md`. A `for` that names no"
        " person is refused, as is every call while Pilot is updating, and"
        " nothing is started.",
    ),
    "load_workflow_views": (
        {
            "$defs": {
                "WorkflowRatio": {
                    "additionalProperties": False,
                    "description": "A ratio of the workflow's file.",
                    "properties": {
                        "key": {
                            "description": (
                                "The key your file names it by, which a view's state"
                                " names it by after `r:`: lower-case letters, digits"
                                " and underscores, a letter first, at most 60"
                                " characters; neither the key of a ratio built into the"
                                " dashboard nor one that begins `person_`"
                            ),
                            "maxLength": 60,
                            "pattern": "^[a-z][a-z0-9_]*$",
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": (
                                "Its name in the dashboard's list of ratios, one line"
                                " of at most 60 characters, which no other ratio of the"
                                " workflow's has"
                            ),
                            "maxLength": 60,
                            "pattern": "^[^\\r\\n]*\\S[^\\r\\n]*$",
                            "title": "Name",
                            "type": "string",
                        },
                        "numerator": {
                            "description": (
                                "The measure above the line, as a view's state writes"
                                " it after `m=` (e.g. `cost.sum`)"
                            ),
                            "minLength": 1,
                            "title": "Numerator",
                            "type": "string",
                        },
                        "denominator": {
                            "description": (
                                "The measure below the line, as a view's state writes"
                                " it after `m=` (e.g. `calls.count`)"
                            ),
                            "minLength": 1,
                            "title": "Denominator",
                            "type": "string",
                        },
                        "note": {
                            "anyOf": [
                                {"maxLength": 200, "pattern": "\\S", "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "A line shown with it, at most 200 characters; omit for"
                                " none"
                            ),
                            "title": "Note",
                        },
                    },
                    "required": ["key", "name", "numerator", "denominator"],
                    "title": "WorkflowRatio",
                    "type": "object",
                },
                "WorkflowView": {
                    "additionalProperties": False,
                    "description": "A view of the workflow's file.",
                    "properties": {
                        "key": {
                            "description": (
                                "The key your file names it by: lower-case letters,"
                                " digits and underscores, a letter first, at most 60"
                                " characters. Each load matches it to its view by it,"
                                " so that a view renamed keeps its stars"
                            ),
                            "maxLength": 60,
                            "pattern": "^[a-z][a-z0-9_]*$",
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": (
                                "Its name in the dashboard's list of views, one line of"
                                " at most 80 characters, which no other view of the"
                                " workflow's or of Pilot's own has"
                            ),
                            "maxLength": 80,
                            "pattern": "^[^\\r\\n]*\\S[^\\r\\n]*$",
                            "title": "Name",
                            "type": "string",
                        },
                        "state": {
                            "description": (
                                "The view, as the dashboard's address writes it after"
                                " `#dash/` (e.g. `t=qw&by=project&m=cost.sum`); it may"
                                " name a ratio of the same call by `r:<key>`"
                            ),
                            "minLength": 1,
                            "title": "State",
                            "type": "string",
                        },
                        "note": {
                            "anyOf": [
                                {"maxLength": 200, "pattern": "\\S", "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "A line shown with it, at most 200 characters; omit for"
                                " none"
                            ),
                            "title": "Note",
                        },
                    },
                    "required": ["key", "name", "state"],
                    "title": "WorkflowView",
                    "type": "object",
                },
            },
            "properties": {
                "views": {
                    "description": (
                        "Every view of the workflow's file, each key once, at most 200;"
                        " an empty list removes every view of the workflow's"
                    ),
                    "items": {"$ref": "#/$defs/WorkflowView"},
                    "maxItems": 200,
                    "title": "Views",
                    "type": "array",
                },
                "ratios": {
                    "description": (
                        "Every ratio of the workflow's file, each key once, at most"
                        " 200; an empty list removes every ratio of the workflow's"
                    ),
                    "items": {"$ref": "#/$defs/WorkflowRatio"},
                    "maxItems": 200,
                    "title": "Ratios",
                    "type": "array",
                },
            },
            "required": ["views", "ratios"],
            "title": "load_workflow_viewsArguments",
            "type": "object",
        },
        {
            "$defs": {
                "LoadCounts": {
                    "description": (
                        "What a load did to the workflow's views, or to its ratios."
                    ),
                    "properties": {
                        "added": {
                            "description": "How many it added",
                            "title": "Added",
                            "type": "integer",
                        },
                        "changed": {
                            "description": "How many it changed in place",
                            "title": "Changed",
                            "type": "integer",
                        },
                        "removed": {
                            "description": "How many it removed",
                            "title": "Removed",
                            "type": "integer",
                        },
                    },
                    "required": ["added", "changed", "removed"],
                    "title": "LoadCounts",
                    "type": "object",
                },
            },
            "description": "What a load of the workflow's views and ratios did.",
            "properties": {
                "views": {"$ref": "#/$defs/LoadCounts"},
                "ratios": {"$ref": "#/$defs/LoadCounts"},
                "notes": {
                    "description": (
                        "One for each part of a view's state left out, after the view"
                        " it is in: a quick filter or a ratio it names by a key that is"
                        " gone"
                    ),
                    "items": {"type": "string"},
                    "title": "Notes",
                    "type": "array",
                },
            },
            "required": ["views", "ratios", "notes"],
            "title": "LoadedWorkflow",
            "type": "object",
        },
        (
            "Load the workflow's views and ratios into the dashboard of what the"
            " projects Pilot manages cost, from the entries of the workflow's file,"
            " each under its key: after the call the workflow's views and ratios on the"
            " dashboard are those entries. A view or a ratio whose key the call holds"
            " is changed in place, a view keeping the stars people gave it; one whose"
            " key is new is added; one whose key the call no longer holds is removed, a"
            " view's stars with it. A view's `state` is the view as the dashboard's"
            " address writes it after `#dash/`, and may name a ratio of the same call"
            " by `r:<key>`; a ratio's `numerator` and `denominator` are measures as a"
            " view's state writes them after `m=`. Each is kept as the dashboard writes"
            " it. Every entry is checked before any is written, and a call with a fault"
            " anywhere is refused whole, every fault named with its entry, and changes"
            " nothing: a state or a measure the dashboard cannot read, a key or a name"
            " given twice, a view under the name of one of Pilot's own views, and a"
            " ratio under the key of one built into the dashboard or a key that begins"
            " `person_`, which a person's ratios take. Answers `{views, ratios,"
            " notes}`: how many views and how many ratios it added, changed and"
            " removed, and a note for each part of a view's state left out, a quick"
            " filter or a ratio it names that is gone."
        ),
    ),
}
