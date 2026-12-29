"""The `Jenkinsfile` as the tests read it, which is as text: its parts, its stages, and
what each of these runs by."""

import ast
import re
from typing import NamedTuple

from scripts.tests.support import ROOT

PIPELINE = (ROOT / "Jenkinsfile").read_text()


class Stage(NamedTuple):
    name: str
    within: str | None
    """The stage that it stands in."""
    when: str | None
    """The expression of its own `when`. One with none runs whenever the stage that it
    stands in does."""
    text: str
    """All of it, the stages in it too."""

    @property
    def part(self) -> str | None:
        """The part whose stage it is, none for one that is no part's."""
        named = re.fullmatch(r"plan\.parts\.contains\('(.+)'\)", self.when or "")
        return named[1] if named else None


STAGE = re.compile(
    r"^( +)stage\('([^']+)'\) \{\n"
    r"(?:\1    when \{\n\1        expression \{ (?P<when>[^\n]+) \}\n\1    \}\n)?"
    r"(?P<rest>.*?)^\1\}\n",
    re.MULTILINE | re.DOTALL,
)


def _stages(text: str, within: str | None = None) -> list[Stage]:
    stages = []
    for found in STAGE.finditer(text):
        stages.append(Stage(found[2], within, found["when"], found[0]))
        stages += _stages(found["rest"], found[2])
    return stages


STAGES = {stage.name: stage for stage in _stages(PIPELINE)}
"""By their names, in the order they are written in."""


def _parts() -> dict[str, list[str]]:
    [listed] = re.findall(
        r"^Map<String, List<String>> parts = \[\n(.+?)^\]\n",
        PIPELINE,
        re.MULTILINE | re.DOTALL,
    )
    return {
        part: ast.literal_eval(images)
        for part, images in re.findall(
            r"^    '?([\w-]+)'?: (\[.*\]),\n", listed, re.MULTILINE
        )
    }


PARTS = _parts()
"""The images of each part but the root's, as the build tags them again where the part
does not run."""
