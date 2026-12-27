"""The workflow's labeller as the collector runs it (F152.6, F152.7): a batch's labels as a publication carries them, the command its settings name, and every way a call gives no answer the collector takes."""

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
from pilot_collection.files import FileClassesSchema, FileClassSchema, HeldFileSchema
from pilot_collection.publication import PublishedGroupSchema
from pilot_scenario import labeller, labeller_records

from pilot_collector import labeller as running
from pilot_collector.carry import Checkpoint
from pilot_collector.home import transcripts
from pilot_collector.labeller import Labeller, Unanswered, labelled, with_labels
from pilot_collector.reader import Read, read
from tests import support
from tests.labeller.support import STAMP, _answering, _calls, _inventory, _stub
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

COPY = "/home/ubuntu/.claude/plugins/cache/aiworkflow/dev/0.10.200"


"""The installed copy's folder as the fleet's sessions see it."""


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
