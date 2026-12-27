"""The collector's walk against Pilot's routes (F152.2): a file that grew,
published appended (F152.15), and its boundary's places against Pilot's
check of them, and labelled from the labeller's boundary on (F152.16)."""

import json
import logging
import threading
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from pilot_collector import reader
from pilot_collector.home import transcript
from pilot_collector.pilot import NotAppendable, Pilot
from pilot_collector.walk import Walker
from sqlalchemy import select, update

from app.models import Call, Launch, Prompt
from tests.collector.walk.support import (
    LOGGER,
    NO_CHECKPOINT,
    OLDER,
    PUBLICATIONS,
    RECIPES,
    RIDES,
    SCALER,
    SCENARIOS,
    _added,
    _calls_of,
    _configure,
    _facts,
    _file,
    _grown,
    _held,
    _labelled_under,
    _labels,
    _later,
    _line,
    _lines,
    _modes,
    _record,
    _records,
    _replays,
    _requests,
    _responded,
    _resumed,
    _sent,
    _settings,
    _stands,
    _stub,
    _thread,
    _whole_instead,
)
from tests.support.publications import COLLECTOR_TOKEN


class TestTheBoundarysPlaces:
    """The four places an appended call names, against Pilot's check of
    them: Pilot refuses a call whose first Launch or Prompt is another than
    the row it holds at the boundary's place, and the transcript is then
    published whole in the same walk."""

    @pytest.fixture
    def resumed(self, home: Path, walker: Walker) -> Path:
        """A main thread two processes wrote, the second still running and
        given one more prompt after its last response: Pilot holds it, the
        prompt taken appended."""
        path = _file(home, RIDES)
        lines = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(b"".join(lines + _resumed(lines)[:-2]))
        walker.walk()
        last = [line for line in _lines(path) if "uuid" in line][-1]
        _added(
            path,
            _line(
                type="user",
                uuid="b1c6a0de-52f7-4d3b-9a08-6e4f1d7c2a95",
                parentUuid=last["uuid"],
                timestamp="2026-11-12T10:40:00.000Z",
                cwd=last["cwd"],
                version=last["version"],
                promptSource="typed",
                message={"role": "user", "content": "And the brakes?"},
            ),
        )
        assert walker.walk().appended == 1
        return path

    def test_an_appended_call_names_the_places_of_the_first_it_carries(
        self,
        committed_app: Flask,
        resumed: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The boundary is the file's last Call, in its second Launch, and
        the one Prompt after it is the transcript's last."""
        held = _facts(committed_app, RIDES)
        sent = _sent(walker, monkeypatch)
        _grown(resumed)

        walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 1)
        (publication,) = sent
        assert publication.appended is not None
        assert publication.appended.boundary.model_dump() == {
            "call": len(held["calls"]),
            "launch": 2,
            "prompt": len(held["prompts"]),
            "compaction": 1,
        }
        (launch,) = publication.launches
        (prompt,) = launch.prompts
        assert launch.started_at == held["launches"][1]["started_at"]
        assert prompt.received_at == held["prompts"][-1]["received_at"]
        assert publication.calls[0].message_id == held["calls"][-1]["message_id"]
        assert _facts(committed_app, RIDES) == held

    @pytest.mark.parametrize(
        ("entity", "time", "fact", "did"),
        [
            (Launch, "started_at", "launch", "begun"),
            (Prompt, "received_at", "prompt", "received"),
        ],
        ids=["another launch", "another prompt"],
    )
    def test_pilot_refuses_a_call_whose_first_is_not_the_row_it_holds_there(
        self,
        committed_app: Flask,
        resumed: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
        entity: Any,
        time: str,
        fact: str,
        did: str,
    ) -> None:
        """Pilot's row at the boundary's place is made another: its time a
        second later than the file says."""
        held = _facts(committed_app, RIDES)
        with _record(committed_app) as record:
            thread = _thread(record, RIDES)
            row = record.scalars(
                select(entity)
                .where(entity.transcript_id == thread.id)
                .order_by(entity.id.desc())
                .limit(1)
            ).one()
            read = getattr(row, time)
            record.execute(
                update(entity)
                .where(entity.id == row.id)
                .values({time: read + timedelta(seconds=1)})
            )
            record.commit()
        place = {"launch": 2, "prompt": len(held["prompts"])}[fact]
        _grown(resumed)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == [
            f"Pilot refused it appended: Cannot append to transcript {RIDES}"
            f" because the boundary's `{fact}` is {place}, where Pilot holds a"
            f" {fact} {did} at {(read + timedelta(seconds=1)).isoformat()}, and"
            f" the call's first was {did} at {read.isoformat()}"
        ]
        assert _facts(committed_app, RIDES) == held
        now = _held(committed_app)[RIDES]
        assert now["replayed_size"] == now["stands"][0] == _stands(resumed)[0]

    def test_pilots_refusal_is_the_clients_own_failure(
        self, committed_app: Flask, pilot_url: str, home: Path, walker: Walker
    ) -> None:
        walker.walk()
        found = transcript(home / "projects", _file(home, RIDES))
        whole = reader.read(found, walker._settings)
        _grown(_file(home, RIDES))
        grown = reader.read(found, walker._settings, whole.carry).publication
        assert grown.appended is not None
        stale = grown.model_copy(
            update={
                "appended": grown.appended.model_copy(
                    update={
                        "builds_on": grown.appended.builds_on.model_copy(
                            update={"collector": OLDER}
                        )
                    }
                )
            }
        )

        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            with pytest.raises(NotAppendable) as refused:
                pilot.publish(stale)

        assert str(refused.value) == (
            f"Cannot append to transcript {RIDES} because Pilot holds it at another"
            " size, time or collector's version than the call builds on"
        )
        assert _held(committed_app)[RIDES]["stands"][0] == whole.publication.file_size


class TestTheCarrysBound:
    def test_past_it_the_transcript_that_grew_longest_ago_is_published_whole_once(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        stop: threading.Event,
    ) -> None:
        """Two carries are kept of three transcripts: after the first walk
        those of the two files changed last. The third then grows, and its
        carry takes the place of the older of the two."""
        bound = Walker(
            walker._pilot,
            _settings(pilot_url, home, COLLECTOR_CARRY_TRANSCRIPTS=2),
            stop,
        )
        bound.walk()
        before = _held(committed_app)
        newest, older, oldest = sorted(
            SCENARIOS, key=lambda name: before[name]["stands"][1], reverse=True
        )

        def grown(*names: str) -> tuple[int, int]:
            for name in names:
                _grown(_file(home, name))
            walked = bound.walk()
            return walked.published, walked.appended

        assert grown(oldest) == (1, 0)
        held = _held(committed_app)[oldest]
        assert held["replayed_size"] == held["stands"][0] > before[oldest]["stands"][0]
        assert grown(oldest, newest) == (2, 2)
        assert grown(older) == (1, 0)
        assert grown(older) == (1, 1)


def _returned_to(path: Path, tool_use_id: str, said: str) -> bytes:
    """The result of the tool call of that id, after the thread's last
    line."""
    lines = _lines(path)
    last = [line for line in lines if "uuid" in line][-1]
    return _line(
        **{
            name: last[name]
            for name in ("isSidechain", "agentId", "cwd", "sessionId", "version")
            if name in last
        },
        type="user",
        parentUuid=last["uuid"],
        uuid=f"{tool_use_id}-result",
        timestamp=_later(last["timestamp"]),
        message={
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": tool_use_id, "content": said}
            ],
        },
    )


BACKGROUND = {
    "id": "toolu_simmer",
    "name": "Bash",
    "input": {"command": "sleep 600", "run_in_background": True},
}


"""A command run in the background: under the stub it holds its Call open
until a notification names it or three counted Calls have begun after it."""


class TestTheLabellersBoundary:
    """Labelling what was appended (F152.15, F152.16): a file that grew is
    labelled from the labeller's boundary on, with the checkpoint it handed
    back, and its publication is read from the earlier of that boundary and
    the facts'."""

    def test_a_file_that_grew_is_labelled_from_its_boundary_on(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        walker.walk()
        held = _facts(committed_app, SCALER)
        path = _file(home, SCALER)
        requests = _requests(monkeypatch)
        sent = _sent(walker, monkeypatch)
        _added(path, _responded(path, "msg_simmer"))

        walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 1, 1)
        ((transcript,),) = (
            [
                each
                for conversation in request["conversations"]
                for each in conversation["transcripts"]
            ]
            for request in requests
        )
        carry = walker._carries.get(path)
        assert carry is not None and carry.checkpoint is not None
        assert transcript["mode"] == "appended"
        assert set(transcript) >= {"from", "checkpoint", "calls"}
        assert [call["id"] for call in transcript["calls"]] == [
            held["calls"][-1]["message_id"],
            "msg_simmer",
        ]
        assert [call["position"] for call in transcript["calls"]] == [
            len(held["calls"]),
            len(held["calls"]) + 1,
        ]
        (publication,) = sent
        assert publication.appended is not None and publication.labelling is not None
        assert [call.id for call in publication.labelling.labels.calls] == [
            call.message_id for call in publication.calls
        ]
        assert carry.checkpoint.call == "msg_simmer"
        assert (carry.checkpoint.version, carry.checkpoint.stamp) == _labelled_under(
            committed_app
        )[SCALER]

    def test_a_command_in_the_background_holds_its_boundary_and_the_calls_after_it_are_labelled_again(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Its Call is the labeller's boundary while the file's last Call is
        a later one: the next appended publication is read and labelled from
        it, and what Pilot holds is what labelling the file whole gives
        (slice 050's I5)."""
        walker.walk()
        path = _file(home, SCALER)
        before = _calls_of(committed_app, SCALER)
        _added(
            path,
            _responded(path, "msg_simmer", BACKGROUND),
        )
        _added(path, _returned_to(path, BACKGROUND["id"], "Running in the background."))
        _added(path, _responded(path, "msg_stir"))
        assert walker.walk().appended == 1
        carry = walker._carries.get(path)
        assert carry is not None and carry.checkpoint is not None
        assert carry.checkpoint.call == "msg_simmer"
        assert carry.stands.calls == before
        sent = _sent(walker, monkeypatch)
        _added(path, _responded(path, "msg_taste"))

        walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 1, 1)
        (publication,) = sent
        assert publication.appended is not None and publication.labelling is not None
        assert publication.appended.boundary.call == before + 1
        assert [call.message_id for call in publication.calls] == [
            "msg_simmer",
            "msg_stir",
            "msg_taste",
        ]
        assert [call.id for call in publication.labelling.labels.calls] == [
            "msg_simmer",
            "msg_stir",
            "msg_taste",
        ]
        _added(path, _responded(path, "msg_plate"))
        assert walker.walk().appended == 1
        carry = walker._carries.get(path)
        assert carry is not None and carry.checkpoint is not None
        assert carry.checkpoint.call == "msg_plate"
        grown = _facts(committed_app, SCALER)
        _configure(committed_app, settling=0.0)
        with caplog.at_level(logging.WARNING, PUBLICATIONS):
            walked = walker.walk()
        assert (walked.published, walked.appended) == (1, 0)
        assert _replays(caplog) == []
        assert _facts(committed_app, SCALER) == grown

    def test_one_the_labeller_answers_whole_for_is_labelled_whole_in_the_same_walk(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Its checkpoint no longer reads."""
        walker.walk()
        path = _file(home, SCALER)
        carry = walker._carries.get(path)
        assert carry is not None and carry.checkpoint is not None
        walker._carries.keep(
            path, replace(carry, checkpoint=replace(carry.checkpoint, text="not one"))
        )
        requests = _requests(monkeypatch)
        sent = _sent(walker, monkeypatch)
        _added(path, _responded(path, "msg_simmer"))

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 0, 1)
        assert _modes(requests) == [["appended"], ["whole"]]
        assert _whole_instead(caplog) == ["the labeller answered whole: checkpoint"]
        (publication,) = sent
        assert publication.appended is None and publication.labelling is not None
        held = _held(committed_app)[SCALER]
        assert held["replayed_size"] == held["stands"][0] == _stands(path)[0]
        _added(path, _responded(path, "msg_stir"))
        assert walker.walk().appended == 1

    def test_one_whose_appended_labelling_pilot_refuses_is_labelled_whole_in_the_same_walk(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Pilot holds the Call before the boundary in another Segment than
        the labelling continues (P4)."""
        walker.walk()
        path = _file(home, RIDES)
        with _record(committed_app) as record:
            thread = _thread(record, RIDES)
            positions = list(
                record.scalars(
                    select(Call.segment_position)
                    .where(Call.transcript_id == thread.id)
                    .order_by(Call.position)
                )
            )
            assert positions[-2] is not None and positions[-2] > 2
            record.execute(
                update(Call)
                .where(
                    Call.transcript_id == thread.id,
                    Call.position == len(positions) - 1,
                )
                .values(segment_position=1)
            )
            record.commit()
        requests = _requests(monkeypatch)
        _grown(path)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 0, 1)
        assert _modes(requests) == [["appended"], ["whole"]]
        (reason,) = _whole_instead(caplog)
        assert reason.startswith(
            f"Pilot refused it appended: Cannot append to transcript {RIDES}"
        )
        assert "Pilot holds the call before its boundary in segment 1" in reason
        with _record(committed_app) as record:
            thread = _thread(record, RIDES)
            assert (
                list(
                    record.scalars(
                        select(Call.segment_position)
                        .where(Call.transcript_id == thread.id)
                        .order_by(Call.position)
                    )
                )
                == positions
            )

    def test_a_labeller_that_stops_answering_leaves_what_was_appended_unlabelled_until_it_answers(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Its facts are published appended, the labels Pilot holds before
        them stand; labelled again, it is labelled whole."""
        walker.walk()
        path = _file(home, SCALER)
        labels = _labels(committed_app)[SCALER]
        _stub(walker, monkeypatch, "--speaks", "2")
        _added(path, _responded(path, "msg_simmer"))

        walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 1, 0)
        assert _labelled_under(committed_app)[SCALER][1] is None
        held = _labels(committed_app)[SCALER]
        assert held[1:] == (labels[1], [*labels[2], None])
        _stub(walker, monkeypatch)
        requests = _requests(monkeypatch)
        _added(path, _responded(path, "msg_stir"))
        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()
        assert (walked.published, walked.appended, walked.labelled) == (1, 0, 1)
        assert _modes(requests) == [["whole"]]
        assert _whole_instead(caplog) == [NO_CHECKPOINT]
        assert _labelled_under(committed_app)[SCALER][1] is not None

    @pytest.mark.parametrize(
        ("version", "modes"),
        [
            ("1.3.0", [["appended"]]),
            ("1.0.1", [["appended"]]),
            ("2.0.0", [["whole"], ["whole", "whole"]]),
        ],
        ids=["a minor", "a patch", "a major"],
    )
    def test_under_another_minor_or_patch_it_goes_on_and_under_another_major_it_is_whole(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        version: str,
        modes: list[list[str]],
    ) -> None:
        """Any version of the checkpoint's major reads it (R15); under
        another major the file that grew is labelled whole, and the other
        two after it, as the relabel has them."""
        walker.walk()
        _stub(walker, monkeypatch, "--version", version)
        requests = _requests(monkeypatch)
        _added(_file(home, SCALER), _responded(_file(home, SCALER), "msg_simmer"))

        walked = walker.walk()

        assert _modes(requests) == modes
        assert walked.appended == (modes == [["appended"]])
        assert _labelled_under(committed_app)[SCALER][0] == version

    def test_a_stamp_that_differs_has_a_file_that_grew_labelled_whole(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        walker.walk()
        records = json.loads(_records(home).read_text())
        records["units"][0]["measures"][0]["amount"] = 3
        _records(home).write_text(json.dumps(records))
        requests = _requests(monkeypatch)
        _grown(_file(home, RECIPES))

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended, walked.labelled) == (1, 0, 1)
        assert _modes(requests) == [["whole"]]
        assert _whole_instead(caplog) == [
            "the labeller would label it under another stamp or major now, which"
            " relabels it whole"
        ]
