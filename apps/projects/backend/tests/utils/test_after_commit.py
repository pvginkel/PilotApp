"""The after-commit callbacks' run: taken off the list before the first runs,
so that a callback whose own commit runs the callbacks, as a `scoped_session`
it opens does at its exit, runs neither itself nor the others again. And their
clear, which tells the ones that ask for it."""

from collections.abc import Iterator

import pytest

from app.utils.after_commit import (
    after_commit,
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)


@pytest.fixture(autouse=True)
def _cleared() -> Iterator[None]:
    clear_after_commit_callbacks()
    try:
        yield
    finally:
        clear_after_commit_callbacks()


def test_a_callback_whose_own_commit_runs_the_callbacks_runs_once() -> None:
    runs: list[str] = []

    def first() -> None:
        runs.append("first")
        # What a `scoped_session` opened here runs at its own commit.
        run_after_commit_callbacks()

    after_commit(first)
    after_commit(lambda: runs.append("second"))

    run_after_commit_callbacks()

    assert runs == ["first", "second"]


def test_what_a_callbacks_own_commit_registered_runs_at_that_commit() -> None:
    runs: list[str] = []

    def outer() -> None:
        runs.append("outer")
        after_commit(lambda: runs.append("inner"))
        run_after_commit_callbacks()

    after_commit(outer)

    run_after_commit_callbacks()

    assert runs == ["outer", "inner"]


class _Held:
    """A callback that notes what becomes of it."""

    def __init__(self, notes: list[str], name: str = "held") -> None:
        self.notes = notes
        self.name = name

    def __call__(self) -> None:
        self.notes.append(f"{self.name} ran")

    def dropped(self) -> None:
        self.notes.append(f"{self.name} dropped")


def test_one_that_is_cleared_is_told_once_if_it_asks() -> None:
    notes: list[str] = []
    after_commit(_Held(notes))
    after_commit(lambda: notes.append("the other ran"))

    clear_after_commit_callbacks()
    clear_after_commit_callbacks()

    assert notes == ["held dropped"]


def test_one_that_ran_is_not_told_by_the_clear_behind_it() -> None:
    notes: list[str] = []
    after_commit(_Held(notes))

    run_after_commit_callbacks()
    clear_after_commit_callbacks()

    assert notes == ["held ran"]


def test_one_that_fails_as_it_is_told_keeps_it_from_no_other(
    caplog: pytest.LogCaptureFixture,
) -> None:
    notes: list[str] = []

    class Broken(_Held):
        def dropped(self) -> None:
            raise RuntimeError("no hands")

    after_commit(Broken(notes))
    after_commit(_Held(notes))

    clear_after_commit_callbacks()

    assert notes == ["held dropped"]
    assert "failed as dropped" in caplog.text
