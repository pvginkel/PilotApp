"""`pilot-projects`' surface pinned with its words (F150.3 to F150.11, F150.16
to F150.23): a conversation's tools, `start_conversation` to `end_conversation`,
and `find_work`."""

from tests.pilot_mcp.server.fields import (
    _AS_OF,
    _CONVERSATION,
    _CONVERSATION_REF,
    _CUT,
    _ITS_NAME,
    _MESSAGE_TEXT,
    _NAMED,
    _NOT_YOURS,
    _OF_PROJECT,
    _ONE_CONVERSATION,
    _OPEN,
    _PROJECT,
    _TOKEN,
)

PROJECTS_CONVERSATIONS = {
    "start_conversation": (
        {
            "properties": {"project": _PROJECT, "text": _MESSAGE_TEXT},
            "required": ["project", "text"],
            "title": "start_conversationArguments",
            "type": "object",
        },
        _CONVERSATION,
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
            "properties": {"conversation": _CONVERSATION_REF, "text": _MESSAGE_TEXT},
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
        " that could not be delivered is an error saying why." + _NOT_YOURS,
    ),
    "get_response": (
        {
            "properties": {
                "conversation": _CONVERSATION_REF,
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
        + _NOT_YOURS,
    ),
    "get_conversation": (
        {**_ONE_CONVERSATION, "title": "get_conversationArguments"},
        _CONVERSATION,
        "Read where a conversation with Pilot about a project Pilot manages"
        " stands, by the conversation's id. Returns `{id, project, environment,"
        " session, opened_at, closed_at, close_cause, turns, running}`: `project`"
        " is the project's id, `environment` and `session` the environment's id"
        " and the session's name that opened it; `closed_at` and `close_cause` are"
        " none while it is open; `turns` counts its turns so far, and `running`"
        " says whether one is in flight, when `send` is refused. It answers no"
        " message of the conversation: `get_response` does." + _NOT_YOURS,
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
            "$defs": {"Conversation": _CONVERSATION},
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
        {**_ONE_CONVERSATION, "title": "interruptArguments"},
        _CONVERSATION,
        "Stop the turn in flight of a conversation with Pilot about a project"
        " Pilot manages, by the conversation's id: the turn ends where it is, and"
        " the conversation is kept for your next `send`. Answers the conversation"
        " as `get_conversation` does; its `running` stays true until the stopped"
        " turn has ended, and `send` is refused until then: `get_response` waits"
        " for that end, and answers the turn `interrupted`. With no turn in flight"
        " it changes nothing, on a closed conversation too." + _NOT_YOURS,
    ),
    "end_conversation": (
        {**_ONE_CONVERSATION, "title": "end_conversationArguments"},
        _CONVERSATION,
        "Close a conversation with Pilot about a project Pilot manages, by the"
        " conversation's id: a turn in flight is stopped first, and the"
        " conversation takes no further message. Answers the conversation as"
        " `get_conversation` does, its `close_cause` `ended`. Ending one that is"
        " closed already succeeds and changes nothing: it stays closed as it was."
        + _NOT_YOURS,
    ),
    "find_work": (
        {
            "properties": {
                "words": {
                    "description": (
                        "A name, a key, a card or a number: every word, the case aside,"
                        " held by a thing's name or key, or the words a card or a number"
                        " whole"
                    ),
                    "minLength": 1,
                    "title": "Words",
                    "type": "string",
                },
                "kind": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The one kind of thing to find, a dimension a view opens on, as"
                        ' `describe_data("dimensions")` marks with `focus`. Omit for'
                        " every kind."
                    ),
                    "title": "Kind",
                },
                "project": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The one project whose things to find: its id, its folder, a"
                        " link of Pilot's to it or to a thing of it, or its token,"
                        " `project:<id>`. Omit for every project's."
                    ),
                    "title": "Project",
                },
            },
            "required": ["words"],
            "title": "find_workArguments",
            "type": "object",
        },
        {
            "$defs": {
                "FoundThing": {
                    "description": "A thing the words found.",
                    "properties": {
                        "token": _TOKEN,
                        "kind": {
                            "description": "The dimension it is a value of, which `kind` takes",
                            "title": "Kind",
                            "type": "string",
                        },
                        "kind_name": {
                            "description": "What it is, in words",
                            "title": "Kind Name",
                            "type": "string",
                        },
                        "name": _ITS_NAME,
                        "project": _OF_PROJECT,
                        "state": {
                            "description": "Whether it still runs or has ended",
                            "enum": ["running", "ended"],
                            "title": "State",
                            "type": "string",
                        },
                        "first_call": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Its first call, with its offset; none where it has none"
                            ),
                            "title": "First Call",
                        },
                        "last_call": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its last call, with its offset; none where it has none",
                            "title": "Last Call",
                        },
                        "cost": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": "Its calls' cost, in US dollars; none where it has none",
                            "title": "Cost",
                        },
                        "open": _OPEN,
                    },
                    "required": [
                        "token",
                        "kind",
                        "kind_name",
                        "name",
                        "project",
                        "state",
                        "first_call",
                        "last_call",
                        "cost",
                        "open",
                    ],
                    "title": "FoundThing",
                    "type": "object",
                },
                "Named": _NAMED,
            },
            "description": "The things of the projects Pilot manages that the words found.",
            "properties": {
                "words": {
                    "description": "The words searched",
                    "title": "Words",
                    "type": "string",
                },
                "as_of": _AS_OF,
                "things": {
                    "description": (
                        "At most 10: those the words name whole first, then by kind in"
                        " the order the dimensions list them, each kind's latest begun"
                        " first"
                    ),
                    "items": {"$ref": "#/$defs/FoundThing"},
                    "title": "Things",
                    "type": "array",
                },
                "total": {
                    "description": "How many things the words found, those answered and the rest",
                    "title": "Total",
                    "type": "integer",
                },
                "notes": {
                    "description": "Where the words found nothing, or more than the answer holds",
                    "items": {"type": "string"},
                    "title": "Notes",
                    "type": "array",
                },
                "cut": _CUT,
            },
            "required": ["words", "as_of", "things", "total", "notes", "cut"],
            "title": "FoundWork",
            "type": "object",
        },
        (
            "Find the things of the projects Pilot manages by their name,"
            " their card or their number: a project, a session of Pilot's, a"
            " work item's run by its title or its number among its project's"
            " items, and a part of the work of any kind a view opens on, of"
            " one `kind` or one `project` where asked. It reads every"
            " project's work, whichever project your session works on."
            " Returns `{words, as_of, things, total, notes, cut}`: at most 10"
            " things, those the words name whole first, each with its"
            " `token`, `<dimension>:<key>`, which the other data tools take,"
            " its `kind`, its name, its project, whether it runs or ended,"
            " its first and last call with their offset, their cost in US"
            " dollars, and `open`, its page in Pilot's app; `total` counts"
            " every thing the words found, and `as_of` is when Pilot last"
            " gathered the fleet's transcripts. Refused, with what is"
            " allowed: words with nothing in them, a `kind` no thing is of,"
            " with the nearest, and a `project` no id, folder or link names."
        ),
    ),
}
