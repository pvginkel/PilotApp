"""`pilot-projects`' surface pinned with its words (F150.16 to F150.23):
`describe_data`."""

from tests.pilot_mcp.server.fields import _AS_OF, _CUT, _GROUP, _VIEW_BY

PROJECTS_DATA = {
    "describe_data": (
        {
            "properties": {
                "part": {
                    "description": (
                        "`dimensions`, `measures`, `values`, `time` or `views`: the one"
                        " part to answer"
                    ),
                    "enum": ["dimensions", "measures", "values", "time", "views"],
                    "title": "Part",
                    "type": "string",
                },
                "keys": {
                    "default": [],
                    "description": (
                        "The entries to answer, each by its key, a saved view by its name"
                        " too and a value as a view's state writes it. Omit for every"
                        " entry."
                    ),
                    "items": {"type": "string"},
                    "title": "Keys",
                    "type": "array",
                },
                "dimension": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": "`values` alone: the dimension whose values to list",
                    "title": "Dimension",
                },
                "state": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "`values` alone: the view's state whose scope the values are in,"
                        " as the dashboard's address writes it after `#dash/`. Omit for"
                        " all time."
                    ),
                    "title": "State",
                },
                "words": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "`values` alone: words a value's label or key holds, the case"
                        " aside"
                    ),
                    "title": "Words",
                },
            },
            "required": ["part"],
            "title": "describe_dataArguments",
            "type": "object",
        },
        {
            "$defs": {
                "DataDimension": {
                    "description": "What a view is By, filtered on and colored by.",
                    "properties": {
                        "key": {
                            "description": "What a view's state names it by",
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "group": _GROUP,
                        "definition": {
                            "description": "What it is",
                            "title": "Definition",
                            "type": "string",
                        },
                        "focus": {
                            "description": (
                                "Whether a value of it is a thing, `<dimension>:<key>`, that a"
                                " view opens on as `f=` and `read_work` takes"
                            ),
                            "title": "Focus",
                            "type": "boolean",
                        },
                        "closed": {
                            "description": (
                                "Whether its values are a closed list, which a state names no"
                                " other value of"
                            ),
                            "title": "Closed",
                            "type": "boolean",
                        },
                        "base": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "An order dimension's alone: the part it puts in order",
                            "title": "Base",
                        },
                        "unit": {
                            "anyOf": [
                                {
                                    "enum": ["day", "quota_week"],
                                    "type": "string",
                                },
                                {"type": "null"},
                            ],
                            "description": (
                                "A time dimension's alone: the span one of its values is; none"
                                " where its values come round again, as a weekday's and an hour's"
                                " do"
                            ),
                            "title": "Unit",
                        },
                    },
                    "required": [
                        "key",
                        "label",
                        "group",
                        "definition",
                        "focus",
                        "closed",
                        "base",
                        "unit",
                    ],
                    "title": "DataDimension",
                    "type": "object",
                },
                "DataFigure": {
                    "description": (
                        "A number of one row: a measure is"
                        " `<figure>.<aggregate>[.<grain>]`."
                    ),
                    "properties": {
                        "key": {
                            "description": "What a measure names it by",
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "definition": {
                            "description": "What it is",
                            "title": "Definition",
                            "type": "string",
                        },
                        "unit": {
                            "description": "What it is counted in",
                            "title": "Unit",
                            "type": "string",
                        },
                        "of": {
                            "description": "The rows it is a number of",
                            "title": "Of",
                            "type": "string",
                        },
                        "aggregate": {
                            "description": (
                                "The aggregate a measure of it takes where it names none"
                            ),
                            "title": "Aggregate",
                            "type": "string",
                        },
                        "aggregates": {
                            "description": "The aggregates a measure of it takes",
                            "items": {"type": "string"},
                            "title": "Aggregates",
                            "type": "array",
                        },
                        "grains": {
                            "description": "The grains a measure of it takes",
                            "items": {"type": "string"},
                            "title": "Grains",
                            "type": "array",
                        },
                    },
                    "required": [
                        "key",
                        "label",
                        "definition",
                        "unit",
                        "of",
                        "aggregate",
                        "aggregates",
                        "grains",
                    ],
                    "title": "DataFigure",
                    "type": "object",
                },
                "DataGrain": {
                    "description": "What a measure's items are: a part, or a row of its own.",
                    "properties": {
                        "key": {
                            "description": "What a measure names it by",
                            "title": "Key",
                            "type": "string",
                        },
                        "one": {
                            "description": "The noun of one item",
                            "title": "One",
                            "type": "string",
                        },
                        "many": {
                            "description": "The noun of several",
                            "title": "Many",
                            "type": "string",
                        },
                    },
                    "required": ["key", "one", "many"],
                    "title": "DataGrain",
                    "type": "object",
                },
                "DataQuickFilter": {
                    "description": "A filter kept under a key, which a view turns on in `b=`.",
                    "properties": {
                        "key": {
                            "description": "What `b=` names it by",
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "note": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "A line of explanation shown with it",
                            "title": "Note",
                        },
                        "condition": {
                            "description": (
                                "The chip it applies, as a view's state writes it after `c=`"
                            ),
                            "title": "Condition",
                            "type": "string",
                        },
                        "marks": {
                            "description": (
                                "Whether it marks what the chip keeps rather than filters to it"
                            ),
                            "title": "Marks",
                            "type": "boolean",
                        },
                        "amount": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The figure shown summed beside its count; none for none"
                            ),
                            "title": "Amount",
                        },
                        "address": {
                            "description": (
                                "The view with it on, `#dash/` and its state in its normal form"
                            ),
                            "title": "Address",
                            "type": "string",
                        },
                    },
                    "required": [
                        "key",
                        "label",
                        "note",
                        "condition",
                        "marks",
                        "amount",
                        "address",
                    ],
                    "title": "DataQuickFilter",
                    "type": "object",
                },
                "DataQuotaWeek": {
                    "description": (
                        "A quota week, from one reset of the subscription's weekly window"
                        " to the next."
                    ),
                    "properties": {
                        "key": {
                            "description": (
                                "What a view's state names it by, `t=wk,<key>`: the instant it"
                                " starts"
                            ),
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": (
                                "Its ISO week, or the date it starts on where it was cut short"
                                " with no Thursday in it; two weeks may share one"
                            ),
                            "title": "Label",
                            "type": "string",
                        },
                        "starts_at": {
                            "description": "When it starts, with its offset",
                            "title": "Starts At",
                            "type": "string",
                        },
                        "ends_at": {
                            "description": "When it ends, exclusive, with its offset",
                            "title": "Ends At",
                            "type": "string",
                        },
                        "running": {
                            "description": "Whether it is the running week, the latest",
                            "title": "Running",
                            "type": "boolean",
                        },
                    },
                    "required": ["key", "label", "starts_at", "ends_at", "running"],
                    "title": "DataQuotaWeek",
                    "type": "object",
                },
                "DataRatio": {
                    "description": (
                        "Two measures, the first over the second, which a measure names"
                        " `r:<key>`."
                    ),
                    "properties": {
                        "key": {
                            "description": "What a measure names it by, after `r:`",
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "definition": {
                            "description": "What it is, and its two sides",
                            "title": "Definition",
                            "type": "string",
                        },
                        "unit": {
                            "description": "What it is counted in",
                            "title": "Unit",
                            "type": "string",
                        },
                        "numerator": {
                            "description": "A measure, as a view's state writes it",
                            "title": "Numerator",
                            "type": "string",
                        },
                        "denominator": {
                            "description": "A measure, as a view's state writes it",
                            "title": "Denominator",
                            "type": "string",
                        },
                    },
                    "required": [
                        "key",
                        "label",
                        "definition",
                        "unit",
                        "numerator",
                        "denominator",
                    ],
                    "title": "DataRatio",
                    "type": "object",
                },
                "DataSavedView": {
                    "description": "A view kept under a name, for everyone.",
                    "properties": {
                        "name": {
                            "description": "Its name",
                            "title": "Name",
                            "type": "string",
                        },
                        "key": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "A view of Pilot's or the workflow's own key; none for one a"
                                " person saved"
                            ),
                            "title": "Key",
                        },
                        "origin": {
                            "description": "Whose it is: Pilot's own, the workflow's or a person's",
                            "enum": ["pilot", "workflow", "person"],
                            "title": "Origin",
                            "type": "string",
                        },
                        "note": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "A line of explanation shown with it",
                            "title": "Note",
                        },
                        "address": {
                            "description": (
                                "Its address, `#dash/` and its state in its normal form, as it"
                                " was saved"
                            ),
                            "title": "Address",
                            "type": "string",
                        },
                    },
                    "required": ["name", "key", "origin", "note", "address"],
                    "title": "DataSavedView",
                    "type": "object",
                },
                "DataValue": {
                    "description": "One value of a dimension in a view's scope.",
                    "properties": {
                        "token": {
                            "description": (
                                "The value as `<dimension>:<key>`, the key as a view's state"
                                " writes it"
                            ),
                            "title": "Token",
                            "type": "string",
                        },
                        "label": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its label; none where the key is its own, as a date's",
                            "title": "Label",
                        },
                        "count": {
                            "description": (
                                "The rows that hold it in the scope; 0 for a value of a closed"
                                " list that none holds"
                            ),
                            "title": "Count",
                            "type": "integer",
                        },
                        "cost": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": (
                                "Their cost, in US dollars; none where its rows have no cost"
                            ),
                            "title": "Cost",
                        },
                        "definition": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "What it is, where its closed list says; none otherwise",
                            "title": "Definition",
                        },
                    },
                    "required": ["token", "label", "count", "cost", "definition"],
                    "title": "DataValue",
                    "type": "object",
                },
                "Defined": {
                    "description": "An entry by its key, its label and what it is.",
                    "properties": {
                        "key": {
                            "description": "What a view's state names it by",
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "definition": {
                            "description": "What it is",
                            "title": "Definition",
                            "type": "string",
                        },
                    },
                    "required": ["key", "label", "definition"],
                    "title": "Defined",
                    "type": "object",
                },
                "ViewBy": _VIEW_BY,
            },
            "description": "One part of the master data a view's state is written from.",
            "properties": {
                "part": {
                    "description": "The part answered",
                    "enum": ["dimensions", "measures", "values", "time", "views"],
                    "title": "Part",
                    "type": "string",
                },
                "as_of": _AS_OF,
                "dimensions": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataDimension"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`dimensions`: in their groups, in the order a view lists them",
                    "title": "Dimensions",
                },
                "markers": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/Defined"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": (
                        "`dimensions`: the kinds of marker a series draws, as `mk=` names"
                        " them"
                    ),
                    "title": "Markers",
                },
                "figures": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataFigure"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`measures`: the figures",
                    "title": "Figures",
                },
                "aggregates": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/Defined"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`measures`: the aggregates",
                    "title": "Aggregates",
                },
                "grains": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataGrain"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`measures`: the grains",
                    "title": "Grains",
                },
                "ratios": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataRatio"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`measures`: the ratios built in, then those kept under a name",
                    "title": "Ratios",
                },
                "dimension": {
                    "anyOf": [{"$ref": "#/$defs/ViewBy"}, {"type": "null"}],
                    "description": "`values`: the dimension listed",
                },
                "address": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "description": (
                        "`values`: the view whose scope was read, `#dash/` and its state"
                        " in its normal form, its time range fixed as it stood at the"
                        " call"
                    ),
                    "title": "Address",
                },
                "values": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataValue"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": (
                        "`values`: the largest cost first, else the most rows, a time's"
                        " in their order, then a closed list's values none holds; at most"
                        " 200"
                    ),
                    "title": "Values",
                },
                "total": {
                    "anyOf": [{"type": "integer"}, {"type": "null"}],
                    "description": (
                        "`values`: the values the words keep, those answered and the rest"
                    ),
                    "title": "Total",
                },
                "ranges": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/Defined"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`time`: the ranges a view's state names, `t=<key>`",
                    "title": "Ranges",
                },
                "quota_weeks": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataQuotaWeek"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`time`: every quota week known, newest first",
                    "title": "Quota Weeks",
                },
                "zone": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "description": (
                        "`time`: the zone a range's dates, `t=c,<from>,<to>`, are read in"
                    ),
                    "title": "Zone",
                },
                "saved_views": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataSavedView"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": (
                        "`views`: Pilot's own and the workflow's, then those a person"
                        " saved, each by name"
                    ),
                    "title": "Saved Views",
                },
                "quick_filters": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/DataQuickFilter"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "`views`: in the order they were made",
                    "title": "Quick Filters",
                },
                "notes": {
                    "description": (
                        "A note for each key that names no entry, with the nearest that"
                        " would, and for each part of the values' state dropped"
                    ),
                    "items": {"type": "string"},
                    "title": "Notes",
                    "type": "array",
                },
                "cut": _CUT,
            },
            "required": [
                "part",
                "as_of",
                "dimensions",
                "markers",
                "figures",
                "aggregates",
                "grains",
                "ratios",
                "dimension",
                "address",
                "values",
                "total",
                "ranges",
                "quota_weeks",
                "zone",
                "saved_views",
                "quick_filters",
                "notes",
                "cut",
            ],
            "title": "MasterData",
            "type": "object",
        },
        (
            "Describe the data of the projects Pilot manages that a view's"
            " state is written from, one part at a call, so that you write a"
            " state from what is there now. `dimensions`: what a view is By,"
            " filtered on and colored by, each defined, `focus` where its"
            " values are things `read_work` reads, and the kinds of marker a"
            " series draws. `measures`: the figures with the aggregates and"
            " grains each takes, the aggregates, the grains and the ratios,"
            " each defined. `values`: one `dimension`'s values in the scope"
            " of a view's `state`, all time where none is given, searched by"
            " `words`, each as a token with how many rows hold it and their"
            " cost. `time`: the ranges a state names and the quota weeks,"
            " each by its key. `views`: the saved views and the quick"
            " filters, each with its address. `keys` narrows a part to the"
            " entries named. Returns `{part, as_of, …, notes, cut}`, the"
            " fields of the part asked for set and every other part's none:"
            " `notes` names a key that names nothing, with the nearest that"
            " would, and `cut` what the answer left out to stay within 16 KB."
            " Refused, with what is allowed: the values with no dimension or"
            " one there is not, a `dimension`, `state` or `words` on another"
            " part, and a `state` with faults, every fault named."
        ),
    ),
}
