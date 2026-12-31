"""The apps whose events this one follows."""

from pilot_platform.events.following import FollowedApps

from app.extensions import db

FOLLOWED_APPS = FollowedApps(db.metadata)
"""Each with the number of its last event that was handled: Core, which
`CoreFollowing` follows, and Agents, which `AgentsFollowing` does."""
