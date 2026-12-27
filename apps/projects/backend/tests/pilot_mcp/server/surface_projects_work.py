"""`pilot-projects`' surface pinned with its words (F150.16 to F150.23):
`read_work`."""

from tests.pilot_mcp.server.fields import (
    _AS_OF,
    _BASELINE,
    _CUT,
    _ITS_NAME,
    _NAMED,
    _OF_PROJECT,
    _OPEN,
    _TOKEN,
)

PROJECTS_WORK = {
    "read_work": (
        {
            "properties": {
                "thing": {
                    "description": (
                        "The thing as its token, `<dimension>:<key>`, as `find_work`"
                        " hands it back and a view's focus writes it (e.g."
                        " `psession:<id>`)"
                    ),
                    "minLength": 1,
                    "title": "Thing",
                    "type": "string",
                },
                "sections": {
                    "default": [],
                    "description": (
                        "The sections to answer, of `now`, `figures`, `timeline` and"
                        " `problems`. Omit for all four."
                    ),
                    "items": {
                        "enum": ["now", "figures", "timeline", "problems"],
                        "type": "string",
                    },
                    "title": "Sections",
                    "type": "array",
                },
                "gap_min": {
                    "default": 30,
                    "description": (
                        "The shortest gap between two of its calls the timeline names, in"
                        " minutes. Default: 30."
                    ),
                    "minimum": 1,
                    "title": "Gap Min",
                    "type": "integer",
                },
            },
            "required": ["thing"],
            "title": "read_workArguments",
            "type": "object",
        },
        {
            "$defs": {
                "Against": {
                    "description": "A figure against one set of peers.",
                    "properties": {
                        "baseline": {"$ref": "#/$defs/Baseline"},
                        "times": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": (
                                "The figure's multiple of the peers' median; none on a median of"
                                " 0"
                            ),
                            "title": "Times",
                        },
                        "rank": {
                            "anyOf": [{"type": "integer"}, {"type": "null"}],
                            "description": (
                                "Its rank among the peers and it, the largest first;"
                                " none where it has no value"
                            ),
                            "title": "Rank",
                        },
                        "of": {
                            "description": "How many the peers and it are",
                            "title": "Of",
                            "type": "integer",
                        },
                    },
                    "required": ["baseline", "times", "rank", "of"],
                    "title": "Against",
                    "type": "object",
                },
                "Baseline": _BASELINE,
                "Eta": {
                    "description": (
                        "The time a work item still takes, as its badge in Pilot's app"
                        " shows it."
                    ),
                    "properties": {
                        "line": {
                            "description": (
                                "The badge in words: the time left, or that the step runs longer"
                                " than such work usually takes, or that its run marks it as in"
                                " trouble, after the time left where the badge keeps it"
                            ),
                            "title": "Line",
                            "type": "string",
                        },
                        "kind": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The kind of the running step, as its run published it, the first"
                                " of several; none where it has none"
                            ),
                            "title": "Kind",
                        },
                    },
                    "required": ["line", "kind"],
                    "title": "Eta",
                    "type": "object",
                },
                "Gap": {
                    "description": "A stretch between two of the thing's calls with none in it.",
                    "properties": {
                        "start": {
                            "description": "The call before it, with its offset",
                            "title": "Start",
                            "type": "string",
                        },
                        "end": {
                            "description": "The call that ended it, with its offset",
                            "title": "End",
                            "type": "string",
                        },
                        "seconds": {
                            "description": "Its length, in seconds",
                            "title": "Seconds",
                            "type": "number",
                        },
                        "cause": {
                            "description": (
                                "What covers the most of it: `hold`, Pilot held one of the"
                                " thing's sessions; `ask`, an ask of it was a person's to answer;"
                                " `wait`, it waited on a card or a time; `ci_build`, a call of it"
                                " waited on a CI build; or `unknown`"
                            ),
                            "enum": ["hold", "ask", "wait", "ci_build", "unknown"],
                            "title": "Cause",
                            "type": "string",
                        },
                        "detail": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The hold's kind, the ask's document, the wait's title or the"
                                " build's job and number; none for `unknown`"
                            ),
                            "title": "Detail",
                        },
                        "before": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The name of the part whose call ended it; none where it has none"
                            ),
                            "title": "Before",
                        },
                    },
                    "required": [
                        "start",
                        "end",
                        "seconds",
                        "cause",
                        "detail",
                        "before",
                    ],
                    "title": "Gap",
                    "type": "object",
                },
                "Named": _NAMED,
                "OpenAsks": {
                    "description": "A document whose asks wait on a person.",
                    "properties": {
                        "document": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its title; none where it has none",
                            "title": "Document",
                        },
                        "asks": {
                            "description": "How many of its asks are open",
                            "title": "Asks",
                            "type": "integer",
                        },
                        "since": {
                            "description": (
                                "When the first of them came to the person, with its offset"
                            ),
                            "title": "Since",
                            "type": "string",
                        },
                    },
                    "required": ["document", "asks", "since"],
                    "title": "OpenAsks",
                    "type": "object",
                },
                "Outlier": {
                    "description": "A part far above its role's usual cost.",
                    "properties": {
                        "token": _TOKEN,
                        "name": _ITS_NAME,
                        "role": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its role; none where it has none",
                            "title": "Role",
                        },
                        "cost": {
                            "description": "Its calls' cost, in US dollars",
                            "title": "Cost",
                            "type": "number",
                        },
                        "against": {
                            "$ref": "#/$defs/Against",
                            "description": "Against the ended parts of its role",
                        },
                    },
                    "required": ["token", "name", "role", "cost", "against"],
                    "title": "Outlier",
                    "type": "object",
                },
                "RunSteps": {
                    "description": "The steps a run published.",
                    "properties": {
                        "done": {
                            "description": "How many are done",
                            "title": "Done",
                            "type": "integer",
                        },
                        "of": {
                            "description": "How many it listed",
                            "title": "Of",
                            "type": "integer",
                        },
                        "in_progress": {
                            "description": "The labels of those in progress, in its list's order",
                            "items": {"type": "string"},
                            "title": "In Progress",
                            "type": "array",
                        },
                        "since": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "When the first of those in progress began, with its offset; none"
                                " where none is"
                            ),
                            "title": "Since",
                        },
                    },
                    "required": ["done", "of", "in_progress", "since"],
                    "title": "RunSteps",
                    "type": "object",
                },
                "RunningRun": {
                    "description": (
                        "A run of the thing that still goes: a work item's session or a"
                        " job."
                    ),
                    "properties": {
                        "token": _TOKEN,
                        "name": _ITS_NAME,
                        "steps": {
                            "anyOf": [{"$ref": "#/$defs/RunSteps"}, {"type": "null"}],
                            "description": "The steps it published; none where it published none",
                        },
                        "eta": {
                            "anyOf": [{"$ref": "#/$defs/Eta"}, {"type": "null"}],
                            "description": (
                                "The time it still takes, as its badge in Pilot's app shows it;"
                                " none where the app shows none, as no tool estimates"
                            ),
                        },
                        "open": _OPEN,
                    },
                    "required": ["token", "name", "steps", "eta", "open"],
                    "title": "RunningRun",
                    "type": "object",
                },
                "Trouble": {
                    "description": "A kind of trouble, against the peers' median.",
                    "properties": {
                        "key": {
                            "description": "Its key, as `misses`",
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": "Its name",
                            "title": "Name",
                            "type": "string",
                        },
                        "definition": {
                            "description": "What it is",
                            "title": "Definition",
                            "type": "string",
                        },
                        "count": {
                            "description": "The thing's, 0 where it has none",
                            "title": "Count",
                            "type": "number",
                        },
                        "median": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": "The peers' median count; none where it has no peers",
                            "title": "Median",
                        },
                        "amount": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": (
                                "Its cost, in US dollars; none where the trouble has none"
                            ),
                            "title": "Amount",
                        },
                        "amount_median": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": "The peers' median cost; none where it has none",
                            "title": "Amount Median",
                        },
                        "by": {
                            "description": (
                                "Its count by kind or cause, the most first, where it is split"
                            ),
                            "items": {"$ref": "#/$defs/TroubleSplit"},
                            "title": "By",
                            "type": "array",
                        },
                    },
                    "required": [
                        "key",
                        "name",
                        "definition",
                        "count",
                        "median",
                        "amount",
                        "amount_median",
                        "by",
                    ],
                    "title": "Trouble",
                    "type": "object",
                },
                "TroubleSplit": {
                    "description": "A trouble's share of one kind or cause.",
                    "properties": {
                        "label": {
                            "description": "The kind or the cause",
                            "title": "Label",
                            "type": "string",
                        },
                        "count": {
                            "description": "How many",
                            "title": "Count",
                            "type": "number",
                        },
                        "amount": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": "Their cost, in US dollars; none where it has none",
                            "title": "Amount",
                        },
                    },
                    "required": ["label", "count", "amount"],
                    "title": "TroubleSplit",
                    "type": "object",
                },
                "WorkFigure": {
                    "description": "A figure of the thing.",
                    "properties": {
                        "key": {
                            "description": (
                                "The measure as a view's state writes it, or the time's name, as"
                                " `cost.sum` or `elapsed`"
                            ),
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": "Its name",
                            "title": "Name",
                            "type": "string",
                        },
                        "unit": {
                            "description": "What it is counted in, as `US dollars` or `seconds`",
                            "title": "Unit",
                            "type": "string",
                        },
                        "definition": {
                            "description": "What it is",
                            "title": "Definition",
                            "type": "string",
                        },
                        "value": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": "The thing's; none where it has none",
                            "title": "Value",
                        },
                        "project": {
                            "anyOf": [{"$ref": "#/$defs/Against"}, {"type": "null"}],
                            "description": (
                                "Against the peers of its project; none where no peer has a"
                                " value, and for a project"
                            ),
                        },
                        "every": {
                            "anyOf": [{"$ref": "#/$defs/Against"}, {"type": "null"}],
                            "description": (
                                "Against the peers of every project; none where no peer has a"
                                " value"
                            ),
                        },
                    },
                    "required": [
                        "key",
                        "name",
                        "unit",
                        "definition",
                        "value",
                        "project",
                        "every",
                    ],
                    "title": "WorkFigure",
                    "type": "object",
                },
                "WorkFigures": {
                    "description": "The thing's figures, each against its peers'.",
                    "properties": {
                        "partial": {
                            "description": (
                                "Whether it still runs, so that its figures are partial and grow"
                            ),
                            "title": "Partial",
                            "type": "boolean",
                        },
                        "figures": {
                            "items": {"$ref": "#/$defs/WorkFigure"},
                            "title": "Figures",
                            "type": "array",
                        },
                        "address": {
                            "description": (
                                "The view of the thing among its peers, its time range fixed: the"
                                " link to give a person"
                            ),
                            "title": "Address",
                            "type": "string",
                        },
                    },
                    "required": ["partial", "figures", "address"],
                    "title": "WorkFigures",
                    "type": "object",
                },
                "WorkNow": {
                    "description": "Where the thing stands.",
                    "properties": {
                        "state": {
                            "description": (
                                "`running`; `held`, Pilot holding one of its sessions; `waiting`,"
                                " on a person to answer its asks; or `ended`"
                            ),
                            "enum": ["running", "held", "waiting", "ended"],
                            "title": "State",
                            "type": "string",
                        },
                        "since": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "Since when, with its offset: the hold's start, the first open"
                                " ask's coming to the person, the start of the step in progress"
                                " or the end; none where none says"
                            ),
                            "title": "Since",
                        },
                        "held": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The kind of Pilot's hold while it is held, by its code, as"
                                " `week_halt`; none otherwise"
                            ),
                            "title": "Held",
                        },
                        "asks": {
                            "description": (
                                "The asks a person was handed and has not answered, by document"
                            ),
                            "items": {"$ref": "#/$defs/OpenAsks"},
                            "title": "Asks",
                            "type": "array",
                        },
                        "runs": {
                            "description": "Its runs that still go, the earliest begun first",
                            "items": {"$ref": "#/$defs/RunningRun"},
                            "title": "Runs",
                            "type": "array",
                        },
                        "last_call": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its last call, with its offset; none where it has none",
                            "title": "Last Call",
                        },
                        "ended_at": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "When it ended, with its offset; none while it runs",
                            "title": "Ended At",
                        },
                        "outcome": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "How it ended, in words; none while it runs or where nothing says"
                            ),
                            "title": "Outcome",
                        },
                        "address": {
                            "description": (
                                "The view of the thing drilled into, by its parts, its time range"
                                " fixed: the link to give a person"
                            ),
                            "title": "Address",
                            "type": "string",
                        },
                    },
                    "required": [
                        "state",
                        "since",
                        "held",
                        "asks",
                        "runs",
                        "last_call",
                        "ended_at",
                        "outcome",
                        "address",
                    ],
                    "title": "WorkNow",
                    "type": "object",
                },
                "WorkPart": {
                    "description": "A part of the thing one level down.",
                    "properties": {
                        "token": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "As its token, `<dimension>:<key>`, which `read_work` takes; none"
                                " for its calls in no part"
                            ),
                            "title": "Token",
                        },
                        "name": _ITS_NAME,
                        "start": {
                            "description": "Its first call, with its offset",
                            "title": "Start",
                            "type": "string",
                        },
                        "end": {
                            "description": "Its last call, with its offset",
                            "title": "End",
                            "type": "string",
                        },
                        "active": {
                            "description": (
                                "The seconds from its first call to its last, less what the thing"
                                " was held or waited on a person in them"
                            ),
                            "title": "Active",
                            "type": "number",
                        },
                        "cost": {
                            "anyOf": [{"type": "number"}, {"type": "null"}],
                            "description": "Its calls' cost, in US dollars",
                            "title": "Cost",
                        },
                        "round": {
                            "anyOf": [{"type": "integer"}, {"type": "null"}],
                            "description": (
                                "Its round among the parts that repeat it; none where none says"
                            ),
                            "title": "Round",
                        },
                        "outcome": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "How it ended, in words; none while it runs or where nothing says"
                            ),
                            "title": "Outcome",
                        },
                    },
                    "required": [
                        "token",
                        "name",
                        "start",
                        "end",
                        "active",
                        "cost",
                        "round",
                        "outcome",
                    ],
                    "title": "WorkPart",
                    "type": "object",
                },
                "WorkProblems": {
                    "description": "What is out of the ordinary in the thing.",
                    "properties": {
                        "none": {
                            "description": (
                                "Whether nothing is: no trouble above its peers' median, or above"
                                " none where it has no peers, and no part far above"
                            ),
                            "title": "None",
                            "type": "boolean",
                        },
                        "over": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "What the peers its troubles are set against are, in words; none"
                                " where it has none"
                            ),
                            "title": "Over",
                        },
                        "troubles": {
                            "items": {"$ref": "#/$defs/Trouble"},
                            "title": "Troubles",
                            "type": "array",
                        },
                        "outliers": {
                            "description": (
                                "Its parts far above their role's usual cost, by the outlier rule"
                                " the dashboard draws, the furthest first, five at most"
                            ),
                            "items": {"$ref": "#/$defs/Outlier"},
                            "title": "Outliers",
                            "type": "array",
                        },
                        "more": {
                            "description": "How many more parts are far above",
                            "title": "More",
                            "type": "integer",
                        },
                        "address": {
                            "description": (
                                "The view of its events by kind, its time range fixed: the link"
                                " to give a person"
                            ),
                            "title": "Address",
                            "type": "string",
                        },
                    },
                    "required": [
                        "none",
                        "over",
                        "troubles",
                        "outliers",
                        "more",
                        "address",
                    ],
                    "title": "WorkProblems",
                    "type": "object",
                },
                "WorkTimeline": {
                    "description": "The thing's parts in time, and its gaps.",
                    "properties": {
                        "parts": {
                            "description": "Its parts, in the order they began",
                            "items": {"$ref": "#/$defs/WorkPart"},
                            "title": "Parts",
                            "type": "array",
                        },
                        "gap_min": {
                            "description": "The shortest gap named, in minutes",
                            "title": "Gap Min",
                            "type": "integer",
                        },
                        "gaps": {
                            "description": "Its gaps, the earliest first",
                            "items": {"$ref": "#/$defs/Gap"},
                            "title": "Gaps",
                            "type": "array",
                        },
                        "address": {
                            "description": (
                                "The view of its parts in lanes, its time range fixed: the link"
                                " to give a person"
                            ),
                            "title": "Address",
                            "type": "string",
                        },
                    },
                    "required": ["parts", "gap_min", "gaps", "address"],
                    "title": "WorkTimeline",
                    "type": "object",
                },
            },
            "description": "The digest of a thing of the projects Pilot manages.",
            "properties": {
                "thing": {
                    "description": (
                        "As its token, `<dimension>:<key>`, which `read_work`,"
                        " `read_view`'s `things` and a view's focus take"
                    ),
                    "title": "Thing",
                    "type": "string",
                },
                "kind": {
                    "description": "The dimension it is a value of",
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
                "as_of": _AS_OF,
                "now": {"anyOf": [{"$ref": "#/$defs/WorkNow"}, {"type": "null"}]},
                "figures": {
                    "anyOf": [{"$ref": "#/$defs/WorkFigures"}, {"type": "null"}],
                },
                "timeline": {
                    "anyOf": [{"$ref": "#/$defs/WorkTimeline"}, {"type": "null"}],
                },
                "problems": {
                    "anyOf": [{"$ref": "#/$defs/WorkProblems"}, {"type": "null"}],
                },
                "cut": _CUT,
            },
            "required": [
                "thing",
                "kind",
                "kind_name",
                "name",
                "project",
                "as_of",
                "now",
                "figures",
                "timeline",
                "problems",
                "cut",
            ],
            "title": "WorkDigest",
            "type": "object",
        },
        (
            "Read how a thing of the projects Pilot manages goes, by its"
            " token, as `find_work` hands it back: a project, a session of"
            " Pilot's, a work item's run or a part of its work, of any"
            " project. It answers how the work goes, why it is slow and"
            " whether there are problems, in four sections, all of them"
            " unless `sections` names some. `now`: where it stands, running,"
            " held by Pilot, waiting on a person's answer or ended, since"
            " when and on what, each run that still goes with its steps and"
            " the time it still takes as Pilot's app shows it, its last call,"
            " and when and how it ended. `figures`: its cost, its calls, the"
            " time from its first call to its last, held, waited on a person"
            " and active, its parts and their cost, each against the peers of"
            " its project and of every project, with their median, quartiles"
            " and count and what they are in words, a running thing's"
            " partial. `timeline`: its parts one level down in the order they"
            " began, and each gap between its calls of `gap_min` minutes or"
            " more with its cause. `problems`: each kind of trouble against"
            " its peers' median, and its parts far above their role's usual"
            " cost; `none` where nothing is out of the ordinary. Returns"
            " `{thing, kind, kind_name, name, project, as_of, now, figures,"
            " timeline, problems, cut}`, a section not asked for none, each"
            " section ending on its `address`, the view of it in the"
            " dashboard, the link to give a person. Times have their offset"
            " and a duration is seconds; the answer stays within 16 KB and"
            " `cut` says what it left out. No tool estimates: where the app"
            " shows no time left, neither does this. A thing of a kind no"
            " view opens on, or a key no thing of its kind has, is refused"
            " with the nearest names and an example of a thing."
        ),
    ),
}
