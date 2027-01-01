"""The collector's walk against Pilot's routes (F152.2): a home of the
scenario's transcript files, walked by the collector's own code over HTTP
with the stub labeller (F122.5), and what Pilot's record then holds, of a
file published whole with its labels (F152.6, F152.7), of one that grew,
published appended where no labeller answers (F152.15), of one only the
labeller makes differ, published as its labels alone (F152.3), and of the
labeller's vocabularies, and of the commits read from the clones of a
mirror the test serves from a folder of its own and the Files' classes
(F152.11, F158.5)."""

import json
import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import httpx
import pilot_collector
import pytest
from flask import Flask
from pilot_collector import labeller as running
from pilot_collector import walk, walk_calls
from pilot_collector.pilot import Pilot
from pilot_collector.walk import Walker
from pilot_scenario import SCENARIO, Builder
from sqlalchemy import select

from app.models import Walk
from tests.collector.walk.support import (
    LOGGER,
    OLDER,
    RECIPES,
    RIDES,
    SCALER,
    SCENARIOS,
    TOURS,
    UNLABELLED,
    UNTIL,
    _added,
    _aged,
    _calls,
    _configure,
    _copied,
    _file,
    _grown,
    _held,
    _named,
    _path,
    _read_under,
    _record,
    _refused_labels,
    _responded,
    _settings,
    _stands,
    _stub,
    _walks,
    _whole_instead,
)
from tests.support.clock import clock_by_hand
from tests.support.publications import COLLECTOR_TOKEN, collector_headers
from tests.support.supervisor import WAIT_SECONDS


def _in_order(app: Flask) -> list[str]:
    """The Transcripts Pilot holds, in the order their last publications
    were taken."""
    held = _held(app)
    return sorted(held, key=lambda name: held[name]["collected_at"])


def _ends(app: Flask) -> list[datetime]:
    """When Pilot stamped each walk's end, in their order."""
    with _record(app) as record:
        return list(record.scalars(select(Walk.ended_at).order_by(Walk.ended_at)))


class _Stop(threading.Event):
    """A walker's stop that keeps how long each wait on it was to last."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: list[float | None] = []

    def wait(self, timeout: float | None = None) -> bool:
        self.waits.append(timeout)
        return super().wait(timeout)


class TestAWalk:
    def test_the_first_walk_publishes_every_transcript_on_the_home(
        self, committed_app: Flask, home: Path, walker: Walker
    ) -> None:
        walked = walker.walk()

        assert (walked.listed, walked.published, walked.ended) == (3, 3, True)
        held = _held(committed_app)
        assert {name: each["stands"] for name, each in held.items()} == {
            name: _stands(_file(home, name)) for name in SCENARIOS
        }
        for each in held.values():
            assert each["replayed_size"] == each["stands"][0]
            assert each["collector"] == pilot_collector.VERSION
        built = {
            publication["session_id"]: len(publication["calls"])
            for publication in Builder(SCENARIO, UNTIL).publications()
            if publication.get("agent_id") is None
        }
        assert {name: _calls(committed_app, name) for name in built} == built
        assert _walks(committed_app) == 1

    def test_a_walk_of_a_home_pilot_holds_publishes_nothing_and_tells_its_end(
        self, committed_app: Flask, walker: Walker
    ) -> None:
        walker.walk()
        held = _held(committed_app)

        walked = walker.walk()

        assert (walked.listed, walked.published, walked.ended) == (3, 0, True)
        assert _held(committed_app) == held
        assert _walks(committed_app) == 2

    def test_it_tells_its_end_after_its_last_publication(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Pilot counts a publication to the walk whose end comes next. The
        second walk publishes in both its turns: a file that grew, and two
        read under an older version of the collector's."""

        def collected() -> list[datetime]:
            return [each["collected_at"] for each in _held(committed_app).values()]

        with monkeypatch.context() as older:
            _read_under(older, OLDER)
            walker.walk()
        before = collected()
        _grown(_file(home, RECIPES))

        walked = walker.walk()

        assert (walked.published, walked.waiting) == (3, 0)
        first, second = _ends(committed_app)
        assert max(before) <= first < min(collected())
        assert max(collected()) <= second

    @pytest.mark.parametrize(
        ("given", "labelled"),
        [({}, 3), (UNLABELLED, 0)],
        ids=["labelled", "where no labeller answers"],
    )
    def test_a_new_file_and_a_changed_one_are_published_and_the_rest_left(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        stop: threading.Event,
        given: dict[str, Any],
        labelled: int,
    ) -> None:
        """A file that grew, one at the same size at another time, and one
        the home did not have: the first is published appended, the others
        whole (F152.17), each with its labels where the labeller answers."""
        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            walker = Walker(pilot, _settings(pilot_url, home, **given), stop)
            walker.walk()
            before = _held(committed_app)
            _grown(_file(home, RECIPES))
            _aged(_file(home, SCALER), minutes=3)
            _copied(home)

            walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (
            3,
            1,
            labelled,
        )
        held = _held(committed_app)
        assert held[RIDES] == before[RIDES]
        for name in (RECIPES, SCALER):
            assert held[name]["stands"] == _stands(_file(home, name))
            assert held[name]["stands"] != before[name]["stands"]
        assert held[RECIPES]["replayed_size"] == before[RECIPES]["stands"][0]
        assert held[SCALER]["replayed_size"] == held[SCALER]["stands"][0]
        assert held[TOURS]["stands"] == _stands(_path(home, TOURS, "-work-BikeLog"))
        assert _calls(committed_app, TOURS) == _calls(committed_app, RIDES)

    def test_a_file_that_lost_its_end_is_published_as_it_stands(
        self, committed_app: Flask, home: Path, walker: Walker
    ) -> None:
        walker.walk()
        calls = _calls(committed_app, RIDES)
        path = _file(home, RIDES)
        lines = path.read_bytes().splitlines(keepends=True)
        kept = next(
            place
            for place, line in enumerate(lines)
            if json.loads(line)["type"] == "assistant"
        )
        path.write_bytes(b"".join(lines[: kept + 1]))

        walked = walker.walk()

        assert walked.published == 1
        assert _held(committed_app)[RIDES]["stands"] == _stands(path)
        assert 1 == _calls(committed_app, RIDES) < calls

    def test_what_pilot_holds_and_the_home_lacks_is_left_alone(
        self, committed_app: Flask, home: Path, walker: Walker
    ) -> None:
        walker.walk()
        held = _held(committed_app)
        _file(home, SCALER).unlink()
        _file(home, RIDES).unlink()

        walked = walker.walk()

        assert (walked.listed, walked.published, walked.ended) == (1, 0, True)
        assert _held(committed_app) == held

    def test_no_symlink_is_published(
        self, committed_app: Flask, home: Path, walker: Walker
    ) -> None:
        linked = _path(home, TOURS, "-work-BikeLog")
        linked.symlink_to(_file(home, RIDES))

        walked = walker.walk()

        assert walked.published == 3
        assert set(_held(committed_app)) == SCENARIOS

    def test_the_walks_interval_is_the_one_the_inventory_hands_over(
        self, committed_app: Flask, walker: Walker
    ) -> None:
        _configure(committed_app, interval=7.5)

        walker.walk()

        assert walker.interval == 7.5


class TestAWalksOrder:
    @pytest.mark.parametrize("batch", [64, 1], ids=["one-batch", "read-ahead"])
    def test_the_changed_come_first_then_the_behind_each_newest_first(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        batch: int,
    ) -> None:
        """Every transcript was read under an older version of the
        collector's, and two files are new, both changed longer ago than
        any of those: in one batch a turn, and in a batch a transcript,
        each read and labelled while the one before it publishes."""
        with monkeypatch.context() as older:
            _read_under(older, OLDER)
            walker.walk()
        monkeypatch.setattr(walk, "_BATCH", batch)
        assert {each["collector"] for each in _held(committed_app).values()} == {OLDER}
        files = {name: _file(home, name) for name in SCENARIOS}
        new, newer = f"{TOURS}/a1", f"{TOURS}/a2"
        _aged(_copied(home, new, of=SCALER), minutes=60 * 24 * 30)
        _aged(_copied(home, newer, of=SCALER), minutes=60 * 24 * 29)

        walked = walker.walk()

        assert (walked.published, walked.waiting) == (5, 0)
        behind = sorted(files, key=lambda name: _stands(files[name])[1], reverse=True)
        assert _in_order(committed_app) == [newer, new, *behind]
        assert {each["collector"] for each in _held(committed_app).values()} == {
            pilot_collector.VERSION
        }

    def test_the_behind_wait_for_the_next_walk_once_the_interval_has_passed(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as older:
            _read_under(older, OLDER)
            walker.walk()
        _copied(home)
        _configure(committed_app, interval=0.000_001)

        walked = walker.walk()

        assert (walked.published, walked.waiting, walked.ended) == (1, 3, True)
        held = _held(committed_app)
        assert held[TOURS]["collector"] == pilot_collector.VERSION
        assert {held[name]["collector"] for name in SCENARIOS} == {OLDER}
        assert _walks(committed_app) == 2

        _configure(committed_app, interval=30.0)
        walked = walker.walk()

        assert (walked.published, walked.waiting) == (3, 0)
        assert {each["collector"] for each in _held(committed_app).values()} == {
            pilot_collector.VERSION
        }

    @pytest.mark.parametrize("answers", [True, False], ids=["slow", "cut"])
    def test_the_labellers_time_is_not_taken_from_the_behinds_turn(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        stop: threading.Event,
        monkeypatch: pytest.MonkeyPatch,
        answers: bool,
    ) -> None:
        """A labeller that answers each call a second late, or is cut at
        its time limit, past the walk's interval, on a clock that only the
        labeller's calls move on."""
        with monkeypatch.context() as older:
            _read_under(older, OLDER)
            walker.walk()
        _configure(committed_app, interval=0.5)
        given: dict[str, Any] = {}
        if not answers:
            given = {
                "COLLECTOR_LABELLER": [
                    sys.executable,
                    "-c",
                    "import time; time.sleep(30)",
                ],
                "COLLECTOR_LABELLER_SECONDS": 1.0,
            }
        run = running.subprocess.run

        with (
            Pilot(pilot_url, COLLECTOR_TOKEN) as pilot,
            clock_by_hand(walk, walk_calls) as move_on,
        ):

            def late(command: list[str], **kwargs: Any) -> Any:
                if command[0] != "git":
                    move_on(1.0)
                return run(command, **kwargs)

            monkeypatch.setattr(running.subprocess, "run", late)
            walked = Walker(pilot, _settings(pilot_url, home, **given), stop).walk()

        assert (walked.published, walked.waiting) == (3, 0)
        assert (walked.stamps is not None) is answers
        assert {each["collector"] for each in _held(committed_app).values()} == {
            pilot_collector.VERSION
        }


def _noting(
    walker: Walker, monkeypatch: pytest.MonkeyPatch, folder: Path, *options: str
) -> Path:
    """Have the walker's labeller be the stub, run with `options`, noting
    when each of its calls ran in the file returned, in `folder`."""
    noted = folder / "calls.jsonl"
    _stub(walker, monkeypatch, "--calls", str(noted), *options)
    return noted


def _holding(
    monkeypatch: pytest.MonkeyPatch, folder: Path, call: int
) -> Callable[[], None]:
    """Have the stub hold the `label` call of that number from here on,
    counted from 1, until what is returned is called."""
    released = folder / "released"
    calls = 0
    run = running.subprocess.run

    def called(command: list[str], **given: Any) -> Any:
        nonlocal calls
        if command[-1] == "label":
            calls += 1
            if calls == call:
                command = [*command[:-1], "--held", str(released), command[-1]]
        return run(command, **given)

    monkeypatch.setattr(running.subprocess, "run", called)
    return released.touch


type Span = tuple[str, float, float | None]


"""What ran, when it began and when it ended; none where it has not."""


def _ran(noted: Path) -> list[Span]:
    """The stub's calls as it noted them, in the order they began: each
    one's verb."""
    began: dict[int, tuple[str, float]] = {}
    ended: dict[int, float] = {}
    for line in noted.read_text().splitlines() if noted.exists() else []:
        each = json.loads(line)
        if "began" in each:
            began[each["pid"]] = (each["verb"], each["began"])
        else:
            ended[each["pid"]] = each["ended"]
    return sorted(
        ((verb, at, ended.get(pid)) for pid, (verb, at) in began.items()),
        key=lambda span: span[1],
    )


def _labels_calls(noted: Path) -> list[Span]:
    """The stub's `label` calls as it noted them, in their order."""
    return [span for span in _ran(noted) if span[0] == "label"]


def _timed(
    walker: Walker,
    monkeypatch: pytest.MonkeyPatch,
    before: Callable[[int], None] = lambda _: None,
) -> list[Span]:
    """The walker's publications from here on, each by its transcript's
    name, and its walk's end, `end`, in the order they ended, each when the
    walker made it and when Pilot answered; `before` is called with a
    publication's place among them once the walker has made it and before
    it is sent, as if it took that long."""
    timed: list[Span] = []
    publications = 0

    def timing(made: Callable[..., None]) -> Callable[..., None]:
        def made_and_timed(*sent: Any) -> None:
            nonlocal publications
            began = time.time()
            if sent:
                publications += 1
                before(publications - 1)
            try:
                made(*sent)
            finally:
                timed.append((_named(sent[0]) if sent else "end", began, time.time()))

        return made_and_timed

    for name in ("publish", "publish_labels", "end_walk"):
        monkeypatch.setattr(walker._pilot, name, timing(getattr(walker._pilot, name)))
    return timed


def _ended(span: Span) -> float:
    """When `span` ended, which it has."""
    ended = span[2]
    assert ended is not None
    return ended


def _apart(spans: list[Span]) -> bool:
    """Whether each of `spans`, in their order, ended before the next
    began."""
    return all(
        ended is not None and ended <= after
        for (_, _, ended), (_, after, _) in pairwise(spans)
    )


class TestTheWalksRhythm:
    def test_a_walk_told_to_stop_publishes_no_further_and_tells_no_end(
        self, committed_app: Flask, walker: Walker, stop: threading.Event
    ) -> None:
        stop.set()

        walked = walker.walk()
        walker.run()

        assert (walked.listed, walked.published, walked.ended) == (3, 0, False)
        assert _held(committed_app) == {}
        assert _walks(committed_app) == 0

    def test_it_walks_at_the_inventorys_interval_until_it_is_stopped(
        self, committed_app: Flask, home: Path, walker: Walker, stop: threading.Event
    ) -> None:
        """One thread walks: a walk begins once the one before it has
        ended, so no two run at a time."""
        # The interval the walker goes by until an inventory hands it one:
        # longer than the wait, so that only the inventory's brings a second
        # walk within it.
        walker.interval = 2 * WAIT_SECONDS
        _configure(committed_app, interval=0.05)
        walking = threading.Thread(target=walker.run, daemon=True)
        walking.start()
        try:
            _await(lambda: _walks(committed_app) >= 2)
            assert set(_held(committed_app)) == SCENARIOS
            _copied(home)
            _await(lambda: TOURS in _held(committed_app))
        finally:
            stop.set()
            walking.join(WAIT_SECONDS)

        assert not walking.is_alive()
        walks = _walks(committed_app)
        time.sleep(0.2)
        assert _walks(committed_app) == walks

    def test_it_waits_out_what_a_walk_left_of_the_interval(
        self, committed_app: Flask, pilot_url: str, home: Path
    ) -> None:
        """A walk begins the interval after the one before it began."""
        # Longer than the wait for the walk and the one for its thread: only
        # the stop ends the walker's wait.
        interval = 3 * WAIT_SECONDS
        _configure(committed_app, interval=interval)
        stop = _Stop()
        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            walker = Walker(pilot, _settings(pilot_url, home), stop)
            walking = threading.Thread(target=walker.run, daemon=True)
            began = time.perf_counter()
            walking.start()
            try:
                _await(lambda: stop.waits)
                took = time.perf_counter() - began
            finally:
                stop.set()
                walking.join(WAIT_SECONDS)

        assert not walking.is_alive()
        wait = stop.waits[0]
        assert wait is not None
        assert interval - took <= wait < interval
        assert _walks(committed_app) == 1


class TestTheBatchReadAhead:
    """A walk publishes one transcript at a time while the batch after the
    one it publishes is read and labelled, a batch a transcript here."""

    @pytest.fixture(autouse=True)
    def a_batch_a_transcript(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(walk, "_BATCH", 1)

    def test_the_next_batch_is_labelled_while_the_one_before_it_publishes(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path_factory: pytest.TempPathFactory,
    ) -> None:
        """The stub pausing half a second before each line, and the first
        publication lasting until the second batch's `label` call has ended:
        that call ran while the first batch published, and the third batch
        is labelled once it has published. The labeller is called one call
        at a time, Pilot one publication at a time, and told the walk ended
        after the last."""
        noted = _noting(
            walker, monkeypatch, tmp_path_factory.mktemp("noted"), "--pause", "0.5"
        )

        def until_the_next_is_labelled(at: int) -> None:
            if at == 0:
                _await(
                    lambda: (
                        sum(ended is not None for _, _, ended in _labels_calls(noted))
                        == 2
                    )
                )

        timed = _timed(walker, monkeypatch, until_the_next_is_labelled)

        walked = walker.walk()

        assert (walked.published, walked.labelled, walked.ended) == (3, 3, True)
        assert [name for name, _, _ in timed] == [*_in_order(committed_app), "end"]
        first, during, third = _labels_calls(noted)
        publication = timed[0]
        assert _ended(first) <= publication[1] < _ended(during) < _ended(publication)
        assert _ended(publication) < third[1]
        assert _apart(_ran(noted))
        assert _apart(timed)

    def test_a_batch_read_ahead_once_the_interval_passed_publishes_nothing(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path_factory: pytest.TempPathFactory,
    ) -> None:
        """Every transcript behind, and the first publication lasting past
        the interval, on a clock that nothing else moves on, once the second
        batch was labelled: that batch, read and labelled ahead, publishes
        nothing and waits with the third for the next walk, its carry as it
        was."""
        with monkeypatch.context() as older:
            _read_under(older, OLDER)
            walker.walk()
        carries = {name: walker._carries.get(_file(home, name)) for name in SCENARIOS}
        _configure(committed_app, interval=2.0)
        noted = _noting(walker, monkeypatch, tmp_path_factory.mktemp("noted"))

        with clock_by_hand(walk, walk_calls) as move_on:

            def past_the_interval(at: int) -> None:
                if at == 0:
                    _await(lambda: len(_labels_calls(noted)) == 2)
                    move_on(2.0)

            timed = _timed(walker, monkeypatch, past_the_interval)

            walked = walker.walk()

        assert (walked.published, walked.waiting, walked.ended) == (1, 2, True)
        assert len(_labels_calls(noted)) == 2
        newest = sorted(
            SCENARIOS, key=lambda name: _stands(_file(home, name))[1], reverse=True
        )
        assert [name for name, _, _ in timed] == [newest[0], "end"]
        published = newest[0]
        held = _held(committed_app)
        assert {name for name in SCENARIOS if held[name]["collector"] == OLDER} == (
            SCENARIOS - {published}
        )
        assert walker._carries.get(_file(home, published)) is not carries[published]
        assert all(
            walker._carries.get(_file(home, name)) is carries[name]
            for name in SCENARIOS - {published}
        )

    def test_a_stop_waits_for_no_batch_read_ahead(
        self,
        committed_app: Flask,
        walker: Walker,
        stop: threading.Event,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path_factory: pytest.TempPathFactory,
    ) -> None:
        """The stub holding the second batch's `label` call until the test
        releases it, and the walk told to stop during the first publication
        while that call runs: the walk publishes no further and has ended
        before that call does."""
        noted = _noting(walker, monkeypatch, tmp_path_factory.mktemp("noted"))
        release = _holding(monkeypatch, noted.parent, call=2)

        def stopped(at: int) -> None:
            if at == 0:
                _await(lambda: len(_labels_calls(noted)) == 2)
                stop.set()

        timed = _timed(walker, monkeypatch, stopped)

        walked = walker.walk()

        ends = [ended for _, _, ended in _labels_calls(noted)]
        release()
        assert (walked.published, walked.labelled, walked.ended) == (1, 1, False)
        assert len(timed) == 1
        assert len(_held(committed_app)) == 1
        assert ends[0] is not None
        assert ends[1:] == [None]
        _await(lambda: None not in [ended for _, _, ended in _labels_calls(noted)])

    @pytest.mark.parametrize("again", ["whole-instead", "declared-again"])
    def test_a_publication_that_calls_the_labeller_waits_for_the_next_batchs_call(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        tmp_path_factory: pytest.TempPathFactory,
        again: str,
    ) -> None:
        """Two files grown, and the newer one's publication calling the
        labeller while the older one, the next batch, is labelled: its
        checkpoint no longer reads, so the labeller answers whole and it is
        labelled whole instead, or another declaration took the place from
        the kinds of work the stub declares, so Pilot refuses its labels and
        the vocabularies are declared again. The stub pausing before each
        line, longer than Pilot takes to refuse the labels, the labeller is
        still called one call at a time."""
        walker.walk()
        older = _file(home, RIDES)
        if again == "whole-instead":
            newer = _file(home, SCALER)
            carry = walker._carries.get(newer)
            assert carry is not None and carry.checkpoint is not None
            walker._carries.keep(
                newer,
                replace(carry, checkpoint=replace(carry.checkpoint, text="not one")),
            )
            _added(newer, _responded(newer, "msg_simmer"))
            calls = ["label", "label", "label", "stamps"]
        else:
            newer = _file(home, RECIPES)
            other = Builder(SCENARIO, UNTIL).vocabularies()
            other["lists"]["work_unit_kind"] = [
                {
                    "code": "pinch",
                    "name": "Pinch",
                    "description": "A pinch.",
                    "position": 1,
                }
            ]
            other["nesting"] = []
            answer = httpx.put(
                f"{pilot_url}/api/projects/collector/vocabularies",
                json=other,
                headers=collector_headers(),
            )
            assert answer.status_code == 204, answer.text
            _grown(newer)
            calls = ["label", "label", "stamps", "vocabularies"]
        _grown(older)
        _aged(older, 1)
        noted = _noting(
            walker,
            monkeypatch,
            tmp_path_factory.mktemp("noted"),
            "--pause",
            "0.5" if again == "whole-instead" else "2",
        )

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.labelled) == (2, 2)
        assert sorted(verb for verb, _, _ in _ran(noted)) == calls
        assert _apart(_ran(noted))
        assert _whole_instead(caplog) == (
            ["the labeller answered whole: checkpoint"]
            if again == "whole-instead"
            else []
        )
        assert _refused_labels(caplog) == []


def _await(holds: Any) -> None:
    """Wait until `holds` answers true."""
    until = time.perf_counter() + WAIT_SECONDS
    while not holds():
        assert time.perf_counter() < until, "it did not come to hold"
        time.sleep(0.02)
