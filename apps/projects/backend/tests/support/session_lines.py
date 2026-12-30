"""The lines of a turn that go out as text, and the clock and the timers by which a hub
gathers them, which a test holds."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.services.session_stream_service import SessionStreamService


@dataclass
class HeldTimer:
    seconds: float
    run: Callable[[], None]
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True


@dataclass
class HeldTime:
    """The hubs' clock, which a test moves, and the timers they started, which a
    test runs."""

    now: float = 1000.0
    timers: list[HeldTimer] = field(default_factory=list)

    def clock(self) -> float:
        return self.now

    def start_timer(self, seconds: float, run: Callable[[], None]) -> HeldTimer:
        timer = HeldTimer(seconds, run)
        self.timers.append(timer)
        return timer

    def pass_(self, seconds: float) -> None:
        self.now += seconds


def on_held_time(
    streams: SessionStreamService, monkeypatch: pytest.MonkeyPatch
) -> HeldTime:
    """The time that the hubs of `streams` have from now on."""
    time = HeldTime()
    monkeypatch.setattr(streams, "_clock", time.clock)
    monkeypatch.setattr(streams, "_start_timer", time.start_timer)
    return time


def block_start(index: int = 0) -> dict[str, Any]:
    return {
        "type": "stream_event",
        "parent_tool_use_id": None,
        "uuid": f"start-{index}",
        "event": {
            "type": "content_block_start",
            "index": index,
            "content_block": {"type": "text", "text": ""},
        },
    }


def text_delta(text: str, index: int = 0) -> dict[str, Any]:
    return {
        "type": "stream_event",
        "parent_tool_use_id": None,
        "uuid": f"delta-{text}",
        "event": {
            "type": "content_block_delta",
            "index": index,
            "delta": {"type": "text_delta", "text": text},
        },
    }


def text_of(line: dict[str, Any]) -> str:
    """The text of a delta, one that several were joined into too."""
    text: str = line["event"]["delta"]["text"]
    return text
