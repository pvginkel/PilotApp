"""Schema for the testing endpoint that holds the reads of links."""

from pydantic import BaseModel, Field


class PermalinkReadsSchema(BaseModel):
    """The hold on the reads of links (POST /api/projects/ui/permalinks/read)."""

    held: bool = Field(
        description=(
            "Whether each read of links waits, before it reads, until the "
            "hold is set again, not held"
        ),
        examples=[True, False],
    )
