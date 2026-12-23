"""What `jsonb` refuses of a JSON document."""

import re
from typing import Any

REFUSED = re.compile(r"[\x00\ud800-\udfff]")
"""What `jsonb` refuses in a string: a NUL, and a surrogate no pair completes."""


def storable(value: Any) -> Any:
    """The parsed JSON `value` as `jsonb` takes it: U+FFFD in place of each
    character it refuses, in a key as in a string, and the rest as it came."""
    if isinstance(value, str):
        return REFUSED.sub("\N{REPLACEMENT CHARACTER}", value)
    if isinstance(value, dict):
        return {storable(key): storable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [storable(item) for item in value]
    return value
