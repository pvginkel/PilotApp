"""A publication's clock: its phases and the line it logs."""

import logging
import re

import pytest

from app.services.publication_clock import PublicationClock

LOGGER = "app.services.publication_clock"


def _line(caplog: pytest.LogCaptureFixture) -> str:
    [record] = [record for record in caplog.records if record.name == LOGGER]
    assert record.levelno == logging.INFO
    return record.getMessage()


class TestPublicationClock:
    def test_a_committed_call_logs_every_phase_in_the_order_first_started(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = PublicationClock()
        clock.names("conversation/agent", "whole with labels", 3)
        for phase in ("checks", "turns", "checks", "facts", "commit"):
            clock.start(phase)

        with caplog.at_level(logging.INFO, logger=LOGGER):
            clock.committed()

        assert re.fullmatch(
            r"Publication of transcript conversation/agent, whole with labels,"
            r" 3 calls: 204 in \d+ ms"
            r" \(body \d+, checks \d+, turns \d+, facts \d+, commit \d+\)",
            _line(caplog),
        )

    def test_a_refused_call_logs_its_answer_and_nothing_committed(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = PublicationClock()
        clock.names("conversation", "appended without labels", 1)
        clock.start("checks")

        with caplog.at_level(logging.INFO, logger=LOGGER):
            clock.refused(409)

        assert re.fullmatch(
            r"Publication of transcript conversation, appended without labels,"
            r" 1 calls: 409 in \d+ ms \(body \d+, checks \d+\), nothing committed",
            _line(caplog),
        )

    def test_a_call_never_named_is_a_body_not_read(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            PublicationClock().refused(413)

        assert re.fullmatch(
            r"Publication of a body not read: 413 in \d+ ms \(body \d+\),"
            r" nothing committed",
            _line(caplog),
        )
