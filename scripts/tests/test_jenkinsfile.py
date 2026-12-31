"""What the build's `Jenkinsfile` tests, builds, tags and pins, held against the apps,
the components and their groups, the suites of `run-suite` and the images there are, and
that each of its stages is of a part or runs in every build that does any work. Which parts a build runs
is `test_build_parts.py`'s, on data of its own; what a build gives that judgment is held
here."""

import ast
import re
from glob import glob
from typing import Any

import pytest
import yaml

from scripts.tests.pipeline import PARTS, PIPELINE, STAGES
from scripts.tests.support import ROOT, load
from tools.suite_runner import ALL_SUITES, OTHERS
from tools.suite_runner import APPS as APPS_OF_SUITES

IMAGES = {
    image: (dockerfile, context)
    for dockerfile, context, image in re.findall(
        r"dockerfile: '(.+)',\n +context: '(.+)',\n"
        r" +destinations: \[\"registry:5000/(.+):dev-\$\{currentBuild\.number\}\"\],",
        PIPELINE,
    )
}
"""The images that the build makes, each with its `Dockerfile` and its context."""

BUILDS = r"(?<!void )\bbuildImage\b"
"""Every use of the `Jenkinsfile`'s own `buildImage`, which builds an image, however the
call is written. Its definition is none."""

PINS = {
    "pilot": "pilot",
    "pilot-ui": "pilotUI",
    "pilot-collector": "collector",
    "pilot-codeproxy": "codeproxy",
    "pilot-core": "core",
    "pilot-core-ui": "coreUI",
    "pilot-tools": "tools",
}
"""The key under `images` that pins each in PilotDeploy's values. `pilot-sync` has
none: a store runs it by its tag."""

ANY_WORK = "!plan.parts.isEmpty()"
"""What a stage goes by that every build runs but one that skips its work."""


# -- the parts ----------------------------------------------------------------


def _components() -> dict[str, dict[str, Any]]:
    text = (ROOT / ".kubecoder" / "project.yaml").read_text()
    components: dict[str, dict[str, Any]] = yaml.safe_load(text)["projects"]
    return components


def test_every_group_of_components_but_the_docs_is_a_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read = load("component_groups", monkeypatch)

    groups = {read.group_of(component) for component in _components()}

    # A change of one that is none runs the root's part, and has it go red here.
    assert groups - {read.DOCS} == {*PARTS, read.ROOT}


def test_every_app_has_a_part_and_every_library_a_component(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read = load("app_libraries", monkeypatch)
    repository = read.Repository(ROOT)
    folders = {made.get("cwd") for made in _components().values()}
    # An app that is its libs/ and its docs alone has nothing that a part of its own would run.
    runs = [
        file
        for file in repository.files
        if not read.LIBS.match(file) and not re.match(r"apps/[^/]+/docs/", file)
    ]

    apps = {repository.app_of(file) for file in runs} - {None}
    assert [app for app in apps if app not in PARTS] == []
    # The tests of one with none would run in no build.
    assert [each for each in repository.libraries if each not in folders] == []


def test_every_stage_is_a_parts_or_one_that_every_build_with_work_runs() -> None:
    of_no_part = {
        name: (stage.within, stage.when)
        for name, stage in STAGES.items()
        if stage.part is None
    }

    assert of_no_part == {
        "Checkout": (None, None),
        "Test and build images": (None, ANY_WORK),
        "Check for transcripts": ("Test and build images", None),
        # Each of its stages is a part's.
        "Build images": ("Test and build images", "ofMain"),
        # Where there is an app whose part does not run.
        "Tag unchanged images": (None, "!plan.again.isEmpty()"),
        "Move dev-latest tags": (None, f"ofMain && {ANY_WORK}"),
        "Write image pins": (None, f"ofMain && {ANY_WORK}"),
    }
    assert {stage.part for stage in STAGES.values()} == {*PARTS, "root", None}
    assert len(STAGES) == PIPELINE.count("stage('")


def test_the_judgment_is_given_what_the_build_knows() -> None:
    checkout = STAGES["Checkout"].text

    # The last green build's commit: by a red one's, what that build still owed would
    # never be judged again, and its part be left out of a green build.
    assert "commit: checkedOut.GIT_PREVIOUS_SUCCESSFUL_COMMIT," in checkout
    assert "builds: builds," in checkout
    assert "parts: parts," in checkout
    assert "missing: missing," in checkout
    # The builds go back past a green one that skipped its work, which has no images.
    assert (
        "before = before.result == 'SUCCESS' && !skipped ? null : before.previousBuild"
        in PIPELINE
    )


def test_what_goes_out_comes_after_all_that_can_be_red_and_unchanged_images_first() -> (
    None
):
    first = [name for name, stage in STAGES.items() if stage.within is None]

    # A red stage has Jenkins leave out those that come after it.
    assert first == [
        "Checkout",
        "Build codeproxy",
        "Test and build images",
        "Tag unchanged images",
        "Move dev-latest tags",
        "Write image pins",
    ]


def _tested(stage: str) -> set[str]:
    """The folders whose tests a stage runs: in the pod where it goes first, which is
    the root for none, and in a Job those of its suites."""
    text = STAGES[stage].text
    if " testBackend('" in text:
        return {"apps/projects/backend"}
    suites = [
        suite
        for named in re.findall(r"suites: (\[.+\])", text)
        for suite in ast.literal_eval(named)
    ]
    of_suites = {
        f"{app.folder.relative_to(ROOT).as_posix()}/{folder}"
        for app in APPS_OF_SUITES
        for suite, folder in (
            (app.backend, "backend"),
            (app.frontend_unit, "frontend"),
            (app.frontend, "frontend"),
        )
        if suite in suites
    } | {
        project.folder.relative_to(ROOT).as_posix()
        for project in OTHERS
        if project.suite in suites
    }
    return of_suites or {*re.findall(r"^ +cd (\S+)$", text, re.MULTILINE)} or {"."}


@pytest.mark.parametrize(
    ("component", "folder"),
    [
        (name, made.get("cwd", "."))
        for name, made in _components().items()
        if "test" in made
    ],
)
def test_a_components_tests_run_in_its_groups_part_and_in_the_roots_for_one_of_none(
    component: str, folder: str
) -> None:
    group, colon, _ = component.partition(":")
    part = group if colon else "root"

    tested = {
        tests: name
        for name, stage in STAGES.items()
        if name.startswith("Test ") and stage.part == part
        for tests in _tested(name)
    }

    assert folder in tested


def test_the_tests_of_a_part_are_those_of_its_own_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read = load("component_groups", monkeypatch)
    groups = {
        made.get("cwd", "."): read.group_of(name)
        for name, made in _components().items()
    }

    # A library's are not the app's that it is in, and an app's are no other's.
    assert [
        (stage.part, folder)
        for name, stage in STAGES.items()
        if name.startswith("Test ") and stage.part
        for folder in _tested(name)
        if groups.get(folder) != stage.part
    ] == []


def test_the_suite_that_waits_for_another_is_of_the_same_part() -> None:
    begun = [
        stage.part
        for stage in STAGES.values()
        if stage.part and "playwrightOver" in stage.text
    ]

    # The one that has it be over, and the one that waits, which would wait for one
    # that never began until the build's limit.
    assert begun == ["projects", "projects"]


def test_the_look_for_a_transcript_runs_in_every_build_with_work() -> None:
    [looked] = re.findall(
        r" uv run --no-sync pytest -p no:cacheprovider (\S+)$",
        STAGES["Check for transcripts"].text,
        re.MULTILINE,
    )

    assert (ROOT / looked).name == "test_no_transcript_file.py"
    assert (ROOT / looked).exists()
    # Two stages that make one environment at once would be in each other's way.
    environments = re.findall(r"UV_PROJECT_ENVIRONMENT=([^']+)'", PIPELINE)
    assert len(environments) == len(set(environments)) == 7


# -- the suites ---------------------------------------------------------------


def test_the_jobs_run_every_suite_of_run_suite_once() -> None:
    suites = [
        suite
        for named in re.findall(r"suites: (\[.+\])", PIPELINE)
        for suite in ast.literal_eval(named)
    ]

    assert sorted(suites) == sorted(ALL_SUITES)


def test_only_the_frontends_two_jobs_of_todays_app_are_on_jenkins_nodes() -> None:
    placed = dict(re.findall(r"job: '(.+)',\n +nodes: '(.+)',", PIPELINE))

    # Playwright has the cores of those nodes, and the unit suite after it. Beside it
    # another suite in a browser runs out of its time.
    assert placed == {
        "pilot-frontend-validation": "jenkins",
        "pilot-frontend-unit-validation": "jenkins",
        "pilot-core-validation": "other",
        "pilot-mcp-validation": "other",
        "pilot-platform-validation": "other",
        "pilot-ui-validation": "other",
        "pilot-core-frame-validation": "other",
        "pilot-agents-ui-validation": "other",
        "pilot-moves-validation": "other",
    }
    [halves] = re.findall(r"job: job,\n +nodes: '(.+)',", PIPELINE)
    assert halves == "other"


# -- the images ---------------------------------------------------------------


def test_every_image_is_built_in_its_apps_part() -> None:
    dockerfiles = sorted(dockerfile for dockerfile, _ in IMAGES.values())

    assert len(IMAGES) == len(re.findall(BUILDS, PIPELINE))
    assert dockerfiles == sorted(
        str(found.relative_to(ROOT)) for found in ROOT.glob("apps/*/*/Dockerfile")
    )
    built = {
        app: [
            image
            for image, (dockerfile, _) in IMAGES.items()
            if dockerfile.startswith(f"apps/{app}/")
        ]
        for app in PARTS
    }
    # Those that the build tags again where the part does not run.
    assert built == PARTS
    assert {
        app: [
            name.removeprefix("Build ").removesuffix(" image")
            for name, stage in STAGES.items()
            if stage.within == "Build images" and stage.part == app
        ]
        for app in PARTS
    } == built


def test_no_image_goes_by_the_list_of_one_built_before_it() -> None:
    [built] = re.findall(
        r"^void buildImage\(Map args\) \{\n(.+?)^\}\n",
        PIPELINE,
        re.MULTILINE | re.DOTALL,
    )

    # The images share a container, where kaniko leaves the Dockerfile.dockerignore of
    # one and takes it for the next one's that has none beside its Dockerfile.
    assert built.splitlines() == [
        "    sh 'rm -f /kaniko/Dockerfile.dockerignore'",
        "    helmCharts.kaniko2(args)",
    ]
    assert PIPELINE.count("helmCharts.kaniko2(") == 1


@pytest.mark.parametrize("image", IMAGES)
def test_an_image_copies_what_its_context_has(image: str) -> None:
    dockerfile, context = IMAGES[image]
    copied = [
        source
        for sources in re.findall(
            r"^COPY (?!--from)(.+) \S+$", (ROOT / dockerfile).read_text(), re.MULTILINE
        )
        for source in sources.split()
    ]

    assert copied
    assert [
        source for source in copied if not glob(source, root_dir=ROOT / context)
    ] == []


@pytest.mark.parametrize("image", IMAGES)
def test_an_image_is_made_of_its_own_folder_or_has_a_list_of_its_own_there(
    image: str,
) -> None:
    dockerfile, context = IMAGES[image]
    folder = dockerfile.removesuffix("/Dockerfile")

    # By the list the lint knows an image that is made of the root, and holds it to its
    # app (scripts/check-app-imports.py). One in the root's own .dockerignore is in no
    # app's folder, so that a change of it would leave the image as it was.
    of_the_root = (ROOT / f"{dockerfile}.dockerignore").exists()
    assert context == ("." if of_the_root else folder)


def test_an_unchanged_apps_images_are_those_of_the_build_that_was_judged() -> None:
    tagging = re.findall(r"crane --insecure (.+)$", PIPELINE, re.MULTILINE)

    asked, again, moved = tagging
    # The last build of those that the judgment is given.
    assert asked.startswith(
        r'digest "registry:5000/\$image:dev-${builds.last().number}" '
    )
    assert again == (
        r'tag "registry:5000/\$image:dev-${plan.of}" dev-${currentBuild.number}'
    )
    assert moved == (
        r'tag "registry:5000/\$image:dev-${currentBuild.number}" dev-latest'
    )
    of_all = "for image in ${images}; do"
    assert "\nString images = parts.values().sum().join(' ')\n" in PIPELINE
    assert of_all in STAGES["Checkout"].text
    assert of_all in STAGES["Move dev-latest tags"].text
    named = "for image in ${plan.again.join(' ')}; do"
    assert named in STAGES["Tag unchanged images"].text


def test_every_image_but_the_sidecars_is_pinned_for_both_stages() -> None:
    assert IMAGES.keys() - PINS.keys() == {"pilot-sync"}

    stages = re.findall(
        r"'config/(\w+)/values\.yaml': \[\n((?: +'images\..+\n)+)", PIPELINE
    )
    assert {
        stage: re.findall(r"'images\.(\w+)': \"(.+)\",", pins) for stage, pins in stages
    } == {
        stage: [(key, f":{stage}-${{n}}") for key in PINS.values()]
        for stage in ("dev", "prd")
    }


def test_only_a_build_of_main_builds_images_and_goes_on_to_deploy_them() -> None:
    of_main = STAGES["Build images"].text + STAGES["Write image pins"].text

    # Both have it in their `when`, and what is tagged again is by the images that a
    # build of another branch says it makes none of.
    for deploys in (BUILDS, r"writeVersionPins\("):
        assert re.findall(deploys, of_main) == re.findall(deploys, PIPELINE) != []
    assert re.search(
        r"List<String> missing = null\n +if \(ofMain\) \{\n", STAGES["Checkout"].text
    )


def test_every_frontend_is_told_the_commit_it_is_built_from() -> None:
    frontends = [
        dockerfile.removesuffix("/Dockerfile")
        for dockerfile, _ in IMAGES.values()
        if dockerfile.endswith("/frontend/Dockerfile")
    ]

    # Where there is no .git and no such file, a build names no commit and is green.
    assert len(frontends) == 2
    checkout = STAGES["Checkout"].text
    assert [name for name in frontends if f"{name}/git-rev\n" not in checkout] == []
