"""The helpers the views' tests share."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from app.engine.views import Rendering


def _json(rendering: Rendering) -> Any:
    """The view's data, after checking its text is the data's one rendering
    and its hash that text's."""
    data = json.loads(rendering.text)
    assert rendering.text == json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    assert rendering.hash == hashlib.sha256(rendering.text.encode()).hexdigest()
    return data


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 12, hour, minute, tzinfo=UTC)
