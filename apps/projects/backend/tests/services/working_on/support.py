"""The helpers the working-on tests share."""

CLAIMED = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""


"""An action the pass claimed, the document's one block."""


CLAIMED_AND_OPEN = (
    CLAIMED
    + """
```action id=A2
```

```decision id=D1
options:
  - Friday
  - Monday
```
"""
)


"""The claimed action beside an action and a decision that wait on the
person."""


QUESTION = "# Where do we pitch?\n\n```question id=Q1\n```\n"


"""A question, the document's one block: what a research checks a fact for,
or what a run asks the person."""


REPORT = "# The survey\n\nNine of ten want the lake.\n"


"""A document with no block: a research's answer, or a report."""
