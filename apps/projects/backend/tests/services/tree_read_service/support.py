"""The helpers the tree read's tests share."""

from datetime import UTC, datetime

from app.models import Attachment, Project
from app.models.reference import AttachmentSource
from app.services.container import ServiceContainer


def _keep(
    container: ServiceContainer,
    project: Project,
    batch: int,
    filename: str,
    content: bytes,
) -> None:
    """A copy of the draft in the batch, kept through the store."""
    container.attachment_store().put(
        Attachment(
            project_id=project.id,
            batch=batch,
            title="Palette",
            filename=filename,
            content_type="text/markdown",
            source_code=AttachmentSource.DRAFT,
            copied_at=datetime.now(UTC),
        ),
        content,
    )
