"""The tool on where the fleet's repositories sit."""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall


class RepositoryHolder(BaseModel):
    """An environment holding a repository, and its checkout of it."""

    env_id: str = Field(description="Its id, which KubeCoder's tools take")
    name: str | None = Field(description="Its name; none where it has none")
    status: str = Field(
        description="Its status in KubeCoder's words, one Pilot does not know included"
    )
    managed_by: str | None = Field(
        description="The client that manages it, such as `pilot`; none where none does"
    )
    dir: str = Field(description="The checkout's folder in it, an absolute path")
    shared: bool = Field(
        description=(
            "Whether the clone is shared, one checkout for all of a repository's"
            " environments"
        )
    )


class HolderGroup(BaseModel):
    """The environments of one repository that hold the repository."""

    repo: str = Field(description="Their own repository, `owner/Name`")
    own: bool = Field(description="Whether the repository they hold is their own")
    environments: list[RepositoryHolder] = Field(description="In KubeCoder's order")


class IndexedRepository(BaseModel):
    """A repository an environment holds, its own or one it clones beside it."""

    repo: str = Field(
        description=(
            "`owner/Name`, in the case of the environment that has it as its own,"
            " else of the first that holds it; a URL that is not GitHub's, as"
            " written"
        )
    )
    holders: list[HolderGroup] = Field(
        description=(
            "The environments that hold it, by their own repository: the group"
            " whose own it is first, where it has one, then the others by"
            " repository, case-blind"
        )
    )


class RepositoryIndex(BaseModel):
    """Where each repository of the fleet sits, read from KubeCoder now."""

    repositories: list[IndexedRepository] = Field(
        description="By name, case-blind; none where a text matches nothing"
    )
    unprojectable: list[str] = Field(
        description=(
            "The ids of the environments KubeCoder could not read: a repository"
            " not answered may sit in one of them"
        )
    )


def register_repositories(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def find_repositories(
        ctx: ToolCall,
        text: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "A text the repository's `owner/Name` holds, case-blind, the"
                    " slash included (e.g. `recipe`, `example/recipebox`). Omit"
                    " for every repository."
                ),
            ),
        ] = None,
    ) -> RepositoryIndex:
        """Find where the fleet's repositories sit, in KubeCoder's
        environments: every repository an environment holds, its own or one
        its `.kubecoder/config.yaml` clones beside it, once by `owner/Name`,
        compared case-blind, in name order. Use it to learn which environments
        hold a repository and at which folder, rather than from memory: where
        to place work on it, or where to read it. Returns `{repositories,
        unprojectable}`: a repository's `holders` are the environments that
        hold it, grouped by their own repository, the group whose own it is
        first, its `own` true, then the others by name; each environment, in
        KubeCoder's order, has its `env_id`, its `name`, its `status` in
        KubeCoder's words, `managed_by`, the client that manages it, `dir`,
        the checkout's folder there, and `shared`, whether the clone is
        shared. With `text`, the repositories whose `owner/Name` holds it,
        case-blind, each with all its holders; a text that matches nothing
        answers none. `unprojectable` lists the ids of the environments
        KubeCoder could not read, in every answer: a repository not answered
        may sit in one of them. Each call reads KubeCoder's environments then
        and keeps nothing: a stopped environment is listed, a deleted one is
        gone. When KubeCoder does not answer, the call fails with the reason
        and nothing old is answered; a Pilot with no KubeCoder configured
        refuses the same way."""
        return await apps.answer(
            ctx,
            lambda call: apps.unpackaged.ask(
                call,
                "GET",
                "/api/projects/repositories",
                RepositoryIndex,
                query={"q": text},
            ),
        )
