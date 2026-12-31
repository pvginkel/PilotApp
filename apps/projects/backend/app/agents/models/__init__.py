"""The tables of Agents' side, in a schema of their own, `agents`. `app/models/`
imports them, so that the one `MetaData` has every table."""

from app.agents.models.environment import Environment
from app.agents.models.event import EVENTS

__all__ = ["EVENTS", "Environment"]
