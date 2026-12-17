"""The workflow's labeller as the collector runs it (F152.6, F152.7): the
command its settings name, the stamps of every transcript on a home in one
call, the vocabularies as Pilot takes them and a batch's labels as a
publication carries them, proved against the stub labeller (F122.5) on a
home the scenario's builder wrote, and every way a call gives no answer the
collector takes."""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pilot_collection.files import FileClassesSchema, FileClassSchema, HeldFileSchema
from pilot_collection.inventory import InventorySchema
from pilot_collection.publication import PublicationSchema, PublishedGroupSchema
from pilot_collection.vocabularies import VocabulariesSchema
from pilot_scenario import SCENARIO, Builder, labeller, labeller_records

from pilot_collector import labeller as running
from pilot_collector.carry import Checkpoint
from pilot_collector.home import Listed, transcripts
from pilot_collector.labeller import (
    Labelled,
    Labeller,
    Unanswered,
    labelled,
    with_labels,
)
from pilot_collector.reader import Read, read
from tests import support
from tests.support import (
    AGENT,
    SESSION,
    assistant,
    filed,
    recorded,
    requesting,
    result,
    settings,
    synthetic,
    typed,
)

UNTIL = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)
RECIPES = "8766dbc8-267a-5322-9a1d-cc49ad56eedd"
"""The scenario's conversation with a sub-agent."""
COUNTING = "6d6212072d4d5b429"
"""Its sub-agent."""
RIDES = "037915e7-de88-5550-9746-3e7a4472413a"
"""The scenario's other conversation, the first by its id."""
STAMP = "1:Qm9hdHMgb24gdGhlIGxha2U"
"""A stamp Pilot holds."""
COPY = "/home/ubuntu/.claude/plugins/cache/aiworkflow/dev/0.10.200"
"""The installed copy's folder as the fleet's sessions see it."""


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A fleet's home that holds the scenario's transcripts and the stub
    labeller's run records."""
    Builder(SCENARIO, UNTIL).write(tmp_path)
    return tmp_path


def _stub(home: Path, *options: str, **given: Any) -> Labeller:
    """The collector's labeller on `home`: the stub, run with `options`."""
    return Labeller(
        settings(
            COLLECTOR_HOME=home, COLLECTOR_LABELLER=labeller.command(*options), **given
        )
    )


def _answering(home: Path, said: str, exits: int = 0, **given: Any) -> Labeller:
    """The collector's labeller on `home`: a command that reads its request,
    writes `said` and a line to its stderr, and exits `exits`."""
    script = (
        "import sys; sys.stdin.read()"
        f"; sys.stdout.write({said!r}); sys.stderr.write('The pot boiled over.\\n')"
        f"; sys.exit({exits})"
    )
    return Labeller(
        settings(
            COLLECTOR_HOME=home,
            COLLECTOR_LABELLER=[sys.executable, "-c", script],
            **given,
        )
    )


def _inventory(*held: dict[str, Any], **ran: list[Any]) -> InventorySchema:
    """Pilot's inventory holding `held`, and of each conversation of `ran`,
    by its session id, the Sessions of Pilot's on it."""
    return InventorySchema.model_validate(
        {
            "walk_interval_seconds": 30.0,
            "settling_seconds": 600.0,
            "transcripts": list(held),
            "conversations": [
                {"session_id": session_id, "sessions": sessions, "documents": []}
                for session_id, sessions in ran.items()
            ],
        }
    )


def _held(session_id: str, agent_id: str | None = None, **facts: Any) -> dict[str, Any]:
    """A transcript as Pilot's inventory holds one, labelled, but for
    `facts`."""
    held: dict[str, Any] = {
        "session_id": session_id,
        "agent_id": agent_id,
        "file_size": 61_000,
        "file_modified_at": UNTIL.isoformat(),
        "replayed_size": 61_000,
        "collector": "1.0.0",
        "labeller": labeller_records.VERSION,
        "stamp": STAMP,
    }
    return held | facts


def _session(brief: str = "Halve the stew.") -> dict[str, Any]:
    """A Session of Pilot's, as the inventory hands one."""
    return {
        "id": "0b6f3c2a-8d41-4e7a-9c15-2f8e6d4a7b30",
        "kind": "work",
        "created_at": (UNTIL - timedelta(hours=1)).isoformat(),
        "brief": brief,
        "repo": "RecipeBox",
        "clarification": False,
        "holds": [],
        "turns": [
            {
                "started_at": (UNTIL - timedelta(minutes=59)).isoformat(),
                "cause": "brief",
            }
        ],
    }


def _calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """Each call of the labeller from here on: its verb and its request."""
    calls: list[tuple[str, dict[str, Any]]] = []
    run = subprocess.run

    def recorded(command: list[str], **given: Any) -> Any:
        calls.append((command[-1], json.loads(given["input"])))
        return run(command, **given)

    monkeypatch.setattr(running.subprocess, "run", recorded)
    return calls


def _installed(home: Path, *copies: str, plugin: str = "dev@aiworkflow") -> None:
    """The home's `installed_plugins.json`, naming those copies of
    `plugin` as the fleet's sessions see them."""
    file = home / "plugins" / "installed_plugins.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    plugin: [
                        {"scope": "user", "installPath": copy, "version": "0.10.200"}
                        for copy in copies
                    ]
                },
            }
        )
    )


def _copied_in(home: Path, copy: str = COPY) -> Path:
    """The stub put where the home installs the `dev` plugin's copy, as its
    `tools/labeller.py`: the copy's folder as the collector sees it."""
    folder = home / "plugins" / Path(copy).relative_to("/home/ubuntu/.claude/plugins")
    (folder / "tools").mkdir(parents=True)
    shutil.copyfile(labeller.__file__, folder / "tools" / "labeller.py")
    return folder


def _record(home: Path, agent_type: object) -> Path:
    """Rewrite the sub-agent's record to name `agent_type`."""
    path = next((home / "projects").rglob(f"agent-{COUNTING}.meta.json"))
    path.write_text(json.dumps({"agentType": agent_type, "toolUseId": "toolu_0002"}))
    return path


def _handed_types(calls: list[tuple[str, dict[str, Any]]]) -> list[object]:
    """The sub-agent's `agent_type` as each call handed it."""
    return [
        transcript.get("agent_type", "none handed")
        for _, request in calls
        for conversation in request["conversations"]
        for transcript in conversation["transcripts"]
        if transcript["agent_id"] == COUNTING
    ]


class TestTheStamps:
    def test_every_transcript_on_the_home_is_stamped_in_one_call(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _calls(monkeypatch)

        stamps = _stub(home).stamps(transcripts(home / "projects"), _inventory())

        assert [verb for verb, _ in calls] == ["stamps"]
        assert stamps.version == labeller_records.VERSION
        assert set(stamps.stamps) == {
            (RECIPES, None),
            (RECIPES, COUNTING),
            (RIDES, None),
        }
        assert None not in stamps.stamps.values()
        assert stamps.seconds > 0

    def test_each_is_handed_in_its_conversation_with_what_pilot_holds(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A conversation Pilot ran is handed its Sessions as the inventory
        gives them, one it did not none; a transcript Pilot holds no stamp
        for, or holds not at all, is handed none."""
        calls = _calls(monkeypatch)
        inventory = _inventory(
            _held(RIDES), _held(RECIPES, COUNTING, stamp=None), **{RIDES: [_session()]}
        )

        _stub(home).stamps(transcripts(home / "projects"), inventory)

        ((_, request),) = calls
        assert set(request) == {"contract", "home", "pilot", "index", "conversations"}
        assert request["contract"] == 1
        assert request["home"] == {
            "projects": str(home / "projects"),
            "plugins": str(home / "plugins"),
        }
        assert request["pilot"] == {"conversations": [RIDES]}
        assert request["index"] is None
        assert request["conversations"] == [
            {
                "session_id": RIDES,
                "sessions": inventory.conversations[0].model_dump(mode="json")[
                    "sessions"
                ],
                "documents": [],
                "transcripts": [{"agent_id": None, "held": STAMP}],
            },
            {
                "session_id": RECIPES,
                "sessions": [],
                "documents": [],
                "transcripts": [
                    {"agent_id": None, "held": None},
                    {"agent_id": COUNTING, "agent_type": "Explore", "held": None},
                ],
            },
        ]

    def test_a_conversation_handed_the_same_keeps_its_stamp(self, home: Path) -> None:
        """The stamp covers what is handed with a conversation, so it is
        handed in one form at every walk."""
        stub, listed = _stub(home), transcripts(home / "projects")
        ran = _inventory(**{RIDES: [_session()]})

        first, again = stub.stamps(listed, ran), stub.stamps(listed, ran)
        other = stub.stamps(listed, _inventory(**{RIDES: [_session("Bake.")]}))

        assert first.stamps == again.stamps
        assert other.stamps[(RIDES, None)] != first.stamps[(RIDES, None)]
        assert other.stamps[(RECIPES, None)] == first.stamps[(RECIPES, None)]

    def test_the_index_it_handed_back_is_handed_at_its_next_call(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub, listed = _stub(home), transcripts(home / "projects")
        calls = _calls(monkeypatch)

        stub.stamps(listed, _inventory())
        stub.stamps(listed, _inventory())
        stub.vocabularies()

        _, first = calls[0]
        index = first["index"]
        assert index is None
        handed = [request["index"] for _, request in calls[1:]]
        assert handed[0] is not None and handed == [handed[0]] * 2

    def test_a_sub_agents_type_follows_its_record(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub, listed = _stub(home), transcripts(home / "projects")
        calls = _calls(monkeypatch)

        stub.stamps(listed, _inventory())
        record = _record(home, "Plan")
        stub.stamps(listed, _inventory())
        _record(home, 7)
        stub.stamps(listed, _inventory())
        record.unlink()
        stub.stamps(listed, _inventory())

        assert _handed_types(calls) == ["Explore", "Plan", None, None]

    def test_a_sub_agents_record_unchanged_is_not_read_again(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub, listed = _stub(home), transcripts(home / "projects")
        stub.stamps(listed, _inventory())
        read = Path.read_bytes
        records: list[Path] = []

        def reading(path: Path) -> bytes:
            records.append(path)
            return read(path)

        monkeypatch.setattr(Path, "read_bytes", reading)
        stub.stamps(listed, _inventory())

        assert not [path for path in records if path.name.endswith(".meta.json")]


class TestTheVocabularies:
    def test_pilot_takes_its_version_nestings_and_the_lists_it_keeps(
        self, home: Path
    ) -> None:
        """The stub's groups and its batchable conditions are no part of the
        call: the builder's declaration leaves them out."""
        declared = _stub(home).vocabularies().vocabularies

        builder = Builder(SCENARIO, UNTIL)
        assert declared == VocabulariesSchema.model_validate(builder.vocabularies())
        assert declared.version == labeller_records.VERSION

    def test_its_groups_are_kept_as_a_publication_names_one(self, home: Path) -> None:
        groups = _stub(home).vocabularies().groups

        built = Builder(SCENARIO, UNTIL).publications()
        named = [each["group"] for each in built if "group" in each]
        assert named
        assert groups == {
            group["key"]: PublishedGroupSchema.model_validate(group) for group in named
        }

    def test_a_group_it_gives_no_summary_of_has_an_empty_one(self, home: Path) -> None:
        """A group of its own the installed labeller declares with a null
        summary; Pilot's adopted project then holds its name alone."""
        answer = labeller_records.vocabularies(Builder(SCENARIO, UNTIL).records())
        (group,) = answer["groups"]
        group["summary"] = None

        groups = _answering(home, json.dumps(answer)).vocabularies().groups

        assert groups[group["key"]].summary == ""

    def test_one_that_lacks_a_list_pilot_keeps_is_none(self, home: Path) -> None:
        answer = labeller_records.vocabularies(Builder(SCENARIO, UNTIL).records())
        del answer["lists"]["rule"]

        with pytest.raises(
            Unanswered, match="not the shape Pilot takes: (?s:.*)lists.rule"
        ):
            _answering(home, json.dumps(answer)).vocabularies()


def _read(home: Path) -> list[tuple[Listed, Read]]:
    """Every transcript on the home, each as a walk lists it and as a whole
    reading takes it."""
    listed = transcripts(home / "projects")
    taken = settings(COLLECTOR_HOME=home)
    return [(each, read(each.transcript, taken)) for each in listed]


def _ids(each: Listed) -> tuple[str, str | None]:
    return each.transcript.session_id, each.transcript.agent_id


def _built() -> dict[tuple[str, str | None], PublicationSchema]:
    """The builder's publications of the scenario, its stub's labels and
    group in each, by a transcript's ids."""
    return {
        (built["session_id"], built.get("agent_id")): PublicationSchema.model_validate(
            built
        )
        for built in Builder(SCENARIO, UNTIL).publications()
    }


class TestTheLabels:
    def test_a_batch_is_labelled_in_one_call_as_the_builder_labels_it(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The collector's publications of the scenario's files carry what
        the builder's do, labels and group, the batchable conditions and the
        transcript's own row left out."""
        stub, batch = _stub(home), _read(home)
        declared = stub.vocabularies()
        calls = _calls(monkeypatch)

        labels = stub.label(batch, _inventory())

        assert [verb for verb, _ in calls] == ["label"]
        assert (labels.version, labels.cut) == (labeller_records.VERSION, None)
        built = _built()
        for listed, taken in batch:
            ids = _ids(listed)
            published = with_labels(
                taken.publication, labels.lines[ids], labels.version, declared.groups
            )
            assert published.labelling == built[ids].labelling
            assert published.group == built[ids].group
            assert (
                published.model_copy(update={"labelling": None, "group": None})
                == taken.publication
            )
        assert any(each.group is not None for each in built.values())

    def test_each_is_handed_as_the_stamps_hand_it_with_its_file_and_calls(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A main thread with its Launches, each Call in the Launch its
        Prompt is of; a sub-agent with none; both with the path under the
        home's `projects`, labelled whole."""
        stub, batch = _stub(home), _read(home)
        inventory = _inventory(_held(RIDES), **{RIDES: [_session()]})
        stub.stamps([listed for listed, _ in batch], inventory)
        calls = _calls(monkeypatch)

        stub.label(batch, inventory)

        ((verb, request),) = calls
        assert verb == "label"
        assert set(request) == {"contract", "home", "pilot", "index", "conversations"}
        assert request["pilot"] == {"conversations": [RIDES]}
        assert request["index"] is not None
        handed = {
            (conversation["session_id"], transcript["agent_id"]): transcript
            for conversation in request["conversations"]
            for transcript in conversation["transcripts"]
        }
        assert set(handed) == {(RECIPES, None), (RECIPES, COUNTING), (RIDES, None)}
        assert handed[RIDES, None]["held"] == STAMP
        assert handed[RECIPES, COUNTING]["agent_type"] == "Explore"
        for listed, taken in batch:
            transcript = handed[_ids(listed)]
            assert transcript["mode"] == "whole"
            assert transcript["path"] == str(
                listed.transcript.path.relative_to(home / "projects")
            )
            assert [call["id"] for call in transcript["calls"]] == list(taken.calls)
            assert [call["position"] for call in transcript["calls"]] == list(
                range(1, len(taken.calls) + 1)
            )
            if listed.transcript.agent_id is not None:
                assert "launches" not in transcript
                assert all("launch" not in call for call in transcript["calls"])
                continue
            launches = taken.publication.launches
            assert transcript["launches"] == [
                {"n": n, "started_at": launch.started_at.isoformat()}
                for n, launch in enumerate(launches, start=1)
            ]
            ends = [
                sum(len(launch.prompts) for launch in launches[:n])
                for n in range(1, len(launches) + 1)
            ]
            within = {call["id"]: call["launch"] for call in transcript["calls"]}
            assert {
                call.message_id: within[call.message_id]
                for call in taken.publication.calls
                if call.prompt is not None
            } == {
                call.message_id: next(
                    n for n, end in enumerate(ends, start=1) if call.prompt <= end
                )
                for call in taken.publication.calls
                if call.prompt is not None
            }
            assert len(set(within.values())) == len(launches) > 0
        rides = next(
            conversation
            for conversation in request["conversations"]
            if conversation["session_id"] == RIDES
        )
        assert (
            rides["sessions"]
            == inventory.conversations[0].model_dump(mode="json")["sessions"]
        )

    def test_its_stamp_is_the_one_the_stamps_give(self, home: Path) -> None:
        stub, batch = _stub(home), _read(home)
        inventory = _inventory(**{RIDES: [_session()]})

        stamps = stub.stamps([listed for listed, _ in batch], inventory)
        labels = stub.label(batch, inventory)

        assert {ids: line["stamp"] for ids, line in labels.lines.items()} == (
            stamps.stamps
        )

    def test_the_index_it_hands_back_is_handed_at_its_next_call(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub, batch = _stub(home), _read(home)
        calls = _calls(monkeypatch)

        stub.label(batch, _inventory())
        stub.stamps([listed for listed, _ in batch], _inventory())

        assert [request["index"] for _, request in calls][0] is None
        assert calls[1][1]["index"] is not None

    def test_a_call_the_file_gained_since_its_reading_fails_that_transcript_alone(
        self, home: Path
    ) -> None:
        batch = _read(home)
        listed, _ = next(each for each in batch if _ids(each[0]) == (RIDES, None))
        with listed.transcript.path.open("ab") as file:
            file.write(support.content([assistant(10**6, "msg_later", output=1)]))

        labels = _stub(home).label(batch, _inventory())

        line = labels.lines[RIDES, None]
        assert line["answer"] == "error"
        assert line["error"]["code"] == "calls_mismatch"
        assert {line["answer"] for ids, line in labels.lines.items()} == {
            "labels",
            "error",
        }
        assert labels.cut is None

    def test_a_batch_cut_at_its_time_keeps_the_lines_before_the_cut(
        self, home: Path
    ) -> None:
        """The stub pauses before each transcript's line."""
        slow = _stub(home, "--pause", "0.6", COLLECTOR_LABELLER_SECONDS=1.0)

        labels = slow.label(_read(home), _inventory())

        assert len(labels.lines) == 1
        assert labels.cut == "its `label` gave no answer within 1 s"

    @pytest.mark.parametrize(
        ("exits", "cut"),
        [
            (1, "its `label` call exited 1: The pot boiled over."),
            (0, "its `label` answer ends before its `done` line"),
        ],
        ids=["a crash", "no done line"],
    )
    def test_a_batch_cut_short_keeps_the_lines_before_the_cut(
        self, home: Path, exits: int, cut: str
    ) -> None:
        said = "".join(
            json.dumps(line) + "\n"
            for line in [
                {"contract": 1, "version": "1.4.2"},
                {"session_id": RIDES, "agent_id": None, "answer": "whole", "why": "x"},
            ]
        )

        labels = _answering(home, said + '{"session', exits).label(
            _read(home), _inventory()
        )

        assert labels.version == "1.4.2"
        assert list(labels.lines) == [(RIDES, None)]
        assert labels.cut == cut

    @pytest.mark.parametrize(
        ("labelling", "fault"),
        [
            (_stub, "it refused the `label` call: contract: contract 1"),
            (
                lambda home: _answering(home, "", exits=1),
                "its `label` call exited 1: The pot boiled over.",
            ),
            (
                lambda home: _answering(home, '{"contract": 2, "version": "2.0.0"}\n'),
                "its `label` answer is of contract 2, and the collector speaks 1",
            ),
            (
                lambda home: _answering(home, "Simmering.\n"),
                "its `label` answer is not the call's: ",
            ),
        ],
        ids=["a refusal", "a crash before any line", "another contract", "no JSON"],
    )
    def test_one_with_no_first_line_is_none(
        self, home: Path, labelling: Any, fault: str
    ) -> None:
        given = (
            labelling(home, "--speaks", "2") if labelling is _stub else labelling(home)
        )

        with pytest.raises(Unanswered, match=re.escape(fault)):
            given.label(_read(home), _inventory())


def _handed(request: dict[str, Any]) -> dict[tuple[str, str | None], dict[str, Any]]:
    """Each transcript a request hands, by its ids."""
    return {
        (conversation["session_id"], transcript["agent_id"]): transcript
        for conversation in request["conversations"]
        for transcript in conversation["transcripts"]
    }


def _custom_title(listed: Listed) -> None:
    """Append a line Claude Code writes beside a conversation's chain."""
    with listed.transcript.path.open("ab") as file:
        file.write(b'{"type": "custom-title", "customTitle": "Menus"}\n')


class TestAppendedLabels:
    """A file that grew, labelled from the boundary of the checkpoint the
    labeller handed back with its last labels (F152.15)."""

    def _labelled(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> tuple[Labeller, dict[tuple[str, str | None], tuple[Listed, Read, Labelled]]]:
        """The stub, and every transcript of the home read and labelled
        whole by it, with the request that labelled them."""
        stub, batch = _stub(home), _read(home)
        groups = stub.vocabularies().groups
        labels = stub.label(batch, _inventory())
        return stub, {
            _ids(listed): (
                listed,
                taken,
                labelled(taken, labels.lines[_ids(listed)], labels.version, groups),
            )
            for listed, taken in batch
        }

    def test_a_reading_from_its_carry_is_handed_from_the_checkpoints_boundary(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With the checkpoint and its boundary as the labeller handed them
        back, a main thread's Launches from the one open at the boundary,
        and the Calls from the boundary's, each at its place among the
        file's and in its Launch, as the whole request hands them."""
        calls = _calls(monkeypatch)
        stub, held = self._labelled(home, monkeypatch)
        whole = _handed(next(asked for verb, asked in calls if verb == "label"))
        grown = []
        for listed, taken, given in held.values():
            assert given.checkpoint is not None
            _custom_title(listed)
            carry = taken.carried(given.checkpoint)
            grown.append((listed, read(listed.transcript, settings(), carry)))

        stub.label(grown, _inventory())

        handed = _handed(calls[-1][1])
        for listed, taken in grown:
            ids = _ids(listed)
            transcript = handed[ids]
            checkpoint = taken.checkpoint
            assert checkpoint is not None
            assert checkpoint == held[ids][2].checkpoint
            assert transcript["mode"] == "appended"
            assert transcript["from"] == {
                "call": checkpoint.call,
                "byte": checkpoint.byte,
            }
            assert transcript["checkpoint"] == checkpoint.text
            at = [call["id"] for call in whole[ids]["calls"]].index(checkpoint.call)
            assert transcript["calls"] == whole[ids]["calls"][at:]
            assert checkpoint.position == at + 1
            if listed.transcript.agent_id is None:
                appended = taken.publication.appended
                assert appended is not None
                assert (
                    transcript["launches"]
                    == (whole[ids]["launches"][appended.boundary.launch - 1 :])
                )
            else:
                assert "launches" not in transcript

    def test_its_labels_are_the_whole_ones_from_the_boundary_on(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """And the checkpoint it hands back is the whole labelling's."""
        stub, held = self._labelled(home, monkeypatch)
        groups = stub.vocabularies().groups
        grown = []
        for listed, taken, given in held.values():
            _custom_title(listed)
            grown.append(
                (
                    listed,
                    read(
                        listed.transcript, settings(), taken.carried(given.checkpoint)
                    ),
                )
            )

        labels = stub.label(grown, _inventory())

        for listed, taken in grown:
            ids = _ids(listed)
            given = labelled(taken, labels.lines[ids], labels.version, groups)
            whole = held[ids][2].publication.labelling
            appended = given.publication.labelling
            assert whole is not None and appended is not None
            assert appended.stamp == whole.stamp
            ids_from = [call.message_id for call in taken.publication.calls]
            assert [call.id for call in appended.labels.calls] == ids_from
            assert appended.labels.calls == [
                call for call in whole.labels.calls if call.id in ids_from
            ]
            first = appended.labels.segments[0].position
            assert appended.labels.segments == [
                segment
                for segment in whole.labels.segments
                if segment.position >= first
            ]
            assert given.checkpoint == held[ids][2].checkpoint


def _line(**labels: list[dict[str, Any]]) -> dict[str, Any]:
    """A `label` answer's line of the main thread `SESSION`, giving
    `labels`."""
    given: dict[str, Any] = {
        "transcript": [{"adopted_group": None}],
        "launches": [],
        "calls": [],
        "segments": [],
        "tool_calls": [],
        "events": [],
        "context_parts": [],
        "test_runs": [],
        "ci_waits": [],
        "documents": [],
    }
    return {
        "session_id": SESSION,
        "agent_id": None,
        "answer": "labels",
        "stamp": STAMP,
        "boundary": None,
        "checkpoint": None,
        "labels": given | labels,
        "units": [],
        "test_suites": [],
        "ci_builds": [],
    }


def _call(message_id: str, segment: int | None, **labels: Any) -> dict[str, Any]:
    return {
        "id": message_id,
        "segment": segment,
        "call_class": "stir",
        "avoidable_kind": None,
        "batchable_condition": None,
        "wait_cause": None,
    } | labels


GROUP = PublishedGroupSchema(key="Loom/001", name="The first looms", summary="")


class TestWithLabels:
    def test_the_labels_of_the_calls_the_file_holds_are_published(
        self, tmp_path: Path
    ) -> None:
        """A line Claude Code wrote itself is a Call of the labeller's that
        the publication holds none of: it takes a Segment, and nothing of it
        is published."""
        taken = read(
            filed(
                tmp_path,
                [typed(0), assistant(4, "msg_01"), synthetic(6, "Overloaded.")],
            ),
            settings(),
        )
        line = _line(
            calls=[_call("msg_01", 1), _call("msg_synthetic", 1, call_class=None)],
            segments=[{"position": 1, "kind": "cook"}],
            transcript=[{"adopted_group": GROUP.key}],
        )

        published = with_labels(taken.publication, line, "1.4.2", {GROUP.key: GROUP})

        assert taken.calls == ("msg_01", "msg_synthetic")
        assert published.labelling is not None
        assert published.labelling.version == "1.4.2"
        assert published.labelling.stamp == STAMP
        assert [call.model_dump() for call in published.labelling.labels.calls] == [
            {
                "id": "msg_01",
                "segment": 1,
                "call_class": "stir",
                "avoidable_kind": None,
                "wait_cause": None,
            }
        ]
        assert published.group == GROUP

    def test_a_forks_copies_of_its_parents_calls_are_left_out_and_its_segments_renumbered(
        self, tmp_path: Path
    ) -> None:
        """The copied Calls fill the first Segment alone, with a Tool Call,
        a run, a wait on a build and an Event of their own; the fork's
        Segments then start at 1."""
        line = _line(
            transcript=[],
            calls=[_call("msg_copied", 1), _call("msg_01", 2), _call("msg_02", 3)],
            segments=[
                {"position": 1, "kind": "prep"},
                {"position": 2, "kind": "cook"},
                {"position": 3, "kind": "simmer"},
            ],
            tool_calls=[
                {
                    "tool_use_id": "toolu_copied",
                    "command_class": "taste",
                    "effect_kind": None,
                    "effect_subject": None,
                    "rules": [],
                },
                {
                    "tool_use_id": "toolu_01",
                    "command_class": "taste",
                    "effect_kind": None,
                    "effect_subject": None,
                    "rules": [],
                },
            ],
            events=[
                {"call": "msg_copied", "kind": "boiled", "at": support.stamp(1)},
                {"call": "msg_02", "kind": "boiled", "at": support.stamp(9)},
            ],
            context_parts=[
                {"call": "msg_copied", "kind": "recipe_card", "characters": 4}
            ],
            test_runs=[
                {
                    "tool_use_id": "toolu_copied",
                    "suite": "pan",
                    "passed": True,
                    "tests": 1,
                },
                {"tool_use_id": "toolu_01", "suite": "pot", "passed": True, "tests": 2},
            ],
            ci_waits=[
                {"tool_use_id": "toolu_copied", "job": "Oven", "number": 7},
                {"tool_use_id": "toolu_01", "job": "Oven", "number": 8},
            ],
        )
        line["test_suites"] = [
            {"code": "pan", "name": "The pan"},
            {"code": "pot", "name": "The pot"},
        ]
        line["ci_builds"] = [{"job": "Oven", "number": 7}, {"job": "Oven", "number": 8}]
        recorded(tmp_path, AGENT, agentType="Explore")
        taken = read(
            filed(
                tmp_path,
                [
                    requesting(2, "toolu_01", message_id="msg_01"),
                    result(3, "toolu_01"),
                    assistant(9, "msg_02"),
                ],
                AGENT,
            ),
            settings(),
        )

        published = with_labels(taken.publication, line, "1.4.2", {})

        assert published.labelling is not None
        labels = published.labelling.labels
        assert [(call.id, call.segment) for call in labels.calls] == [
            ("msg_01", 1),
            ("msg_02", 2),
        ]
        assert [(each.position, each.kind) for each in labels.segments] == [
            (1, "cook"),
            (2, "simmer"),
        ]
        assert [each.tool_use_id for each in labels.tool_calls] == ["toolu_01"]
        assert [each.call for each in labels.events] == ["msg_02"]
        assert labels.context_parts == []
        assert [each.suite for each in labels.test_runs] == ["pot"]
        assert [(each.job, each.number) for each in labels.ci_waits] == [("Oven", 8)]
        assert [each.code for each in published.labelling.test_suites] == ["pot"]
        assert [each.number for each in published.labelling.ci_builds] == [8]
        assert published.group is None

    def _fork(self, tmp_path: Path) -> Read:
        """A fork's thread whose file holds two Calls of its own, and none
        of the copies the labeller labels before them."""
        recorded(tmp_path, AGENT, agentType="Explore")
        return read(
            filed(
                tmp_path,
                [
                    requesting(2, "toolu_01", message_id="msg_01"),
                    result(3, "toolu_01"),
                    assistant(9, "msg_02"),
                ],
                AGENT,
            ),
            settings(),
        )

    def test_the_checkpoint_it_hands_back_keeps_its_boundarys_places(
        self, tmp_path: Path
    ) -> None:
        """The boundary's Call's place among the Calls the labeller reads,
        and how far its Segment runs ahead of the one Pilot holds it at."""
        taken = self._fork(tmp_path)
        line = _line(
            transcript=[],
            calls=[_call("msg_copied", 1), _call("msg_01", 2), _call("msg_02", 3)],
            segments=[
                {"position": 1, "kind": "prep"},
                {"position": 2, "kind": "cook"},
                {"position": 3, "kind": "simmer"},
            ],
        ) | {"boundary": {"call": "msg_02", "byte": 812}, "checkpoint": "1:1.4.2:x"}

        given = labelled(taken, line, "1.4.2", {})

        assert given.checkpoint == Checkpoint(
            version="1.4.2",
            stamp=STAMP,
            call="msg_02",
            byte=812,
            text="1:1.4.2:x",
            position=2,
            shift=1,
        )
        assert given.publication == with_labels(taken.publication, line, "1.4.2", {})

    @pytest.mark.parametrize(
        "handed",
        [
            {"boundary": None, "checkpoint": None},
            {"boundary": {"call": "msg_02", "byte": 812}, "checkpoint": None},
            {"boundary": {"call": "msg_copied", "byte": 0}, "checkpoint": "1:1.4.2:x"},
        ],
        ids=["no boundary", "no checkpoint", "a call the publication holds none of"],
    )
    def test_one_it_cannot_go_on_from_is_kept_as_none(
        self, tmp_path: Path, handed: dict[str, Any]
    ) -> None:
        line = (
            _line(
                transcript=[],
                calls=[_call("msg_copied", 1), _call("msg_01", 2), _call("msg_02", 2)],
                segments=[
                    {"position": 1, "kind": "prep"},
                    {"position": 2, "kind": "cook"},
                ],
            )
            | handed
        )

        assert labelled(self._fork(tmp_path), line, "1.4.2", {}).checkpoint is None

    def test_a_line_with_a_boundary_and_no_calls_hands_back_none(
        self, tmp_path: Path
    ) -> None:
        """A labels line may leave its Calls out, as `with_labels` reads it:
        it then names no Segment of its boundary's Call, and hands back no
        checkpoint rather than failing the walk."""
        line = _line(transcript=[]) | {
            "boundary": {"call": "msg_01", "byte": 0},
            "checkpoint": "1:1.4.2:x",
        }
        del line["labels"]["calls"]

        assert labelled(self._fork(tmp_path), line, "1.4.2", {}).checkpoint is None

    def test_an_appended_answers_segments_are_placed_by_the_checkpoints_shift(
        self, tmp_path: Path
    ) -> None:
        """The labeller numbers them ahead of Pilot by the Segment a fork's
        copies fill."""
        taken = self._fork(tmp_path)
        line = _line(
            transcript=[],
            calls=[_call("msg_01", 3), _call("msg_02", 4)],
            segments=[
                {"position": 3, "kind": "cook"},
                {"position": 4, "kind": "simmer"},
            ],
        )

        published = with_labels(taken.publication, line, "1.4.2", {}, shift=1)

        assert published.labelling is not None
        labels = published.labelling.labels
        assert [(call.id, call.segment) for call in labels.calls] == [
            ("msg_01", 2),
            ("msg_02", 3),
        ]
        assert [(each.position, each.kind) for each in labels.segments] == [
            (2, "cook"),
            (3, "simmer"),
        ]

    def test_a_group_it_does_not_declare_gives_no_labels(self, tmp_path: Path) -> None:
        taken = read(filed(tmp_path, [typed(0), assistant(4)]), settings())
        line = _line(transcript=[{"adopted_group": "Loom/009"}])

        with pytest.raises(
            Unanswered,
            match="its labels name the group `Loom/009`, which it does not declare",
        ):
            with_labels(taken.publication, line, "1.4.2", {GROUP.key: GROUP})

    @pytest.mark.parametrize(
        ("line", "fault"),
        [
            (
                _line() | {"stamp": None},
                "its labels are not the shape of the call's: (?s:.*)stamp",
            ),
            (
                _line(calls=[_call("msg_01", 1, cooked=True)]),
                "its labels are not the shape Pilot takes: (?s:.*)cooked",
            ),
        ],
        ids=["no stamp", "a label Pilot keeps no place for"],
    )
    def test_labels_not_of_their_shape_are_none(
        self, tmp_path: Path, line: dict[str, Any], fault: str
    ) -> None:
        taken = read(filed(tmp_path, [typed(0), assistant(4)]), settings())

        with pytest.raises(Unanswered, match=fault):
            with_labels(taken.publication, line, "1.4.2", {})


def _files(*named: tuple[str, str]) -> list[HeldFileSchema]:
    return [
        HeldFileSchema(repository=repository, path=path) for repository, path in named
    ]


class TestTheClasses:
    """Every File the collector holds classed by the labeller, from its
    Repository's name and its path alone (F158.5; `labeller.md` § File
    classes)."""

    FILES = (
        ("RecipeBox", "menus/monday.md"),
        ("RecipeBox", "recipes/stew.md"),
        ("RecipeBox", "tests/test_stew.py"),
        ("BikeLog", "menus/route.md"),
        ("RecipeBox", "recipes/stew.py"),
    )

    def test_each_is_classed_in_one_call_in_their_order(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        records = (
            home / "plugins" / "data" / labeller_records.DATA / labeller_records.RECORDS
        )
        kept = json.loads(records.read_text())
        rules = {"RecipeBox": [{"class": "menu", "paths": ["menus/**"]}]}
        records.write_text(json.dumps(kept | {"file_rules": rules}))
        stub = _stub(home)
        calls = _calls(monkeypatch)

        classed = stub.classes(_files(*self.FILES))

        assert calls == [
            ("classes", calls[0][1] | {"files": [list(file) for file in self.FILES]})
        ]
        assert classed.version == labeller_records.VERSION
        assert (
            classed.file_rules
            == stub.stamps(transcripts(home / "projects"), _inventory()).file_rules
        )
        assert classed.classes == FileClassesSchema(
            classes=[
                FileClassSchema(repository=repository, path=path, file_class=code)
                for (repository, path), code in zip(
                    self.FILES,
                    ["menu", "note", "tasting", "note", "recipe"],
                    strict=True,
                )
            ]
        )

    def test_its_rules_digest_moves_with_a_projects_rules(self, home: Path) -> None:
        stub = _stub(home)
        before = stub.classes(_files(*self.FILES)).file_rules
        records = (
            home / "plugins" / "data" / labeller_records.DATA / labeller_records.RECORDS
        )
        kept = json.loads(records.read_text())
        rules = {"BikeLog": [{"class": "logbook", "paths": ["**"]}]}
        records.write_text(json.dumps(kept | {"file_rules": rules}))

        after = stub.classes(_files(*self.FILES))

        assert after.file_rules != before
        assert after.classes.classes[3].file_class == "logbook"

    @pytest.mark.parametrize(
        ("classes", "fault"),
        [
            (["note"], "its classes are 1, and it was handed 2 files"),
            (["note", ""], "its classes are not the shape Pilot takes: "),
        ],
    )
    def test_an_answer_not_one_class_for_each_file_is_none(
        self, home: Path, classes: list[str], fault: str
    ) -> None:
        said = json.dumps(
            {"contract": 1, "version": "1.0.0", "file_rules": "f", "classes": classes}
        )

        with pytest.raises(Unanswered, match=fault):
            _answering(home, said).classes(_files(*self.FILES[:2]))

    def test_one_of_another_contract_is_none(self, home: Path) -> None:
        said = json.dumps(
            {"contract": 2, "version": "2.0.0", "file_rules": "f", "classes": []}
        )

        with pytest.raises(Unanswered, match="of contract 2, and the collector"):
            _answering(home, said).classes([])


class TestTheCommand:
    def test_by_default_it_is_the_installed_copys_under_the_homes_plugins(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The copy's path on the fleet's home is taken from its `cache`
        folder on, under the `plugins` the collector sees."""
        folder = _copied_in(home)
        _installed(home, COPY, "/home/ubuntu/.claude/plugins/cache/aiworkflow/dev/0.9")
        commands: list[list[str]] = []
        run = running.subprocess.run

        def ran(command: list[str], **given: Any) -> Any:
            commands.append(command)
            return run(command, **given)

        monkeypatch.setattr(running.subprocess, "run", ran)

        stamps = Labeller(settings(COLLECTOR_HOME=home)).stamps(
            transcripts(home / "projects"), _inventory()
        )

        assert commands == [["python3", "-B", f"{folder}/tools/labeller.py", "stamps"]]
        assert stamps.version == labeller_records.VERSION

    def test_one_that_names_no_installed_copy_needs_none(self, home: Path) -> None:
        stamps = _stub(home).stamps(transcripts(home / "projects"), _inventory())

        assert not (home / "plugins" / "installed_plugins.json").exists()
        assert stamps.version == labeller_records.VERSION


class TestNoAnswer:
    """Every way a call of the labeller gives no answer the collector
    takes."""

    def _stamps(self, labelling: Labeller, home: Path) -> None:
        labelling.stamps(transcripts(home / "projects"), _inventory())

    def test_no_installed_plugins_is_no_copy_installed(self, home: Path) -> None:
        with pytest.raises(
            Unanswered,
            match="no copy is installed: the home has no plugins/installed_plugins.json",
        ):
            self._stamps(Labeller(settings(COLLECTOR_HOME=home)), home)

    def test_installed_plugins_that_name_no_dev_plugin_is_none_installed(
        self, home: Path
    ) -> None:
        _installed(home, COPY, plugin="looms@weavers")

        with pytest.raises(
            Unanswered,
            match="no copy is installed: the home's plugins/installed_plugins.json"
            " names no dev@aiworkflow",
        ):
            self._stamps(Labeller(settings(COLLECTOR_HOME=home)), home)

    def test_installed_plugins_that_do_not_read_are_none(self, home: Path) -> None:
        (home / "plugins" / "installed_plugins.json").write_text('{"plugins": [1]}')

        with pytest.raises(
            Unanswered,
            match="the home's plugins/installed_plugins.json cannot be read",
        ):
            self._stamps(Labeller(settings(COLLECTOR_HOME=home)), home)

    @pytest.mark.parametrize(
        "copy",
        [
            "/work/AIWorkflow/plugins/dev",
            "/home/ubuntu/.claude/plugins/cache/../dev/0.10.200",
        ],
    )
    def test_a_copy_outside_the_plugins_cache_is_none(
        self, home: Path, copy: str
    ) -> None:
        _installed(home, copy)

        with pytest.raises(
            Unanswered,
            match=re.escape(
                f"the installed copy's path {copy} is no copy in the home's"
                " plugins/cache"
            ),
        ):
            self._stamps(Labeller(settings(COLLECTOR_HOME=home)), home)

    def test_a_copy_with_no_labeller_fails_its_call(self, home: Path) -> None:
        _installed(home, COPY)
        (home / "plugins" / "cache" / "aiworkflow" / "dev" / "0.10.200").mkdir(
            parents=True
        )

        with pytest.raises(
            Unanswered, match="its `stamps` call exited 2: .*can't open file"
        ):
            self._stamps(Labeller(settings(COLLECTOR_HOME=home)), home)

    def test_a_labeller_of_another_contract_refuses_it(self, home: Path) -> None:
        with pytest.raises(
            Unanswered,
            match="it refused the `stamps` call: contract: contract 1 is not spoken here",
        ):
            self._stamps(_stub(home, "--speaks", "2"), home)

    def test_one_that_crashes_fails_it(self, home: Path) -> None:
        """Run records that do not parse crash the stub."""
        records = (
            home / "plugins" / "data" / labeller_records.DATA / labeller_records.RECORDS
        )
        records.write_text("{")

        with pytest.raises(
            Unanswered, match="its `stamps` call exited 1: json.decoder.JSONDecodeError"
        ):
            self._stamps(_stub(home), home)

    def test_one_that_cannot_be_run_fails_it(self, home: Path) -> None:
        missing = Labeller(
            settings(
                COLLECTOR_HOME=home, COLLECTOR_LABELLER=[str(home / "no-labeller")]
            )
        )

        with pytest.raises(Unanswered, match="its command cannot be run: "):
            self._stamps(missing, home)

    def test_one_past_its_time_is_stopped(self, home: Path) -> None:
        slow = Labeller(
            settings(
                COLLECTOR_HOME=home,
                COLLECTOR_LABELLER=[
                    sys.executable,
                    "-c",
                    "import time; time.sleep(30)",
                ],
                COLLECTOR_LABELLER_SECONDS=0.2,
            )
        )

        with pytest.raises(
            Unanswered, match=r"its `stamps` gave no answer within 0\.2 s"
        ):
            self._stamps(slow, home)

    def test_an_exit_2_with_no_refusal_is_a_failure_with_its_stderr(
        self, home: Path
    ) -> None:
        with pytest.raises(
            Unanswered, match="its `stamps` call exited 2: The pot boiled over.$"
        ):
            self._stamps(_answering(home, "The stove is cold.", exits=2), home)

    def test_a_crash_that_says_nothing_says_so(self, home: Path) -> None:
        script = "import sys; sys.stdin.read(); sys.exit(3)"
        silent = Labeller(
            settings(
                COLLECTOR_HOME=home, COLLECTOR_LABELLER=[sys.executable, "-c", script]
            )
        )

        with pytest.raises(
            Unanswered,
            match="its `stamps` call exited 3: it wrote nothing to its stderr",
        ):
            self._stamps(silent, home)

    @pytest.mark.parametrize(
        ("said", "fault"),
        [
            ("Simmering.", "its `stamps` answer is not the call's: "),
            (
                '{"contract": 1, "version": "1.0.0"}',
                "its `stamps` answer is not the call's: (?s:.*)declarations",
            ),
            (
                json.dumps(
                    {
                        "contract": 2,
                        "version": "2.0.0",
                        "declarations": "d",
                        "file_rules": "f",
                        "index": None,
                        "stamps": [],
                    }
                ),
                "its `stamps` answer is of contract 2, and the collector speaks 1",
            ),
            (
                json.dumps(
                    {
                        "contract": 1,
                        "version": "1.0.0",
                        "declarations": "d",
                        "file_rules": "f",
                        "index": None,
                        "stamps": [],
                    }
                ),
                "its stamps are not those of the transcripts it was handed, in their"
                " order",
            ),
        ],
    )
    def test_an_answer_that_is_not_the_calls_is_none(
        self, home: Path, said: str, fault: str
    ) -> None:
        with pytest.raises(Unanswered, match=fault):
            self._stamps(_answering(home, said), home)

    def test_a_failed_call_keeps_the_index_for_the_next(
        self, home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub, listed = _stub(home), transcripts(home / "projects")
        stub.stamps(listed, _inventory())
        records = (
            home / "plugins" / "data" / labeller_records.DATA / labeller_records.RECORDS
        )
        kept = records.read_text()
        records.write_text("{")
        with pytest.raises(Unanswered):
            stub.stamps(listed, _inventory())
        records.write_text(kept)
        os.utime(records)
        calls = _calls(monkeypatch)

        stub.stamps(listed, _inventory())

        ((_, request),) = calls
        assert request["index"] is not None
