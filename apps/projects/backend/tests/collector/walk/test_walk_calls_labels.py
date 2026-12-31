"""The collector's walk against Pilot's routes (F152.2): what Pilot's record
then holds of a file published whole with its labels (F152.6, F152.7), and
of one only the labeller makes differ, published as its labels alone
(F152.3)."""

import json
import logging
import shutil
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest
from flask import Flask
from pilot_collection.publication import LabelsPublicationSchema, PublicationSchema
from pilot_collector import labeller as running
from pilot_collector import reader
from pilot_collector.pilot import NotAlone, Pilot
from pilot_collector.settings import Settings
from pilot_collector.walk import Walker
from pilot_collector.walk_calls import Walked
from pilot_scenario import SCENARIO, Builder, labeller, labeller_records
from sqlalchemy import delete, literal_column, select, update

from app.models import (
    Call,
    Compaction,
    HookRun,
    Launch,
    Project,
    Prompt,
    ToolCall,
    User,
)
from app.models import Session as PilotSession
from app.models.reference import SessionState, UserKind
from tests.collector.walk.support import (
    LOGGER,
    OLDER,
    RECIPES,
    RIDES,
    SCALER,
    SCENARIOS,
    UNTIL,
    _facts,
    _file,
    _grown,
    _held,
    _kinds,
    _labelled_under,
    _labels,
    _modes,
    _named,
    _record,
    _records,
    _refused_labels,
    _requests,
    _scenarios_kinds,
    _sent,
    _settings,
    _stands,
    _stub,
    _thread,
    _verbs,
    _with_kinds,
)
from tests.support.environments import add_environment
from tests.support.publications import COLLECTOR_TOKEN, collector_headers

CLOCK = "app.services.publication_clock"


"""The logger of Pilot's line for each publication it takes."""


def _built() -> dict[str, dict[str, Any]]:
    """The builder's publications of the scenario, by a transcript's name."""
    return {
        built["session_id"]
        if built.get("agent_id") is None
        else f"{built['session_id']}/{built['agent_id']}": built
        for built in Builder(SCENARIO, UNTIL).publications()
    }


class TestTheLabels:
    """The labeller's labels published with the facts (F152.6, F152.7): a
    transcript labelled whole, and labelled again whole where the labeller's
    major or its stamp differs."""

    def test_the_collectors_publications_carry_the_builders_labels_and_group(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sent = _sent(walker, monkeypatch)

        walked = walker.walk()

        assert walked.stamps is not None
        built = _built()
        assert {_named(each) for each in sent} == SCENARIOS
        for publication in sent:
            expected = PublicationSchema.model_validate(built[_named(publication)])
            assert publication.labelling == expected.labelling
            assert publication.group == expected.group
        assert any(publication.group is not None for publication in sent)
        assert _labelled_under(committed_app) == {
            (session_id if agent_id is None else f"{session_id}/{agent_id}"): (
                labeller_records.VERSION,
                stamp,
            )
            for (session_id, agent_id), stamp in walked.stamps.stamps.items()
        }
        labels = _labels(committed_app)
        assert labels[RIDES][0] is not None
        assert all(classes and None not in classes for _, _, classes in labels.values())

    def test_a_minor_or_a_patch_relabels_nothing_and_a_major_relabels_all(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """P-455: labels written under the labeller's 1.2.0 are kept under
        1.3.0 and 1.2.1, and written again under 2.0.0, whose file rules,
        made under another major, class every File again."""
        _stub(walker, monkeypatch, "--version", "1.2.0")
        walker.walk()
        verbs = _verbs(monkeypatch)
        walked: dict[str, tuple[int, int]] = {}
        under: dict[str, set[str | None]] = {}

        for version in ("1.3.0", "1.2.1", "2.0.0"):
            _stub(walker, monkeypatch, "--version", version)
            walk = walker.walk()
            walked[version] = (walk.published, walk.labelled)
            under[version] = {
                held for held, _ in _labelled_under(committed_app).values()
            }

        assert walked == {"1.3.0": (0, 0), "1.2.1": (0, 0), "2.0.0": (3, 3)}
        assert under == {"1.3.0": {"1.2.0"}, "1.2.1": {"1.2.0"}, "2.0.0": {"2.0.0"}}
        assert verbs == [
            *("stamps", "vocabularies") * 2,
            *("stamps", "vocabularies", "label", "classes"),
        ]

    def test_a_plugin_release_that_leaves_the_labeller_alone_relabels_nothing(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        stop: threading.Event,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The installed copy moves from the plugin's 0.10.200 to its
        0.10.201, the stub in both."""
        installed = home / "plugins" / "installed_plugins.json"
        cache = "/home/ubuntu/.claude/plugins/cache/aiworkflow/dev"
        for release in ("0.10.200", "0.10.201"):
            tools = (
                home / "plugins" / "cache" / "aiworkflow" / "dev" / release / "tools"
            )
            tools.mkdir(parents=True)
            shutil.copyfile(labeller.__file__, tools / "labeller.py")

        def release(version: str) -> None:
            installed.write_text(
                json.dumps(
                    {
                        "plugins": {
                            "dev@aiworkflow": [{"installPath": f"{cache}/{version}"}]
                        }
                    }
                )
            )

        release("0.10.200")
        default = Settings.model_fields["COLLECTOR_LABELLER"].default
        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            walker = Walker(
                pilot, _settings(pilot_url, home, COLLECTOR_LABELLER=default), stop
            )
            first = walker.walk()
            release("0.10.201")
            verbs = _verbs(monkeypatch)
            again = walker.walk()

        assert (first.published, first.labelled) == (3, 3)
        assert (again.published, verbs) == (0, ["stamps"])
        assert (
            again.stamps is not None
            and again.stamps.version == labeller_records.VERSION
        )

    def test_a_stamp_that_differs_relabels_its_transcript_alone(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The errand the recipes' session served is cut into three parts
        now: its main thread's stamp covers its units, its sub-agent's does
        not."""
        walker.walk()
        before = _labelled_under(committed_app)
        records = json.loads(_records(home).read_text())
        records["units"][0]["measures"][0]["amount"] = 3
        _records(home).write_text(json.dumps(records))
        alone = _sent_alone(walker, monkeypatch)

        walked = walker.walk()

        assert (walked.published, walked.labelled) == (1, 1)
        assert [_named(each) for each in alone] == [RECIPES]
        after = _labelled_under(committed_app)
        assert after[RECIPES] != before[RECIPES]
        assert {name: after[name] for name in (SCALER, RIDES)} == {
            name: before[name] for name in (SCALER, RIDES)
        }
        assert walker.walk().published == 0

    def test_a_batch_cut_short_publishes_the_rest_with_their_facts(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The stub giving its first transcript's line at once and pausing
        before the next past the time a call may take: what it labelled is
        published with its labels, the rest with their facts, and labelled
        at the next walk."""
        _stub(walker, monkeypatch, "--unpaused", "1", "--pause", "30")
        monkeypatch.setattr(walker._labeller, "_seconds", 10.0)

        with caplog.at_level(logging.WARNING, LOGGER):
            cut = walker.walk()
        _stub(walker, monkeypatch)
        again = walker.walk()

        assert (cut.published, cut.labelled) == (3, 1)
        assert (again.published, again.labelled) == (2, 2)
        assert (
            "The labeller labels nothing further in this walk: its answer was cut"
            " short: its `label` gave no answer within 10 s"
        ) in caplog.messages
        assert {held for held, _ in _labelled_under(committed_app).values()} == {
            labeller_records.VERSION
        }

    def test_one_it_answers_an_error_for_is_published_with_its_facts_alone(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A Call left out of what it is handed of the rides' thread, as
        where its file gained a Call since its reading: the stub answers
        `calls_mismatch` for it, and labels the others. Its file new, it is
        published with its facts; then only its stamp differs, and it is
        left for the next walk. A file that grew meets it often, so it is
        no warning."""
        handed = running._handed

        def short(taken: reader.Read) -> dict[str, Any]:
            given = handed(taken)
            if taken.publication.session_id == RIDES:
                given["calls"] = given["calls"][:-1]
            return given

        monkeypatch.setattr(running, "_handed", short)
        with caplog.at_level(logging.INFO, LOGGER):
            first = walker.walk()
            records = json.loads(_records(home).read_text())
            records["groups"][0]["summary"] = "The gear tables, kept by hand."
            _records(home).write_text(json.dumps(records))
            left = walker.walk()
        monkeypatch.setattr(running, "_handed", handed)
        labelled = walker.walk()

        assert (first.published, first.labelled) == (3, 2)
        assert (left.published, left.waiting) == (0, 1)
        assert (labelled.published, labelled.labelled) == (1, 1)
        given = [
            (record.levelname, record.getMessage())
            for record in caplog.records
            if record.getMessage().startswith("The labeller gave the transcript ")
        ]
        assert [level for level, _ in given] == ["INFO", "INFO"]
        for _, message in given:
            assert message.startswith(f"The labeller gave the transcript {RIDES}, ")
            assert "no labels: it answered an error, calls_mismatch: Call " in message
            assert ": handed None, the file has " in message
        assert _labelled_under(committed_app)[RIDES][0] == labeller_records.VERSION

    def test_a_labeller_that_does_not_answer_removes_no_label(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """While it refuses the contract, a file that grew is published
        with its facts and the labels and the adoption Pilot holds stand;
        one whose stamp would now differ is not published. Once it answers,
        both are labelled whole, their labels published alone."""
        walker.walk()
        before = _labels(committed_app)
        _stub(walker, monkeypatch, "--speaks", "2")
        _grown(_file(home, RIDES))
        records = json.loads(_records(home).read_text())
        records["units"][0]["measures"][0]["amount"] = 3
        _records(home).write_text(json.dumps(records))
        sent = _sent(walker, monkeypatch)
        alone = _sent_alone(walker, monkeypatch)

        unanswered = walker.walk()

        assert (unanswered.published, unanswered.labelled) == (1, 0)
        assert [(_named(each), each.labelling, each.group) for each in sent] == [
            (RIDES, None, None)
        ]
        assert _labels(committed_app) == before
        assert _labelled_under(committed_app)[RIDES] == (labeller_records.VERSION, None)

        _stub(walker, monkeypatch)
        answered = walker.walk()

        assert (answered.published, answered.labelled) == (2, 2)
        assert (sent[1:], {_named(each) for each in alone}) == ([], {RIDES, RECIPES})
        assert _labels(committed_app) == before
        assert None not in {
            stamp for _, stamp in _labelled_under(committed_app).values()
        }

    def test_pilot_refusing_its_labels_has_the_vocabularies_declared_again(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Another declaration in between, a scenario's load's on its stage,
        took the place from the kinds of work the stub declares: the labels
        of the recipes' thread that grew are refused, the vocabularies
        declared again and the labels taken."""
        walker.walk()
        other = Builder(SCENARIO, UNTIL).vocabularies()
        other["lists"]["work_unit_kind"] = [
            {"code": "pinch", "name": "Pinch", "description": "A pinch.", "position": 1}
        ]
        other["nesting"] = []
        answer = httpx.put(
            f"{pilot_url}/api/projects/collector/vocabularies",
            json=other,
            headers=collector_headers(),
        )
        assert answer.status_code == 204, answer.text
        _grown(_file(home, RECIPES))
        verbs = _verbs(monkeypatch)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.labelled) == (1, 1)
        assert verbs == ["stamps", "label", "vocabularies"]
        assert _kinds(committed_app)[0][:2] == _scenarios_kinds()[0]
        assert _refused_labels(caplog) == []

    def test_labels_refused_after_a_declaration_that_failed_are_not_held_back(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Another declaration took the place from the stub's kinds of work,
        and the labeller's vocabularies then give no answer: each refusal of
        the batch, the first's and those after it, is published with its
        facts and left to be labelled at the next walk, which declares them
        again."""
        records = json.loads(_records(home).read_text())
        records["ran"][RIDES] = "recipe-box|Scale the recipes|Halve the dumplings"
        _records(home).write_text(json.dumps(records))
        walker.walk()
        other = Builder(SCENARIO, UNTIL).vocabularies()
        other["lists"]["work_unit_kind"] = [
            {"code": "pinch", "name": "Pinch", "description": "A pinch.", "position": 1}
        ]
        other["nesting"] = []
        answer = httpx.put(
            f"{pilot_url}/api/projects/collector/vocabularies",
            json=other,
            headers=collector_headers(),
        )
        assert answer.status_code == 204, answer.text
        _grown(_file(home, RECIPES))
        _grown(_file(home, RIDES))

        with monkeypatch.context() as failing:

            def unanswered() -> Any:
                raise running.Unanswered("its `vocabularies` call exited 1")

            failing.setattr(walker._labeller, "vocabularies", unanswered)
            with caplog.at_level(logging.WARNING, LOGGER):
                refused = walker.walk()
        lines = _refused_labels(caplog)
        labelled = walker.walk()

        assert (refused.published, refused.labelled) == (2, 0)
        assert len(lines) == 2
        assert not any("not given again" in line for line in lines)
        assert walker._refused == {}
        assert labelled.labelled == 2
        assert _kinds(committed_app)[0][:2] == _scenarios_kinds()[0]

    def test_labels_pilot_refuses_again_wait_on_their_file_or_stamp(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The recipes' errand now sits in a leg, which no nesting allows:
        Pilot refuses its main thread's labels whatever is declared. Only
        its stamp differing, it is left; its file grown, it is published
        with its facts alone; and it is labelled once its stamp changes
        again."""
        walker.walk()
        records = json.loads(_records(home).read_text())
        records["units"].insert(
            0, {"key": "recipe-box|Pantry", "kind": "leg", "title": "Pantry"}
        )
        records["units"][1]["part_of"] = "recipe-box|Pantry"
        _records(home).write_text(json.dumps(records))
        verbs = _verbs(monkeypatch)

        with caplog.at_level(logging.WARNING, LOGGER):
            refused = walker.walk()
            waits = walker.walk()
            _grown(_file(home, RECIPES))
            grown = walker.walk()
        records["units"].pop(0)
        records["units"][0]["part_of"] = None
        _records(home).write_text(json.dumps(records))
        labelled = walker.walk()

        assert (refused.published, refused.waiting) == (0, 1)
        assert (waits.published, waits.waiting) == (0, 0)
        assert (grown.published, grown.labelled) == (1, 0)
        assert (labelled.published, labelled.labelled) == (1, 1)
        assert verbs[:6] == [
            "stamps",
            "label",
            "vocabularies",
            "stamps",
            "stamps",
            "label",
        ]
        (first, *_) = lines = _refused_labels(caplog)
        assert len(lines) == 2
        assert first.startswith(
            f"Pilot refused the labels of the transcript {RECIPES}, "
        )
        assert "no nesting pairs a `errand` in a `leg`" in first

    def test_a_refusal_at_a_later_walk_declares_the_vocabularies_no_more(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Pilot refuses the recipes' main thread's labels whatever is
        declared, and its file grows before every walk: the first refusal
        has the vocabularies declared again, and a later one only once
        another digest of the labeller's declarations is declared; each
        time the labels are held back and the facts published."""
        walker.walk()
        records = json.loads(_records(home).read_text())
        records["units"].insert(
            0, {"key": "recipe-box|Pantry", "kind": "leg", "title": "Pantry"}
        )
        records["units"][1]["part_of"] = "recipe-box|Pantry"
        _records(home).write_text(json.dumps(records))
        verbs = _verbs(monkeypatch)
        each: list[list[str]] = []
        walked: list[Walked] = []

        with caplog.at_level(logging.WARNING, LOGGER):
            for place in range(4):
                if place == 3:
                    _with_kinds(home, *SCENARIO.kinds, "pinch")
                _grown(_file(home, RECIPES))
                walked.append(walker.walk())
                each.append(verbs[:])
                verbs.clear()

        assert each == [
            ["stamps", "label", "vocabularies"],
            ["stamps", "label"],
            ["stamps", "label"],
            ["stamps", "vocabularies", "label", "vocabularies"],
        ]
        assert [(one.published, one.labelled) for one in walked] == [(1, 0)] * 4
        lines = _refused_labels(caplog)
        assert len(lines) == 4
        assert all("which are not given again until" in line for line in lines)
        assert _kinds(committed_app) == _scenarios_kinds((*SCENARIO.kinds, "pinch"))

    def test_a_group_pilot_refuses_is_published_without_it(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A Session of Pilot's ran the rides' conversation, and the stub,
        not handed that, adopts it: Pilot refuses the group (DB 539) and
        takes its labels without it."""
        with _record(committed_app) as record:
            person = User(
                kind_code=UserKind.PERSON,
                subject="subject-ada",
                handle="ada",
                name="Ada Example",
                avatar_slot=1,
            )
            record.add(person)
            record.flush()
            project = Project(created_by_user_id=person.id)
            environment = add_environment(
                record, "example-1", "Example-1", last_seen_at=UNTIL
            )
            record.add_all([project, environment])
            record.flush()
            record.add(
                PilotSession(
                    project_id=project.id,
                    environment_id=environment.id,
                    kind_code="work",
                    cwd="/work/BikeLog",
                    token_hash="1" * 64,
                    state_code=SessionState.RUNNING,
                    conversation_id=RIDES,
                )
            )
            record.commit()
        monkeypatch.setattr(running, "_pilot", lambda inventory: {"conversations": []})
        sent = _sent(walker, monkeypatch)

        with caplog.at_level(logging.WARNING, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.labelled) == (3, 3)
        rides = [each for each in sent if _named(each) == RIDES]
        assert [each.group is None for each in rides] == [False, True]
        assert _labels(committed_app)[RIDES][0] is None
        assert _labelled_under(committed_app)[RIDES][0] == labeller_records.VERSION
        assert any(
            message.startswith(f"The main thread {RIDES} is published with no group: ")
            for message in caplog.messages
        )

    def test_a_stage_with_no_service_user_takes_a_groups_facts_and_walks_on(
        self,
        committed_app: Flask,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """No service user makes the project of the group the rides' main
        thread first names (DB 338): Pilot answers 409 `NO_SERVICE_USER`,
        which refuses its labels; its facts are published, and the walk goes
        on to the other transcripts and its end."""
        with _record(committed_app) as record:
            record.execute(delete(User).where(User.kind_code == UserKind.SERVICE))
            record.commit()
        sent = _sent(walker, monkeypatch)

        with caplog.at_level(logging.WARNING, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.labelled, walked.ended) == (3, 2, True)
        assert set(_held(committed_app)) == SCENARIOS
        rides = [each for each in sent if _named(each) == RIDES]
        assert [each.labelling is None for each in rides] == [False, False, True]
        (refused,) = _refused_labels(caplog)
        assert refused.startswith(
            f"Pilot refused the labels of the transcript {RIDES}, "
        )
        assert "409: " in refused
        assert "the stage has no service user to make it" in refused


def _sent_alone(
    walker: Walker, monkeypatch: pytest.MonkeyPatch
) -> list[LabelsPublicationSchema]:
    """The labels alone the walker sends Pilot from here on, in their order,
    refused or not."""
    sent: list[LabelsPublicationSchema] = []
    publish = walker._pilot.publish_labels

    def kept(publication: LabelsPublicationSchema) -> None:
        sent.append(publication)
        publish(publication)

    monkeypatch.setattr(walker._pilot, "publish_labels", kept)
    return sent


def _not_alone(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Why the walk published whole a transcript whose labels it published
    alone first: each of its lines' reasons."""
    told = "is published whole, not its labels alone: "
    return [
        record.getMessage().partition(told)[2]
        for record in caplog.records
        if record.name == LOGGER and told in record.getMessage()
    ]


def _taken(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Pilot's line for each publication it took."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == CLOCK and record.getMessage().startswith("Publication of ")
    ]


def _versions(app: Flask, name: str) -> dict[str, set[tuple[int, str]]]:
    """Each row Pilot holds of the transcript's facts, by its table: its id
    and the transaction that wrote it last, which any write of the row
    changes."""
    with _record(app) as record:
        thread = _thread(record, name)
        prompts = select(Prompt.id).where(Prompt.transcript_id == thread.id)
        return {
            table: {
                (id_, xmin)
                for id_, xmin in record.execute(
                    select(row, literal_column(f"{table}.xmin::text")).where(where)
                )
            }
            for table, row, where in (
                ("launches", Launch.id, Launch.transcript_id == thread.id),
                ("prompts", Prompt.id, Prompt.transcript_id == thread.id),
                ("hook_runs", HookRun.id, HookRun.prompt_id.in_(prompts)),
                ("compactions", Compaction.id, Compaction.transcript_id == thread.id),
                ("calls", Call.id, Call.transcript_id == thread.id),
                ("tool_calls", ToolCall.id, ToolCall.transcript_id == thread.id),
            )
        }


def _restamped(home: Path) -> None:
    """Cut the errand the recipes' session served into three parts, which
    gives its main thread another stamp and its sub-agent's the one it had."""
    records = json.loads(_records(home).read_text())
    records["units"][0]["measures"][0]["amount"] = 3
    _records(home).write_text(json.dumps(records))


class TestTheLabelsAlone:
    """A transcript only the labeller makes differ, its file as Pilot holds
    it, published as its labels alone (F152.3): its conversation labelled
    again whole (F152.6), and no row of its facts written."""

    def test_a_stamp_given_anew_publishes_the_labels_alone_and_no_fact(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The recipes' errand cut into three parts and the rides' group
        summed up anew give both main threads another stamp. Pilot holds
        their labels under it, the rides' adopted by its group as before,
        and each row of their facts as the last walk wrote it; a file's next
        growth is published appended."""
        walker.walk()
        threads = (RIDES, RECIPES)
        rows = {name: _versions(committed_app, name) for name in threads}
        facts = {name: _facts(committed_app, name) for name in threads}
        adopted = _labels(committed_app)[RIDES][0]
        _restamped(home)
        records = json.loads(_records(home).read_text())
        records["groups"][0]["summary"] = "The gear tables, kept by hand."
        _records(home).write_text(json.dumps(records))
        sent = _sent(walker, monkeypatch)
        alone = _sent_alone(walker, monkeypatch)
        requests = _requests(monkeypatch)
        caplog.clear()

        with caplog.at_level(logging.INFO, CLOCK):
            walked = walker.walk()

        assert walked.stamps is not None
        assert (
            walked.published,
            walked.appended,
            walked.labels_alone,
            walked.labelled,
        ) == (2, 0, 2, 2)
        assert (sent, [_named(each) for each in alone]) == ([], list(threads))
        assert _modes(requests) == [["whole", "whole"]]
        assert [line.partition(", labels alone, ")[0] for line in _taken(caplog)] == [
            f"Publication of transcript {name}" for name in threads
        ]
        assert not any("facts" in line for line in _taken(caplog))
        assert {name: _versions(committed_app, name) for name in threads} == rows
        assert {name: _facts(committed_app, name) for name in threads} == facts
        under = _labelled_under(committed_app)
        assert {name: under[name] for name in threads} == {
            name: (labeller_records.VERSION, walked.stamps.stamps[(name, None)])
            for name in threads
        }
        assert adopted is not None
        assert _labels(committed_app)[RIDES][0] == adopted
        _grown(_file(home, RECIPES))
        grown = walker.walk()
        assert (grown.published, grown.appended, grown.labelled) == (1, 1, 1)

    def test_labels_pilot_does_not_take_alone_are_published_whole_in_the_same_walk(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Pilot holds the recipes' last Call under another id than its file
        gives, as an appended reading that gave Pilot other facts than the
        whole one would leave it: the labels name a Call Pilot does not
        hold. Published whole with them, from the reading and labels in
        hand, Pilot holds what the file gives."""
        walker.walk()
        facts = _facts(committed_app, RECIPES)
        with _record(committed_app) as record:
            thread = _thread(record, RECIPES)
            last = record.scalars(
                select(Call)
                .where(Call.transcript_id == thread.id)
                .order_by(Call.position.desc())
                .limit(1)
            ).one()
            message_id = last.message_id
            record.execute(
                update(Call).where(Call.id == last.id).values(message_id="msg_other")
            )
            record.commit()
        _restamped(home)
        sent = _sent(walker, monkeypatch)
        alone = _sent_alone(walker, monkeypatch)
        requests = _requests(monkeypatch)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert walked.stamps is not None
        assert (
            walked.published,
            walked.appended,
            walked.labels_alone,
            walked.labelled,
        ) == (1, 0, 0, 1)
        assert [_named(each) for each in alone] == [RECIPES]
        assert [(_named(each), each.appended, each.labelling) for each in sent] == [
            (RECIPES, None, alone[0].labelling)
        ]
        assert _modes(requests) == [["whole"]]
        (reason,) = _not_alone(caplog)
        assert reason.startswith(
            f"Pilot refused its labels alone: Cannot take the labels of transcript"
            f" {RECIPES} alone because "
        )
        assert f"call `{message_id}`: no call Pilot holds" in reason
        assert _facts(committed_app, RECIPES) == facts
        assert _labelled_under(committed_app)[RECIPES] == (
            labeller_records.VERSION,
            walked.stamps.stamps[(RECIPES, None)],
        )

    def test_pilots_refusal_is_the_clients_own_failure(
        self, committed_app: Flask, pilot_url: str, home: Path, walker: Walker
    ) -> None:
        """Labels built on the file as another collector's version read it."""
        walker.walk()
        size, at = _stands(_file(home, RIDES))
        built = _built()[RIDES]
        stale = LabelsPublicationSchema.model_validate(
            {
                "session_id": RIDES,
                "builds_on": {
                    "file_size": size,
                    "file_modified_at": at,
                    "collector": OLDER,
                },
                "group": built.get("group"),
                "labelling": built["labelling"],
            }
        )

        with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
            with pytest.raises(NotAlone) as refused:
                pilot.publish_labels(stale)

        assert str(refused.value) == (
            f"Cannot take the labels of transcript {RIDES} alone because Pilot"
            " holds it at another size, time or collector's version than the call"
            " builds on"
        )
