"""The tools on the conversations with Pilot."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

import pytest

from pilot_tools.calls import CALLS_AT_ONCE
from pilot_tools.tools import conversations
from pilot_tools.tools.conversations import ASK_SECONDS, STILL_RUNNING
from tests.support.agent import Agent
from tests.support.clock import SteppedClock
from tests.support.fleet import Fleet
from tests.support.moments import a_moment_ago, is_to_the_fraction_since
from tests.support.pair import Pair
from tests.support.serving import Line, a_server, wait_until
from tests.support.talks import STOCK, Talk, a_talk

RAIL = "And the rail?\n\nIt is loose."


@pytest.fixture
def agent(agent: Agent) -> Agent:
    """An agent in an environment of its own, whose conversations are no other test's."""
    return replace(agent, environment=f"example-{uuid.uuid4().hex[:8]}")


@pytest.fixture
def talk(agent: Agent, fleet: Fleet) -> Talk:
    return a_talk(agent, fleet)


class TestStartConversation:
    def test_it_is_opened_with_a_turn_that_runs_and_pilot_gets_the_words(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        pier = fleet.project_in_store(name="Mend the pier")
        then = a_moment_ago()

        opened = agent.answer("start_conversation", project=pier.folder, text=STOCK)

        assert is_to_the_fraction_since(opened["opened_at"], then)
        assert opened == {
            "id": str(uuid.UUID(opened["id"])),
            "project": pier.id,
            "environment": agent.environment,
            "session": "tides",
            "opened_at": opened["opened_at"],
            "closed_at": None,
            "close_cause": None,
            "turns": 1,
            "running": True,
        }
        assert agent.answer("get_conversation", conversation=opened["id"]) == opened
        [told] = fleet.pilot_on(pier).was_told()
        assert told.endswith(f"\n{STOCK}")

    def test_a_draft_takes_none(self, agent: Agent, fleet: Fleet) -> None:
        draft = fleet.project(name="Mend the pier", state="draft")

        refusal = agent.error("start_conversation", project=draft.id, text=STOCK)

        assert refusal == (
            "Cannot open a conversation with Pilot in Mend the pier because its project"
            " is a draft"
        )
        assert agent.answer("list_conversations") == {"conversations": []}

    def test_a_call_that_says_no_environment_opens_none(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        pier = fleet.project(name="Mend the pier")
        nowhere = replace(agent, environment=None)

        assert nowhere.error("start_conversation", project=pier.id, text=STOCK) == (
            "Cannot open a conversation with Pilot because the call names no"
            " environment, and a conversation is its calling environment's"
        )

    @pytest.mark.parametrize(
        "wrong",
        [
            {"project": "mend-the-pier"},
            {"text": STOCK},
            {"project": "", "text": STOCK},
            {"project": "mend-the-pier", "text": " \n"},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("start_conversation", **wrong).startswith(
            "1 validation error for start_conversationArguments"
        )


class TestSend:
    def test_it_is_the_next_turn_and_pilot_gets_the_words_alone(
        self, agent: Agent, talk: Talk
    ) -> None:
        talk.is_answered("The wood is in.")

        assert agent.answer("send", conversation=talk.id, text=RAIL) == {"turn": 2}

        stands = talk.stands()
        assert (stands["turns"], stands["running"]) == (2, True)
        assert talk.pilot.was_told()[1:] == [RAIL]

    def test_nothing_is_sent_while_a_turn_is_under_way(
        self, agent: Agent, talk: Talk
    ) -> None:
        assert agent.error("send", conversation=talk.id, text=RAIL) == (
            "Cannot send a message to Pilot in Mend the pier because a turn of its"
            " conversation is in flight"
        )
        assert talk.stands()["turns"] == 1

    def test_one_that_does_not_get_through_is_an_error_that_says_why(
        self, agent: Agent, talk: Talk, fleet: Fleet
    ) -> None:
        talk.is_answered("The wood is in.")

        with fleet.store_out_of_reach():
            why = agent.error("send", conversation=talk.id, text=RAIL)

        assert why.endswith(
            "502 worker-unreachable: the worker of the-store-5d2c1b does not answer"
        )
        assert talk.pilot.was_told()[1:] == []
        # It is a turn all the same, whose number no answer gave.
        assert talk.reply() == {"turn": 2, "state": "error", "text": why}

    @pytest.mark.parametrize(
        "wrong",
        [
            {"conversation": str(uuid.UUID(int=7))},
            {"conversation": str(uuid.UUID(int=7)), "text": " "},
            {"conversation": "mend-the-pier", "text": RAIL},
        ],
    )
    def test_a_wrong_argument_is_refused_without_a_call(
        self, alone: Agent, wrong: dict[str, Any]
    ) -> None:
        assert alone.error("send", **wrong).startswith(
            "1 validation error for sendArguments"
        )


@pytest.fixture
def clock() -> SteppedClock:
    return SteppedClock()


@pytest.fixture
def stepping(
    pair: Pair, line: Line, clock: SteppedClock, agent: Agent
) -> Iterator[Agent]:
    """The same agent at a server that waits by the clock and calls Projects over the
    line."""
    with a_server(core_url=pair.core.url, projects_url=line.url, clock=clock) as server:
        yield replace(agent, url=server.url)


class TestGetResponse:
    """The wait steps a clock, and Projects answers each of its asks."""

    def test_a_turn_that_is_over_is_answered_at_once(
        self, talk: Talk, stepping: Agent, line: Line, clock: SteppedClock
    ) -> None:
        talk.is_answered("I look at the plan.", "The wood is in.")

        said, told = stepping.answer_with_progress("get_response", conversation=talk.id)

        assert said == {
            "turn": 1,
            "state": "done",
            "text": "I look at the plan.\n\n---\n\nThe wood is in.",
        }
        address = f"/api/projects/pilot-conversations/{talk.id}"
        assert [each.what for each in line.asked] == [
            f"GET {address}",
            f"GET {address}/response",
        ]
        assert (clock.time, told) == (0, [])

    def test_it_asks_every_two_seconds_until_the_turn_is_over(
        self, talk: Talk, stepping: Agent, line: Line, clock: SteppedClock
    ) -> None:
        clock.at(70, lambda: talk.is_answered("The wood is in."))

        said, told = stepping.answer_with_progress("get_response", conversation=talk.id)

        assert said == {"turn": 1, "state": "done", "text": "The wood is in."}
        assert clock.time == 70
        address = f"/api/projects/pilot-conversations/{talk.id}"
        assert [each.what for each in line.asked] == [
            *[f"GET {address}"] * 36,
            f"GET {address}/response",
        ]
        assert told == [(30, 900, STILL_RUNNING), (60, 900, STILL_RUNNING)]
        assert STILL_RUNNING == "Pilot's turn is still running"

    def test_a_turn_that_outlasts_the_wait_is_answered_as_far_as_it_is(
        self, talk: Talk, stepping: Agent, clock: SteppedClock
    ) -> None:
        talk.hears("I look at the plan.")

        said = stepping.answer("get_response", conversation=talk.id, wait_ms=4500)

        assert said == {"turn": None, "state": "running", "text": "I look at the plan."}
        assert clock.time == 4.5

    @pytest.mark.parametrize(
        ("asked", "seconds"),
        [({}, 900), ({"wait_ms": 3_600_000}, 3600), ({"wait_ms": 7_200_000}, 3600)],
    )
    def test_it_waits_a_quarter_of_an_hour_or_as_asked_up_to_an_hour(
        self,
        talk: Talk,
        stepping: Agent,
        clock: SteppedClock,
        asked: dict[str, int],
        seconds: int,
    ) -> None:
        clock.jumps(10, to=seconds - 10)

        said, told = stepping.answer_with_progress(
            "get_response", conversation=talk.id, **asked
        )

        assert said == {"turn": None, "state": "running", "text": None}
        assert clock.time == seconds
        assert told == [(seconds - 10, seconds, STILL_RUNNING)]

    def test_no_wait_at_all_is_answered_at_once(
        self, talk: Talk, stepping: Agent, line: Line, clock: SteppedClock
    ) -> None:
        said = stepping.answer("get_response", conversation=talk.id, wait_ms=0)

        assert said == {"turn": None, "state": "running", "text": None}
        assert (len(line.asked), clock.time) == (1, 0)

    def test_a_turn_that_starts_after_its_last_ask_is_waited_for_too(
        self,
        agent: Agent,
        talk: Talk,
        stepping: Agent,
        line: Line,
        clock: SteppedClock,
    ) -> None:
        talk.is_answered("The wood is in.")
        line.before(
            "/response", lambda: agent.answer("send", conversation=talk.id, text=RAIL)
        )
        clock.at(10, lambda: talk.is_answered("It is fast again."))

        said = stepping.answer("get_response", conversation=talk.id)

        assert said == {"turn": 2, "state": "done", "text": "It is fast again."}
        assert clock.time == 10

    def test_a_turn_that_failed_ends_with_why(self, talk: Talk) -> None:
        talk.pilot.writes("I look at the plan.")
        talk.pilot.finishes("The model is overloaded", "error")

        assert talk.is_over().reply() == {
            "turn": 1,
            "state": "error",
            "text": "I look at the plan.\n\n---\n\nThe model is overloaded",
        }

    def test_an_ask_without_an_answer_ends_the_wait(
        self,
        talk: Talk,
        stepping: Agent,
        line: Line,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # An ask has 20 seconds, which a test doesn't sit out.
        assert ASK_SECONDS == 20
        monkeypatch.setattr(conversations, "ASK_SECONDS", 1)

        with line.holding():
            error = stepping.error("get_response", conversation=talk.id)

        assert error.startswith(
            "Cannot do this while Projects gives no answer of use. Projects didn't answer:"
        )

    def test_dozens_wait_at_once_and_keep_nobody_else_waiting(
        self, agent: Agent, talk: Talk, agent_on_the_line: Agent, line: Line
    ) -> None:
        here = replace(agent_on_the_line, environment=agent.environment)
        # More than there are threads for calls: a wait has none between its asks.
        sessions = [f"tides-{number}" for number in range(CALLS_AT_ONCE + 6)]
        with ThreadPoolExecutor(len(sessions)) as agents:
            answers = [
                agents.submit(
                    replace(here, session=session).answer,
                    "get_response",
                    conversation=talk.id,
                )
                for session in sessions
            ]
            wait_until(
                lambda: (
                    {each.headers["X-Pilot-Session"] for each in line.asked}
                    == {*sessions}
                ),
                "they all wait",
            )

            assert here.answer("get_conversation", conversation=talk.id)["running"]
            assert not any(answer.done() for answer in answers)
            talk.is_answered("The wood is in.")

        said = {"turn": 1, "state": "done", "text": "The wood is in."}
        assert [answer.result() for answer in answers] == [said] * len(sessions)

    def test_a_wrong_argument_is_refused_without_a_call(self, alone: Agent) -> None:
        refusal = alone.error(
            "get_response", conversation=str(uuid.UUID(int=7)), wait_ms=-1
        )

        assert refusal.startswith("1 validation error for get_responseArguments")


class TestListConversations:
    def test_they_are_the_environments_whichever_session_opened_them(
        self, agent: Agent, fleet: Fleet
    ) -> None:
        pier = fleet.project_in_store(name="Mend the pier")
        lamps = fleet.project_in_store(name="Lamps on the quay")
        talks = []
        for session, project in (("tides", pier), (None, lamps), ("tides", lamps)):
            here = replace(agent, session=session)
            opened = here.answer("start_conversation", project=project.id, text=STOCK)
            talk = Talk(here, project, opened["id"], fleet.pilot_on(project))
            talks.append(talk.is_answered("The wood is in."))
        agent.answer("end_conversation", conversation=talks[1].id)
        later = replace(agent, session="the-next-morning")

        listed = later.answer("list_conversations")["conversations"]

        assert listed == [talk.stands() for talk in talks]
        assert [(each["session"], each["close_cause"]) for each in listed] == [
            ("tides", None),
            (None, "ended"),
            ("tides", None),
        ]
        for named in (lamps.id, f"https://pilot.example.com/projects/{lamps.folder}"):
            assert later.answer("list_conversations", project=named) == {
                "conversations": listed[1:]
            }

    def test_a_project_that_is_not_there_is_refused(self, agent: Agent) -> None:
        refusal = agent.error("list_conversations", project="the-lighthouse")

        assert refusal == "Project the-lighthouse was not found"

    def test_a_wrong_argument_is_refused_without_a_call(self, alone: Agent) -> None:
        assert alone.error("list_conversations", project="").startswith(
            "1 validation error for list_conversationsArguments"
        )


class TestInterrupt:
    def test_the_turn_ends_where_it_is_and_the_conversation_goes_on(
        self, agent: Agent, talk: Talk
    ) -> None:
        stopped = agent.answer("interrupt", conversation=talk.id)

        assert (stopped["id"], stopped["close_cause"]) == (talk.id, None)
        assert talk.is_over().reply() == {
            "turn": 1,
            "state": "interrupted",
            "text": None,
        }
        assert agent.answer("send", conversation=talk.id, text=RAIL) == {"turn": 2}

    def test_without_a_turn_under_way_it_changes_nothing(
        self, agent: Agent, talk: Talk
    ) -> None:
        before = talk.is_answered("The wood is in.").stands()

        assert agent.answer("interrupt", conversation=talk.id) == before
        assert talk.stands() == before
        assert talk.reply()["state"] == "done"


class TestEndConversation:
    def test_it_is_closed_with_its_turn_and_takes_no_further_message(
        self, agent: Agent, talk: Talk
    ) -> None:
        then = a_moment_ago()

        ended = agent.answer("end_conversation", conversation=talk.id)

        assert is_to_the_fraction_since(ended["closed_at"], then)
        assert (ended["id"], ended["close_cause"]) == (talk.id, "ended")
        assert talk.is_over().reply()["state"] == "interrupted"
        assert agent.error("send", conversation=talk.id, text=RAIL) == (
            "Cannot send a message to Pilot in Mend the pier because its conversation is"
            " closed"
        )

    def test_one_that_is_closed_stays_as_it_was_closed(
        self, agent: Agent, talk: Talk
    ) -> None:
        talk.is_answered("The wood is in.")
        ended = agent.answer("end_conversation", conversation=talk.id)

        assert agent.answer("end_conversation", conversation=talk.id) == ended
        # And its last reply is still there.
        assert talk.reply()["text"] == "The wood is in."


OF_ONE: list[tuple[str, dict[str, Any]]] = [
    ("send", {"text": RAIL}),
    ("get_response", {}),
    ("get_conversation", {}),
    ("interrupt", {}),
    ("end_conversation", {}),
]
"""The tools that are asked about one conversation, each with what else it needs."""


class TestWhoseItIs:
    def test_to_another_environment_it_is_as_if_it_were_not_there(
        self, agent: Agent, talk: Talk
    ) -> None:
        before = talk.stands()
        never = str(uuid.uuid4())

        for elsewhere in ("example-lighthouse-4d5e6f", None):
            stranger = replace(agent, environment=elsewhere)
            assert stranger.answer("list_conversations") == {"conversations": []}
            for tool, more in OF_ONE:
                for which in (talk.id, never):
                    refusal = stranger.error(tool, conversation=which, **more)
                    assert refusal == f"Conversation {which} was not found"

        assert talk.stands() == before

    @pytest.mark.parametrize(("tool", "more"), OF_ONE)
    def test_what_is_no_id_is_refused_without_a_call(
        self, alone: Agent, tool: str, more: dict[str, Any]
    ) -> None:
        refusal = alone.error(tool, conversation="mend-the-pier", **more)

        assert refusal.startswith(f"1 validation error for {tool}Arguments")
