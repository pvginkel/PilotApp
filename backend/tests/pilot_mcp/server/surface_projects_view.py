"""`pilot-projects`' surface pinned with its words (F150.16 to F150.23):
`read_view`."""

from tests.pilot_mcp.server.fields import (
    _AS_OF,
    _BASELINE,
    _CUT,
    _NAMED,
    _OPEN,
    _TOKEN,
    _VIEW_BY,
)

PROJECTS_VIEW = {
    "read_view": (
        {
            "properties": {
                "state": {
                    "description": (
                        "The view's state as the dashboard's address writes it after"
                        " `#dash/` (e.g. `t=qw&by=project&m=cost.sum`): one an answer's"
                        " `address` or a row's `drill` handed back, one of those changed,"
                        " or one written anew"
                    ),
                    "minLength": 1,
                    "title": "State",
                    "type": "string",
                },
                "things": {
                    "default": [],
                    "description": (
                        "Rows to tell whatever their rank, each a thing's token,"
                        " `<dimension>:<key>`. Omit for none."
                    ),
                    "items": {"type": "string"},
                    "title": "Things",
                    "type": "array",
                },
                "rows": {
                    "default": 10,
                    "description": "The leading rows to tell. Default: 10; 0 for none.",
                    "minimum": 0,
                    "title": "Rows",
                    "type": "integer",
                },
            },
            "required": ["state"],
            "title": "read_viewArguments",
            "type": "object",
        },
        {
            "$defs": {
                "Band": {
                    "description": (
                        "A series' band at its last point: the rolling median and"
                        " quartiles."
                    ),
                    "properties": {
                        "first": {
                            "description": "The first quartile",
                            "title": "First",
                            "type": "number",
                        },
                        "median": {
                            "description": "The median",
                            "title": "Median",
                            "type": "number",
                        },
                        "third": {
                            "description": "The third quartile",
                            "title": "Third",
                            "type": "number",
                        },
                    },
                    "required": ["first", "median", "third"],
                    "title": "Band",
                    "type": "object",
                },
                "Baseline": _BASELINE,
                "ColorValue": {
                    "description": "A value of the color.",
                    "properties": {
                        "token": {
                            "description": "As `<dimension>:<key>`",
                            "title": "Token",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "total": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": (
                                "Its amount of the color's `measure`, over every row"
                            ),
                            "title": "Total",
                        },
                    },
                    "required": ["token", "label", "total"],
                    "title": "ColorValue",
                    "type": "object",
                },
                "Named": _NAMED,
                "ViewBy": _VIEW_BY,
                "ViewColor": {
                    "description": "The color, by its largest values.",
                    "properties": {
                        "key": {
                            "description": "A dimension's key, or `token_kind`",
                            "title": "Key",
                            "type": "string",
                        },
                        "label": {
                            "description": "Its label",
                            "title": "Label",
                            "type": "string",
                        },
                        "measure": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The measure its amounts are of: the first that splits by it, or"
                                " in a series where none does the one its points are colored by;"
                                " none where neither is"
                            ),
                            "title": "Measure",
                        },
                        "values": {
                            "description": "Its five largest values, the largest first",
                            "items": {"$ref": "#/$defs/ColorValue"},
                            "title": "Values",
                            "type": "array",
                        },
                        "more": {
                            "description": "How many values it has besides those",
                            "title": "More",
                            "type": "integer",
                        },
                    },
                    "required": ["key", "label", "measure", "values", "more"],
                    "title": "ViewColor",
                    "type": "object",
                },
                "ViewMarker": {
                    "description": (
                        "A marker in range: a value first seen, or a role's model or"
                        " effort changed."
                    ),
                    "properties": {
                        "kind": {
                            "description": "What it marks",
                            "title": "Kind",
                            "type": "string",
                        },
                        "at": {
                            "description": "Its moment, with its offset",
                            "title": "At",
                            "type": "string",
                        },
                        "label": {
                            "description": "What it followed and became",
                            "title": "Label",
                            "type": "string",
                        },
                    },
                    "required": ["kind", "at", "label"],
                    "title": "ViewMarker",
                    "type": "object",
                },
                "ViewMeasure": {
                    "description": "A measure of the view, in the view's order.",
                    "properties": {
                        "key": {
                            "description": "The measure as the view's state writes it",
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": "Its name",
                            "title": "Name",
                            "type": "string",
                        },
                        "unit": {
                            "description": "What its figures are counted in",
                            "title": "Unit",
                            "type": "string",
                        },
                        "definition": {
                            "description": (
                                "What it is: its figure, its aggregate over its items and the"
                                " rows its filters keep, or a ratio's numerator and denominator"
                            ),
                            "title": "Definition",
                            "type": "string",
                        },
                        "total": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": (
                                "Its value over every row of the view; none where it has no item"
                            ),
                            "title": "Total",
                        },
                        "baseline": {
                            "anyOf": [{"$ref": "#/$defs/Baseline"}, {"type": "null"}],
                            "description": (
                                "The peers' median of its rows' values, the one the dashboard"
                                " draws; none where no peer has a value"
                            ),
                        },
                        "refused": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Why the view's By refuses it, where it does; its values are then"
                                " its stand-in's"
                            ),
                            "title": "Refused",
                        },
                        "stand_in": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The measure answered in its place, as a view's state writes it"
                            ),
                            "title": "Stand In",
                        },
                        "band": {
                            "anyOf": [{"$ref": "#/$defs/Band"}, {"type": "null"}],
                            "description": (
                                "A series' band at its last point; none where the view draws no"
                                " band"
                            ),
                        },
                    },
                    "required": [
                        "key",
                        "name",
                        "unit",
                        "definition",
                        "total",
                        "baseline",
                        "refused",
                        "stand_in",
                        "band",
                    ],
                    "title": "ViewMeasure",
                    "type": "object",
                },
                "ViewRow": {
                    "description": (
                        "A row of the view: a value of its By, a series' point or a lane."
                    ),
                    "properties": {
                        "token": _TOKEN,
                        "label": {
                            "description": "Its label, a time with its offset",
                            "title": "Label",
                            "type": "string",
                        },
                        "at": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The instant its value is at, with its offset, where the By's"
                                " values have one"
                            ),
                            "title": "At",
                        },
                        "rank": {
                            "description": "Its place in the view's order, from 1",
                            "title": "Rank",
                            "type": "integer",
                        },
                        "focus": {
                            "description": (
                                "Whether it holds the view's focus; false on every row where"
                                " every row does"
                            ),
                            "title": "Focus",
                            "type": "boolean",
                        },
                        "marked": {
                            "description": "Whether every mark of the view holds on it",
                            "title": "Marked",
                            "type": "boolean",
                        },
                        "values": {
                            "description": "Each measure's value; none where it has no item here",
                            "items": {
                                "anyOf": [{"type": "number"}, {"type": "null"}],
                            },
                            "title": "Values",
                            "type": "array",
                        },
                        "times": {
                            "description": (
                                "Each value's multiple of its measure's median; none where either"
                                " is none or the median is 0"
                            ),
                            "items": {
                                "anyOf": [{"type": "number"}, {"type": "null"}],
                            },
                            "title": "Times",
                            "type": "array",
                        },
                        "drill": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The view a click on the row gives, an address as `address` is: a"
                                " call's row opens the dashboard's reader on its conversation,"
                                " and a point over time reads its week or its day by the finer"
                                " grain, or its weekday or its hour in rows; none where the row"
                                " leads nowhere"
                            ),
                            "title": "Drill",
                        },
                        "open": _OPEN,
                        "conversation": {
                            "anyOf": [{"$ref": "#/$defs/Named"}, {"type": "null"}],
                            "description": (
                                "A call's row alone: the conversation it is of, with no text of"
                                " it"
                            ),
                        },
                        "starts_at": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Where it lies in time, with its offset: a series' point in order"
                                " its place on the axis, over time its span's start; a lane its"
                                " first call"
                            ),
                            "title": "Starts At",
                        },
                        "ends_at": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "A series' point over time its span's end, exclusive; a lane its"
                                " last call"
                            ),
                            "title": "Ends At",
                        },
                    },
                    "required": [
                        "token",
                        "label",
                        "at",
                        "rank",
                        "focus",
                        "marked",
                        "values",
                        "times",
                        "drill",
                        "open",
                        "conversation",
                        "starts_at",
                        "ends_at",
                    ],
                    "title": "ViewRow",
                    "type": "object",
                },
                "ViewSpan": {
                    "description": "A span of the time a view reads.",
                    "properties": {
                        "start": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its start, with its offset; none where it is open",
                            "title": "Start",
                        },
                        "end": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Its end, exclusive, with its offset; none where it is open"
                            ),
                            "title": "End",
                        },
                    },
                    "required": ["start", "end"],
                    "title": "ViewSpan",
                    "type": "object",
                },
            },
            "description": "What a view of the dashboard of the projects Pilot manages shows.",
            "properties": {
                "address": {
                    "description": (
                        "The view read, as the dashboard's address writes it, `#dash/`"
                        " and its state in its normal form, its time range fixed as it"
                        " stood at the call: the link to give a person, on the"
                        " dashboard's page in Pilot's app"
                    ),
                    "title": "Address",
                    "type": "string",
                },
                "as_of": _AS_OF,
                "shown": {
                    "description": "The view in one line of words",
                    "title": "Shown",
                    "type": "string",
                },
                "presentation": {
                    "description": (
                        "How the view draws its rows: `rows` or a `table`; a series in"
                        " `order` or over `time`, whose rows are its points; or `lanes`,"
                        " whose rows are its lanes"
                    ),
                    "enum": ["rows", "table", "order", "time", "lanes"],
                    "title": "Presentation",
                    "type": "string",
                },
                "scope": {
                    "description": (
                        "What the view keeps and marks, in words: its focus, its drill,"
                        " its chips"
                    ),
                    "items": {"type": "string"},
                    "title": "Scope",
                    "type": "array",
                },
                "window": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/ViewSpan"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": "The time it reads; none for all time, empty for none of it",
                    "title": "Window",
                },
                "by": {"$ref": "#/$defs/ViewBy"},
                "order": {
                    "description": "The rows' order, in words",
                    "title": "Order",
                    "type": "string",
                },
                "measures": {
                    "items": {"$ref": "#/$defs/ViewMeasure"},
                    "title": "Measures",
                    "type": "array",
                },
                "rows": {
                    "description": "The rows asked for, in the view's order",
                    "items": {"$ref": "#/$defs/ViewRow"},
                    "title": "Rows",
                    "type": "array",
                },
                "total_rows": {
                    "description": "The view's rows, those told and the rest",
                    "title": "Total Rows",
                    "type": "integer",
                },
                "color": {
                    "anyOf": [{"$ref": "#/$defs/ViewColor"}, {"type": "null"}],
                    "description": (
                        "The view's color, by its largest values: in lanes, the"
                        " one their runs are drawn in; none where the view has"
                        " none"
                    ),
                },
                "markers": {
                    "anyOf": [
                        {
                            "items": {"$ref": "#/$defs/ViewMarker"},
                            "type": "array",
                        },
                        {"type": "null"},
                    ],
                    "description": (
                        "A series' markers in range, of the kinds the state's `mk`"
                        " names, every kind where it has none, the earliest first; none"
                        " where the view draws none, as with `mk=none`"
                    ),
                    "title": "Markers",
                },
                "notes": {
                    "description": (
                        "What is not wrong but probably not meant: a part dropped, a"
                        " thing asked for that no row holds, a filter's value that keeps"
                        " no row with the nearest that would, a median over fewer than"
                        " five peers or over none, a range the calls do not reach"
                    ),
                    "items": {"type": "string"},
                    "title": "Notes",
                    "type": "array",
                },
                "cut": _CUT,
            },
            "required": [
                "address",
                "as_of",
                "shown",
                "presentation",
                "scope",
                "window",
                "by",
                "order",
                "measures",
                "rows",
                "total_rows",
                "color",
                "markers",
                "notes",
                "cut",
            ],
            "title": "ViewInWords",
            "type": "object",
        },
        (
            "Read what a view of the dashboard of the projects Pilot manages"
            " shows, from its state, every project's work in it: rows or a"
            " table, a series in order or over time, or lanes. Check a state"
            " you wrote with it before you show it to a person, and give them"
            " the answer's `address`, the same view in its normal form, its"
            " time range fixed. Returns `{address, as_of, shown,"
            " presentation, scope, window, by, order, measures, rows,"
            " total_rows, color, markers, notes, cut}`: the view in one line"
            " of words, its scope, each measure with its definition, its"
            " total, the median the dashboard draws with what it is over and"
            " a series' band at its last point, the leading `rows` and the"
            " `things` asked for, each with its values, their multiple of the"
            " median, its rank, its `drill`, the view a click on it gives,"
            " and its page in Pilot's app, the color's five largest values,"
            " a series' markers in range, of the kinds the state's `mk` names"
            " where it has one, and `notes`, what is not"
            " wrong but probably not meant. A row of calls names its"
            " conversation, and its `drill` opens the dashboard's reader on"
            " it; no answer holds a transcript's text. Times have their"
            " offset; the answer stays within 16 KB and `cut` says what it"
            " left out. A state with faults is refused with every fault at"
            " once, each with its part as written, what is wrong, what is"
            " allowed there and what was probably meant, and an example of"
            " each kind of part refused."
        ),
    ),
}
