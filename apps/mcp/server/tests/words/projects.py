"""The words of the tools on the projects as a whole."""

from tests.words.fields import (
    ETA,
    FOLDER,
    ID,
    NAME,
    PROJECT,
    SEQ,
    SINCE,
    STATE,
    STATUS,
    URL,
    WHY,
)

PROJECTS = {
    "list_projects": (
        {
            "properties": {
                "archived": {
                    "default": False,
                    "description": (
                        "True for the archived projects; false, the default, for every"
                        " other"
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
                        "id": ID,
                        "folder": FOLDER,
                        "name": NAME,
                        "state": STATE,
                        "status": STATUS,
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
        " started: each one's id, folder, name, state and status. Without `archived` it"
        " lists every project that is not archived; with it, the archived ones alone. A"
        " project's `id` or `folder` is what every other tool takes as `project`.",
    ),
    "get_project": (
        {
            "properties": {"project": PROJECT},
            "required": ["project"],
            "title": "get_projectArguments",
            "type": "object",
        },
        {
            "$defs": {
                "Eta": ETA,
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
                    "description": "A work item of the project that runs or waits to start.",
                    "properties": {
                        "seq": SEQ,
                        "title": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its title",
                            "title": "Title",
                        },
                        "environment": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The name of the environment it runs in; none while it"
                                " waits to start"
                            ),
                            "title": "Environment",
                        },
                        "in_progress": {
                            "description": (
                                "The labels of the steps in progress its run published,"
                                " in its list's order"
                            ),
                            "items": {"type": "string"},
                            "title": "In Progress",
                            "type": "array",
                        },
                        "eta": {
                            "anyOf": [{"$ref": "#/$defs/Eta"}, {"type": "null"}],
                            "description": (
                                "The time it still takes, as its badge in Pilot's app"
                                " shows it; none where the app shows none, as no tool"
                                " estimates"
                            ),
                        },
                    },
                    "required": ["seq", "title", "environment", "in_progress", "eta"],
                    "title": "RunningWork",
                    "type": "object",
                },
                "StoppedWork": {
                    "description": "A work item of the project that was stopped or failed.",
                    "properties": {
                        "seq": SEQ,
                        "title": {
                            "description": "Its title",
                            "title": "Title",
                            "type": "string",
                        },
                        "environment": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The name of the environment it ran in; none where it"
                                " had none"
                            ),
                            "title": "Environment",
                        },
                        "state": {
                            "description": "Which of the two it is",
                            "enum": ["stopped", "failed"],
                            "title": "State",
                            "type": "string",
                        },
                        "since": SINCE,
                        "why": {"$ref": "#/$defs/Why"},
                    },
                    "required": [
                        "seq",
                        "title",
                        "environment",
                        "state",
                        "since",
                        "why",
                    ],
                    "title": "StoppedWork",
                    "type": "object",
                },
                "Why": WHY,
            },
            "description": "The head of a project Pilot manages.",
            "properties": {
                "id": ID,
                "folder": FOLDER,
                "name": NAME,
                "state": STATE,
                "archived": {
                    "description": "Whether it is archived",
                    "title": "Archived",
                    "type": "boolean",
                },
                "status": STATUS,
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
                        "Whether it is unattended: Pilot creates, finishes and archives"
                        " it itself; on a finished project, whether it was at its"
                        " finish"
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
                    "description": "Its work items that run or wait to start, in their order",
                    "items": {"$ref": "#/$defs/RunningWork"},
                    "title": "Running Work",
                    "type": "array",
                },
                "stopped_work": {
                    "description": (
                        "Its work items that were stopped or failed, in their order,"
                        " but for those Pilot carries on by itself"
                    ),
                    "items": {"$ref": "#/$defs/StoppedWork"},
                    "title": "Stopped Work",
                    "type": "array",
                },
                "open_items": {
                    "description": "The count of its open items, `running_work` not counted",
                    "title": "Open Items",
                    "type": "integer",
                },
                "url": URL,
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
                "stopped_work",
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
        " progress and the time it still takes as Pilot's app shows it, its work items"
        " that were stopped or failed, each with its number, title and environment,"
        " since when and why, the count of its open items and its page in Pilot's app."
        " It answers no step or note of the plan and no file's content. A project no"
        " id, folder or link names is refused.",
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
                "id": ID,
                "folder": {
                    "description": (
                        "Its folder, the first segment of its files' paths:"
                        " `draft-<number>` until Create project gives the project"
                        " its slug"
                    ),
                    "title": "Folder",
                    "type": "string",
                },
                "url": URL,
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
}
