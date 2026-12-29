"""What is made of a person's full name."""

import pytest

from app.utils.names import handle_prefill, initials


class TestInitials:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Ada Example", "AE"),
            ("Bram van Voorbeeld", "BV"),
            ("Mirte van den Berg", "MB"),
            ("Ronald McDonald", "RM"),
            ("Émile Example", "ÉE"),
            ("Local Admin", "LA"),
        ],
    )
    def test_the_first_two_capitals(self, name: str, expected: str) -> None:
        assert initials(name) == expected

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Ada", "A"),
            ("Ada lovelace", "AL"),
            ("ada", "A"),
            ("jan-piet", "JP"),
            ("r2-d2", "RD"),
            ("---", "-"),
        ],
    )
    def test_a_name_with_fewer_capitals_still_gives_initials(
        self, name: str, expected: str
    ) -> None:
        assert initials(name) == expected


class TestHandlePrefill:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Bram van Voorbeeld", "bram"),
            ("Local Admin", "local"),
            ("Jean-Luc Example", "jean-luc"),
            ("Émile Example", "emile"),
            ("O'Brien", "obrien"),
            ("Straße", "strasse"),
            ("R2D2 Unit", "r2d2"),
            ("  Ada Example", "ada"),
        ],
    )
    def test_the_names_first_word_made_to_fit(self, name: str, expected: str) -> None:
        assert handle_prefill(name) == expected

    def test_a_word_with_nothing_that_fits_gives_none(self) -> None:
        assert handle_prefill("李雷 Example") == ""

    def test_no_name_gives_none(self) -> None:
        assert handle_prefill(None) == ""
