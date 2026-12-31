"""Where each repository of the fleet sits (F173): the index of every
repository an environment holds, read from the controller's list of
environments at each call and kept nowhere (F173.1, F173.2), with its find
(F173.3)."""

import pytest

from app.agents.controller_environments import ControllerEnvironments
from app.agents.repository_index_service import (
    HolderGroup,
    IndexedRepository,
    RepositoryHolder,
    RepositoryIndex,
    RepositoryIndexService,
)
from app.exceptions import InvalidOperationException
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerUnreachable
from app.services.fake_controller_records import ExtraRepo
from tests.support.fake_controller import ControllerClient, ServedFakeController

SPECS: ExtraRepo = {
    "url": "https://github.com/example/RecipeBoxSpecs",
    "dir": "/work/RecipeBoxSpecs",
    "shared": True,
}
CONFIG: ExtraRepo = {
    "url": "https://github.com/example/FleetConfig",
    "dir": "/work/FleetConfig",
    "shared": False,
}


@pytest.fixture
def index(
    container: ServiceContainer,
    controller_outage: ControllerOutage,
    controller_client: ControllerClient,
) -> RepositoryIndexService:
    """The service with a controller configured, the fake one, on an outage
    of the test's own."""
    return RepositoryIndexService(
        controller_environments=container.controller_environments,
        controller_configured=True,
    )


def _holder(
    env_id: str,
    dir: str,
    *,
    name: str | None = None,
    status: str = "stopped",
    managed_by: str | None = None,
    shared: bool = False,
) -> RepositoryHolder:
    return RepositoryHolder(env_id, name, status, managed_by, dir, shared)


def _names(answer: RepositoryIndex) -> list[str]:
    return [repository.repo for repository in answer.repositories]


def _repository(answer: RepositoryIndex, repo: str) -> IndexedRepository:
    (found,) = (entry for entry in answer.repositories if entry.repo == repo)
    return found


def _extra(url: str, dir: str = "/work/RecipeBoxSpecs") -> ExtraRepo:
    return {"url": url, "dir": dir, "shared": False}


class TestRepositoryIndexService:
    def test_an_empty_fleet_holds_no_repository(
        self, index: RepositoryIndexService
    ) -> None:
        assert index.index() == RepositoryIndex((), ())

    def test_an_environments_own_repository_is_its_repo_not_its_primarys_url(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(
            "env-1",
            name="RecipeBox-1",
            repo="example/RecipeBox",
            status="running",
            managed_by="pilot",
        )

        answer = index.index()

        own = _holder(
            "env-1",
            "/work/RecipeBox",
            name="RecipeBox-1",
            status="running",
            managed_by="pilot",
        )
        assert answer.repositories == (
            IndexedRepository(
                "example/RecipeBox",
                (HolderGroup("example/RecipeBox", True, (own,)),),
            ),
        )

    def test_each_extra_is_a_repository_its_environments_hold(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(
            "env-1", repo="example/RecipeBox", extras=[SPECS, CONFIG]
        )

        answer = index.index()

        assert _names(answer) == [
            "example/FleetConfig",
            "example/RecipeBox",
            "example/RecipeBoxSpecs",
        ]
        assert _repository(answer, "example/RecipeBoxSpecs").holders == (
            HolderGroup(
                "example/RecipeBox",
                False,
                (_holder("env-1", "/work/RecipeBoxSpecs", shared=True),),
            ),
        )

    def test_the_repositories_are_by_name_case_blind(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/Zeta")
        fake_controller.add_environment("env-2", repo="example/alpha")

        assert _names(index.index()) == ["example/alpha", "example/Zeta"]

    def test_holders_are_grouped_by_their_own_repository_its_own_first_then_by_name(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/Zeta", extras=[CONFIG])
        fake_controller.add_environment("env-2", repo="example/alpha", extras=[CONFIG])
        fake_controller.add_environment(
            "env-3", repo="example/FleetConfig", status="running"
        )
        fake_controller.add_environment("env-4", repo="example/Zeta", extras=[CONFIG])
        fake_controller.add_environment("env-5", repo="example/FleetConfig")

        holders = _repository(index.index(), "example/FleetConfig").holders

        assert [(group.repo, group.own) for group in holders] == [
            ("example/FleetConfig", True),
            ("example/alpha", False),
            ("example/Zeta", False),
        ]
        assert [[e.env_id for e in group.environments] for group in holders] == [
            ["env-3", "env-5"],
            ["env-2"],
            ["env-1", "env-4"],
        ]

    def test_a_repository_no_environment_has_as_its_own_has_no_group_marked(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/Two", extras=[CONFIG])
        fake_controller.add_environment("env-2", repo="example/One", extras=[CONFIG])

        holders = _repository(index.index(), "example/FleetConfig").holders

        assert [(group.repo, group.own) for group in holders] == [
            ("example/One", False),
            ("example/Two", False),
        ]

    @pytest.mark.parametrize(
        "url",
        [
            "https://github.com/example/RecipeBoxSpecs",
            "https://github.com/example/RecipeBoxSpecs.git",
            "https://github.com/example/RecipeBoxSpecs/",
            "https://github.com/example/RecipeBoxSpecs.git/",
            "git@github.com:example/RecipeBoxSpecs.git",
            "git@github.com:example/RecipeBoxSpecs",
            "ssh://git@github.com/example/RecipeBoxSpecs.git",
            "https://GitHub.com/EXAMPLE/recipeboxspecs.GIT",
        ],
    )
    def test_an_extras_url_forms_are_made_one_with_the_repository_it_names(
        self,
        index: RepositoryIndexService,
        fake_controller: ServedFakeController,
        url: str,
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/RecipeBoxSpecs")
        fake_controller.add_environment(
            "env-2", repo="example/RecipeBox", extras=[_extra(url)]
        )

        answer = index.index()

        assert _names(answer) == ["example/RecipeBox", "example/RecipeBoxSpecs"]
        holders = _repository(answer, "example/RecipeBoxSpecs").holders
        assert [
            (group.repo, [e.env_id for e in group.environments]) for group in holders
        ] == [
            ("example/RecipeBoxSpecs", ["env-1"]),
            ("example/RecipeBox", ["env-2"]),
        ]

    def test_a_repository_is_named_as_its_own_environment_has_it_else_as_first_met(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(
            "env-1",
            repo="example/RecipeBox",
            extras=[
                _extra("https://github.com/EXAMPLE/fleetconfig", "/work/a"),
                _extra("https://github.com/example/recipeboxspecs", "/work/b"),
            ],
        )
        fake_controller.add_environment(
            "env-2",
            repo="example/Other",
            extras=[_extra("git@github.com:example/FleetConfig.git", "/work/c")],
        )
        fake_controller.add_environment("env-3", repo="example/RecipeBoxSpecs")

        assert _names(index.index()) == [
            "EXAMPLE/fleetconfig",
            "example/Other",
            "example/RecipeBox",
            "example/RecipeBoxSpecs",
        ]

    @pytest.mark.parametrize(
        "url",
        [
            "https://gitlab.example/example/RecipeBoxSpecs.git",
            "https://github.com/example",
            "https://github.com/example/RecipeBoxSpecs/tree/main",
        ],
    )
    def test_a_url_that_names_no_github_repository_is_an_entry_as_written(
        self,
        index: RepositoryIndexService,
        fake_controller: ServedFakeController,
        url: str,
    ) -> None:
        fake_controller.add_environment(
            "env-1", repo="example/RecipeBox", extras=[_extra(url)]
        )

        assert _names(index.index()) == ["example/RecipeBox", url]

    def test_every_status_counts_and_is_given_in_the_controllers_words(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/RecipeBox")
        fake_controller.add_environment(
            "env-2", repo="example/RecipeBox", status="running"
        )
        fake_controller.add_environment(
            "env-3", repo="example/RecipeBox", status="error"
        )
        fake_controller.serve_status("env-3", "hibernating")

        (group,) = _repository(index.index(), "example/RecipeBox").holders

        assert [(e.env_id, e.status) for e in group.environments] == [
            ("env-1", "stopped"),
            ("env-2", "running"),
            ("env-3", "hibernating"),
        ]

    def test_an_environment_in_recovery_holds_its_own_repository_alone(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(
            "env-1", repo="example/RecipeBox", extras=[SPECS]
        )
        fake_controller.set_mode("env-1", "recovery")

        assert _names(index.index()) == ["example/RecipeBox"]

    def test_two_environments_of_one_repository_hold_what_each_declares(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment(
            "env-1", repo="example/RecipeBox", extras=[SPECS]
        )
        fake_controller.add_environment(
            "env-2",
            repo="example/RecipeBox",
            extras=[{**SPECS, "dir": "/work/specs", "shared": False}],
        )

        (group,) = _repository(index.index(), "example/RecipeBoxSpecs").holders

        assert group.environments == (
            _holder("env-1", "/work/RecipeBoxSpecs", shared=True),
            _holder("env-2", "/work/specs"),
        )

    def test_the_environments_the_controller_could_not_read_are_listed(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/RecipeBox")
        fake_controller.add_environment("env-2", repo="example/Ledger")
        fake_controller.unprojectable("env-2")

        answer = index.index()

        assert _names(answer) == ["example/RecipeBox"]
        assert answer.unprojectable == ("env-2",)
        assert index.index("ledger").unprojectable == ("env-2",)

    @pytest.mark.parametrize(
        ("text", "found"),
        [
            ("recipebox", ["example/RecipeBox", "example/RecipeBoxSpecs"]),
            ("BOXSPECS", ["example/RecipeBoxSpecs"]),
            ("example/recipeboxs", ["example/RecipeBoxSpecs"]),
            ("other/", ["other/FleetConfig"]),
            ("", ["example/RecipeBox", "example/RecipeBoxSpecs", "other/FleetConfig"]),
            ("nothing", []),
        ],
    )
    def test_the_find_keeps_the_repositories_whose_name_holds_the_text_case_blind(
        self,
        index: RepositoryIndexService,
        fake_controller: ServedFakeController,
        text: str,
        found: list[str],
    ) -> None:
        fake_controller.add_environment(
            "env-1",
            repo="example/RecipeBox",
            extras=[SPECS, _extra("https://github.com/other/FleetConfig", "/work/c")],
        )

        assert _names(index.index(text)) == found

    def test_a_found_repository_keeps_all_its_holders(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/One", extras=[SPECS])
        fake_controller.add_environment("env-2", repo="example/RecipeBoxSpecs")

        (found,) = index.index("specs").repositories

        assert [group.repo for group in found.holders] == [
            "example/RecipeBoxSpecs",
            "example/One",
        ]

    def test_each_call_reads_the_controllers_list_once_and_keeps_nothing(
        self, index: RepositoryIndexService, fake_controller: ServedFakeController
    ) -> None:
        fake_controller.add_environment("env-1", repo="example/RecipeBox")
        fake_controller.add_environment("env-2", repo="example/Ledger")
        assert _names(index.index()) == ["example/Ledger", "example/RecipeBox"]

        fake_controller.remove_environment("env-2")
        fake_controller.set_extras("env-1", [SPECS])

        assert _names(index.index()) == ["example/RecipeBox", "example/RecipeBoxSpecs"]
        assert fake_controller.calls == ["GET /environments", "GET /environments"]

    def test_with_no_controller_configured_it_refuses_and_asks_none(
        self, fake_controller: ServedFakeController
    ) -> None:
        def no_client() -> ControllerEnvironments:
            raise AssertionError("no controller is asked")

        unconfigured = RepositoryIndexService(
            controller_environments=no_client, controller_configured=False
        )

        with pytest.raises(InvalidOperationException) as caught:
            unconfigured.index()

        assert caught.value.cause == "no controller is configured"

    def test_a_controller_that_does_not_answer_fails_the_read_and_turns_the_outage(
        self,
        index: RepositoryIndexService,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
    ) -> None:
        fake_controller.add_environment("env-1")
        fake_controller.outage(answer="ingress")

        with pytest.raises(ControllerUnreachable) as caught:
            index.index()

        assert caught.value.cause.startswith("the controller did not answer")
        assert controller_outage.holds
