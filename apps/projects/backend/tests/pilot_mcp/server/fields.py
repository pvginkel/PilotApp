"""The fields and helpers the pinned surfaces of Pilot's MCP server (F83) are
written from, `pilot-work`'s, `pilot-store`'s and `pilot-projects`'."""

from typing import Any

_PATH = {
    "description": "The document's absolute path in this environment, under `/work`",
    "minLength": 1,
    "title": "Path",
    "type": "string",
}


_MATERIAL = {
    "description": (
        "The file's or the folder's absolute path in this environment, under"
        " `/work`: a folder's every file under it"
    ),
    "minLength": 1,
    "title": "Path",
    "type": "string",
}


_TO = {
    "anyOf": [{"format": "uuid", "type": "string"}, {"type": "null"}],
    "default": None,
    "description": (
        "The id of the item the material backs, an item of your project: usually"
        " the id `register_document` answered. Without it, this session's own work"
        " item"
    ),
    "title": "To",
}


_UUID = {"format": "uuid", "type": "string"}


_STEP_STATE = {"enum": ["pending", "active", "done"], "type": "string"}


_PROGRESS = {
    "$defs": {
        "PublishedStep": {
            "description": "A step of your work item's list as it stands.",
            "properties": {
                "code": {
                    "description": "Your name for the step",
                    "title": "Code",
                    "type": "string",
                },
                "label": {
                    "description": "Its words on the tile",
                    "title": "Label",
                    "type": "string",
                },
                "state": {
                    **_STEP_STATE,
                    "description": "`pending`, `active` or `done`",
                    "title": "State",
                },
                "why": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": "Its line under the label; none where not given",
                    "title": "Why",
                },
            },
            "required": ["code", "label", "state"],
            "title": "PublishedStep",
            "type": "object",
        }
    },
    "description": "Your work item's list of steps as it stands.",
    "properties": {
        "steps": {
            "description": "Its steps, in order",
            "items": {"$ref": "#/$defs/PublishedStep"},
            "title": "Steps",
            "type": "array",
        }
    },
    "required": ["steps"],
    "title": "Progress",
    "type": "object",
}


_BLOCK = {
    "description": "The block's id, `<item id>/<local id>`",
    "pattern": r"^[0-9A-Fa-f-]{36}/\S+$",
    "title": "Block",
    "type": "string",
}


_ITEM = {"format": "uuid", "title": "Item", "type": "string"}


def _optional_text(title: str, description: str) -> dict[str, Any]:
    """An optional parameter of words, none or one character or more."""
    return {
        "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
        "default": None,
        "description": description,
        "title": title,
    }


_STANDING = {
    "description": "What the call did to the note or the alert standing in its place.",
    "properties": {
        "outcome": {
            "description": (
                "`written` where none stood, `replaced` where one stood, `withdrawn`"
                " where the call took it off"
            ),
            "enum": ["written", "replaced", "withdrawn"],
            "title": "Outcome",
            "type": "string",
        }
    },
    "required": ["outcome"],
    "title": "Standing",
    "type": "object",
}


_RECORDED = {
    "description": "What the call changed.",
    "properties": {
        "effect": {
            "description": (
                "Its effect line, `<verb> · <what>`, as it shows where the call ran"
            ),
            "title": "Effect",
            "type": "string",
        }
    },
    "required": ["effect"],
    "title": "Recorded",
    "type": "object",
}


def _optional(title: str, description: str, **string: Any) -> dict[str, Any]:
    return {
        "anyOf": [{**string, "type": "string"}, {"type": "null"}],
        "default": None,
        "description": description,
        "title": title,
    }


def _text_field(title: str, description: str) -> dict[str, Any]:
    return _optional(title, description, minLength=1)


def _optional_list(title: str, description: str) -> dict[str, Any]:
    return {
        "anyOf": [
            {"items": {"minLength": 1, "type": "string"}, "type": "array"},
            {"type": "null"},
        ],
        "default": None,
        "description": description,
        "title": title,
    }


_EFFECT = {
    "description": "Its effect line, `<verb> · <what>`, as it shows where the call ran",
    "title": "Effect",
    "type": "string",
}


_NEW_ITEM = {
    "additionalProperties": False,
    "description": "An item to add, in `timeline.json`'s shape.",
    "properties": {
        "kind": {
            "description": (
                "`decision`, `question`, `action`, `notice`, `document` or `review`"
                " for a prose item, `work` for a work item, `card_wait` or"
                " `timed_wait` for a wait"
            ),
            "enum": [
                "decision",
                "question",
                "action",
                "notice",
                "document",
                "review",
                "work",
                "card_wait",
                "timed_wait",
            ],
            "title": "Kind",
            "type": "string",
        },
        "title": _text_field(
            "Title",
            "The title it is born with in its file's front matter, where `markdown`"
            " gives none; a prose item without `markdown` needs it, and a work item"
            " and a wait, whose line shows it",
        ),
        "markdown": _text_field(
            "Markdown",
            "A short prose item's whole text, minted with it and parsed now: its own"
            " front-matter `title` stands, else `title` is written in",
        ),
        "step": _text_field(
            "Step",
            "The id of the plan's task it serves: a prose item's front matter where"
            " `markdown` gives none, a work item's brief",
        ),
        "urgent": {
            "default": False,
            "description": (
                "A prose item that is urgent: `urgent: true` in its front matter where"
                " `markdown` gives none"
            ),
            "title": "Urgent",
            "type": "boolean",
        },
        "for": _text_field(
            "For",
            "The handle of the person a prose item is for, in its front matter where"
            " `markdown` gives none",
        ),
        "summary": _text_field(
            "Summary",
            "A prose item's summary, in its front matter where `markdown` gives none",
        ),
        "attachments": {
            "description": (
                "What it carries, hung on it in this order: an attachment already"
                " made, by its id, or material copied in now as `attach_file` copies"
                " it, `<environment>:<path>`"
            ),
            "items": {
                "pattern": r"^([0-9A-Fa-f-]{36}|[^:\s/]+:/.*)$",
                "type": "string",
            },
            "title": "Attachments",
            "type": "array",
        },
        "repo": _optional(
            "Repo",
            "A work item's repository, `owner/Name`: Pilot makes its environment from"
            " it; a work item names this or `environment`, never both, or, with"
            " `replaces`, neither, to take the placement of the one it replaces",
            pattern=r"^[^/\s]+/[^/\s]+$",
        ),
        "environment": _optional(
            "Environment",
            "The id of the environment a work item is placed in, in place of `repo`:"
            " it runs there, the environment as it stands",
            pattern=r"^[^:\s/]+$",
        ),
        "cwd": _text_field(
            "Cwd",
            "A work item's working directory in its environment, a checkout under"
            " `/work`: the repository's own, `/work/<Name>`, or one its manifest"
            " checks out beside it; needed but with `replaces`, which takes the"
            " replaced one's where you give none",
        ),
        "brief": _text_field(
            "Brief",
            "A work item's brief, its first turn, yours; Pilot appends the plan task"
            " it serves, the switch and the project's handbook",
        ),
        "agent": _text_field("Agent", "A work item's agent, where given"),
        "model": _text_field(
            "Model",
            "A work item's model, where given; with `replaces`, the replaced one's"
            " where you give none",
        ),
        "reasoning_effort": _text_field(
            "Reasoning Effort",
            "A work item's reasoning effort, where given; with `replaces`, the"
            " replaced one's where you give none",
        ),
        "claims": {
            "description": (
                "The actions of workers' documents or of items you added that a"
                " work item does and you claimed, by their blocks' ids, `<item"
                " id>/<local id>`: each block's line names this work item, and the"
                " job after its turn names them for their `done`"
            ),
            "items": {"pattern": r"^[0-9A-Fa-f-]{36}/\S+$", "type": "string"},
            "title": "Claims",
            "type": "array",
        },
        "cards": _optional_list(
            "Cards",
            "A card wait's cards, one or more ticket ids, each named once: it fires"
            " whenever one of them enters one of `states`",
        ),
        "states": _optional_list(
            "States",
            "A card wait's states, one or more of the tracker's names, each named"
            " once, matched whatever their case: list the states that derail the"
            " wait beside the one you hope for, since nothing else fires it",
        ),
        "due_at": _optional(
            "Due At",
            "A timed wait's due time, with its offset, ahead of now: it fires once"
            " when it comes",
            format="date-time",
        ),
        "researches": {
            "description": (
                "The blocks of workers' documents you left unanswered while a work"
                " item checks a fact their answers rest on, by their ids, `<item"
                " id>/<local id>`: each block's line names this work item, and the"
                " job after its turn names them for you to route"
            ),
            "items": {"pattern": r"^[0-9A-Fa-f-]{36}/\S+$", "type": "string"},
            "title": "Researches",
            "type": "array",
        },
        "replaces": {
            "anyOf": [_UUID, {"type": "null"}],
            "default": None,
            "description": (
                "The id of the work item a work item replaces, of your project: it"
                " is closed for good in the same call, before the new one starts, as"
                " `stop_work` with `reason` closes it. The new one takes from it each"
                " of `cwd`, `model` and `reasoning_effort` you leave out, and its"
                " placement, its `repo` or its `environment`, where you name"
                " neither; its `agent` is never taken"
            ),
            "title": "Replaces",
        },
        "reason": _text_field(
            "Reason",
            "With `replaces`, which needs it: why the work item replaced is closed"
            " for good, in a line its done line carries",
        ),
    },
    "required": ["kind"],
    "title": "NewItem",
    "type": "object",
}


_PROJECT = {
    "description": (
        "The project's id, its folder or a link: the folder is `draft-<number>`"
        " while it is a draft, its slug once it is created; a link of Pilot's,"
        " `https://<stage>/projects/<folder>/…`, to the project or to any thing"
        " of it, names it by its folder. A draft's folder goes on naming the"
        " project after Create project, which gives it its slug, given alone or"
        " in a link; a file's path takes the slug from then"
    ),
    "minLength": 1,
    "title": "Project",
    "type": "string",
}


_ID = {
    **_UUID,
    "description": "Its id, which names it for good",
    "title": "Id",
}


_FOLDER = {
    "description": (
        "Its folder, the first segment of its files' paths: `draft-<number>` for"
        " a draft and an adopted project, its slug once created"
    ),
    "title": "Folder",
    "type": "string",
}


_NAME = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": "Its name; none while a draft has no title",
    "title": "Name",
}


_STATE = {
    "description": (
        "`draft` until Create project, then `open`, and `finished` once finished;"
        " `adopted` for a project that stands for a group of slices run before"
        " Pilot, which is archived from its birth and never opened"
    ),
    "enum": ["draft", "open", "finished", "adopted"],
    "title": "State",
    "type": "string",
}


_STATUS = {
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
        "`paused`, or `pausing` while a turn of its work still runs; else"
        " `running` while Pilot or a work item of the project works,"
        " `waiting_on_you` while an open item waits on a member,"
        " `waiting_on_event` while it waits on a card or a time, `done` once every"
        " step of its plan is done, `idle` otherwise; none for a draft and a"
        " finished project"
    ),
    "title": "Status",
}


_CONVERSATION_REF = {
    "description": (
        "The conversation's id, as `start_conversation` and `list_conversations`"
        " answer it"
    ),
    "format": "uuid",
    "title": "Conversation",
    "type": "string",
}


_MESSAGE_TEXT = {
    "description": "Your message, in your own words. Pilot reads it verbatim",
    "pattern": "\\S",
    "title": "Text",
    "type": "string",
}


_ONE_CONVERSATION = {
    "properties": {"conversation": _CONVERSATION_REF},
    "required": ["conversation"],
    "type": "object",
}


# A conversation as every tool but `send` answers it (F150.10, F150.11).
_CONVERSATION = {
    "description": "A conversation with Pilot about a project, as it stands.",
    "properties": {
        "id": {
            **_UUID,
            "description": (
                "Its id, which the other conversation tools take as `conversation`"
            ),
            "title": "Id",
        },
        "project": {
            **_UUID,
            "description": (
                "The id of the project it is about, which `get_project` takes"
            ),
            "title": "Project",
        },
        "environment": {
            "description": "The id of the environment whose session opened it",
            "title": "Environment",
            "type": "string",
        },
        "session": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": (
                "The name of the session that opened it; none where it gave none"
            ),
            "title": "Session",
        },
        "opened_at": {
            "description": "When it was opened, in UTC",
            "title": "Opened At",
            "type": "string",
        },
        "closed_at": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "When it was closed, in UTC; none while it is open",
            "title": "Closed At",
        },
        "close_cause": {
            "anyOf": [
                {
                    "enum": ["ended", "timeout", "finished", "reopened", "archived"],
                    "type": "string",
                },
                {"type": "null"},
            ],
            "description": (
                "Why it was closed: `ended` by `end_conversation`, `timeout` by"
                " Pilot once it stood quiet for some time after its last turn,"
                " `finished`, `reopened` or `archived` when its project was; none"
                " while it is open"
            ),
            "title": "Close Cause",
        },
        "turns": {
            "description": "The count of its turns so far",
            "title": "Turns",
            "type": "integer",
        },
        "running": {
            "description": (
                "Whether a turn of it is in flight, a stopped one that has not"
                " ended yet included: `send` is refused while one is"
            ),
            "title": "Running",
            "type": "boolean",
        },
    },
    "required": [
        "id",
        "project",
        "environment",
        "session",
        "opened_at",
        "closed_at",
        "close_cause",
        "turns",
        "running",
    ],
    "title": "Conversation",
    "type": "object",
}


_NOT_YOURS = (
    " A conversation no id names is refused, and one that another environment"
    " opened is refused in the same words."
)


_TOKEN = {
    "description": (
        "As its token, `<dimension>:<key>`, which `read_work`,"
        " `read_view`'s `things` and a view's focus take"
    ),
    "title": "Token",
    "type": "string",
}


_ITS_NAME = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": "Its name; none where it has none",
    "title": "Name",
}


_AS_OF = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": (
        "When Pilot last gathered the fleet's transcripts, with its"
        " offset: how fresh the figures of their calls are; none before"
        " the first time"
    ),
    "title": "As Of",
}


_CUT = {
    "description": (
        "What the answer left out to stay within 16 KB, in the order it"
        " was cut, each list from its last entry"
    ),
    "items": {"type": "string"},
    "title": "Cut",
    "type": "array",
}


_OPEN = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": "The path of its page in Pilot's app; none where it has none",
    "title": "Open",
}


_GROUP = {
    "description": (
        "`part`, a part of the work; `attribute`; `time`; or `order`, a"
        " part along an order"
    ),
    "enum": ["part", "attribute", "time", "order"],
    "title": "Group",
    "type": "string",
}


_OF_PROJECT = {
    "anyOf": [{"$ref": "#/$defs/Named"}, {"type": "null"}],
    "description": "The project it is of; none where it is of none",
}


_NAMED = {
    "description": "A thing or a value, by its token and its name.",
    "properties": {
        "token": _TOKEN,
        "label": {"description": "Its name", "title": "Label", "type": "string"},
    },
    "required": ["token", "label"],
    "title": "Named",
    "type": "object",
}


_BASELINE = {
    "description": "What a figure is set against: its peers' median, quartiles and count.",
    "properties": {
        "median": {
            "description": "The peers' median, the one the dashboard draws",
            "title": "Median",
            "type": "number",
        },
        "first": {
            "description": "The peers' first quartile",
            "title": "First",
            "type": "number",
        },
        "third": {
            "description": "The peers' third quartile",
            "title": "Third",
            "type": "number",
        },
        "count": {
            "description": "How many the peers are",
            "title": "Count",
            "type": "integer",
        },
        "over": {
            "description": (
                "What the peers are, in words, as `3 ended Pilot sessions`: the"
                " ended things of its kind, and of its role where it has one,"
                " never the thing itself, one still running or the row of none"
            ),
            "title": "Over",
            "type": "string",
        },
    },
    "required": ["median", "first", "third", "count", "over"],
    "title": "Baseline",
    "type": "object",
}


_VIEW_BY = {
    "description": "A dimension, by its key, its label and its group.",
    "properties": {
        "key": {
            "description": "What a view's state names it by",
            "title": "Key",
            "type": "string",
        },
        "label": {"description": "Its label", "title": "Label", "type": "string"},
        "group": _GROUP,
    },
    "required": ["key", "label", "group"],
    "title": "ViewBy",
    "type": "object",
}
