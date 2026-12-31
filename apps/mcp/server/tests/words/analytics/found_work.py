"""The words of the tool that finds a piece of work."""

from tests.words.analytics.fields import (
    AS_OF,
    CUT,
    ITS_NAME,
    NAMED,
    OF_PROJECT,
    OPEN,
    TOKEN,
)

FOUND_WORK = {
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
                        ' `describe_analytics("dimensions")` marks with `focus`. Omit for'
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
                        "token": TOKEN,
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
                        "name": ITS_NAME,
                        "project": OF_PROJECT,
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
                        "open": OPEN,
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
                "Named": NAMED,
            },
            "description": "The things of the projects Pilot manages that the words found.",
            "properties": {
                "words": {
                    "description": "The words searched",
                    "title": "Words",
                    "type": "string",
                },
                "as_of": AS_OF,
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
                "cut": CUT,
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
