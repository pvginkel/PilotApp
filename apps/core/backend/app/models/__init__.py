"""SQLAlchemy models.

Import all models here so Alembic can detect them for migration auto-generation.
"""

from app.models.event import EVENTS
from app.models.user import User, UserKind
