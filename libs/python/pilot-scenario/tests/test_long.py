"""The long conversation: as many Calls as the longest the fleet's home has
held, with their texts, for a measure of what draws one whole."""

import json
from datetime import UTC, datetime

from pilot_scenario import Builder
from pilot_scenario.long import CALLS, conversation

UNTIL = datetime(2026, 11, 26, 12, tzinfo=UTC)


def _said() -> list[str]:
    """The words of each of its main thread's answers, as its file has them,
    the errors Claude Code writes itself left out."""
    file = Builder(conversation(), UNTIL).files()[0]
    return [
        block["text"]
        for line in map(json.loads, file.content.splitlines())
        if line["type"] == "assistant" and line["message"]["model"] != "<synthetic>"
        for block in line["message"]["content"]
        if block["type"] == "text"
    ]


class TestTheLongConversation:
    def test_it_is_one_conversation_by_hand_of_1136_calls_the_same_each_time(
        self,
    ) -> None:
        scenario = conversation()
        main, *agents = Builder(scenario, UNTIL).publications()

        assert conversation() == scenario
        assert Builder(scenario, UNTIL).runs() == []
        assert "agent_id" not in main
        assert len(main["calls"]) == CALLS == 1_136
        assert agents and all("agent_id" in agent for agent in agents)

    def test_its_answers_are_markdown_of_a_line_and_of_a_page(self) -> None:
        said = _said()

        assert len(said) == CALLS
        assert min(map(len, said)) < 100 < 2_000 < max(map(len, said))
        for mark in ("## ", "\n- **", "| Jar |", "```python", "](spices/list.md)"):
            assert any(mark in words for words in said), mark
