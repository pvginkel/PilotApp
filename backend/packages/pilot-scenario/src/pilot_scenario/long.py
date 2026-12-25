"""A conversation as long as the longest the fleet's home has held, with its
texts, for a measure of what draws one whole (F165.4): 1,136 Calls of Ada's
or Ben's by hand, on no project of Pilot's, over a day and more, drawn by a
history (`pilot_scenario.history`), with the sub-agents it started.

Its answers are prose as an agent writes it, in Markdown: a line or two for
most, else a list, a table, code or a page under headings, by the Call's
place. Its results are half as long as the history draws them, and a
compaction's summary has `_SUMMARY` characters, so that its full texts stay
below the 2,000,000 characters that come in one answer (F154.7), as all but
two of the home's conversations do, and a page holds them all.
"""

from dataclasses import replace
from datetime import date

from pilot_scenario.history import History, Place
from pilot_scenario.script import Call, Compaction, Prompt, Scenario

CALLS = 1_136
"""The Calls of its main thread, those of the longest on the home."""

_HISTORY = History(
    name="long",
    seed=55,
    calls_a_day=1,
    places=(
        Place("recipe-box", "Recipe box", "RecipeBox", 1, ("stew", "spices", "jars")),
    ),
    long_calls=CALLS,
)

_WEDNESDAY = date(2026, 11, 18)
"""A day the history opens on the long conversation."""

_SUMMARY = 9_000
"""The characters of a compaction's summary."""

_LINES = (
    "The jars are counted; the labels come next.",
    "That is the list as it stands. I will read the notes before I change it.",
    "Two spices are named twice, `cumin` and `sumac`, so I merge their rows.",
    "Done: the shelf holds what the list says.",
)

_LIST = """\
Three things stand out in the notes:

- **The cumin** is listed under two names, once as a seed and once ground.
- The sumac has no date. The jar says *spring*, which is all there is.
- `spices/list.md` counts the empty jars too, so its total is four too high.

I will correct the total first, since the other two read it."""

_TABLE = """\
| Jar | Holds | Left |
|---|---|---|
| 1 | Cumin | a third |
| 2 | Sumac | full |
| 3 | Fennel | empty |
| 4 | Mace | half |

The fennel is the one to buy. The [list](spices/list.md) has the rest."""

_CODE = """\
The count goes wrong where an empty jar is read as a full one:

```python
def left(jars: list[Jar]) -> int:
    return sum(1 for jar in jars if jar.weight > jar.empty)
```

With the jar's own weight taken off, the total is **eleven**, as on the shelf."""

_PAGE = "\n\n".join(f"## Shelf {shelf}\n\n{_LIST}\n\n{_TABLE}" for shelf in range(1, 5))


def _answer(place: int) -> str:
    """What the thread's Call at `place` says."""
    if place % 40 == 39:
        return _PAGE
    if place % 10 == 9:
        return (_CODE, _TABLE)[place // 10 % 2]
    if place % 5 == 4:
        return _LIST
    return _LINES[place % len(_LINES)]


def conversation() -> Scenario:
    """The scenario of that one conversation."""
    (drawn,) = _HISTORY.draw(_WEDNESDAY, calls=1).scenario.sessions
    place = 0
    launches = []
    for launch in drawn.launches:
        prompts: list[Prompt] = []
        for prompt in launch.prompts:
            steps: list[Call | Compaction] = []
            for step in prompt.steps:
                if isinstance(step, Call):
                    step = _said(step, _answer(place))
                    place += 1
                steps.append(step)
            prompts.append(replace(prompt, steps=tuple(steps)))
        launches.append(replace(launch, prompts=tuple(prompts)))
    return Scenario(
        name="long",
        people=("ada", "ben"),
        projects=(),
        kinds=("errand",),
        units=(),
        sessions=(replace(drawn, launches=tuple(launches)),),
    )


def _said(call: Call, words: str) -> Call:
    """The Call saying `words`, its results half as long, with room for Claude
    Code's own words around the shortest, and a summary it carries cut."""
    tools = tuple(
        use
        if use.characters is None
        else replace(use, characters=max(use.characters // 2, 20))
        for use in call.tools
    )
    carried = tuple(
        replace(part, characters=_SUMMARY) if part.kind == "compact_summary" else part
        for part in call.carried
    )
    return replace(call, said=words, tools=tools, carried=carried)
