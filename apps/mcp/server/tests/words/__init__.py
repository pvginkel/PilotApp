"""The words of the set, which a session of the fleet reads: the instructions, and of each
tool what it is asked with, what it answers and its description. They are written out here,
so that a change of one is seen."""

from tests.words.analytics import ANALYTICS
from tests.words.conversations import CONVERSATIONS
from tests.words.files import FILES
from tests.words.items import ITEMS
from tests.words.projects import PROJECTS
from tests.words.repositories import REPOSITORIES
from tests.words.work import WORK

INSTRUCTIONS = (
    "Pilot, the project manager, and its projects. These tools read a project Pilot"
    " manages, its documents and its items, what the projects' work cost and how it went,"
    " and the index of where each repository of the fleet sits, start a project, and talk"
    " to Pilot about one. Load the skill `kubecoder:pilot-usage` before you use them: it"
    " maps a project's files and says which of them answers which question. A link of"
    " Pilot's, `https://<stage>/projects/<folder>/<path>`, names a project by its folder"
    " and a thing of it by its path: hand it to any tool that asks for a project, and to"
    " `read_file` for the file that holds the thing."
)

TOOLS = {
    **PROJECTS,
    **ITEMS,
    **WORK,
    **FILES,
    **REPOSITORIES,
    **ANALYTICS,
    **CONVERSATIONS,
}
"""Each tool's input and output, as JSON Schema, and its description."""
