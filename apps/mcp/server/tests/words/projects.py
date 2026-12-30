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
}
