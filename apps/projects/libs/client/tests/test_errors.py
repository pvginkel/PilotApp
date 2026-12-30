"""What goes wrong, as an app hands it on."""

import pytest

from pilot_projects_client.errors import NotLetInError, RefusedError


@pytest.mark.parametrize("refusal", [NotLetInError, RefusedError])
def test_a_refusal_has_its_words_whole(
    refusal: type[NotLetInError | RefusedError],
) -> None:
    words = "Cannot read notes.md because it is a folder [not-a-file]"

    said = refusal(409, "INVALID_OPERATION", words)

    assert (said.status, said.code, said.words) == (409, "INVALID_OPERATION", words)
    assert str(said) == words


def test_whoever_is_not_let_in_is_told_apart_from_what_is_refused() -> None:
    assert not issubclass(NotLetInError, RefusedError)
    assert not issubclass(RefusedError, NotLetInError)
