"""What more than one tool is asked with or answers."""

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)
from pydantic.alias_generators import to_camel

ProjectRef = Annotated[
    str,
    Field(
        min_length=1,
        description=(
            "The project's id, its folder or a link: the folder is"
            " `draft-<number>` while it is a draft, its slug once it is created;"
            " a link of Pilot's, `https://<stage>/projects/<folder>/…`, to the"
            " project or to any thing of it, names it by its folder. A draft's"
            " folder goes on naming the project after Create project, which"
            " gives it its slug, given alone or in a link; a file's path takes"
            " the slug from then"
        ),
    ),
]

Offset = Annotated[
    int, Field(ge=0, description="Results to skip for pagination. Default: 0.")
]

PAGED = ConfigDict(alias_generator=to_camel, populate_by_name=True)
"""Names the fields of a page and of a read as the fleet's other file tools do:
`totalCount`, `limitHit`, `isDirectory`, `lineCut`."""

TotalCount = Annotated[int, Field(description="The count of every entry, on any page")]

LimitHit = Annotated[
    bool,
    Field(description="Whether more remain past this page: page on with `offset`"),
]


def page_of[Row](
    rows: list[Row], offset: int, limit: int, most: int
) -> tuple[list[Row], bool]:
    """The `limit` rows from `offset` on, though never more than `most`, and whether
    more remain behind them."""
    end = offset + min(limit, most)
    return rows[offset:end], end < len(rows)


def in_utc(moment: datetime) -> str:
    """A time as the tools say it, to the second."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Sparing(BaseModel):
    """An answer that leaves out a field with nothing to say: one that is none or
    false."""

    @model_serializer(mode="wrap")
    def _said(self, fields: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return {
            name: value
            for name, value in fields(self).items()
            if value is not None and value is not False
        }
