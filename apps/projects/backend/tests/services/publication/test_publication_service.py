"""A publication of a transcript, whole or appended, written into the record:
its Launches with their versions, its Prompts with their Hook Runs, its
Compactions and its Calls with their tokens, Tool Calls, Events and Context
Parts (F152.3, F152.4, F152.15; DB decisions 79 and 81, the assertions of DB
Transcripts, Launches and Calls).

The rule that protects the most: a publication writes only the rows that
differ, and a row keeps its identity wherever the call names the same fact
again (`TestRepublished`). What a whole call no longer names goes, and only
that (`TestRewritten`; F152.17, decision 81 point 4). An appended call
writes from its boundary on alone (`TestAppended`), and one that does not
continue what Pilot holds is refused whole (`TestNotAppendable`). The rows a
replay at rest writes are logged (`TestReplayedAtRest`; F152.16, decision 81
point 2). A Launch a Turn of Pilot's started stands under its Session and Turn
(`TestRan`). A Call is written with its caches, its Transcript with its first
and its last Call's time (`TestCaches`; `design/database/physical-appendix.md`,
Derived caches). What Pilot holds is handed to a walk as its inventory
(`TestInventory`; F152.2)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from flask import Flask
from pilot_collection.publication import PublicationSchema
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.exceptions import (
    AuthenticationException,
    CollectorProtocolUnsupportedException,
    PublicationInvalidException,
)
from app.models import Call, ComponentVersion, Launch, Transcript, Turn
from app.services.container import ServiceContainer
from app.services.price_service import FilePrice, PriceLoad
from app.services.publication_service import (
    COLLECTOR_PROTOCOL_MAX,
    COLLECTOR_PROTOCOL_MIN,
    PublicationService,
)
from tests.services.publication.support import (
    CLAUDE_CODE,
    DEEPER,
    _at,
    _at_time,
    _calls,
    _camp,
    _count,
    _first_launch,
    _grown,
    _ran,
    _second_launch,
    _tool_call_id,
)
from tests.support.database import Written, writes
from tests.support.locks import in_thread, lock_waits
from tests.support.publications import (
    COLLECTOR_TOKEN,
    SPAWNING,
    appended,
    call,
    collector_headers,
    compaction,
    event,
    launch,
    prompt,
    sub_agent,
    tool_call,
    whole,
)
from tests.support.statements import sent
from tests.support.supervisor import wait_until
from tests.support.transcripts import CAMP, OPUS, OTHER, STARTED, SUB_AGENT
from tests.support.turns import end_turns, turn_at

PANTRY = "claude-pantry-2"


"""An invented model, of a family the price file knows nothing of."""


PANTRY_INPUT = FilePrice(
    PANTRY, "input", None, Decimal("3"), datetime(2026, 1, 1, tzinfo=UTC)
)


"""A row of an invented price file: its input rate."""


def _projects(db: DbSession, thread: Transcript) -> list[Any]:
    """The Projects the Transcript is on: those of the Sessions that ran its
    Launches (DB 540)."""
    return list(
        db.scalars(
            select(models.Session.project_id)
            .join(Launch, Launch.session_id == models.Session.id)
            .where(Launch.transcript_id == thread.id)
            .distinct()
        )
    )


class TestRan:
    """A Launch a Turn of Pilot's started stands under its Session and that
    Turn, and its transcript so lands on the Session's project (DB decision
    79 point 7; assertions 538 and 540; F152.4)."""

    def test_a_launch_a_turn_of_pilots_started_is_under_its_session_and_turn(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        publications.publish(_camp())

        assert _ran(session) == [(run.id, 1), (run.id, 2)]

    def test_its_transcript_lands_on_the_sessions_project(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        thread = publications.publish(_camp())

        assert _projects(session, thread) == [run.project_id]

    def test_a_launch_a_driver_started_is_under_the_session_whose_step_names_it(
        self,
        session: DbSession,
        publications: PublicationService,
        waited: models.Session,
    ) -> None:
        """DB 538; F152.9: a loop session's thread, which no Session's
        `conversation_id` names."""
        thread = publications.publish(_camp())

        assert _ran(session) == [(waited.id, 1), (waited.id, 1)]
        assert _projects(session, thread) == [waited.project_id]

    def test_a_driver_started_launch_named_again_keeps_what_it_was_placed_under(
        self,
        session: DbSession,
        publications: PublicationService,
        waited: models.Session,
    ) -> None:
        publications.publish(_camp())
        end_turns(session, waited)

        with writes(session) as wrote:
            publications.publish(_camp())

        assert _ran(session) == [(waited.id, 1), (waited.id, 1)]
        assert wrote == {"transcripts": Written(updated=1)}

    def test_one_no_session_of_pilots_ran_lands_on_no_project(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        thread = publications.publish(_camp(session_id=OTHER))

        assert _ran(session) == [(None, None), (None, None)]
        assert _projects(session, thread) == []

    def test_a_launch_started_between_two_turns_has_the_session_and_no_turn(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        between = _second_launch(
            started_at=(STARTED + timedelta(minutes=9, seconds=30)).isoformat()
        )

        publications.publish(_camp(launches=[_first_launch(), between]))

        assert _ran(session) == [(run.id, 1), (run.id, None)]

    def test_a_launch_an_appended_call_brings_is_placed(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        publications.publish(_camp())
        turn_at(session, run, STARTED + timedelta(minutes=19, seconds=56))
        third = launch(
            started_at=_at(20),
            components=[CLAUDE_CODE],
            prompts=[prompt(received_at=_at(20))],
        )

        publications.publish(
            _grown(
                launches=[_second_launch(prompts=[], ended_at=_at(14)), third],
                calls=[_calls()[3], call(5, prompt=4, predecessor="msg_0004")],
            )
        )

        assert _ran(session) == [(run.id, 1), (run.id, 2), (run.id, 3)]

    def test_a_placed_launch_named_again_unchanged_is_not_written(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        publications.publish(_camp())

        with writes(session) as wrote:
            publications.publish(_camp())

        assert wrote == {"transcripts": Written(updated=1)}
        assert _ran(session) == [(run.id, 1), (run.id, 2)]

    def test_a_placed_launch_keeps_its_session_and_turn_through_a_whole_call(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        """The call names the first Launch again at a start between the two
        Turns, where a Launch first met would have no Turn."""
        publications.publish(_camp())
        restated = _first_launch(
            started_at=(STARTED + timedelta(minutes=9, seconds=30)).isoformat(),
            ended_at=None,
        )

        with writes(session) as wrote:
            publications.publish(_camp(launches=[restated, _second_launch()]))

        assert wrote == {
            "transcripts": Written(updated=1),
            "launches": Written(updated=1),
        }
        assert _ran(session) == [(run.id, 1), (run.id, 2)]

    def test_a_placed_launch_keeps_its_session_and_turn_through_an_appended_call(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        publications.publish(_camp())
        end_turns(session, run)
        turn_at(session, run, _at_time(15))

        with writes(session) as wrote:
            publications.publish(_grown())

        assert "launches" not in wrote
        assert _ran(session) == [(run.id, 1), (run.id, 2)]

    def test_a_launch_held_before_its_session_named_the_conversation_is_placed(
        self,
        session: DbSession,
        publications: PublicationService,
        project_session: models.Session,
    ) -> None:
        """Whichever publication follows the Session's `conversation_id`
        places what the earlier ones brought."""
        turn_at(session, project_session, _at_time(0) - timedelta(seconds=4))
        publications.publish(_camp())
        assert _ran(session) == [(None, None), (None, None)]
        project_session.conversation_id = CAMP

        publications.publish(_camp())

        assert _ran(session) == [(project_session.id, 1), (project_session.id, 1)]

    def test_an_appended_call_places_a_launch_held_before_its_boundary(
        self,
        session: DbSession,
        publications: PublicationService,
        project_session: models.Session,
    ) -> None:
        turn_at(session, project_session, _at_time(0) - timedelta(seconds=4))
        publications.publish(_camp())
        project_session.conversation_id = CAMP

        publications.publish(_grown())

        assert _ran(session) == [(project_session.id, 1), (project_session.id, 1)]

    def test_a_sub_agents_thread_is_under_the_launch_of_its_main_thread_alone(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        """A sub-agent's thread has no Launch of its own (DB 536): its
        publication places none."""
        publications.publish(_camp())

        with writes(session) as wrote:
            publications.publish(sub_agent())

        assert "launches" not in wrote
        assert _ran(session) == [(run.id, 1), (run.id, 2)]

    def test_a_launch_the_file_lost_goes_with_its_session_and_turn(
        self, session: DbSession, publications: PublicationService, run: models.Session
    ) -> None:
        publications.publish(_camp())

        publications.publish(_camp(launches=[_first_launch()], calls=_calls()[:3]))

        assert _ran(session) == [(run.id, 1)]
        assert _count(session, Turn) == 2


class TestTurns:
    """Publications of one conversation take turns, each seeing what the one
    before it committed."""

    def test_a_sub_agents_thread_published_beside_its_main_thread_is_under_it(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container

        def published_second() -> Any:
            with scoped_session(container):
                return container.publication_service().publish(sub_agent()).main_id

        with scoped_session(container):
            main_id = container.publication_service().publish(_camp()).id
            second = in_thread(published_second)
            wait_until(lambda: lock_waits(container) == 1, "the second's turn waiting")

        assert second.result() == main_id

    def test_a_sub_agents_thread_published_beside_its_main_thread_is_joined_to_its_call(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container

        def published_second() -> Any:
            with scoped_session(container):
                thread = container.publication_service().publish(sub_agent())
                return thread.spawned_by_id

        with scoped_session(container) as first:
            container.publication_service().publish(_camp())
            spawning = _tool_call_id(first)
            second = in_thread(published_second)
            wait_until(lambda: lock_waits(container) == 1, "the second's turn waiting")

        assert second.result() == spawning

    def test_a_transcript_published_twice_at_once_is_one_transcript(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container

        def published_second() -> Any:
            with scoped_session(container):
                grown = [*_calls(), call(5, prompt=3, predecessor="msg_0004")]
                return (
                    container.publication_service()
                    .publish(_camp(calls=grown, file_size=61_000))
                    .id
                )

        with scoped_session(container):
            thread_id = container.publication_service().publish(_camp()).id
            second = in_thread(published_second)
            wait_until(lambda: lock_waits(container) == 1, "the second's turn waiting")

        assert second.result() == thread_id
        with scoped_session(container) as db:
            assert db.execute(select(Transcript.id, Transcript.file_size)).all() == [
                (thread_id, 61_000)
            ]
            assert db.scalars(select(Call.position).order_by(Call.position)).all() == [
                1,
                2,
                3,
                4,
                5,
            ]

    def test_a_call_published_beside_a_load_of_the_prices_is_priced_at_what_it_loaded(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        calls = [call(1, model=PANTRY, tokens={"input": 1_000_000})]

        def published() -> Any:
            with scoped_session(container) as db:
                container.publication_service().publish(
                    _camp(calls=calls, compactions=[])
                )
                return db.scalars(select(Call.cost)).one()

        with scoped_session(container):
            container.price_service().load([PANTRY_INPUT])
            second = in_thread(published)
            wait_until(lambda: lock_waits(container) == 1, "the publication waiting")

        assert second.result() == Decimal("3")

    def test_a_load_of_the_prices_beside_a_publication_prices_the_calls_it_wrote(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        # Of a Model first met, which the load prices as the one it names.
        calls = [call(1, model="claude-pantry-3", tokens={"input": 1_000_000})]

        def loaded() -> Any:
            with scoped_session(container):
                return container.price_service().load([PANTRY_INPUT])

        with scoped_session(container):
            container.publication_service().publish(_camp(calls=calls, compactions=[]))
            second = in_thread(loaded)
            wait_until(lambda: lock_waits(container) == 1, "the load waiting")

        assert second.result() == PriceLoad(prices=1, models=1, calls=1)
        with scoped_session(container) as db:
            assert db.scalars(select(Call.cost)).all() == [Decimal("3")]


class TestAdmitted:
    """The gate a collector's call passes before it is read."""

    def test_a_call_with_the_bearer_in_the_served_version_is_let_through(
        self, publications: PublicationService
    ) -> None:
        headers = collector_headers()

        publications.admit(
            headers["Authorization"], headers["X-Pilot-Collector-Protocol"]
        )

    @pytest.mark.parametrize(
        "authorization",
        [None, "", "Bearer", "Bearer another-token", COLLECTOR_TOKEN],
    )
    def test_a_call_without_the_bearer_is_refused(
        self, publications: PublicationService, authorization: str | None
    ) -> None:
        with pytest.raises(AuthenticationException, match="the collector's bearer"):
            publications.admit(authorization, str(COLLECTOR_PROTOCOL_MAX))

    @pytest.mark.parametrize("authorization", ["Bearer ", "Bearer", ""])
    def test_every_call_is_refused_while_the_token_is_empty(
        self, session: DbSession, container: ServiceContainer, authorization: str
    ) -> None:
        settings = container.app_config().model_copy(update={"collector_token": ""})
        publications = PublicationService(
            session,
            settings,
            container.adoption_service(),
            container.environment_copies().mention,
            container.catalogue_service(),
        )

        with pytest.raises(AuthenticationException):
            publications.admit(authorization, str(COLLECTOR_PROTOCOL_MAX))

    @pytest.mark.parametrize("version", [None, "", "0", "4", "one", "+1", "1.0"])
    def test_a_version_outside_the_range_is_refused_with_the_range(
        self, publications: PublicationService, version: str | None
    ) -> None:
        with pytest.raises(CollectorProtocolUnsupportedException) as refused:
            publications.admit(collector_headers()["Authorization"], version)

        assert (refused.value.minimum, refused.value.maximum) == (
            COLLECTOR_PROTOCOL_MIN,
            COLLECTOR_PROTOCOL_MAX,
        )
        assert refused.value.error_code == "COLLECTOR_PROTOCOL_UNSUPPORTED"
        assert repr(version) in refused.value.message

    def test_the_bearer_is_asked_for_before_the_version(
        self, publications: PublicationService
    ) -> None:
        with pytest.raises(AuthenticationException):
            publications.admit("Bearer another-token", "2")


class TestInventory:
    """What a walk compares the home against (F152.2)."""

    def test_the_transcripts_come_by_session_a_main_thread_before_its_sub_agents(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        for publication in (
            sub_agent(agent_id=DEEPER, spawned_by=None),
            _camp(session_id=OTHER),
            sub_agent(),
            _camp(),
        ):
            publications.publish(publication)

        inventory = publications.inventory()

        assert [(held.session_id, held.agent_id) for held in inventory.transcripts] == [
            (CAMP, None),
            (CAMP, SUB_AGENT),
            (CAMP, DEEPER),
            (OTHER, None),
        ]

    def test_a_transcript_is_held_as_its_last_publication_left_it(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """Republished whole by another version after an appended call: the
        file's size and time, the size replayed and the version move."""
        publications.publish(_camp())
        publications.publish(_grown())
        [taken_in_parts] = publications.inventory().transcripts
        later = STARTED + timedelta(hours=2)

        publications.publish(
            _camp(
                calls=[*_calls(), call(5, prompt=3, predecessor="msg_0004")],
                file_size=70_000,
                file_modified_at=later.isoformat(),
                collector={"version": "1.1.0"},
            )
        )

        assert taken_in_parts.model_dump() == {
            "session_id": CAMP,
            "agent_id": None,
            "file_size": 61_000,
            "file_modified_at": STARTED + timedelta(minutes=30),
            "replayed_size": 48_112,
            "collector": "1.0.0",
            "labeller": None,
            "stamp": None,
        }
        [replayed] = publications.inventory().transcripts
        assert replayed.model_dump() == {
            "session_id": CAMP,
            "agent_id": None,
            "file_size": 70_000,
            "file_modified_at": later,
            "replayed_size": 70_000,
            "collector": "1.1.0",
            "labeller": None,
            "stamp": None,
        }

    def test_the_transcripts_are_one_read_however_many_transcripts_and_versions(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """The labeller half's reads, which read no Transcript, are
        `test_labeller_context.py`'s."""
        publications.publish(_camp())
        publications.publish(sub_agent())
        publications.publish(_camp(session_id=OTHER, collector={"version": "1.1.0"}))

        with sent(session) as each:
            inventory = publications.inventory()

        assert len(inventory.transcripts) == 3
        assert [text for text in each.texts if "transcripts" in text] == [each.texts[0]]

    def test_the_walks_settings_are_the_servers(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        settings = container.app_config().model_copy(
            update={
                "collector_walk_interval_seconds": 300.0,
                "collector_settling_seconds": 45.0,
            }
        )
        publications = PublicationService(
            session,
            settings,
            container.adoption_service(),
            container.environment_copies().mention,
            container.catalogue_service(),
        )

        inventory = publications.inventory()

        assert (inventory.walk_interval_seconds, inventory.settling_seconds) == (
            300.0,
            45.0,
        )


class TestRefused:
    """A call that contradicts itself or the record's rules for a Transcript
    is refused, and writes nothing."""

    @pytest.mark.parametrize(
        ("publication", "fault"),
        [
            (whole(agent_type="Explore"), "a main thread has no `agent_type`"),
            (
                whole(description="Find where the recipes are scaled"),
                "a main thread has no `description`",
            ),
            (
                sub_agent(environment="env-9c41"),
                "a sub-agent's thread is hosted by no environment",
            ),
            (sub_agent(launches=[launch()]), "a sub-agent's thread has no launches"),
            (
                whole(
                    launches=[
                        launch(),
                        launch(
                            components=[
                                CLAUDE_CODE,
                                {"component": "claude-code", "version": "2.1.320"},
                            ]
                        ),
                    ]
                ),
                "launch 2: two versions of the component `claude-code`",
            ),
            (
                whole(
                    launches=[
                        launch(components=[CLAUDE_CODE | {"released_at": _at(-90)}]),
                        launch(components=[CLAUDE_CODE | {"released_at": _at(-60)}]),
                    ]
                ),
                "version `2.1.317` of the component `claude-code` is given two"
                " release times",
            ),
            (whole(calls=[call(1), call(1)]), "call `msg_0001`: named twice"),
            (
                whole(launches=[launch(prompts=[prompt()])], calls=[call(1, prompt=2)]),
                "call `msg_0001`: `prompt` 2 is past the transcript's 1 prompts",
            ),
            (
                sub_agent(calls=[call(1, prompt=1)]),
                "call `msg_0001`: `prompt` 1 is past the transcript's 0 prompts",
            ),
            (
                whole(compactions=[compaction()], calls=[call(1, compaction=2)]),
                "call `msg_0001`: `compaction` 2 is past the transcript's 1 compactions",
            ),
            (
                whole(calls=[call(1, predecessor="msg_0002"), call(2)]),
                "call `msg_0001`: `predecessor` `msg_0002` is no earlier call",
            ),
            (
                whole(calls=[call(1, predecessor="msg_0001")]),
                "call `msg_0001`: `predecessor` `msg_0001` is no earlier call",
            ),
            (
                whole(calls=[call(1, requested_model=OPUS)]),
                "call `msg_0001`: `requested_model` is its `model`",
            ),
            (whole(spawned_by=SPAWNING), "a main thread has no `spawned_by`"),
            (
                whole(
                    calls=[
                        call(1, tool_calls=[tool_call(1)]),
                        call(2, tool_calls=[tool_call(1)]),
                    ]
                ),
                "call `msg_0002`: tool call `toolu_0001`: named twice",
            ),
            (
                whole(calls=[call(1, tool_calls=[tool_call(1, exit_code=0)])]),
                "call `msg_0001`: tool call `toolu_0001`: `exit_code` is 0",
            ),
            (
                whole(calls=[call(1, tool_calls=[tool_call(1, denial_kind="hook")])]),
                "call `msg_0001`: tool call `toolu_0001`: denied by a hook and not"
                " `failed`",
            ),
            (
                whole(
                    calls=[
                        call(
                            1,
                            tool_calls=[
                                tool_call(
                                    1,
                                    tool="mcp__pantry__find_items",
                                    mcp_server="pantry",
                                ),
                                tool_call(2, tool="mcp__pantry__find_items"),
                            ],
                        )
                    ]
                ),
                "call `msg_0001`: tool call `toolu_0002`: the tool"
                " `mcp__pantry__find_items` is given two `mcp_server`s",
            ),
            (
                whole(calls=[call(1, events=[event(), event(is_error=False)])]),
                "call `msg_0001`: event 2: the kind `api_error` is given as an"
                " error and as none",
            ),
            (
                appended(file_size=48_112),
                "an appended call's file is no larger than the one it builds on",
            ),
            (
                appended(calls=[call(1, predecessor="msg_0002"), call(2)]),
                "call `msg_0001`: `predecessor` `msg_0002` is no earlier call",
            ),
            (
                appended(call=3, prompt=4, calls=[call(3, prompt=5)]),
                "call `msg_0003`: `prompt` 5 is past the transcript's 3 prompts",
            ),
            (
                appended(
                    call=3,
                    compaction=2,
                    compactions=[compaction()],
                    calls=[call(3, compaction=4)],
                ),
                "call `msg_0003`: `compaction` 4 is past the transcript's 2"
                " compactions",
            ),
        ],
    )
    def test_a_fault_refuses_the_call(
        self,
        session: DbSession,
        publications: PublicationService,
        publication: PublicationSchema,
        fault: str,
    ) -> None:
        with (
            writes(session) as wrote,
            pytest.raises(PublicationInvalidException) as refused,
        ):
            publications.publish(publication)

        assert refused.value.faults == [fault]
        assert wrote == {}

    @pytest.mark.parametrize(
        "kind",
        [
            "compaction",
            "rewind",
            "cache_miss",
            "past_ttl",
            "model_fallback",
            "max_tokens",
            "refusal",
            "output_saved",
            "denied",
            "hook_error",
        ],
    )
    def test_an_occurrence_another_entity_records_is_refused_as_an_event(
        self,
        session: DbSession,
        publications: PublicationService,
        kind: str,
    ) -> None:
        """DB 560."""
        publication = whole(
            calls=[call(1), call(2, events=[event(), event(kind=kind, is_error=False)])]
        )

        with (
            writes(session) as wrote,
            pytest.raises(PublicationInvalidException) as refused,
        ):
            publications.publish(publication)

        assert refused.value.faults == [
            f"call `msg_0002`: event 2: an occurrence of the kind `{kind}` is no event"
        ]
        assert wrote == {}

    def test_every_fault_is_named_at_once(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publication = sub_agent(
            environment="env-9c41",
            calls=[call(1, requested_model=OPUS), call(1, predecessor="msg_0009")],
        )

        with pytest.raises(PublicationInvalidException) as refused:
            publications.publish(publication)

        assert refused.value.faults == [
            "a sub-agent's thread is hosted by no environment",
            "call `msg_0001`: `requested_model` is its `model`",
            "call `msg_0001`: named twice",
            "call `msg_0001`: `predecessor` `msg_0009` is no earlier call",
        ]
        assert refused.value.message == (
            f"Cannot take the publication of transcript {CAMP}/{SUB_AGENT} because "
            + "; ".join(refused.value.faults)
        )
        assert _count(session, Transcript) == 0

    def test_a_version_named_twice_with_one_release_time_is_no_fault(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        released = CLAUDE_CODE | {"released_at": _at(-90)}

        publications.publish(
            whole(
                launches=[
                    launch(components=[released]),
                    launch(components=[CLAUDE_CODE]),
                ]
            )
        )

        assert session.scalars(
            select(ComponentVersion.released_at).where(
                ComponentVersion.component_code == "claude-code"
            )
        ).one() == STARTED - timedelta(minutes=90)
