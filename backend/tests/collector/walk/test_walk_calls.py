"""The collector's walk against Pilot's routes (F152.2): a home of the
scenario's transcript files, walked by the collector's own code over HTTP
with the stub labeller (F122.5), and what Pilot's record then holds, and of
the labeller's vocabularies."""

import logging
import shutil
import threading
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from pilot_collection.vocabularies import VocabulariesSchema
from pilot_collector import home as collector_home
from pilot_collector import reader, walk
from pilot_collector.home import transcript
from pilot_collector.pilot import NotAdmitted, Pilot, Refused
from pilot_collector.settings import Settings
from pilot_collector.walk import Walker
from pilot_scenario import SCENARIO, labeller, labeller_records

from app.services import publication_service
from tests.collector.walk.support import (
    LOGGER,
    PUBLICATIONS,
    RECIPES,
    RIDES,
    SCALER,
    SCENARIOS,
    TOURS,
    _aged,
    _configure,
    _copied,
    _facts,
    _file,
    _grown,
    _held,
    _kinds,
    _line_nested_past_reading,
    _lines,
    _path,
    _records,
    _replays,
    _scenarios_kinds,
    _sent,
    _set_aside,
    _settings,
    _stands,
    _verbs,
    _walks,
    _with_kinds,
    _written,
)
from tests.support.publications import COLLECTOR_TOKEN


def _directory_a_number(path: Path) -> None:
    lines = _lines(path)
    next(line for line in lines if "cwd" in line)["cwd"] = 0
    _written(path, lines)


def _tool_with_no_name(path: Path) -> None:
    lines = _lines(path)
    asked = next(
        block
        for line in lines
        if line["type"] == "assistant"
        for block in line["message"]["content"]
        if block["type"] == "tool_use"
    )
    asked["name"] = None
    _written(path, lines)


class TestTheReplayAtRest:
    @pytest.fixture
    def appended(self, committed_app: Flask, home: Path, walker: Walker) -> Path:
        """A transcript Pilot holds with an appended publication since its
        last whole one, its labels with it, its file unchanged for eleven
        minutes: the file grew by a line that is no fact's."""
        walker.walk()
        path = _file(home, RIDES)
        whole = path.stat().st_size
        _grown(path)
        _aged(path, minutes=11)

        walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 1, 1)
        held = _held(committed_app)[RIDES]
        assert held["replayed_size"] == whole < held["stands"][0] == _stands(path)[0]
        return path

    def test_it_waits_while_the_file_has_not_stood_the_settling_time(
        self, committed_app: Flask, appended: Path, walker: Walker
    ) -> None:
        _configure(committed_app, settling=3600.0)
        held = _held(committed_app)

        walked = walker.walk()

        assert walked.published == 0
        assert _held(committed_app) == held

    def test_a_settled_file_is_published_whole_once(
        self,
        committed_app: Flask,
        appended: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Its labels with it: what the appended labelling left is what the
        whole one gives, so Pilot logs no row it changes (F152.16)."""
        _configure(committed_app, settling=600.0)
        held = _facts(committed_app, RIDES)

        with caplog.at_level(logging.WARNING, PUBLICATIONS):
            walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 0, 1)
        now = _held(committed_app)[RIDES]
        assert now["replayed_size"] == now["stands"][0] == appended.stat().st_size
        assert _replays(caplog) == []
        assert _facts(committed_app, RIDES) == held
        assert walker.walk().published == 0


class TestWhatAWalkSetsAside:
    def test_a_file_it_cannot_read_is_logged_once_as_it_stands(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        nowhere = _path(home, TOURS, "-work-BikeLog")
        nowhere.write_bytes(b'{"type": "summary", "summary": "Tours"}\n')
        torn = _path(home, f"{TOURS}/a1", "-work-BikeLog")
        torn.parent.mkdir(parents=True)
        torn.write_bytes(b'{"type": "user"\n')

        with caplog.at_level(logging.WARNING, LOGGER):
            walks = [walker.walk(), walker.walk()]

        assert [(walk.published, walk.set_aside) for walk in walks] == [(3, 2), (0, 0)]
        assert all(walk.ended for walk in walks)
        assert sorted(_set_aside(caplog)) == [
            f"The transcript {TOURS}, {nowhere}, is set aside until its file"
            " changes: it cannot be read: no line names a working directory",
            f"The transcript {TOURS}/a1, {torn}, is set aside until its file"
            " changes: it cannot be read: line 1 is not a line the collector"
            " reads: JSONDecodeError: Expecting ',' delimiter: line 1 column 16"
            " (char 15)",
        ]
        assert set(_held(committed_app)) == SCENARIOS

    def test_it_is_taken_again_once_its_file_changes(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _path(home, TOURS, "-work-BikeLog")
        path.write_bytes(b'{"type": "summary", "summary": "Tours"}\n')

        with caplog.at_level(logging.WARNING, LOGGER):
            walker.walk()
            _grown(path)
            again = walker.walk()
            shutil.copyfile(_file(home, RIDES), path)
            readable = walker.walk()

        assert (again.published, again.set_aside) == (0, 1)
        assert (readable.published, readable.set_aside) == (1, 0)
        assert len(_set_aside(caplog)) == 2
        assert TOURS in _held(committed_app)

    def test_a_file_that_cannot_be_opened_costs_the_walk_that_transcript_alone(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A folder stands where a result says its output was saved."""
        [saved] = (_file(home, RECIPES).with_suffix("") / "tool-results").glob(
            "mcp-*.txt"
        )
        saved.unlink()
        saved.mkdir()

        with caplog.at_level(logging.WARNING, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.set_aside, walked.ended) == (2, 1, True)
        assert _set_aside(caplog) == [
            f"The transcript {RECIPES}, {_file(home, RECIPES)}, is set aside until"
            " its file changes: it cannot be read: [Errno 21] Is a directory:"
            f" '{saved}'"
        ]
        assert set(_held(committed_app)) == {SCALER, RIDES}

    @pytest.mark.parametrize(
        ("spoil", "raised"),
        [
            (
                _directory_a_number,
                "TypeError: argument should be a str or an os.PathLike object",
            ),
            (
                _tool_with_no_name,
                "AttributeError: 'NoneType' object has no attribute 'split'",
            ),
            (
                _line_nested_past_reading,
                "RecursionError: maximum recursion depth exceeded",
            ),
        ],
        ids=["a directory that is a number", "a tool with no name", "a nested line"],
    )
    def test_a_file_the_reader_raises_on_costs_the_walk_that_transcript_alone(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
        spoil: Any,
        raised: str,
    ) -> None:
        """The newest file of the home is one whose lines the reader does
        not refuse as unreadable."""
        path = _copied(home)
        spoil(path)

        with caplog.at_level(logging.WARNING, LOGGER):
            walks = [walker.walk(), walker.walk()]

        assert [(walk.published, walk.set_aside) for walk in walks] == [(3, 1), (0, 0)]
        assert all(walk.ended for walk in walks)
        [logged] = _set_aside(caplog)
        assert logged.startswith(
            f"The transcript {TOURS}, {path}, is set aside until its file changes:"
            f" reading it raised {raised}"
        )
        assert set(_held(committed_app)) == SCENARIOS

    def test_a_file_gone_since_the_walk_listed_it_is_no_longer_on_the_home(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        def listed_then_gone(projects: Path) -> list[collector_home.Listed]:
            listed = collector_home.transcripts(projects)
            _file(home, RIDES).unlink()
            return listed

        monkeypatch.setattr(walk, "transcripts", listed_then_gone)

        with caplog.at_level(logging.WARNING, LOGGER):
            walked = walker.walk()

        assert (walked.listed, walked.published, walked.set_aside) == (3, 2, 0)
        assert walked.ended
        assert _set_aside(caplog) == []
        assert set(_held(committed_app)) == {RECIPES, SCALER}

    def test_a_publication_too_large_for_pilot_is_logged_and_the_walk_goes_on(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Pilot's cap on a body stands between the two largest
        publications of the home."""
        sizes = sorted(
            len(
                reader.read(
                    each.transcript, walker._settings
                ).publication.model_dump_json(exclude_none=True)
            )
            for each in collector_home.transcripts(home / "projects")
        )
        committed_app.config["MAX_CONTENT_LENGTH"] = (sizes[-1] + sizes[-2]) // 2

        with caplog.at_level(logging.WARNING, LOGGER):
            walks = [walker.walk(), walker.walk()]
            _aged(_file(home, RECIPES), minutes=1)
            again = walker.walk()

        assert [(walk.published, walk.set_aside) for walk in walks] == [(2, 1), (0, 0)]
        assert all(walk.ended for walk in walks)
        assert (again.published, again.set_aside) == (0, 1)
        logged = _set_aside(caplog)
        assert len(logged) == 2
        assert logged[0].startswith(
            f"The transcript {RECIPES}, {_file(home, RECIPES)}, is set aside until"
            " its file changes: Pilot refused it with 413: "
        )
        assert set(_held(committed_app)) == {SCALER, RIDES}
        assert _walks(committed_app) == 3


class TestPilotsAnswers:
    def test_a_publication_that_does_not_validate_is_refused_with_its_faults(
        self, committed_app: Flask, pilot_url: str, home: Path, walker: Walker
    ) -> None:
        found = transcript(home / "projects", _file(home, SCALER))
        faulty = reader.read(found, walker._settings).publication.model_copy(
            update={"environment": "ben-recipebox-51f0c2"}
        )

        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            with pytest.raises(Refused) as refused:
                pilot.publish(faulty)

        assert str(refused.value).startswith("400: ")
        assert "a sub-agent's thread is hosted by no environment" in str(refused.value)
        assert _held(committed_app) == {}

    def test_a_walk_under_another_bearer_ends_at_its_first_call(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        stop: threading.Event,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with Pilot(pilot_url, "another-invented-token") as pilot:
            walker = Walker(pilot, _settings(pilot_url, home), stop)
            with caplog.at_level(logging.WARNING, LOGGER):
                walked = walker.walk()

            with pytest.raises(NotAdmitted):
                pilot.end_walk()

        assert (walked.listed, walked.published, walked.ended) == (0, 0, False)
        assert [
            (record.levelname, record.getMessage())
            for record in caplog.records
            if record.name == LOGGER
        ] == [
            (
                "ERROR",
                "The walk ended early: Pilot does not take the collector's bearer",
            )
        ]
        assert _held(committed_app) == {}
        assert _walks(committed_app) == 0

    def test_a_walk_in_a_protocol_version_pilot_does_not_take_ends_at_its_first_call(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setattr(publication_service, "COLLECTOR_PROTOCOL_MIN", 4)
        monkeypatch.setattr(publication_service, "COLLECTOR_PROTOCOL_MAX", 5)

        with caplog.at_level(logging.WARNING, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.ended) == (0, False)
        assert [
            (record.levelname, record.getMessage())
            for record in caplog.records
            if record.name == LOGGER
        ] == [
            (
                "ERROR",
                "The walk ended early: Pilot takes the protocol versions 4 to 5,"
                " and the collector speaks 3",
            )
        ]
        assert _held(committed_app) == {}
        assert _walks(committed_app) == 0

    def test_the_walk_after_one_pilot_did_not_admit_starts_over(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as newer:
            newer.setattr(publication_service, "COLLECTOR_PROTOCOL_MIN", 4)
            newer.setattr(publication_service, "COLLECTOR_PROTOCOL_MAX", 5)
            walker.walk()

        walked = walker.walk()

        assert (walked.published, walked.ended) == (3, True)
        assert set(_held(committed_app)) == SCENARIOS


def _no_stamps(caplog: pytest.LogCaptureFixture) -> list[tuple[str, str]]:
    """The walk's lines that say it has no labeller's stamps, and why."""
    told = "The walk has no labeller's stamps, and publishes no label: "
    return [
        (record.levelname, record.getMessage().removeprefix(told))
        for record in caplog.records
        if record.name == LOGGER and record.getMessage().startswith(told)
    ]


def _walks_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The walk's own lines, one at each walk's end."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER and record.getMessage().startswith("A walk over ")
    ]


class TestTheLabeller:
    """The labeller at every walk (F152.6, F152.7): the stamps of every
    transcript on the home in one call, and the vocabularies declared to
    Pilot."""

    def test_the_first_walk_declares_its_vocabularies_and_takes_its_stamps(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        verbs = _verbs(monkeypatch)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert verbs == ["stamps", "vocabularies", "label", "classes"]
        assert walked.stamps is not None
        assert walked.stamps.version == labeller_records.VERSION
        assert {
            session_id if agent_id is None else f"{session_id}/{agent_id}"
            for session_id, agent_id in walked.stamps.stamps
        } == SCENARIOS
        assert _kinds(committed_app) == _scenarios_kinds()
        assert (walked.published, walked.labelled, walked.ended) == (3, 3, True)
        assert (
            f"The vocabularies of the labeller {labeller_records.VERSION} are declared to Pilot"
        ) in caplog.messages
        assert _walks_lines(caplog)[0].endswith(
            f"s; the labeller {labeller_records.VERSION}'s stamps took"
            f" {walked.stamps.seconds:.2f} s"
        )

    def test_a_walk_where_nothing_changed_calls_it_once_for_the_stamps(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """It classes no File, and asks Pilot for none beyond the knowledge
        that none waits (R14)."""
        walker.walk()
        verbs = _verbs(monkeypatch)
        sent = _sent(walker, monkeypatch)
        asked = _files_asked(walker, monkeypatch)
        caplog.clear()

        with caplog.at_level(logging.DEBUG, LOGGER):
            walked = walker.walk()

        assert verbs == ["stamps"]
        assert asked == [(True, 0)]
        assert (walked.published, sent, walked.classed, walked.ended) == (
            0,
            [],
            0,
            True,
        )
        (line,) = _walks_lines(caplog)
        assert f"; the labeller {labeller_records.VERSION}'s stamps took " in line

    def test_it_declares_again_once_its_declarations_change(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        walker.walk()
        _with_kinds(home, *SCENARIO.kinds, "pinch")
        verbs = _verbs(monkeypatch)

        walker.walk()
        walker.walk()

        assert verbs == ["stamps", "vocabularies", "stamps"]
        assert _kinds(committed_app) == _scenarios_kinds((*SCENARIO.kinds, "pinch"))

    def test_it_declares_again_under_another_version_of_the_labellers(
        self, walker: Walker, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The same declarations, of another version: a version's labels
        are published only after its vocabularies are declared."""
        walker.walk()
        monkeypatch.setattr(
            walker._labeller, "_named", labeller.command("--version", "1.0.1")
        )
        verbs = _verbs(monkeypatch)
        declared: list[str] = []
        declare = walker._pilot.declare

        def kept(vocabularies: VocabulariesSchema) -> None:
            declared.append(vocabularies.version)
            declare(vocabularies)

        monkeypatch.setattr(walker._pilot, "declare", kept)

        walker.walk()

        assert (verbs, declared) == (["stamps", "vocabularies"], ["1.0.1"])

    def test_a_collector_that_restarted_declares_once_more(
        self,
        pilot_url: str,
        home: Path,
        walker: Walker,
        stop: threading.Event,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        walker.walk()
        verbs = _verbs(monkeypatch)

        walked = Walker(walker._pilot, _settings(pilot_url, home), stop).walk()

        assert verbs == ["stamps", "vocabularies", "classes"]
        assert walked.classed == 2


class TestNoLabellerToRun:
    """A walk no labeller answers publishes as it would with none (F152.6;
    `labeller.md`, "the collector then labels nothing")."""

    @pytest.mark.parametrize(
        ("given", "why"),
        [
            (
                {
                    "COLLECTOR_LABELLER": Settings.model_fields[
                        "COLLECTOR_LABELLER"
                    ].default
                },
                "no copy is installed: the home has no plugins/installed_plugins.json",
            ),
            (
                {"COLLECTOR_LABELLER": labeller.command("--speaks", "2")},
                "it refused the `stamps` call: contract: contract 1 is not spoken here",
            ),
        ],
    )
    def test_none_installed_or_another_contract_publishes_facts_alone(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        stop: threading.Event,
        given: dict[str, Any],
        why: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            walker = Walker(pilot, _settings(pilot_url, home, **given), stop)
            with caplog.at_level(logging.INFO, LOGGER):
                walks = [walker.walk(), walker.walk()]

        assert [(walk.published, walk.stamps, walk.ended) for walk in walks] == [
            (3, None, True),
            (0, None, True),
        ]
        assert set(_held(committed_app)) == SCENARIOS
        assert _no_stamps(caplog) == [
            ("WARNING", f"the labeller did not answer: {why}")
        ]
        assert _walks_lines(caplog)[0].endswith(" s; no labeller's stamps")
        assert _kinds(committed_app) == ([], set())

    def test_a_call_that_fails_publishes_facts_and_the_next_that_answers_declares(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Run records that do not parse crash the stub. Once it answers,
        what was published meanwhile is labelled whole, the file that grew
        and the two Pilot holds with no stamp."""
        kept = _records(home).read_text()
        _records(home).write_text("{")

        with caplog.at_level(logging.INFO, LOGGER):
            failed = walker.walk()
            _records(home).write_text(kept)
            _grown(_file(home, RIDES))
            answered = walker.walk()

        assert (failed.published, failed.labelled, failed.stamps) == (3, 0, None)
        assert (answered.published, answered.labelled) == (3, 3)
        assert answered.stamps is not None
        ((level, why),) = _no_stamps(caplog)
        assert level == "WARNING"
        assert why.startswith(
            "the labeller did not answer: its `stamps` call exited 1:"
            " json.decoder.JSONDecodeError: "
        )
        assert (
            f"The labeller {labeller_records.VERSION} answers again" in caplog.messages
        )
        assert _kinds(committed_app) == _scenarios_kinds()

    def test_vocabularies_pilot_refuses_leave_the_walk_with_no_stamps(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A kind of work declared twice is a declaration that contradicts
        itself; it is asked again at the next walk."""
        _with_kinds(home, "errand", "errand")
        verbs = _verbs(monkeypatch)

        with caplog.at_level(logging.INFO, LOGGER):
            walks = [walker.walk(), walker.walk()]

        assert [(walk.published, walk.stamps) for walk in walks] == [
            (3, None),
            (0, None),
        ]
        assert verbs == ["stamps", "vocabularies"] * 2
        ((level, why),) = _no_stamps(caplog)
        assert level == "WARNING"
        assert why.startswith("Pilot refused the labeller's vocabularies with 400: ")
        assert "the code `errand` is declared 2 times" in why
        assert _kinds(committed_app) == ([], set())


def _files_asked(
    walker: Walker, monkeypatch: pytest.MonkeyPatch
) -> list[tuple[bool, int]]:
    """Each call of the walker's for Pilot's Files from here on: whether it
    asked for those with no class, and how many Pilot gave."""
    asked: list[tuple[bool, int]] = []
    files = walker._pilot.files

    def kept(*, unclassed: bool) -> Any:
        given = files(unclassed=unclassed)
        asked.append((unclassed, len(given.files)))
        return given

    monkeypatch.setattr(walker._pilot, "files", kept)
    return asked
