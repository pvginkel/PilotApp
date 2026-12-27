"""A transcript's file read from its boundary on (F152.15): the appended publication of a file that grew, its launches, prompts, place and sub-agents from the boundary on, and a carry that stands before the labeller's boundary."""

from pathlib import Path

import pytest
from pilot_collection.publication import PublicationSchema
from pilot_scenario import SCENARIO, Builder, Scenario

from pilot_collector.carry import Open, digest
from pilot_collector.home import Transcript, transcript
from pilot_collector.reader import Read, UnreadableError, read
from pilot_collector.reader_thread import NotContinuedError
from tests import support
from tests.appended.support import (
    SETTINGS,
    _added,
    _at,
    _continuing,
    _grown,
    _held,
    _places,
    filed_again,
)
from tests.reader.support import FORKED, LOOM, _forked
from tests.reader.test_reader import UNTIL, _resumed
from tests.support import (
    AGENT,
    DIRECTORY,
    MANAGED,
    assistant,
    attached,
    cost,
    expanded,
    filed,
    instructions,
    linked,
    loaded,
    moment,
    queue,
    recorded,
    request,
    requesting,
    result,
    retried,
    sent,
    shaped,
    taken,
    typed,
    user,
)


class TestAFileThatGrew:
    def test_the_launch_open_at_the_boundary_comes_with_its_prompts_from_there_on(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01")]),
            linked([typed(10, "Beat the weft."), assistant(14, "msg_02")], "grown"),
        )

        publication = grown.publication
        assert _places(publication) == (1, 1, 2, 1)
        (launch,) = publication.launches
        assert launch.started_at == before.publication.launches[0].started_at
        assert [prompt.received_at for prompt in launch.prompts] == [moment(10)]
        assert [call.prompt for call in publication.calls] == [1, 2]
        assert grown.carry.stands.launch == Open(
            moment(0), support.VERSION, 2, moment(10)
        )

    def test_a_resumed_process_is_a_launch_at_the_next_place(
        self, tmp_path: Path
    ) -> None:
        _, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01")]),
            linked(
                [
                    cost(),
                    typed(60) | {"version": "2.1.318"},
                    assistant(64, "msg_02") | {"version": "2.1.318"},
                    cost(),
                    assistant(90, "msg_03"),
                ],
                "grown",
            ),
        )

        publication = grown.publication
        assert _places(publication) == (1, 1, 2, 1)
        assert [
            (launch.started_at, launch.components[0].version, len(launch.prompts))
            for launch in publication.launches
        ] == [
            (moment(0), support.VERSION, 0),
            (moment(60), "2.1.318", 1),
            (moment(90), support.VERSION, 0),
        ]
        assert _places(_again(tmp_path, grown)) == (3, 3, 3, 1)

    def test_the_launch_open_at_the_boundary_ends_at_its_last_line_from_there_on(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")]),
            _continuing("line-3", [typed(12), queue("enqueue", 20, "Beat the weft.")]),
        )

        (launch,) = grown.publication.launches
        assert (launch.started_at, launch.ended_at) == (moment(0), moment(20))
        assert before.publication.launches[0].ended_at == moment(9)

    def test_the_launch_open_at_the_boundary_names_the_plugins_named_before_it(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    expanded(1, None, support.plugin_body("dev", "0.10.92")),
                    assistant(4, "msg_01"),
                    assistant(9, "msg_02"),
                ]
            ),
            _continuing(
                "line-3",
                [
                    expanded(10, None, support.plugin_body("kubecoder", "0.15.4")),
                    expanded(11, None, support.plugin_body("dev", "0.10.93")),
                    assistant(14, "msg_03"),
                ],
            ),
        )

        whole = read(filed_again(tmp_path), SETTINGS)
        (launch,) = grown.publication.launches
        assert [(used.component, used.version) for used in launch.components] == [
            ("claude-code", support.VERSION),
            ("plugin:dev", "0.10.92"),
            ("plugin:kubecoder", "0.15.4"),
        ]
        assert _held(before.publication, grown.publication) == whole.publication
        assert grown.carry == whole.carry

    def test_a_line_from_the_boundary_on_naming_another_version_starts_a_launch(
        self, tmp_path: Path
    ) -> None:
        """From the queue's lines since the last line that named the earlier
        version, which lie before the boundary."""
        later = {"version": "2.1.318"}
        before, grown = _grown(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01"),
                queue("enqueue", 60, "Thread the heddles."),
                assistant(64, "msg_02") | later,
            ],
            [user(64.5, "Thread the heddles.", promptSource="queued") | later],
        )

        whole = read(filed_again(tmp_path), SETTINGS)
        assert _places(grown.publication) == (2, 1, 2, 1)
        assert [
            (launch.started_at, launch.ended_at, len(launch.prompts))
            for launch in grown.publication.launches
        ] == [(moment(0), moment(4), 0), (moment(60), moment(64.5), 1)]
        assert grown.publication.launches[1].prompts[0].received_at == moment(60)
        assert _held(before.publication, grown.publication) == whole.publication
        assert grown.carry == whole.carry

    def test_a_launch_names_its_version_once_a_line_from_the_boundary_on_does(
        self, tmp_path: Path
    ) -> None:
        versionless = assistant(4, "msg_01")
        del versionless["version"]
        before, grown = _grown(
            tmp_path,
            linked([queue("enqueue", 0), versionless]),
            linked([typed(8)], "grown"),
        )

        assert before.publication.launches == []
        assert _places(grown.publication) == (1, 1, 1, 1)
        (launch,) = grown.publication.launches
        assert (launch.started_at, len(launch.prompts)) == (moment(0), 1)

    def test_a_prompt_was_received_when_it_was_queued_before_the_boundary(
        self, tmp_path: Path
    ) -> None:
        _, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    queue("enqueue", 2, "Beat the weft."),
                    assistant(4, "msg_01"),
                    assistant(9, "msg_02"),
                ]
            ),
            linked([user(15, "Beat the weft.", promptSource="queued")], "grown"),
        )

        (launch,) = grown.publication.launches
        assert [prompt.received_at for prompt in launch.prompts] == [moment(2)]

    def test_a_message_taken_mid_run_was_received_when_queued_before_the_boundary(
        self, tmp_path: Path
    ) -> None:
        _, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0),
                    queue("enqueue", 2, "Beat the weft."),
                    queue("enqueue", 3, "Tie on."),
                    queue("remove", 3.5, "Tie on."),
                    assistant(4, "msg_01"),
                    assistant(9, "msg_02"),
                ]
            ),
            linked(
                [
                    taken(15, "Tie on."),
                    taken(16, "Beat the weft.", "task-notification"),
                ],
                "grown",
            ),
        )

        (launch,) = grown.publication.launches
        assert [(prompt.received_at, prompt.source) for prompt in launch.prompts] == [
            (moment(3), "queued"),
            (moment(2), "system"),
        ]

    def test_the_place_stays_the_files_first(self, tmp_path: Path) -> None:
        hosted = instructions(1, loaded("Managed", "# Environment: cleo-loom-7a41d9\n"))
        moved = instructions(11, loaded("Managed", "# Environment: cleo-reed-0c2b55\n"))
        before, grown = _grown(
            tmp_path,
            linked([typed(0), hosted, assistant(4, "msg_01")]),
            linked([moved, typed(12) | {"cwd": "/work/Reed"}], "grown"),
        )

        for publication in (before.publication, grown.publication):
            assert publication.working_directory == DIRECTORY
            assert publication.repository == "Loom"
            assert publication.environment == "cleo-loom-7a41d9"

    def test_an_environment_first_named_from_the_boundary_on_is_the_transcripts(
        self, tmp_path: Path
    ) -> None:
        hosted = instructions(11, loaded("Managed", "# Environment: cleo-loom-7a41d9"))
        before, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01")]),
            linked([hosted], "grown"),
        )

        assert before.publication.environment is None
        assert grown.publication.environment == "cleo-loom-7a41d9"
        assert grown.carry.stands.environment is None
        assert MANAGED == hosted["attachment"]["files"][0]["path"]

    @pytest.mark.parametrize(
        "agent", [None, AGENT], ids=["a launch's", "a sub-agent's"]
    )
    def test_the_boundarys_call_carries_what_the_lines_before_it_record(
        self, agent: str | None, tmp_path: Path
    ) -> None:
        """Its first Call is the boundary's."""
        opened = [
            typed(0) if agent is None else user(0, "Count the threads."),
            instructions(0.1, loaded("Project", "# Looms", f"{DIRECTORY}/CLAUDE.md")),
            shaped(0.5, tools=(LOOM,)),
            request(1, shapeHash="shape-1"),
            sent(assistant(4, "msg_01", output=1), "request-1"),
        ]
        before, grown = _grown(
            tmp_path,
            linked(opened),
            _continuing(
                "line-3",
                [sent(assistant(5, "msg_01", output=9), "request-1"), typed(8)]
                + [assistant(12, "msg_02")],
            ),
            agent,
        )

        whole = read(filed_again(tmp_path, agent), SETTINGS)
        first, later = grown.publication.calls
        assert [part.kind for part in first.context_parts] == [
            "system_prompt",
            "tool_schemas",
            "instruction_file",
            "prompt",
        ]
        assert later.context_parts == []
        assert _held(before.publication, grown.publication) == whole.publication
        assert grown.carry == whole.carry

    def test_a_resumed_launchs_own_shape_from_the_boundary_on_is_read(
        self, tmp_path: Path
    ) -> None:
        _, grown = _grown(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01")]),
            linked(
                [
                    cost(),
                    typed(60),
                    shaped(60.5, "shape-2", tools=(LOOM,)),
                    request(61, shapeHash="shape-2"),
                    sent(assistant(64, "msg_02"), "request-1"),
                ],
                "grown",
            ),
        )

        assert [
            [part.kind for part in call.context_parts]
            for call in grown.publication.calls
        ] == [["prompt"], ["system_prompt", "tool_schemas", "prompt"]]

    @pytest.mark.parametrize(
        "agent", [None, AGENT], ids=["a launch's", "a sub-agent's"]
    )
    def test_the_boundarys_call_carries_what_was_injected_before_its_first_line(
        self, agent: str | None, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked(
                [
                    typed(0) if agent is None else user(0, "Count the threads."),
                    requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"}),
                    result(5, "toolu_01", "Launching skill: loom:weave"),
                    expanded(5.1),
                    attached(5.2, "date", "Today is a weaving day."),
                    assistant(9, "msg_02", output=1),
                ]
            ),
            _continuing(
                "line-5",
                [
                    assistant(10, "msg_02", output=4),
                    attached(11, "total_tokens_reminder", "Plenty left."),
                    assistant(14, "msg_03"),
                ],
            ),
            agent,
        )

        whole = read(filed_again(tmp_path, agent), SETTINGS)
        assert [
            [(part.kind, part.name) for part in call.context_parts]
            for call in grown.publication.calls
        ] == [
            [("skill_body", "loom:weave"), ("reminder", "date")],
            [("reminder", "total_tokens_reminder")],
        ]
        assert _held(before.publication, grown.publication) == whole.publication
        assert grown.carry == whole.carry

    def test_a_skills_body_from_the_boundary_on_names_the_boundarys_call(
        self, tmp_path: Path
    ) -> None:
        before, grown = _grown(
            tmp_path,
            linked(
                [typed(0), assistant(4, "msg_01")]
                + [
                    requesting(
                        8, "toolu_01", "Skill", {"skill": "loom:weave"}, "msg_02"
                    )
                ]
            ),
            _continuing(
                "line-3",
                [
                    result(9, "toolu_01", "Launching skill: loom:weave"),
                    expanded(9.1),
                    assistant(14, "msg_03"),
                ],
            ),
        )

        whole = read(filed_again(tmp_path), SETTINGS)
        assert [part.name for part in grown.publication.calls[-1].context_parts] == [
            "loom:weave"
        ]
        assert _held(before.publication, grown.publication) == whole.publication

    def test_a_sub_agents_appended_publication_names_its_record(
        self, tmp_path: Path
    ) -> None:
        recorded(
            tmp_path,
            agentType="Explore",
            description="Count the heddles",
            toolUseId="toolu_09",
        )
        _, grown = _grown(
            tmp_path,
            linked([user(0), assistant(4, "msg_01"), assistant(9, "msg_02")]),
            linked([assistant(14, "msg_03")], "grown"),
            agent=AGENT,
        )

        assert grown.publication.appended is not None
        assert (
            grown.publication.agent_type,
            grown.publication.description,
            grown.publication.spawned_by,
        ) == ("Explore", "Count the heddles", "toolu_09")

    def test_a_forks_file_grown_a_line_at_a_time_reads_as_its_whole(
        self, tmp_path: Path
    ) -> None:
        """Its copies, the one from the boundary on among them, stay no
        facts of its, as the whole reading has it; read whole instead at the
        line that holds its call, which the carry before it was read
        without."""
        lines = _forked()
        lines += _continuing(
            lines[-1]["uuid"],
            [
                assistant(18, "msg_04", output=2),
                retried(9),
                assistant(21, "msg_04", output=5),
                assistant(25, "msg_05", output=1),
            ],
        )
        named = filed(tmp_path, b"", AGENT)
        recorded(tmp_path, **FORKED)
        held: Read | None = None
        whole_instead: list[str] = []
        for line in lines:
            _added(named, [line])
            whole = read(named, SETTINGS)
            if held is not None:
                try:
                    taken = read(named, SETTINGS, held.carry)
                except NotContinuedError as error:
                    whole_instead.append(line["uuid"])
                    assert "holds the call that started it" in str(error)
                else:
                    was = _held(held.publication, taken.publication)
                    assert was == whole.publication
                    assert taken.carry == whole.carry
            held = whole

        assert held is not None
        assert [call.message_id for call in held.publication.calls] == [
            "msg_03",
            "msg_04",
            "msg_05",
        ]
        assert whole_instead == ["copy-7"]

    def test_a_sub_agents_thread_names_no_launch_and_no_prompt_before(
        self, tmp_path: Path
    ) -> None:
        _, grown = _grown(
            tmp_path,
            linked([user(0), assistant(4, "msg_01"), assistant(9, "msg_02")]),
            linked([assistant(14, "msg_03")], "grown"),
            agent=AGENT,
        )

        assert _places(grown.publication) == (2, 1, 1, 1)
        assert grown.publication.launches == []

    def test_a_file_with_no_call_is_read_from_its_start(self, tmp_path: Path) -> None:
        before, grown = _grown(
            tmp_path, linked([typed(0)]), linked([assistant(4, "msg_01")], "grown")
        )

        assert _places(grown.publication) == (1, 1, 1, 1)
        assert _held(
            before.publication, grown.publication
        ) == grown.publication.model_copy(update={"appended": None})
        assert len(grown.publication.launches[0].prompts) == 1

    def test_a_line_still_being_written_is_read_once_it_is_whole(
        self, tmp_path: Path
    ) -> None:
        lines = linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")])
        whole = support.content(lines)
        named = filed(tmp_path, whole[:-30])
        before = read(named, SETTINGS)
        with named.path.open("ab") as file:
            file.write(whole[-30:])

        grown = read(named, SETTINGS, before.carry)

        assert [call.message_id for call in before.publication.calls] == ["msg_01"]
        assert _places(grown.publication) == (1, 1, 2, 1)
        assert [call.message_id for call in grown.publication.calls] == [
            "msg_01",
            "msg_02",
        ]


class TestFromTheLabellersBoundary:
    """A carry that stands before the first line of an earlier Call than the
    file's last, the labeller's boundary (F152.15)."""

    def test_it_stands_before_that_calls_first_line_and_holds_the_checkpoint(
        self, tmp_path: Path
    ) -> None:
        taken = read(
            filed(
                tmp_path,
                linked(
                    [
                        typed(0),
                        assistant(4, "msg_01"),
                        assistant(9, "msg_02"),
                        assistant(14, "msg_03"),
                    ]
                ),
            ),
            SETTINGS,
        )
        checkpoint = _at("msg_02")

        carry = taken.carried(checkpoint)

        assert list(taken.stood) == ["msg_01", "msg_02", "msg_03"]
        assert taken.stood["msg_03"] == taken.carry.stands
        assert carry.stands == taken.stood["msg_02"]
        assert carry.stands.calls == 1
        assert carry.checkpoint == checkpoint
        assert carry.end == digest(taken.content[carry.stands.byte :])
        assert (carry.file_size, carry.file_modified_at, carry.collector) == (
            taken.carry.file_size,
            taken.carry.file_modified_at,
            taken.carry.collector,
        )

    def test_with_no_checkpoint_or_one_of_a_call_it_took_none_of_it_is_its_own(
        self, tmp_path: Path
    ) -> None:
        taken = read(
            filed(tmp_path, linked([typed(0), assistant(4, "msg_01")])), SETTINGS
        )

        assert taken.carried(None) == taken.carry
        assert taken.carried(_at("msg_synthetic")) == taken.carry
        assert taken.carry.checkpoint is None

    def test_a_reading_from_it_hands_the_labeller_its_checkpoint(
        self, tmp_path: Path
    ) -> None:
        named = filed(
            tmp_path, linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")])
        )
        checkpoint = _at("msg_01")
        carry = read(named, SETTINGS).carried(checkpoint)
        _added(named, _continuing("line-2", [assistant(14, "msg_03")]))

        grown = read(named, SETTINGS, carry)

        assert grown.checkpoint == checkpoint
        assert grown.calls == ("msg_01", "msg_02", "msg_03")
        assert _places(grown.publication) == (1, 1, 2, 1)
        assert read(named, SETTINGS).checkpoint is None

    def test_other_bytes_between_it_and_the_last_call_no_longer_continue_it(
        self, tmp_path: Path
    ) -> None:
        """Bytes before the file's last Call that a carry at that Call
        never reads again."""
        named = filed(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01", output=6),
                    assistant(9, "msg_02"),
                ]
            ),
        )
        taken = read(named, SETTINGS)
        held = named.path.read_bytes()
        named.path.write_bytes(
            held.replace(b'"output_tokens": 6', b'"output_tokens": 7')
        )
        assert named.path.read_bytes() != held
        _added(named, _continuing("line-2", [assistant(14, "msg_03")]))

        with pytest.raises(
            NotContinuedError, match="its file has other bytes before its old end"
        ):
            read(named, SETTINGS, taken.carried(_at("msg_01")))
        assert read(named, SETTINGS, taken.carry).publication.appended is not None

    @pytest.mark.parametrize(
        ("scenario", "read_whole", "read_on"),
        [(SCENARIO, 10, 196), (_resumed(), 0, 22)],
        ids=["the scenario", "a resumed thread"],
    )
    def test_read_on_from_any_call_a_reading_took_a_file_reads_as_its_whole(
        self, scenario: Scenario, read_whole: int, read_on: int, tmp_path: Path
    ) -> None:
        """At every step, from the carry at each Call the reading before
        took, the appended publication on what Pilot held is the whole one
        of the file as it then stands, and the carry it leaves, and where it
        stood at each Call it took, the whole reading's; or, where a line it
        reads goes back behind that Call, it is read whole instead."""
        builder = Builder(scenario, UNTIL)
        builder.write(tmp_path)
        appended = whole_instead = 0
        for file in builder.files():
            if not file.path.endswith(".jsonl"):
                continue
            named = transcript(tmp_path / "projects", tmp_path / file.path)
            assert named is not None
            named.path.write_bytes(b"")
            held: Read | None = None
            for line in file.content.splitlines(keepends=True):
                with named.path.open("ab") as grown:
                    grown.write(line)
                try:
                    whole = read(named, SETTINGS)
                except UnreadableError:
                    assert held is None
                    continue
                for call in () if held is None else held.stood:
                    assert held is not None
                    try:
                        taken = read(named, SETTINGS, held.carried(_at(call)))
                    except NotContinuedError:
                        whole_instead += 1
                    else:
                        assert _held(held.publication, taken.publication) == (
                            whole.publication
                        )
                        assert taken.carry == whole.carry
                        assert taken.stood == {
                            each: whole.stood[each] for each in taken.stood
                        }
                        appended += 1
                held = whole
        assert (whole_instead, appended) == (read_whole, read_on)


def _again(projects: Path, read_before: Read) -> PublicationSchema:
    """The file grown by one more line of its last response, read from
    where `read_before` stood."""
    named = Transcript(
        projects,
        projects / support.FOLDER / f"{support.SESSION}.jsonl",
        support.SESSION,
    )
    last = read_before.publication.calls[-1].message_id
    _added(named, [assistant(120, last) | {"parentUuid": None}])
    return read(named, SETTINGS, read_before.carry).publication
