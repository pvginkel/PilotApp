"""A data tool's answer within its budget (F150.17): its parts cut in a
fixed order, each by as few of its items as bring it within, else whole,
each cut named."""

from dataclasses import dataclass, replace

from app.dashboard.cap import BUDGET, Cut, within


@dataclass(frozen=True)
class _Answer:
    """Two parts of ten bytes an item, and the cuts named."""

    first: tuple[int, ...]
    second: tuple[int, ...]
    cut: tuple[str, ...] = ()


def _size(answer: _Answer) -> int:
    return 10 * (len(answer.first) + len(answer.second)) + len(answer.cut)


def _cut_first(answer: _Answer, count: int) -> _Answer:
    return replace(
        answer, first=answer.first[:-count], cut=(*answer.cut, f"first {count}")
    )


def _cut_second(answer: _Answer, count: int) -> _Answer:
    return replace(
        answer, second=answer.second[:-count], cut=(*answer.cut, f"second {count}")
    )


CUTS = (
    Cut(lambda answer: len(answer.first), _cut_first),
    Cut(lambda answer: len(answer.second), _cut_second),
)

ANSWER = _Answer(first=(1, 2, 3, 4), second=(5, 6, 7))


class TestWithin:
    def test_an_answer_within_its_budget_is_left_whole(self) -> None:
        assert within(ANSWER, 70, _size, CUTS) == ANSWER

    def test_the_first_part_loses_its_last_items_the_fewest_that_fit(self) -> None:
        assert within(ANSWER, 51, _size, CUTS) == _Answer(
            first=(1, 2), second=(5, 6, 7), cut=("first 2",)
        )

    def test_a_part_is_cut_whole_before_the_next_is_touched(self) -> None:
        assert within(ANSWER, 21, _size, CUTS) == _Answer(
            first=(), second=(5,), cut=("first 4", "second 2")
        )

    def test_a_part_with_nothing_to_cut_is_passed_over(self) -> None:
        assert within(replace(ANSWER, first=()), 11, _size, CUTS) == _Answer(
            first=(), second=(5,), cut=("second 2",)
        )

    def test_what_no_cut_brings_within_is_answered_cut_whole(self) -> None:
        assert within(ANSWER, 1, _size, CUTS) == _Answer(
            first=(), second=(), cut=("first 4", "second 3")
        )

    def test_its_budget_is_sixteen_kilobytes(self) -> None:
        assert BUDGET == 16_384
