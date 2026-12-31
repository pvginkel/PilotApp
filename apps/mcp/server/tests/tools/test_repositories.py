"""The tool on where the fleet's repositories sit."""

import re
from collections.abc import Iterator

import pytest

from tests.support.agent import Agent
from tests.support.fleet import Fleet

THE_FIRST = {
    "env_id": "example-tidebook-1a2b3c",
    "name": "Tidebook-1",
    "status": "running",
    "managed_by": "pilot",
}


@pytest.fixture(scope="module")
def tidebook(fleet: Fleet) -> Iterator[None]:
    """An environment of a repository's own, in which its specs are cloned beside it, one
    of the specs' own, and one that KubeCoder can't read."""
    of_the_first = THE_FIRST | {"repo": "example/Tidebook"}
    specs = {
        "url": "git@github.com:example/TidebookSpecs.git",
        "dir": "/work/TidebookSpecs",
        "shared": True,
    }
    fleet.fake("add-environment", **of_the_first, extras=[specs])
    of_the_specs, unread = "example-tidebookspecs-4d5e6f", "example-ledger-7a8b9c"
    fleet.fake("add-environment", env_id=of_the_specs, repo="example/TidebookSpecs")
    fleet.fake("add-environment", env_id=unread, repo="example/Ledger")
    fleet.fake("unprojectable", env_id=unread)
    yield
    for each in (THE_FIRST["env_id"], of_the_specs, unread):
        fleet.fake("remove-environment", env_id=each)


@pytest.mark.usefixtures("tidebook")
class TestFindRepositories:
    def test_a_repository_is_found_with_every_environment_that_holds_it(
        self, agent: Agent
    ) -> None:
        # The text has the slash in it, and no regard for the case.
        found = agent.answer("find_repositories", text="EXAMPLE/tide")

        assert found == {
            "repositories": [
                {
                    "repo": "example/Tidebook",
                    "holders": [
                        {
                            "repo": "example/Tidebook",
                            "own": True,
                            "environments": [
                                THE_FIRST | {"dir": "/work/Tidebook", "shared": False}
                            ],
                        }
                    ],
                },
                {
                    "repo": "example/TidebookSpecs",
                    "holders": [
                        {
                            "repo": "example/TidebookSpecs",
                            "own": True,
                            "environments": [
                                {
                                    "env_id": "example-tidebookspecs-4d5e6f",
                                    "name": None,
                                    "status": "stopped",
                                    "managed_by": None,
                                    "dir": "/work/TidebookSpecs",
                                    "shared": False,
                                }
                            ],
                        },
                        {
                            "repo": "example/Tidebook",
                            "own": False,
                            "environments": [
                                THE_FIRST
                                | {"dir": "/work/TidebookSpecs", "shared": True}
                            ],
                        },
                    ],
                },
            ],
            "unprojectable": ["example-ledger-7a8b9c"],
        }

    def test_without_a_text_it_is_every_repository(self, agent: Agent) -> None:
        found = agent.answer("find_repositories")["repositories"]

        # The other tests' environments are of the first.
        assert [each["repo"] for each in found] == [
            "example/Example",
            "example/Tidebook",
            "example/TidebookSpecs",
        ]

    def test_a_text_that_is_in_none_finds_none(self, agent: Agent) -> None:
        assert agent.answer("find_repositories", text="the-lighthouse") == {
            "repositories": [],
            "unprojectable": ["example-ledger-7a8b9c"],
        }


def test_while_kubecoder_does_not_answer_there_is_the_reason_and_nothing_old(
    agent: Agent, fleet: Fleet
) -> None:
    agent.answer("find_repositories")

    with fleet.kubecoder_out_of_reach():
        error = agent.error("find_repositories")

    assert re.match(
        r"Cannot do this while Projects gives no answer of use\. Projects answered 502:"
        r" Cannot list the controller's environments because .* did not answer",
        error,
    )


def test_a_wrong_argument_is_refused_without_a_call(alone: Agent) -> None:
    assert alone.error("find_repositories", text="").startswith(
        "1 validation error for find_repositoriesArguments"
    )
