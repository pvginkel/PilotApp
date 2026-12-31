"""The fields that more than one tool on the dashboard's data has."""

TOKEN = {
    "description": (
        "As its token, `<dimension>:<key>`, which `analyze_work`,"
        " `query_analytics`'s `things` and a view's focus take"
    ),
    "title": "Token",
    "type": "string",
}


ITS_NAME = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": "Its name; none where it has none",
    "title": "Name",
}


AS_OF = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": (
        "When Pilot last gathered the fleet's transcripts, with its"
        " offset: how fresh the figures of their calls are; none before"
        " the first time"
    ),
    "title": "As Of",
}


CUT = {
    "description": (
        "What the answer left out to stay within 16 KB, in the order it"
        " was cut, each list from its last entry"
    ),
    "items": {"type": "string"},
    "title": "Cut",
    "type": "array",
}


OPEN = {
    "anyOf": [{"type": "string"}, {"type": "null"}],
    "description": "The path of its page in Pilot's app; none where it has none",
    "title": "Open",
}


GROUP = {
    "description": (
        "`part`, a part of the work; `attribute`; `time`; or `order`, a"
        " part along an order"
    ),
    "enum": ["part", "attribute", "time", "order"],
    "title": "Group",
    "type": "string",
}


OF_PROJECT = {
    "anyOf": [{"$ref": "#/$defs/Named"}, {"type": "null"}],
    "description": "The project it is of; none where it is of none",
}


NAMED = {
    "description": "A thing or a value, by its token and its name.",
    "properties": {
        "token": TOKEN,
        "label": {"description": "Its name", "title": "Label", "type": "string"},
    },
    "required": ["token", "label"],
    "title": "Named",
    "type": "object",
}


BASELINE = {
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


VIEW_BY = {
    "description": "A dimension, by its key, its label and its group.",
    "properties": {
        "key": {
            "description": "What a view's state names it by",
            "title": "Key",
            "type": "string",
        },
        "label": {"description": "Its label", "title": "Label", "type": "string"},
        "group": GROUP,
    },
    "required": ["key", "label", "group"],
    "title": "ViewBy",
    "type": "object",
}
