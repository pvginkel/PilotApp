"""A data tool's answer, 16 KB at most and saying what it left out
(F150.17). The cap is the route's, which measures the answer as it sends it,
so that what the answer names as cut is exact: the route gives its answer
the parts it may cut, in a fixed order, and each is cut by as few of its
items, the last first, as bring the answer within its budget, else whole,
before the next is touched. Each part names its own cut.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

BUDGET = 16 * 1024
"""The most bytes a data tool's answer takes, as JSON."""


@dataclass(frozen=True)
class Cut[Answer]:
    """A part of an answer that may be cut: how many items of it the answer
    holds, and the answer with the last `count` of them cut, saying so."""

    held: Callable[[Answer], int]
    cut: Callable[[Answer, int], Answer]


def within[Answer](
    answer: Answer,
    budget: int,
    size: Callable[[Answer], int],
    cuts: Sequence[Cut[Answer]],
) -> Answer:
    """`answer` within `budget` bytes as `size` measures it: each of `cuts`
    in turn while it is past the budget, by the fewest of its items that
    bring it within, else all of them."""
    for part in cuts:
        if size(answer) <= budget:
            break
        held = part.held(answer)
        if not held:
            continue
        fewest, most = 1, held
        while fewest < most:
            count = (fewest + most) // 2
            if size(part.cut(answer, count)) <= budget:
                most = count
            else:
                fewest = count + 1
        answer = part.cut(answer, fewest)
    return answer
