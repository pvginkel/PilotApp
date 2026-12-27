"""Every transcript is taken, under the environment and the repository its
publication names (F152.4), and a main thread whose labelling names a group
is adopted by the group's adopted Project (F152.8; DB 539, 582, 584)."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pilot_collection.publication import PublicationSchema
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import (
    NoServiceUserException,
    PublicationInvalidException,
    TranscriptNotAdoptableException,
)
from app.models import (
    Call,
    Compaction,
    ComponentVersion,
    ContextPart,
    Document,
    Environment,
    Event,
    HookRun,
    Launch,
    LaunchComponent,
    Project,
    Prompt,
    Repository,
    ToolCall,
    Transcript,
    User,
)
from app.models.reference import ProjectState, UserKind
from app.services.controller_shapes import ControllerEnvironment
from app.services.publication_service import PublicationService
from tests.services.publication.support import (
    DEEPER,
    _at_time,
    _camp,
    _count,
    _grown,
    _ran,
    _spawned_by,
    _tool_call_id,
)
from tests.support.adoption import FIRST_MENUS
from tests.support.database import Written, writes
from tests.support.publications import (
    SPAWNING,
    call,
    group,
    labelling,
    sub_agent,
    tool_call,
    whole,
)
from tests.support.transcripts import CAMP, OTHER, SUB_AGENT
from tests.support.turns import turn_at

PLACEMENT_LOGGER = "app.services.launch_placement"


class TestScope:
    """Every transcript is taken, under the environment and the repository
    its publication names (F152.4)."""

    def test_an_environment_the_fleet_stream_reports_is_written_as_reported(
        self,
        session: DbSession,
        publications: PublicationService,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Its name and its exemption are the controller's from the row's
        first moment, so no timer of Pilot's stops an exempt environment a
        transcript named first."""
        report = ControllerEnvironment.model_validate(
            {
                "envId": "env-9c41",
                "name": "Recipes-1",
                "repo": "example/RecipeBox",
                "repos": [
                    {
                        "url": "https://github.com/example/RecipeBox.git",
                        "dir": "/work/RecipeBox",
                        "shared": False,
                        "ref": "main",
                    }
                ],
                "profile": "default",
                "status": "stopped",
                "mode": "normal",
                "setupRunning": False,
                "capabilities": {
                    "capacityExempt": {"enabled": True},
                    "editor": {
                        "state": "none",
                        "address": None,
                        "basePath": "/code/env-9c41",
                        "opens": None,
                    },
                },
                "lastEnvActivity": None,
            }
        )
        monkeypatch.setattr(
            publications.fleet_consumer, "environment", {"env-9c41": report}.get
        )
        before = datetime.now(UTC)

        thread = publications.publish(_camp(environment="env-9c41"))

        assert thread.environment_id == "env-9c41"
        row = session.get_one(Environment, "env-9c41")
        assert (row.name, row.exempt, row.last_state) == ("Recipes-1", True, "stopped")
        assert row.last_seen_at is not None and row.last_seen_at >= before
        assert (row.server_created_at, row.server_started_at) == (None, None)

    def test_an_environment_the_fleet_stream_has_not_given_is_written_named_by_its_id(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """With no `last_seen_at`: Pilot's first touch of it asks the
        controller (`TestEnsureEnvironment`)."""
        thread = publications.publish(_camp(environment="env-9c41"))

        assert thread.environment_id == "env-9c41"
        assert session.execute(
            select(
                Environment.id,
                Environment.name,
                Environment.exempt,
                Environment.server_created_at,
                Environment.last_seen_at,
            )
        ).all() == [("env-9c41", "env-9c41", False, None, None)]

    def test_an_environment_pilot_holds_is_left_as_it_stands(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        session.add(Environment(id="env-9c41", name="Recipes-1", exempt=True))
        session.flush()

        with writes(session) as wrote:
            thread = publications.publish(_camp(environment="env-9c41"))

        assert thread.environment_id == "env-9c41"
        assert "environments" not in wrote
        assert session.execute(select(Environment.name, Environment.exempt)).all() == [
            ("Recipes-1", True)
        ]

    def test_a_repository_is_written_by_its_checkouts_name(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp(repository="RecipeBox"))

        assert session.execute(select(Repository.id, Repository.name)).all() == [
            (thread.repository_id, "RecipeBox")
        ]

    def test_two_transcripts_of_one_checkout_share_its_repository(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        first = publications.publish(_camp(repository="RecipeBox"))

        second = publications.publish(whole(session_id=OTHER, repository="RecipeBox"))

        assert second.repository_id == first.repository_id
        assert _count(session, Repository) == 1

    def test_one_that_names_neither_lands_under_neither(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_camp())

        assert (thread.environment_id, thread.repository_id) == (None, None)
        assert _count(session, Environment) == 0
        assert _count(session, Repository) == 0

    def test_a_sub_agents_thread_is_held_with_its_type_and_its_task(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(
            sub_agent(
                repository="RecipeBox", calls=[call(1), call(2, predecessor="msg_0001")]
            )
        )

        assert session.execute(
            select(
                Transcript.session_id,
                Transcript.agent_id,
                Transcript.agent_type,
                Transcript.description,
                Transcript.repository_id.is_not(None),
            )
        ).all() == [
            (CAMP, SUB_AGENT, "Explore", "Find where the recipes are scaled", True)
        ]
        assert _count(session, Call) == 2
        assert _count(session, Launch) == 0

    def test_a_sub_agents_thread_that_comes_first_waits_for_its_main_thread(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(sub_agent())

        assert thread.main_id is None

        main = publications.publish(_camp())

        assert (
            session.scalars(
                select(Transcript.main_id).where(Transcript.id == thread.id)
            ).one()
            == main.id
        )

    def test_a_sub_agents_thread_that_comes_second_is_under_its_main_thread(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        main = publications.publish(_camp())

        thread = publications.publish(sub_agent())

        assert thread.main_id == main.id
        assert main.main_id is None

    def test_a_sub_agents_thread_stays_under_its_main_thread_when_either_comes_again(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        main = publications.publish(_camp())
        thread = publications.publish(sub_agent())

        publications.publish(_camp(file_size=50_000))
        publications.publish(sub_agent(file_size=50_000))

        assert session.execute(
            select(Transcript.id, Transcript.main_id).order_by(Transcript.agent_id)
        ).all() == [(thread.id, main.id), (main.id, None)]

    def test_a_sub_agents_thread_that_comes_second_is_joined_to_its_spawning_call(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        thread = publications.publish(sub_agent())

        assert thread.spawned_by_tool_use_id == SPAWNING
        assert thread.spawned_by_id == _tool_call_id(session)

    def test_a_sub_agents_thread_that_comes_first_holds_its_spawning_calls_name(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """DB decision 79.16: the name is held until what it names is."""
        thread = publications.publish(sub_agent())

        assert (thread.spawned_by_tool_use_id, thread.spawned_by_id) == (
            SPAWNING,
            None,
        )

        publications.publish(_camp())

        assert _spawned_by(session, thread) == _tool_call_id(session)

    def test_a_spawning_call_its_thread_brings_later_is_joined(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(whole(calls=[call(1)]))
        thread = publications.publish(sub_agent())

        assert thread.spawned_by_id is None

        publications.publish(
            whole(
                calls=[call(1, tool_calls=[tool_call(31, tool="Agent")])],
                file_size=50_000,
            )
        )

        assert _spawned_by(session, thread) == _tool_call_id(session)

    def test_the_join_outlives_a_main_thread_published_again(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        thread = publications.publish(sub_agent())
        spawning = _tool_call_id(session)

        with writes(session) as wrote:
            publications.publish(_camp())

        assert wrote == {"transcripts": Written(updated=1)}
        assert _spawned_by(session, thread) == spawning

    def test_the_join_outlives_a_sub_agents_thread_published_again(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        thread = publications.publish(sub_agent())

        with writes(session) as wrote:
            again = publications.publish(sub_agent())

        assert wrote == {"transcripts": Written(updated=1)}
        assert again.id == thread.id
        assert again.spawned_by_id == _tool_call_id(session)

    def test_a_sub_agent_another_sub_agent_started_is_joined_to_that_ones_call(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """DB 535: its spawning call lies in a thread under its main thread."""
        publications.publish(_camp())
        deeper = publications.publish(
            sub_agent(agent_id=DEEPER, agent_type="Plan", spawned_by="toolu_0041")
        )

        starter = publications.publish(
            sub_agent(calls=[call(1, tool_calls=[tool_call(41, tool="Agent")])])
        )

        assert session.execute(
            select(ToolCall.tool_use_id, ToolCall.transcript_id).where(
                ToolCall.id == _spawned_by(session, deeper)
            )
        ).one() == ("toolu_0041", starter.id)

    def test_a_sub_agent_whose_spawning_call_no_thread_holds_is_joined_to_none(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())

        thread = publications.publish(sub_agent(spawned_by="toolu_0099"))

        assert (thread.spawned_by_tool_use_id, thread.spawned_by_id) == (
            "toolu_0099",
            None,
        )

    def test_a_sub_agent_is_joined_to_no_call_of_another_conversation(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp(session_id=OTHER))

        thread = publications.publish(sub_agent())

        assert thread.spawned_by_id is None

    def test_a_sub_agent_is_joined_to_no_call_of_its_own(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(
            sub_agent(calls=[call(1, tool_calls=[tool_call(31, tool="Agent")])])
        )

        assert thread.spawned_by_id is None

    def test_a_name_two_other_threads_hold_joins_to_neither(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """A `tool_use_id` is unique within its Transcript alone."""
        publications.publish(_camp())
        publications.publish(
            sub_agent(
                agent_id=DEEPER,
                spawned_by=None,
                calls=[call(1, tool_calls=[tool_call(31, tool="Agent")])],
            )
        )

        thread = publications.publish(sub_agent())

        assert thread.spawned_by_id is None

    def test_a_sub_agent_whose_record_names_another_call_is_joined_to_that_one(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        thread = publications.publish(sub_agent())

        publications.publish(sub_agent(spawned_by="toolu_0001"))

        assert _spawned_by(session, thread) == _tool_call_id(session, "toolu_0001")

    def test_a_sub_agent_whose_record_names_no_call_any_more_is_joined_to_none(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_camp())
        publications.publish(sub_agent())

        thread = publications.publish(sub_agent(spawned_by=None))

        assert (thread.spawned_by_tool_use_id, thread.spawned_by_id) == (None, None)

    def test_a_main_thread_takes_no_other_conversations_sub_agents(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(sub_agent())

        publications.publish(whole(session_id=OTHER))

        assert (
            session.scalars(
                select(Transcript.main_id).where(Transcript.id == thread.id)
            ).one()
            is None
        )

    def test_two_conversations_calls_of_one_message_id_are_two_calls(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(whole(calls=[call(1)]))

        publications.publish(whole(session_id=OTHER, calls=[call(1)]))

        assert _count(session, Call) == 2

    @pytest.mark.parametrize(
        "entity",
        [
            Transcript,
            Launch,
            LaunchComponent,
            ComponentVersion,
            Prompt,
            HookRun,
            Compaction,
            Call,
            ToolCall,
            Event,
            ContextPart,
            Repository,
        ],
    )
    def test_nothing_held_of_a_conversation_names_a_person_or_a_member(
        self, entity: Any
    ) -> None:
        """Every conversation is open to everyone signed in: no row of one
        says who ran it."""
        named = {key.column.table.name for key in entity.__table__.foreign_keys}

        assert not named & {"users", "project_members"}


class TestAdopted:
    """A main thread whose labelling names a group is adopted by the group's
    adopted Project, made the first time the group is named and found again
    by its key (F152.8; DB 539, 582, 584). A call with no labelling leaves
    the adoption as it stands (F152.6)."""

    def test_a_group_first_named_makes_its_project_which_adopts_the_transcript(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        thread = publications.publish(_camp(group=group(), labelling=labelling()))

        project = session.scalars(select(Project)).one()
        assert thread.adopted_project_id == project.id
        assert (project.state_code, project.archived, project.adopted_group) == (
            ProjectState.ADOPTED,
            True,
            FIRST_MENUS,
        )
        assert project.name == "Recipe box: the first menus"
        assert project.created_by_user_id == service_user.id

    def test_an_appended_call_that_first_names_a_group_makes_its_project(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        publications.publish(_camp(labelling=labelling()))

        thread = publications.publish(_grown(group=group(), labelling=labelling()))

        project = session.scalars(select(Project)).one()
        assert thread.adopted_project_id == project.id
        assert project.adopted_group == FIRST_MENUS

    def test_a_later_publication_naming_the_group_finds_its_project(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        first = publications.publish(_camp(group=group(), labelling=labelling()))

        second = publications.publish(
            _camp(session_id=OTHER, group=group(), labelling=labelling())
        )
        again = publications.publish(_grown(group=group(), labelling=labelling()))

        assert _count(session, Project) == 1
        assert (
            first.adopted_project_id
            == second.adopted_project_id
            == again.adopted_project_id
            is not None
        )

    def test_a_republish_of_an_adopted_transcript_writes_no_project(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        publications.publish(_camp(group=group(), labelling=labelling()))

        with writes(session) as wrote:
            publications.publish(_camp(group=group(), labelling=labelling()))

        assert wrote == {"transcripts": Written(updated=1)}

    def test_a_renamed_group_renames_its_project(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        thread = publications.publish(_camp(group=group(), labelling=labelling()))

        publications.publish(
            _camp(
                group=group(name="The first menus", summary="As Ben tells it."),
                labelling=labelling(),
            )
        )

        project = session.get_one(Project, thread.adopted_project_id)
        assert project.name == "The first menus"
        assert session.scalars(select(Document.published_text)).one() == (
            "---\ntitle: The first menus\n---\n\nAs Ben tells it.\n"
        )
        assert _count(session, Project) == 1

    def test_a_transcript_whose_group_goes_is_adopted_by_none_and_its_project_stands(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        """The label is the labelling's, and nothing removes an adopted
        Project."""
        publications.publish(_camp(group=group(), labelling=labelling()))

        thread = publications.publish(_camp(labelling=labelling()))

        assert thread.adopted_project_id is None
        assert session.scalars(select(Project.adopted_group)).all() == [FIRST_MENUS]

    @pytest.mark.parametrize("grown", [False, True], ids=["whole", "appended"])
    def test_a_call_with_no_labelling_leaves_the_transcript_adopted(
        self,
        session: DbSession,
        publications: PublicationService,
        service_user: User,
        grown: bool,
    ) -> None:
        adopted = publications.publish(
            _camp(group=group(), labelling=labelling())
        ).adopted_project_id

        thread = publications.publish(_grown() if grown else _camp())

        assert thread.adopted_project_id == adopted is not None
        assert _count(session, Project) == 1

    def test_a_transcript_whose_group_changes_moves_and_both_projects_stand(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        first = publications.publish(
            _camp(group=group(), labelling=labelling())
        ).adopted_project_id

        thread = publications.publish(
            _camp(
                group=group(key="recipe-box-second-menus", name="The second menus"),
                labelling=labelling(),
            )
        )

        assert thread.adopted_project_id != first
        assert sorted(session.scalars(select(Project.adopted_group))) == [
            FIRST_MENUS,
            "recipe-box-second-menus",
        ]

    def test_a_sub_agents_thread_is_under_its_adopted_main_thread_and_adopted_by_none(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        main = publications.publish(_camp(group=group(), labelling=labelling()))

        thread = publications.publish(sub_agent())

        assert (thread.main_id, thread.adopted_project_id) == (main.id, None)

    def test_a_stage_with_no_service_user_is_refused_and_nothing_is_written(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        with writes(session) as wrote, pytest.raises(NoServiceUserException):
            publications.publish(_camp(group=group(), labelling=labelling()))

        assert wrote == {}

    def test_a_group_whose_project_stands_needs_no_service_user(
        self, session: DbSession, publications: PublicationService, service_user: User
    ) -> None:
        publications.publish(_camp(group=group(), labelling=labelling()))
        service_user.kind_code = UserKind.PERSON
        service_user.avatar_slot = 3
        session.flush()

        thread = publications.publish(
            _camp(session_id=OTHER, group=group(), labelling=labelling())
        )

        assert thread.adopted_project_id is not None

    def test_a_group_named_for_a_transcript_a_session_of_pilots_ran_is_refused(
        self,
        session: DbSession,
        publications: PublicationService,
        run: models.Session,
        service_user: User,
    ) -> None:
        """DB 539."""
        publications.publish(_camp())

        with (
            writes(session) as wrote,
            pytest.raises(TranscriptNotAdoptableException) as raised,
        ):
            publications.publish(_camp(group=group(), labelling=labelling()))

        assert raised.value.message == (
            f"Cannot adopt transcript {CAMP} into the group 'recipe-box-first-menus'"
            " because a session of Pilot's ran it"
        )
        assert raised.value.error_code == "TRANSCRIPT_NOT_ADOPTABLE"
        assert wrote == {}
        assert _ran(session) == [(run.id, 1), (run.id, 2)]

    def test_a_group_named_at_the_first_publication_of_a_sessions_transcript_is_refused(
        self,
        session: DbSession,
        publications: PublicationService,
        run: models.Session,
        service_user: User,
    ) -> None:
        with (
            writes(session) as wrote,
            pytest.raises(TranscriptNotAdoptableException),
        ):
            publications.publish(_camp(group=group(), labelling=labelling()))

        assert wrote == {}

    def test_a_group_named_for_a_transcript_a_sessions_step_names_is_refused(
        self,
        session: DbSession,
        publications: PublicationService,
        waited: models.Session,
        service_user: User,
    ) -> None:
        """A loop session's thread is a Session of Pilot's work as much as
        the thread its own Turn started (DB 538, 539)."""
        with (
            writes(session) as wrote,
            pytest.raises(TranscriptNotAdoptableException),
        ):
            publications.publish(_camp(group=group(), labelling=labelling()))

        assert wrote == {}

    def test_an_appended_call_naming_a_group_for_a_sessions_transcript_is_refused(
        self,
        session: DbSession,
        publications: PublicationService,
        run: models.Session,
        service_user: User,
    ) -> None:
        publications.publish(_camp(labelling=labelling()))

        with (
            writes(session) as wrote,
            pytest.raises(TranscriptNotAdoptableException),
        ):
            publications.publish(_grown(group=group(), labelling=labelling()))

        assert wrote == {}

    def test_a_transcript_adopted_before_a_session_named_it_stays_adopted(
        self,
        session: DbSession,
        publications: PublicationService,
        project_session: models.Session,
        service_user: User,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """DB 539, the other way round: its Launches stay off the Session,
        and each publication that finds it so logs it."""
        adopted = publications.publish(
            _camp(group=group(), labelling=labelling())
        ).adopted_project_id
        project_session.conversation_id = CAMP
        turn_at(session, project_session, _at_time(0) - timedelta(seconds=4))

        with caplog.at_level(logging.WARNING, logger=PLACEMENT_LOGGER):
            thread = publications.publish(_camp(group=group(), labelling=labelling()))

        assert thread.adopted_project_id == adopted
        assert _ran(session) == [(None, None), (None, None)]
        assert caplog.messages == [
            f"Transcript {CAMP} is adopted by project {adopted}, and a Session of"
            " Pilot's names it: its launches stay off that Session"
        ]

    def test_a_transcript_no_longer_adopted_lands_on_the_session_that_names_it(
        self,
        session: DbSession,
        publications: PublicationService,
        project_session: models.Session,
        service_user: User,
    ) -> None:
        publications.publish(_camp(group=group(), labelling=labelling()))
        project_session.conversation_id = CAMP
        turn_at(session, project_session, _at_time(0) - timedelta(seconds=4))

        thread = publications.publish(_camp(labelling=labelling()))

        assert thread.adopted_project_id is None
        assert _ran(session) == [(project_session.id, 1), (project_session.id, 1)]

    def test_a_session_of_another_conversation_keeps_no_transcript_from_its_group(
        self,
        session: DbSession,
        publications: PublicationService,
        run: models.Session,
        service_user: User,
    ) -> None:
        thread = publications.publish(
            _camp(session_id=OTHER, group=group(), labelling=labelling())
        )

        assert thread.adopted_project_id is not None

    @pytest.mark.parametrize(
        ("publication", "fault"),
        [
            (
                sub_agent(group=group(), labelling=labelling()),
                "a sub-agent's thread names no `group`",
            ),
            (
                whole(group=group(name=" The first menus"), labelling=labelling()),
                "the group's `name` is not one line of words with no space around them",
            ),
            (
                whole(
                    group=group(summary="```question id=Q1\ndefault: Stew\n```"),
                    labelling=labelling(),
                ),
                "the group's `summary` holds an ask",
            ),
        ],
        ids=["a sub-agent's", "a padded name", "an ask in the summary"],
    )
    def test_a_group_that_makes_no_project_document_is_a_fault(
        self,
        session: DbSession,
        publications: PublicationService,
        service_user: User,
        publication: PublicationSchema,
        fault: str,
    ) -> None:
        with (
            writes(session) as wrote,
            pytest.raises(PublicationInvalidException) as raised,
        ):
            publications.publish(publication)

        assert raised.value.faults == [fault]
        assert wrote == {}
