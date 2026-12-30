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

PROJECT = {
    "description": (
        "The project's id, its folder or a link: the folder is `draft-<number>` while"
        " it is a draft, its slug once it is created; a link of Pilot's,"
        " `https://<stage>/projects/<folder>/…`, to the project or to any thing of it,"
        " names it by its folder. A draft's folder goes on naming the project after"
        " Create project, which gives it its slug, given alone or in a link; a file's"
        " path takes the slug from then"
    ),
    "minLength": 1,
    "title": "Project",
    "type": "string",
}

OFFSET = {
    "default": 0,
    "description": "Results to skip for pagination. Default: 0.",
    "minimum": 0,
    "title": "Offset",
    "type": "integer",
}

TOTAL_COUNT = {
    "description": "The count of every entry, on any page",
    "title": "Totalcount",
    "type": "integer",
}

LIMIT_HIT = {
    "description": "Whether more remain past this page: page on with `offset`",
    "title": "Limithit",
    "type": "boolean",
}

SEQ = {
    "description": "Its number among the project's items",
    "title": "Seq",
    "type": "integer",
}

URL = {
    "description": "Its page in Pilot's app",
    "title": "Url",
    "type": "string",
}

SINCE = {
    "description": "Since when it is in that state, in UTC",
    "title": "Since",
    "type": "string",
}

ETA = {
    "description": "The time a work item still takes, as its badge in Pilot's app shows it.",
    "properties": {
        "line": {
            "description": (
                "The badge in words: the time left, or that the step runs longer than"
                " such work usually takes, or that its run marks it as in trouble,"
                " after the time left where the badge keeps it"
            ),
            "title": "Line",
            "type": "string",
        },
        "kind": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": (
                "The kind of the running step, as its run published it, the first of"
                " several; none where it has none"
            ),
            "title": "Kind",
        },
    },
    "required": ["line", "kind"],
    "title": "Eta",
    "type": "object",
}

WHY = {
    "description": "Why a work item stands as it does; a field with nothing to say is left out.",
    "properties": {
        "code": {
            "description": (
                "While it is `queued`: `slot`, as many work items run as may at once;"
                " `queue`, another job of its project goes first; or `conversation`,"
                " another run on its conversation has to end first. While it is `held`:"
                " `paused`, its project is; `week_halt` or `five_hour_halt`, Pilot's"
                " own halt near a usage limit; `usage_limit`, a limit that cut its run"
                " off; `store_update`, an update of Pilot; `controller_unreachable`,"
                " KubeCoder does not answer; or `waiting_for_pilot`, nothing else keeps"
                " it. Once it is `stopped`: `stopped_by_person`; `stopped_by_pilot`;"
                " `interrupted_outside_pilot`, by nobody Pilot knows of; what became of"
                " its environment, `environment_stopped`, `environment_deleting`,"
                " `environment_gone` or `environment_error`; or `week_halt`,"
                " `five_hour_halt`, `usage_limit` or `store_update`. Once it `failed`:"
                " `error`. Once it is `done`: `turn_ended`, its run is over;"
                " `cancelled`, it was closed for good or another job took its place;"
                " `finished`, with its project; or `withdrawn`, before it began"
            ),
            "title": "Code",
            "type": "string",
        },
        "running": {
            "anyOf": [{"type": "integer"}, {"type": "null"}],
            "default": None,
            "description": "How many work items run, beside `slot`",
            "title": "Running",
        },
        "by": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "default": None,
            "description": (
                "The handle of who stopped or closed it, where somebody did; Pilot's is"
                " `agent`"
            ),
            "title": "By",
        },
        "error": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "default": None,
            "description": "What it failed on, in its run's own words",
            "title": "Error",
        },
    },
    "required": ["code"],
    "title": "Why",
    "type": "object",
}
