"""A transcript's file read into its whole publication: each rule of the reading of its events and its Calls' context parts, injected ones included, on a file built for it."""

import json
from pathlib import Path

import pytest
from pilot_collection.publication import PublicationSchema

from pilot_collector.reader import read
from tests import support
from tests.reader.support import (
    INTERRUPTED,
    LOOM,
    SETTINGS,
    _read,
    _sources,
    _tool_calls,
)
from tests.support import (
    AGENT,
    BODY,
    DIRECTORY,
    MANAGED,
    Line,
    assistant,
    attached,
    boundary,
    cost,
    erred,
    expanded,
    filed,
    hook_failed,
    instructions,
    interruption,
    invoked,
    linked,
    loaded,
    moment,
    nested,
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

SCHEMAS = len(json.dumps([LOOM], separators=(",", ":")))


"""The characters of that tool's schema as JSON."""


SPLIT = "__SYSTEM_PROMPT_DYNAMIC_BOUNDARY__"


"""The marker a snapshot's system prompt holds where Claude Code splits it."""


def _events(
    publication: PublicationSchema,
) -> list[list[tuple[str, bool, int, str | None]]]:
    """Each Call's Events: its kind, whether it is an error, its second and
    its detail."""
    return [
        [
            (
                event.kind,
                event.is_error,
                round((event.at - moment(0)).total_seconds()),
                event.detail,
            )
            for event in call.events
        ]
        for call in publication.calls
    ]


class TestEvents:
    def test_an_api_error_sent_again_is_a_retry_with_its_status(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            [
                typed(0),
                assistant(4, "msg_01"),
                retried(5),
                retried(6, None, attempt=2),
                assistant(9, "msg_02"),
            ],
        )

        assert _events(publication) == [
            [("api_retry", True, 5, "529"), ("api_retry", True, 6, None)],
            [],
        ]

    def test_a_request_that_failed_for_good_is_an_api_error_and_no_call(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path, [typed(0), assistant(4, "msg_01"), erred(5, 429), erred(6, None)]
        )

        assert [call.message_id for call in publication.calls] == ["msg_01"]
        assert _events(publication) == [
            [("api_error", True, 5, "429"), ("api_error", True, 6, None)]
        ]

    def test_a_response_the_person_interrupted_is_an_interrupt_and_no_prompt(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path, [typed(0), assistant(4, "msg_01"), interruption(5)]
        )

        assert _events(publication) == [[("interrupt", False, 5, None)]]
        assert _sources(publication) == ["typed"]

    def test_a_tool_call_the_person_interrupted_is_its_own_and_no_event(
        self, tmp_path: Path
    ) -> None:
        """An Event is stored only where nothing else records the
        occurrence (DB 79.6)."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                requesting(4),
                result(5, said=INTERRUPTED, error=True),
                user(
                    6, [{"type": "text", "text": "[Request interrupted by user] twice"}]
                ),
                user(7, "[Request interrupted by user]"),
            ],
        )

        assert _events(publication) == [[]]
        assert _tool_calls(publication)[0].interrupted

    def test_an_event_is_on_the_last_call_before_it_else_on_the_first(
        self, tmp_path: Path
    ) -> None:
        """Placed by the Calls' first lines, in the file's order."""
        publication = _read(
            tmp_path,
            [
                typed(0),
                retried(1),
                assistant(4, "msg_01", output=1),
                assistant(9, "msg_02"),
                assistant(10, "msg_01", output=3),
                interruption(11),
                erred(12),
            ],
        )

        assert _events(publication) == [
            [("api_retry", True, 1, "529")],
            [("interrupt", False, 11, None), ("api_error", True, 12, "529")],
        ]

    def test_a_sub_agents_events_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        named = filed(
            tmp_path,
            [user(0, "Count the threads."), assistant(4, "msg_01"), retried(5)],
            AGENT,
        )

        assert _events(read(named, SETTINGS).publication) == [
            [("api_retry", True, 5, "529")]
        ]


def _parts(publication: PublicationSchema) -> list[list[tuple[str, str | None, int]]]:
    """Each Call's Context Parts: its kind, its name and its characters."""
    return [
        [(part.kind, part.name, part.characters) for part in call.context_parts]
        for call in publication.calls
    ]


class TestContextParts:
    def test_a_launchs_first_call_carries_its_system_prompt_tools_files_and_prompt(
        self, tmp_path: Path
    ) -> None:
        managed = "# Environment: cleo-loom-4b7d21\n\nWarp before weft."
        project = "# Looms\n\nThread the heddles."
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    instructions(
                        0.1,
                        loaded("Managed", managed),
                        loaded("Project", project, f"{DIRECTORY}/CLAUDE.md"),
                    ),
                    shaped(0.5, system=("You weave.", " Slowly."), tools=(LOOM,)),
                    request(1, shapeHash="shape-1"),
                    sent(assistant(4, "msg_01"), "request-1"),
                    typed(6, "Weft now."),
                    request(7, "request-2", shapeHash="shape-1"),
                    sent(assistant(9, "msg_02"), "request-2"),
                ]
            ),
        )

        assert _parts(publication) == [
            [
                ("system_prompt", None, len("You weave. Slowly.")),
                ("tool_schemas", None, SCHEMAS),
                ("instruction_file", MANAGED, len(managed)),
                ("instruction_file", f"{DIRECTORY}/CLAUDE.md", len(project)),
                ("prompt", None, len("Warp the loom.")),
            ],
            [],
        ]

    def test_each_prompt_received_before_the_first_call_is_a_part(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            linked([typed(0), typed(1, "And the weft."), assistant(4, "msg_01")]),
        )

        assert _parts(publication) == [
            [("prompt", None, len("Warp the loom.")), ("prompt", None, 13)]
        ]

    def test_a_snapshot_gives_them_where_no_line_of_a_shape_does(
        self, tmp_path: Path
    ) -> None:
        """Its marker is no text a request sends; a newer snapshot records
        no tools."""
        older = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    snapshot(0.2, "You weave.", SPLIT, " Slowly.", tools=[LOOM]),
                    assistant(4, "msg_01"),
                ]
            ),
        )
        newer = _read(
            tmp_path,
            linked([typed(0), snapshot(0.2, "You weave."), assistant(4, "msg_01")]),
        )

        assert _parts(older)[0][:2] == [
            ("system_prompt", None, len("You weave. Slowly.")),
            ("tool_schemas", None, SCHEMAS),
        ]
        assert _parts(newer)[0][:2] == [
            ("system_prompt", None, len("You weave.")),
            ("prompt", None, len("Warp the loom.")),
        ]

    def test_the_shape_its_request_sent_is_read_before_a_snapshot(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    snapshot(0.2, "You weave, and you weave well.", tools=[]),
                    shaped(0.5, tools=(LOOM,)),
                    request(1, shapeHash="shape-1"),
                    sent(assistant(4, "msg_01"), "request-1"),
                ]
            ),
        )

        assert _parts(publication)[0][:2] == [
            ("system_prompt", None, len("You weave.")),
            ("tool_schemas", None, SCHEMAS),
        ]

    @pytest.mark.parametrize(
        ("snapshotted", "parts"),
        [
            (True, [("system_prompt", None, len("You spin."))]),
            (False, []),
        ],
        ids=["a snapshot", "none"],
    )
    def test_a_shape_the_file_holds_no_line_of_leaves_what_a_snapshot_records(
        self,
        snapshotted: bool,
        parts: list[tuple[str, str | None, int]],
        tmp_path: Path,
    ) -> None:
        lines = [
            typed(0),
            request(1, shapeHash="shape-9"),
            sent(assistant(4, "msg_01"), "request-1"),
        ]
        if snapshotted:
            lines.insert(1, snapshot(0.2, "You spin."))

        publication = _read(tmp_path, linked(lines))

        assert _parts(publication) == [
            [*parts, ("prompt", None, len("Warp the loom."))]
        ]

    def test_a_shape_that_sends_neither_is_no_part(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    shaped(0.5, system=()),
                    request(1, shapeHash="shape-1"),
                    sent(assistant(4, "msg_01"), "request-1"),
                ]
            ),
        )

        assert _parts(publication) == [[("prompt", None, len("Warp the loom."))]]

    def test_a_later_launchs_first_call_carries_everything_again(
        self, tmp_path: Path
    ) -> None:
        """A resumed process names a shape an earlier one's lines record, and
        writes no snapshot."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    snapshot(0.2, "You weave."),
                    shaped(0.5, tools=(LOOM,)),
                    request(1, shapeHash="shape-1"),
                    sent(assistant(4, "msg_01"), "request-1"),
                    cost(),
                    typed(20, "Weft now."),
                    request(21, "request-2", shapeHash="shape-1"),
                    sent(assistant(24, "msg_02"), "request-2"),
                    typed(30, "And again."),
                    assistant(34, "msg_03"),
                ]
            ),
        )

        opened = [("system_prompt", None, 10), ("tool_schemas", None, SCHEMAS)]
        assert _parts(publication) == [
            [*opened, ("prompt", None, len("Warp the loom."))],
            [*opened, ("prompt", None, len("Weft now."))],
            [],
        ]

    def test_an_older_first_call_carries_its_prompt_alone(self, tmp_path: Path) -> None:
        """Before Claude Code 2.1.261 no line records the system prompt, the
        tools or the instruction files."""
        publication = _read(tmp_path, [typed(0), assistant(4, "msg_01")])

        assert _parts(publication) == [[("prompt", None, len("Warp the loom."))]]

    def test_a_sub_agents_first_call_carries_its_task_and_no_meta_line(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                user(0, "Count the threads."),
                user(0.1, "Caveat: the loom's own commands ran below.")
                | {"isMeta": True},
                instructions(
                    0.2, loaded("Project", "# Looms", f"{DIRECTORY}/CLAUDE.md")
                ),
                shaped(0.5, tools=(LOOM,)) | {"agentId": AGENT},
                request(1, shapeHash="shape-1") | {"agentId": AGENT},
                sent(assistant(4, "msg_01"), "request-1"),
                user(5, "Count them again."),
                assistant(8, "msg_02"),
            ]
        )

        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert _parts(publication) == [
            [
                ("system_prompt", None, 10),
                ("tool_schemas", None, SCHEMAS),
                ("instruction_file", f"{DIRECTORY}/CLAUDE.md", 7),
                ("prompt", None, len("Count the threads.")),
            ],
            [],
        ]


LOOMS = f"{DIRECTORY}/looms/CLAUDE.md"


"""An instruction file of a folder below the working directory."""


class TestInjectedParts:
    def test_a_later_call_carries_what_was_injected_before_its_first_line(
        self, tmp_path: Path
    ) -> None:
        """A skill's body, a reminder and an instruction file loaded under
        way, in the file's order; a later Prompt is none."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"}),
                    result(5, "toolu_01", "Launching skill: loom:weave"),
                    expanded(5.1),
                    attached(5.2, "date", "Today is a weaving day."),
                    nested(5.3, LOOMS, "# Looms\n\nWarp first."),
                    assistant(9, "msg_02"),
                    attached(9.5, "total_tokens_reminder", "Plenty left."),
                    typed(10, "Weft now."),
                    assistant(14, "msg_03"),
                ]
            ),
        )

        assert _parts(publication) == [
            [("prompt", None, len("Warp the loom."))],
            [
                ("skill_body", "loom:weave", len(BODY)),
                ("reminder", "date", len("Today is a weaving day.")),
                ("instruction_file", LOOMS, len("# Looms\n\nWarp first.")),
            ],
            [("reminder", "total_tokens_reminder", len("Plenty left."))],
        ]
        assert len(_sources(publication)) == 2

    def test_a_launchs_first_call_carries_the_attachments_shown_before_it(
        self, tmp_path: Path
    ) -> None:
        """After its instruction files and before its Prompts: the
        attachment that lists the files is no reminder."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    instructions(
                        0.1, loaded("Project", "# Looms", f"{DIRECTORY}/CLAUDE.md")
                    ),
                    attached(0.2, "skill_listing", "- loom:weave: Weave a row."),
                    attached(0.3, "date", "Today is a weaving day."),
                    assistant(4, "msg_01"),
                ]
            ),
        )

        assert _parts(publication) == [
            [
                ("instruction_file", f"{DIRECTORY}/CLAUDE.md", 7),
                ("reminder", "skill_listing", len("- loom:weave: Weave a row.")),
                ("reminder", "date", len("Today is a weaving day.")),
                ("prompt", None, len("Warp the loom.")),
            ]
        ]

    def test_a_reminder_is_as_long_as_all_the_text_it_was_shown(
        self, tmp_path: Path
    ) -> None:
        shown = attached(0.2, "file", "Called Read.") | {
            "rendered": [{"content": "Called Read."}, {"content": "Warp first."}]
        }

        publication = _read(tmp_path, linked([typed(0), shown, assistant(4)]))

        assert _parts(publication)[0][0] == ("reminder", "file", 23)

    @pytest.mark.parametrize(
        "line",
        [
            attached(5, "date"),
            attached(5, "deferred_tools_record", tools=["Weave"]),
            attached(5, "date", "Today is a weaving day.") | {"rendered": []},
            hook_failed(5, "guard.sh"),
            taken(5, "And the weft.") | {"rendered": [{"content": "And the weft."}]},
        ],
        ids=[
            "an older version's",
            "one never shown",
            "one shown nothing",
            "a hook's error",
            "a message taken mid-run",
        ],
    )
    def test_an_attachment_shown_nothing_or_a_message_is_no_part(
        self, line: Line, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01"), line, assistant(9, "msg_02")]),
        )

        assert _parts(publication)[1] == []

    def test_each_skill_shown_again_is_a_body_of_its_own(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    boundary(5),
                    summary(4.7),
                    invoked(5.1, ("loom:weave", "Weave tight."), ("loom:dye", "Dye.")),
                    assistant(9, "msg_02"),
                ]
            ),
        )

        assert _parts(publication)[1] == [
            (
                "compact_summary",
                None,
                len("The loom so far: warped, not yet threaded."),
            ),
            ("skill_body", "loom:weave", len("Weave tight.")),
            ("skill_body", "loom:dye", len("Dye.")),
        ]

    @pytest.mark.parametrize(
        ("source", "skill"),
        [
            ("toolu_01", "loom:weave"),
            (None, None),
            ("toolu_99", None),
            ("toolu_02", None),
        ],
        ids=[
            "its Skill call's",
            "a typed command's",
            "a call of no line",
            "another tool's call",
        ],
    )
    def test_a_skills_body_is_named_by_the_skill_its_call_asked_for(
        self, source: str | None, skill: str | None, tmp_path: Path
    ) -> None:
        asked = requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"})
        asked["message"]["content"].append(
            {
                "type": "tool_use",
                "id": "toolu_02",
                "name": "Bash",
                "input": {"command": "ls looms"},
            }
        )
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    asked,
                    result(5, "toolu_01", "Launching skill: loom:weave"),
                    result(5, "toolu_02"),
                    expanded(5.1, source),
                    assistant(9, "msg_02"),
                ]
            ),
        )

        assert _parts(publication)[1] == [("skill_body", skill, len(BODY))]

    @pytest.mark.parametrize(
        "said",
        [
            "# Weave\n\nWeave tight.",
            "Skill /loom:weave is already loaded above; instructions unchanged.",
        ],
        ids=["a command's body", "a skill loaded before"],
    )
    def test_what_a_skill_call_expanded_is_its_body_whatever_it_opens_with(
        self, said: str, tmp_path: Path
    ) -> None:
        body = user(5.1, [support.words(said)]) | {
            "isMeta": True,
            "sourceToolUseID": "toolu_01",
        }
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"}),
                    result(5, "toolu_01", "Launching skill: loom:weave"),
                    body,
                    assistant(9, "msg_02"),
                ]
            ),
        )

        assert _parts(publication)[1] == [("skill_body", "loom:weave", len(said))]

    @pytest.mark.parametrize(
        "mode", ["task-notification", None], ids=["a task's notice", "a message"]
    )
    def test_a_message_a_sub_agent_takes_mid_run_is_a_reminder(
        self, mode: str | None, tmp_path: Path
    ) -> None:
        """A sub-agent's thread holds no Prompt to count it."""
        said = "And the weft."
        given = {} if mode is None else {"commandMode": mode}
        lines = linked(
            [
                user(0, "Count the threads."),
                assistant(4, "msg_01"),
                attached(5, "queued_command", said, prompt=said, **given),
                assistant(9, "msg_02"),
            ]
        )

        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert _parts(publication)[1] == [("reminder", "queued_command", len(said))]

    def test_a_meta_line_that_is_no_skills_body_is_no_part(
        self, tmp_path: Path
    ) -> None:
        caveat = user(5, "Caveat: the loom's own commands ran below.") | {
            "isMeta": True
        }

        publication = _read(
            tmp_path,
            linked([typed(0), assistant(4, "msg_01"), caveat, assistant(9, "msg_02")]),
        )

        assert _parts(publication)[1] == []

    def test_a_compactions_summary_is_the_next_calls(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path,
            linked(
                [typed(0), assistant(4, "msg_01"), boundary(30), summary(29.7)]
                + [assistant(40, "msg_02")]
            ),
        )

        assert _parts(publication)[1] == [
            ("compact_summary", None, len("The loom so far: warped, not yet threaded."))
        ]

    def test_a_later_instructions_attachment_is_its_files(self, tmp_path: Path) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    instructions(5, loaded("Project", "# Looms", LOOMS)),
                    assistant(9, "msg_02"),
                ]
            ),
        )

        assert _parts(publication)[1] == [("instruction_file", LOOMS, 7)]

    def test_what_was_injected_between_a_calls_lines_is_the_next_calls(
        self, tmp_path: Path
    ) -> None:
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01", output=1),
                    attached(4.5, "date", "Today is a weaving day."),
                    assistant(5, "msg_01", output=3),
                    assistant(9, "msg_02"),
                ]
            ),
        )

        assert _parts(publication) == [
            [("prompt", None, len("Warp the loom."))],
            [("reminder", "date", len("Today is a weaving day."))],
        ]

    def test_what_was_injected_before_a_launch_is_no_part_of_it(
        self, tmp_path: Path
    ) -> None:
        """A process that exits sends no request after its last Call."""
        publication = _read(
            tmp_path,
            linked(
                [
                    typed(0),
                    assistant(4, "msg_01"),
                    attached(5, "date", "Today is a weaving day."),
                    cost(),
                    typed(20, "Weft now."),
                    assistant(24, "msg_02"),
                ]
            ),
        )

        assert _parts(publication) == [
            [("prompt", None, len("Warp the loom."))],
            [("prompt", None, len("Weft now."))],
        ]

    def test_a_sub_agents_injected_parts_are_read_as_a_main_threads(
        self, tmp_path: Path
    ) -> None:
        lines = linked(
            [
                user(0, "Count the threads."),
                attached(0.2, "date", "Today is a weaving day."),
                requesting(4, "toolu_01", "Skill", {"skill": "loom:weave"}),
                result(5, "toolu_01", "Launching skill: loom:weave"),
                expanded(5.1),
                assistant(9, "msg_02"),
            ]
        )

        publication = read(filed(tmp_path, lines, AGENT), SETTINGS).publication

        assert _parts(publication) == [
            [
                ("reminder", "date", len("Today is a weaving day.")),
                ("prompt", None, len("Count the threads.")),
            ],
            [("skill_body", "loom:weave", len(BODY))],
        ]
