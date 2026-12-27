"""Schemas for where each repository of the fleet sits (F173.1, F173.3): the
index's repository is `owner/Name`, never the record's Repository nor the
collector's."""

from pydantic import BaseModel, ConfigDict, Field


class RepositoryIndexQuerySchema(BaseModel):
    """The index's find."""

    q: str | None = Field(
        default=None,
        description=(
            "A text the repository's `owner/Name` holds, case-blind, the "
            "slash included; without it, every repository"
        ),
        examples=["pilot"],
    )


class RepositoryHolderSchema(BaseModel):
    """An environment holding the repository, and its checkout of it."""

    model_config = ConfigDict(from_attributes=True)

    env_id: str = Field(
        description="The environment's id", examples=["example-recipebox-1a2b3c"]
    )
    name: str | None = Field(
        description="Its display name; null where it has none",
        examples=["RecipeBox-2"],
    )
    status: str = Field(
        description=(
            "Its status in KubeCoder's words, a status Pilot does not know included"
        ),
        examples=["running"],
    )
    managed_by: str | None = Field(
        description="The client that manages it; null where none does",
        examples=["pilot"],
    )
    dir: str = Field(
        description="The checkout's absolute folder in the environment",
        examples=["/work/RecipeBoxSpecs"],
    )
    shared: bool = Field(
        description=(
            "Whether the checkout is its project's one clone, mounted into "
            "each of the project's environments"
        )
    )


class HolderGroupSchema(BaseModel):
    """The environments of one repository that hold the repository."""

    model_config = ConfigDict(from_attributes=True)

    repo: str = Field(
        description="Their own repository, `owner/Name`",
        examples=["example/RecipeBox"],
    )
    own: bool = Field(description="Whether the repository they hold is their own")
    environments: list[RepositoryHolderSchema] = Field(
        description="In KubeCoder's order"
    )


class IndexedRepositorySchema(BaseModel):
    """A repository an environment holds, its own or one its
    `.kubecoder/config.yaml` clones beside it."""

    model_config = ConfigDict(from_attributes=True)

    repo: str = Field(
        description=(
            "`owner/Name`, in the case of the environment that has it as its "
            "own, else of the first that holds it; a URL that is not GitHub's, "
            "as written"
        ),
        examples=["example/RecipeBoxSpecs"],
    )
    holders: list[HolderGroupSchema] = Field(
        description=(
            "The environments that hold it, by their own repository: the "
            "group whose own it is first, where it has one, then the others "
            "by repository, case-blind"
        )
    )


class RepositoryIndexSchema(BaseModel):
    """Where each repository of the fleet sits, read from KubeCoder now."""

    model_config = ConfigDict(from_attributes=True)

    repositories: list[IndexedRepositorySchema] = Field(
        description="By name, case-blind; none where a find matches nothing"
    )
    unprojectable: list[str] = Field(
        description=(
            "The ids of the environments KubeCoder could not read: a "
            "repository not answered may sit in one of them"
        ),
        examples=[["example-ledger-4d5e6f"]],
    )
