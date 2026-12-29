"""How much one answer of the dashboard's engine carries at most, where a
spec reads what the page says past it: a series' points and its dots
(F154.1), the items behind a row (F165.1), and a conversation's calls in the
reader with the calls of one batch of its texts (F154.7).

The process holds one, at these figures. A testing route alone sets another,
`PUT /api/projects/testing/dashboard-bounds`, so that a spec meets each limit on a few
rows.
"""

from dataclasses import dataclass


@dataclass
class Limits:
    """The answers' limits, the process's one."""

    points: int = 2_000
    """The points a series answers, the latest."""

    dots: int = 4_000
    """The dots a panel of a series draws, the latest."""

    items: int = 2_000
    """The items a list of them answers, the earliest."""

    calls: int = 2_000
    """The calls of a conversation an answer carries, the first."""

    batch: int = 200
    """The calls one batch of a conversation's texts holds."""
