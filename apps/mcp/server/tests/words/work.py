"""The words of the tool that says how a work item stands now."""

from tests.words.fields import ETA, NAME, SEQ, SINCE, URL, WHY

WORK = {
    "get_work_item": (
        {
            "properties": {
                "link": {
                    "anyOf": [
                        {
                            "minLength": 1,
                            "type": "string",
                        },
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "Its link, given alone: the `open` that `find_work` and"
                        " `analyze_work` hand back for it, which is a path, or a link"
                        " of Pilot's to it,"
                        " `https://<stage>/projects/<folder>/items/…`. Either is taken"
                        " in full or as its path. Omit to name it by `project` and"
                        " `number`."
                    ),
                    "title": "Link",
                },
                "project": {
                    "anyOf": [
                        {
                            "minLength": 1,
                            "type": "string",
                        },
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "Its project, given with `number`: the project's id, its folder"
                        " or a link to it or to any thing of it, as every other tool"
                        " takes a project"
                    ),
                    "title": "Project",
                },
                "number": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "Its number among the project's items, given with `project`:"
                        " the `seq` that `get_project` gives work and `list_items` an"
                        " item whose `kind` is `work`"
                    ),
                    "title": "Number",
                },
            },
            "title": "get_work_itemArguments",
            "type": "object",
        },
        {
            "$defs": {
                "Eta": ETA,
                "HeldUntil": {
                    "description": "The time that held work waits for.",
                    "properties": {
                        "at": {
                            "description": "When, in UTC",
                            "title": "At",
                            "type": "string",
                        },
                        "kind": {
                            "description": (
                                "What is then: `reset`, the usage limit's, as its run"
                                " named it, or `retry`, Pilot's next try, where its run"
                                " named none"
                            ),
                            "title": "Kind",
                            "type": "string",
                        },
                    },
                    "required": ["at", "kind"],
                    "title": "HeldUntil",
                    "type": "object",
                },
                "OpenAsk": {
                    "description": "An ask of a document that is still to answer.",
                    "properties": {
                        "kind": {
                            "description": "`decision`, `question` or `action`",
                            "title": "Kind",
                            "type": "string",
                        },
                        "title": {
                            "description": "Its title",
                            "title": "Title",
                            "type": "string",
                        },
                        "url": {
                            "description": "Its place in the document, in Pilot's app",
                            "title": "Url",
                            "type": "string",
                        },
                        "holder": {
                            "description": (
                                "Who has it: `person`, the one `person` names;"
                                " `member`, any member of the project; or `pilot`"
                            ),
                            "title": "Holder",
                            "type": "string",
                        },
                        "person": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": "The handle of the person who has it",
                            "title": "Person",
                        },
                        "since": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "When it came to them, in UTC; left out while Pilot has"
                                " it"
                            ),
                            "title": "Since",
                        },
                    },
                    "required": ["kind", "title", "url", "holder"],
                    "title": "OpenAsk",
                    "type": "object",
                },
                "OpenDocument": {
                    "description": "An open document that a work item's run handed in.",
                    "properties": {
                        "title": {
                            "description": "Its title",
                            "title": "Title",
                            "type": "string",
                        },
                        "url": {
                            "description": (
                                "Its page in Pilot's app, by which `read_file` reads"
                                " its text"
                            ),
                            "title": "Url",
                            "type": "string",
                        },
                        "person": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "The handle of the person it is for; left out where any"
                                " member is"
                            ),
                            "title": "Person",
                        },
                        "with_pilot": {
                            "default": False,
                            "description": (
                                "True while Pilot has it, and no person has to do"
                                " anything with it; left out otherwise"
                            ),
                            "title": "With Pilot",
                            "type": "boolean",
                        },
                        "asks": {
                            "description": (
                                "What is still to answer in it, in its order; empty"
                                " where nothing is and it only waits to be closed"
                            ),
                            "items": {"$ref": "#/$defs/OpenAsk"},
                            "title": "Asks",
                            "type": "array",
                        },
                    },
                    "required": ["title", "url", "asks"],
                    "title": "OpenDocument",
                    "type": "object",
                },
                "Why": WHY,
                "WorkProject": {
                    "description": "The project a work item is of.",
                    "properties": {
                        "id": {
                            "description": "Its id, which the other tools take as `project`",
                            "format": "uuid",
                            "title": "Id",
                            "type": "string",
                        },
                        "name": NAME,
                    },
                    "required": ["id", "name"],
                    "title": "WorkProject",
                    "type": "object",
                },
                "WorkStep": {
                    "description": "A step of a work item's run, as the run published it.",
                    "properties": {
                        "label": {
                            "description": "Its words",
                            "title": "Label",
                            "type": "string",
                        },
                        "state": {
                            "description": "`pending`, `active` or `done`",
                            "title": "State",
                            "type": "string",
                        },
                        "why": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": "The run's line on it; left out where it gave none",
                            "title": "Why",
                        },
                    },
                    "required": ["label", "state"],
                    "title": "WorkStep",
                    "type": "object",
                },
            },
            "description": (
                "A work item as it stands now; a field with nothing to say is left out."
            ),
            "properties": {
                "seq": SEQ,
                "title": {
                    "description": "Its title",
                    "title": "Title",
                    "type": "string",
                },
                "project": {"$ref": "#/$defs/WorkProject"},
                "environment": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The name of the environment it runs in; left out while it has"
                        " none"
                    ),
                    "title": "Environment",
                },
                "state": {
                    "description": (
                        "`queued`, its start waits for its turn; `held`, something else"
                        " keeps its start, or its run was cut off halfway and Pilot has"
                        " still to carry it on; `running`; `waiting_on_person`, its run"
                        " is over and a document of it is a person's to answer or to"
                        " close; `stopped`; `failed`; or `done`"
                    ),
                    "enum": [
                        "queued",
                        "held",
                        "running",
                        "waiting_on_person",
                        "stopped",
                        "failed",
                        "done",
                    ],
                    "title": "State",
                    "type": "string",
                },
                "since": SINCE,
                "why": {
                    "anyOf": [{"$ref": "#/$defs/Why"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "Why; always there for one that is held, was stopped or failed,"
                        " and left out for one that runs or waits on a person"
                    ),
                },
                "until": {
                    "anyOf": [{"$ref": "#/$defs/HeldUntil"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "Until when it is held, where it waits by the clock,"
                        " `usage_limit` its reason; left out otherwise"
                    ),
                },
                "carried_on": {
                    "default": False,
                    "description": (
                        "True where its run was cut off and Pilot carries it on by"
                        " itself, so that nobody has to; left out otherwise"
                    ),
                    "title": "Carried On",
                    "type": "boolean",
                },
                "steps": {
                    "description": (
                        "What its run goes through, in order, as it published them;"
                        " empty where it published none"
                    ),
                    "items": {"$ref": "#/$defs/WorkStep"},
                    "title": "Steps",
                    "type": "array",
                },
                "eta": {
                    "anyOf": [{"$ref": "#/$defs/Eta"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The time it still takes, as its badge in Pilot's app shows it;"
                        " left out where the app shows none, as no tool estimates"
                    ),
                },
                "documents": {
                    "description": "The open documents its run handed in, in the order it did",
                    "items": {"$ref": "#/$defs/OpenDocument"},
                    "title": "Documents",
                    "type": "array",
                },
                "url": URL,
            },
            "required": [
                "seq",
                "title",
                "project",
                "state",
                "since",
                "steps",
                "documents",
                "url",
            ],
            "title": "WorkItem",
            "type": "object",
        },
        "Read how one work item of a project Pilot manages stands now, by its `link`"
        " alone, or by its `project` and its `number` there. Use it to learn whether"
        " work still runs, what keeps it and what it waits for; what the work cost and"
        " why it was slow is `analyze_work`'s. A field with nothing to say is left out,"
        " and every time is in UTC. `state` is `queued` while its start waits for its"
        " turn, `held` while something else keeps it, `running`, `waiting_on_person`"
        " once its run is over and a document of it is a person's to answer or to"
        " close, `stopped`, `failed` or `done`, and `since` is when it came to be so."
        " `why` gives the reason as a `code`. While it is queued that is `slot`, as"
        " many work items run as may at once, `queue`, another job of its project goes"
        " first, or `conversation`, another run on its conversation has to end; while"
        " it is held, `paused`, `week_halt`, `usage_limit` or the like, with `until`"
        " where it waits for a time. For one that was stopped it is who or what did it,"
        " such as `stopped_by_person`, with the person as `by`, and for one that failed"
        " `error`, with the words it failed on. `carried_on` is true where a usage"
        " limit or a pause cut its run off and Pilot carries it on by itself: nobody"
        " has to start it again. `steps` are its run's, each with its `label`, its"
        " `state` and the run's line on it, `why`, and `eta` is the time it still"
        " takes, as Pilot's app shows it. `documents` are the open ones its run handed"
        " in, each with the asks still to answer in it: an ask's `kind`, its `title`,"
        " who has it, `holder` and `person`, and since when. A link that names no work"
        " item is refused, saying what it names, and so are a project and a number that"
        " nothing has.",
    ),
}
