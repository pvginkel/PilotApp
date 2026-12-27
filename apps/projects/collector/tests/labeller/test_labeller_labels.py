"""The workflow's labeller as the collector runs it (F152.6, F152.7): the stamps of every transcript on a home in one call, the vocabularies as Pilot takes them and a batch's labels, proved against the stub labeller (F122.5) on a home the scenario's builder wrote."""

import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema, PublishedGroupSchema
from pilot_collection.vocabularies import VocabulariesSchema
from pilot_scenario import SCENARIO, Builder, labeller_records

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
from tests.labeller.support import STAMP, UNTIL, _answering, _calls, _inventory, _stub
from tests.support import assistant, settings

RECIPES = "8766dbc8-267a-5322-9a1d-cc49ad56eedd"


"""The scenario's conversation with a sub-agent."""


COUNTING = "6d6212072d4d5b429"


"""Its sub-agent."""


RIDES = "037915e7-de88-5550-9746-3e7a4472413a"


"""The scenario's other conversation, the first by its id."""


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
        """The stub gives its first transcript's line at once and pauses before
        the next past the time a call may take."""
        slow = _stub(
            home, "--unpaused", "1", "--pause", "30", COLLECTOR_LABELLER_SECONDS=10.0
        )

        labels = slow.label(_read(home), _inventory())

        assert len(labels.lines) == 1
        assert labels.cut == "its `label` gave no answer within 10 s"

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
