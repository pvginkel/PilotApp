"""Pilot's MCP server (F83): its two surfaces pinned, `pilot-work`'s and
`pilot-store`'s, as a contract the sessions they are handed to are written
against, the bearer it requires, the probes that answer without one, and a
script's lone call with no MCP client (F84.1); and its third,
`pilot-projects` (F150.1 to F150.4), pinned with its words, its door and the
two headers that name its caller."""

import json
import re
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette

from app import models
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from pilot_mcp.api import ENVIRONMENT_HEADER, SESSION_HEADER
from pilot_mcp.server import PROJECTS_PATH, STORE_PATH, WORK_PATH
from tests.support.pilot_mcp import (
    BEARER,
    INSIDE_WORDS,
    PROJECTS_HEADERS,
    PROJECTS_TOKEN,
    TOKEN,
    ApiRoutes,
    TokenEndpoint,
    http_client,
    mcp_session,
    texts,
)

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

# Each tool: its parameters, its result and its description, the words as the
# worker reads them (FM §5 step 1, F65.3, F85, F85.3, F85.4, F85.5, F156.3).
WORK_SURFACE = {
    "register_document": (
        {
            "properties": {"path": _PATH},
            "required": ["path"],
            "title": "register_documentArguments",
            "type": "object",
        },
        {
            "description": "The registered document.",
            "properties": {
                "id": {
                    **_UUID,
                    "description": (
                        "Its item's id on the project's timeline, `attach_file`'s `to`"
                    ),
                    "title": "Id",
                }
            },
            "required": ["id"],
            "title": "RegisteredDocument",
            "type": "object",
        },
        "Register a decision document you wrote, by its file's absolute path under"
        " `/work` in this environment, to put it to the operator on your project's"
        " timeline. The file is read and parsed at once: a path outside `/work`, no"
        " file there, a file over 16 MiB, or a text whose front matter or blocks do"
        " not parse is refused with the reason, each fault with its line, and"
        " nothing is registered; fix the file and register it again. Answers `{id}`,"
        " the document's item id, which `attach_file` takes as `to`. Registering"
        " the same path again in this work item answers the same id. What the"
        " operator reads is the file as your turn leaves it: Pilot reads it again"
        " when your turn ends. Once you have registered your documents and attached"
        " what backs them, end your turn; never wait for the answers. When every"
        " document you registered is answered, Pilot writes each back in place, the"
        " answers in it, and continues this conversation as a new work item with a"
        " message naming the files; registering a revised file then makes a new"
        " document.",
    ),
    "attach_file": (
        {
            "properties": {"path": _MATERIAL, "to": _TO},
            "required": ["path"],
            "title": "attach_fileArguments",
            "type": "object",
        },
        {
            "description": "The attachments the material was copied into.",
            "properties": {
                "ids": {
                    "description": (
                        "Their ids, one per file, a folder's in its files' path order"
                    ),
                    "items": _UUID,
                    "title": "Ids",
                    "type": "array",
                }
            },
            "required": ["ids"],
            "title": "AttachedFiles",
            "type": "object",
        },
        "Copy material that backs a document into Pilot's record, by its absolute"
        " path under `/work` in this environment: a file, or a folder and every file"
        " under it, one attachment per file. Each is copied now, with this"
        " environment and its path as its source; what you change in it later is not"
        " seen. `to` is the id of the item the material backs, usually the one"
        " `register_document` just answered; without it, the material hangs on this"
        " session's own work item. A call that cannot copy every file it names — a"
        " path outside `/work`, no file there, a file over 16 MiB, a folder over the"
        " cap of one call, a `to` that is not an item of your project — attaches"
        " nothing and answers the reason. Answers `{ids}`, the attachments' ids, a"
        " folder's in its files' path order. Once you have registered your"
        " documents and attached what backs them, end your turn; never wait for the"
        " answers.",
    ),
    "set_progress": (
        {
            "$defs": {
                "Step": {
                    "additionalProperties": False,
                    "description": "A step of your work item's list.",
                    "properties": {
                        "code": {
                            "description": (
                                "Your name for the step, unique in the list, at"
                                " most 64 characters: `set_progress_step` takes it"
                            ),
                            "maxLength": 64,
                            "minLength": 1,
                            "title": "Code",
                            "type": "string",
                        },
                        "label": {
                            "description": (
                                "The step's words on the tile, at most 120 characters"
                            ),
                            "maxLength": 120,
                            "minLength": 1,
                            "title": "Label",
                            "type": "string",
                        },
                        "state": {
                            "anyOf": [_STEP_STATE, {"type": "null"}],
                            "default": None,
                            "description": (
                                "`pending`, `active` or `done`; without it, a code"
                                " already on the list keeps its state and a new one"
                                " starts `pending`"
                            ),
                            "title": "State",
                        },
                        "why": {
                            "anyOf": [
                                {"maxLength": 120, "minLength": 1, "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "A short line shown under the step's label, at most"
                                " 120 characters; without it, the step has none"
                            ),
                            "title": "Why",
                        },
                        "kind": {
                            "anyOf": [
                                {"maxLength": 64, "minLength": 1, "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "Your name for the kind of step it is, at most 64"
                                " characters, kept and shown as given: steps of one"
                                " kind are timed together; without it, the step has"
                                " none"
                            ),
                            "title": "Kind",
                        },
                        "duration": {
                            "anyOf": [
                                {
                                    "maximum": 2147483647,
                                    "minimum": 0,
                                    "type": "integer",
                                },
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "On a step this call leaves `done`, the whole"
                                " seconds its work took by your own measure, 0 or"
                                " more"
                            ),
                            "title": "Duration",
                        },
                        "marked": {
                            "anyOf": [{"type": "boolean"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "Whether you hold the step to be in trouble, true or"
                                " false; without it, the step has no mark"
                            ),
                            "title": "Marked",
                        },
                        "conversations": {
                            "anyOf": [
                                {
                                    "items": {
                                        "maxLength": 64,
                                        "minLength": 1,
                                        "type": "string",
                                    },
                                    "maxItems": 100,
                                    "type": "array",
                                },
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "The conversations that did the step's work, each by"
                                " its Claude Code session id of at most 64"
                                " characters, each once, at most 100; without it,"
                                " the step names none"
                            ),
                            "title": "Conversations",
                        },
                    },
                    "required": ["code", "label"],
                    "title": "Step",
                    "type": "object",
                }
            },
            "properties": {
                "steps": {
                    "description": (
                        "Your work item's steps, in order, at most 100; `[]` removes"
                        " the list"
                    ),
                    "items": {"$ref": "#/$defs/Step"},
                    "maxItems": 100,
                    "title": "Steps",
                    "type": "array",
                }
            },
            "required": ["steps"],
            "title": "set_progressArguments",
            "type": "object",
        },
        _PROGRESS,
        "Publish your work item's steps as your run moves through them, shown on its"
        " tile in Pilot: the whole list, in order, each step a `code`, your name for"
        " it, a `label`, its words, a `state`, `pending`, `active` or `done`, and,"
        " where it has one, a `why`, a short line shown under its label, a `kind`,"
        " your name for the kind of step it is, `marked`, whether you hold the step"
        " to be in trouble, `conversations`, the Claude Code session ids of the"
        " conversations that did its work, and, on a step the call leaves `done`, a"
        " `duration`, the whole seconds its work took by your own measure. The list"
        " replaces the one standing: a code already on it keeps its state where you"
        " give none, a new code starts `pending`, a code left out goes, and `[]`"
        " removes the list; a step's label, why, kind, mark and conversations are"
        " as you give them, a step given without one having none. Where the work"
        " grows, add a step; a second round of a step is a step of its own. Pilot"
        " stamps each step's start and end by its own clock, and keeps a step's"
        " kind and duration as its timing when a step on the list that was not done"
        " goes `done` with both, once. An empty or repeated code, an empty label or"
        " why, a state outside the three, a code over 64 characters, a label or a"
        " why over 120, an empty kind or one over 64 characters, a duration that is"
        " not a whole number from 0 to 2147483647 or stands on a step the call"
        " leaves not `done`, a `marked` that is not true or false, a conversation"
        " that is empty, over 64 characters or repeated on its step, over 100"
        " conversations on a step, an unknown field or a list over 100 steps is"
        " refused with the reason, and nothing changes. Answers `{steps}`, the list"
        " as it stands.",
    ),
    "set_progress_step": (
        {
            "properties": {
                "code": {
                    "description": "The code of a step on your work item's list",
                    "maxLength": 64,
                    "minLength": 1,
                    "title": "Code",
                    "type": "string",
                },
                "state": {
                    **_STEP_STATE,
                    "description": "`pending`, `active` or `done`",
                    "title": "State",
                },
            },
            "required": ["code", "state"],
            "title": "set_progress_stepArguments",
            "type": "object",
        },
        _PROGRESS,
        "Move one step of your work item's list to `pending`, `active` or `done`, by"
        " its code, as your run moves through it; every step keeps its place. Pilot"
        " stamps each step's start and end by its own clock. A code not on the list"
        " or a state outside the three is refused with the reason, and nothing"
        " changes; `set_progress` adds a step. Answers `{steps}`, the list as it"
        " stands.",
    ),
    "seed_step_timings": (
        {
            "$defs": {
                "StepTiming": {
                    "additionalProperties": False,
                    "description": "A finished step of a past run.",
                    "properties": {
                        "key": {
                            "description": (
                                "Your name for the timing, unique within the"
                                " repository, at most 200 characters: publishing it"
                                " again replaces the timing"
                            ),
                            "maxLength": 200,
                            "minLength": 1,
                            "title": "Key",
                            "type": "string",
                        },
                        "kind": {
                            "description": (
                                "Your name for the kind of step it was, at most 64"
                                " characters, as `set_progress` takes a step's:"
                                " steps of one kind are timed together"
                            ),
                            "maxLength": 64,
                            "minLength": 1,
                            "title": "Kind",
                            "type": "string",
                        },
                        "ended_at": {
                            "description": (
                                "When the step ended, a date and time with its offset"
                            ),
                            "format": "date-time",
                            "title": "Ended At",
                            "type": "string",
                        },
                        "duration": {
                            "description": (
                                "The whole seconds the step's work took by the run's"
                                " own measure, 0 or more"
                            ),
                            "maximum": 2147483647,
                            "minimum": 0,
                            "title": "Duration",
                            "type": "integer",
                        },
                        "listed_ahead": {
                            "anyOf": [{"type": "boolean"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "Whether the step stood pending on its run's list"
                                " before it began, true or false; without it,"
                                " unknown"
                            ),
                            "title": "Listed Ahead",
                        },
                    },
                    "required": ["key", "kind", "ended_at", "duration"],
                    "title": "StepTiming",
                    "type": "object",
                }
            },
            "properties": {
                "timings": {
                    "description": "The timings, each key once, 1 to 1,000",
                    "items": {"$ref": "#/$defs/StepTiming"},
                    "maxItems": 1000,
                    "minItems": 1,
                    "title": "Timings",
                    "type": "array",
                }
            },
            "required": ["timings"],
            "title": "seed_step_timingsArguments",
            "type": "object",
        },
        {
            "description": "The timings written.",
            "properties": {
                "timings": {
                    "description": "Their number",
                    "title": "Timings",
                    "type": "integer",
                }
            },
            "required": ["timings"],
            "title": "SeededStepTimings",
            "type": "object",
        },
        "Publish the finished steps of past runs in your work item's repository as"
        " timings, which Pilot keeps beside the ones `set_progress` leaves of a"
        " run's steps: each timing a `key`, your name for it, unique within the"
        " repository, a `kind`, your name for the kind of step it was, as"
        " `set_progress` takes a step's, `ended_at`, when the step ended, a date and"
        " time with its offset, a `duration`, the whole seconds its work took by the"
        " run's own measure, and, where you know it, `listed_ahead`, whether the"
        " step stood pending on its run's list before it began. The timings hang on"
        " this work item, in its repository: its own, else its environment's. A key"
        " the repository has a timing of already, whichever work item published it,"
        " has that timing replaced whole, a `listed_ahead` you leave out leaving"
        " none. Pilot reads nothing out of a key, and a timing takes no mark. A call"
        " takes 1 to 1,000 timings; publish more in several calls. A work item"
        " placed in no repository, a key repeated in the call, an empty key or one"
        " over 200 characters, an empty kind or one over 64 characters, an"
        " `ended_at` that is not a text of a date and time with its offset, a"
        " duration that is not a whole number from 0 to 2147483647, a"
        " `listed_ahead` that is not true or false, an unknown field, no timings or"
        " over 1,000 is refused with the reason, and nothing is written. Answers"
        " `{timings}`, the number of timings written.",
    ),
    "register_debrief": (
        {
            "$defs": {
                "DebriefEntry": {
                    "additionalProperties": False,
                    "description": "One account of your work item's debrief.",
                    "properties": {
                        "section": {
                            "description": (
                                "The name of the part of the run it ran in, at most"
                                " 120 characters: consecutive entries of one name"
                                " show as one section"
                            ),
                            "maxLength": 120,
                            "minLength": 1,
                            "title": "Section",
                            "type": "string",
                        },
                        "round": {
                            "description": "Its round of that part, 1 or more",
                            "maximum": 2147483647,
                            "minimum": 1,
                            "title": "Round",
                            "type": "integer",
                        },
                        "role": {
                            "description": "Whose account it is, at most 64 characters",
                            "maxLength": 64,
                            "minLength": 1,
                            "title": "Role",
                            "type": "string",
                        },
                        "duration": {
                            "description": "The time its turn took, in whole seconds",
                            "maximum": 2147483647,
                            "minimum": 0,
                            "title": "Duration",
                            "type": "integer",
                        },
                        "words": {
                            "anyOf": [
                                {"maxLength": 4000, "minLength": 1, "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "The account, in its own words, at most 4,000"
                                " characters; none with `passed`"
                            ),
                            "title": "Words",
                        },
                        "passed": {
                            "anyOf": [{"type": "boolean"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "A pass or a fail in place of words; none with `words`"
                            ),
                            "title": "Passed",
                        },
                        "why": {
                            "anyOf": [
                                {"maxLength": 120, "minLength": 1, "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "On an entry that opens a round past the first, why"
                                " that round was needed, at most 120 characters"
                            ),
                            "title": "Why",
                        },
                    },
                    "required": ["section", "round", "role", "duration"],
                    "title": "DebriefEntry",
                    "type": "object",
                }
            },
            "properties": {
                "debrief": {
                    "description": (
                        "Your account of how the run went, in your own words, at"
                        " most 16,000 characters"
                    ),
                    "maxLength": 16000,
                    "minLength": 1,
                    "title": "Debrief",
                    "type": "string",
                },
                "entries": {
                    "description": "The run's accounts, in order, 1 to 500",
                    "items": {"$ref": "#/$defs/DebriefEntry"},
                    "maxItems": 500,
                    "minItems": 1,
                    "title": "Entries",
                    "type": "array",
                },
                "subject": {
                    "anyOf": [
                        {"maxLength": 120, "minLength": 1, "type": "string"},
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "What your debrief is an account of, as your workflow names"
                        " it, at most 120 characters: the debriefs of one subject"
                        " come together in one notice, titled with it"
                    ),
                    "title": "Subject",
                },
                "completes": {
                    "default": True,
                    "description": (
                        "Whether your debrief completes its subject's account, true"
                        " where left out; false where a later debrief of the same"
                        " subject completes it, which takes a subject"
                    ),
                    "title": "Completes",
                    "type": "boolean",
                },
                "figures": {
                    "anyOf": [
                        {"maxLength": 8000, "minLength": 1, "type": "string"},
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "The run's figures as your workflow gives them, at most"
                        " 8,000 characters: Pilot reads them with your debrief and"
                        " shows them nowhere"
                    ),
                    "title": "Figures",
                },
            },
            "required": ["debrief", "entries"],
            "title": "register_debriefArguments",
            "type": "object",
        },
        {
            "description": "The debrief stored.",
            "properties": {
                "entries": {
                    "description": "The number of its entries",
                    "title": "Entries",
                    "type": "integer",
                }
            },
            "required": ["entries"],
            "title": "RegisteredDebrief",
            "type": "object",
        },
        "Hand Pilot your work item's debrief, once, before your turn ends:"
        " `debrief`, your own account of how the run went, and `entries`, every"
        " account of the run in order, each with the `section` of the run it ran in,"
        " its `round` of that part, its `role`, its `duration` in whole seconds, at"
        " most one of its `words` and `passed`, a pass or a fail, and, on an entry"
        " that opens a round past the first, its `why`; with it, `subject`, what the"
        " debrief is an account of, `completes`, false where a later debrief of the"
        " same subject completes it, and `figures`, the run's figures as your"
        " workflow gives them. Pilot stores them as you give them and shows them"
        " behind the work item's Debrief once your turn ends, the figures nowhere; a"
        " subject's debriefs come together in one notice on the project's timeline"
        " once Pilot's pass after the turn of the work item whose debrief completes"
        " it has ended. A second call is refused with the reason, and nothing"
        " changes. A call outside the limits —"
        " an empty debrief or one over 16,000 characters, no entries or over 500, an"
        " empty section, role, words or why, a section or a why over 120 characters,"
        " a role over 64, words over 4,000, a round under 1, a duration under 0, both"
        " words and passed, an unknown field in an entry, an empty subject or one"
        " over 120 characters, `completes` false without a subject, empty figures or"
        " ones over 8,000 characters — is refused with each fault, and nothing is"
        " stored. Answers `{entries}`, the number of entries stored.",
    ),
}

WORK_INSTRUCTIONS = (
    "Pilot, the project manager that started this session to do a work item of its"
    " project. Write each decision document your work produces as a file under"
    " `/work`, register it with `register_document` and attach what backs it with"
    " `attach_file`, then end your turn: never wait for the answers. Pilot reads"
    " each registered document again when your turn ends and puts it to the"
    " operator; once every one is answered, Pilot writes the answered files back in"
    " place and continues this conversation with a message naming them."
)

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

# Each tool: its parameters, its result and its description, the words as the
# brain reads them (TD §4.5, F86).
STORE_SURFACE = {
    "add_item": (
        {
            "$defs": {"NewItem": _NEW_ITEM},
            "properties": {
                "item": {
                    "$ref": "#/$defs/NewItem",
                    "description": "The item, in `timeline.json`'s shape",
                }
            },
            "required": ["item"],
            "title": "add_itemArguments",
            "type": "object",
        },
        {
            "description": "The item added.",
            "properties": {
                "id": {
                    **_UUID,
                    "description": "Its id, as `timeline.json` gives it",
                    "title": "Id",
                },
                "path": {
                    "anyOf": [{"type": "string"}, {"type": "null"}],
                    "description": (
                        "A prose item's file, its absolute path, which you fill; none"
                        " for a work item or a wait"
                    ),
                    "title": "Path",
                },
                "state": {
                    "anyOf": [
                        {"enum": ["starting", "held"], "type": "string"},
                        {"type": "null"},
                    ],
                    "description": (
                        "A work item's session: `starting`, or `held` at the gate;"
                        " none for a prose item or a wait"
                    ),
                    "title": "State",
                },
                "held": {
                    "anyOf": [
                        {
                            "enum": [
                                "week_halt",
                                "five_hour_halt",
                                "paused",
                                "controller_unreachable",
                                "slot",
                            ],
                            "type": "string",
                        },
                        {"type": "null"},
                    ],
                    "description": (
                        "Why a held work item waits: the week's or the five-hour"
                        " usage halt holds work items, the project is paused, the"
                        " controller is unreachable, or no slot is free; none"
                        " otherwise"
                    ),
                    "title": "Held",
                },
                "effect": _EFFECT,
            },
            "required": ["id", "path", "state", "held", "effect"],
            "title": "Added",
            "type": "object",
        },
        "Add an item to the project's timeline. A prose item is minted with its"
        " file under the project's folder, born with `title` in its front matter"
        " and `step`, `urgent`, `for` and `summary` beside it, and its `path`"
        " answered for you to fill; a short one may come whole as `markdown`,"
        " minted with it. A work item is started on add, on your placement, its"
        " first turn your `brief` followed by Pilot's own lines: by `repo`, in an"
        " environment Pilot makes from it, or by `environment`, an environment's"
        " id, in that environment as it stands. One placed by `environment` names"
        " no `repo`: Pilot never makes, takes, renames or resets its environment,"
        " starts it when it is stopped, and stops it again once nothing runs"
        " there only where it started it. `state` answers whether it is `starting`"
        " or `held` at the gate, and `held` why — say so to the person. A work"
        " item that does actions you claimed, of workers' documents or of items"
        " you added, names them in `claims`: each stays open and yours until its"
        " `done`, its line naming this work item, the latest that names it, and"
        " an item you added is done, with no undo, once its last open block's"
        " `done` is written. A work item that checks a fact for blocks you"
        " left unanswered names them in `researches`: each line names this work"
        " item, the latest that names it, and the job after its turn gives them"
        " to you to route. A work item that takes another's place, the same work"
        " started anew, names that one in `replaces`, with `reason`: it is closed"
        " for good first, in the same call, as `stop_work` with `reason` closes"
        " it, from any state that close takes, and its slot is free for the new"
        " one, which takes from it each of `cwd`, `model` and `reasoning_effort`"
        " you leave out, and its placement, its `repo` or its `environment`, where"
        " you name neither, but never its `agent`. A wait is recorded with its"
        " `title`, a card wait's"
        " `cards` and `states` or a timed wait's `due_at`, and is fixed from then"
        " on: Pilot fires it and never closes it; you close it with your own"
        " `mark` `done` and its `note`, and to change it you close it and add"
        " another. A field the kind does not take or one it needs missing, a work"
        " item that names both `repo` and `environment`, or neither without"
        " `replaces`, the store's environment or one the controller does not"
        " have, a text"
        " with no title or with faults, a wait's list empty or naming one twice, a"
        " card that is no ticket id, a due time not ahead, an attachment or a plan"
        " task not of your project, material that cannot be copied, a claim that"
        " is not an open action of a registered document or of an item you added"
        " of your project, a research of a block that is answered or not in an"
        " open registered"
        " document of your project, `replaces` without `reason` or not of your"
        " project, a close of it `stop_work` would refuse, or a start the project"
        " refuses is refused with the reason, each fault with its line, and"
        " nothing is added or closed."
        " Answers `{id, path, state, held, effect}`.",
    ),
    "attach_file": (
        {
            "properties": {
                "source": {
                    "description": (
                        "The material's environment and its absolute path there,"
                        " `<environment>:<path>`: a file, or a folder's every file"
                        " under it"
                    ),
                    "pattern": r"^[^:\s/]+:/.*$",
                    "title": "Source",
                    "type": "string",
                },
                "to": {
                    "anyOf": [_UUID, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The id of the item it hangs on, an item of your project;"
                        " none in a draft's definition chat"
                    ),
                    "title": "To",
                },
            },
            "required": ["source"],
            "title": "attach_fileArguments",
            "type": "object",
        },
        {
            "description": "The attachments the material was copied into.",
            "properties": {
                "ids": {
                    "description": (
                        "Their ids, one per file, a folder's in its files' path order"
                    ),
                    "items": _UUID,
                    "title": "Ids",
                    "type": "array",
                },
                "effect": _EFFECT,
            },
            "required": ["ids", "effect"],
            "title": "AttachedMaterial",
            "type": "object",
        },
        "Copy outside material into Pilot's record — a design record whole or in"
        " part, a file the person points you at — from any environment of the"
        " fleet, by `<environment>:<path>`: a file, or a folder and every file"
        " under it, one attachment per file, all of one batch, each with its"
        " source. Each is copied now; what changes there later is not seen. `to`"
        " is the item it hangs on; in a draft's definition chat give none: the"
        " material hangs on nothing until Create project hangs it on the opening."
        " A call that cannot copy every file it names — no `to` outside a draft's"
        " definition chat, a `to` not of your project, an environment the"
        " controller does not have, a path outside `/work`, no file there, a file"
        " over 16 MiB, a folder over the cap of one call — attaches nothing and"
        " answers the reason. Answers `{ids, effect}`, the attachments' ids, a"
        " folder's in its files' path order, and the call's effect line.",
    ),
    "answer": (
        {
            "properties": {
                "block": {
                    "description": (
                        "The block's id, `<item id>/<local id>`; in a draft's"
                        " definition chat, `project.md/<local id>` for a block of"
                        " the draft"
                    ),
                    "pattern": r"^(?:[0-9A-Fa-f-]{36}|project\.md)/\S+$",
                    "title": "Block",
                    "type": "string",
                },
                "value": {
                    "description": (
                        "The answer: an option's label, `Agree`, `Yes`, `No`, the"
                        " person's own words, or `deferred` with `to`"
                    ),
                    "minLength": 1,
                    "title": "Value",
                    "type": "string",
                },
                "for": {
                    "description": "The handle of the person whose answer it is",
                    "minLength": 1,
                    "title": "For",
                    "type": "string",
                },
                "note": _optional("Note", "Their words, as they gave them"),
                "to": _optional(
                    "To",
                    "With `deferred`: the id of the plan's task the block returns"
                    " at, or `plan`, the project's end",
                ),
            },
            "required": ["block", "value", "for"],
            "title": "answerArguments",
            "type": "object",
        },
        _RECORDED,
        "Record a person's answer to a block, given in the chat, on their behalf:"
        " `for` names them by handle, `value` is the answer and `note` their words."
        " A deferral they ask for is `deferred` with `to`. It is their answer,"
        " through the chat; it replaces the block's answer, yours included, while"
        " the item is open, and the answer to an item's one block is its Done,"
        " which they can undo, but on an item you added: you carry that Done out"
        " in this turn, and it has no undo. In a draft's definition chat, a block"
        " of the draft is"
        " `project.md/<local id>`; its answer has no undo, and answering it again"
        " replaces it. A block not of your project, a block of `project.md`"
        " outside its draft's definition chat, a `for` that names no person, an"
        " answer the block does not take, an item that is done, or a registered"
        " document whose file has not been read yet is refused with the reason,"
        " and nothing is recorded. Answers `{effect}`, the call's effect line.",
    ),
    "mark": (
        {
            "properties": {
                "item": {**_ITEM, "description": "The item's id"},
                "mark": {
                    "description": (
                        "`done` on a document or a wait, `read` on a notice or"
                        " a debrief's notice, `reviewed` on a review"
                    ),
                    "enum": ["done", "read", "reviewed"],
                    "title": "Mark",
                    "type": "string",
                },
                "for": _optional(
                    "For",
                    "The handle of the person the mark is for; without it, your"
                    " own `done`",
                    minLength=1,
                ),
                "note": _optional(
                    "Note",
                    "Your words at a wait's close, shown on its line: what you"
                    " read and when, and the action after it started",
                    minLength=1,
                ),
            },
            "required": ["item", "mark"],
            "title": "markArguments",
            "type": "object",
        },
        _RECORDED,
        "Mark an item on behalf of the person `for` names: `done` on a document,"
        " its unanswered blocks answered with their recommendations as Done"
        " answers them; `read` on a notice or a debrief's notice; `reviewed` on a"
        " review. Without `for`,"
        " the mark is your own, and only `done`, on a document you settled whole,"
        " every block of it answered, and on a registered document of one block,"
        " whatever its kind, once that block is answered or deferred: a claimed"
        " action counts once its `done` is written; and on an open wait, with your"
        " `note`, which closes it for good. A registered document's Done writes its"
        " answers back and resumes its worker once none of its run's documents is"
        " open. A `done` or `reviewed` for a person on an item you added is yours"
        " to carry out in this turn, and has no undo. An item not of your"
        " project, a `for` that names no person, a mark"
        " its kind does not take, an item that is done, a document with a block"
        " neither answered nor recommended, or, without `for`, one with a block"
        " unanswered or a claimed action not yet done, a wait's mark with `for` or"
        " without a `note`, or a `note` on any other item is refused with the"
        " reason, and nothing is marked. Answers `{effect}`, the call's effect"
        " line.",
    ),
    "cancel_ask": (
        {
            "properties": {
                "item": {**_ITEM, "description": "The ask's item id"},
                "for": {
                    "description": (
                        "The handle of the person on whose word it is called off"
                    ),
                    "minLength": 1,
                    "title": "For",
                    "type": "string",
                },
            },
            "required": ["item", "for"],
            "title": "cancel_askArguments",
            "type": "object",
        },
        _RECORDED,
        "Call off an ask you added, once a person says in the chat that it is"
        " obsolete: `for` names them by handle. The ask is a decision, a"
        " confirmation, a question, an action or a document that an `add_item` of"
        " yours added. It is closed as cancelled, by them, its blocks left as they"
        " stand: its line shows the cancelled mark, it has no undo, and no job"
        " follows it. Never call one off on your own word. A document a work"
        " item's run registered is refused: the Cancel on its page, which ends"
        " that run, is the one way to call it off. An item not of your project, a"
        " `for` that names no person, a notice, a work item, a wait, an item no"
        " `add_item` of yours added, or one that is done is refused with the"
        " reason, and nothing is closed. Answers `{effect}`, the call's effect"
        " line.",
    ),
    "stop_work": (
        {
            "properties": {
                "item": {**_ITEM, "description": "The work item's id"},
                "reason": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "Why the work item is closed for good, in a line its done"
                        " line carries: give it for a work item you replaced or one a"
                        " person dropped, and"
                        " leave it out to stop one a person may resume"
                    ),
                    "title": "Reason",
                },
            },
            "required": ["item"],
            "title": "stop_workArguments",
            "type": "object",
        },
        _RECORDED,
        "Stop a work item's session that runs, is starting or is held at the gate,"
        " or one whose turn ended under a usage halt or the project's pause, to be"
        " carried on once it lifts: a runaway session, or one a correction makes"
        " moot. A turn in flight is interrupted and the conversation kept; the item"
        " shows it stopped by Pilot, and a person can resume it. With `reason`,"
        " the work item is closed for good in the same act: one you replaced with"
        " another, or one a person dropped with nothing in its place, their words"
        " the reason, which nobody is to resume. One of these is stopped first; one"
        " stopped earlier, one that failed, and one whose turn ended waiting on its"
        " documents, the latest run of its conversation while a document of that"
        " conversation is open, are closed as they stand. It is done as cancelled,"
        " by you: its line shows the cancelled mark and your reason, it waits on"
        " nobody, and it takes no Resume and no undo. The documents its run put to"
        " a person stay open, and their answers continue nothing. An item not of"
        " your project, one that is no work item, a job of yours, or one whose"
        " session is none of these is refused with the reason; so is, with"
        " `reason`, one done otherwise: closed already, done any other way, its"
        " conversation gone on to a later run, or none of its conversation's"
        " documents open; and one of an archived project. Answers `{effect}`, the"
        " call's effect line.",
    ),
    "add_researches": (
        {
            "properties": {
                "item": {
                    **_ITEM,
                    "description": "The work item's id, a worker's run already going",
                },
                "blocks": {
                    "description": (
                        "The blocks of workers' documents you left unanswered, by"
                        " their ids, `<item id>/<local id>`"
                    ),
                    "items": {"pattern": r"^[0-9A-Fa-f-]{36}/\S+$", "type": "string"},
                    "minItems": 1,
                    "title": "Blocks",
                    "type": "array",
                },
            },
            "required": ["item", "blocks"],
            "title": "add_researchesArguments",
            "type": "object",
        },
        {
            "description": "The blocks the work item is named for.",
            "properties": {
                "blocks": {
                    "description": (
                        "Their ids, `<item id>/<local id>`: every block whose line"
                        " names the work item, the latest that names it, this call's"
                        " among them, in timeline order"
                    ),
                    "items": {"type": "string"},
                    "title": "Blocks",
                    "type": "array",
                }
            },
            "required": ["blocks"],
            "title": "Researched",
            "type": "object",
        },
        "Name blocks you left unanswered to a work item already going, as"
        " `add_item`'s `researches` names them for a new one: a worker's run that"
        " checks a fact their answers rest on, or whose change the run that asked"
        " them needs before it resumes, an image built or its environment"
        " restarted onto it. Each block's line names this work item, the latest"
        " that names it, and the block is held through its run as a researched"
        " block is; the job after its turn gives them to you to route. Nothing"
        " holds the asking run's resume but the blocks you leave unanswered. A"
        " work item not of your project, one that is no work item, a job of"
        " yours, one that is done or not going on, a block that is answered or not"
        " in an open registered document of your project, one named twice, or one"
        " this work item names already is refused with the reason, and nothing is"
        " named. Answers `{blocks}`, every block whose line names this work item.",
    ),
    "finish": (
        {
            "properties": {
                "archive": {
                    "default": False,
                    "description": (
                        "True on the operator's Finish and archive: the project is"
                        " archived with the finish. Without it, the app asks them"
                        " whether to archive it; an unattended project is archived"
                        " either way"
                    ),
                    "title": "Archive",
                    "type": "boolean",
                }
            },
            "title": "finishArguments",
            "type": "object",
        },
        _RECORDED,
        "Finish the project, as the project menu's Finish does: only on the"
        " operator's Finish, or Finish and archive, on the decision you asked"
        " once the plan's last task was done; on an unattended project, as your"
        " brief says it is, instead of asking that decision, once your sweep is"
        " clean. Every open item is closed unanswered, auto pilot is switched off"
        " and a pause lifted, and every session of the project that runs, is"
        " starting or is held is stopped, this one's turn among them once the call"
        " is recorded. The app then asks the operator whether to archive the"
        " project. With `archive`, only where they chose Finish and archive on"
        " that decision, the project is archived in the same act, as their"
        " Archive, and that question is not asked. An unattended project is"
        " archived in the same act whatever `archive` says, by Pilot, and nobody"
        " is asked. A project that is a draft, finished or archived is refused"
        " with the reason. Answers `{effect}`, the call's effect line.",
    ),
    "ask_writer": (
        {
            "properties": {
                "block": {
                    **_BLOCK,
                    "description": (
                        "The block's id, `<item id>/<local id>`, its item a"
                        " registered document"
                    ),
                },
                "question": {
                    "description": "The question, in the words the writer is to read",
                    "minLength": 1,
                    "title": "Question",
                    "type": "string",
                },
            },
            "required": ["block", "question"],
            "title": "ask_writerArguments",
            "type": "object",
        },
        {
            "description": "The document's blocks its writer is asked about.",
            "properties": {
                "blocks": {
                    "description": (
                        "Their local ids, the block this call asked about among"
                        " them, in their order in the document"
                    ),
                    "items": {"type": "string"},
                    "title": "Blocks",
                    "type": "array",
                }
            },
            "required": ["blocks"],
            "title": "Asked",
            "type": "object",
        },
        "Ask the writer of a registered document about one of its blocks that you"
        " cannot read and the record does not answer: what it asks, which option"
        " the writer means, what a thing it names is. Only the pre-ruling pass"
        " asks, once a block, in one round per worker turn: the pass's questions"
        " go to the writer together when its turn ends, and the pass after the"
        " writer's answer, or a retry of a pass that asked, asks nothing. The"
        " question is recorded on the document with your turn, and the"
        " document's line says that Pilot asked its writer. A block whose item"
        " is no registered document of your project or is done, one answered or"
        " asked about already, a call from the chat, or a call in a pass that"
        " asks nothing is refused with the reason, and nothing is recorded."
        " Answers `{blocks}`, the document's blocks its writer is asked about.",
    ),
    "write_notable": (
        {
            "properties": {
                "text": {
                    "description": (
                        "What is notable about the stage, in your words, Markdown,"
                        " at most 16,000 characters"
                    ),
                    "maxLength": 16000,
                    "minLength": 1,
                    "title": "Text",
                    "type": "string",
                },
            },
            "required": ["text"],
            "title": "write_notableArguments",
            "type": "object",
        },
        {
            "description": "What the call did to your lines on the debrief.",
            "properties": {
                "outcome": {
                    "description": (
                        "`written` where none stood, `replaced` where some stood"
                    ),
                    "enum": ["written", "replaced"],
                    "title": "Outcome",
                    "type": "string",
                }
            },
            "required": ["outcome"],
            "title": "Written",
            "type": "object",
        },
        "Write your lines on the debrief your brief carries: what is notable about"
        " the stage, which the debrief's notice shows the operator above the debrief"
        " itself. Only the job after a work item's turn writes them, on that work"
        " item's debrief, which the call does not name; a later call, a retry's"
        " included, replaces the lines standing. Nothing of them goes back to the"
        " worker. A call from the chat or from any other job, one after a turn that"
        " gave no debrief, or lines that are empty or over 16,000 characters are"
        " refused with the reason, and nothing is written. Answers `{outcome}`:"
        " `written` or `replaced`.",
    ),
    "note": (
        {
            "properties": {
                "item": {**_ITEM, "description": "The document's item id"},
                "block": {
                    "anyOf": [
                        {"pattern": _BLOCK["pattern"], "type": "string"},
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "The block's id, `<item id>/<local id>`, a block of the item;"
                        " leave it out for a note on the document as a whole"
                    ),
                    "title": "Block",
                },
                "text": _optional_text(
                    "Text",
                    "What you know that bears on the answer and the document does"
                    " not say, in a few lines of Markdown",
                ),
                "suggested_answer": _optional_text(
                    "Suggested Answer",
                    "The answer you would give where it is not the one the writer"
                    " recommends: an option's label, `Agree`, `Yes`, `No` or free"
                    " words",
                ),
                "suggested_note": _optional_text(
                    "Suggested Note",
                    "The note you suggest beside that answer, or for an action's Done",
                ),
                "offer": _optional_text(
                    "Offer",
                    "The work you would do about an open action on the person's"
                    " word, in a line: the action itself or something beside it",
                ),
            },
            "required": ["item"],
            "title": "noteArguments",
            "type": "object",
        },
        _STANDING,
        "Put your note on a block of an open document of your project, an ask a"
        " person answers, or without `block` on the document as a whole: what you"
        " know that bears on the answer and the document does not say. Write one"
        " only by exception: a `suggested_answer`, with its `suggested_note`, where"
        " you would answer otherwise than the writer recommends; `text` alone where"
        " you know something that could change the answer; an `offer` where you"
        " would do work about an open action on the person's word. None to say a"
        " block is fine or that you agree. The note stands beside the document,"
        " never in its text, and nothing of it goes back to the writer. A"
        " `suggested_answer` that is not the answer the block's recommendation"
        " would record takes that recommendation away: Done records none for the"
        " block, and is refused while it is unanswered. A later"
        " note on the same block, or on the document as a whole, replaces the one"
        " standing there; a call with none of `text`, `suggested_answer`,"
        " `suggested_note` and `offer` takes it off. An item not of your project,"
        " one with no block or that is done, a block not of the item, one you"
        " answered, one a work item's run holds unless you are the job after that"
        " run's turn, a suggested answer on an action with no options, an offer on"
        " anything but an open action, anything but `text` on the document as a"
        " whole, or a call that takes off a note where none stands is refused with"
        " the reason, and nothing is written. Answers `{outcome}`: `written`,"
        " `replaced` or `withdrawn`.",
    ),
    "alert": (
        {
            "properties": {
                "item": {**_ITEM, "description": "The document's item id"},
                "text": _optional_text(
                    "Text",
                    "What to answer first and what this document's Send starts, in a"
                    " line or two",
                ),
                "awaits": {
                    "anyOf": [
                        {"pattern": _BLOCK["pattern"], "type": "string"},
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "The ask to answer first, `<item id>/<local id>`, a block of"
                        " another open item of your project"
                    ),
                    "title": "Awaits",
                },
            },
            "required": ["item"],
            "title": "alertArguments",
            "type": "object",
        },
        _STANDING,
        "Put an alert on an open document of your project whose Send starts work"
        " that another open ask must come before: `awaits` names that ask and"
        " `text` says what to answer first and what the Send starts, the two given"
        " together. It stops no Send, and shows while this item and the item of"
        " the ask it awaits are both open. A later alert on the same document replaces"
        " the one standing; a call with neither takes it off. An item not of your"
        " project, a work item, a wait, a debrief's notice or an item that is done,"
        " an `awaits` of the item itself, of an item not of your project or that is"
        " done, or that its item does not hold, `text` or `awaits` alone, or a call"
        " that takes off an alert where none stands is refused with the reason, and"
        " nothing is written. Answers `{outcome}`: `written`, `replaced` or"
        " `withdrawn`.",
    ),
}

STORE_INSTRUCTIONS = (
    "Pilot, the project manager, whose brain this session is, for the one project"
    " `$PILOT_PROJECT` names. These tools are the one door to Pilot's record"
    " beyond the files of the project's folder: each acts on that project alone,"
    " and only while your turn runs. An `item` is an item's id and a `block` a"
    " block's, `<item id>/<local id>`: the item's id as `timeline.json` gives it,"
    " the block's local id as its fence does; `add_item` alone takes the item"
    " itself, in `timeline.json`'s shape. A call the record refuses changes"
    " nothing and answers the reason."
)

_SURFACES = [
    pytest.param(WORK_PATH, WORK_SURFACE, WORK_INSTRUCTIONS, id="pilot-work"),
    pytest.param(STORE_PATH, STORE_SURFACE, STORE_INSTRUCTIONS, id="pilot-store"),
]

_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}

_ACCEPT = {"Accept": "application/json, text/event-stream"}


def _words(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.anyio
class TestTheSurface:
    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_tools_are_pinned(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        async with mcp_session(mcp_app, path=path) as (session, _):
            tools = (await session.list_tools()).tools

        surface = {
            tool.name: (
                tool.inputSchema,
                tool.outputSchema,
                _words(tool.description or ""),
            )
            for tool in tools
        }
        assert surface == pinned
        assert routes.calls == []

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_store_tools_alone_are_marked_to_load_up_front(
        self,
        mcp_app: Starlette,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        """Each of `pilot-store`'s twelve tools carries the `_meta` on which
        Claude Code loads a tool with no ToolSearch before it, and no tool of
        the worker's carries any (P-403)."""
        async with mcp_session(mcp_app, path=path) as (session, _):
            tools = (await session.list_tools()).tools

        mark = {"anthropic/alwaysLoad": True} if path == STORE_PATH else None
        assert {tool.name: tool.meta for tool in tools} == dict.fromkeys(pinned, mark)
        assert len(STORE_SURFACE) == 12

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_server_is_pilot_with_its_instructions(
        self,
        mcp_app: Starlette,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        async with mcp_session(mcp_app, path=path) as (_, initialized):
            pass

        assert initialized.serverInfo.name == "pilot"
        assert initialized.instructions == instructions


@pytest.mark.anyio
class TestTheBearer:
    @pytest.mark.parametrize(
        "authorization",
        [None, "Bearer ", "Bearer   ", "bearer worker-token", "Basic worker-token"],
    )
    @pytest.mark.parametrize("path", [WORK_PATH, STORE_PATH])
    async def test_a_request_with_no_bearer_is_refused(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        authorization: str | None,
        path: str,
    ) -> None:
        headers = {} if authorization is None else {"Authorization": authorization}
        async with http_client(mcp_app, headers) as http:
            response = await http.post(path, json=_INITIALIZE, headers=_ACCEPT)

        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json() == {
            "error": (
                "Cannot call Pilot's MCP server because the request carries no bearer"
            ),
            "details": {
                "message": (
                    "Send the session's PILOT_TOKEN as `Authorization: Bearer <token>`"
                )
            },
            "code": "AUTHENTICATION_REQUIRED",
        }
        assert routes.calls == []

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_a_bearer_is_admitted_without_its_check(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        headers = {"Authorization": "Bearer a-token-no-session-has"}
        async with mcp_session(mcp_app, headers, path) as (session, _):
            tools = (await session.list_tools()).tools

        assert {tool.name for tool in tools} == set(pinned)
        assert routes.calls == []

    @pytest.mark.parametrize("path", ["/health/healthz", "/health/readyz"])
    async def test_the_probes_answer_without_a_bearer(
        self, mcp_app: Starlette, routes: ApiRoutes, path: str
    ) -> None:
        async with http_client(mcp_app) as http:
            response = await http.get(path)

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert routes.calls == []

    async def test_any_other_path_needs_a_bearer(self, mcp_app: Starlette) -> None:
        async with http_client(mcp_app) as http:
            assert (await http.get("/")).status_code == 401
        async with http_client(mcp_app, BEARER) as http:
            assert (await http.get("/")).status_code == 404


_SET_PROGRESS = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
        "name": "set_progress",
        "arguments": {
            "steps": [
                {"code": "P1.code", "label": "P1 · the client", "state": "done"},
                {"code": "P1.review", "label": "P1 · review", "state": "active"},
                {"code": "test", "label": "Test"},
            ]
        },
    },
}

_SCRIPTS_HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
"""Every header a script's call sends: the suite's shared ones are not taken,
so that the test witnesses what the transport admits."""


def _scripts_headers_with(name: str, value: str | None) -> dict[str, str]:
    """A script's headers with `name` set to `value`, or left out for None."""
    headers = {key: kept for key, kept in _SCRIPTS_HEADERS.items() if key != name}
    return headers if value is None else {**headers, name: value}


async def _scripts_post(app: Starlette, headers: dict[str, str]) -> httpx.Response:
    """`_SET_PROGRESS` POSTed alone to `pilot-work`, with no `initialize` before
    it, under `headers` and httpx's defaults alone."""
    async with http_client(app) as http, app.router.lifespan_context(app):
        return await http.post(
            WORK_PATH, content=json.dumps(_SET_PROGRESS).encode(), headers=headers
        )


@pytest.mark.anyio
class TestAScriptsCall:
    """A script the session runs calls a tool with no MCP client (F84.1): one
    JSON-RPC `tools/call` POSTed to `$PILOT_MCP_URL` under `$PILOT_TOKEN`, as
    AIWF-128's client will."""

    async def test_a_lone_tools_call_is_answered_with_the_list_on_the_events_data_line(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        response = await _scripts_post(mcp_app, _SCRIPTS_HEADERS)

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        (data,) = [
            line.removeprefix("data:").strip()
            for line in response.text.splitlines()
            if line.startswith("data:")
        ]
        answer = json.loads(data)
        assert (answer["jsonrpc"], answer["id"]) == ("2.0", 1)
        assert answer["result"]["isError"] is False
        assert answer["result"]["structuredContent"] == {
            "steps": [
                {
                    "code": "P1.code",
                    "label": "P1 · the client",
                    "state": "done",
                    "why": None,
                },
                {
                    "code": "P1.review",
                    "label": "P1 · review",
                    "state": "active",
                    "why": None,
                },
                {"code": "test", "label": "Test", "state": "pending", "why": None},
            ]
        }
        [(request, _)] = routes.calls
        assert (request.method, request.url.path) == (
            "PUT",
            "/tools/pilot-work/progress",
        )
        assert request.headers["authorization"] == f"Bearer {TOKEN}"

    @pytest.mark.parametrize(
        "accept",
        ["application/json", "text/event-stream", None],
        ids=["no-event-stream", "no-json", "none"],
    )
    async def test_a_call_not_accepting_both_json_and_the_event_stream_is_refused(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        accept: str | None,
    ) -> None:
        """Without its own `Accept`, httpx sends `*/*`."""
        response = await _scripts_post(mcp_app, _scripts_headers_with("Accept", accept))

        assert response.status_code == 406
        assert response.json()["error"]["message"] == (
            "Not Acceptable: Client must accept both application/json and"
            " text/event-stream"
        )
        assert routes.calls == []

    @pytest.mark.parametrize("content_type", ["text/plain", None], ids=["text", "none"])
    async def test_a_call_whose_body_is_not_said_to_be_json_is_refused(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        content_type: str | None,
    ) -> None:
        """Refused by the SDK's transport security, ahead of the transport's
        own 415."""
        response = await _scripts_post(
            mcp_app, _scripts_headers_with("Content-Type", content_type)
        )

        assert (response.status_code, response.text) == (
            400,
            "Invalid Content-Type header",
        )
        assert routes.calls == []


_PROJECT = {
    "description": (
        "The project's id, its folder or a link: the folder is `draft-<number>`"
        " while it is a draft, its slug once it is created; a link of Pilot's,"
        " `https://<stage>/projects/<folder>/…`, to the project or to any thing"
        " of it, names it by its folder. A draft's folder given alone does not"
        " survive Create project, which gives the project its slug, where a"
        " link's goes on naming the project: hold a draft by its id or a link"
        " across it"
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

# Each tool: its parameters, its result and its description, the words as a
# session anywhere in the fleet reads them (F150.3 to F150.11, F150.16 to
# F150.23).
PROJECTS_SURFACE = {
    "list_projects": (
        {
            "properties": {
                "archived": {
                    "default": False,
                    "description": (
                        "True for the archived projects; false, the default, for"
                        " every other"
                    ),
                    "title": "Archived",
                    "type": "boolean",
                }
            },
            "title": "list_projectsArguments",
            "type": "object",
        },
        {
            "$defs": {
                "ListedProject": {
                    "description": "A project Pilot manages, as the list shows it.",
                    "properties": {
                        "id": _ID,
                        "folder": _FOLDER,
                        "name": _NAME,
                        "state": _STATE,
                        "status": _STATUS,
                    },
                    "required": ["id", "folder", "name", "state", "status"],
                    "title": "ListedProject",
                    "type": "object",
                }
            },
            "description": "The projects Pilot manages, of one list.",
            "properties": {
                "projects": {
                    "description": "A row per project, in the order they were started",
                    "items": {"$ref": "#/$defs/ListedProject"},
                    "title": "Projects",
                    "type": "array",
                }
            },
            "required": ["projects"],
            "title": "Projects",
            "type": "object",
        },
        "List the projects Pilot manages, drafts included, in the order they were"
        " started: each one's id, folder, name, state and status. Without"
        " `archived` it lists every project that is not archived; with it, the"
        " archived ones alone. A project's `id` or `folder` is what every other"
        " tool takes as `project`.",
    ),
    "get_project": (
        {
            "properties": {"project": _PROJECT},
            "required": ["project"],
            "title": "get_projectArguments",
            "type": "object",
        },
        {
            "$defs": {
                "PlanProgress": {
                    "description": "Where the project's plan stands.",
                    "properties": {
                        "done": {
                            "description": "The plan's steps done",
                            "title": "Done",
                            "type": "integer",
                        },
                        "total": {
                            "description": "The plan's steps",
                            "title": "Total",
                            "type": "integer",
                        },
                        "in_progress": {
                            "description": (
                                "The titles of the steps in progress, in the plan's"
                                " order"
                            ),
                            "items": {"type": "string"},
                            "title": "In Progress",
                            "type": "array",
                        },
                    },
                    "required": ["done", "total", "in_progress"],
                    "title": "PlanProgress",
                    "type": "object",
                },
                "RunningWork": {
                    "description": (
                        "A work item of the project that runs or waits to start."
                    ),
                    "properties": {
                        "seq": {
                            "description": "Its number among the project's items",
                            "title": "Seq",
                            "type": "integer",
                        },
                        "title": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its title",
                            "title": "Title",
                        },
                        "environment": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The name of the environment it runs in; none while"
                                " it waits to start"
                            ),
                            "title": "Environment",
                        },
                        "in_progress": {
                            "description": (
                                "The labels of the steps in progress its run"
                                " published, in its list's order"
                            ),
                            "items": {"type": "string"},
                            "title": "In Progress",
                            "type": "array",
                        },
                        "eta": {
                            "anyOf": [{"$ref": "#/$defs/Eta"}, {"type": "null"}],
                            "description": (
                                "The time it still takes, as its badge in Pilot's"
                                " app shows it; none where the app shows none, as no"
                                " tool estimates"
                            ),
                        },
                    },
                    "required": [
                        "seq",
                        "title",
                        "environment",
                        "in_progress",
                        "eta",
                    ],
                    "title": "RunningWork",
                    "type": "object",
                },
                "Eta": {
                    "description": (
                        "The time a work item still takes, as its badge in Pilot's"
                        " app shows it."
                    ),
                    "properties": {
                        "line": {
                            "description": (
                                "The badge in words: the time left, or that the step"
                                " runs longer than such work usually takes, or that"
                                " its run marks it as in trouble, after the time left"
                                " where the badge keeps it"
                            ),
                            "title": "Line",
                            "type": "string",
                        },
                        "kind": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The kind of the running step, as its run published"
                                " it, the first of several; none where it has none"
                            ),
                            "title": "Kind",
                        },
                    },
                    "required": ["line", "kind"],
                    "title": "Eta",
                    "type": "object",
                },
            },
            "description": "The head of a project Pilot manages.",
            "properties": {
                "id": _ID,
                "folder": _FOLDER,
                "name": _NAME,
                "state": _STATE,
                "archived": {
                    "description": "Whether it is archived",
                    "title": "Archived",
                    "type": "boolean",
                },
                "status": _STATUS,
                "autopilot": {
                    "description": (
                        "Whether auto pilot is on; on a finished project, whether it"
                        " was on at its finish"
                    ),
                    "title": "Autopilot",
                    "type": "boolean",
                },
                "unattended": {
                    "description": (
                        "Whether it is unattended: Pilot creates, finishes and"
                        " archives it itself; on a finished project, whether it was"
                        " at its finish"
                    ),
                    "title": "Unattended",
                    "type": "boolean",
                },
                "members": {
                    "description": "Its members' handles, in the order they joined",
                    "items": {"type": "string"},
                    "title": "Members",
                    "type": "array",
                },
                "progress": {"$ref": "#/$defs/PlanProgress"},
                "running_work": {
                    "description": (
                        "Its work items that run or wait to start, in their order"
                    ),
                    "items": {"$ref": "#/$defs/RunningWork"},
                    "title": "Running Work",
                    "type": "array",
                },
                "open_items": {
                    "description": (
                        "The count of its open items, `running_work` not counted"
                    ),
                    "title": "Open Items",
                    "type": "integer",
                },
                "url": {
                    "description": "Its page in Pilot's app",
                    "title": "Url",
                    "type": "string",
                },
            },
            "required": [
                "id",
                "folder",
                "name",
                "state",
                "archived",
                "status",
                "autopilot",
                "unattended",
                "members",
                "progress",
                "running_work",
                "open_items",
                "url",
            ],
            "title": "ProjectHead",
            "type": "object",
        },
        "Read the head of a project Pilot manages, by its id, its folder or a"
        " link: its"
        " state and status, whether auto pilot is on, whether it is unattended,"
        " Pilot creating, finishing and archiving it itself, both as they stood at"
        " its finish once it is finished, its members' handles, where"
        " its plan stands, its work items that run, each with its number, title"
        " and environment, its steps in progress and the time it still takes as"
        " Pilot's app shows it, the count of its open items and its page in"
        " Pilot's app. It answers no step or note of the plan and no file's"
        " content. A project no id, folder or link names is refused.",
    ),
    "list_items": (
        {
            "properties": {
                "project": _PROJECT,
                "open": {
                    "default": True,
                    "description": (
                        "True, the default, for the open items alone; false for every item,"
                        " the done ones included"
                    ),
                    "title": "Open",
                    "type": "boolean",
                },
                "kind": {
                    "anyOf": [
                        {
                            "enum": [
                                "opening",
                                "decision",
                                "confirmation",
                                "question",
                                "action",
                                "notice",
                                "document",
                                "review",
                                "archive_question",
                                "work",
                                "card_wait",
                                "timed_wait",
                                "debrief_notice",
                            ],
                            "type": "string",
                        },
                        {
                            "type": "null",
                        },
                    ],
                    "default": None,
                    "description": "The one kind of item to list. Omit for every kind.",
                    "title": "Kind",
                },
                "offset": {
                    "default": 0,
                    "description": "Results to skip for pagination. Default: 0.",
                    "minimum": 0,
                    "title": "Offset",
                    "type": "integer",
                },
                "limit": {
                    "default": 100,
                    "description": (
                        "Maximum items to return. Default: 100, max: 1000 — a larger ask is"
                        " clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "required": [
                "project",
            ],
            "title": "list_itemsArguments",
            "type": "object",
        },
        {
            "$defs": {
                "ListedItem": {
                    "description": (
                        "An item of a project; a field with nothing to say is left out."
                    ),
                    "properties": {
                        "seq": {
                            "description": "Its number among the project's items",
                            "title": "Seq",
                            "type": "integer",
                        },
                        "kind": {
                            "description": "Its kind, a code of `reference.json`'s `item_kinds`",
                            "title": "Kind",
                            "type": "string",
                        },
                        "title": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": "Its title",
                            "title": "Title",
                        },
                        "path": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": (
                                "Its file, a path `read_file` takes; left out for an item"
                                " with no file, a work item and a wait among them"
                            ),
                            "title": "Path",
                        },
                        "created_at": {
                            "description": "When it was added, in UTC",
                            "title": "Created At",
                            "type": "string",
                        },
                        "done_cause": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": (
                                "How it came to be done: `answered`, `marked`, `settled`,"
                                " `turn_ended`, `finished`, `cancelled` or `withdrawn`; left out"
                                " while it is open"
                            ),
                            "title": "Done Cause",
                        },
                        "for": {
                            "anyOf": [
                                {
                                    "type": "string",
                                },
                                {
                                    "type": "null",
                                },
                            ],
                            "default": None,
                            "description": (
                                "The handle of the person it is for; left out for one for no one"
                            ),
                            "title": "For",
                        },
                        "urgent": {
                            "default": False,
                            "description": "True for an urgent item; left out otherwise",
                            "title": "Urgent",
                            "type": "boolean",
                        },
                    },
                    "required": [
                        "seq",
                        "kind",
                        "created_at",
                    ],
                    "title": "ListedItem",
                    "type": "object",
                },
            },
            "description": "A page of a project's items.",
            "properties": {
                "items": {
                    "description": "A row per item, in the order they were added",
                    "items": {
                        "$ref": "#/$defs/ListedItem",
                    },
                    "title": "Items",
                    "type": "array",
                },
                "totalCount": {
                    "description": "The count of every entry, on any page",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether more remain past this page: page on with `offset`",
                    "title": "Limithit",
                    "type": "boolean",
                },
            },
            "required": [
                "items",
                "totalCount",
                "limitHit",
            ],
            "title": "Items",
            "type": "object",
        },
        (
            "List the items of a project Pilot manages, by its id, its folder or"
            " a link, in the order they were added: the index of its"
            " `timeline.json`. It lists the open items alone unless `open` is"
            " false. Returns `{items, totalCount, limitHit}`: an item has its"
            " `seq`, its number among the project's items, its `kind`, its"
            " `title`, its `path`, the file `read_file` takes, `created_at`,"
            " `done_cause`, `for` and `urgent`, and a field with nothing to say"
            " is left out: an open item has no `done_cause`, an item with no"
            " file no `path`. `totalCount` counts every item the call lists and"
            " `limitHit` says whether more remain past this page (page on with"
            " `offset`). A project no id, folder or link names is refused."
        ),
    ),
    "list_files": (
        {
            "properties": {
                "path": {
                    "default": "",
                    "description": (
                        "The folder's path from the root of the projects' files (e.g."
                        " `draft-7/items`). Default: the root."
                    ),
                    "title": "Path",
                    "type": "string",
                },
                "offset": {
                    "default": 0,
                    "description": "Results to skip for pagination. Default: 0.",
                    "minimum": 0,
                    "title": "Offset",
                    "type": "integer",
                },
                "limit": {
                    "default": 100,
                    "description": (
                        "Maximum entries to return. Default: 100, max: 1000 — a larger ask"
                        " is clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "title": "list_filesArguments",
            "type": "object",
        },
        {
            "$defs": {
                "FileEntry": {
                    "description": "A file or a folder of a folder.",
                    "properties": {
                        "path": {
                            "description": (
                                "Its path from the root, which the other file tools take; a"
                                " folder's ends with `/`"
                            ),
                            "title": "Path",
                            "type": "string",
                        },
                        "isDirectory": {
                            "description": "Whether it is a folder",
                            "title": "Isdirectory",
                            "type": "boolean",
                        },
                    },
                    "required": [
                        "path",
                        "isDirectory",
                    ],
                    "title": "FileEntry",
                    "type": "object",
                },
            },
            "description": "A page of what a folder holds.",
            "properties": {
                "files": {
                    "description": "Its folders first, then its files",
                    "items": {
                        "$ref": "#/$defs/FileEntry",
                    },
                    "title": "Files",
                    "type": "array",
                },
                "totalCount": {
                    "description": "The count of every entry, on any page",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether more remain past this page: page on with `offset`",
                    "title": "Limithit",
                    "type": "boolean",
                },
            },
            "required": [
                "files",
                "totalCount",
                "limitHit",
            ],
            "title": "FileListing",
            "type": "object",
        },
        (
            "List the files and folders in a folder of the projects Pilot"
            " manages, by its path from the root of their files: the root holds"
            " `reference.json` and the folder of every project, whatever its"
            " state, an archived one's included; a draft's and an adopted"
            " project's folder is `draft-<number>`. Folders come first, then"
            " files. Returns `{files: [{path,"
            " isDirectory}], totalCount, limitHit}`: every `path` runs from the"
            " root, so it passes straight to the other file tools, and a"
            " folder's ends with `/`; `totalCount` counts every entry and"
            " `limitHit` says whether more remain past this page (page on with"
            " `offset`). A path that is not a folder is a `not-a-directory`"
            " error, and one that starts with `/` or climbs above the root a"
            " `path-outside-projects` error."
        ),
    ),
    "read_file": (
        {
            "properties": {
                "path": {
                    "description": (
                        "The file's path from the root of the projects' files (e.g."
                        " `draft-7/timeline.json`): a project's folder, then the path in it;"
                        " or a link of Pilot's, for the file that holds what it names. A"
                        " path that starts with `/` or climbs above the root is a"
                        " `path-outside-projects` error."
                    ),
                    "minLength": 1,
                    "title": "Path",
                    "type": "string",
                },
                "start_line": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {
                            "type": "null",
                        },
                    ],
                    "default": None,
                    "description": "1-based starting line. Omit to start from line 1.",
                    "title": "Start Line",
                },
                "end_line": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {
                            "type": "null",
                        },
                    ],
                    "default": None,
                    "description": (
                        "1-based ending line (inclusive). Omit to read to end of file."
                    ),
                    "title": "End Line",
                },
                "tail_lines": {
                    "anyOf": [
                        {
                            "minimum": 1,
                            "type": "integer",
                        },
                        {
                            "type": "null",
                        },
                    ],
                    "default": None,
                    "description": (
                        "Read the last N lines of the file. Not with"
                        " `start_line`/`end_line`."
                    ),
                    "title": "Tail Lines",
                },
            },
            "required": [
                "path",
            ],
            "title": "read_fileArguments",
            "type": "object",
        },
        {
            "description": "A text file as it was read.",
            "properties": {
                "content": {
                    "description": "The lines read, each under its number in the file: `N: line`",
                    "title": "Content",
                    "type": "string",
                },
                "sha256": {
                    "description": "The hash of the whole file's bytes",
                    "title": "Sha256",
                    "type": "string",
                },
                "totalCount": {
                    "description": "The count of the file's lines",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether a range or a tail was cut at 2,000 lines or 128 KB",
                    "title": "Limithit",
                    "type": "boolean",
                },
                "lineCut": {
                    "description": (
                        "Whether the content is one line cut short, over 128 KB on its own"
                    ),
                    "title": "Linecut",
                    "type": "boolean",
                },
            },
            "required": [
                "content",
                "sha256",
                "totalCount",
                "limitHit",
                "lineCut",
            ],
            "title": "FileText",
            "type": "object",
        },
        (
            "Read a text file of the projects Pilot manages, by its path from"
            " the root of their files. Returns `{content, sha256, totalCount,"
            " limitHit, lineCut}`: `content` has the file's own line numbers"
            ' prefixed (e.g. `"1: line\\n2: line\\n"`), 1-indexed; `sha256` is the'
            " hash of the whole file's bytes, whatever was read; `totalCount`"
            " counts the file's lines. A link of Pilot's,"
            " `https://<stage>/projects/<folder>/<path>`, given as `path` reads the"
            " file that holds what it names: the file `<folder>/<path>.md`; an"
            " item's file by the item's number, whichever folder it is in; a"
            " block's document; `<folder>/plan.json` for a plan task or a note; an"
            " attachment. A draft's folder in a link goes on naming its project"
            " after Create project. A link that names nothing is a `not-found`"
            " error, and one that names what no file holds, a project, an item"
            " with no file, a removed task, a struck note or an ask the draft"
            " dropped, a `not-a-file` error saying what it names. A read that"
            " names no range returns the"
            " whole file, however many lines, up to 128 KB; a larger file is a"
            " `file-too-large` error giving its line count. A line range"
            " (`start_line`..`end_line`) or a tail (`tail_lines`, the last N"
            " lines) reads a file of any size, and its answer holds at most"
            " 2,000 lines and 128 KB of `content`. Past either limit it is cut"
            " there and `limitHit` is true: a range keeps its start, so page on"
            " from the line after the last one returned, and a tail keeps the"
            " file's end. A line over 128 KB on its own comes back cut, as the"
            " answer's only line, with `lineCut` true: its start for a range,"
            " its end for a tail. `tail_lines` together with a range is an"
            " error. A file that is not UTF-8 text, as an attachment may be, is"
            " a `not-text` error. A folder is a `not-a-file` error."
        ),
    ),
    "find_files": (
        {
            "properties": {
                "path_pattern": {
                    "description": (
                        "Glob matched against the files' paths from the root of the"
                        " projects' files (e.g. `**/timeline.json`, `draft-7/items/*.md`,"
                        " `**/{project.md,plan.json}`). Supports *, **, ?, {a,b}. A pattern"
                        " that starts with `/`, where no path does, is a"
                        " `path-outside-projects` error."
                    ),
                    "minLength": 1,
                    "title": "Path Pattern",
                    "type": "string",
                },
                "offset": {
                    "default": 0,
                    "description": "Results to skip for pagination. Default: 0.",
                    "minimum": 0,
                    "title": "Offset",
                    "type": "integer",
                },
                "limit": {
                    "default": 50,
                    "description": (
                        "Maximum files to return. Default: 50, max: 200 — a larger ask is"
                        " clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "required": [
                "path_pattern",
            ],
            "title": "find_filesArguments",
            "type": "object",
        },
        {
            "description": "A page of the files a glob matches.",
            "properties": {
                "pattern": {
                    "description": "The glob that was matched",
                    "title": "Pattern",
                    "type": "string",
                },
                "files": {
                    "description": "The matching files' paths from the root, in path order",
                    "items": {
                        "type": "string",
                    },
                    "title": "Files",
                    "type": "array",
                },
                "totalCount": {
                    "description": "The count of every entry, on any page",
                    "title": "Totalcount",
                    "type": "integer",
                },
                "limitHit": {
                    "description": "Whether more remain past this page: page on with `offset`",
                    "title": "Limithit",
                    "type": "boolean",
                },
            },
            "required": [
                "pattern",
                "files",
                "totalCount",
                "limitHit",
            ],
            "title": "FoundFiles",
            "type": "object",
        },
        (
            "Find the files of the projects Pilot manages whose path matches a"
            " glob, the path taken from the root of their files. Use it to"
            " discover files by path or name; it does not search file contents."
            " `*` matches any characters except `/`, `**` any path segments, `?`"
            " a single character, `{a,b}` either alternative (`*`, `**`, `?`"
            " work inside; no nesting). Other glob syntax (`[...]` classes, `\\`"
            " escapes, nested or unbalanced braces) is a `validation-error`"
            " naming it, not zero results. Returns `{pattern, files, totalCount,"
            " limitHit}`: `files` are the matching paths in path order,"
            " `totalCount` counts every match and `limitHit` says whether more"
            " remain past this page (page on with `offset`)."
        ),
    ),
    "find_repositories": (
        {
            "properties": {
                "text": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "A text the repository's `owner/Name` holds, case-blind,"
                        " the slash included (e.g. `recipe`, `example/recipebox`)."
                        " Omit for every repository."
                    ),
                    "title": "Text",
                }
            },
            "title": "find_repositoriesArguments",
            "type": "object",
        },
        {
            "$defs": {
                "HolderGroup": {
                    "description": (
                        "The environments of one repository that hold the repository."
                    ),
                    "properties": {
                        "repo": {
                            "description": "Their own repository, `owner/Name`",
                            "title": "Repo",
                            "type": "string",
                        },
                        "own": {
                            "description": (
                                "Whether the repository they hold is their own"
                            ),
                            "title": "Own",
                            "type": "boolean",
                        },
                        "environments": {
                            "description": "In KubeCoder's order",
                            "items": {"$ref": "#/$defs/RepositoryHolder"},
                            "title": "Environments",
                            "type": "array",
                        },
                    },
                    "required": ["repo", "own", "environments"],
                    "title": "HolderGroup",
                    "type": "object",
                },
                "IndexedRepository": {
                    "description": (
                        "A repository an environment holds, its own or one it"
                        " clones beside it."
                    ),
                    "properties": {
                        "repo": {
                            "description": (
                                "`owner/Name`, in the case of the environment that"
                                " has it as its own, else of the first that holds"
                                " it; a URL that is not GitHub's, as written"
                            ),
                            "title": "Repo",
                            "type": "string",
                        },
                        "holders": {
                            "description": (
                                "The environments that hold it, by their own"
                                " repository: the group whose own it is first,"
                                " where it has one, then the others by"
                                " repository, case-blind"
                            ),
                            "items": {"$ref": "#/$defs/HolderGroup"},
                            "title": "Holders",
                            "type": "array",
                        },
                    },
                    "required": ["repo", "holders"],
                    "title": "IndexedRepository",
                    "type": "object",
                },
                "RepositoryHolder": {
                    "description": (
                        "An environment holding a repository, and its checkout of it."
                    ),
                    "properties": {
                        "env_id": {
                            "description": "Its id, which KubeCoder's tools take",
                            "title": "Env Id",
                            "type": "string",
                        },
                        "name": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its name; none where it has none",
                            "title": "Name",
                        },
                        "status": {
                            "description": (
                                "Its status in KubeCoder's words, one Pilot does"
                                " not know included"
                            ),
                            "title": "Status",
                            "type": "string",
                        },
                        "managed_by": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The client that manages it, such as `pilot`;"
                                " none where none does"
                            ),
                            "title": "Managed By",
                        },
                        "dir": {
                            "description": (
                                "The checkout's folder in it, an absolute path"
                            ),
                            "title": "Dir",
                            "type": "string",
                        },
                        "shared": {
                            "description": (
                                "Whether the clone is shared, one checkout for all"
                                " of a repository's environments"
                            ),
                            "title": "Shared",
                            "type": "boolean",
                        },
                    },
                    "required": [
                        "env_id",
                        "name",
                        "status",
                        "managed_by",
                        "dir",
                        "shared",
                    ],
                    "title": "RepositoryHolder",
                    "type": "object",
                },
            },
            "description": (
                "Where each repository of the fleet sits, read from KubeCoder now."
            ),
            "properties": {
                "repositories": {
                    "description": (
                        "By name, case-blind; none where a text matches nothing"
                    ),
                    "items": {"$ref": "#/$defs/IndexedRepository"},
                    "title": "Repositories",
                    "type": "array",
                },
                "unprojectable": {
                    "description": (
                        "The ids of the environments KubeCoder could not read: a"
                        " repository not answered may sit in one of them"
                    ),
                    "items": {"type": "string"},
                    "title": "Unprojectable",
                    "type": "array",
                },
            },
            "required": ["repositories", "unprojectable"],
            "title": "RepositoryIndex",
            "type": "object",
        },
        "Find where the fleet's repositories sit, in KubeCoder's environments:"
        " every repository an environment holds, its own or one its"
        " `.kubecoder/config.yaml` clones beside it, once by `owner/Name`,"
        " compared case-blind, in name order. Use it to learn which environments"
        " hold a repository and at which folder, rather than from memory: where"
        " to place work on it, or where to read it. Returns `{repositories,"
        " unprojectable}`: a repository's `holders` are the environments that"
        " hold it, grouped by their own repository, the group whose own it is"
        " first, its `own` true, then the others by name; each environment, in"
        " KubeCoder's order, has its `env_id`, its `name`, its `status` in"
        " KubeCoder's words, `managed_by`, the client that manages it, `dir`, the"
        " checkout's folder there, and `shared`, whether the clone is shared."
        " With `text`, the repositories whose `owner/Name` holds it, case-blind,"
        " each with all its holders; a text that matches nothing answers none."
        " `unprojectable` lists the ids of the environments KubeCoder could not"
        " read, in every answer: a repository not answered may sit in one of"
        " them. Each call reads KubeCoder's environments then and keeps nothing:"
        " a stopped environment is listed, a deleted one is gone. When KubeCoder"
        " does not answer, the call fails with the reason and nothing old is"
        " answered; a Pilot with no KubeCoder configured refuses the same way.",
    ),
    "start_project": (
        {
            "properties": {
                "brief": {
                    "description": (
                        "The project's brief, in your own words: what it is for"
                        " and what it is to do. Pilot reads it verbatim, as the"
                        " first message of the draft's chat"
                    ),
                    "pattern": "\\S",
                    "title": "Brief",
                    "type": "string",
                },
                "title": {
                    "anyOf": [
                        {"pattern": "^[^\\r\\n]*\\S[^\\r\\n]*$", "type": "string"},
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": (
                        "A title for the draft, one line, which names the project"
                        " until Pilot writes its own. Omit to leave the draft"
                        " untitled"
                    ),
                    "title": "Title",
                },
                "for": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "The handle of the person the project is started for, a"
                        " member of it from its start. Omit when it is for no one"
                        " person"
                    ),
                    "title": "For",
                },
                "autopilot": {
                    "default": False,
                    "description": (
                        "True to turn auto pilot on from the draft's start, so that"
                        " Pilot goes ahead where it would otherwise ask a member to"
                        " confirm; false, the default, leaves it off"
                    ),
                    "title": "Autopilot",
                    "type": "boolean",
                },
                "unattended": {
                    "default": False,
                    "description": (
                        "True to start the project unattended: Pilot creates,"
                        " finishes and archives it itself, and reaches its members"
                        " only with what needs them; false, the default, leaves"
                        " all three to a person"
                    ),
                    "title": "Unattended",
                    "type": "boolean",
                },
            },
            "required": ["brief"],
            "title": "start_projectArguments",
            "type": "object",
        },
        {
            "description": "The draft a call started.",
            "properties": {
                "id": _ID,
                "folder": {
                    "description": (
                        "Its folder, the first segment of its files' paths:"
                        " `draft-<number>` until Create project gives the project"
                        " its slug"
                    ),
                    "title": "Folder",
                    "type": "string",
                },
                "url": {
                    "description": "Its page in Pilot's app",
                    "title": "Url",
                    "type": "string",
                },
            },
            "required": ["id", "folder", "url"],
            "title": "StartedProject",
            "type": "object",
        },
        "Start a project Pilot manages, as a draft: Pilot takes `brief` as the"
        " first message of the draft's chat and writes the draft from it."
        " Attended, the default, Pilot asks in the draft what it still has to"
        " know, and a draft runs no work: a person reads it in Pilot's app,"
        " answers what it asks and presses Create project, and the project's"
        " Finish and Archive are theirs too. With `unattended`, Pilot carries the"
        " project through its lifecycle itself: it writes the draft from the"
        " brief alone and creates the project, finishes it once its plan is done"
        " and archives it with that Finish, its members reached only by the asks"
        " that need them. You fire and forget: no tool creates, finishes or"
        " archives a project. With `autopilot`, auto pilot is on from the draft's"
        " start. Its members are the person `for` names and every person who"
        " joins the projects started on their behalf; with neither, an attended"
        " draft has none and waits in Pilot's project list, and an unattended"
        " start is refused, nobody to reach: start it attended or name someone."
        " Answers `{id, folder, url}`: hold the draft by"
        " its `id`, which `get_project` takes, and read what Pilot wrote of it"
        " with `read_file`, at `<folder>/project.md`. A `for` that names no"
        " person is refused, as is every call while Pilot is updating, and"
        " nothing is started.",
    ),
    "load_workflow_views": (
        {
            "$defs": {
                "WorkflowRatio": {
                    "additionalProperties": False,
                    "description": "A ratio of the workflow's file.",
                    "properties": {
                        "key": {
                            "description": (
                                "The key your file names it by, which a view's state"
                                " names it by after `r:`: lower-case letters, digits"
                                " and underscores, a letter first, at most 60"
                                " characters; neither the key of a ratio built into the"
                                " dashboard nor one that begins `person_`"
                            ),
                            "maxLength": 60,
                            "pattern": "^[a-z][a-z0-9_]*$",
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": (
                                "Its name in the dashboard's list of ratios, one line"
                                " of at most 60 characters, which no other ratio of the"
                                " workflow's has"
                            ),
                            "maxLength": 60,
                            "pattern": "^[^\\r\\n]*\\S[^\\r\\n]*$",
                            "title": "Name",
                            "type": "string",
                        },
                        "numerator": {
                            "description": (
                                "The measure above the line, as a view's state writes"
                                " it after `m=` (e.g. `cost.sum`)"
                            ),
                            "minLength": 1,
                            "title": "Numerator",
                            "type": "string",
                        },
                        "denominator": {
                            "description": (
                                "The measure below the line, as a view's state writes"
                                " it after `m=` (e.g. `calls.count`)"
                            ),
                            "minLength": 1,
                            "title": "Denominator",
                            "type": "string",
                        },
                        "note": {
                            "anyOf": [
                                {"maxLength": 200, "pattern": "\\S", "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "A line shown with it, at most 200 characters; omit for"
                                " none"
                            ),
                            "title": "Note",
                        },
                    },
                    "required": ["key", "name", "numerator", "denominator"],
                    "title": "WorkflowRatio",
                    "type": "object",
                },
                "WorkflowView": {
                    "additionalProperties": False,
                    "description": "A view of the workflow's file.",
                    "properties": {
                        "key": {
                            "description": (
                                "The key your file names it by: lower-case letters,"
                                " digits and underscores, a letter first, at most 60"
                                " characters. Each load matches it to its view by it,"
                                " so that a view renamed keeps its stars"
                            ),
                            "maxLength": 60,
                            "pattern": "^[a-z][a-z0-9_]*$",
                            "title": "Key",
                            "type": "string",
                        },
                        "name": {
                            "description": (
                                "Its name in the dashboard's list of views, one line of"
                                " at most 80 characters, which no other view of the"
                                " workflow's or of Pilot's own has"
                            ),
                            "maxLength": 80,
                            "pattern": "^[^\\r\\n]*\\S[^\\r\\n]*$",
                            "title": "Name",
                            "type": "string",
                        },
                        "state": {
                            "description": (
                                "The view, as the dashboard's address writes it after"
                                " `#dash/` (e.g. `t=qw&by=project&m=cost.sum`); it may"
                                " name a ratio of the same call by `r:<key>`"
                            ),
                            "minLength": 1,
                            "title": "State",
                            "type": "string",
                        },
                        "note": {
                            "anyOf": [
                                {"maxLength": 200, "pattern": "\\S", "type": "string"},
                                {"type": "null"},
                            ],
                            "default": None,
                            "description": (
                                "A line shown with it, at most 200 characters; omit for"
                                " none"
                            ),
                            "title": "Note",
                        },
                    },
                    "required": ["key", "name", "state"],
                    "title": "WorkflowView",
                    "type": "object",
                },
            },
            "properties": {
                "views": {
                    "description": (
                        "Every view of the workflow's file, each key once, at most 200;"
                        " an empty list removes every view of the workflow's"
                    ),
                    "items": {"$ref": "#/$defs/WorkflowView"},
                    "maxItems": 200,
                    "title": "Views",
                    "type": "array",
                },
                "ratios": {
                    "description": (
                        "Every ratio of the workflow's file, each key once, at most"
                        " 200; an empty list removes every ratio of the workflow's"
                    ),
                    "items": {"$ref": "#/$defs/WorkflowRatio"},
                    "maxItems": 200,
                    "title": "Ratios",
                    "type": "array",
                },
            },
            "required": ["views", "ratios"],
            "title": "load_workflow_viewsArguments",
            "type": "object",
        },
        {
            "$defs": {
                "LoadCounts": {
                    "description": (
                        "What a load did to the workflow's views, or to its ratios."
                    ),
                    "properties": {
                        "added": {
                            "description": "How many it added",
                            "title": "Added",
                            "type": "integer",
                        },
                        "changed": {
                            "description": "How many it changed in place",
                            "title": "Changed",
                            "type": "integer",
                        },
                        "removed": {
                            "description": "How many it removed",
                            "title": "Removed",
                            "type": "integer",
                        },
                    },
                    "required": ["added", "changed", "removed"],
                    "title": "LoadCounts",
                    "type": "object",
                },
            },
            "description": "What a load of the workflow's views and ratios did.",
            "properties": {
                "views": {"$ref": "#/$defs/LoadCounts"},
                "ratios": {"$ref": "#/$defs/LoadCounts"},
                "notes": {
                    "description": (
                        "One for each part of a view's state left out, after the view"
                        " it is in: a quick filter or a ratio it names by a key that is"
                        " gone"
                    ),
                    "items": {"type": "string"},
                    "title": "Notes",
                    "type": "array",
                },
            },
            "required": ["views", "ratios", "notes"],
            "title": "LoadedWorkflow",
            "type": "object",
        },
        (
            "Load the workflow's views and ratios into the dashboard of what the"
            " projects Pilot manages cost, from the entries of the workflow's file,"
            " each under its key: after the call the workflow's views and ratios on the"
            " dashboard are those entries. A view or a ratio whose key the call holds"
            " is changed in place, a view keeping the stars people gave it; one whose"
            " key is new is added; one whose key the call no longer holds is removed, a"
            " view's stars with it. A view's `state` is the view as the dashboard's"
            " address writes it after `#dash/`, and may name a ratio of the same call"
            " by `r:<key>`; a ratio's `numerator` and `denominator` are measures as a"
            " view's state writes them after `m=`. Each is kept as the dashboard writes"
            " it. Every entry is checked before any is written, and a call with a fault"
            " anywhere is refused whole, every fault named with its entry, and changes"
            " nothing: a state or a measure the dashboard cannot read, a key or a name"
            " given twice, a view under the name of one of Pilot's own views, and a"
            " ratio under the key of one built into the dashboard or a key that begins"
            " `person_`, which a person's ratios take. Answers `{views, ratios,"
            " notes}`: how many views and how many ratios it added, changed and"
            " removed, and a note for each part of a view's state left out, a quick"
            " filter or a ratio it names that is gone."
        ),
    ),
    "start_conversation": (
        {
            "properties": {"project": _PROJECT, "text": _MESSAGE_TEXT},
            "required": ["project", "text"],
            "title": "start_conversationArguments",
            "type": "object",
        },
        _CONVERSATION,
        "Open a conversation with Pilot about a project Pilot manages, by its id,"
        " its folder or a link, with your first message: Pilot reads `text` verbatim and"
        " answers it in a turn of its own, which runs on after the call returns:"
        " read its reply with `get_response`. On a finished project Pilot answers"
        " from what it reads and changes"
        " nothing. Answers the conversation as `get_conversation` does, `{id,"
        " project, environment, session, opened_at, closed_at, close_cause, turns,"
        " running}`, its first turn running: hold it by its `id`, which the other"
        " conversation tools take as `conversation`. It is your environment's: a"
        " later session there finds it with `list_conversations`, and no other"
        " environment's session reaches it. Several may be open on one project at"
        " once. Refused, with nothing opened: a project no id, folder or link names, a"
        " draft, an archived project, a call whose entry for these tools sends no"
        " environment, and every call while Pilot is updating.",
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
                        "The one project whose things to find: its id, its folder, a link"
                        " of Pilot's to it or to a thing of it, or its token, `project:<id>`."
                        " Omit for every project's."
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
                                "Its amount of the measure the color splits, over every row"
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
                                "The measure its amounts are of; none where no measure splits by"
                                " it"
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
                            "description": "Whether it holds the view's focus",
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
                                " call's row opens the dashboard's reader on its conversation;"
                                " none where the row leads nowhere"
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
                        "A series' markers in range, the earliest first; none where the"
                        " view draws none"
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
            " a series' markers in range, and `notes`, what is not"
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

PROJECTS_INSTRUCTIONS = (
    "Pilot, the project manager, and its projects. These tools read a project"
    " Pilot manages, its documents and its items, what the projects' work cost"
    " and how it went, and the index of where each repository of the fleet"
    " sits, start a project, and talk to Pilot about one. Load the skill"
    " `kubecoder:pilot-usage` before you use them: it maps a project's files"
    " and says which of them answers which question. A link of"
    " Pilot's, `https://<stage>/projects/<folder>/<path>`, names a project by its"
    " folder and a thing of it by its path: hand it to any tool that asks for a"
    " project, and to `read_file` for the file that holds the thing."
)

_FLEETS = "find_repositories"
"""The tool that reads the fleet's repositories, not Pilot's projects."""


@pytest.mark.anyio
class TestTheProjectsSurface:
    async def test_the_tools_are_pinned(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
    ) -> None:
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            session,
            _,
        ):
            tools = (await session.list_tools()).tools

        surface = {
            tool.name: (
                tool.inputSchema,
                tool.outputSchema,
                _words(tool.description or ""),
            )
            for tool in tools
        }
        assert surface == PROJECTS_SURFACE
        assert gated_routes.calls == []
        assert token_endpoint.forms == []

    async def test_no_tool_is_marked_to_load_up_front(
        self, projects_app: Starlette
    ) -> None:
        """The surface's tools stay behind a session's ToolSearch (P-403)."""
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            session,
            _,
        ):
            tools = (await session.list_tools()).tools

        assert {tool.name: tool.meta for tool in tools} == dict.fromkeys(
            PROJECTS_SURFACE
        )

    async def test_the_server_is_pilot_projects_with_its_instructions(
        self, projects_app: Starlette
    ) -> None:
        async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
            _,
            initialized,
        ):
            pass

        assert initialized.serverInfo.name == "pilot-projects"
        assert initialized.instructions == PROJECTS_INSTRUCTIONS

    @pytest.mark.parametrize("path", [WORK_PATH, STORE_PATH])
    async def test_no_other_server_of_the_app_has_its_name(
        self, projects_app: Starlette, path: str
    ) -> None:
        async with mcp_session(projects_app, path=path) as (_, initialized):
            pass

        assert initialized.serverInfo.name == "pilot"

    def test_the_instructions_say_what_the_surface_is_before_they_name_the_skill(
        self,
    ) -> None:
        opening, skill = PROJECTS_INSTRUCTIONS.split(" Load the skill ")

        assert opening == (
            "Pilot, the project manager, and its projects. These tools read a"
            " project Pilot manages, its documents and its items, what the"
            " projects' work cost and how it went, and the index of where each"
            " repository of the fleet sits, start a project, and talk to Pilot"
            " about one."
        )
        assert skill.startswith("`kubecoder:pilot-usage`")

    @pytest.mark.parametrize("tool", sorted(set(PROJECTS_SURFACE) - {_FLEETS}))
    def test_a_tools_description_names_pilots_projects_in_its_first_words(
        self, tool: str
    ) -> None:
        _, _, description = PROJECTS_SURFACE[tool]
        first, _, _ = description.partition(",")

        assert re.search(r"\bprojects? Pilot manages\b", first), first

    def test_find_repositories_names_the_fleets_repositories_in_its_first_words(
        self,
    ) -> None:
        """The one tool that reads no project Pilot manages (F150.3, F173.4)."""
        _, _, description = PROJECTS_SURFACE[_FLEETS]
        first, _, _ = description.partition(",")

        assert re.search(r"\bthe fleet's repositories\b", first), first
        assert "Pilot manages" not in first

    def test_every_tool_that_takes_a_project_takes_a_link(self) -> None:
        """F185.5, F150.4: a tool built later that takes a project takes a
        link too."""
        taking = {
            tool: arguments["properties"]["project"]["description"]
            for tool, (arguments, _, _) in PROJECTS_SURFACE.items()
            if "project" in arguments["properties"]
        }

        assert sorted(taking) == [
            "find_work",
            "get_project",
            "list_conversations",
            "list_items",
            "start_conversation",
        ]
        assert [tool for tool, said in taking.items() if " a link" not in said] == []

    def test_read_file_alone_of_the_file_tools_takes_a_link(self) -> None:
        """F185.5: `list_files` and `find_files` take none."""
        said = {
            tool: " ".join(texts(PROJECTS_SURFACE[tool][0]))
            for tool in ("read_file", "list_files", "find_files")
        }

        assert {tool: "a link" in text for tool, text in said.items()} == {
            "read_file": True,
            "list_files": False,
            "find_files": False,
        }

    def test_the_instructions_say_where_a_link_goes_in_one_line(self) -> None:
        """F185.5, F150.3."""
        _, line = PROJECTS_INSTRUCTIONS.split(" which question. ")

        assert line == (
            "A link of Pilot's, `https://<stage>/projects/<folder>/<path>`, names a"
            " project by its folder and a thing of it by its path: hand it to any"
            " tool that asks for a project, and to `read_file` for the file that"
            " holds the thing."
        )

    def test_the_words_are_the_outsides(self) -> None:
        said = [PROJECTS_INSTRUCTIONS]
        for arguments, result, description in PROJECTS_SURFACE.values():
            said += [description, *texts(arguments), *texts(result)]

        assert [text for text in said if INSIDE_WORDS.search(text)] == []

    def test_the_callers_two_headers_are_pinned(self) -> None:
        """The operator's entry in `~/.claude.json` is written against them
        (F150.1)."""
        assert (ENVIRONMENT_HEADER, SESSION_HEADER) == (
            "X-Pilot-Environment",
            "X-Pilot-Session",
        )

    def test_the_api_reads_the_caller_from_the_two_headers_the_process_sends(
        self,
    ) -> None:
        assert (CALLER_ENVIRONMENT_HEADER, CALLER_SESSION_HEADER) == (
            ENVIRONMENT_HEADER,
            SESSION_HEADER,
        )


_NOT_THE_TOKEN = {
    "error": (
        "Cannot call Pilot's projects because the request does not carry their token"
    ),
    "details": {
        "message": "Send PILOT_PROJECTS_TOKEN as `Authorization: Bearer <token>`"
    },
    "code": "AUTHENTICATION_REQUIRED",
}


@pytest.mark.anyio
class TestTheProjectsDoor:
    """The surface's shared token at its door (ruling D1)."""

    @pytest.mark.parametrize(
        "authorization",
        [
            None,
            "Bearer ",
            f"bearer {PROJECTS_TOKEN}",
            f"Basic {PROJECTS_TOKEN}",
            "Bearer another-token",
            f"Bearer {PROJECTS_TOKEN}x",
            f"Bearer {PROJECTS_TOKEN[:-1]}",
            f"Bearer {TOKEN}",
            "Bearer t\u00f6ken".encode("latin-1"),
        ],
    )
    @pytest.mark.parametrize("path", [PROJECTS_PATH, f"{PROJECTS_PATH}/"])
    async def test_a_request_without_the_token_is_refused_and_reaches_nothing(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        token_endpoint: TokenEndpoint,
        authorization: str | bytes | None,
        path: str,
    ) -> None:
        headers = [(b"accept", _ACCEPT["Accept"].encode())]
        if authorization is not None:
            raw = (
                authorization.encode()
                if isinstance(authorization, str)
                else authorization
            )
            headers.append((b"authorization", raw))
        async with http_client(projects_app) as http:
            response = await http.post(path, json=_INITIALIZE, headers=headers)

        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json() == _NOT_THE_TOKEN
        assert gated_routes.calls == []
        assert token_endpoint.forms == []

    async def test_the_token_is_let_in(self, projects_app: Starlette) -> None:
        headers = {"Authorization": f"Bearer {PROJECTS_TOKEN}"}
        async with mcp_session(projects_app, headers, PROJECTS_PATH) as (session, _):
            tools = (await session.list_tools()).tools

        assert {tool.name for tool in tools} == set(PROJECTS_SURFACE)

    @pytest.mark.parametrize(
        "authorization", [None, f"Bearer {PROJECTS_TOKEN}", f"Bearer {TOKEN}"]
    )
    @pytest.mark.parametrize("path", [PROJECTS_PATH, f"{PROJECTS_PATH}/"])
    async def test_a_surface_not_configured_refuses_every_request(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        authorization: str | None,
        path: str,
    ) -> None:
        headers = {} if authorization is None else {"Authorization": authorization}
        async with http_client(mcp_app, headers) as http:
            response = await http.post(path, json=_INITIALIZE, headers=_ACCEPT)

        assert response.status_code == 503
        assert response.json() == {
            "error": (
                "Cannot call Pilot's projects because this Pilot is not set up to"
                " serve them"
            ),
            "details": {
                "message": (
                    "Its token or the client it calls its API with is missing from"
                    " its deployment"
                )
            },
            "code": "SERVICE_UNAVAILABLE",
        }
        assert routes.calls == []

    @pytest.mark.parametrize(("path", "pinned", "instructions"), _SURFACES)
    async def test_the_other_servers_door_is_as_it_was(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        path: str,
        pinned: dict[str, Any],
        instructions: str,
    ) -> None:
        """Beside a configured surface a bearer is admitted there without
        its check, the surface's token no more than another, and a request
        with none refused."""
        async with http_client(projects_app) as http:
            refused = await http.post(path, json=_INITIALIZE, headers=_ACCEPT)
        headers = {"Authorization": "Bearer a-token-no-session-has"}
        async with mcp_session(projects_app, headers, path) as (session, _):
            tools = (await session.list_tools()).tools

        assert refused.status_code == 401
        assert refused.json()["error"] == (
            "Cannot call Pilot's MCP server because the request carries no bearer"
        )
        assert {tool.name for tool in tools} == set(pinned)
        assert gated_routes.calls == []

    @pytest.mark.parametrize("path", ["/health/healthz", "/health/readyz"])
    async def test_the_probes_answer_beside_it(
        self, projects_app: Starlette, path: str
    ) -> None:
        async with http_client(projects_app) as http:
            response = await http.get(path)

        assert response.status_code == 200
