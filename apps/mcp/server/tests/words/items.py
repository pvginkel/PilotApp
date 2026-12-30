"""The words of the tool that lists a project's items."""

from tests.words.fields import LIMIT_HIT, OFFSET, PROJECT, SEQ, TOTAL_COUNT

ITEMS = {
    "list_items": (
        {
            "properties": {
                "project": PROJECT,
                "open": {
                    "default": True,
                    "description": (
                        "True, the default, for the open items alone; false for every"
                        " item, the done ones included"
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
                        {"type": "null"},
                    ],
                    "default": None,
                    "description": "The one kind of item to list. Omit for every kind.",
                    "title": "Kind",
                },
                "offset": OFFSET,
                "limit": {
                    "default": 100,
                    "description": (
                        "Maximum items to return. Default: 100, max: 1000 — a larger"
                        " ask is clamped to the max."
                    ),
                    "minimum": 1,
                    "title": "Limit",
                    "type": "integer",
                },
            },
            "required": ["project"],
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
                        "seq": SEQ,
                        "kind": {
                            "description": "Its kind, a code of `reference.json`'s `item_kinds`",
                            "title": "Kind",
                            "type": "string",
                        },
                        "title": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": "Its title",
                            "title": "Title",
                        },
                        "path": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "Its file, a path `read_file` takes; left out for an"
                                " item with no file, a work item and a wait among them"
                            ),
                            "title": "Path",
                        },
                        "created_at": {
                            "description": "When it was added, in UTC",
                            "title": "Created At",
                            "type": "string",
                        },
                        "done_cause": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "How it came to be done: `answered`, `marked`,"
                                " `settled`, `turn_ended`, `finished`, `cancelled` or"
                                " `withdrawn`; left out while it is open"
                            ),
                            "title": "Done Cause",
                        },
                        "for": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "default": None,
                            "description": (
                                "The handle of the person it is for; left out for one"
                                " for no one"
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
                    "required": ["seq", "kind", "created_at"],
                    "title": "ListedItem",
                    "type": "object",
                }
            },
            "description": "A page of a project's items.",
            "properties": {
                "items": {
                    "description": "A row per item, in the order they were added",
                    "items": {"$ref": "#/$defs/ListedItem"},
                    "title": "Items",
                    "type": "array",
                },
                "totalCount": TOTAL_COUNT,
                "limitHit": LIMIT_HIT,
            },
            "required": ["items", "totalCount", "limitHit"],
            "title": "Items",
            "type": "object",
        },
        "List the items of a project Pilot manages, by its id, its folder or a link, in"
        " the order they were added: the index of its `timeline.json`. It lists the"
        " open items alone unless `open` is false. Returns `{items, totalCount,"
        " limitHit}`: an item has its `seq`, its number among the project's items, its"
        " `kind`, its `title`, its `path`, the file `read_file` takes, `created_at`,"
        " `done_cause`, `for` and `urgent`, and a field with nothing to say is left"
        " out: an open item has no `done_cause`, an item with no file no `path`."
        " `totalCount` counts every item the call lists and `limitHit` says whether"
        " more remain past this page (page on with `offset`). A project no id, folder"
        " or link names is refused.",
    ),
}
