"""`pilot-work`'s surface pinned, as a contract the sessions it is handed to are
written against (F83)."""

from tests.pilot_mcp.server.fields import (
    _MATERIAL,
    _PATH,
    _PROGRESS,
    _STEP_STATE,
    _TO,
    _UUID,
)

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
