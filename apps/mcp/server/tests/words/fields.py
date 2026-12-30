"""The fields that more than one tool has."""

ID = {
    "description": "Its id, which names it for good",
    "format": "uuid",
    "title": "Id",
    "type": "string",
}

FOLDER = {
    "description": (
        "Its folder, the first segment of its files' paths: `draft-<number>` for a draft"
        " and an adopted project, its slug once created"
    ),
    "title": "Folder",
    "type": "string",
}

NAME = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": "Its name; none while a draft has no title",
    "title": "Name",
}

STATE = {
    "description": (
        "`draft` until Create project, then `open`, and `finished` once finished;"
        " `adopted` for a project that stands for a group of slices run before Pilot,"
        " which is archived from its birth and never opened"
    ),
    "enum": ["draft", "open", "finished", "adopted"],
    "title": "State",
    "type": "string",
}

STATUS = {
    "anyOf": [
        {
            "enum": [
                "running",
                "waiting_on_you",
                "waiting_on_event",
                "done",
                "idle",
                "pausing",
                "paused",
            ],
            "type": "string",
        },
        {"type": "null"},
    ],
    "description": (
        "`paused`, or `pausing` while a turn of its work still runs; else `running` while"
        " Pilot or a work item of the project works, `waiting_on_you` while an open item"
        " waits on a member, `waiting_on_event` while it waits on a card or a time,"
        " `done` once every step of its plan is done, `idle` otherwise; none for a draft"
        " and a finished project"
    ),
    "title": "Status",
}
