"""Core's events, by which the apps that follow it learn of a change of its data."""

from pilot_platform.events.saved import Events

from app.extensions import db

EVENTS = Events(db.metadata)
"""One is saved with the change that it tells of, in one transaction. Its kinds, and what
each has as its data, are in the client package (`pilot_core_client.events`)."""
