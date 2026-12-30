"""The words of the tools on the projects as a whole."""

from tests.words.fields import FOLDER, ID, NAME, STATE, STATUS

PROJECTS = {
    "list_projects": (
        {
            "properties": {
                "archived": {
                    "default": False,
                    "description": (
                        "True for the archived projects; false, the default, for every"
                        " other"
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
                        "id": ID,
                        "folder": FOLDER,
                        "name": NAME,
                        "state": STATE,
                        "status": STATUS,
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
        " started: each one's id, folder, name, state and status. Without `archived` it"
        " lists every project that is not archived; with it, the archived ones alone. A"
        " project's `id` or `folder` is what every other tool takes as `project`.",
    ),
}
