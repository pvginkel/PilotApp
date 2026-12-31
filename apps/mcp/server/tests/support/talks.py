"""Conversations with Pilot, and Pilot's side of them."""

from typing import Any, NamedTuple

from tests.support.agent import Agent
from tests.support.fleet import ClaudeSession, Fleet, MadeProject
from tests.support.serving import wait_until

STOCK = "How is the wood coming along?\n\nThe ferry waits for the pier."
"""What a conversation here begins with."""


class Talk(NamedTuple):
    """A conversation that an agent opened, and the session of Pilot's that is in it."""

    agent: Agent
    project: MadeProject
    id: str
    pilot: ClaudeSession

    def stands(self) -> dict[str, Any]:
        return self.agent.answer("get_conversation", conversation=self.id)

    def reply(self) -> dict[str, Any]:
        """The reply as far as it is."""
        return self.agent.answer("get_response", conversation=self.id, wait_ms=0)

    def hears(self, text: str) -> "Talk":
        """It, once Pilot wrote this as the first text of its turn, which goes on."""
        self.pilot.writes(text)
        wait_until(lambda: self.reply()["text"] == text, "Projects has it")
        return self

    def is_answered(self, *texts: str) -> "Talk":
        """It, once Pilot wrote these and its turn is over."""
        for text in texts:
            self.pilot.writes(text)
        self.pilot.finishes()
        return self.is_over()

    def is_over(self) -> "Talk":
        """It, once no turn of it is under way any more."""
        wait_until(lambda: not self.stands()["running"], "the turn is over")
        return self


def a_talk(agent: Agent, fleet: Fleet) -> Talk:
    """A conversation about a project of its own, whose first message Pilot works on."""
    project = fleet.project_in_store(name="Mend the pier")
    opened = agent.answer("start_conversation", project=project.id, text=STOCK)
    return Talk(agent, project, opened["id"], fleet.pilot_on(project))
