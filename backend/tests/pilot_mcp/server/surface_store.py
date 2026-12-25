"""`pilot-store`'s surface pinned, as a contract the sessions it is handed to
are written against (F83)."""

from tests.pilot_mcp.server.fields import (
    _BLOCK,
    _EFFECT,
    _ITEM,
    _NEW_ITEM,
    _RECORDED,
    _STANDING,
    _UUID,
    _optional,
    _optional_text,
)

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
                "mark": {
                    "description": (
                        "`done` on a document, a wait or an action's `block`, `read`"
                        " on a notice or a debrief's notice, `reviewed` on a review"
                    ),
                    "enum": ["done", "read", "reviewed"],
                    "title": "Mark",
                    "type": "string",
                },
                "item": _optional(
                    "Item", "The item's id; leave it out with `block`", format="uuid"
                ),
                "block": _optional(
                    "Block",
                    "In place of `item`, one action a person did: its block's id,"
                    " `<item id>/<local id>`; in a draft's definition chat,"
                    " `project.md/<local id>` for a block of the draft",
                    pattern=r"^(?:[0-9A-Fa-f-]{36}|project\.md)/\S+$",
                ),
                "for": _optional(
                    "For",
                    "The handle of the person the mark is for; without it, your"
                    " own `done`",
                    minLength=1,
                ),
                "note": _optional(
                    "Note",
                    "Your words at a wait's close, shown on its line: what you"
                    " read and when, and the action after it started; with"
                    " `block`, the person's words, as they gave them",
                    minLength=1,
                ),
            },
            "required": ["mark"],
            "title": "markArguments",
            "type": "object",
        },
        _RECORDED,
        "Mark an item on behalf of the person `for` names: `done` on a document,"
        " its unanswered blocks answered with their recommendations as Done"
        " answers them; `read` on a notice or a debrief's notice; `reviewed` on a"
        " review. With `block` in place of `item`, record that the person did that"
        " one action, once they say so in the chat: `done`, with `for` and, as the"
        " `note`, their words. It is their Done, through the chat, and leaves the"
        " document's other blocks as they stand; on an item's one block it is the"
        " item's Done; an action with options is answered with one of them,"
        " through `answer`; in a draft's definition chat, a block of the draft is"
        " `project.md/<local id>`. Without `for`,"
        " the mark is your own, on an `item` alone, and only `done`, on a document"
        " you settled whole,"
        " every block of it answered, and on a registered document of one block,"
        " whatever its kind, once that block is answered or deferred: a claimed"
        " action counts once its `done` is written; and on an open wait, with your"
        " `note`, which closes it for good. A registered document's Done writes its"
        " answers back and resumes its worker once none of its run's documents is"
        " open. A `done` or `reviewed` for a person that closes an item you added"
        " is yours to carry out in this turn, and has no undo. An item not of your"
        " project, a `for` that names no person, a mark"
        " its kind does not take, an item that is done, a document with a block"
        " neither answered nor recommended, or, without `for`, one with a block"
        " unanswered or a claimed action not yet done, a wait's mark with `for` or"
        " without a `note`, or a `note` on any other item is refused with the"
        " reason, and nothing is marked. So is a `block` with `item`, without"
        " `for` or with another mark, one not of your project, one of `project.md`"
        " outside its draft's definition chat, one that is no action, has options"
        " or is done already, one of an item that is done or that you are still"
        " reading or settling, and one your work holds. Answers `{effect}`, the"
        " call's effect line.",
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
