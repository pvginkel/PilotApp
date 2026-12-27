"""A transcript's file read from its boundary on (F152.15): the carry a reading leaves."""

from pathlib import Path

from pilot_collector import VERSION
from pilot_collector.carry import (
    ROOT,
    Fork,
    Lead,
    Left,
    Occurred,
    Open,
    Opening,
    Part,
    Prompted,
    Ran,
    Requested,
    Shape,
    Standing,
    digest,
)
from pilot_collector.reader import read
from tests import support
from tests.appended.support import SETTINGS, _ticks
from tests.reader.support import FORKED, LOOM, SPAWNING, _forked
from tests.reader.test_reader_parts import SCHEMAS
from tests.support import (
    AGENT,
    DIRECTORY,
    MANAGED,
    assistant,
    attached,
    boundary,
    chained,
    cost,
    expanded,
    filed,
    hooked,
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
    snapshot,
    summary,
    taken,
    typed,
    user,
)


class TestTheCarry:
    def test_it_stands_before_the_files_last_call(self, tmp_path: Path) -> None:
        lines = linked(
            [
                typed(0),
                requesting(4, "toolu_01", message_id="msg_01"),
                result(6, "toolu_01"),
                assistant(9, "msg_02", output=3),
                assistant(10, "msg_02", output=8),
            ]
        )
        named = filed(tmp_path, lines)

        carry = read(named, SETTINGS).carry

        status = named.path.stat()
        assert (carry.file_size, carry.collector) == (status.st_size, VERSION)
        assert (
            carry.file_modified_at == read(named, SETTINGS).publication.file_modified_at
        )
        assert carry.stands == Standing(
            byte=len(support.content(lines[:3])),
            calls=1,
            launches=0,
            prompts=1,
            compactions=0,
            link="line-3",
            leads=Lead(
                "msg_01",
                left=Left(
                    place=0,
                    completed_at=moment(4),
                    model="claude-opus-4-5",
                    effort=None,
                    version=support.VERSION,
                    cached=0,
                    hour=False,
                    shape=None,
                    sent=None,
                ),
            ),
            directory=DIRECTORY,
            environment=None,
            launch=Open(moment(0), support.VERSION, 1, moment(6)),
            prompt=Prompted(moment(0), "typed", len("Warp the loom.")),
            queue=(),
        )
        assert carry.end == digest(support.content(lines[3:]))

    def test_a_file_with_no_call_stands_at_its_start(self, tmp_path: Path) -> None:
        lines = [typed(0)]

        carry = read(filed(tmp_path, lines), SETTINGS).carry

        assert carry.stands == Standing()
        assert carry.end == digest(support.content(lines))

    def test_a_later_line_of_an_earlier_response_moves_no_boundary(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            assistant(4, "msg_01", output=1),
            assistant(5, "msg_02", output=1),
            assistant(6, "msg_01", output=9),
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert (stands.byte, stands.calls) == (len(support.content(lines[:2])), 1)

    def test_it_counts_the_launches_that_exited_and_names_the_one_open(
        self, tmp_path: Path
    ) -> None:
        later = {"version": "2.1.318"}
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            cost(),
            typed(60) | later,
            typed(61) | later,
            assistant(64, "msg_02") | later,
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert (stands.launches, stands.prompts) == (1, 3)
        assert stands.launch == Open(moment(60), "2.1.318", 2, moment(61))

    def test_no_launch_is_open_where_the_last_call_starts_one(
        self, tmp_path: Path
    ) -> None:
        lines = [typed(0), assistant(4, "msg_01"), cost(), assistant(64, "msg_02")]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert (stands.launches, stands.launch) == (1, None)

    def test_a_launch_that_named_no_version_and_exited_is_not_counted(
        self, tmp_path: Path
    ) -> None:
        lines = [
            queue("enqueue", 0),
            cost(),
            typed(60),
            assistant(64, "msg_01"),
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert (stands.launches, stands.launch) == (
            0,
            Open(moment(60), support.VERSION, 1, moment(60)),
        )

    def test_it_holds_the_open_launchs_end_and_the_plugins_it_named(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                expanded(1, None, support.plugin_body("dev", "0.10.92")),
                assistant(4, "msg_01"),
                assistant(9, "msg_02"),
                assistant(10, "msg_02"),
            ]
        )

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert stands.launch == Open(
            moment(0), support.VERSION, 1, moment(4), None, (("dev", "0.10.92"),)
        )

    def test_it_holds_where_the_lines_since_one_named_a_version_began(
        self, tmp_path: Path
    ) -> None:
        """A line from the boundary on that names another version starts a
        Launch from there."""
        lines = [
            typed(0),
            assistant(4, "msg_01"),
            queue("enqueue", 60, "Thread the heddles."),
            queue("dequeue", 60.2),
            assistant(64, "msg_02"),
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert stands.launch == Open(
            moment(0), support.VERSION, 1, moment(60.2), (moment(4), moment(60))
        )

    def test_the_plugins_the_launch_open_named_count_in_its_size(
        self, tmp_path: Path
    ) -> None:
        def size(*plugins: str) -> int:
            lines = [
                typed(0),
                *(
                    expanded(1, None, support.plugin_body(plugin, "0.3.1"))
                    for plugin in plugins
                ),
                assistant(4, "msg_01"),
            ]
            return read(filed(tmp_path, linked(lines)), SETTINGS).carry.size

        assert size("dev", "kubecoder") > size("dev") > size()

    def test_it_holds_the_prompts_waiting_in_the_queue(self, tmp_path: Path) -> None:
        lines = [
            typed(0),
            queue("enqueue", 2, "Thread the heddles."),
            queue("enqueue", 3, "Tie the treadles."),
            queue("remove", 3.5, "Tie the treadles."),
            assistant(4, "msg_01"),
            queue("enqueue", 5, "Wind the bobbins."),
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert stands.queue == ((digest(b"Thread the heddles."), moment(2)),)

    def test_it_holds_the_prompts_a_remove_took_out_that_none_claimed(
        self, tmp_path: Path
    ) -> None:
        lines = [
            typed(0),
            queue("enqueue", 2, "Thread the heddles."),
            queue("enqueue", 3, "Tie the treadles."),
            queue("remove", 3.5, "Tie the treadles."),
            queue("remove", 3.6, "Thread the heddles."),
            taken(3.7, "Thread the heddles."),
            assistant(4, "msg_01"),
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert (stands.queue, stands.removed) == (
            (),
            ((digest(b"Tie the treadles."), moment(3)),),
        )

    def test_a_sub_agents_thread_has_no_launch_open(self, tmp_path: Path) -> None:
        lines = [user(0), assistant(4, "msg_01"), assistant(9, "msg_02")]

        stands = read(filed(tmp_path, lines, AGENT), SETTINGS).carry.stands

        assert (stands.calls, stands.launches, stands.prompts) == (1, 0, 0)
        assert stands.launch is None

    def test_a_forks_thread_holds_the_call_that_started_it(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _forked(), AGENT)
        recorded(tmp_path, **FORKED)

        stands = read(named, SETTINGS).carry.stands

        assert stands.fork == Fork(SPAWNING, "msg_02", moment(9))
        assert stands.calls == 0

    def test_a_fork_with_no_call_of_its_own_stands_at_its_start(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _forked()[:-1], AGENT)
        recorded(tmp_path, **FORKED)

        stands = read(named, SETTINGS).carry.stands

        assert (stands.byte, stands.fork) == (0, Fork(SPAWNING, "msg_02", moment(9)))

    def test_a_fork_whose_file_holds_no_line_of_its_call_holds_the_call_alone(
        self, tmp_path: Path
    ) -> None:
        named = filed(tmp_path, _forked()[:3], AGENT)
        recorded(tmp_path, **FORKED)

        assert read(named, SETTINGS).carry.stands.fork == Fork(SPAWNING)

    def test_no_other_thread_holds_a_fork(self, tmp_path: Path) -> None:
        main = filed(tmp_path, linked([typed(0), assistant(4)]))
        agent = filed(tmp_path, _forked(), AGENT)
        recorded(tmp_path, **(FORKED | {"agentType": "general-purpose"}))

        assert read(main, SETTINGS).carry.stands.fork is None
        assert read(agent, SETTINGS).carry.stands.fork is None

    def test_it_holds_where_the_chain_leads_from_its_line_and_no_other_lines(
        self, tmp_path: Path
    ) -> None:
        """The Call the chain leads to and the compaction crossed on the
        way, however many lines and Calls lie before the boundary (D256)."""
        lines = [typed(0)]
        for place in range(1, 41):
            lines += [typed(10 * place), assistant(10 * place + 4, f"msg_{place:02}")]
        lines += [boundary(500), summary(499.7), assistant(510, "msg_41")]

        carry = read(filed(tmp_path, linked(lines)), SETTINGS).carry

        stands = carry.stands
        assert (stands.calls, stands.compactions) == (40, 1)
        assert (stands.link, stands.leads.call, stands.leads.compaction) == (
            "line-83",
            "msg_40",
            1,
        )
        few = read(filed(tmp_path, linked(lines[-5:], "lines")), SETTINGS).carry
        assert (few.stands.calls, few.stands.link) == (1, "lines-4")
        assert carry.size == few.size

    def test_a_chain_that_reaches_no_call_leads_nowhere(self, tmp_path: Path) -> None:
        lines = [typed(0), assistant(4, "msg_01")]

        stands = read(filed(tmp_path, linked(lines)), SETTINGS).carry.stands

        assert (stands.link, stands.leads) == ("line-1", ROOT)

    def test_it_holds_the_lines_named_before_it_that_the_file_holds_none_of_there(
        self, tmp_path: Path
    ) -> None:
        """A line of another file, and one written after the boundary's
        first: the chain leads from the carry's line as the lines before the
        boundary stand, nowhere, where the Call's own goes on through the
        line written late."""
        lines = linked([typed(0), assistant(4, "msg_01"), *_ticks(4), assistant(9)])
        lines[0]["parentUuid"] = "a-line-of-another-file"
        lines[-1]["message"]["id"] = "msg_02"
        late = [lines[at] for at in (0, 1, 2, 3, 5, 6, 4)]

        taken = read(filed(tmp_path, late), SETTINGS)

        stands = taken.carry.stands
        assert stands.byte == len(support.content(late[:5]))
        assert stands.awaited == ("a-line-of-another-file", "line-5")
        assert (stands.link, stands.leads) == ("line-6", ROOT)
        assert taken.publication.calls[-1].predecessor == "msg_01"

    def test_it_holds_no_line_written_early_whose_line_stands_before_it(
        self, tmp_path: Path
    ) -> None:
        lines = linked([typed(0), assistant(4, "msg_01"), *_ticks(2), assistant(9)])
        lines[-1]["message"]["id"] = "msg_02"
        early = [lines[at] for at in (0, 1, 3, 2, 4)]

        stands = read(filed(tmp_path, early), SETTINGS).carry.stands

        assert stands.awaited == ()
        assert (stands.link, stands.leads.call) == ("line-3", "msg_01")

    def test_it_holds_the_requests_written_since_the_last_one_a_call_named(
        self, tmp_path: Path
    ) -> None:
        """The boundary's Call's request among them, and one a later Call's
        lines name, written before the boundary."""
        lines = [
            typed(0),
            request(1, "request-1"),
            sent(assistant(4, "msg_01"), "request-1"),
            request(6, "request-2"),
            request(9.5, "request-3"),
            sent(assistant(9, "msg_02"), "request-2"),
            request(10, "request-4"),
        ]

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert stands.requests == (
            Requested("request-2", moment(6)),
            Requested("request-3", moment(9.5)),
        )

    def test_a_request_held_counts_in_its_size_with_its_id(
        self, tmp_path: Path
    ) -> None:
        def size(*requests: str) -> int:
            lines = [
                typed(0),
                assistant(4, "msg_01"),
                *(request(5, named) for named in requests),
                sent(assistant(9, "msg_02"), "request-1"),
            ]
            return read(filed(tmp_path, lines), SETTINGS).carry.size

        none, short, long = size(), size("request-1"), size("request-1-of-a-retry")

        assert long - short == len("-of-a-retry")
        assert short - none > len("request-1")

    def test_the_call_its_chain_leads_to_counts_in_its_size(
        self, tmp_path: Path
    ) -> None:
        short = [typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")]
        long = [typed(0), assistant(4, "msg_01" + "0" * 20), assistant(9, "msg_02")]

        sizes = [
            read(filed(tmp_path, linked(lines)), SETTINGS).carry.size
            for lines in (short, long)
        ]

        assert sizes[1] - sizes[0] == 20

    def test_it_holds_what_the_call_its_chain_leads_to_left_and_no_other_calls(
        self, tmp_path: Path
    ) -> None:
        """Its place and completion, its model, effort and version, what it
        left in the cache, and what its request sent (D256)."""
        lines = [typed(0)]
        for place in range(1, 41):
            lines += [typed(10 * place), assistant(10 * place + 4, f"msg_{place:02}")]
        lines += [
            typed(500),
            request(501, "request-41", shapeHash="a1", keep=80, tail=["x", "y"]),
            sent(
                assistant(504, "msg_41", cache_read=900, cache_write_1h=100)
                | {"effort": "high"},
                "request-41",
            ),
            typed(510),
            assistant(514, "msg_42"),
        ]

        stands = read(filed(tmp_path, linked(lines)), SETTINGS).carry.stands

        assert stands.leads.left == Left(
            place=40,
            completed_at=moment(504),
            model="claude-opus-4-5",
            effort="high",
            version=support.VERSION,
            cached=1_000,
            hour=True,
            shape="a1",
            sent=82,
        )

    def test_it_holds_the_events_before_the_first_call_and_none_after(
        self, tmp_path: Path
    ) -> None:
        first = read(
            filed(tmp_path, [typed(0), retried(1), assistant(4, "msg_01")]), SETTINGS
        ).carry.stands
        later = read(
            filed(
                tmp_path,
                [typed(0), assistant(2, "msg_01"), retried(3), assistant(4, "msg_02")],
            ),
            SETTINGS,
        ).carry.stands

        assert first.events == (Occurred("api_retry", moment(1), "529"),)
        assert later.events == ()

    def test_what_the_call_its_chain_leads_to_left_counts_in_its_size(
        self, tmp_path: Path
    ) -> None:
        def size(model: str) -> int:
            lines = [typed(0), assistant(4, "msg_01", model), assistant(9, "msg_02")]
            return read(filed(tmp_path, linked(lines)), SETTINGS).carry.size

        assert size("claude-opus-4-5-of-a-loom") - size("claude-opus-4-5") == len(
            "-of-a-loom"
        )

    def test_it_holds_the_latest_prompt_the_launch_open_received_with_its_runs(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                typed(0),
                assistant(4, "msg_01"),
                hooked(5, "tidy.sh", prevented=True),
                assistant(8, "msg_02"),
                hooked(9, "notes.sh", run="hooks-2"),
            ]
        )

        stands = read(filed(tmp_path, lines), SETTINGS).carry.stands

        assert stands.prompt == Prompted(
            moment(0),
            "typed",
            len("Warp the loom."),
            (Ran("tidy.sh", 10, False, True),),
        )

    def test_it_holds_no_prompt_where_the_launch_open_received_none(
        self, tmp_path: Path
    ) -> None:
        for resumed in ([], [chained("system", 28, subtype="turn_duration")]):
            lines = linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    cost(),
                    *resumed,
                    assistant(30, "msg_02"),
                ]
            )

            assert read(filed(tmp_path, lines), SETTINGS).carry.stands.prompt is None

    def test_the_latest_prompt_counts_in_its_size_with_its_runs(
        self, tmp_path: Path
    ) -> None:
        def size(*commands: str) -> int:
            summaries = [hooked(5, command) for command in commands]
            lines = linked(
                [typed(0), assistant(4, "msg_01"), *summaries, assistant(8, "msg_02")]
            )
            return read(filed(tmp_path, lines), SETTINGS).carry.size

        assert size("t.sh", "tidy.sh") > size("tidy.sh") > size()
        assert size("tidy.sh") - size() > len("tidy.sh")

    def test_a_line_awaited_counts_in_its_size_with_its_id(
        self, tmp_path: Path
    ) -> None:
        lines = linked([typed(0), assistant(4, "msg_01"), assistant(9, "msg_02")])

        sizes = [
            read(
                filed(tmp_path, [lines[0] | {"parentUuid": follows}, *lines[1:]]),
                SETTINGS,
            ).carry.size
            for follows in (None, "a-line", "a-line-of-another-file")
        ]

        assert sizes[2] - sizes[1] == len("-of-another-file")
        assert sizes[1] - sizes[0] > len("a-line")

    def test_it_holds_what_the_boundarys_call_carries_where_it_is_its_launchs_first(
        self, tmp_path: Path
    ) -> None:
        """What the lines before it record of its Context Parts, its
        requests with what their shape's line records they sent."""
        managed = "# Environment: cleo-loom-4b7d21"
        opening = [
            typed(0),
            instructions(0.1, loaded("Managed", managed)),
            snapshot(0.2, "You spin."),
            shaped(0.5, tools=(LOOM,)),
            request(1, shapeHash="shape-1"),
            sent(assistant(4, "msg_01"), "request-1"),
        ]

        first = read(filed(tmp_path, linked(opening)), SETTINGS).carry.stands
        later = read(
            filed(
                tmp_path,
                linked([*opening, request(6, "request-2", shapeHash="shape-1")])
                + [sent(assistant(9, "msg_02"), "request-2")],
            ),
            SETTINGS,
        ).carry.stands

        assert first.opening == Opening(
            Shape(len("You spin.")),
            ((MANAGED, len(managed)),),
            (len("Warp the loom."),),
        )
        assert first.requests == (
            Requested("request-1", moment(1), "shape-1", sends=Shape(10, SCHEMAS)),
        )
        assert later.opening is None
        assert later.requests == (Requested("request-2", moment(6), "shape-1"),)

    def test_a_sub_agents_thread_holds_what_its_first_call_carries(
        self, tmp_path: Path
    ) -> None:
        lines = linked([user(0, "Count the threads."), assistant(4, "msg_01")])

        stands = read(filed(tmp_path, lines, AGENT), SETTINGS).carry.stands

        assert stands.opening == Opening(prompts=(len("Count the threads."),))

    def test_what_the_boundarys_call_carries_counts_in_its_size_with_its_files(
        self, tmp_path: Path
    ) -> None:
        def size(path: str) -> int:
            lines = [
                typed(0),
                instructions(0.1, loaded("Project", "# Looms", path)),
                assistant(4, "msg_01"),
            ]
            return read(filed(tmp_path, linked(lines)), SETTINGS).carry.size

        assert size(f"{DIRECTORY}/looms/CLAUDE.md") - size(
            f"{DIRECTORY}/CLAUDE.md"
        ) == len("/looms")

    def test_it_holds_what_was_injected_before_the_boundarys_call(
        self, tmp_path: Path
    ) -> None:
        """What was injected before an earlier Call is that one's."""
        lines = [
            typed(0),
            attached(0.2, "date", "Today is a weaving day."),
            requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"}),
            result(5, "toolu_01", "Launching skill: loom:weave"),
            expanded(5.1),
            attached(5.2, "total_tokens_reminder", "Plenty left."),
            assistant(9, "msg_02"),
        ]

        held = read(filed(tmp_path, linked(lines)), SETTINGS).carry.stands
        none = read(
            filed(tmp_path, linked([*lines, assistant(14, "msg_03")])), SETTINGS
        ).carry.stands

        assert held.injected == (
            Part("skill_body", len(support.BODY), "loom:weave"),
            Part("reminder", len("Plenty left."), "total_tokens_reminder"),
        )
        assert none.injected == ()

    def test_what_was_injected_counts_in_its_size_with_its_names(
        self, tmp_path: Path
    ) -> None:
        def size(*kinds: str) -> int:
            lines = [
                typed(0),
                assistant(4, "msg_01"),
                *(attached(5, kind, "Plenty left.") for kind in kinds),
                assistant(9, "msg_02"),
            ]
            return read(filed(tmp_path, linked(lines)), SETTINGS).carry.size

        assert size("date") - size() > len("date")
        assert size("total_tokens_reminder") - size("date") == len(
            "total_tokens_reminder"
        ) - len("date")
