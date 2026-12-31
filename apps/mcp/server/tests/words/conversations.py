"""The words of the tools on the conversations with Pilot."""

from tests.words.fields import PROJECT

WHICH = {
    "description": (
        "The conversation's id, as `start_conversation` and `list_conversations`"
        " answer it"
    ),
    "format": "uuid",
    "title": "Conversation",
    "type": "string",
}

TEXT = {
    "description": "Your message, in your own words. Pilot reads it verbatim",
    "pattern": "\\S",
    "title": "Text",
    "type": "string",
}

ONE = {
    "properties": {"conversation": WHICH},
    "required": ["conversation"],
    "type": "object",
}

CONVERSATION = {
    "description": "A conversation with Pilot about a project, as it stands.",
    "properties": {
        "id": {
            "format": "uuid",
            "type": "string",
            "description": (
                "Its id, which the other conversation tools take as `conversation`"
            ),
            "title": "Id",
        },
        "project": {
            "format": "uuid",
            "type": "string",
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

NOT_YOURS = (
    " A conversation no id names is refused, and one that another environment"
    " opened is refused in the same words."
)

CONVERSATIONS = {
    "start_conversation": (
        {
            "properties": {"project": PROJECT, "text": TEXT},
            "required": ["project", "text"],
            "title": "start_conversationArguments",
            "type": "object",
        },
        CONVERSATION,
        "Open a conversation with Pilot about a project Pilot manages, by its id, its"
        " folder or a link, with your first message: Pilot reads `text` verbatim and"
        " answers it in a turn of its own, which runs on after the call returns: read"
        " its reply with `get_response`. On a finished project Pilot answers from what"
        " it reads and changes nothing. Answers the conversation as `get_conversation`"
        " does, `{id, project, environment, session, opened_at, closed_at, close_cause,"
        " turns, running}`, its first turn running: hold it by its `id`, which the"
        " other conversation tools take as `conversation`. It is your environment's: a"
        " later session there finds it with `list_conversations`, and no other"
        " environment's session reaches it. Several may be open on one project at once."
        " Refused, with nothing opened: a project no id, folder or link names, a draft,"
        " an archived project, a call whose entry for these tools sends no environment,"
        " and every call while Pilot is updating.",
    ),
    "send": (
        {
            "properties": {"conversation": WHICH, "text": TEXT},
            "required": ["conversation", "text"],
            "title": "sendArguments",
            "type": "object",
        },
        {
            "description": "The turn a message started.",
            "properties": {
                "turn": {
                    "description": "The turn's number in the conversation",
                    "title": "Turn",
                    "type": "integer",
                }
            },
            "required": ["turn"],
            "title": "SentMessage",
            "type": "object",
        },
        "Send your next message in a conversation with Pilot about a project"
        " Pilot manages, by the conversation's id: Pilot reads `text` verbatim, in"
        " a new turn. It answers at once with `{turn}`, the turn's number in the"
        " conversation, and the turn runs on: read its reply with `get_response`."
        " One message is in flight at a time"
        " and nothing is queued: while a turn of the conversation is in flight, a"
        " stopped one that has not ended yet included, the call is refused and"
        " nothing is sent. Refused the same way: a closed conversation, an"
        " archived project's, and every call while Pilot is updating. A message"
        " that could not be delivered is an error saying why." + NOT_YOURS,
    ),
    "get_response": (
        {
            "properties": {
                "conversation": WHICH,
                "wait_ms": {
                    "default": 900000,
                    "description": (
                        "How long to hold for the turn's end, in ms. Defaults to"
                        " 900000 (15 min), so one call usually returns the whole"
                        " turn, and is capped at 3600000 (60 min): a larger ask is"
                        " clamped down to the cap, never refused. 0 answers at"
                        " once."
                    ),
                    "minimum": 0,
                    "title": "Wait Ms",
                    "type": "integer",
                },
            },
            "required": ["conversation"],
            "title": "get_responseArguments",
            "type": "object",
        },
        {
            "description": (
                "Pilot's reply to your latest message in a conversation, as it stands."
            ),
            "properties": {
                "turn": {
                    "anyOf": [{"type": "integer"}, {"type": "null"}],
                    "description": (
                        "The number of the turn your message started, as `send`"
                        " answered it, 1 for the conversation's first; none while"
                        " `state` is `running`"
                    ),
                    "title": "Turn",
                },
                "state": {
                    "description": (
                        "`running` while the turn is in flight: the wait ran out"
                        " first, so call again. `done` once it has ended, `error`"
                        " when it failed, `interrupted` when it was stopped: by"
                        " `interrupt`, by a person, or by Pilot while it updated"
                    ),
                    "enum": ["running", "done", "error", "interrupted"],
                    "title": "State",
                    "type": "string",
                },
                "text": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "description": (
                        "Every message Pilot wrote in the turn, in order,"
                        " separated by `\\n\\n---\\n\\n`: the ones so far while"
                        " `running`. A turn that failed ends it with why, as a"
                        " section of its own. None when there is none"
                    ),
                    "title": "Text",
                },
            },
            "required": ["turn", "state", "text"],
            "title": "TurnResponse",
            "type": "object",
        },
        "Wait for Pilot's reply to your latest message in a conversation with"
        " Pilot about a project Pilot manages, by the conversation's id: the one"
        " way a reply comes back. It holds until the turn in flight ends or"
        " `wait_ms` runs out, whichever comes first, and answers at once when no"
        " turn is in flight. Returns `{turn, state, text}`: `state` is `done` when"
        " the turn ended, `error` when it failed, `interrupted` when it was"
        " stopped, and `running` when the wait ran out first: call again; `turn`"
        " is the number `send` answered for your message, 1 for the"
        " conversation's first, and none on `running`; `text` is every message"
        " Pilot wrote in the turn, in order, separated by `\\n\\n---\\n\\n`, and"
        " none when there is none. Several sections mean several messages; only"
        " `state` says the turn is over. On `running` it holds the messages so"
        " far, and a later call returns them all again. A turn that failed ends"
        " `text` with why, as a section of its own. Called again after the turn"
        " has ended, it answers the same reply, until your next `send`; a closed"
        " conversation answers its last. While it holds it reports progress twice"
        " a minute, which keeps a client that ends a silent call from ending it."
        + NOT_YOURS,
    ),
    "get_conversation": (
        {**ONE, "title": "get_conversationArguments"},
        CONVERSATION,
        "Read where a conversation with Pilot about a project Pilot manages"
        " stands, by the conversation's id. Returns `{id, project, environment,"
        " session, opened_at, closed_at, close_cause, turns, running}`: `project`"
        " is the project's id, `environment` and `session` the environment's id"
        " and the session's name that opened it; `closed_at` and `close_cause` are"
        " none while it is open; `turns` counts its turns so far, and `running`"
        " says whether one is in flight, when `send` is refused. It answers no"
        " message of the conversation: `get_response` does." + NOT_YOURS,
    ),
    "list_conversations": (
        {
            "properties": {
                "project": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The one project whose conversations to list, by its id, its"
                        " folder or a link, as `start_conversation` takes it. Omit"
                        " for every project's."
                    ),
                    "title": "Project",
                }
            },
            "title": "list_conversationsArguments",
            "type": "object",
        },
        {
            "$defs": {"Conversation": CONVERSATION},
            "description": "The conversations with Pilot a caller's environment opened.",
            "properties": {
                "conversations": {
                    "description": (
                        "A row per conversation, in the order they were opened"
                    ),
                    "items": {"$ref": "#/$defs/Conversation"},
                    "title": "Conversations",
                    "type": "array",
                }
            },
            "required": ["conversations"],
            "title": "Conversations",
            "type": "object",
        },
        "List the conversations with Pilot about the projects Pilot manages that"
        " your environment opened, open and closed, in the order they were opened:"
        " this session's and every earlier session's there, so that a later"
        " session finds its predecessor's. With `project`, those about that"
        " project alone. Returns `{conversations}`, each as `get_conversation`"
        " answers it. No other environment's conversation is listed, and a call"
        " whose entry for these tools sends no environment lists none. A `project`"
        " no id, folder or link names is refused.",
    ),
    "interrupt": (
        {**ONE, "title": "interruptArguments"},
        CONVERSATION,
        "Stop the turn in flight of a conversation with Pilot about a project"
        " Pilot manages, by the conversation's id: the turn ends where it is, and"
        " the conversation is kept for your next `send`. Answers the conversation"
        " as `get_conversation` does; its `running` stays true until the stopped"
        " turn has ended, and `send` is refused until then: `get_response` waits"
        " for that end, and answers the turn `interrupted`. With no turn in flight"
        " it changes nothing, on a closed conversation too." + NOT_YOURS,
    ),
    "end_conversation": (
        {**ONE, "title": "end_conversationArguments"},
        CONVERSATION,
        "Close a conversation with Pilot about a project Pilot manages, by the"
        " conversation's id: a turn in flight is stopped first, and the"
        " conversation takes no further message. Answers the conversation as"
        " `get_conversation` does, its `close_cause` `ended`. Ending one that is"
        " closed already succeeds and changes nothing: it stays closed as it was."
        + NOT_YOURS,
    ),
}
