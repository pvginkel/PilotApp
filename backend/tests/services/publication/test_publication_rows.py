"""The rule that protects the most: a publication writes only the rows that
differ, and a row keeps its identity wherever the call names the same fact
again (`TestRepublished`). The rows a replay at rest writes are logged
(`TestReplayedAtRest`; F152.16, decision 81 point 2)."""

import logging
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema
from sqlalchemy import select
from sqlalchemy.event import listen, remove
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Call,
    Compaction,
    ComponentVersion,
    ContextPart,
    Environment,
    Event,
    HookRun,
    Launch,
    LaunchComponent,
    Prompt,
    Repository,
    ToolCall,
    Transcript,
)
from app.services.publication_service import PublicationService
from tests.services.publication.support import (
    CLAUDE_CODE,
    LOGGER,
    _at,
    _at_time,
    _calls,
    _camp,
    _count,
    _first_launch,
    _grown,
    _ids,
    _ran,
    _second_launch,
    _tool_call_id,
)
from tests.support import transcripts
from tests.support.database import Written, writes
from tests.support.publications import (
    appended,
    call,
    compaction,
    context_part,
    event,
    hook_run,
    launch,
    prompt,
    sub_agent,
    tool_call,
    whole,
)
from tests.support.transcripts import CAMP, OTHER, STARTED, SUB_AGENT
from tests.support.turns import turn_at

_FACTS = (
    Launch,
    LaunchComponent,
    Prompt,
    HookRun,
    Compaction,
    Call,
    ToolCall,
    Event,
    ContextPart,
)


"""The entities whose rows a publication writes under its Transcript."""


class TestRepublished:
    """A transcript published again: only the rows that differ are written,
    and a row the call names again keeps its identity."""

    def test_an_unchanged_transcript_writes_its_own_row_alone(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp(repository="RecipeBox", environment="env-9c41"))
        ids = _ids(session)

        with writes(session) as wrote:
            publications.publish(_camp(repository="RecipeBox", environment="env-9c41"))

        assert wrote == {"transcripts": Written(updated=1)}
        assert _ids(session) == ids

    @pytest.mark.parametrize("again", [_camp, _grown], ids=["whole", "appended"])
    def test_no_row_it_holds_is_loaded_to_be_compared(
        self,
        session: DbSession,
        publications: PublicationService,
        again: Any,
    ) -> None:
        """A call with no labelling: what Pilot holds of the transcript is
        compared with the call in the statements that write it."""
        publications.publish(_camp())
        loaded: list[str] = []

        def load(_session: DbSession, row: Any) -> None:
            if isinstance(row, _FACTS):
                loaded.append(type(row).__tablename__)

        listen(session, "loaded_as_persistent", load)
        try:
            publications.publish(again())
        finally:
            remove(session, "loaded_as_persistent", load)

        assert loaded == []

    def test_a_call_whose_tokens_differ_is_priced_again(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        calls = _calls()
        calls[3]["tokens"] = {"input": 2_000, "output": 400}

        with writes(session) as wrote:
            publications.publish(_camp(calls=calls))

        assert wrote == {
            "transcripts": Written(updated=1),
            "calls": Written(updated=1),
        }
        assert session.execute(
            select(Call.context_tokens, Call.cost).where(Call.position == 4)
        ).all() == [(2_000, Decimal("0.02"))]

    def test_new_calls_are_the_rows_written(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        grown = [
            *_calls(),
            call(5, prompt=3, predecessor="msg_0004"),
            call(6, prompt=3, predecessor="msg_0005"),
        ]

        with writes(session) as wrote:
            publications.publish(_camp(calls=grown, file_size=61_000))

        assert wrote == {
            "transcripts": Written(updated=1),
            "calls": Written(inserted=2),
        }
        after = _ids(session)
        assert after["calls"][:4] == ids["calls"]
        assert session.execute(
            select(Call.position, Call.predecessor_id)
            .where(Call.position > 4)
            .order_by(Call.position)
        ).all() == [(5, after["calls"][3]), (6, after["calls"][4])]

    def test_what_a_new_call_did_is_written_with_it(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        grown = [
            *_calls(),
            call(
                5,
                prompt=3,
                predecessor="msg_0004",
                tool_calls=[tool_call(6)],
                events=[event(at=_at(13))],
                context_parts=[context_part(kind="reminder", characters=310)],
            ),
        ]

        with writes(session) as wrote:
            publications.publish(_camp(calls=grown, file_size=61_000))

        assert wrote == {
            "transcripts": Written(updated=1),
            "calls": Written(inserted=1),
            "tool_calls": Written(inserted=1),
            "events": Written(inserted=1),
            "context_parts": Written(inserted=1),
            "context_part_kinds": Written(inserted=1),
        }
        after = _ids(session)
        for table in ("tool_calls", "events", "context_parts"):
            assert after[table][:-1] == ids[table]
        new = after["calls"][-1]
        assert (
            session.scalars(
                select(ToolCall.call_id).where(ToolCall.tool_use_id == "toolu_0006")
            ).one()
            == new
        )
        assert (
            session.scalars(
                select(Event.call_id).where(Event.id == after["events"][-1])
            ).one()
            == new
        )
        assert session.execute(
            select(ContextPart.call_id, ContextPart.kind_code).where(
                ContextPart.id == after["context_parts"][-1]
            )
        ).one() == (new, "reminder")

    def test_what_a_held_call_did_since_is_written_after_what_it_held(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        calls = _calls()
        calls[1]["tool_calls"].append(tool_call(6))
        calls[1]["events"].append(
            event(kind="api_retry", is_error=False, at=_at(3), detail=None)
        )
        calls[0]["context_parts"].append(context_part(kind="reminder", characters=310))

        with writes(session) as wrote:
            publications.publish(_camp(calls=calls))

        assert wrote == {
            "transcripts": Written(updated=1),
            "tool_calls": Written(inserted=1),
            "events": Written(inserted=1),
            "context_parts": Written(inserted=1),
            "context_part_kinds": Written(inserted=1),
        }
        after = _ids(session)
        for table in ("tool_calls", "events", "context_parts"):
            assert after[table][:-1] == ids[table]
        assert session.execute(
            select(Event.kind_code, Event.at)
            .join(Call, Call.id == Event.call_id)
            .where(Call.position == 2)
            .order_by(Event.id)
        ).all() == [
            ("api_error", STARTED + timedelta(minutes=2, seconds=11)),
            ("api_retry", STARTED + timedelta(minutes=2, seconds=19)),
            ("api_retry", STARTED + timedelta(minutes=3)),
        ]

    def test_a_tool_call_that_returned_since_is_the_row_written(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        calls = _calls()
        calls[3]["tool_calls"][0] |= {
            "returned_at": _at(12),
            "interrupted": False,
            "result_characters": 512,
        }

        with writes(session) as wrote:
            publications.publish(_camp(calls=calls))

        assert wrote == {
            "transcripts": Written(updated=1),
            "tool_calls": Written(updated=1),
        }
        assert _ids(session) == ids
        assert session.execute(
            select(
                ToolCall.returned_at, ToolCall.interrupted, ToolCall.result_characters
            ).where(ToolCall.tool_use_id == "toolu_0005")
        ).one() == (STARTED + timedelta(minutes=12), False, 512)

    def test_an_event_and_a_context_part_whose_facts_differ_are_written_in_place(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        calls = _calls()
        calls[1]["events"][1]["detail"] = "second try"
        calls[0]["context_parts"][1]["characters"] = 46_000

        with writes(session) as wrote:
            publications.publish(_camp(calls=calls))

        assert wrote == {
            "transcripts": Written(updated=1),
            "events": Written(updated=1),
            "context_parts": Written(updated=1),
        }
        assert _ids(session) == ids
        assert session.execute(
            select(Event.kind_code, Event.detail).where(Event.id == ids["events"][1])
        ).one() == ("api_retry", "second try")
        assert session.execute(
            select(ContextPart.kind_code, ContextPart.characters).where(
                ContextPart.id == ids["context_parts"][1]
            )
        ).one() == ("tool_schemas", 46_000)

    def test_a_tool_call_is_found_again_by_its_tool_use_id_under_another_call(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        held = _tool_call_id(session, "toolu_0001")
        calls = _calls()
        calls[1]["tool_calls"].append(calls[0]["tool_calls"].pop())

        with writes(session) as wrote:
            publications.publish(_camp(calls=calls))

        assert wrote == {
            "transcripts": Written(updated=1),
            "tool_calls": Written(updated=1),
        }
        assert session.execute(
            select(ToolCall.id, Call.position)
            .join(Call, Call.id == ToolCall.call_id)
            .where(ToolCall.tool_use_id == "toolu_0001")
        ).one() == (held, 2)

    def test_two_conversations_tool_calls_of_one_name_are_two_tool_calls(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        publications.publish(_camp(session_id=OTHER))

        assert _count(session, ToolCall) == 12

    def test_a_call_whose_facts_differ_is_the_row_written(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        calls = _calls()
        calls[3] |= {"stop_reason": "refusal", "tokens": {"output": 12}}

        with writes(session) as wrote:
            publications.publish(_camp(calls=calls))

        assert wrote == {
            "transcripts": Written(updated=1),
            "calls": Written(updated=1),
            "stop_reasons": Written(inserted=1),
        }
        assert _ids(session) == ids
        assert session.execute(
            select(Call.stop_reason_code, Call.input_tokens, Call.output_tokens).where(
                Call.position == 4
            )
        ).one() == ("refusal", 0, 12)

    def test_each_row_whose_facts_differ_is_written_in_its_place(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        first = _first_launch()
        first["prompts"][1]["characters"] = 90
        first["prompts"][0]["hook_runs"][1]["failed"] = True

        with writes(session) as wrote:
            publications.publish(
                _camp(
                    launches=[first, _second_launch(ended_at=_at(14))],
                    compactions=[compaction(tokens_after=20_000, duration_ms=5_200)],
                )
            )

        assert wrote == {
            "transcripts": Written(updated=1),
            "launches": Written(updated=1),
            "prompts": Written(updated=1),
            "hook_runs": Written(updated=1),
            "compactions": Written(updated=1),
        }
        assert _ids(session) == ids
        assert session.execute(select(Launch.ended_at).order_by(Launch.id)).all() == [
            (STARTED + timedelta(minutes=9),),
            (STARTED + timedelta(minutes=14),),
        ]
        assert session.scalars(select(Prompt.characters).order_by(Prompt.id)).all() == [
            212,
            90,
            31,
        ]
        assert session.scalars(select(HookRun.failed).order_by(HookRun.id)).all() == [
            False,
            True,
        ]
        assert session.scalars(select(Compaction.tokens_after)).one() == 20_000

    def test_a_launch_begun_since_is_written_after_the_held_ones(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        ids = _ids(session)
        third = launch(
            started_at=_at(20),
            prompts=[prompt(received_at=_at(20), hook_runs=[hook_run()])],
        )

        with writes(session) as wrote:
            publications.publish(
                _camp(
                    launches=[_first_launch(), _second_launch(ended_at=_at(14)), third],
                    calls=[*_calls(), call(21, prompt=4, predecessor="msg_0004")],
                )
            )

        assert wrote == {
            "transcripts": Written(updated=1),
            "launches": Written(inserted=1, updated=1),
            "launch_components": Written(inserted=1),
            "prompts": Written(inserted=1),
            "hook_runs": Written(inserted=1),
            "calls": Written(inserted=1),
        }
        after = _ids(session)
        assert after["launches"][:2] == ids["launches"]
        assert session.execute(
            select(Prompt.launch_id, Call.position)
            .join(Call, Call.prompt_id == Prompt.id)
            .where(Prompt.id == after["prompts"][3])
        ).all() == [(after["launches"][2], 5)]

    def test_a_launch_named_under_another_version_takes_it(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        newer = {"component": "plugin:dev", "version": "0.10.56"}

        with writes(session) as wrote:
            publications.publish(
                _camp(
                    launches=[
                        _first_launch(),
                        _second_launch(components=[CLAUDE_CODE, newer]),
                    ]
                )
            )

        assert wrote == {
            "transcripts": Written(updated=1),
            "component_versions": Written(inserted=1),
            "launch_components": Written(updated=1),
        }
        second = session.scalars(select(Launch.id).order_by(Launch.id)).all()[1]
        assert session.execute(
            select(ComponentVersion.component_code, ComponentVersion.version)
            .join(
                LaunchComponent,
                LaunchComponent.component_version_id == ComponentVersion.id,
            )
            .where(LaunchComponent.launch_id == second)
            .order_by(ComponentVersion.component_code)
        ).all() == [("claude-code", "2.1.317"), ("plugin:dev", "0.10.56")]

    def test_a_file_that_grew_is_held_at_its_new_size_replayed_whole(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """DB 605: `replayed_size` is `file_size` after a whole publication."""
        first = publications.publish(_camp())

        thread = publications.publish(
            _camp(
                file_size=61_000,
                file_modified_at=_at(30),
                collector={"version": "1.1.0"},
            )
        )

        assert thread.id == first.id
        assert session.execute(
            select(
                Transcript.file_size,
                Transcript.replayed_size,
                Transcript.file_modified_at,
                ComponentVersion.version,
            ).join(ComponentVersion, ComponentVersion.id == Transcript.read_under_id)
        ).all() == [(61_000, 61_000, STARTED + timedelta(minutes=30), "1.1.0")]

    def test_the_transcripts_own_facts_follow_the_call(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp(repository="RecipeBox", environment="env-9c41"))

        thread = publications.publish(
            _camp(working_directory="/work/BikeLog", repository="BikeLog")
        )

        assert session.execute(
            select(
                Transcript.working_directory,
                Repository.name,
                Transcript.environment_id,
            ).join(Repository, Repository.id == Transcript.repository_id)
        ).all() == [("/work/BikeLog", "BikeLog", None)]
        assert thread.environment_id is None
        assert _count(session, Environment) == 1
        assert _count(session, Repository) == 2

    def test_a_version_takes_the_release_time_a_later_call_gives(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        released = CLAUDE_CODE | {"released_at": _at(-90)}

        publications.publish(
            _camp(
                launches=[
                    _first_launch(),
                    _second_launch(
                        components=[
                            released,
                            {"component": "plugin:dev", "version": "0.10.53"},
                        ]
                    ),
                ]
            )
        )
        publications.publish(_camp())

        assert session.scalars(
            select(ComponentVersion.released_at).where(
                ComponentVersion.component_code == "claude-code"
            )
        ).one() == STARTED - timedelta(minutes=90)

    def test_a_call_is_found_again_by_its_message_id_wherever_it_stood(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The held Call moves down, behind one the file now has before it,
        which it names as its predecessor."""
        collector = transcripts.component_version(session)
        thread = transcripts.transcript(session, collector)
        held = transcripts.call(session, thread, 1, message_id="msg_0002")

        publications.publish(whole(calls=[call(1), call(2, predecessor="msg_0001")]))

        before = session.scalars(select(Call.id).where(Call.position == 1)).one()
        assert session.execute(
            select(Call.id, Call.message_id, Call.predecessor_id).where(
                Call.position == 2
            )
        ).one() == (held.id, "msg_0002", before)
        assert _count(session, Transcript) == 1


class TestReplayedAtRest:
    """A whole publication of the file Pilot holds, part of it taken in
    appended calls: the replay at rest. A row it writes is one the appended
    calls left other than the file read whole gives, and is logged with its
    Transcript and how much of the file was taken in parts (F152.16;
    decision 81 point 2)."""

    FIFTH = call(5, prompt=3, predecessor="msg_0004")

    def _replay(self, **overrides: Any) -> PublicationSchema:
        """The grown file, whole: as `_grown` left Pilot holding it."""
        values: dict[str, Any] = {
            "file_size": 61_000,
            "file_modified_at": _at(30),
            "calls": [*_calls(), self.FIFTH],
        }
        return _camp(**values | overrides)

    def _logged(self, caplog: pytest.LogCaptureFixture) -> list[str]:
        return [
            record.getMessage() for record in caplog.records if record.name == LOGGER
        ]

    def test_one_that_finds_the_file_as_pilot_holds_it_logs_nothing(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        publications.publish(_camp())
        publications.publish(_grown())

        with caplog.at_level(logging.DEBUG, LOGGER), writes(session) as wrote:
            publications.publish(self._replay())

        assert wrote == {"transcripts": Written(updated=1)}
        assert self._logged(caplog) == []
        assert session.execute(
            select(Transcript.file_size, Transcript.replayed_size)
        ).one() == (61_000, 61_000)

    def test_a_row_it_changes_is_logged_with_its_transcript(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The appended call left the fifth Call's tokens and the fourth's
        Tool Call other than the file has them."""
        publications.publish(_camp())
        left = call(5, prompt=3, predecessor="msg_0004", tokens={"output": 12})
        fourth = _calls()[3] | {
            "tool_calls": [tool_call(5, interrupted=True, result_characters=7)]
        }
        publications.publish(_grown(calls=[fourth, left]))

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(self._replay())

        assert self._logged(caplog) == [
            f"The replay at rest of transcript {CAMP}, 12888 of its 61000 bytes"
            " taken in parts, wrote rows that differ from what Pilot held:"
            " calls 1, tool_calls 1"
        ]
        assert (
            session.scalars(
                select(Call.output_tokens).where(Call.message_id == "msg_0005")
            ).one()
            == 2_870
        )

    def test_a_row_it_adds_and_one_it_removes_are_logged_too(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The appended calls left a sixth Call the file does not have, and
        the second Launch without the Prompt it received last."""
        publications.publish(_camp())
        sixth = call(6, prompt=3, predecessor="msg_0005")
        publications.publish(_grown(calls=[_calls()[3], self.FIFTH, sixth]))
        later = prompt(received_at=_at(15), characters=64)

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(
                self._replay(
                    launches=[
                        _first_launch(),
                        _second_launch(
                            prompts=[prompt(received_at=_at(10), characters=31), later]
                        ),
                    ]
                )
            )

        assert self._logged(caplog) == [
            f"Transcript {CAMP} no longer has 1 of the calls Pilot held",
            f"The replay at rest of transcript {CAMP}, 12888 of its 61000 bytes"
            " taken in parts, wrote rows that differ from what Pilot held:"
            " calls 1, prompts 1",
        ]

    def test_a_component_it_removes_is_logged_too(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The appended call left the second Launch with the plugin the file
        read whole does not name for it."""
        publications.publish(_camp())
        publications.publish(_grown())

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(
                self._replay(
                    launches=[_first_launch(), _second_launch(components=[CLAUDE_CODE])]
                )
            )

        assert self._logged(caplog) == [
            f"The replay at rest of transcript {CAMP}, 12888 of its 61000 bytes"
            " taken in parts, wrote rows that differ from what Pilot held:"
            " launch_components 1"
        ]
        assert _count(session, LaunchComponent) == 3

    def test_a_sub_agents_is_logged_with_its_thread(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        publications.publish(sub_agent(calls=[call(1)]))
        publications.publish(
            appended(
                agent_id=SUB_AGENT,
                call=2,
                calls=[call(2, predecessor="msg_0001", effort="low")],
            )
        )

        with caplog.at_level(logging.WARNING, LOGGER):
            publications.publish(
                sub_agent(
                    file_size=61_000,
                    file_modified_at=_at(30),
                    calls=[call(1), call(2, predecessor="msg_0001", effort="high")],
                )
            )

        assert self._logged(caplog) == [
            f"The replay at rest of transcript {CAMP}/{SUB_AGENT}, 12888 of its"
            " 61000 bytes taken in parts, wrote rows that differ from what Pilot"
            " held: calls 1"
        ]

    @pytest.mark.parametrize(
        "other",
        [
            {"file_size": 70_000},
            {"file_modified_at": _at(31)},
            {"collector": {"version": "1.1.0"}},
        ],
        ids=["another size", "another time", "another collector's version"],
    )
    def test_a_whole_call_of_another_file_or_reader_than_pilot_holds_is_none(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
        other: dict[str, Any],
    ) -> None:
        """A file that changed, or one read anew, gives rows that say
        nothing of the appended calls."""
        publications.publish(_camp())
        publications.publish(_grown())
        changed = call(5, prompt=3, predecessor="msg_0004", effort="max")

        with caplog.at_level(logging.DEBUG, LOGGER):
            publications.publish(self._replay(calls=[*_calls(), changed], **other))

        assert self._logged(caplog) == []
        assert (
            session.scalars(
                select(Call.effort).where(Call.message_id == "msg_0005")
            ).one()
            == "max"
        )

    def test_a_whole_call_of_a_transcript_taken_whole_is_none(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        publications.publish(_camp())
        calls = _calls()
        calls[3]["effort"] = "max"

        with caplog.at_level(logging.DEBUG, LOGGER):
            publications.publish(_camp(calls=calls))

        assert self._logged(caplog) == []

    def test_the_replay_is_over_once_it_was_taken(
        self,
        session: DbSession,
        publications: PublicationService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A whole call after it finds `replayed_size` at the file's size."""
        publications.publish(_camp())
        publications.publish(_grown())
        publications.publish(self._replay())
        changed = call(5, prompt=3, predecessor="msg_0004", effort="max")

        with caplog.at_level(logging.DEBUG, LOGGER):
            publications.publish(self._replay(calls=[*_calls(), changed]))

        assert self._logged(caplog) == []

    def test_a_launch_it_places_under_its_session_is_no_row_it_changed(
        self,
        session: DbSession,
        publications: PublicationService,
        project_session: models.Session,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The placing is Pilot's own, and not the file's."""
        turn_at(session, project_session, _at_time(0) - timedelta(seconds=4))
        publications.publish(_camp())
        publications.publish(_grown())
        project_session.conversation_id = CAMP

        with caplog.at_level(logging.DEBUG, LOGGER):
            publications.publish(self._replay())

        assert _ran(session) == [(project_session.id, 1), (project_session.id, 1)]
        assert self._logged(caplog) == []
